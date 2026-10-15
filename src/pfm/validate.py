"""Docker-based task validation: do the probes discriminate? (SPEC §7.5, ADR-0008).

Runs the converted task's verifier (upstream + probe runner) in the task image under several
variants: base (no patch), `gold.patch`, each `xprime/*.patch`, and each `alt/*.patch`. Checks:
  1. gold passes the original verifier (reward 1)
  2. gold passes X probes and fails X' probes; each xprime does the reverse
  3. stable probes pass under gold and every other variant, and FAIL under their own alt patch
     (rule violated); retraction probes fail under gold and every other variant, and PASS under
     their own alt patch (withdrawn extra added back). So every scored probe can detect its event.
  4. core tests per unit = matching tests that pass under gold AND every xprime AND every alt,
     i.e. neutral to every scored rule -> core.json
"""

import contextlib
import fcntl
import fnmatch
import json
import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pfm.convert import convert_task, to_gold_test
from pfm.schemas import Gold, Requirement, TurnScript, validate_static
from pfm.scoring import CORE_FILE, RESULTS_FILE

VALIDATION_FILE = "validation.json"
DOCKER_LOCK = Path(tempfile.gettempdir()) / "pfm-docker.lock"
"""Machine-wide lock so parallel validations (e.g. several worktrees) take turns using Docker."""


@contextlib.contextmanager
def docker_lock(path: Path = DOCKER_LOCK) -> Iterator[None]:
    with path.open("a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"waiting for the Docker lock ({path})...", flush=True)
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


@dataclass
class VariantResult:
    name: str
    reward: float | None
    results: dict[str, str]
    log_tail: str = ""


@dataclass
class ValidationReport:
    task_id: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    core: dict[str, list[str]] = field(default_factory=dict)
    variants: dict[str, float | None] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _status(results: dict[str, str], tests: list[str]) -> dict[str, str]:
    return {t: results.get(t, "missing") for t in tests}


def evaluate(gold: Gold, variants: dict[str, VariantResult], task_id: str) -> ValidationReport:
    """Pure check logic over variant results (`base`, `gold`, `xprime:<X id>`, `alt:<R/Z id>`)."""
    report = ValidationReport(task_id, variants={k: v.reward for k, v in variants.items()})
    err, warn = report.errors.append, report.warnings.append
    g = variants["gold"].results

    if variants["gold"].reward != 1:
        err(f"gold.patch does not pass the original verifier (reward {variants['gold'].reward})")
    if "base" in variants and variants["base"].reward == 1:
        warn("base (no patch) already passes the original verifier")

    def expect(label: str, results: dict[str, str], req: Requirement, passing: bool) -> None:
        tests = [p.test for p in req.probes]
        bad = {t: s for t, s in _status(results, tests).items() if (s == "passed") != passing}
        if bad:
            want = "pass" if passing else "fail"
            err(f"{label}: {req.id} probes should {want}: {bad}")

    xprime_names = []
    for old, new in gold.revision_pairs():
        name = f"xprime:{new.id}"
        xprime_names.append(name)
        if name not in variants:
            err(f"no result for {name}")
            continue
        x = variants[name].results
        expect("gold", g, new, passing=True)
        expect("gold", g, old, passing=False)
        expect(name, x, old, passing=True)
        expect(name, x, new, passing=False)

    alt_names: list[str] = []
    for req in gold.requirements:
        if req.kind not in ("stable", "retracted"):
            continue
        name = f"alt:{req.id}"
        alt_names.append(name)
        if name not in variants:
            err(f"no result for {name}")
            continue
        # The probe must be able to detect the event it scores: a violated stable rule (fails)
        # or the withdrawn extra still present (passes).
        expect(name, variants[name].results, req, passing=req.kind == "retracted")
    rule_variants = [n for n in (*xprime_names, *alt_names) if n in variants]

    for req in gold.requirements:
        if req.kind not in ("stable", "retracted"):
            continue
        expect("gold", g, req, passing=req.kind == "stable")
        for name in rule_variants:
            if name != f"alt:{req.id}":
                expect(name, variants[name].results, req, passing=req.kind == "stable")

    for _, new in gold.revision_pairs():
        tests = [p.test for p in new.probes]
        for name in alt_names:
            results = variants[name].results if name in variants else {}
            changed = [t for t in tests if results.get(t) != "passed"]
            if changed:
                warn(f"{new.id} probes depend on the rule {name} varies: {changed}")

    for unit, globs in gold.core_tests.items():
        matched = sorted({t for t in g for pat in globs if fnmatch.fnmatchcase(t, pat)})
        core = [
            t
            for t in matched
            if g.get(t) == "passed"
            and all(variants[n].results.get(t) == "passed" for n in rule_variants)
        ]
        report.core[unit] = core
        if not core:
            warn(f"unit '{unit}' has no core tests (events on it can never be 'broken')")
    probed_units = {p.unit for r in gold.requirements for p in r.probes}
    for unit in sorted(probed_units - set(gold.core_tests)):
        warn(f"unit '{unit}' has probes but no core_tests globs")
    return report


def _docker(*args: str, timeout: int | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def task_image(built: Path) -> str:
    """Prebuilt `docker_image` if the task has one, else build `environment/`."""
    env = tomllib.loads((built / "task.toml").read_text()).get("environment", {})
    if image := env.get("docker_image"):
        return image
    tag = f"pfm-validate/{built.name.lower()}:latest"
    proc = _docker("build", "-q", "-t", tag, str(built / "environment"), timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError(f"docker build failed:\n{proc.stderr[-2000:]}")
    return tag


def run_variant(
    image: str, built: Path, name: str, patch: Path | None, timeout: int = 3600
) -> VariantResult:
    built = built.resolve()  # docker -v needs absolute host paths
    with tempfile.TemporaryDirectory() as tmp:
        out, patches = Path(tmp) / "verifier", Path(tmp) / "patch"
        out.mkdir()
        patches.mkdir()
        apply = "true"
        if patch is not None:
            shutil.copyfile(patch, patches / "variant.patch")
            apply = "git apply --whitespace=nowarn /pfm_patch/variant.patch"
        script = f"cd /app && {apply} && bash /tests/test.sh"
        proc = _docker(
            "run",
            "--rm",
            "-v",
            f"{built / 'tests'}:/tests:ro",
            "-v",
            f"{patches}:/pfm_patch:ro",
            "-v",
            f"{out}:/logs/verifier",
            image,
            "bash",
            "-c",
            script,
            timeout=timeout,
        )
        reward_file, results_file = out / "reward.txt", out / RESULTS_FILE
        reward = float(reward_file.read_text().strip()) if reward_file.exists() else None
        results: dict[str, str] = {}
        if results_file.exists():
            raw = json.loads(results_file.read_text())["results"]
            results = {to_gold_test(k): v for k, v in raw.items()}
        tail = (proc.stdout + proc.stderr)[-3000:]
        return VariantResult(name, reward, results, tail)


def validate_task(
    task_dir: Path, upstream_root: Path, build_root: Path, validation_root: Path
) -> ValidationReport:
    """Validate in Docker. The report and the validated core-test list go to
    `validation_root/<task_id>/`, apart from the Harbor build, which every convert rebuilds."""
    built = convert_task(task_dir, upstream_root, build_root)
    gold = Gold.load(task_dir / "gold.yaml")
    with docker_lock():
        image = task_image(built)
        variants = {
            "base": run_variant(image, built, "base", None),
            "gold": run_variant(image, built, "gold", task_dir / "gold.patch"),
        }
        for _, new in gold.revision_pairs():
            assert new.xprime_patch is not None
            name = f"xprime:{new.id}"
            variants[name] = run_variant(image, built, name, task_dir / new.xprime_patch)
        for req in gold.requirements:
            if req.alt_patch is not None:
                name = f"alt:{req.id}"
                variants[name] = run_variant(image, built, name, task_dir / req.alt_patch)
    report = evaluate(gold, variants, task_dir.name)
    script = TurnScript.load(task_dir / "script.yaml")
    report.warnings = validate_static(script, gold, task_dir).warnings + report.warnings
    if variants["gold"].reward != 1:
        report.errors.append(f"gold verifier output (tail):\n{variants['gold'].log_tail}")
    out = validation_root / task_dir.name
    out.mkdir(parents=True, exist_ok=True)
    (out / CORE_FILE).write_text(json.dumps(report.core, indent=1))
    (out / VALIDATION_FILE).write_text(json.dumps(asdict(report), indent=1))
    return report

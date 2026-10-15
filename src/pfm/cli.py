"""`pfm` command-line interface (SPEC §4.1). Paths default to the repo layout in CLAUDE.md."""

import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from pfm import __version__

app = typer.Typer(help="Forget-Me-Now experiment harness.", no_args_is_help=True)

AGENT_IMPORT_PATH = "pfm.agent.harbor_agent:PfmAgent"
TASKS_DIR = Path("tasks")
UPSTREAM_DIR = Path(".cache/swe-interact")
BUILD_DIR = Path("build/harbor")
VALIDATION_DIR = Path("build/validation")
"""Validated core tests and reports; never touched by convert (which rebuilds BUILD_DIR/<id>)."""


@app.callback()
def main() -> None:
    """Forget-Me-Now experiment harness."""


@app.command()
def version() -> None:
    """Print the pfm version."""
    typer.echo(__version__)


@app.command("fetch-upstream")
def fetch_upstream_cmd(
    dest: Annotated[Path, typer.Option(help="Checkout location")] = UPSTREAM_DIR,
) -> None:
    """Fetch SWE-Interact at the pinned commit."""
    from pfm.convert import UPSTREAM_SHA, fetch_upstream

    typer.echo(f"{fetch_upstream(dest)} @ {UPSTREAM_SHA}")


@app.command()
def convert(
    task_id: str,
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    upstream: Annotated[Path, typer.Option(help="Upstream checkout root")] = UPSTREAM_DIR,
    out: Annotated[Path, typer.Option()] = BUILD_DIR,
    control: Annotated[bool, typer.Option(help="No-revision control (ADR-0013)")] = False,
) -> None:
    """Build a single-step Harbor task from tasks/<task_id>."""
    from pfm.convert import convert_task

    typer.echo(convert_task(tasks_dir / task_id, upstream, out, control))


@app.command("validate-task")
def validate_task_cmd(
    task_id: str,
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    upstream: Annotated[Path, typer.Option(help="Upstream checkout root")] = UPSTREAM_DIR,
    out: Annotated[Path, typer.Option()] = BUILD_DIR,
    validation: Annotated[Path, typer.Option()] = VALIDATION_DIR,
) -> None:
    """Check in Docker that probes discriminate gold from each xprime patch."""
    from pfm.validate import validate_task

    report = validate_task(tasks_dir / task_id, upstream, out, validation)
    for unit, tests in report.core.items():
        typer.echo(f"core[{unit}]: {len(tests)} tests")
    typer.echo(f"variant rewards: {report.variants}")
    for w in report.warnings:
        typer.echo(f"WARNING: {w}")
    for e in report.errors:
        typer.echo(f"ERROR: {e}", err=True)
    typer.echo("OK" if report.ok else "FAILED")
    raise typer.Exit(0 if report.ok else 1)


def harbor_command(
    task_path: Path,
    *,
    arm: str,
    jobs_dir: Path,
    model: str | None = None,
    provider: str | None = None,
    fake_model_script: Path | None = None,
    ledger_path: Path | None = None,
    env_file: Path | None = None,
    seed: int = 0,
    gold_path: Path | None = None,
    config_path: Path | None = None,
    agent_import_path: str = AGENT_IMPORT_PATH,
) -> list[str]:
    """The `harbor run` invocation for one task, arm, and seed (SPEC §4). One attempt per call:
    the seed is passed explicitly because arms of a seed share an extraction (ADR-0006)."""
    harbor = Path(sys.executable).with_name("harbor")
    cmd = [str(harbor if harbor.exists() else "harbor"), "run", "-p", str(task_path)]
    cmd += ["-a", agent_import_path, "-e", "docker", "-o", str(jobs_dir), "--yes"]
    cmd += ["-k", "1", "--ak", f"arm={arm}", "--ak", f"seed={seed}"]
    if model:
        cmd += ["-m", model]
    if provider:
        cmd += ["--ak", f"provider={provider}"]
    if fake_model_script:
        cmd += ["--ak", f"fake_model_script={fake_model_script.resolve()}"]
    if ledger_path:
        cmd += ["--ak", f"ledger_path={ledger_path.resolve()}"]
    if gold_path:
        cmd += ["--ak", f"gold_path={gold_path.resolve()}"]
    if config_path:
        cmd += ["--ak", f"config={config_path.resolve()}"]
    if env_file and env_file.exists():
        cmd += ["--env-file", str(env_file)]
    return cmd


@app.command()
def run(
    task_id: str,
    arm: Annotated[str, typer.Option(help="full | summary | pin_all | living_spec | oracle")],
    model: Annotated[str | None, typer.Option(help="OpenRouter model id")] = None,
    provider: Annotated[str | None, typer.Option(help="Pinned OpenRouter provider(s)")] = None,
    seeds: Annotated[int, typer.Option(help="Noise seeds 0..N-1, one Harbor trial each")] = 1,
    control: Annotated[
        bool, typer.Option(help="No-revision control, full arm only (ADR-0013)")
    ] = False,
    fake_model_script: Annotated[Path | None, typer.Option(help="$0 scripted model")] = None,
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    upstream: Annotated[Path, typer.Option()] = UPSTREAM_DIR,
    build: Annotated[Path, typer.Option()] = BUILD_DIR,
    jobs_dir: Annotated[Path, typer.Option()] = Path("runs/jobs"),
) -> None:
    """Convert a task and run one Harbor trial per seed with PfmAgent (budget-guarded)."""
    from pfm.convert import convert_task

    if control and arm != "full":
        raise typer.BadParameter("the no-revision control runs in the full arm only (ADR-0013)")
    task_path = convert_task(tasks_dir / task_id, upstream, build, control)
    gold_path = tasks_dir / task_id / "gold.yaml" if arm == "oracle" else None  # host-side only
    code = 0
    for seed in range(seeds):
        cmd = harbor_command(
            task_path,
            arm=arm,
            jobs_dir=jobs_dir,
            model=model,
            provider=provider,
            fake_model_script=fake_model_script,
            env_file=Path(".env"),
            seed=seed,
            gold_path=gold_path,
        )
        typer.echo(" ".join(cmd))
        code = max(code, subprocess.run(cmd).returncode)
    raise typer.Exit(code)


@app.command()
def score(
    trial_dirs: list[Path],
    task_id: Annotated[str, typer.Option(help="Task id under tasks/")],
    tasks_dir: Annotated[Path, typer.Option()] = TASKS_DIR,
    validation: Annotated[Path, typer.Option()] = VALIDATION_DIR,
    out: Annotated[Path, typer.Option(help="CSV output")] = Path("runs/events.csv"),
) -> None:
    """Score Harbor trial directories into an events CSV, using the validated core tests."""
    from pfm.scoring import CORE_FILE, score_trial, write_events

    core = validation / task_id / CORE_FILE
    if not core.is_file():
        # Unvalidated core globs can include tests that encode a scored rule (ADR-0012).
        raise typer.BadParameter(f"{core} not found: run `pfm validate-task {task_id}` first")
    events = [e for t in trial_dirs for e in score_trial(t, tasks_dir / task_id, core)]
    write_events(events, out)
    missing = sum(e.outcome == "missing" for e in events)
    typer.echo(f"{len(events)} events ({missing} missing) -> {out}")

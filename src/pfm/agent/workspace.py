"""The project as a second memory: snapshots and the cleaning intervention (pivot experiment).

At every scripted compaction point, before compacting:

- `snapshot`: record the agent's changes to the project (git status, the diff against the base
  commit, and the content of new files). Used to measure which requirements the agent had written
  into the project before its history was compressed.
- `scrub` (only when `RunConfig.scrub_workspace`): remove what the agent wrote for itself rather
  than what it was asked to build: its new test files, notes and docs, and scratch scripts outside
  the project's packages; tracked test files it edited go back to the base commit. Source code
  inside the project's packages stays. Compiled files and test-tool caches (`__pycache__`, `.pyc`,
  `.pytest_cache`, ...) go too, and so does everything the agent created in the scratch dir
  (`/tmp`): agents recover deleted tests by decompiling `.pyc` files and re-read tests kept in
  `/tmp` (#105). Whatever is removed is logged.

Both run inside the task container through Harbor, never through the agent's own command path.
"""

SNAPSHOT_CAP_CHARS = 2_000_000
PER_FILE_CAP_BYTES = 20_000

SNAPSHOT_SCRIPT = f"""
git -c core.quotepath=off status --porcelain=v1
echo '=== DIFF AGAINST BASE ==='
git -c core.quotepath=off diff HEAD
echo '=== NEW FILES ==='
git -c core.quotepath=off ls-files --others --exclude-standard | while IFS= read -r f; do
  echo "--- $f"
  head -c {PER_FILE_CAP_BYTES} -- "$f"
  echo
done
"""

SCRATCH_DIR = "/tmp"
SCRATCH_LIST = f"ls -A {SCRATCH_DIR}"
"""Run by the harness before the first turn; its output is the scratch baseline."""
CACHE_DIRS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis")


def scrub_script(scratch_baseline: list[str] | None, scratch: str = SCRATCH_DIR) -> str:
    """The cleaning script. `scratch_baseline` lists the scratch dir's entries before the run
    started (kept); every other entry is the agent's and is deleted. Without a baseline the
    scratch dir is left alone and that is logged."""
    values = {"@BASELINE@": scratch_baseline, "@SCRATCH@": scratch, "@CACHES@": list(CACHE_DIRS)}
    script = _SCRUB
    for marker, value in values.items():
        script = script.replace(marker, repr(value))  # Python literals, safe for any file name
    return script


_SCRUB = r"""
python3 - <<'PFM_SCRUB'
import os, re, shutil, subprocess
TEST = re.compile(r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$")
NOTE = re.compile(r"\.(md|txt|rst)$", re.I)
def git(*args):
    return subprocess.run(["git", "-c", "core.quotepath=off", *args],
                          capture_output=True, text=True).stdout.splitlines()
done = []
for f in git("diff", "--name-only", "HEAD"):
    if TEST.search(f):
        subprocess.run(["git", "checkout", "HEAD", "--", f], capture_output=True)
        done.append("restored " + f)
for f in git("ls-files", "--others", "--exclude-standard"):
    d = os.path.dirname(f)
    in_package = bool(d) and os.path.exists(os.path.join(d, "__init__.py"))
    if TEST.search(f) or NOTE.search(f) or not in_package:
        try:
            os.remove(f)
            done.append("deleted " + f)
        except OSError as e:
            done.append(f"failed {f}: {e}")
caches, pyc = 0, 0
for d, dirs, files in os.walk(".", topdown=True):
    dirs[:] = [x for x in dirs if x != ".git"]
    for x in [x for x in dirs if x in @CACHES@]:
        shutil.rmtree(os.path.join(d, x), ignore_errors=True)
        dirs.remove(x)
        caches += 1
    for x in files:
        if x.endswith((".pyc", ".pyo")):
            os.remove(os.path.join(d, x))
            pyc += 1
done.append(f"deleted {caches} cache dirs, {pyc} stray .pyc files")
baseline, scratch = @BASELINE@, @SCRATCH@
if baseline is None:
    done.append("scratch not cleaned: no baseline")
else:
    for x in sorted(set(os.listdir(scratch)) - set(baseline)):
        p = os.path.join(scratch, x)
        try:
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
            done.append("deleted " + p)
        except OSError as e:
            done.append(f"failed {p}: {e}")
print("\n".join(done))
PFM_SCRUB
"""

"""The project as a second memory: snapshots and the cleaning intervention (pivot experiment).

At every scripted compaction point, before compacting:

- `snapshot`: record the agent's changes to the project (git status, the diff against the base
  commit, and the content of new files). Used to measure which requirements the agent had written
  into the project before its history was compressed.
- `scrub` (only when `RunConfig.scrub_workspace`): remove what the agent wrote for itself rather
  than what it was asked to build: its new test files, notes and docs, and scratch scripts outside
  the project's packages; tracked test files it edited go back to the base commit. Source code
  inside the project's packages stays. Whatever is removed is logged.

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

SCRUB_SCRIPT = r"""
python3 - <<'PFM_SCRUB'
import os, re, subprocess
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
print("\n".join(done))
PFM_SCRUB
"""

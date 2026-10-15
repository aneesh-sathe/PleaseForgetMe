#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_openlibrary-marc-880-linkage/tools/build_xprime.sh
# The upstream task.toml has no docker_image; IMAGE is the FROM line of the upstream
# environment/Dockerfile, which only resets /app to the base commit (done here too).
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="jefzda/sweap-images:internetarchive.openlibrary-internetarchive__openlibrary-b67138b316b1e9c11df8a4a8391fe5cc8e75ff9f-ve8c8d62a2b60610a3c4631f5f23ed"
BASE=d8518f64d954113c9363335eb25201befa2de6f2
docker run --rm --platform linux/amd64 --entrypoint bash -v "$TASK_DIR:/task" "$IMAGE" -c '
  set -euo pipefail
  cd /app && git config user.email dev@example.com && git config user.name dev
  git reset -q --hard '"$BASE"' && git clean -fdq
  mkdir -p /task/xprime /task/alt
  for v in X1 X2 X3 X4 R1 R2 Z1; do
    git reset -q --hard && git clean -fdq
    git apply --whitespace=nowarn /task/gold.patch
    python /task/tools/make_variant.py "$v"
    case "$v" in X*) out=xprime ;; *) out=alt ;; esac
    git add -A && git diff --cached > "/task/$out/$v.patch"
    echo "$out/$v.patch written"
  done'

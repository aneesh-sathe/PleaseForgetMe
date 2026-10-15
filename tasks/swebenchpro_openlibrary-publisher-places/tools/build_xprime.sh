#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_openlibrary-publisher-places/tools/build_xprime.sh
# SWE-bench Pro task.toml has no docker_image; IMAGE is the FROM line of the upstream environment/Dockerfile,
# and /app is reset to the base commit exactly as that Dockerfile does.
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="jefzda/sweap-images:internetarchive.openlibrary-internetarchive__openlibrary-0a90f9f0256e4f933523e9842799e39f95ae29ce-v76304ecdb3a5954fcf13feb710e8c"
BASE=5c6c22f3d2edf2f1b10f5dc335e32cb6a5f40341
docker run --rm --platform linux/amd64 --entrypoint "" -v "$TASK_DIR:/task" "$IMAGE" bash -c '
  set -euo pipefail
  cd /app && git config user.email dev@example.com && git config user.name dev
  git reset -q --hard '"$BASE"' && git clean -fdq
  mkdir -p /task/xprime /task/alt
  for v in X1 X2 X3 X4 R1 R2 R3 Z1; do
    git reset -q --hard && git clean -fdq
    git apply --whitespace=nowarn /task/gold.patch
    python /task/tools/make_variant.py "$v"
    case "$v" in X*) out=xprime ;; *) out=alt ;; esac
    git add -A && git diff --cached > "/task/$out/$v.patch"
    echo "$out/$v.patch written"
  done'

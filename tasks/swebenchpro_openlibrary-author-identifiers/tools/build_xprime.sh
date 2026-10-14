#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_openlibrary-author-identifiers/tools/build_xprime.sh
# SWE-bench Pro task.toml has no docker_image; IMAGE is the FROM line of the upstream environment/Dockerfile,
# and /app is reset to the base commit exactly as that Dockerfile does.
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="jefzda/sweap-images:internetarchive.openlibrary-internetarchive__openlibrary-4b7ea2977be2747496ba792a678940baa985f7ea-v0f5aece3601a5b4419f7ccec1dbda"
BASE=86d9b8a203cab5bc446614f3cbffd77b4751084a
docker run --rm --entrypoint "" -v "$TASK_DIR:/task" "$IMAGE" bash -c '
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

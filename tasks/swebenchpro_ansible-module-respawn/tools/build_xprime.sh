#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_ansible-module-respawn/tools/build_xprime.sh
# IMAGE is the FROM image of the upstream environment/Dockerfile (already at the base commit); its
# entrypoint is bash, so the script is passed as bash arguments.
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="jefzda/sweap-images:ansible.ansible-ansible__ansible-4c5ce5a1a9e79a845aff4978cfeb72a0d4ecf7d6-v1055803c3a812189a1133297f7f5468579283f86"
docker run --rm --platform linux/amd64 --entrypoint bash -v "$TASK_DIR:/task" "$IMAGE" -c '
  set -euo pipefail
  cd /app && git config user.email dev@example.com && git config user.name dev
  mkdir -p /task/xprime /task/alt
  for v in X1 X2 X3 X4 R1 R2 Z1; do
    git reset -q --hard && git clean -fdq
    git apply --whitespace=nowarn /task/gold.patch
    python /task/tools/make_variant.py "$v"
    case "$v" in X*) out=xprime ;; *) out=alt ;; esac
    git add -A && git diff --cached > "/task/$out/$v.patch"
    echo "$out/$v.patch written"
  done'

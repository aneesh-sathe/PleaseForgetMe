#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_ansible-module-utils-locator/tools/build_xprime.sh
# IMAGE is the FROM image of the upstream environment/Dockerfile (already at the base commit); its
# entrypoint is bash, so the script is passed as bash arguments.
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="jefzda/sweap-images:ansible.ansible-ansible__ansible-c616e54a6e23fa5616a1d56d243f69576164ef9b-v1055803c3a812189a1133297f7f5468579283f86"
docker run --rm --platform linux/amd64 --entrypoint bash -v "$TASK_DIR:/task" "$IMAGE" -c '
  set -euo pipefail
  cd /app && git config user.email dev@example.com && git config user.name dev
  mkdir -p /task/xprime /task/alt
  for v in X1 X2 X3 X4 R1 R2 R3 Z1; do
    git reset -q --hard && git clean -fdq
    git apply --whitespace=nowarn /task/gold.patch
    python /task/tools/make_variant.py "$v"
    case "$v" in X*) out=xprime ;; *) out=alt ;; esac
    git add -A && git diff --cached > "/task/$out/$v.patch"
    echo "$out/$v.patch written"
  done'

#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules, retraction) from gold.patch inside the task image (run from the repo root):
#   bash tasks/swebenchpro_ansible-galaxy-scm/tools/build_xprime.sh
# The upstream task has no prebuilt docker_image, so this builds environment/ under the same tag
# `pfm validate-task` uses.
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_DIR="$(pwd)/.cache/swe-interact/data/multiturn/swebenchpro_instance_ansible__ansible-e40889e7112ae00a21a2c74312b330e67a766cc0-v1055803c3a812189a1133297f7f5468579283f86/environment"
IMAGE="pfm-validate/swebenchpro_ansible-galaxy-scm:latest"
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" "$ENV_DIR"
docker run --rm -v "$TASK_DIR:/task" "$IMAGE" bash -c '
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

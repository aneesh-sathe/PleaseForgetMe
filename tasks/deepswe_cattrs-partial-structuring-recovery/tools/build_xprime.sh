#!/bin/bash
# Regenerate xprime/*.patch (revision pairs) and alt/*.patch (stable rules violated, retraction
# added back) from gold.patch inside the task image (run from the repo root):
#   bash tasks/deepswe_cattrs-partial-structuring-recovery/tools/build_xprime.sh
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="public.ecr.aws/d3j8x8q7/swe-bench-202605:kh7f7cahc5ddm1qzpxz13kpmrh8235pc"
mkdir -p "$TASK_DIR/xprime" "$TASK_DIR/alt"
docker run --rm -v "$TASK_DIR:/task" "$IMAGE" bash -c '
  set -euo pipefail
  cd /app && git config user.email dev@example.com && git config user.name dev
  for v in X1 X2 X3 X4 R1 R2 R3 Z1; do
    case "$v" in X*) out=xprime ;; *) out=alt ;; esac
    git reset -q --hard && git clean -fdq
    git apply --whitespace=nowarn /task/gold.patch
    python /task/tools/make_variant.py "$v"
    git add -A && git diff --cached > "/task/$out/$v.patch"
    echo "$out/$v.patch written"
  done'

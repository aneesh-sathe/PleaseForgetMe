#!/bin/bash
# Regenerate xprime/*.patch and alt/*.patch from gold.patch inside the task image (run from the
# repo root):
#   bash tasks/deepswe_kombu-single-active-consumer-priority/tools/build_xprime.sh
set -euo pipefail
TASK_DIR="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="public.ecr.aws/d3j8x8q7/swe-bench-202605:kh71vrtr4b1jj5vavv6aybnvjd83pcar"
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

#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export CANVAS_BASE_URL="${CANVAS_BASE_URL:-https://oc.sjtu.edu.cn}"

if [ -f "${INSTANCE_DIR}/.env.canvas" ]; then
  set -a
  . "${INSTANCE_DIR}/.env.canvas"
  set +a
fi

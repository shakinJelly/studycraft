#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -f "${INSTANCE_DIR}/.env.lark" ]; then
  set -a
  . "${INSTANCE_DIR}/.env.lark"
  set +a
fi

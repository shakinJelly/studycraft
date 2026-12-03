#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${INSTANCE_DIR}/.venv"
CONFIG_PATH="${INSTANCE_DIR}/config.json"
WORKSPACE_PATH="${INSTANCE_DIR}/workspace"

. "${INSTANCE_DIR}/load_deepseek_env.sh"
. "${INSTANCE_DIR}/load_lark_env.sh"
. "${INSTANCE_DIR}/load_canvas_env.sh"

if [ ! -x "${VENV_DIR}/bin/nanobot" ]; then
  echo "nanobot 尚未安装，请先运行 ${INSTANCE_DIR}/setup.sh"
  exit 1
fi

exec "${VENV_DIR}/bin/nanobot" gateway --config "${CONFIG_PATH}" --workspace "${WORKSPACE_PATH}" "$@"

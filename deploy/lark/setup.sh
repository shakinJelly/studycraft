#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${INSTANCE_DIR}/../.." && pwd)"
VENV_DIR="${INSTANCE_DIR}/.venv"

if ! command -v uv >/dev/null 2>&1; then
  echo "未找到 uv。请先执行 brew install uv。"
  exit 1
fi

if [ ! -d "${VENV_DIR}" ]; then
  uv venv --python 3.12 "${VENV_DIR}"
fi

uv pip install --python "${VENV_DIR}/bin/python" -e "${REPO_ROOT}[browser]"
"${VENV_DIR}/bin/python" "${INSTANCE_DIR}/bootstrap.py"

echo
echo "初始化完成。"
echo "可先执行：${INSTANCE_DIR}/run_status.sh"
echo "启动 WebUI/Gateway：${INSTANCE_DIR}/run_gateway.sh"

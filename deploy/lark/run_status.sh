#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${INSTANCE_DIR}/.venv"
CONFIG_PATH="${INSTANCE_DIR}/config.json"

. "${INSTANCE_DIR}/load_deepseek_env.sh"

if [ ! -x "${VENV_DIR}/bin/nanobot" ]; then
  echo "nanobot 尚未安装，请先运行 ${INSTANCE_DIR}/setup.sh"
  exit 1
fi

exec "${VENV_DIR}/bin/python" -c '
from pathlib import Path
import sys

from nanobot.cli.commands import status
from nanobot.config.loader import set_config_path

set_config_path(Path(sys.argv[1]).expanduser().resolve())
status()
' "${CONFIG_PATH}" "$@"

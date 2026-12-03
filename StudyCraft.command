#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo '请先按照 README 的「本地运行」说明安装 Python 依赖。'
  echo '当前项目路径：'
  pwd
  exit 1
fi

exec .venv/bin/python scripts/start_local.py "$@"

#!/usr/bin/env bash
set -euo pipefail

INSTANCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -n "${DEEPSEEK_API_KEY:-}" ]; then
  export DEEPSEEK_API_KEY
  return 0 2>/dev/null || exit 0
fi

if [ -f "${INSTANCE_DIR}/.env.deepseek" ]; then
  set -a
  . "${INSTANCE_DIR}/.env.deepseek"
  set +a
fi

if [ -n "${DEEPSEEK_API_KEY:-}" ]; then
  export DEEPSEEK_API_KEY
  return 0 2>/dev/null || exit 0
fi

SECRET_FILE="${DEEPSEEK_SECRET_FILE:-}"

if [ -z "${SECRET_FILE}" ]; then
  echo "未设置 DEEPSEEK_API_KEY。可复制 .env.deepseek.example 为 .env.deepseek 后填写。" >&2
  exit 1
fi

if [ ! -f "${SECRET_FILE}" ]; then
  echo "未找到 DeepSeek 密钥文件：${SECRET_FILE}" >&2
  exit 1
fi

DEEPSEEK_API_KEY="$(grep -Eo 'sk-[A-Za-z0-9]+' "${SECRET_FILE}" | head -n 1 || true)"

if [ -z "${DEEPSEEK_API_KEY}" ]; then
  echo "未能从 ${SECRET_FILE} 中解析出 DeepSeek API Key。" >&2
  exit 1
fi

export DEEPSEEK_API_KEY

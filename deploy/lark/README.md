# 本地 Feishu/Lark 实例

此目录提供与默认 `~/.nanobot` 隔离的 setup、bootstrap、Gateway 和 status 工作流。它同时支持：

- nanobot 原生 Feishu Channel：飞书消息直接进入 Agent。
- 官方 `lark-cli` CLI App：Agent 主动读取飞书数据。
- 可选 Canvas 环境与工作区 Skill。

它不是独立 CLI 聊天入口。

## 前置条件

- Apple Silicon macOS 与 Python 3.12。
- uv、Node.js/npm，以及 `npm install -g @larksuite/cli`。
- DeepSeek API Key；按需准备 Feishu 应用凭证和 Canvas Token。

## 初始化

```bash
cd /path/to/gcbot/deploy/lark
cp .env.deepseek.example .env.deepseek
cp .env.lark.example .env.lark
cp .env.canvas.example .env.canvas  # 可选
chmod 600 .env.deepseek .env.lark .env.canvas
./setup.sh
./run_status.sh
./run_gateway.sh --verbose
```

本地 `.env.*`、`.venv/`、`config.json`、`.lark-home/` 和运行状态均被 Git 忽略。不要提交密钥、Cookie 或 Access Token。

`setup.sh` 使用 uv 创建独立 Python 3.12 环境，源码安装当前仓库，运行 `bootstrap.py`，并注册 `feishu -> lark-cli-nanobot`。已有 `config.json` 不会被覆盖。

## 环境文件

`.env.deepseek`：

```bash
DEEPSEEK_API_KEY=replace-with-your-key
```

`.env.lark` 可包含原生 Channel 凭证和隔离的 Lark CLI profile：

```bash
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=replace-with-your-secret
NANOBOT_LARK_PROFILE=nanobot-personal
NANOBOT_LARK_HOME=/path/to/gcbot/deploy/lark/.lark-home
```

`.env.canvas`（可选）：

```bash
CANVAS_BASE_URL=https://oc.sjtu.edu.cn
CANVAS_ACCESS_TOKEN=replace-with-your-token
```

## 隔离 Lark CLI 登录

```bash
mkdir -p "$NANOBOT_LARK_HOME"
HOME="$NANOBOT_LARK_HOME" lark-cli profile add \
  --name "$NANOBOT_LARK_PROFILE" \
  --app-id <APP_ID> \
  --app-secret-stdin
./lark-cli-nanobot auth login --recommend
```

不要执行 `lark-cli profile use`，否则会切换系统默认 profile。需要 IM、搜索或联系人数据时，在飞书开放平台授予对应只读权限，并用 wrapper 重新增量授权。

## 原生 Feishu Channel

在本目录生成的 `config.json` 中配置：

```json
{
  "channels": {
    "websocket": { "enabled": true },
    "feishu": {
      "enabled": true,
      "appId": "${FEISHU_APP_ID}",
      "appSecret": "${FEISHU_APP_SECRET}",
      "allowFrom": ["ou_your_open_id"],
      "groupPolicy": "mention",
      "streaming": false,
      "domain": "feishu"
    }
  }
}
```

飞书应用需要开启 Bot、订阅长连接事件 `im.message.receive_v1`、授予消息收发权限并发布版本。流式卡片还需 `cardkit:card:write`。建议仅将自己的 open_id 放入 `allowFrom`；`["*"]` 只用于明确的公开测试。

## 输出

- 独立配置：`config.json`
- 独立工作区：`workspace/`
- CLI App 状态：`cli-apps/installed.json`
- 生成的 Skill：`workspace/skills/cli-app-feishu/SKILL.md`

更完整的 Channel、配对与 Docker 说明见 [`docs/clients-and-channels.md`](../../docs/clients-and-channels.md) 和 [`docs/deployment.md`](../../docs/deployment.md)。

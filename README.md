# StudyCraft — Zhicong Hong

让学生用一句话创建自己的学习工具。输入需求，AI 生成可操作的网页；继续对话修改，随时恢复旧版本，学习数据自动保存。

基于 [gcbot](https://github.com/shakinJelly/gcbot) 的独立源码副本，复用 Python AgentRunner 和 DeepSeek Provider，新增隔离的应用生成模式与 React 工作台。示例按钮只填写需求，应用代码由 DeepSeek 实际生成。

![StudyCraft 工作台](docs/images/task-workspace.png)

## 体验

在线体验：[StudyCraft](https://studycraft-production.up.railway.app)。本地体验：<http://127.0.0.1:8765>。源码：[shakinJelly/studycraft](https://github.com/shakinJelly/studycraft)。

1. 点击「学习任务清单」，再点击「开始创造」。
2. 在右侧添加两项任务，完成其中一项，并切换筛选。
3. 输入「改成蓝色主题，加上剩余任务数」。新版本保留已有任务。
4. 打开「版本」，恢复第一版。界面回退，学习数据保留，第二版仍可再选。
5. 新建项目，选择「复习闪卡」，验证另一个真实生成的应用。

线上运行在 Railway Free，空闲后会休眠，首次访问可能稍慢；免费额度耗尽时服务会暂停。

无需注册。项目属于当前浏览器的匿名身份，刷新页面和服务重启后仍可继续。清除 Cookie、关闭无痕窗口、换浏览器或超过 30 天未访问，会失去原身份的访问凭据；当前没有账号找回功能。

## 本地运行

这台已准备好的 Mac：双击项目目录中的 **StudyCraft.command**，启动后会自动打开浏览器。保留弹出的终端窗口；按 Control+C 停止服务。再次双击会打开正在运行的服务，不会重复启动。也可以在终端运行：

```bash
./StudyCraft.command
```

首次在另一台电脑安装时，再按下面的步骤准备依赖。

需要 Python 3.12、[uv](https://docs.astral.sh/uv/)、Bun 1.3.12，以及 DeepSeek API Key。Apple Silicon 使用原生 arm64 工具即可，无需 Docker。

```bash
git clone https://github.com/shakinJelly/studycraft.git
cd studycraft
cp .env.example .env
# 编辑 .env，仅在这里填写 DEEPSEEK_API_KEY
NANOBOT_SKIP_WEBUI_BUILD=1 uv sync --locked --python 3.12 --extra dev
cd webui
bun install --frozen-lockfile
bun run build:studycraft
cd ..
uv run python -m nanobot gateway --builder
```

打开 <http://127.0.0.1:8765>。没有 Key 时仍能打开工作台，生成入口会明确提示未配置。默认模型为 `deepseek-flash`，默认生成超时 180 秒。修改前端后重新构建并刷新。

本地数据保存在 `.studycraft/`：SQLite 保存项目、对话、版本、生成任务和应用数据；`devices.json` 保存匿名身份的凭据摘要。这些文件和 `.env` 均不进入 Git。

始终使用同一个浏览器和 `127.0.0.1` 地址访问；`localhost` 是另一个 Cookie 身份。关闭页面不会删除已保存的数据。需要备份时，先停止服务，再复制整个 `.studycraft/` 目录。应用在本机运行，点击生成时仍会调用 DeepSeek 并消耗模型额度。

## 实现边界

| 已实现 | 当前不包含 |
| --- | --- |
| 一句话生成、对话修改、真实 Agent 工具调用 | 生成后端或安装任意 npm 包 |
| 自包含 HTML/CSS/JavaScript 隔离预览 | 学校平台、外部 API 和个人账号接入 |
| 自动保存、版本历史、恢复、断线重连 | 生成应用的独立发布、跨设备账号同步 |
| 匿名用户隔离、失败保留上一版、调用限额 | 多实例部署、自动语义测试与代码自动修复 |

生成页面只能通过 `studyApp.loadState()` / `saveState()` 访问当前项目的数据。预览没有同源权限，CSP 禁止网络访问；公开服务不启动原学习助手的 Shell、集成和管理接口。模型仍可能生成逻辑错误，可通过对话修正；完整 HTML 校验不等于功能正确性证明。

## 部署与验证

[Railway / Render 部署说明](docs/STUDYCRAFT_DEPLOY.md) · [工程设计与协议](docs/STUDYCRAFT_ARCHITECTURE.md) · [笔试说明](docs/SUBMISSION.md) · [验收记录](docs/VERIFICATION.md)

```bash
uv run ruff check nanobot/ tests/builder
uv run pytest tests/builder tests/config tests/cli/test_commands.py tests/agent/test_runner_tool_execution.py -q
cd webui
bun run lint
bun x vitest run src/studycraft
bun run build:studycraft
```

GitHub Actions 运行以上检查，并构建 Docker 镜像、验证无密钥启动与 `/health`。本地没有 Docker 时，以 CI 的镜像检查为准。

## 来源与许可证

源自 `shakinJelly/gcbot`，源码快照 commit `da64b879f6d7c0e57f89549bf3359a868fb7bfd4`。新仓库从干净源码创建，不包含上游 Git 历史、凭据或运行数据。保留 [MIT LICENSE](LICENSE) 和 [第三方声明](THIRD_PARTY_NOTICES.md)。StudyCraft 新增实现与产品设计：Zhicong Hong。

原学习助手仍保留在源码中，使用不带 `--builder` 的命令运行；其说明见 [上游 README](docs/UPSTREAM_README.md)。该模式不是公开 Demo 的部署入口。

# StudyCraft 部署与运维

## Railway（本次部署）

使用已有 Docker 镜像，单实例、一个 0.5 GB Volume。免费账号无需绑卡；额度耗尽会暂停服务。新账号试用额度的有效期、账号外网限制和免费计划额度以控制台及 [官方说明](https://docs.railway.com/pricing/free-plan) 为准。上线后必须真实调用 DeepSeek，确认账号允许访问模型接口。

1. 从公开 GitHub 仓库 `shakinJelly/studycraft` 创建服务，分支为 `main`，根目录留空。
2. 按 [变量模板](../deploy/studycraft/.env.railway.example) 设置变量。`RAILWAY_DOCKERFILE_PATH=deploy/studycraft/Dockerfile` 指定构建入口；`PORT=8765`。
3. 添加一个 0.5 GB Volume，挂载 `/var/data/studycraft`。设置 `RAILWAY_RUN_UID=0`，启动脚本只初始化该目录的写权限，随后切换为 uid 1000 运行服务。
4. 在服务端设置 `DEEPSEEK_API_KEY`，不要把真实值放入 Git、前端或构建参数。
5. Generate Domain，端口 8765；将 `STUDYCRAFT_PUBLIC_ORIGIN` 设置为这个完整 HTTPS 地址（不含结尾斜杠和路径）。
6. Healthcheck Path 设置 `/health`，单副本。部署后执行 [验收清单](VERIFICATION.md)，包括重启后的数据保存和第二浏览器身份隔离。

后续更新：先推送 GitHub，再在 Railway 控制台重新部署，或在已关联项目的目录运行 `railway redeploy --from-source --yes`。本次通过官方 CLI 从公开仓库拉取部署；未额外安装 GitHub 仓库自动部署权限。

只使用 Trial / Free，不开通 Hobby 或自动充值。免费服务休眠后的首次访问可能稍慢。评估期间保留服务和磁盘，定期查看剩余额度；试用期结束前检查计划状态并备份。

配置采用服务变量与控制台设置：Railway 已废弃新服务使用 `railway.json` / `railway.toml` 的旧流程，因此本项目不新增这些文件。参考 [Dockerfile](https://docs.railway.com/builds/dockerfiles)、[Volume](https://docs.railway.com/volumes)、[配置迁移说明](https://docs.railway.com/config-as-code)。

## Render（备用付费方案）

仓库根目录的 `render.yaml` 声明一个 Docker Web Service，使用新入口 `deploy/studycraft/Dockerfile`。单实例部署，1 GB 持久化磁盘挂载 `/var/data/studycraft`；前端、HTTP 和 WebSocket 共用 HTTPS 域名。不能部署为没有持久化磁盘的免费服务，否则重启或发布后数据会丢失。

1. 将本仓库连接至 Render，按 Blueprint 创建服务。
2. 选择 Singapore，`0.5c-512mb` 套餐，1 GB 磁盘。本次配置页面显示服务 $7/月 + 磁盘 $0.25/月，合计 $7.25/月。后续部署仍需核对不超过每月 15 美元；如报价变化，先降低范围或停止创建。
3. 将 `DEEPSEEK_API_KEY` 配置为服务端 secret。
4. 将 `STUDYCRAFT_PUBLIC_ORIGIN` 设为服务的完整 HTTPS Origin，例如 `https://studycraft-zhicong-hong.onrender.com`，不要附加路径。
5. 部署后访问 `/health`，再执行 [验收清单](VERIFICATION.md)。Render 提供 `PORT`，程序自动读取。

不要使用原来的 `deploy/docker/Dockerfile` 或不带 `--builder` 的 gateway 命令发布这个公共 Demo。

## 预算控制

- 本次 Railway 托管仅使用免费额度；不创建付费订阅。Render 备用方案需要另行选择。
- 模型：预付最多 $5，不开启自动充值。代码不会购买额度或开启自动充值。
- 每个匿名身份默认 20 次/UTC 日，全站 100 次/UTC 日；失败也计次。
- 全站同时最多 2 次生成，每位访客最多 1 次，每次超时 180 秒。
- 默认月预算 $5。后端按 Flash 高峰价估算已完成用量，每个未完成或失败任务保留 $0.25，启动新生成前再预留 $0.25；达到上限后停止新调用，已有工具仍可使用。

费用估算不替代 DeepSeek 账单。估算使用 input $0.30/M tokens、output $1.20/M tokens，缓存输入也按全价计；价格变化需要更新费率。此版本将模型限制为 `deepseek-flash`，防止切到更贵的模型后预算规则失效。参考 [DeepSeek 官方价格](https://api-docs.deepseek.com/quick_start/pricing/)。

匿名额度不是强反滥用系统：清除 Cookie 可以获得新身份，因此还设置全局预算、每日限额、每小时身份注册限额和身份总数上限。更广泛公开推广前应增加人机校验、IP 限流和监控。

## 数据、重启与备份

持久化目录必须同时保留 `studycraft.sqlite3` 和 `devices.json`。丢失身份文件会使原浏览器无法访问项目；不要只备份数据库。SQLite 正在运行时使用 SQLite backup API 或平台一致性快照，不要只复制主数据库而漏掉 WAL。恢复时停服务，恢复整个身份与数据集合，并确保服务用户可读写。

生成期间重启服务会使该任务中断，已有代码版本和学习数据保留。当前不支持多实例同时访问这套本地文件存储；持久化磁盘也会限制无中断部署能力。单实例适合此次原型，扩展时再迁移到托管数据库和共享身份存储。

没有设置自动数据清理、备份计划或管理员面板；部署者应在评估结束后手动删除不再需要的数据和付费服务。

## 本地 Docker

```bash
docker build -f deploy/studycraft/Dockerfile -t studycraft .
docker run --rm -p 8765:8765 --env-file .env -e PORT=8765 \
  -e STUDYCRAFT_HOST=0.0.0.0 -e STUDYCRAFT_DATA_DIR=/var/data/studycraft \
  -v studycraft-data:/var/data/studycraft studycraft
```

镜像默认用 uid 1000 普通用户运行。绑定宿主机目录时需赋予该用户写权限；Railway 以 uid 0 启动时，入口初始化专用目录后自动降权为 uid 1000。默认前端随镜像构建，不在启动阶段联网安装依赖。

官方文档：[Docker](https://render.com/docs/docker)、[持久化磁盘](https://render.com/docs/disks)、[Blueprint 配置](https://render.com/docs/blueprint-spec)。

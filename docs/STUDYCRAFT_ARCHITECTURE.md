# StudyCraft 工程设计

## 一次生成如何完成

```mermaid
sequenceDiagram
    participant U as React 工作台
    participant G as Builder Gateway
    participant A as AgentRunner / DeepSeek
    participant D as SQLite
    participant P as 隔离 iframe
    U->>G: builder.generate（项目 + 请求 ID + 需求）
    G->>D: 检查归属、额度、并发；记录 run 和对话
    G-->>U: run_id + running
    G->>A: 当前代码 + 最近对话 + submit_app 工具
    A-->>G: 真实生成进度
    G-->>U: project_id + run_id + 状态事件
    A->>G: submit_app(title, html, summary)
    G->>G: 完整文档与自包含资源校验
    G->>D: 事务保存 revision、摘要、active_revision
    G-->>U: completed
    U->>P: 已完成的代码 + 存储 SDK + CSP
    P->>U: loadState / saveState 消息
    U->>G: 绑定当前项目的状态请求
    G->>D: 检查归属与数据版本；读写状态
```

生成器只注册 `submit_app`。没有 Shell、文件访问、浏览器、个人集成或管理工具，也不实例化原来的个人 AgentLoop。工具提交仅暂存代码，整个有界 AgentRunner 成功结束后才发布版本。失败、超时和不完整输出不会替换旧应用。

使用原有 WebSocket 技术栈、身份注册和短期连接凭据；通过 `gateway --builder` 启动独立适配器，原 gateway 协议不变。新的匿名公共入口与原来的管理员服务分开运行，避免把个人助手的权限带进 Demo。

## 数据与并发

- `projects`：归属身份、标题、当前代码版本。
- `revisions`：不可变完整 HTML、序号、摘要。
- `messages`：用户需求、生成说明、恢复记录。
- `runs`：请求去重键、状态、错误、token 用量。
- `app_states`：独立 JSON 学习数据与递增版本。

SQLite WAL + 事务适合单实例 Demo。恢复只改变 `active_revision`，不删除后续版本，也不改 `app_states`。SDK 串行发送保存请求，后端以版本号做比较更新；另一标签页的旧数据会被拒绝，提示刷新，避免静默覆盖。

每个项目、每位访客最多一个生成任务，全局默认同时两个。相同请求 ID 重发返回原任务；不匹配的重复 ID 拒绝。刷新和断线不自动重复调用模型，而是重新读取项目快照。重启时遗留的 running 任务变为 interrupted。客户端重连不需要用户重新登录。

## 匿名身份与预览边界

首次 `/webui/bootstrap` 自动建立普通用户，长期凭据置于 HttpOnly、SameSite=Strict Cookie；生产 HTTPS 添加 Secure。服务端只保存凭据摘要。每次连接换取 60 秒一次性 WebSocket token，连接必须来自配置的精确 Origin。所有项目、版本和数据操作都先按身份检查归属。

iframe 的 `sandbox="allow-scripts allow-forms"` 不包含 `allow-same-origin`、弹窗或顶层导航许可。`allow-forms` 允许页面的本地提交事件；CSP 的 `form-action 'none'` 仍禁止表单导航。CSP 禁止外部脚本、网络、框架和远程图片，只允许内联代码与样式、data/blob 图片。

消息桥检查 iframe 窗口对象、opaque origin `null`、随机通道、操作类型和请求格式。项目 ID 由父页面绑定，不接受子页面指定的项目 ID。子页面只得到当前项目 JSON，得不到平台 Cookie、连接 token 或模型 Key。64 KB 数据上限防止无界写入；输出 HTML 上限 60 KB。HTML 静态校验是辅助，浏览器 sandbox/CSP 才是执行边界。

这不是通用不可信代码计算平台：恶意或错误 JavaScript 仍可能耗用当前标签页 CPU。下一步应加入执行资源控制、自动浏览器烟测与错误修复，再考虑开放更多权限。

## WebSocket 协议

请求都包含 `type`、`request_id`；除列表与创建外还包含 `project_id`。服务端返回 `builder.result`（`data`）或 `builder.error`（`code`、`message`），均回传请求 ID。

| type | 额外字段 | 结果 |
| --- | --- | --- |
| builder.projects.list | 无 | 项目列表 |
| builder.projects.create | title | 项目快照 |
| builder.projects.get | 无 | 项目、当前代码、对话、版本、最近任务 |
| builder.generate | prompt | run_id、status |
| builder.revisions.restore | revision_id | 新快照 |
| builder.state.load | 无 | data、version |
| builder.state.save | data、version | 新 version |

事件：`builder.ready`、`builder.project.updated`、`builder.generation.status/delta/completed/failed`。生成事件携带项目和任务 ID。示例请求：

```json
{"type":"builder.generate","request_id":"unique-client-id","project_id":"owned-project-id","prompt":"做一个学习任务清单"}
```

## 复用与新增

| 复用 | 新增 |
| --- | --- |
| AgentRunner、Hook、ToolRegistry | AppGenerator、submit_app、HTML 校验与学生场景提示 |
| DeepSeek OpenAICompatProvider | 有界生成流程、状态事件、失败保护 |
| DeviceRegistry、GatewayTokenStore | 普通匿名身份 bootstrap、独立 HTTP/WS 入口 |
| Python CLI、React/TypeScript、Vite | SQLite 模型、工作台、存储桥、代码/版本视图 |

代码集中在 `nanobot/builder/` 与 `webui/src/studycraft/`，避免改动 AgentRunner 核心。前端使用独立构建模式，避免与原工作台的手动分包形成循环依赖。

## 界面复用

StudyCraft 直接引入 gcbot 的 `globals.css`，复用 HSL 颜色变量、侧栏背景、工作台背景和输入框样式。新建项目采用居中的需求输入布局；项目打开后展示对话与应用预览，手机使用标签切换。工作台保留 StudyCraft 自身标识。

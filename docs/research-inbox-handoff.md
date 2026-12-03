# Research Inbox 信息洪流交接文档

## 1. 交接目标

当前版本已经在 `#/new` 上完成一套纯前端、合成数据驱动的 Research Inbox 闭环，用于验证以下产品体验：

1. 大量历史消息通过信息洪流被收集、清洗、理解并结构化。
2. 结构化结果落到可继续工作的 Inbox、Topics、Timeline 和 Todo，而不是停留在展示动画。
3. Todo 可以由 gcbot 模拟执行，也可以由用户本地完成或提交完成说明。
4. 有写回能力的任务可以模拟回写 GitHub、飞书或 Canvas。
5. 后续消息以静默同步批次进入，用户主动查看时才播放增量信息洪流。

这一阶段不会读取真实账号、调用真实 Agent 或写入外部渠道。所有消息、执行过程、结果引用和回写状态均为模拟数据，并在界面中持续标注。

## 2. 当前产品行为

### 2.1 首次进入

- `#/new` 始终展示 Research Inbox；已有消息的会话仍使用原普通聊天界面。
- 首次进入自动播放 180 条、21 天的科研群聊历史，完整动画时长为 12 秒。
- 播放经过 `collecting -> cleaning -> understanding -> structuring -> settled` 五个阶段。
- 播放结束后收为双栏工作台：左侧管理消息和结构化证据，右侧管理 Todo。
- `prefers-reduced-motion` 用户会直接进入完整结果，避免高速位移动画。

### 2.2 增量同步

合成仓库按固定顺序提供三个确定性批次：

| 批次 | 消息数 | 主要内容 |
| --- | ---: | --- |
| GitHub | 8 | Bug 复现、修复、PR 和复核任务 |
| Canvas | 6 | 截止日期、rubric 和课程提交任务 |
| 飞书 | 9 | 组会决策、行动项和展示安排 |

- “立即同步”只在后台导入下一个批次，并提示“新增 N 条”，不会打断当前操作。
- 用户点击更新提示后播放 6 秒增量信息洪流。
- 所有批次消费后同步结果为 0；“重置演示”可恢复初始状态。
- 自动同步默认关闭，可选 30 分钟、1 小时、6 小时或每天。
- 页面重新打开时若已超过 `nextSyncAt`，最多补一次同步，不追赶多个错过周期。
- 合成阶段的定时器仅在页面打开时生效，不承诺浏览器关闭后的后台运行。

### 2.3 Inbox 和 Todo

- 左侧包含 Inbox、Topics、Timeline 三个标签页。
- 消息可按飞书、Canvas、论文、GitHub/实验来源筛选，并展示讨论、资料、决策、任务、截止事项和实验六种语义类别。
- 消息详情保留来源证据，并可用可编辑标题和截止时间加入 Todo。
- Todo 状态为 `open | running | completed | failed`。
- 回写状态独立为 `none | writing | synced | failed`。
- 用户直接勾选只改变本地状态，不触发回写。
- “提交并完成”要求填写完成说明；只有声明了 `writebackKind` 的任务才执行模拟回写。
- “交给 gcbot”依次模拟分析、执行、验证、回写和自动完成。
- 执行失败时任务保持未完成并允许重试；回写失败时任务保持完成，仅回写状态失败并允许重试。
- 已回写任务重新打开时仅改变本地状态，不模拟撤销外部结果。

## 3. 代码结构

### 3.1 组件入口

- `webui/src/components/thread/ResearchWorkspace.tsx`
  - 将 Research Inbox 放入原空白会话工作区。
  - 移除了首页四个大号快捷操作卡片。
  - 原四个科研 Prompt 仍由蓝虎助手菜单触发，接口保持兼容。
- `webui/src/components/thread/ResearchInformationFlow.tsx`
  - 负责播放状态机、筛选、消息详情、双栏工作台、同步提示和 Todo 交互。
  - 组件只依赖 `ResearchFlowRepository`，不直接访问 fixture 或 localStorage。
- `webui/src/components/thread/ThreadViewport.tsx`
  - 空白会话的输入框被拆为独立 sticky dock，长工作台和手机窄屏下仍保持可见。

### 3.2 数据和领域类型

- `webui/src/components/thread/research-demo-data.ts`
  - 定义消息、成员、主题、任务、时间线、批次和播放阶段类型。
  - 保存 180 条初始消息和 8/6/9 三个增量批次。
  - fixture 为静态、确定性数据，不使用运行时随机数。
  - 初始播放常量为 12 秒，增量播放常量为 6 秒。

### 3.3 Repository 边界

- `webui/src/components/thread/research-flow-repository.ts`
  - `ResearchFlowRepository` 是 UI 与数据/执行层之间的异步接口。
  - `SyntheticResearchFlowRepository` 是当前合成实现。
  - UI 使用默认单例，但测试可以注入独立 repository。

当前接口覆盖：

- 加载快照和完成首次播放。
- 立即同步、读取未查看批次和标记批次已查看。
- 更新自动同步周期。
- 从消息新增 Todo、本地切换完成状态。
- 运行任务、提交并完成、重试回写。
- 重置合成演示。

后续真实实现应优先保持这些产品语义，具体 HTTP/WebSocket 传输格式可以重新设计。

## 4. 本地持久化

合成状态保存于：

```text
nanobot.webui.researchFlowDemo.v1
```

持久状态包括：

- 数据版本。
- 首次播放是否完成。
- 已导入批次和未查看批次。
- 最后同步和下次同步时间。
- 自动同步设置。
- Todo、执行阶段、完成说明和回写状态。

解析失败、版本不兼容或字段损坏时会恢复初始合成状态，不读取或修改聊天、设置和凭据。调整持久字段时必须升级版本并明确迁移策略，不能静默复用不兼容结构。

## 5. 下一阶段：真实接入建议

### 5.1 推荐边界

建议新增服务端 repository/API 适配器，而不是让 React 组件直接调用飞书、Canvas 或 GitHub：

```text
ResearchInformationFlow
        |
ResearchFlowRepository
        |
Gateway Research Inbox API
        |
Feishu / Canvas / GitHub adapters + AgentRunner + persisted jobs
```

前端可以保留 `ResearchFlowSnapshot` 的产品概念，但真实系统至少还需要：

- 服务端分页游标、外部事件 ID 和来源租户/账号 ID。
- 幂等导入键，避免轮询和 Webhook 重复入库。
- 原始证据权限、脱敏状态和可追溯引用。
- 服务端任务版本或乐观锁，防止多端覆盖。
- 执行 job ID、阶段事件、取消和超时语义。
- 回写 idempotency key、外部引用和可审计错误信息。
- 用户确认、授权范围和渠道写权限检查。

### 5.2 飞书历史消息

- 真实群聊导入应位于 `nanobot/channels/feishu.py` 邻近的专用适配层，不要膨胀核心 Agent loop。
- 区分“实时消息通道”和“历史同步任务”；两者共享规范化消息模型，但生命周期不同。
- 使用消息 ID、群 ID、thread/reply 关系和更新时间构建幂等键。
- 回写前验证机器人是否仍在群内、是否拥有对应回复权限，并保留外部消息引用。

### 5.3 Canvas

- Canvas 账号、课程、作业和公告应先在服务端规范化为 Inbox 事件。
- 截止时间必须携带原时区并在 UI 层本地化，不能只存展示字符串。
- 作业提交属于高影响写操作，应要求显式确认，并记录提交版本和回执。

### 5.4 GitHub 和 gcbot 执行

- GitHub task 应保存 repository、issue/PR、base/head SHA 和权限上下文。
- gcbot 执行应复用 `AgentRunner`/工具层并以后台 job 暴露阶段事件，不要在浏览器模拟定时器上直接接真实执行。
- commit、push 和 PR 创建应分别记录结果；只有验证成功且回写完成后，Todo 才自动进入完成状态。
- 真实失败应保留机器可读错误码和用户可读说明，避免仅映射成一个 `failed` 布尔值。

### 5.5 Heartbeat/Cron

- 真实自动同步应接入 Gateway/Cron，并将 `nextSyncAt` 和执行租约保存在服务端。
- 前端负责配置和展示，不承担关闭浏览器后的调度责任。
- 每次同步必须可重入、可幂等，并限制单次补偿窗口，继续避免“批次风暴”。

## 6. 测试与验收

核心回归测试位于：

```text
webui/src/tests/research-workspace.test.tsx
```

覆盖内容包括：

- 180 条初始数据及三个固定增量批次。
- 12 秒首次播放和 6 秒增量播放。
- 静默同步、批次耗尽和重置。
- 自动同步周期、到期最多补一次。
- 来源筛选、语义类别和消息加入 Todo。
- 本地完成、用户提交、gcbot 执行、失败与重试边界。
- localStorage 恢复和损坏回退。
- reduced-motion 和蓝虎 Prompt 兼容。

提交前在 Apple Silicon macOS / Bun 环境运行：

```bash
cd webui
bun install --frozen-lockfile
bun run lint
bun run test
bun run build
```

本次交接时的结果为：31 个测试文件、396 项测试全部通过，生产构建通过。Vite 仍会提示项目已有的 markdown chunk 循环引用和主 chunk 超过 500 kB，这些警告不是本功能引入的运行阻断。

## 7. 已知限制

- 没有真实飞书、Canvas、GitHub 拉取或写回。
- 没有真实 Agent 执行、服务端任务队列或跨设备状态同步。
- 合成自动同步只在页面打开期间运行。
- 本地时间字段是演示展示数据，不应直接作为真实渠道 schema。
- 除英语和简体中文外，新 Inbox 文案目前使用英语兜底，后续可以补充人工本地化。
- 当前一次渲染只展示有限代表消息，180 条总量由计数器体现；真实历史浏览需要服务端分页或虚拟列表。

## 8. 接手检查清单

1. 先在 `#/new` 点击“重置演示”，完整体验首次导入、增量同步和三种 Todo 完成路径。
2. 在替换 repository 前，为真实响应建立 contract tests，避免 UI 与传输层重新耦合。
3. 明确真实数据保留、脱敏、删除和审计策略后，再导入真实群聊历史。
4. 所有真实渠道写操作都增加显式授权、幂等键和用户可见回执。
5. 保持已有聊天 WebSocket、飞书实时通道、Mobile/PWA 构建和蓝虎 Prompt 行为兼容。


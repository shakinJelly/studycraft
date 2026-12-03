export type ResearchDemoSource = "feishu" | "canvas" | "paper" | "github";

export type ResearchMessageCategory =
  | "discussion"
  | "resource"
  | "decision"
  | "task"
  | "deadline"
  | "experiment";

export type ResearchDemoMessageType = "text" | "file" | "image" | "system";

export interface DemoResearchMember {
  id: string;
  name: string;
  role: string;
  tone: "blue" | "cyan" | "gold" | "green" | "rose" | "violet";
}

export interface DemoResearchAttachment {
  name: string;
  kind: "document" | "image" | "code" | "link";
}

export interface DemoResearchMessage {
  id: string;
  createdAt: string;
  authorId: string;
  messageType: ResearchDemoMessageType;
  source: ResearchDemoSource;
  category: ResearchMessageCategory;
  content: string;
  replyTo?: string;
  threadId?: string;
  attachments?: DemoResearchAttachment[];
  featured?: boolean;
}

export interface DemoResearchTopic {
  id: string;
  title: string;
  summary: string;
  relatedMessageIds: string[];
}

export interface DemoResearchTask {
  id: string;
  title: string;
  owner: string;
  due: string;
  status: "done" | "active" | "pending";
  source: ResearchDemoSource;
  writebackKind?: "github_pr" | "feishu_reply" | "canvas_submission";
  relatedMessageIds: string[];
}

export interface DemoResearchMilestone {
  id: string;
  date: string;
  title: string;
  description: string;
  relatedMessageIds: string[];
}

export interface DemoResearchResults {
  topics: DemoResearchTopic[];
  tasks: DemoResearchTask[];
  timeline: DemoResearchMilestone[];
}

export interface DemoResearchDataset {
  projectName: string;
  chatName: string;
  dateRange: string;
  members: DemoResearchMember[];
  messages: DemoResearchMessage[];
  results: DemoResearchResults;
}

export interface DemoResearchBatch {
  id: string;
  label: string;
  dateRange: string;
  messages: DemoResearchMessage[];
  results: DemoResearchResults;
}

export type InformationFlowPhase =
  | "collecting"
  | "cleaning"
  | "understanding"
  | "structuring"
  | "settled"
  | "paused";

export const RESEARCH_FLOW_TOTAL_MS = 12_000;
export const RESEARCH_FLOW_INCREMENTAL_TOTAL_MS = 6_000;
export const RESEARCH_FLOW_COLLECTING_END_MS = 5_500;
export const RESEARCH_FLOW_CLEANING_END_MS = 7_500;
export const RESEARCH_FLOW_UNDERSTANDING_END_MS = 9_500;

const MEMBERS: DemoResearchMember[] = [
  { id: "lin", name: "林老师", role: "课题负责人", tone: "blue" },
  { id: "zhou", name: "周博士", role: "Agent 架构", tone: "violet" },
  { id: "chen", name: "陈同学", role: "检索与评测", tone: "cyan" },
  { id: "liu", name: "刘同学", role: "论文与数据", tone: "green" },
  { id: "zhao", name: "赵同学", role: "工程实现", tone: "gold" },
  { id: "sun", name: "孙同学", role: "产品与组会记录", tone: "rose" },
];

const FEATURED_MESSAGES: DemoResearchMessage[] = [
  {
    id: "featured-01",
    createdAt: "2026-06-02T09:12:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "discussion",
    content: "这轮先解决科研信息分散的问题：飞书里的决策、Canvas 的截止日期和论文笔记必须能汇到同一个上下文。",
    threadId: "kickoff",
    featured: true,
  },
  {
    id: "featured-02",
    createdAt: "2026-06-02T10:35:00+08:00",
    authorId: "sun",
    messageType: "file",
    source: "feishu",
    category: "resource",
    content: "上传了项目启动会记录，里面有第一版范围和负责人。",
    attachments: [{ name: "科研Agent-启动会纪要.docx", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-03",
    createdAt: "2026-06-03T08:20:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "canvas",
    category: "deadline",
    content: "Canvas：CS6120 Research Proposal 截止时间更新为 6 月 18 日 23:59。",
    featured: true,
  },
  {
    id: "featured-04",
    createdAt: "2026-06-03T14:08:00+08:00",
    authorId: "zhou",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "建议先做统一 ResearchItem，再让 Agent 从消息、课程和论文中提取 topic、task、evidence，避免每个来源单独建模。",
    replyTo: "featured-01",
    threadId: "kickoff",
    featured: true,
  },
  {
    id: "featured-05",
    createdAt: "2026-06-04T11:26:00+08:00",
    authorId: "liu",
    messageType: "file",
    source: "paper",
    category: "resource",
    content: "这篇 Generative Agents 的 memory stream 和 reflection 机制可以作为长期科研记忆的参考。",
    attachments: [{ name: "Generative-Agents.pdf", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-06",
    createdAt: "2026-06-05T16:42:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "task",
    content: "已推送 research-item schema 和 Feishu normalizer，PR #42 等大家看字段命名。",
    attachments: [{ name: "github.com/lab/research-agent/pull/42", kind: "code" }],
    featured: true,
  },
  {
    id: "featured-07",
    createdAt: "2026-06-06T09:18:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "feishu",
    category: "task",
    content: "评测不能只看摘要质量，我准备加 source attribution、task recall 和 deadline accuracy 三组指标。",
    featured: true,
  },
  {
    id: "featured-08",
    createdAt: "2026-06-06T15:30:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "组会决定：先打通“历史群聊 → 主题/任务/时间线”，知识图谱放到真实关系数据稳定以后。",
    replyTo: "featured-07",
    threadId: "meeting-01",
    featured: true,
  },
  {
    id: "featured-09",
    createdAt: "2026-06-08T10:05:00+08:00",
    authorId: "chen",
    messageType: "file",
    source: "paper",
    category: "resource",
    content: "补了一份 RAG 评测综述，重点标了 groundedness 和 context relevance 的定义。",
    attachments: [{ name: "RAG-evaluation-notes.md", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-10",
    createdAt: "2026-06-09T13:40:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "canvas",
    category: "resource",
    content: "Canvas：本周 Lecture 8 新增 Agent Memory 与 Human-in-the-loop 阅读材料。",
    attachments: [{ name: "Lecture-8-Agent-Memory.pdf", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-11",
    createdAt: "2026-06-10T17:12:00+08:00",
    authorId: "zhao",
    messageType: "image",
    source: "github",
    category: "experiment",
    content: "批量导入 180 条消息时出现顺序错乱，截图里同一 thread 的 reply 被拆散了。",
    attachments: [{ name: "thread-order-regression.png", kind: "image" }],
    featured: true,
  },
  {
    id: "featured-12",
    createdAt: "2026-06-10T18:03:00+08:00",
    authorId: "zhou",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "根因是按接收时间排序，历史导入必须使用 create_time，并在相同时间下用 message_id 稳定排序。",
    replyTo: "featured-11",
    threadId: "bug-thread-order",
    featured: true,
  },
  {
    id: "featured-13",
    createdAt: "2026-06-11T09:47:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "task",
    content: "排序修复已合并，新增 deterministic fixture，重复播放的数据顺序现在一致。",
    attachments: [{ name: "commit 81e6a2f", kind: "code" }],
    replyTo: "featured-11",
    featured: true,
  },
  {
    id: "featured-14",
    createdAt: "2026-06-12T11:20:00+08:00",
    authorId: "liu",
    messageType: "text",
    source: "paper",
    category: "discussion",
    content: "论文证据卡建议保留页码和原文片段，否则“理解不足”的推荐很难让用户信服。",
    featured: true,
  },
  {
    id: "featured-15",
    createdAt: "2026-06-12T15:52:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "task",
    content: "任务确认：陈同学周一前交评测结果，赵同学完成动画性能检查，孙同学整理 Demo 剧本。",
    threadId: "meeting-02",
    featured: true,
  },
  {
    id: "featured-16",
    createdAt: "2026-06-13T10:11:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "脱敏规则需要在导入阶段完成：姓名映射为角色，邮箱和学号直接删除，原始数据不进入 Git。",
    replyTo: "featured-15",
    featured: true,
  },
  {
    id: "featured-17",
    createdAt: "2026-06-14T14:24:00+08:00",
    authorId: "sun",
    messageType: "file",
    source: "feishu",
    category: "resource",
    content: "我把三周事件整理成项目 Timeline，能看到需求、实验失败、修复和交付节点。",
    attachments: [{ name: "research-agent-timeline.csv", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-18",
    createdAt: "2026-06-15T08:30:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "canvas",
    category: "deadline",
    content: "Canvas 提醒：Research Proposal 距离截止还有 3 天，rubric 要求包含 ethics statement。",
    featured: true,
  },
  {
    id: "featured-19",
    createdAt: "2026-06-16T12:56:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "feishu",
    category: "experiment",
    content: "首轮结果：任务召回率 0.86，截止日期准确率 0.94；主要错误来自跨 thread 的隐含负责人。",
    featured: true,
  },
  {
    id: "featured-20",
    createdAt: "2026-06-17T09:36:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "experiment",
    content: "发现 memory recall 在切换项目后会带入旧课题摘要，已经补了 project scope 回归测试。",
    attachments: [{ name: "issue #58 · memory scope leak", kind: "code" }],
    featured: true,
  },
  {
    id: "featured-21",
    createdAt: "2026-06-17T15:04:00+08:00",
    authorId: "zhou",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "scope 修复后建议把每条推荐都附上“为什么”和来源消息，前端不要只展示结论。",
    replyTo: "featured-20",
    featured: true,
  },
  {
    id: "featured-22",
    createdAt: "2026-06-18T10:15:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "最终评审：首页保留信息洪流，但播放后必须落到可执行任务和 Timeline，不能一直做装饰动画。",
    threadId: "final-review",
    featured: true,
  },
  {
    id: "featured-23",
    createdAt: "2026-06-20T16:18:00+08:00",
    authorId: "sun",
    messageType: "file",
    source: "feishu",
    category: "task",
    content: "Demo checklist 已更新：信息洪流 12 秒、支持跳过和重播、手机端改为单列。",
    attachments: [{ name: "demo-checklist.md", kind: "document" }],
    featured: true,
  },
  {
    id: "featured-24",
    createdAt: "2026-06-22T18:00:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "feishu",
    category: "decision",
    content: "里程碑完成：跨平台科研 Agent 第一版进入展示验收。",
    featured: true,
  },
];

const BACKGROUND_TEMPLATES: Array<{
  source: ResearchDemoSource;
  messageType: ResearchDemoMessageType;
  category: ResearchMessageCategory;
  content: string;
}> = [
  { source: "feishu", messageType: "text", category: "experiment", content: "同步一下今天的实验进度，晚些时候把结论补到组会文档。" },
  { source: "feishu", messageType: "text", category: "discussion", content: "这个结论需要补充原始消息引用，避免摘要脱离上下文。" },
  { source: "canvas", messageType: "system", category: "resource", content: "Canvas 课程模块有更新，请检查阅读材料和作业要求。" },
  { source: "paper", messageType: "text", category: "resource", content: "补充了一篇相关论文，方法部分和我们的 memory pipeline 很接近。" },
  { source: "github", messageType: "text", category: "experiment", content: "CI 已通过，前端 fixture 与后端 schema 的字段保持一致。" },
  { source: "feishu", messageType: "text", category: "task", content: "收到，我把负责人和截止日期确认后再更新任务卡。" },
  { source: "github", messageType: "text", category: "experiment", content: "本地回归没有复现，可能和消息排序或缓存状态有关。" },
  { source: "paper", messageType: "file", category: "resource", content: "上传了一份阅读笔记，标记了可以复用的评测指标。" },
  { source: "feishu", messageType: "text", category: "discussion", content: "明天组会重点讨论数据来源、用户确认和隐私边界。" },
  { source: "canvas", messageType: "system", category: "deadline", content: "Canvas 提醒：本周阅读反馈尚未提交。" },
  { source: "feishu", messageType: "text", category: "decision", content: "先保持最小闭环，知识图谱等关系数据稳定后再做。" },
  { source: "github", messageType: "text", category: "task", content: "刚修复了移动端卡片溢出，麻烦在窄屏再看一次。" },
];

function buildBackgroundMessages(): DemoResearchMessage[] {
  const start = Date.parse("2026-06-02T08:00:00+08:00");
  return Array.from({ length: 156 }, (_, index) => {
    const template = BACKGROUND_TEMPLATES[index % BACKGROUND_TEMPLATES.length];
    const author = MEMBERS[index % MEMBERS.length];
    const createdAt = new Date(start + index * 2.85 * 60 * 60 * 1000).toISOString();
    return {
      id: `background-${String(index + 1).padStart(3, "0")}`,
      createdAt,
      authorId: author.id,
      messageType: template.messageType,
      source: template.source,
      category: template.category,
      content: template.content,
      threadId: index % 7 === 0 ? `background-thread-${Math.floor(index / 7)}` : undefined,
      attachments: template.messageType === "file"
        ? [{ name: `reading-note-${String(index + 1).padStart(3, "0")}.md`, kind: "document" }]
        : undefined,
    };
  });
}

const RESULTS: DemoResearchResults = {
  topics: [
    {
      id: "topic-unification",
      title: "跨平台信息统一",
      summary: "用统一 ResearchItem 串联飞书、Canvas、论文和代码证据。",
      relatedMessageIds: ["featured-01", "featured-04", "featured-06"],
    },
    {
      id: "topic-memory",
      title: "科研记忆与边界",
      summary: "长期记忆必须按项目隔离，并保留可追溯来源。",
      relatedMessageIds: ["featured-05", "featured-20", "featured-21"],
    },
    {
      id: "topic-evaluation",
      title: "可验证的 Agent 评测",
      summary: "以来源归因、任务召回和截止日期准确率衡量价值。",
      relatedMessageIds: ["featured-07", "featured-09", "featured-19"],
    },
    {
      id: "topic-workflow",
      title: "从信息到行动",
      summary: "信息洪流最终沉淀为主题、负责人明确的任务与时间线。",
      relatedMessageIds: ["featured-08", "featured-17", "featured-22"],
    },
  ],
  tasks: [
    {
      id: "task-schema",
      title: "完成 ResearchItem schema",
      owner: "周博士 / 赵同学",
      due: "06/06",
      status: "done",
      source: "github",
      writebackKind: "github_pr",
      relatedMessageIds: ["featured-04", "featured-06"],
    },
    {
      id: "task-evaluation",
      title: "提交三项核心评测结果",
      owner: "陈同学",
      due: "06/16",
      status: "done",
      source: "feishu",
      writebackKind: "feishu_reply",
      relatedMessageIds: ["featured-07", "featured-19"],
    },
    {
      id: "task-privacy",
      title: "落实历史消息脱敏规则",
      owner: "陈同学",
      due: "06/17",
      status: "active",
      source: "feishu",
      writebackKind: "feishu_reply",
      relatedMessageIds: ["featured-16"],
    },
    {
      id: "task-performance",
      title: "完成动画与移动端性能检查",
      owner: "赵同学",
      due: "06/20",
      status: "active",
      source: "github",
      writebackKind: "github_pr",
      relatedMessageIds: ["featured-15", "featured-23"],
    },
    {
      id: "task-demo",
      title: "整理最终 Demo 剧本",
      owner: "孙同学",
      due: "06/22",
      status: "pending",
      source: "feishu",
      writebackKind: "feishu_reply",
      relatedMessageIds: ["featured-17", "featured-23"],
    },
  ],
  timeline: [
    {
      id: "milestone-kickoff",
      date: "06/02",
      title: "项目启动",
      description: "确认跨平台科研信息整理的最小闭环。",
      relatedMessageIds: ["featured-01", "featured-02"],
    },
    {
      id: "milestone-schema",
      date: "06/06",
      title: "统一数据模型",
      description: "ResearchItem schema 与首个 normalizer 完成。",
      relatedMessageIds: ["featured-04", "featured-06", "featured-08"],
    },
    {
      id: "milestone-regression",
      date: "06/10",
      title: "历史顺序回归",
      description: "发现 thread 顺序问题并定位稳定排序方案。",
      relatedMessageIds: ["featured-11", "featured-12"],
    },
    {
      id: "milestone-fix",
      date: "06/11",
      title: "导入链路修复",
      description: "确定性 fixture 与排序回归测试落地。",
      relatedMessageIds: ["featured-13"],
    },
    {
      id: "milestone-eval",
      date: "06/16",
      title: "首轮评测",
      description: "任务召回率和截止日期准确率达到展示目标。",
      relatedMessageIds: ["featured-19"],
    },
    {
      id: "milestone-review",
      date: "06/22",
      title: "展示验收",
      description: "信息洪流、结构化结果与 Demo 剧本完成。",
      relatedMessageIds: ["featured-22", "featured-23", "featured-24"],
    },
  ],
};

const GITHUB_INCREMENT_MESSAGES: DemoResearchMessage[] = [
  {
    id: "increment-github-01",
    createdAt: "2026-06-23T09:08:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "task",
    content: "Issue #71：移动端切换来源筛选后，消息卡片会保留上一个分类的高度，需要补一个回归修复。",
    attachments: [{ name: "issue #71 · stale card height", kind: "code" }],
    featured: true,
  },
  {
    id: "increment-github-02",
    createdAt: "2026-06-23T09:32:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "github",
    category: "experiment",
    content: "已在 390px viewport 复现，Canvas → GitHub 连续切换时高度没有重新测量。",
    replyTo: "increment-github-01",
    threadId: "issue-71",
    featured: true,
  },
  {
    id: "increment-github-03",
    createdAt: "2026-06-23T10:05:00+08:00",
    authorId: "zhou",
    messageType: "text",
    source: "github",
    category: "decision",
    content: "修复只调整卡片布局状态，不改筛选数据；测试覆盖两次连续切换和 reduced-motion。",
    replyTo: "increment-github-01",
    threadId: "issue-71",
    featured: true,
  },
  {
    id: "increment-github-04",
    createdAt: "2026-06-23T11:26:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "experiment",
    content: "本地补丁通过 lint 和 focused test，准备创建 PR。",
    replyTo: "increment-github-01",
    threadId: "issue-71",
    featured: true,
  },
  {
    id: "increment-github-05",
    createdAt: "2026-06-23T13:18:00+08:00",
    authorId: "sun",
    messageType: "image",
    source: "github",
    category: "resource",
    content: "补了修复前后的手机端截图，方便 PR review 对比。",
    attachments: [{ name: "issue-71-mobile-comparison.png", kind: "image" }],
    featured: true,
  },
  {
    id: "increment-github-06",
    createdAt: "2026-06-23T14:02:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "github",
    category: "task",
    content: "请赵同学提交修复 PR，并请陈同学检查筛选与键盘操作是否一起通过。",
    threadId: "issue-71",
    featured: true,
  },
  {
    id: "increment-github-07",
    createdAt: "2026-06-23T16:40:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "github",
    category: "task",
    content: "PR #73 已创建，等待移动端与无障碍复核。",
    attachments: [{ name: "pull request #73", kind: "code" }],
    featured: true,
  },
  {
    id: "increment-github-08",
    createdAt: "2026-06-23T17:12:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "github",
    category: "experiment",
    content: "CI 已通过，键盘焦点和筛选切换回归均正常。",
    replyTo: "increment-github-07",
    featured: true,
  },
];

const CANVAS_INCREMENT_MESSAGES: DemoResearchMessage[] = [
  {
    id: "increment-canvas-01",
    createdAt: "2026-06-24T08:00:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "canvas",
    category: "deadline",
    content: "Canvas：Agent Evaluation Report 截止时间为 6 月 26 日 23:59。",
    featured: true,
  },
  {
    id: "increment-canvas-02",
    createdAt: "2026-06-24T08:01:00+08:00",
    authorId: "sun",
    messageType: "file",
    source: "canvas",
    category: "resource",
    content: "评分 rubric 已更新：必须包含 groundedness、task recall 和 error analysis。",
    attachments: [{ name: "evaluation-report-rubric.pdf", kind: "document" }],
    featured: true,
  },
  {
    id: "increment-canvas-03",
    createdAt: "2026-06-24T09:14:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "canvas",
    category: "task",
    content: "报告数据已经齐全，我负责补 error analysis 和引用页码。",
    featured: true,
  },
  {
    id: "increment-canvas-04",
    createdAt: "2026-06-24T10:32:00+08:00",
    authorId: "liu",
    messageType: "text",
    source: "canvas",
    category: "discussion",
    content: "建议把失败案例按跨 thread、负责人缺失和截止日期歧义三类组织。",
    featured: true,
  },
  {
    id: "increment-canvas-05",
    createdAt: "2026-06-24T15:18:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "canvas",
    category: "decision",
    content: "报告先按 rubric 最小要求提交，扩展实验放到附录，不推迟截止时间。",
    featured: true,
  },
  {
    id: "increment-canvas-06",
    createdAt: "2026-06-25T11:05:00+08:00",
    authorId: "chen",
    messageType: "file",
    source: "canvas",
    category: "task",
    content: "Agent Evaluation Report 草稿已完成，可以进行最终检查并提交 Canvas。",
    attachments: [{ name: "agent-evaluation-report.pdf", kind: "document" }],
    featured: true,
  },
];

const FEISHU_INCREMENT_MESSAGES: DemoResearchMessage[] = [
  {
    id: "increment-feishu-01",
    createdAt: "2026-06-26T09:00:00+08:00",
    authorId: "sun",
    messageType: "file",
    source: "feishu",
    category: "resource",
    content: "本周组会纪要已上传，重点是下一阶段真实数据接入的边界。",
    attachments: [{ name: "weekly-meeting-0626.md", kind: "document" }],
    featured: true,
  },
  {
    id: "increment-feishu-02",
    createdAt: "2026-06-26T09:12:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "真实飞书历史和 Canvas 同步接口交给下一阶段，当前先验证 Inbox 与 Todo 闭环。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-03",
    createdAt: "2026-06-26T09:24:00+08:00",
    authorId: "zhou",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "前端只依赖 repository 接口，真实适配器不应改动组件状态机。",
    replyTo: "increment-feishu-02",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-04",
    createdAt: "2026-06-26T09:38:00+08:00",
    authorId: "zhao",
    messageType: "text",
    source: "feishu",
    category: "task",
    content: "我负责整理 repository 接口说明和状态迁移约束。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-05",
    createdAt: "2026-06-26T09:52:00+08:00",
    authorId: "chen",
    messageType: "text",
    source: "feishu",
    category: "task",
    content: "我负责整理真实数据接入所需的验收样例，但本轮不实现接口。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-06",
    createdAt: "2026-06-26T10:08:00+08:00",
    authorId: "liu",
    messageType: "text",
    source: "feishu",
    category: "discussion",
    content: "消息分类需要保留来源证据，不能只保存 AI 生成的任务标题。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-07",
    createdAt: "2026-06-26T10:20:00+08:00",
    authorId: "sun",
    messageType: "text",
    source: "feishu",
    category: "deadline",
    content: "接口说明和验收样例统一在 6 月 29 日前完成。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-08",
    createdAt: "2026-06-26T11:04:00+08:00",
    authorId: "lin",
    messageType: "text",
    source: "feishu",
    category: "decision",
    content: "确认：自动回写只对声明了 writebackKind 的任务开放。",
    threadId: "meeting-0626",
    featured: true,
  },
  {
    id: "increment-feishu-09",
    createdAt: "2026-06-26T11:30:00+08:00",
    authorId: "sun",
    messageType: "system",
    source: "feishu",
    category: "task",
    content: "组会行动项已同步到 Research Inbox。",
    threadId: "meeting-0626",
    featured: true,
  },
];

export const DEMO_RESEARCH_INCREMENTAL_BATCHES: DemoResearchBatch[] = [
  {
    id: "batch-github-01",
    label: "GitHub 修复进展",
    dateRange: "2026.06.23",
    messages: GITHUB_INCREMENT_MESSAGES,
    results: {
      topics: [{
        id: "topic-mobile-regression",
        title: "移动端筛选回归",
        summary: "来源筛选后的卡片测量需要稳定重置并覆盖键盘操作。",
        relatedMessageIds: ["increment-github-01", "increment-github-03"],
      }],
      tasks: [
        {
          id: "task-fix-card-height",
          title: "修复来源筛选后的卡片高度",
          owner: "赵同学",
          due: "06/23",
          status: "pending",
          source: "github",
          writebackKind: "github_pr",
          relatedMessageIds: ["increment-github-01", "increment-github-03", "increment-github-04"],
        },
        {
          id: "task-review-pr-73",
          title: "复核 PR #73 的移动端与键盘行为",
          owner: "陈同学",
          due: "06/24",
          status: "pending",
          source: "github",
          writebackKind: "github_pr",
          relatedMessageIds: ["increment-github-06", "increment-github-07", "increment-github-08"],
        },
      ],
      timeline: [{
        id: "milestone-pr-73",
        date: "06/23",
        title: "移动端修复进入评审",
        description: "Issue #71 已复现，修复 PR 和回归证据完成。",
        relatedMessageIds: ["increment-github-01", "increment-github-07"],
      }],
    },
  },
  {
    id: "batch-canvas-01",
    label: "Canvas 截止事项",
    dateRange: "2026.06.24 — 06.25",
    messages: CANVAS_INCREMENT_MESSAGES,
    results: {
      topics: [{
        id: "topic-evaluation-report",
        title: "Agent Evaluation Report",
        summary: "按 rubric 整理指标、失败案例和来源证据并按时提交。",
        relatedMessageIds: ["increment-canvas-01", "increment-canvas-02", "increment-canvas-05"],
      }],
      tasks: [{
        id: "task-submit-evaluation-report",
        title: "检查并提交 Agent Evaluation Report",
        owner: "陈同学",
        due: "06/26 23:59",
        status: "pending",
        source: "canvas",
        writebackKind: "canvas_submission",
        relatedMessageIds: ["increment-canvas-01", "increment-canvas-02", "increment-canvas-06"],
      }],
      timeline: [{
        id: "milestone-report-ready",
        date: "06/25",
        title: "评测报告待提交",
        description: "报告草稿和 rubric 检查材料已准备完成。",
        relatedMessageIds: ["increment-canvas-02", "increment-canvas-06"],
      }],
    },
  },
  {
    id: "batch-feishu-01",
    label: "飞书组会行动项",
    dateRange: "2026.06.26",
    messages: FEISHU_INCREMENT_MESSAGES,
    results: {
      topics: [{
        id: "topic-real-adapter-boundary",
        title: "真实适配器边界",
        summary: "先稳定前端 repository 语义，真实历史同步与渠道接口留到下一阶段。",
        relatedMessageIds: ["increment-feishu-02", "increment-feishu-03", "increment-feishu-08"],
      }],
      tasks: [
        {
          id: "task-repository-notes",
          title: "整理 repository 接口说明",
          owner: "赵同学",
          due: "06/29",
          status: "pending",
          source: "feishu",
          writebackKind: "feishu_reply",
          relatedMessageIds: ["increment-feishu-03", "increment-feishu-04", "increment-feishu-07"],
        },
        {
          id: "task-integration-samples",
          title: "整理真实接入验收样例",
          owner: "陈同学",
          due: "06/29",
          status: "pending",
          source: "feishu",
          writebackKind: "feishu_reply",
          relatedMessageIds: ["increment-feishu-05", "increment-feishu-07"],
        },
      ],
      timeline: [{
        id: "milestone-adapter-handoff",
        date: "06/26",
        title: "真实接入工作拆分",
        description: "前端合成闭环与下一阶段真实适配器责任完成拆分。",
        relatedMessageIds: ["increment-feishu-02", "increment-feishu-09"],
      }],
    },
  },
];

export const DEMO_RESEARCH_DATASET: DemoResearchDataset = {
  projectName: "跨平台科研 Agent",
  chatName: "科研 Agent 项目群",
  dateRange: "2026.06.02 — 06.22",
  members: MEMBERS,
  messages: [...buildBackgroundMessages(), ...FEATURED_MESSAGES].sort(
    (left, right) => left.createdAt.localeCompare(right.createdAt) || left.id.localeCompare(right.id),
  ),
  results: RESULTS,
};

export const DEMO_RESEARCH_FEATURED_MESSAGES = FEATURED_MESSAGES;

export function phaseForElapsed(elapsedMs: number): Exclude<InformationFlowPhase, "paused"> {
  if (elapsedMs >= RESEARCH_FLOW_TOTAL_MS) return "settled";
  if (elapsedMs >= RESEARCH_FLOW_UNDERSTANDING_END_MS) return "structuring";
  if (elapsedMs >= RESEARCH_FLOW_CLEANING_END_MS) return "understanding";
  if (elapsedMs >= RESEARCH_FLOW_COLLECTING_END_MS) return "cleaning";
  return "collecting";
}

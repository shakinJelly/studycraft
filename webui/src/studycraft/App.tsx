import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Check,
  CheckCheck,
  CheckSquare2,
  ChevronRight,
  CircleHelp,
  Code2,
  FolderOpen,
  History,
  Layers3,
  LoaderCircle,
  Menu,
  Monitor,
  Plus,
  RefreshCw,
  Smartphone,
  Sparkles,
  Timer,
  X,
} from "lucide-react";
import { BuilderClient } from "./client";
import { Preview } from "./Preview";
import type { ConnectionStatus, Project, ProjectSnapshot } from "./types";

const examples = [
  {
    title: "学习任务清单",
    detail: "让每一项作业，都有条不紊",
    icon: CheckSquare2,
    color: "blue",
    prompt:
      "做一个学习任务清单，可以添加作业、填写课程和截止日期、勾选完成，并按全部、未完成、已完成筛选。显示剩余任务数，自动保存数据。",
  },
  {
    title: "复习闪卡",
    detail: "翻一张卡片，多记住一点",
    icon: Layers3,
    color: "purple",
    prompt:
      "做一个复习卡片工具，可以创建问题和答案，点击卡片翻面自测，切换上一张下一张，标记已掌握并筛选未掌握的卡片。自动保存卡片和掌握状态。",
  },
  {
    title: "专注番茄钟",
    detail: "给专心学习，留一小段时间",
    icon: Timer,
    color: "orange",
    prompt:
      "做一个学习番茄钟，支持25分钟专注和5分钟休息、开始暂停重置、填写学习科目，并保存已完成的专注记录。刷新后可以恢复计时状态。",
  },
];

function timeLabel(value: string) {
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function StudyCraftApp() {
  const [client] = useState(() => new BuilderClient());
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const selectedRef = useRef<string | null>(null);
  const [snapshot, setSnapshot] = useState<ProjectSnapshot | null>(null);
  const [prompt, setPrompt] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [progress, setProgress] = useState("正在生成应用");
  const [stream, setStream] = useState("");
  const [tab, setTab] = useState<"preview" | "code" | "history">("preview");
  const [device, setDevice] = useState<"desktop" | "mobile">("desktop");
  const [reload, setReload] = useState(0);
  const [sidebar, setSidebar] = useState(false);
  const [mobilePane, setMobilePane] = useState<"chat" | "output">("chat");
  const [help, setHelp] = useState(false);
  const [saved, setSaved] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [copied, setCopied] = useState(false);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const messagesEnd = useRef<HTMLDivElement>(null);
  const selectionCounter = useRef(0);
  const refreshCounter = useRef(0);
  const running = snapshot?.run?.status === "running";
  const busy = sending || running;

  const listProjects = useCallback(async () => {
    const list = await client.request<Project[]>("builder.projects.list");
    setProjects(list);
    return list;
  }, [client]);

  const refresh = useCallback(
    async (id: string) => {
      const sequence = ++refreshCounter.current;
      const next = await client.request<ProjectSnapshot>(
        "builder.projects.get",
        { project_id: id },
      );
      if (selectedRef.current === id && sequence === refreshCounter.current)
        setSnapshot(next);
      return next;
    },
    [client],
  );

  const select = useCallback(
    async (id: string) => {
      const selection = ++selectionCounter.current;
      selectedRef.current = id;
      setSelected(id);
      setSnapshot(null);
      setLoading(true);
      setError("");
      setStream("");
      setTab("preview");
      setSidebar(false);
      setPrompt("");
      localStorage.setItem("studycraft-project", id);
      try {
        await refresh(id);
      } catch (caught) {
        if (selectedRef.current === id) setError((caught as Error).message);
      } finally {
        if (selection === selectionCounter.current) setLoading(false);
      }
    },
    [refresh],
  );

  useEffect(() => {
    client.onStatus = setStatus;
    void client.connect();
    const unsubscribe = client.subscribe((event) => {
      if (event.project_id !== selectedRef.current) {
        if (event.type === "builder.generation.completed")
          void listProjects().catch(() => {});
        return;
      }
      if (event.type === "builder.generation.status")
        setProgress(event.text || "正在生成应用");
      if (event.type === "builder.generation.delta")
        setStream((previous) => (previous + (event.text || "")).slice(-1200));
      if (
        [
          "builder.generation.completed",
          "builder.generation.failed",
          "builder.project.updated",
        ].includes(event.type)
      ) {
        if (event.project_id) void refresh(event.project_id).catch(() => {});
        void listProjects().catch(() => {});
        if (event.type === "builder.generation.completed") {
          setTab("preview");
          setMobilePane("output");
          setStream("");
        }
      }
    });
    return () => {
      unsubscribe();
      client.close();
    };
  }, [client, listProjects, refresh]);

  useEffect(() => {
    if (status !== "ready") return;
    let active = true;
    void listProjects()
      .then((list) => {
        if (!active) return;
        const remembered =
          selectedRef.current || localStorage.getItem("studycraft-project");
        const id =
          list.find((item) => item.id === remembered)?.id || list[0]?.id;
        if (id && !selectedRef.current) void select(id);
        else if (selectedRef.current)
          void refresh(selectedRef.current).catch(() => {});
      })
      .catch((caught) => setError(caught.message));
    return () => {
      active = false;
    };
  }, [status, listProjects, refresh, select]);

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [snapshot?.messages.length, busy]);
  useEffect(() => {
    if (!running || !snapshot?.run) return;
    const started = Date.parse(snapshot.run.created_at);
    const tick = () =>
      setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [running, snapshot?.run]);
  useEffect(() => {
    if (!saved) return;
    const timer = setTimeout(() => setSaved(false), 2500);
    return () => clearTimeout(timer);
  }, [saved]);

  function newProject() {
    ++selectionCounter.current;
    ++refreshCounter.current;
    selectedRef.current = null;
    setSelected(null);
    setSnapshot(null);
    setLoading(false);
    setPrompt("");
    setError("");
    setSidebar(false);
    setMobilePane("chat");
    setTab("preview");
    localStorage.removeItem("studycraft-project");
    textarea.current?.focus();
  }

  async function generate(value = prompt) {
    const text = value.trim();
    if (!text || busy || status !== "ready") return;
    setSending(true);
    setError("");
    setProgress("正在生成应用");
    setStream("");
    setElapsed(0);
    let id = selectedRef.current;
    try {
      if (!id) {
        const created = await client.request<ProjectSnapshot>(
          "builder.projects.create",
          { title: text.slice(0, 24) },
        );
        id = created.project.id;
        selectedRef.current = id;
        setSelected(id);
        setSnapshot(created);
        localStorage.setItem("studycraft-project", id);
        await listProjects();
      }
      await client.request("builder.generate", {
        project_id: id,
        prompt: text,
      });
      setPrompt("");
      await refresh(id);
    } catch (caught) {
      setError((caught as Error).message);
      if (id) void refresh(id).catch(() => {});
    } finally {
      setSending(false);
    }
  }

  async function restore(revisionId: string) {
    if (!selected || busy || restoring) return;
    setRestoring(true);
    setError("");
    try {
      const next = await client.request<ProjectSnapshot>(
        "builder.revisions.restore",
        { project_id: selected, revision_id: revisionId },
      );
      if (selectedRef.current === selected) {
        setSnapshot(next);
        setTab("preview");
      }
      await listProjects();
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setRestoring(false);
    }
  }

  const active = snapshot?.active;
  const failure =
    snapshot?.run && ["failed", "interrupted"].includes(snapshot.run.status)
      ? snapshot.run
      : null;

  return (
    <div className="studycraft">
      {sidebar && (
        <button
          className="sidebar-scrim"
          aria-label="关闭项目列表"
          onClick={() => setSidebar(false)}
        />
      )}
      <aside className={`sidebar ${sidebar ? "open" : ""}`}>
        <a
          className="brand"
          href="#"
          onClick={(event) => {
            event.preventDefault();
            newProject();
          }}
        >
          <img src="/studycraft.svg" alt="" />
          <span>
            StudyCraft<span className="brand-dot">.</span>
          </span>
        </a>
        <div className="sidebar-tagline">你的学习工具工坊</div>
        <button className="new-project" onClick={newProject}>
          <Plus size={18} /> 创建学习工具
        </button>
        <div className="sidebar-label">
          我的工具 <span>{projects.length.toString().padStart(2, "0")}</span>
        </div>
        <nav className="project-list" aria-label="我的学习工具">
          {projects.map((project) => (
            <button
              key={project.id}
              className={`project-item ${selected === project.id ? "selected" : ""}`}
              onClick={() => void select(project.id)}
            >
              <span className="project-icon">
                <BookOpen size={17} />
              </span>
              <span>{project.title}</span>
              {selected === project.id && <ChevronRight size={14} />}
            </button>
          ))}
          {!projects.length && (
            <div className="empty-projects">
              <FolderOpen size={23} />
              <p>还没有学习工具</p>
              <span>从一个小想法开始吧</span>
            </div>
          )}
        </nav>
        <div className="sidebar-bottom">
          <div className="save-note">
            <span className="save-icon">
              <CheckCheck size={17} />
            </span>
            <div>
              灵感和进度，都在这里<small>在同一浏览器中随时继续</small>
            </div>
          </div>
          <button className="help-button" onClick={() => setHelp(true)}>
            <CircleHelp size={17} /> 使用指南 <span>?</span>
          </button>
          <div className="profile">
            <div className="avatar">ZH</div>
            <div>
              Zhicong Hong<small>Atoms Demo · 基于 gcbot</small>
            </div>
            <span className="beta-badge">BETA</span>
          </div>
        </div>
      </aside>

      <main className="main-workspace">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            aria-label="打开项目列表"
            onClick={() => setSidebar(true)}
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumb">
            <span>学习工作台</span>
            <ChevronRight size={14} />
            <strong>
              {snapshot?.project.title || (loading ? "正在打开…" : "新建工具")}
            </strong>
          </div>
          <div className="connection">
            <span className={`connection-dot ${status}`} />
            {status === "ready"
              ? "已连接"
              : status === "offline"
                ? "连接中断 · 正在重连"
                : "正在连接"}
          </div>
        </header>
        <div className="mobile-tabs">
          <button
            className={mobilePane === "chat" ? "active" : ""}
            onClick={() => setMobilePane("chat")}
          >
            需求对话
          </button>
          <button
            className={mobilePane === "output" ? "active" : ""}
            onClick={() => setMobilePane("output")}
          >
            应用与版本{active && <span />}
          </button>
        </div>
        <div className="workspace-columns">
          <section
            className={`chat-panel ${mobilePane === "chat" ? "mobile-active" : ""}`}
            aria-label="需求对话"
          >
            <div className="conversation-scroll">
              {!snapshot?.messages.length && !loading ? (
                <div className="welcome">
                  <div className="eyebrow">
                    <Sparkles size={14} /> 为你的学习方式而造
                  </div>
                  <h1>
                    学习里的小麻烦，
                    <br />
                    变成<span>你的工具。</span>
                  </h1>
                  <p className="welcome-description">
                    说说你需要什么。一起把想法变成
                    <br className="desktop-break" />
                    可以使用、不断完善的小应用。
                  </p>
                  <div className="suggestion-label">
                    从一个灵感开始 <span>或写下你自己的想法</span>
                  </div>
                  <div className="suggestions">
                    {examples.map((example) => (
                      <button
                        key={example.title}
                        onClick={() => {
                          setPrompt(example.prompt);
                          textarea.current?.focus();
                        }}
                      >
                        <span className={`example-icon ${example.color}`}>
                          <example.icon size={21} />
                        </span>
                        <span>
                          <strong>{example.title}</strong>
                          <small>{example.detail}</small>
                        </span>
                        <Plus size={16} className="suggestion-plus" />
                      </button>
                    ))}
                  </div>
                  <div className="welcome-footnote">
                    <span /> 不用写代码，也能做出适合自己的工具
                  </div>
                </div>
              ) : loading ? (
                <div className="loading-state">
                  <LoaderCircle className="spin" />
                  正在打开项目…
                </div>
              ) : (
                <div className="messages">
                  <div className="chat-start">
                    <Sparkles size={16} />
                    <span>从想法到应用，我们一起完成</span>
                  </div>
                  {snapshot?.messages.map((message) =>
                    message.role === "system" ? (
                      <div className="system-message" key={message.id}>
                        <History size={13} />
                        {message.content}
                      </div>
                    ) : (
                      <div
                        key={message.id}
                        className={`message ${message.role}`}
                      >
                        <div className="message-meta">
                          {message.role === "user" ? (
                            <span className="mini-avatar">你</span>
                          ) : (
                            <img src="/studycraft.svg" alt="" />
                          )}
                          <strong>
                            {message.role === "user"
                              ? "你的想法"
                              : "StudyCraft"}
                          </strong>
                          <time>
                            {new Date(message.created_at).toLocaleTimeString(
                              "zh-CN",
                              { hour: "2-digit", minute: "2-digit" },
                            )}
                          </time>
                        </div>
                        <div className="message-content">{message.content}</div>
                      </div>
                    ),
                  )}
                  {busy && (
                    <div className="generation-progress" role="status">
                      <div>
                        <LoaderCircle size={17} className="spin" />
                        <strong>{progress}</strong>
                        <span>{elapsed}s</span>
                      </div>
                      <p>
                        {stream ||
                          "正在把你的想法变成可操作的页面，通常需要几十秒。"}
                      </p>
                      <div className="indeterminate-progress">
                        <span />
                      </div>
                    </div>
                  )}
                  {failure && !busy && (
                    <div className="failure-card" role="alert">
                      <strong>这次没有完成</strong>
                      <p>{failure.error}</p>
                      <button
                        onClick={() => void generate(failure.prompt)}
                        disabled={status !== "ready"}
                      >
                        <RefreshCw size={14} />
                        重试这次需求
                      </button>
                    </div>
                  )}
                  <div ref={messagesEnd} />
                </div>
              )}
            </div>
            <div className="composer-area">
              {error && (
                <div className="inline-error" role="alert">
                  <span>{error}</span>
                  <button
                    aria-label="关闭错误提示"
                    onClick={() => setError("")}
                  >
                    <X size={15} />
                  </button>
                </div>
              )}
              {status === "ready" && !client.configured && (
                <div className="inline-error">
                  服务器尚未配置 DeepSeek，暂时不能生成应用。
                </div>
              )}
              <form
                className="composer"
                onSubmit={(event) => {
                  event.preventDefault();
                  void generate();
                }}
              >
                <textarea
                  ref={textarea}
                  aria-label="描述你的学习工具"
                  placeholder={
                    active
                      ? "继续完善：换个颜色、添加功能，或告诉我哪里需要修改…"
                      : "我想做一个……\n描述你需要的学习工具"
                  }
                  value={prompt}
                  maxLength={6000}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={(event) => {
                    if (
                      (event.metaKey || event.ctrlKey) &&
                      event.key === "Enter" &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();
                      void generate();
                    }
                  }}
                />
                <div className="composer-toolbar">
                  <span className="model-label">
                    <span className="model-symbol">✦</span> DeepSeek{" "}
                    <span className="model-sub">Flash</span>
                  </span>
                  <button
                    className="generate-button"
                    type="submit"
                    disabled={
                      !prompt.trim() ||
                      busy ||
                      loading ||
                      status !== "ready" ||
                      !client.configured
                    }
                  >
                    {busy ? (
                      <LoaderCircle size={15} className="spin" />
                    ) : (
                      <Sparkles size={15} />
                    )}
                    <span>
                      {busy ? "生成中" : active ? "修改应用" : "开始创造"}
                    </span>
                  </button>
                </div>
              </form>
              <div className="composer-hint">
                <span>你的想法驱动，AI 帮你实现</span>
                <span>⌘ / Ctrl + Enter</span>
              </div>
            </div>
          </section>

          <section
            className={`output-panel ${mobilePane === "output" ? "mobile-active" : ""}`}
            aria-label="应用输出"
          >
            <header className="output-toolbar">
              <div className="output-tabs" role="tablist" aria-label="应用视图">
                {(
                  [
                    { id: "preview", label: "预览", icon: Monitor },
                    { id: "code", label: "代码", icon: Code2 },
                    { id: "history", label: "版本", icon: History },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    role="tab"
                    aria-selected={tab === item.id}
                    className={tab === item.id ? "active" : ""}
                    onClick={() => setTab(item.id)}
                  >
                    <item.icon size={16} />
                    {item.label}
                    {item.id === "history" && !!snapshot?.revisions.length && (
                      <span className="count">{snapshot.revisions.length}</span>
                    )}
                  </button>
                ))}
              </div>
              <div className="output-actions">
                {tab === "preview" && (
                  <>
                    <div className="device-toggle">
                      <button
                        aria-label="桌面预览"
                        aria-pressed={device === "desktop"}
                        onClick={() => setDevice("desktop")}
                      >
                        <Monitor size={16} />
                      </button>
                      <button
                        aria-label="手机预览"
                        aria-pressed={device === "mobile"}
                        onClick={() => setDevice("mobile")}
                      >
                        <Smartphone size={16} />
                      </button>
                    </div>
                    <button
                      className="icon-button"
                      aria-label="刷新预览"
                      disabled={!active}
                      onClick={() => setReload((value) => value + 1)}
                    >
                      <RefreshCw size={16} />
                    </button>
                  </>
                )}
              </div>
            </header>
            <div className="output-content">
              {tab === "preview" &&
                (active?.html && selected ? (
                  <div className={`live-preview ${device}`}>
                    <div className="preview-address">
                      <span className="address-dots">
                        <i />
                        <i />
                        <i />
                      </span>
                      <span>{active.title}</span>
                      <span className="version-label">v{active.number}</span>
                    </div>
                    <Preview
                      client={client}
                      projectId={selected}
                      html={active.html}
                      reload={reload}
                      onSaved={() => setSaved(true)}
                    />
                  </div>
                ) : (
                  <div className="preview-empty">
                    <div className="preview-illustration" aria-hidden="true">
                      <span className="floating-tile tile-one">
                        <Layers3 size={24} />
                      </span>
                      <span className="floating-tile tile-two">
                        <CheckSquare2 size={26} />
                      </span>
                      <span className="floating-tile tile-three">
                        <Timer size={21} />
                      </span>
                      <div className="illustration-browser">
                        <div className="illustration-bar">
                          <i />
                          <i />
                          <i />
                          <span />
                        </div>
                        <div className="illustration-page">
                          <div className="illustration-icon">
                            <Sparkles size={25} />
                          </div>
                          <div className="skeleton-title" />
                          <div className="skeleton-subtitle" />
                          <div className="skeleton-row">
                            <span>
                              <Check size={11} />
                            </span>
                            <i />
                          </div>
                          <div className="skeleton-row">
                            <span />
                            <i />
                          </div>
                          <div className="skeleton-row short">
                            <span />
                            <i />
                          </div>
                        </div>
                        <span className="illustration-cursor">
                          <Sparkles size={14} /> 你的创意
                        </span>
                      </div>
                    </div>
                    <h2>
                      {busy
                        ? "你的想法，正在成形"
                        : "下一件好用的工具，由你定义"}
                    </h2>
                    <p>
                      {busy
                        ? "生成完成后，你可以在这里直接使用它。"
                        : "在左侧描述你的想法，应用会在这里诞生。"}
                      <br />
                      {busy
                        ? "先喝口水，我们很快就好。"
                        : "可以点击、可以保存，也可以随时再改一版。"}
                    </p>
                    <div className="preview-capabilities">
                      <span>
                        <Monitor size={14} />
                        真实交互
                      </span>
                      <span>
                        <CheckCheck size={14} />
                        自动保存
                      </span>
                      <span>
                        <History size={14} />
                        版本恢复
                      </span>
                    </div>
                  </div>
                ))}
              {tab === "code" &&
                (active?.html ? (
                  <div className="code-view">
                    <div className="code-toolbar">
                      <span>
                        <Code2 size={15} /> index.html{" "}
                        <small>版本 {active.number}</small>
                      </span>
                      <button
                        onClick={() => {
                          void navigator.clipboard
                            .writeText(active.html!)
                            .then(() => {
                              setCopied(true);
                              setTimeout(() => setCopied(false), 2000);
                            })
                            .catch(() =>
                              setError("复制失败，请手动选择代码。"),
                            );
                        }}
                      >
                        {copied ? "已复制" : "复制代码"}
                      </button>
                    </div>
                    <pre>
                      <code>{active.html}</code>
                    </pre>
                    <div className="code-note">
                      页面使用 StudyCraft 数据接口，需在本工作台中运行。
                    </div>
                  </div>
                ) : (
                  <div className="tab-empty">
                    <Code2 size={30} />
                    <h3>每一个工具，都有真实代码</h3>
                    <p>生成后可以在这里查看完整的 HTML、CSS 和 JavaScript。</p>
                  </div>
                ))}
              {tab === "history" && (
                <div className="history-view">
                  <div className="history-heading">
                    <History size={23} />
                    <h2>每一次尝试，都值得留下</h2>
                    <p>恢复页面的旧版本，已经填写的学习数据保持不变。</p>
                  </div>
                  {snapshot?.revisions.length ? (
                    <div className="revision-list">
                      {snapshot.revisions.map((revision) => (
                        <article
                          className={`revision-card ${active?.id === revision.id ? "current" : ""}`}
                          key={revision.id}
                        >
                          <div className="revision-heading">
                            <span className="revision-number">
                              v{revision.number}
                            </span>
                            <strong>{revision.title}</strong>
                            {active?.id === revision.id && (
                              <span className="current-badge">当前版本</span>
                            )}
                          </div>
                          <p>{revision.summary}</p>
                          <div className="revision-bottom">
                            <time>{timeLabel(revision.created_at)}</time>
                            <button
                              disabled={
                                busy ||
                                restoring ||
                                active?.id === revision.id ||
                                status !== "ready"
                              }
                              onClick={() => void restore(revision.id)}
                            >
                              {active?.id === revision.id ? (
                                <>
                                  <Check size={14} />
                                  正在使用
                                </>
                              ) : (
                                <>
                                  <History size={14} />
                                  恢复此版本
                                </>
                              )}
                            </button>
                          </div>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <div className="history-placeholder">
                      创建第一个工具后，每次修改都会成为一个新版本。
                    </div>
                  )}
                </div>
              )}
            </div>
            <footer className="output-footer">
              <span>
                <span className={`footer-dot ${active ? "has-app" : ""}`} />
                {saved
                  ? "学习数据已保存"
                  : busy
                    ? "生成中 · 已有版本仍可使用"
                    : active
                      ? "应用已保存 · 可直接操作"
                      : "等待你的第一个想法"}
              </span>
              <span>Made for your way of learning</span>
            </footer>
          </section>
        </div>
      </main>
      {help && (
        <div className="modal-backdrop" onClick={() => setHelp(false)}>
          <section
            className="help-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="help-title"
            onClick={(event) => event.stopPropagation()}
          >
            <button
              className="icon-button modal-close"
              aria-label="关闭使用指南"
              onClick={() => setHelp(false)}
            >
              <X size={20} />
            </button>
            <span className="help-symbol">
              <BookOpen size={28} />
            </span>
            <h2 id="help-title">从一句话开始</h2>
            <p>
              描述你想解决的学习问题，点击“开始创造”。你可以直接使用生成的应用，也可以继续对话，慢慢把它变成喜欢的样子。
            </p>
            <ul>
              <li>示例卡片只会填写需求，点击生成才会调用 AI。</li>
              <li>每次成功修改都会保存新版本；恢复版本不会删除学习数据。</li>
              <li>
                项目属于当前浏览器。清除 Cookie
                或使用另一浏览器，就无法找回原来的项目。
              </li>
              <li>当前支持独立前端小工具，不连接学校账号或外部服务。</li>
              <li>AI 生成的内容可能有错误，可以描述具体问题让它修改。</li>
            </ul>
            <button className="generate-button" onClick={() => setHelp(false)}>
              开始探索
            </button>
          </section>
        </div>
      )}
    </div>
  );
}

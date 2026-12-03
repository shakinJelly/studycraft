import {
  BookOpen,
  BrainCircuit,
  Check,
  CircleDashed,
  FileText,
  GitBranch,
  ListChecks,
  MessageSquareText,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  SkipForward,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import {
  type CSSProperties,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  RESEARCH_FLOW_COLLECTING_END_MS,
  RESEARCH_FLOW_INCREMENTAL_TOTAL_MS,
  RESEARCH_FLOW_TOTAL_MS,
  phaseForElapsed,
  type DemoResearchBatch,
  type DemoResearchMessage,
  type DemoResearchResults,
  type InformationFlowPhase,
  type ResearchDemoSource,
} from "@/components/thread/research-demo-data";
import {
  UnifiedResearchFlowRepository,
  syntheticResearchFlowRepository,
  type ResearchFlowRepository,
  type ResearchFlowSnapshot,
  type ResearchSyncInterval,
} from "@/components/thread/research-flow-repository";

type SourceFilter = "all" | "feishu" | "canvas";
type PlaybackResultView = "tasks" | "timeline";

const FILTERS: SourceFilter[] = ["all", "feishu", "canvas"];
const PLAYBACK_RESULTS: PlaybackResultView[] = ["tasks", "timeline"];
const SYNC_OPTIONS: ResearchSyncInterval[] = ["off", "30m", "1h", "6h", "24h"];
const INITIAL_MESSAGE_COUNT = 180;
const MAX_VISIBLE_MESSAGE_CARDS = 18;

const SOURCE_ICON: Record<ResearchDemoSource, LucideIcon> = {
  feishu: MessageSquareText,
  canvas: BookOpen,
  paper: FileText,
  github: GitBranch,
};

const PHASE_ORDER: Record<Exclude<InformationFlowPhase, "paused">, number> = {
  collecting: 0,
  cleaning: 1,
  understanding: 2,
  structuring: 3,
  settled: 4,
};

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined"
    && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function compactTimestamp(value: string): string {
  const match = value.match(/^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  return match ? `${match[1]}/${match[2]} ${match[3]}:${match[4]}` : value;
}

function relativeSyncTime(value: number | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function initialResults(snapshot: ResearchFlowSnapshot): DemoResearchResults {
  return {
    topics: snapshot.results.topics.slice(0, 4),
    tasks: snapshot.results.tasks.slice(0, 5),
    timeline: snapshot.results.timeline.slice(0, 6),
  };
}

function memberFor(snapshot: ResearchFlowSnapshot, message: DemoResearchMessage) {
  return snapshot.members.find((member) => member.id === message.authorId) ?? snapshot.members[0];
}

interface ResearchInformationFlowProps {
  repository?: ResearchFlowRepository;
  token?: string;
}

export function ResearchInformationFlow({
  repository: suppliedRepository,
  token = "",
}: ResearchInformationFlowProps) {
  const { t } = useTranslation();
  const liveRepository = useMemo(() => token ? new UnifiedResearchFlowRepository(token) : null, [token]);
  const repository = suppliedRepository ?? liveRepository ?? syntheticResearchFlowRepository;
  const [snapshot, setSnapshot] = useState<ResearchFlowSnapshot | null>(null);
  const [playbackBatchId, setPlaybackBatchId] = useState<string | null>(null);
  const [lastPlaybackBatchId, setLastPlaybackBatchId] = useState("initial");
  const [elapsedMs, setElapsedMs] = useState(0);
  const elapsedRef = useRef(0);
  const [manualPaused, setManualPaused] = useState(false);
  const [hoverPaused, setHoverPaused] = useState(false);
  const [focusPaused, setFocusPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion);
  const [filter, setFilter] = useState<SourceFilter>("all");
  const [playbackResultView, setPlaybackResultView] = useState<PlaybackResultView>("tasks");
  const [selectedMessage, setSelectedMessage] = useState<DemoResearchMessage | null>(null);
  const [syncNotice, setSyncNotice] = useState<number | null>(null);
  const [runId, setRunId] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void repository.load().then((loaded) => {
      if (!active) return;
      setLoadError(null);
      setSnapshot(loaded);
      if (!loaded.initialPlaybackComplete) {
        if (prefersReducedMotion()) {
          void repository.completeInitialPlayback().then((next) => active && setSnapshot(next));
        } else {
          setPlaybackBatchId("initial");
        }
      }
    }).catch((error: unknown) => {
      if (active) setLoadError(error instanceof Error ? error.message : "Unable to load the information flow.");
    });
    return () => {
      active = false;
    };
  }, [repository]);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return undefined;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (event: MediaQueryListEvent) => {
      setReducedMotion(event.matches);
      if (event.matches && playbackBatchId) {
        const duration = playbackBatchId === "initial"
          ? RESEARCH_FLOW_TOTAL_MS
          : RESEARCH_FLOW_INCREMENTAL_TOTAL_MS;
        elapsedRef.current = duration;
        setElapsedMs(duration);
      }
    };
    media.addEventListener?.("change", onChange);
    return () => media.removeEventListener?.("change", onChange);
  }, [playbackBatchId]);

  const playbackBatch = snapshot?.importedBatches.find((batch) => batch.id === playbackBatchId) ?? null;
  const playbackDuration = playbackBatchId === "initial"
    ? RESEARCH_FLOW_TOTAL_MS
    : RESEARCH_FLOW_INCREMENTAL_TOTAL_MS;
  const playbackMessages = useMemo(() => {
    if (!snapshot || !playbackBatchId) return [];
    return playbackBatchId === "initial"
      ? snapshot.messages.slice(0, INITIAL_MESSAGE_COUNT)
      : playbackBatch?.messages ?? [];
  }, [playbackBatch, playbackBatchId, snapshot]);
  const playbackResults = useMemo(() => {
    if (!snapshot) return null;
    return playbackBatchId === "initial" ? initialResults(snapshot) : playbackBatch?.results ?? null;
  }, [playbackBatch, playbackBatchId, snapshot]);

  const scaledCollectingEnd = playbackBatchId === "initial"
    ? RESEARCH_FLOW_COLLECTING_END_MS
    : playbackDuration * (RESEARCH_FLOW_COLLECTING_END_MS / RESEARCH_FLOW_TOTAL_MS);
  const phaseElapsed = playbackBatchId === "initial"
    ? elapsedMs
    : elapsedMs * (RESEARCH_FLOW_TOTAL_MS / RESEARCH_FLOW_INCREMENTAL_TOTAL_MS);
  const basePhase = phaseForElapsed(phaseElapsed);
  const playbackComplete = !!playbackBatchId && elapsedMs >= playbackDuration;
  const interactionPaused = hoverPaused || focusPaused || selectedMessage !== null;
  const paused = !!playbackBatchId && !playbackComplete && (manualPaused || interactionPaused);
  const phase: InformationFlowPhase = paused ? "paused" : basePhase;
  const isPlaying = !!playbackBatchId && !reducedMotion && !playbackComplete && !paused;

  useEffect(() => {
    if (!isPlaying) return undefined;
    const startedAt = Date.now();
    const startingElapsed = elapsedRef.current;
    const timer = window.setInterval(() => {
      const nextElapsed = Math.min(
        playbackDuration,
        startingElapsed + Date.now() - startedAt,
      );
      elapsedRef.current = nextElapsed;
      setElapsedMs(nextElapsed);
    }, 100);
    return () => window.clearInterval(timer);
  }, [isPlaying, playbackDuration, runId]);

  useEffect(() => {
    if (!snapshot || !playbackBatchId || elapsedMs < playbackDuration) return;
    const completedBatchId = playbackBatchId;
    setLastPlaybackBatchId(completedBatchId);
    setPlaybackBatchId(null);
    setManualPaused(false);
    const completion = completedBatchId === "initial"
      ? repository.completeInitialPlayback()
      : repository.markBatchReviewed(completedBatchId);
    void completion.then(setSnapshot);
  }, [elapsedMs, playbackBatchId, playbackDuration, repository, snapshot]);

  useEffect(() => {
    if (!snapshot || snapshot.schedule === "off" || snapshot.nextSyncAt === null) return undefined;
    const remaining = Math.max(0, snapshot.nextSyncAt - Date.now());
    const timer = window.setTimeout(() => {
      void repository.syncNow().then((result) => {
        setSnapshot(result.snapshot);
        setSyncNotice(result.messageCount);
      });
    }, remaining);
    return () => window.clearTimeout(timer);
  }, [repository, snapshot?.nextSyncAt, snapshot?.schedule]);

  useEffect(() => {
    if (syncNotice === null) return undefined;
    const timer = window.setTimeout(() => setSyncNotice(null), 2800);
    return () => window.clearTimeout(timer);
  }, [syncNotice]);

  const startPlayback = useCallback((batchId: string) => {
    setPlaybackBatchId(batchId);
    setPlaybackResultView("tasks");
    setManualPaused(false);
    setHoverPaused(false);
    setFocusPaused(false);
    elapsedRef.current = 0;
    setElapsedMs(0);
    setRunId((current) => current + 1);
  }, []);

  const syncNow = async () => {
    const result = await repository.syncNow();
    setSnapshot(result.snapshot);
    setSyncNotice(result.messageCount);
  };

  const reviewUpdates = () => {
    const next = snapshot?.unseenBatchIds[0];
    if (next) startPlayback(next);
  };

  const replay = () => {
    const replayable = lastPlaybackBatchId === "initial"
      || snapshot?.importedBatchIds.includes(lastPlaybackBatchId);
    startPlayback(replayable ? lastPlaybackBatchId : snapshot?.importedBatchIds.at(-1) ?? "initial");
  };

  const skip = () => {
    setManualPaused(false);
    elapsedRef.current = playbackDuration;
    setElapsedMs(playbackDuration);
  };

  const onScheduleChange = async (schedule: ResearchSyncInterval) => {
    setSnapshot(await repository.updateSchedule(schedule));
  };

  const reset = async () => {
    const resetSnapshot = await repository.reset();
    setSnapshot(resetSnapshot);
    setLastPlaybackBatchId("initial");
    startPlayback("initial");
  };

  if (!snapshot) {
    return (
      <section className="research-information-flow research-inbox-loading" aria-busy="true">
        <CircleDashed className="h-5 w-5" aria-hidden />
        <span>{loadError ?? t("thread.research.flowDemo.inbox.loading")}</span>
      </section>
    );
  }

  const collectingProgress = Math.min(1, elapsedMs / scaledCollectingEnd);
  const messageCount = !playbackBatchId
    ? snapshot.messages.length
    : basePhase !== "collecting"
      ? playbackMessages.length
      : Math.min(playbackMessages.length, Math.floor(playbackMessages.length * collectingProgress));
  const filteredPlaybackMessages = playbackMessages.filter(
    (message) => filter === "all" || message.source === filter,
  );
  const revealedCount = basePhase !== "collecting"
    ? filteredPlaybackMessages.length
    : Math.max(Math.min(4, filteredPlaybackMessages.length), Math.ceil(filteredPlaybackMessages.length * collectingProgress));
  const visibleMessages = filteredPlaybackMessages
    .slice(0, revealedCount)
    .slice(-MAX_VISIBLE_MESSAGE_CARDS);
  const settledMessages = snapshot.messages
    .filter((message) => filter === "all" || message.source === filter)
    .slice(0, MAX_VISIBLE_MESSAGE_CARDS);
  const flowMessages = playbackBatchId ? visibleMessages : settledMessages;
  const flowResults = playbackBatchId ? playbackResults ?? snapshot.results : snapshot.results;

  return (
    <section
      className="research-information-flow"
      data-mode={playbackBatchId ? "playback" : "flow"}
      data-phase={playbackBatchId ? basePhase : "settled"}
      data-playback={isPlaying ? "playing" : paused ? "paused" : "settled"}
      data-testid="research-information-flow"
      aria-label={t("thread.research.flowDemo.ariaLabel")}
    >
      <ResearchInboxToolbar
        snapshot={snapshot}
        playbackBatch={playbackBatchId === "initial" ? null : playbackBatch}
        messageCount={messageCount}
        isPlaying={isPlaying}
        paused={manualPaused}
        isLiveSource={repository.isLiveSource ?? false}
        onTogglePause={() => setManualPaused((current) => !current)}
        onSkip={skip}
        onReplay={replay}
        onSync={() => void syncNow()}
        onScheduleChange={(schedule) => void onScheduleChange(schedule)}
        onReset={() => void reset()}
      />

      {snapshot.unseenMessageCount > 0 && !playbackBatchId ? (
        <button type="button" className="research-inbox-update-banner" onClick={reviewUpdates}>
          <span><Sparkles className="h-3.5 w-3.5" aria-hidden />{t("thread.research.flowDemo.inbox.updatesReady", { count: snapshot.unseenMessageCount })}</span>
          <span>{t("thread.research.flowDemo.inbox.reviewUpdates")}</span>
        </button>
      ) : null}
      {syncNotice !== null ? (
        <div className="research-inbox-sync-notice" role="status">
          {syncNotice > 0
            ? t("thread.research.flowDemo.inbox.syncComplete", { count: syncNotice })
            : t("thread.research.flowDemo.inbox.noUpdates")}
        </div>
      ) : null}

      <SourceFilters filter={filter} onChange={setFilter} />

      <div className="sr-only" aria-live="polite">
        {playbackBatchId
          ? t("thread.research.flowDemo.phaseAnnouncement", {
            phase: t(`thread.research.flowDemo.phases.${phase}`),
            count: messageCount,
          })
          : t("thread.research.flowDemo.inbox.readyAnnouncement", { count: snapshot.todos.length })}
      </div>

      <PlaybackStage
        snapshot={snapshot}
        visibleMessages={flowMessages}
        results={flowResults}
        phase={phase}
        basePhase={playbackBatchId ? basePhase : "settled"}
        resultView={playbackResultView}
        onResultViewChange={setPlaybackResultView}
        onSelectMessage={setSelectedMessage}
        onToggleTask={(todoId) => void repository.toggleTodo(todoId).then(setSnapshot)}
        onHoverChange={setHoverPaused}
        onFocusChange={setFocusPaused}
      />

      <MessageDetailDialog
        snapshot={snapshot}
        message={selectedMessage}
        repository={repository}
        onSnapshot={setSnapshot}
        onOpenChange={(open) => {
          if (!open) setSelectedMessage(null);
        }}
      />
    </section>
  );
}

function ResearchInboxToolbar({
  snapshot,
  playbackBatch,
  messageCount,
  isPlaying,
  paused,
  isLiveSource,
  onTogglePause,
  onSkip,
  onReplay,
  onSync,
  onScheduleChange,
  onReset,
}: {
  snapshot: ResearchFlowSnapshot;
  playbackBatch: DemoResearchBatch | null;
  messageCount: number;
  isPlaying: boolean;
  paused: boolean;
  isLiveSource: boolean;
  onTogglePause: () => void;
  onSkip: () => void;
  onReplay: () => void;
  onSync: () => void;
  onScheduleChange: (schedule: ResearchSyncInterval) => void;
  onReset: () => void;
}) {
  const { t } = useTranslation();
  const playbackActive = isPlaying || paused;
  return (
    <div className="research-flow-demo-toolbar research-inbox-toolbar">
      <div className="min-w-0">
        <div className="research-flow-demo-eyebrow">
          <span className="research-flow-demo-badge"><Sparkles className="h-3 w-3" aria-hidden />{isLiveSource ? snapshot.projectName : t("thread.research.flowDemo.demoBadge")}</span>
          <span>{t("thread.research.flowDemo.inbox.lastSync", { time: relativeSyncTime(snapshot.lastSyncAt) })}</span>
        </div>
        <div className="research-flow-demo-title-row">
          <h2>{playbackBatch?.label ?? t("thread.research.flowDemo.inbox.title")}</h2>
          <span className="research-flow-demo-count" data-testid="research-flow-message-count">
            {t("thread.research.flowDemo.messageCount", { count: messageCount })}
          </span>
        </div>
      </div>
      <div className="research-inbox-toolbar-actions">
        {playbackActive ? (
          <div className="research-flow-demo-controls" aria-label={t("thread.research.flowDemo.controls.ariaLabel")}>
            <button type="button" onClick={onTogglePause} aria-label={t(paused ? "thread.research.flowDemo.controls.resume" : "thread.research.flowDemo.controls.pause")}>
              {paused ? <Play className="h-3.5 w-3.5" aria-hidden /> : <Pause className="h-3.5 w-3.5" aria-hidden />}
            </button>
            <button type="button" onClick={onSkip} aria-label={t("thread.research.flowDemo.controls.skip")}><SkipForward className="h-3.5 w-3.5" aria-hidden /></button>
          </div>
        ) : null}
        <button type="button" className="research-inbox-quiet-button" onClick={onReplay} aria-label={t("thread.research.flowDemo.controls.replay")}>
          <RotateCcw className="h-3.5 w-3.5" aria-hidden />
        </button>
        <button type="button" className="research-inbox-sync-button" onClick={onSync}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden />{t("thread.research.flowDemo.inbox.syncNow")}
        </button>
        <label className="research-inbox-schedule">
          <span className="sr-only">{t("thread.research.flowDemo.inbox.schedule")}</span>
          <select value={snapshot.schedule} onChange={(event) => onScheduleChange(event.target.value as ResearchSyncInterval)}>
            {SYNC_OPTIONS.map((option) => (
              <option key={option} value={option}>{t(`thread.research.flowDemo.inbox.scheduleOptions.${option}`)}</option>
            ))}
          </select>
        </label>
        <button type="button" className="research-inbox-reset" onClick={onReset}>{t("thread.research.flowDemo.inbox.reset")}</button>
      </div>
    </div>
  );
}

function SourceFilters({ filter, onChange }: { filter: SourceFilter; onChange: (filter: SourceFilter) => void }) {
  const { t } = useTranslation();
  return (
    <div className="research-flow-demo-filters" aria-label={t("thread.research.flowDemo.filters.ariaLabel")}>
      {FILTERS.map((item) => {
        const Icon = item === "all" ? Sparkles : SOURCE_ICON[item];
        return (
          <button key={item} type="button" data-active={filter === item ? "true" : "false"} aria-pressed={filter === item} onClick={() => onChange(item)}>
            <Icon className="h-3 w-3" aria-hidden />{t(`thread.research.flowDemo.filters.${item}`)}
          </button>
        );
      })}
    </div>
  );
}

function PlaybackStage({
  snapshot,
  visibleMessages,
  results,
  phase,
  basePhase,
  resultView,
  onResultViewChange,
  onSelectMessage,
  onToggleTask,
  onHoverChange,
  onFocusChange,
}: {
  snapshot: ResearchFlowSnapshot;
  visibleMessages: DemoResearchMessage[];
  results: DemoResearchResults;
  phase: InformationFlowPhase;
  basePhase: Exclude<InformationFlowPhase, "paused">;
  resultView: PlaybackResultView;
  onResultViewChange: (view: PlaybackResultView) => void;
  onSelectMessage: (message: DemoResearchMessage) => void;
  onToggleTask: (todoId: string) => void;
  onHoverChange: (paused: boolean) => void;
  onFocusChange: (paused: boolean) => void;
}) {
  const { t } = useTranslation();
  const stageAllows = (view: PlaybackResultView): boolean => {
    const requiredPhase = view === "tasks" ? 3 : 4;
    return PHASE_ORDER[basePhase] >= requiredPhase;
  };
  return (
    <div className="research-flow-demo-stage">
      <div
        className="research-flow-stream-panel"
        onMouseEnter={() => onHoverChange(true)}
        onMouseLeave={() => onHoverChange(false)}
        onFocusCapture={() => onFocusChange(true)}
        onBlurCapture={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) onFocusChange(false);
        }}
      >
        <div className="research-flow-panel-heading"><span>{t("thread.research.flowDemo.history")}</span><span>{t(`thread.research.flowDemo.phases.${phase}`)}</span></div>
        <div className="research-flow-stream-canvas" data-testid="research-flow-stream">
          {visibleMessages.length ? visibleMessages.map((message, index) => {
            const member = memberFor(snapshot, message);
            const SourceIcon = SOURCE_ICON[message.source];
            const style = { "--flow-row": index % 6, "--flow-lane": index % 3, "--flow-order": index } as CSSProperties;
            return (
              <button key={message.id} type="button" className="research-flow-message-card" style={style} data-source={message.source} onClick={() => onSelectMessage(message)} aria-label={`${member.name}: ${message.content}`}>
                <span className="research-flow-avatar" data-tone={member.tone} aria-hidden>{member.name.slice(0, 1)}</span>
                <span className="research-flow-message-copy">
                  <span className="research-flow-message-meta"><strong>{member.name}</strong><span>{compactTimestamp(message.createdAt)}</span><SourceIcon className="h-3 w-3" aria-hidden /></span>
                  <span className="research-flow-message-text">{message.content}</span>
                </span>
              </button>
            );
          }) : <div className="research-flow-empty-filter">{t("thread.research.flowDemo.filters.empty")}</div>}
        </div>
      </div>
      <div className="research-flow-process-column" aria-hidden>
        <span className="research-flow-process-line" />
        <span className="research-flow-process-core"><BrainCircuit className="h-5 w-5" /></span>
        <span className="research-flow-process-phase">{t(`thread.research.flowDemo.phases.${phase}`)}</span>
        <span className="research-flow-process-line" />
      </div>
      <div className="research-flow-results-panel">
        <div className="research-flow-panel-heading"><span>{t("thread.research.flowDemo.results.title")}</span><span>{snapshot.projectName}</span></div>
        <div className="research-flow-result-tabs" role="tablist" aria-label={t("thread.research.flowDemo.results.ariaLabel")}>
          {PLAYBACK_RESULTS.map((view) => (
            <button key={view} type="button" role="tab" aria-selected={resultView === view} disabled={!stageAllows(view)} data-active={resultView === view ? "true" : "false"} onClick={() => onResultViewChange(view)}>
              {t(`thread.research.flowDemo.results.${view}`)}<span>{results[view].length}</span>
            </button>
          ))}
        </div>
        {PHASE_ORDER[basePhase] < 2 ? (
          <div className="research-flow-result-preparing"><CircleDashed className="h-5 w-5" aria-hidden /><span>{t("thread.research.flowDemo.results.preparing")}</span><span className="research-flow-result-skeleton" /><span className="research-flow-result-skeleton" /></div>
        ) : (
          <div className="research-flow-result-list" role="tabpanel">
            {resultView === "tasks" ? results.tasks.map((task) => (
              <article key={task.id} className="research-flow-result-card research-flow-task-card" data-status={snapshot.todos.find((todo) => todo.id === task.id)?.status === "completed" ? "done" : task.status}>
                <button
                  type="button"
                  className="research-flow-task-check"
                  data-checked={snapshot.todos.find((todo) => todo.id === task.id)?.status === "completed" ? "true" : "false"}
                  onClick={() => onToggleTask(task.id)}
                  aria-label={snapshot.todos.find((todo) => todo.id === task.id)?.status === "completed" ? t("thread.research.flowDemo.inbox.todo.reopen") : t("thread.research.flowDemo.inbox.todo.markLocal", { title: task.title })}
                >
                  {snapshot.todos.find((todo) => todo.id === task.id)?.status === "completed" ? <Check className="h-3.5 w-3.5" aria-hidden /> : null}
                </button>
                <button type="button" className="research-flow-task-select" onClick={() => selectFirstRelated(snapshot, task.relatedMessageIds, onSelectMessage)}>
                  <span className="research-flow-result-icon"><ListChecks className="h-3.5 w-3.5" aria-hidden /></span><span><strong>{task.title}</strong><small>{task.owner} · {task.due}</small></span>
                </button>
              </article>
            )) : null}
            {resultView === "timeline" ? results.timeline.map((milestone) => (
              <button key={milestone.id} type="button" className="research-flow-result-card research-flow-timeline-card" onClick={() => selectFirstRelated(snapshot, milestone.relatedMessageIds, onSelectMessage)}>
                <span className="research-flow-timeline-date">{milestone.date}</span><span><strong>{milestone.title}</strong><small>{milestone.description}</small></span>
              </button>
            )) : null}
          </div>
        )}
      </div>
    </div>
  );
}

function selectFirstRelated(
  snapshot: ResearchFlowSnapshot,
  ids: string[],
  onSelect: (message: DemoResearchMessage) => void,
) {
  const message = snapshot.messages.find((item) => ids.includes(item.id));
  if (message) onSelect(message);
}

function MessageDetailDialog({
  snapshot,
  message,
  repository,
  onSnapshot,
  onOpenChange,
}: {
  snapshot: ResearchFlowSnapshot;
  message: DemoResearchMessage | null;
  repository: ResearchFlowRepository;
  onSnapshot: (snapshot: ResearchFlowSnapshot) => void;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");

  useEffect(() => {
    setAdding(false);
    setTitle(message?.content.slice(0, 60) ?? "");
    setDue("");
  }, [message]);

  if (!message) return null;
  const member = memberFor(snapshot, message);
  const SourceIcon = SOURCE_ICON[message.source];
  const related = [
    ...snapshot.results.topics.filter((item) => item.relatedMessageIds.includes(message.id)).map((item) => item.title),
    ...snapshot.todos.filter((item) => item.relatedMessageIds.includes(message.id)).map((item) => item.title),
    ...snapshot.results.timeline.filter((item) => item.relatedMessageIds.includes(message.id)).map((item) => item.title),
  ];
  const alreadyAdded = snapshot.todos.some((todo) => todo.relatedMessageIds.includes(message.id));

  const addTodo = async () => {
    onSnapshot(await repository.addTodoFromMessage(message, title, due));
    setAdding(false);
  };

  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent className="research-flow-detail-dialog sm:max-w-xl">
        <DialogHeader>
          <div className="research-flow-detail-badge"><Sparkles className="h-3 w-3" aria-hidden />{repository.isLiveSource ? snapshot.projectName : t("thread.research.flowDemo.demoBadge")}</div>
          <DialogTitle>{t("thread.research.flowDemo.detail.title")}</DialogTitle>
          <DialogDescription>{t("thread.research.flowDemo.detail.description")}</DialogDescription>
        </DialogHeader>
        <div className="research-flow-detail-author">
          <span className="research-flow-avatar" data-tone={member.tone} aria-hidden>{member.name.slice(0, 1)}</span>
          <span><strong>{member.name}</strong><small>{member.role}</small></span>
          <span className="research-flow-detail-source"><SourceIcon className="h-3.5 w-3.5" aria-hidden />{t(`thread.research.flowDemo.filters.${message.source}`)}</span>
        </div>
        <blockquote>{message.content}</blockquote>
        <dl className="research-flow-detail-grid">
          <div><dt>{t("thread.research.flowDemo.detail.time")}</dt><dd>{compactTimestamp(message.createdAt)}</dd></div>
          <div><dt>{t("thread.research.flowDemo.detail.type")}</dt><dd>{t(`thread.research.flowDemo.messageTypes.${message.messageType}`)}</dd></div>
          <div><dt>{t("thread.research.flowDemo.inbox.category")}</dt><dd>{t(`thread.research.flowDemo.inbox.categories.${message.category}`)}</dd></div>
        </dl>
        {message.attachments?.length ? <div className="research-flow-detail-section"><strong>{t("thread.research.flowDemo.detail.attachments")}</strong>{message.attachments.map((attachment) => <span key={attachment.name}><FileText className="h-3.5 w-3.5" aria-hidden />{attachment.name}</span>)}</div> : null}
        {related.length ? <div className="research-flow-detail-section"><strong>{t("thread.research.flowDemo.detail.related")}</strong><div className="research-flow-related-chips">{related.map((item) => <span key={item}>{item}</span>)}</div></div> : null}
        {adding ? (
          <div className="research-inbox-add-form">
            <label>{t("thread.research.flowDemo.inbox.todo.todoTitle")}<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
            <label>{t("thread.research.flowDemo.inbox.todo.due")}<input value={due} onChange={(event) => setDue(event.target.value)} placeholder="06/30" /></label>
            <div><button type="button" onClick={() => setAdding(false)}>{t("thread.research.flowDemo.inbox.cancel")}</button><button type="button" disabled={!title.trim()} onClick={() => void addTodo()}>{t("thread.research.flowDemo.inbox.todo.add")}</button></div>
          </div>
        ) : (
          <button type="button" className="research-inbox-add-todo" disabled={alreadyAdded} onClick={() => setAdding(true)}><Plus className="h-3.5 w-3.5" aria-hidden />{alreadyAdded ? t("thread.research.flowDemo.inbox.todo.alreadyAdded") : t("thread.research.flowDemo.inbox.todo.add")}</button>
        )}
      </DialogContent>
    </Dialog>
  );
}

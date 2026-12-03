import {
  DEMO_RESEARCH_DATASET,
  DEMO_RESEARCH_INCREMENTAL_BATCHES,
  type DemoResearchBatch,
  type DemoResearchDataset,
  type DemoResearchMember,
  type DemoResearchMessage,
  type DemoResearchResults,
  type DemoResearchTask,
  type ResearchDemoSource,
} from "@/components/thread/research-demo-data";
import { fetchCanvasInformationFlow, fetchFeishuInformationFlow } from "@/lib/api";

export const RESEARCH_FLOW_STORAGE_KEY = "nanobot.webui.researchFlowDemo.v1";
export const RESEARCH_FLOW_STATE_VERSION = 1;

export type ResearchSyncInterval = "off" | "30m" | "1h" | "6h" | "24h";
export type ResearchTodoStatus = "open" | "running" | "completed" | "failed";
export type ResearchWritebackStatus = "none" | "writing" | "synced" | "failed";
export type ResearchExecutionStage =
  | "idle"
  | "analyzing"
  | "executing"
  | "verifying"
  | "writingBack";

export const RESEARCH_SYNC_INTERVAL_MS: Record<Exclude<ResearchSyncInterval, "off">, number> = {
  "30m": 30 * 60 * 1000,
  "1h": 60 * 60 * 1000,
  "6h": 6 * 60 * 60 * 1000,
  "24h": 24 * 60 * 60 * 1000,
};

export interface ResearchTodo {
  id: string;
  title: string;
  owner: string;
  due: string;
  source: ResearchDemoSource;
  relatedMessageIds: string[];
  batchId: string;
  status: ResearchTodoStatus;
  writebackKind?: DemoResearchTask["writebackKind"];
  writebackStatus: ResearchWritebackStatus;
  executionStage: ResearchExecutionStage;
  completionSummary?: string;
  resultRef?: string;
  createdBy: "structured" | "manual";
}

export interface ResearchFlowPersistedState {
  version: number;
  initialPlaybackComplete: boolean;
  importedBatchIds: string[];
  unseenBatchIds: string[];
  lastSyncAt: number | null;
  nextSyncAt: number | null;
  schedule: ResearchSyncInterval;
  todos: ResearchTodo[];
}

export interface ResearchFlowSnapshot extends ResearchFlowPersistedState {
  projectName: string;
  chatName: string;
  dateRange: string;
  members: DemoResearchMember[];
  messages: DemoResearchMessage[];
  results: DemoResearchResults;
  importedBatches: DemoResearchBatch[];
  unseenMessageCount: number;
}

export interface ResearchSyncResult {
  snapshot: ResearchFlowSnapshot;
  batchId: string | null;
  messageCount: number;
}

export interface ResearchFlowRepository {
  /** Real source repositories are read-only; task execution stays in chat. */
  supportsTaskExecution?: boolean;
  isLiveSource?: boolean;
  load(now?: number): Promise<ResearchFlowSnapshot>;
  completeInitialPlayback(): Promise<ResearchFlowSnapshot>;
  syncNow(now?: number): Promise<ResearchSyncResult>;
  markBatchReviewed(batchId: string): Promise<ResearchFlowSnapshot>;
  updateSchedule(schedule: ResearchSyncInterval, now?: number): Promise<ResearchFlowSnapshot>;
  addTodoFromMessage(message: DemoResearchMessage, title: string, due: string): Promise<ResearchFlowSnapshot>;
  toggleTodo(todoId: string): Promise<ResearchFlowSnapshot>;
  runTask(todoId: string, onProgress?: (snapshot: ResearchFlowSnapshot) => void): Promise<ResearchFlowSnapshot>;
  submitAndComplete(todoId: string, summary: string, onProgress?: (snapshot: ResearchFlowSnapshot) => void): Promise<ResearchFlowSnapshot>;
  retryWriteback(todoId: string, onProgress?: (snapshot: ResearchFlowSnapshot) => void): Promise<ResearchFlowSnapshot>;
  reset(): Promise<ResearchFlowSnapshot>;
}

export interface CanvasInformationFlowPayload {
  projectName: string;
  chatName: string;
  dateRange: string;
  members: DemoResearchMember[];
  messages: DemoResearchMessage[];
  results: DemoResearchResults;
  fetchedAt: number;
}

function mergeInformationFlows(payloads: CanvasInformationFlowPayload[]): CanvasInformationFlowPayload {
  const members = Array.from(
    new Map(payloads.flatMap((payload) => payload.members).map((member) => [member.id, member])).values(),
  );
  return {
    projectName: payloads.length > 1 ? "Canvas 与飞书" : payloads[0].projectName,
    chatName: payloads.length > 1 ? "课程与协作信息洪流" : payloads[0].chatName,
    dateRange: payloads.length > 1 ? "最新 Canvas 与飞书更新" : payloads[0].dateRange,
    members,
    messages: payloads.flatMap((payload) => payload.messages).sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
    results: {
      topics: payloads.flatMap((payload) => payload.results.topics),
      tasks: payloads.flatMap((payload) => payload.results.tasks),
      timeline: payloads.flatMap((payload) => payload.results.timeline),
    },
    fetchedAt: Math.max(...payloads.map((payload) => payload.fetchedAt)),
  };
}

interface SyntheticRepositoryOptions {
  storage?: Storage | null;
  stageDelayMs?: number;
  failExecutionOnceFor?: string[];
  failWritebackOnceFor?: string[];
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function todoFromTask(task: DemoResearchTask, batchId: string): ResearchTodo {
  const completed = task.status === "done";
  return {
    id: task.id,
    title: task.title,
    owner: task.owner,
    due: task.due,
    source: task.source,
    relatedMessageIds: [...task.relatedMessageIds],
    batchId,
    status: completed ? "completed" : "open",
    writebackKind: task.writebackKind,
    writebackStatus: completed && task.writebackKind ? "synced" : "none",
    executionStage: "idle",
    resultRef: completed && task.writebackKind ? resultReference(task.writebackKind, task.id) : undefined,
    createdBy: "structured",
  };
}

function initialState(): ResearchFlowPersistedState {
  return {
    version: RESEARCH_FLOW_STATE_VERSION,
    initialPlaybackComplete: false,
    importedBatchIds: [],
    unseenBatchIds: [],
    lastSyncAt: null,
    nextSyncAt: null,
    schedule: "off",
    todos: DEMO_RESEARCH_DATASET.results.tasks.map((task) => todoFromTask(task, "initial")),
  };
}

function isPersistedState(value: unknown): value is ResearchFlowPersistedState {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<ResearchFlowPersistedState>;
  return item.version === RESEARCH_FLOW_STATE_VERSION
    && typeof item.initialPlaybackComplete === "boolean"
    && Array.isArray(item.importedBatchIds)
    && Array.isArray(item.unseenBatchIds)
    && Array.isArray(item.todos)
    && ["off", "30m", "1h", "6h", "24h"].includes(item.schedule ?? "");
}

function mergeResults(dataset: DemoResearchDataset, batches: DemoResearchBatch[]): DemoResearchResults {
  return {
    topics: [...dataset.results.topics, ...batches.flatMap((batch) => batch.results.topics)],
    tasks: [...dataset.results.tasks, ...batches.flatMap((batch) => batch.results.tasks)],
    timeline: [...dataset.results.timeline, ...batches.flatMap((batch) => batch.results.timeline)],
  };
}

function resultReference(kind: NonNullable<DemoResearchTask["writebackKind"]>, id: string): string {
  if (kind === "github_pr") return `demo://github/pull/${id.replace(/\D/g, "").slice(-2) || "84"}`;
  if (kind === "canvas_submission") return `demo://canvas/submission/${id}`;
  return `demo://feishu/thread/${id}`;
}

export class SyntheticResearchFlowRepository implements ResearchFlowRepository {
  supportsTaskExecution = true;
  isLiveSource = false;
  private readonly storage: Storage | null;
  private readonly stageDelayMs: number;
  private readonly failExecutionOnceFor: Set<string>;
  private readonly failWritebackOnceFor: Set<string>;
  private readonly failedExecution = new Set<string>();
  private readonly failedWriteback = new Set<string>();
  private volatileState: ResearchFlowPersistedState | null = null;

  constructor(options: SyntheticRepositoryOptions = {}) {
    this.storage = options.storage === undefined
      ? (typeof window === "undefined" ? null : window.localStorage)
      : options.storage;
    this.stageDelayMs = options.stageDelayMs ?? 450;
    this.failExecutionOnceFor = new Set(options.failExecutionOnceFor ?? []);
    this.failWritebackOnceFor = new Set(options.failWritebackOnceFor ?? []);
  }

  async load(now = Date.now()): Promise<ResearchFlowSnapshot> {
    let state = this.readState();
    if (state.schedule !== "off" && state.nextSyncAt !== null && state.nextSyncAt <= now) {
      state = this.importNextBatch(state, now);
      this.writeState(state);
    }
    return this.snapshot(state);
  }

  async completeInitialPlayback(): Promise<ResearchFlowSnapshot> {
    const state = this.readState();
    state.initialPlaybackComplete = true;
    this.writeState(state);
    return this.snapshot(state);
  }

  async syncNow(now = Date.now()): Promise<ResearchSyncResult> {
    const before = this.readState();
    const nextBatch = DEMO_RESEARCH_INCREMENTAL_BATCHES.find(
      (batch) => !before.importedBatchIds.includes(batch.id),
    );
    const state = this.importNextBatch(before, now);
    this.writeState(state);
    return {
      snapshot: this.snapshot(state),
      batchId: nextBatch?.id ?? null,
      messageCount: nextBatch?.messages.length ?? 0,
    };
  }

  async markBatchReviewed(batchId: string): Promise<ResearchFlowSnapshot> {
    const state = this.readState();
    state.unseenBatchIds = state.unseenBatchIds.filter((id) => id !== batchId);
    this.writeState(state);
    return this.snapshot(state);
  }

  async updateSchedule(schedule: ResearchSyncInterval, now = Date.now()): Promise<ResearchFlowSnapshot> {
    const state = this.readState();
    state.schedule = schedule;
    state.nextSyncAt = schedule === "off" ? null : now + RESEARCH_SYNC_INTERVAL_MS[schedule];
    this.writeState(state);
    return this.snapshot(state);
  }

  async addTodoFromMessage(
    message: DemoResearchMessage,
    title: string,
    due: string,
  ): Promise<ResearchFlowSnapshot> {
    const state = this.readState();
    const id = `manual-${message.id}`;
    if (!state.todos.some((todo) => todo.id === id)) {
      state.todos.unshift({
        id,
        title: title.trim() || message.content.slice(0, 60),
        owner: "我",
        due: due.trim(),
        source: message.source,
        relatedMessageIds: [message.id],
        batchId: this.batchIdForMessage(message.id),
        status: "open",
        writebackStatus: "none",
        executionStage: "idle",
        createdBy: "manual",
      });
      this.writeState(state);
    }
    return this.snapshot(state);
  }

  async toggleTodo(todoId: string): Promise<ResearchFlowSnapshot> {
    const state = this.readState();
    const todo = this.requireTodo(state, todoId);
    if (todo.status === "running") return this.snapshot(state);
    todo.status = todo.status === "completed" ? "open" : "completed";
    todo.executionStage = "idle";
    if (todo.status === "completed" && todo.writebackStatus !== "synced") {
      todo.writebackStatus = "none";
    }
    this.writeState(state);
    return this.snapshot(state);
  }

  async runTask(
    todoId: string,
    onProgress?: (snapshot: ResearchFlowSnapshot) => void,
  ): Promise<ResearchFlowSnapshot> {
    let state = this.readState();
    state = this.setTaskStage(state, todoId, "analyzing", "running", "none");
    this.publish(state, onProgress);
    await this.delay();

    if (this.failExecutionOnceFor.has(todoId) && !this.failedExecution.has(todoId)) {
      this.failedExecution.add(todoId);
      const failed = this.readState();
      const todo = this.requireTodo(failed, todoId);
      todo.status = "failed";
      todo.executionStage = "idle";
      this.publish(failed, onProgress);
      return this.snapshot(failed);
    }

    for (const stage of ["executing", "verifying"] as const) {
      state = this.setTaskStage(this.readState(), todoId, stage, "running", "none");
      this.publish(state, onProgress);
      await this.delay();
    }

    const current = this.readState();
    const task = this.requireTodo(current, todoId);
    if (!task.writebackKind) {
      task.status = "completed";
      task.executionStage = "idle";
      task.writebackStatus = "none";
      this.publish(current, onProgress);
      return this.snapshot(current);
    }
    return this.finishWriteback(todoId, undefined, onProgress);
  }

  async submitAndComplete(
    todoId: string,
    summary: string,
    onProgress?: (snapshot: ResearchFlowSnapshot) => void,
  ): Promise<ResearchFlowSnapshot> {
    const normalized = summary.trim();
    if (!normalized) throw new Error("completion summary is required");
    return this.finishWriteback(todoId, normalized, onProgress);
  }

  async retryWriteback(
    todoId: string,
    onProgress?: (snapshot: ResearchFlowSnapshot) => void,
  ): Promise<ResearchFlowSnapshot> {
    return this.finishWriteback(todoId, undefined, onProgress, true);
  }

  async reset(): Promise<ResearchFlowSnapshot> {
    const state = initialState();
    this.writeState(state);
    this.failedExecution.clear();
    this.failedWriteback.clear();
    return this.snapshot(state);
  }

  private importNextBatch(state: ResearchFlowPersistedState, now: number): ResearchFlowPersistedState {
    const nextBatch = DEMO_RESEARCH_INCREMENTAL_BATCHES.find(
      (batch) => !state.importedBatchIds.includes(batch.id),
    );
    if (nextBatch) {
      state.importedBatchIds.push(nextBatch.id);
      state.unseenBatchIds.push(nextBatch.id);
      const existing = new Set(state.todos.map((todo) => todo.id));
      state.todos.push(
        ...nextBatch.results.tasks
          .filter((task) => !existing.has(task.id))
          .map((task) => todoFromTask(task, nextBatch.id)),
      );
    }
    state.lastSyncAt = now;
    state.nextSyncAt = state.schedule === "off" ? null : now + RESEARCH_SYNC_INTERVAL_MS[state.schedule];
    return state;
  }

  private async finishWriteback(
    todoId: string,
    summary: string | undefined,
    onProgress?: (snapshot: ResearchFlowSnapshot) => void,
    retry = false,
  ): Promise<ResearchFlowSnapshot> {
    let state = this.readState();
    const before = this.requireTodo(state, todoId);
    if (!before.writebackKind) {
      before.status = "completed";
      before.executionStage = "idle";
      before.writebackStatus = "none";
      before.completionSummary = summary;
      this.publish(state, onProgress);
      return this.snapshot(state);
    }

    state = this.setTaskStage(state, todoId, "writingBack", "running", "writing");
    const writing = this.requireTodo(state, todoId);
    if (summary) writing.completionSummary = summary;
    this.publish(state, onProgress);
    await this.delay();

    const shouldFail = !retry
      && this.failWritebackOnceFor.has(todoId)
      && !this.failedWriteback.has(todoId);
    const finished = this.readState();
    const todo = this.requireTodo(finished, todoId);
    if (!todo.writebackKind) throw new Error(`Todo does not support writeback: ${todoId}`);
    todo.status = "completed";
    todo.executionStage = "idle";
    if (shouldFail) {
      this.failedWriteback.add(todoId);
      todo.writebackStatus = "failed";
    } else {
      todo.writebackStatus = "synced";
      todo.resultRef = resultReference(todo.writebackKind, todo.id);
    }
    this.publish(finished, onProgress);
    return this.snapshot(finished);
  }

  private setTaskStage(
    state: ResearchFlowPersistedState,
    todoId: string,
    stage: ResearchExecutionStage,
    status: ResearchTodoStatus,
    writebackStatus: ResearchWritebackStatus,
  ): ResearchFlowPersistedState {
    const todo = this.requireTodo(state, todoId);
    todo.executionStage = stage;
    todo.status = status;
    todo.writebackStatus = writebackStatus;
    return state;
  }

  private publish(
    state: ResearchFlowPersistedState,
    onProgress?: (snapshot: ResearchFlowSnapshot) => void,
  ): void {
    this.writeState(state);
    onProgress?.(this.snapshot(state));
  }

  private requireTodo(state: ResearchFlowPersistedState, todoId: string): ResearchTodo {
    const todo = state.todos.find((item) => item.id === todoId);
    if (!todo) throw new Error(`Unknown research todo: ${todoId}`);
    return todo;
  }

  private batchIdForMessage(messageId: string): string {
    return DEMO_RESEARCH_INCREMENTAL_BATCHES.find(
      (batch) => batch.messages.some((message) => message.id === messageId),
    )?.id ?? "initial";
  }

  private snapshot(state: ResearchFlowPersistedState): ResearchFlowSnapshot {
    const batches = DEMO_RESEARCH_INCREMENTAL_BATCHES.filter((batch) =>
      state.importedBatchIds.includes(batch.id));
    return {
      ...clone(state),
      projectName: DEMO_RESEARCH_DATASET.projectName,
      chatName: DEMO_RESEARCH_DATASET.chatName,
      dateRange: batches.at(-1)?.dateRange ?? DEMO_RESEARCH_DATASET.dateRange,
      members: clone(DEMO_RESEARCH_DATASET.members),
      messages: clone([
        ...DEMO_RESEARCH_DATASET.messages,
        ...batches.flatMap((batch) => batch.messages),
      ]),
      results: clone(mergeResults(DEMO_RESEARCH_DATASET, batches)),
      importedBatches: clone(batches),
      unseenMessageCount: batches
        .filter((batch) => state.unseenBatchIds.includes(batch.id))
        .reduce((count, batch) => count + batch.messages.length, 0),
    };
  }

  private readState(): ResearchFlowPersistedState {
    if (this.volatileState) return clone(this.volatileState);
    try {
      const raw = this.storage?.getItem(RESEARCH_FLOW_STORAGE_KEY);
      if (raw) {
        const parsed: unknown = JSON.parse(raw);
        if (isPersistedState(parsed)) return clone(parsed);
      }
    } catch {
      // Fall through to a clean deterministic demo state.
    }
    return initialState();
  }

  private writeState(state: ResearchFlowPersistedState): void {
    const safeState = clone(state);
    this.volatileState = safeState;
    if (!this.storage) return;
    try {
      this.storage.setItem(RESEARCH_FLOW_STORAGE_KEY, JSON.stringify(safeState));
      this.volatileState = null;
    } catch {
      // Private browsing or storage quotas should not make the demo unusable.
    }
  }

  private delay(): Promise<void> {
    return new Promise((resolve) => window.setTimeout(resolve, this.stageDelayMs));
  }
}

export const syntheticResearchFlowRepository = new SyntheticResearchFlowRepository();

/**
 * Browser-side state for the read-only Canvas home feed.  Canvas remains the
 * source of truth; only presentation settings and local checkmarks live here.
 */
export class CanvasResearchFlowRepository implements ResearchFlowRepository {
  supportsTaskExecution = false;
  isLiveSource = true;
  private snapshot: ResearchFlowSnapshot | null = null;

  constructor(
    token: string,
    private readonly loadPayload: () => Promise<CanvasInformationFlowPayload> = () => fetchCanvasInformationFlow(token),
    private readonly batchPrefix = "canvas",
  ) {}

  async load(): Promise<ResearchFlowSnapshot> {
    const payload = await this.loadPayload();
    const previous = this.snapshot;
    const next = this.snapshotFromPayload(payload, previous);
    this.snapshot = next;
    return clone(next);
  }

  async completeInitialPlayback(): Promise<ResearchFlowSnapshot> {
    return this.update((snapshot) => ({ ...snapshot, initialPlaybackComplete: true }));
  }

  async syncNow(): Promise<ResearchSyncResult> {
    const before = this.snapshot;
    const payload = await this.loadPayload();
    const next = this.snapshotFromPayload(payload, before);
    const beforeIds = new Set(before?.messages.map((message) => message.id) ?? []);
    const messages = next.messages.filter((message) => !beforeIds.has(message.id));
    if (!messages.length) {
      this.snapshot = next;
      return { snapshot: clone(next), batchId: null, messageCount: 0 };
    }
    const batchId = `${this.batchPrefix}-sync-${payload.fetchedAt}`;
    const batch: DemoResearchBatch = {
      id: batchId,
      label: `${payload.projectName} 最新更新`,
      dateRange: "刚刚同步",
      messages,
      results: next.results,
    };
    const snapshot = {
      ...next,
      importedBatchIds: [...next.importedBatchIds, batchId],
      unseenBatchIds: [...next.unseenBatchIds, batchId],
      importedBatches: [...next.importedBatches, batch],
      unseenMessageCount: messages.length,
    };
    this.snapshot = snapshot;
    return { snapshot: clone(snapshot), batchId, messageCount: messages.length };
  }

  async markBatchReviewed(batchId: string): Promise<ResearchFlowSnapshot> {
    return this.update((snapshot) => ({
      ...snapshot,
      unseenBatchIds: snapshot.unseenBatchIds.filter((id) => id !== batchId),
      unseenMessageCount: snapshot.unseenBatchIds.filter((id) => id !== batchId)
        .flatMap((id) => snapshot.importedBatches.find((batch) => batch.id === id)?.messages ?? []).length,
    }));
  }

  async updateSchedule(schedule: ResearchSyncInterval, now = Date.now()): Promise<ResearchFlowSnapshot> {
    return this.update((snapshot) => ({
      ...snapshot,
      schedule,
      nextSyncAt: schedule === "off" ? null : now + RESEARCH_SYNC_INTERVAL_MS[schedule],
    }));
  }

  async addTodoFromMessage(message: DemoResearchMessage, title: string, due: string): Promise<ResearchFlowSnapshot> {
    return this.update((snapshot) => ({
      ...snapshot,
      todos: [...snapshot.todos, {
        id: `local-${Date.now()}`,
        title: title.trim(), owner: "我", due: due.trim(), source: message.source,
        relatedMessageIds: [message.id], batchId: "local", status: "open",
        writebackStatus: "none", executionStage: "idle", createdBy: "manual",
      }],
    }));
  }

  async toggleTodo(todoId: string): Promise<ResearchFlowSnapshot> {
    return this.update((snapshot) => ({
      ...snapshot,
      todos: snapshot.todos.map((todo) => todo.id === todoId
        ? { ...todo, status: todo.status === "completed" ? "open" : "completed" }
        : todo),
    }));
  }

  async runTask(): Promise<ResearchFlowSnapshot> { return this.requireSnapshot(); }
  async submitAndComplete(): Promise<ResearchFlowSnapshot> { return this.requireSnapshot(); }
  async retryWriteback(): Promise<ResearchFlowSnapshot> { return this.requireSnapshot(); }
  async reset(): Promise<ResearchFlowSnapshot> { return this.load(); }

  private snapshotFromPayload(payload: CanvasInformationFlowPayload, previous: ResearchFlowSnapshot | null): ResearchFlowSnapshot {
    const remoteTodos = payload.results.tasks.map((task) => todoFromTask(task, task.source));
    const localTodos = previous?.todos.filter((todo) => todo.createdBy === "manual") ?? [];
    const localStatus = new Map(previous?.todos.map((todo) => [todo.id, todo.status]));
    return {
      version: RESEARCH_FLOW_STATE_VERSION,
      initialPlaybackComplete: previous?.initialPlaybackComplete ?? false,
      importedBatchIds: previous?.importedBatchIds ?? [],
      unseenBatchIds: previous?.unseenBatchIds ?? [],
      lastSyncAt: payload.fetchedAt,
      nextSyncAt: previous?.nextSyncAt ?? null,
      schedule: previous?.schedule ?? "off",
      todos: [...remoteTodos.map((todo) => ({ ...todo, status: localStatus.get(todo.id) ?? todo.status })), ...localTodos],
      projectName: payload.projectName,
      chatName: payload.chatName,
      dateRange: payload.dateRange,
      members: payload.members,
      messages: payload.messages,
      results: payload.results,
      importedBatches: previous?.importedBatches ?? [],
      unseenMessageCount: previous?.unseenMessageCount ?? 0,
    };
  }

  private requireSnapshot(): ResearchFlowSnapshot {
    if (!this.snapshot) throw new Error("Information flow has not loaded yet");
    return clone(this.snapshot);
  }

  private update(mutator: (snapshot: ResearchFlowSnapshot) => ResearchFlowSnapshot): ResearchFlowSnapshot {
    if (!this.snapshot) throw new Error("Information flow has not loaded yet");
    this.snapshot = mutator(this.snapshot);
    return clone(this.snapshot);
  }
}

/** Live home feed combining the connected Canvas account and Feishu bot history. */
export class UnifiedResearchFlowRepository extends CanvasResearchFlowRepository {
  constructor(token: string) {
    super(token, async () => {
      const settled = await Promise.allSettled([
        fetchCanvasInformationFlow(token),
        fetchFeishuInformationFlow(token),
      ]);
      const payloads = settled.flatMap((result) => result.status === "fulfilled" ? [result.value] : []);
      if (payloads.length) return mergeInformationFlows(payloads);
      const failure = settled.find((result) => result.status === "rejected");
      throw (failure && failure.status === "rejected" ? failure.reason : new Error("Unable to load information flow."));
    }, "research-flow");
  }
}

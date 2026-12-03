import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ResearchCompanion } from "@/components/thread/ResearchCompanion";
import { ResearchInformationFlow } from "@/components/thread/ResearchInformationFlow";
import { ResearchWorkspace } from "@/components/thread/ResearchWorkspace";
import {
  DEMO_RESEARCH_DATASET,
  DEMO_RESEARCH_INCREMENTAL_BATCHES,
  RESEARCH_FLOW_INCREMENTAL_TOTAL_MS,
  RESEARCH_FLOW_TOTAL_MS,
} from "@/components/thread/research-demo-data";
import {
  RESEARCH_FLOW_STORAGE_KEY,
  RESEARCH_SYNC_INTERVAL_MS,
  SyntheticResearchFlowRepository,
} from "@/components/thread/research-flow-repository";
import { ThreadComposer } from "@/components/thread/ThreadComposer";

async function flushEffects() {
  await act(async () => {
    await Promise.resolve();
  });
}

describe("research inbox", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("ships deterministic initial history and three incremental batches", () => {
    expect(DEMO_RESEARCH_DATASET.messages).toHaveLength(180);
    expect(DEMO_RESEARCH_DATASET.members).toHaveLength(6);
    expect(DEMO_RESEARCH_DATASET.results.topics).toHaveLength(4);
    expect(DEMO_RESEARCH_DATASET.results.tasks).toHaveLength(5);
    expect(DEMO_RESEARCH_DATASET.results.timeline).toHaveLength(6);
    expect(DEMO_RESEARCH_INCREMENTAL_BATCHES.map((batch) => batch.messages.length)).toEqual([8, 6, 9]);
    expect(new Set(DEMO_RESEARCH_DATASET.messages.map((message) => message.id)).size).toBe(180);
    expect(new Set(DEMO_RESEARCH_DATASET.messages.map((message) => message.source))).toEqual(
      new Set(["feishu", "canvas", "paper", "github"]),
    );
    expect(new Set(DEMO_RESEARCH_DATASET.messages.map((message) => message.category))).toEqual(
      new Set(["discussion", "resource", "decision", "task", "deadline", "experiment"]),
    );
  });

  it("persists ordered sync batches, todo deduplication, and exhausted syncs", async () => {
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    const fresh = await repository.load(1_000);
    expect(fresh.schedule).toBe("off");
    expect(fresh.importedBatchIds).toEqual([]);
    expect(fresh.todos).toHaveLength(5);

    const first = await repository.syncNow(2_000);
    expect(first.messageCount).toBe(8);
    expect(first.snapshot.unseenMessageCount).toBe(8);
    expect(first.snapshot.todos.filter((todo) => todo.batchId === "batch-github-01")).toHaveLength(2);

    await repository.syncNow(3_000);
    await repository.syncNow(4_000);
    const exhausted = await repository.syncNow(5_000);
    expect(exhausted.messageCount).toBe(0);
    expect(exhausted.snapshot.importedBatchIds).toEqual([
      "batch-github-01",
      "batch-canvas-01",
      "batch-feishu-01",
    ]);
    expect(new Set(exhausted.snapshot.todos.map((todo) => todo.id)).size).toBe(exhausted.snapshot.todos.length);

    const restored = await new SyntheticResearchFlowRepository({ storage: window.localStorage }).load(5_000);
    expect(restored.importedBatchIds).toEqual(exhausted.snapshot.importedBatchIds);
    expect(restored.todos).toEqual(exhausted.snapshot.todos);
  });

  it("runs at most one overdue scheduled sync and resets the next deadline from now", async () => {
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    const start = 10_000;
    await repository.updateSchedule("30m", start);

    const muchLater = start + 12 * RESEARCH_SYNC_INTERVAL_MS["30m"];
    const loaded = await repository.load(muchLater);
    expect(loaded.importedBatchIds).toEqual(["batch-github-01"]);
    expect(loaded.nextSyncAt).toBe(muchLater + RESEARCH_SYNC_INTERVAL_MS["30m"]);

    const loadedAgain = await repository.load(muchLater);
    expect(loadedAgain.importedBatchIds).toEqual(["batch-github-01"]);
  });

  it("recovers a corrupt or incompatible local state without touching other keys", async () => {
    localStorage.setItem(RESEARCH_FLOW_STORAGE_KEY, "not-json");
    localStorage.setItem("unrelated", "keep-me");
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    const recovered = await repository.load();
    expect(recovered.messages).toHaveLength(180);
    expect(recovered.todos).toHaveLength(5);
    expect(localStorage.getItem("unrelated")).toBe("keep-me");
  });

  it("models execution failure separately from writeback failure and supports retries", async () => {
    vi.useFakeTimers();
    const repository = new SyntheticResearchFlowRepository({
      storage: window.localStorage,
      stageDelayMs: 10,
      failExecutionOnceFor: ["task-privacy"],
      failWritebackOnceFor: ["task-performance"],
    });

    const failedRun = repository.runTask("task-privacy");
    await act(async () => vi.runAllTimersAsync());
    expect((await failedRun).todos.find((todo) => todo.id === "task-privacy")?.status).toBe("failed");

    const successfulRetry = repository.runTask("task-privacy");
    await act(async () => vi.runAllTimersAsync());
    const retriedTodo = (await successfulRetry).todos.find((todo) => todo.id === "task-privacy");
    expect(retriedTodo).toMatchObject({ status: "completed", writebackStatus: "synced" });

    const failedWriteback = repository.runTask("task-performance");
    await vi.runAllTimersAsync();
    const failedWritebackTodo = (await failedWriteback).todos.find((todo) => todo.id === "task-performance");
    expect(failedWritebackTodo).toMatchObject({ status: "completed", writebackStatus: "failed" });

    const retryWriteback = repository.retryWriteback("task-performance");
    await vi.runAllTimersAsync();
    expect((await retryWriteback).todos.find((todo) => todo.id === "task-performance")?.writebackStatus).toBe("synced");
  });

  it("plays the initial import and keeps the Flood-to-results layout after settling", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-22T12:00:00Z"));
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    render(<ResearchInformationFlow repository={repository} />);
    await flushEffects();

    const flow = screen.getByTestId("research-information-flow");
    expect(flow).toHaveAttribute("data-mode", "playback");
    expect(flow).toHaveAttribute("data-phase", "collecting");
    expect(screen.getByTestId("research-flow-message-count")).toHaveTextContent("0 messages");

    act(() => vi.advanceTimersByTime(5_500));
    expect(flow).toHaveAttribute("data-phase", "cleaning");
    expect(screen.getByTestId("research-flow-message-count")).toHaveTextContent("180 messages");

    act(() => vi.advanceTimersByTime(2_000));
    expect(flow).toHaveAttribute("data-phase", "understanding");
    expect(screen.getByRole("tab", { name: "Tasks 5" })).toBeDisabled();

    act(() => vi.advanceTimersByTime(RESEARCH_FLOW_TOTAL_MS - 7_500));
    await flushEffects();
    expect(flow).toHaveAttribute("data-mode", "flow");
    expect(screen.getByRole("tab", { name: "Tasks 5" })).toBeEnabled();
    expect(screen.getByRole("tab", { name: "Timeline 6" })).toBeEnabled();
    expect(screen.queryByRole("tab", { name: /Topics/ })).not.toBeInTheDocument();
    expect((await repository.load()).initialPlaybackComplete).toBe(true);
  });

  it("keeps incremental sync silent until review and plays only the six-second delta", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-22T12:00:00Z"));
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    render(<ResearchInformationFlow repository={repository} />);
    await flushEffects();

    fireEvent.click(screen.getByRole("button", { name: "Skip to structured results" }));
    await flushEffects();
    expect(screen.getByTestId("research-information-flow")).toHaveAttribute("data-mode", "flow");

    fireEvent.click(screen.getByRole("button", { name: /Sync now/ }));
    await flushEffects();
    expect(screen.getByRole("button", { name: /8 new messages are ready/ })).toBeInTheDocument();
    expect(screen.getByTestId("research-information-flow")).toHaveAttribute("data-mode", "flow");

    fireEvent.click(screen.getByRole("button", { name: /8 new messages are ready/ }));
    expect(screen.getByTestId("research-information-flow")).toHaveAttribute("data-mode", "playback");
    expect(screen.getByTestId("research-flow-message-count")).toHaveTextContent("0 messages");

    act(() => vi.advanceTimersByTime(RESEARCH_FLOW_INCREMENTAL_TOTAL_MS));
    await flushEffects();
    expect(screen.getByTestId("research-information-flow")).toHaveAttribute("data-mode", "flow");
    expect((await repository.load()).unseenMessageCount).toBe(0);
    expect(screen.getByText("修复来源筛选后的卡片高度")).toBeInTheDocument();
  });

  it("allows a task to be checked directly in the structured results", async () => {
    vi.useFakeTimers();
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    render(<ResearchInformationFlow repository={repository} />);
    await flushEffects();
    fireEvent.click(screen.getByRole("button", { name: "Skip to structured results" }));
    await flushEffects();

    const task = screen.getByText("落实历史消息脱敏规则").closest("article");
    expect(task).not.toBeNull();
    fireEvent.click(within(task!).getByRole("button", { name: /Mark .* complete locally/ }));
    await flushEffects();
    expect(within(task!).getByRole("button", { name: /Reopen .* locally/ })).toBeInTheDocument();
  });

  it("settles immediately when reduced motion is requested", async () => {
    vi.spyOn(window, "matchMedia").mockImplementation((query) => ({
      matches: query === "(prefers-reduced-motion: reduce)",
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    const repository = new SyntheticResearchFlowRepository({ storage: window.localStorage });
    render(<ResearchInformationFlow repository={repository} />);
    await flushEffects();
    await waitFor(() => expect(screen.getByTestId("research-information-flow")).toHaveAttribute("data-mode", "flow"));
    expect(screen.getByTestId("research-flow-message-count")).toHaveTextContent("180 messages");
  });

  it("keeps research prompts in the Blue Tiger menu instead of a large action grid", async () => {
    const user = userEvent.setup();
    const onSelectAction = vi.fn();
    render(
      <ResearchWorkspace
        greeting="What should we work on?"
        companion={<ResearchCompanion isStreaming={false} onSelectAction={onSelectAction} />}
      />,
    );
    expect(screen.queryByRole("button", { name: "Organize meeting notes" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Open Blue Tiger Assistant/ }));
    await user.click(screen.getByRole("menuitem", { name: "Organize meeting notes" }));
    expect(onSelectAction).toHaveBeenCalledWith("meeting");
  });
});

describe("research workspace compatibility", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("inserts research prompts without discarding an existing draft", () => {
    const onSend = vi.fn();
    const { rerender } = render(<ThreadComposer onSend={onSend} promptInsertion={{ id: 1, text: "First research prompt" }} />);
    const input = screen.getByLabelText("Message input") as HTMLTextAreaElement;
    expect(input).toHaveValue("First research prompt");
    fireEvent.change(input, { target: { value: "My existing notes" } });
    rerender(<ThreadComposer onSend={onSend} promptInsertion={{ id: 2, text: "Second research prompt" }} />);
    expect(input).toHaveValue("My existing notes\n\nSecond research prompt");
    expect(onSend).not.toHaveBeenCalled();
  });

  it("moves the companion from working to complete feedback and back to ready", () => {
    vi.useFakeTimers();
    const onSelectAction = vi.fn();
    const { rerender } = render(<ResearchCompanion isStreaming={false} onSelectAction={onSelectAction} />);
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-status", "idle");
    rerender(<ResearchCompanion isStreaming onSelectAction={onSelectAction} />);
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-status", "working");
    rerender(<ResearchCompanion isStreaming={false} onSelectAction={onSelectAction} />);
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-status", "complete");
    act(() => vi.advanceTimersByTime(2400));
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-status", "idle");
  });

  it("persists the compact mobile companion preference", async () => {
    const user = userEvent.setup();
    const onSelectAction = vi.fn();
    const { unmount } = render(<ResearchCompanion isStreaming={false} onSelectAction={onSelectAction} />);
    await user.click(screen.getByRole("button", { name: /Open Blue Tiger Assistant/ }));
    await user.click(screen.getByText("Collapse assistant"));
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-collapsed", "true");
    unmount();
    render(<ResearchCompanion isStreaming={false} onSelectAction={onSelectAction} />);
    expect(screen.getByTestId("research-companion")).toHaveAttribute("data-collapsed", "true");
  });
});

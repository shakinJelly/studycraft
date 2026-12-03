import { describe, expect, it } from "vitest";

import { normalizeActivityTimeline } from "@/lib/activity-timeline";
import { citationsForTurn } from "@/lib/citations";
import type { UIMessage } from "@/lib/types";

function traceMessage(toolEvents: UIMessage["toolEvents"]): UIMessage {
  return {
    id: "trace-1",
    role: "tool",
    kind: "trace",
    content: "read sources",
    toolEvents,
    createdAt: 2,
  };
}

describe("source citations", () => {
  it("extracts and deduplicates web, Discourse, and Piazza URLs from tool results", () => {
    const trace = traceMessage([
      {
        phase: "end",
        name: "web_search",
        result: "Results for: chips\n\n1. Chip outlook\n   https://news.example.com/chips\n   Summary",
      },
      {
        phase: "end",
        name: "discourse_read_topic",
        result: JSON.stringify({
          forum: "shuiyuan",
          title: "芯片行业讨论",
          url: "https://shuiyuan.sjtu.edu.cn/t/chips/478136",
        }),
      },
      {
        phase: "end",
        name: "piazza_get_post",
        result: JSON.stringify({
          subject: "Project FAQ",
          url: "https://piazza.com/class/course1/post/17",
        }),
      },
      {
        phase: "end",
        name: "web_fetch",
        result: JSON.stringify({
          url: "javascript:alert(1)",
          text: "# unsafe",
        }),
      },
    ]);

    expect(citationsForTurn([trace])).toEqual([
      {
        title: "Chip outlook",
        url: "https://news.example.com/chips",
        source: "news.example.com",
      },
      {
        title: "芯片行业讨论",
        url: "https://shuiyuan.sjtu.edu.cn/t/chips/478136",
        source: "shuiyuan",
      },
      {
        title: "Project FAQ",
        url: "https://piazza.com/class/course1/post/17",
        source: "Piazza",
      },
    ]);
  });

  it("attaches real tool citations to the final assistant answer", () => {
    const messages: UIMessage[] = [
      {
        id: "user-1",
        role: "user",
        content: "What does the forum say?",
        turnId: "turn-1",
        turnSeq: 0,
        createdAt: 1,
      },
      {
        ...traceMessage([{
          phase: "end",
          name: "discourse_read_topic",
          result: JSON.stringify({
            title: "Transfer guide",
            forum: "shuiyuan",
            url: "https://shuiyuan.sjtu.edu.cn/t/transfer/478136",
          }),
        }]),
        turnId: "turn-1",
        turnSeq: 1,
      },
      {
        id: "answer-1",
        role: "assistant",
        content: "Here is the summary.",
        turnId: "turn-1",
        turnSeq: 2,
        createdAt: 3,
      },
    ];

    const units = normalizeActivityTimeline(messages);
    const answer = units.find(
      (unit) => unit.type === "message" && unit.message.id === "answer-1",
    );
    expect(answer?.type).toBe("message");
    if (answer?.type !== "message") return;
    expect(answer.message.citations).toEqual([{
      title: "Transfer guide",
      url: "https://shuiyuan.sjtu.edu.cn/t/transfer/478136",
      source: "shuiyuan",
    }]);
  });
});

import type { ToolProgressEvent, UIMessage, UIMessageCitation } from "@/lib/types";

const SOURCE_TOOL_NAMES = new Set([
  "web_search",
  "web_fetch",
  "discourse_search",
  "discourse_read_topic",
  "piazza_get_feed",
  "piazza_get_post",
  "custom_site_read",
]);
const MAX_CITATIONS = 12;

interface RawCitation {
  title: string;
  url: string;
  source?: string;
}

function parseToolResult(value: unknown): unknown {
  if (typeof value !== "string") return value;
  const text = value.trim();
  if (!text.startsWith("{") && !text.startsWith("[")) return text;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

function safeHttpUrl(value: unknown): string | null {
  if (typeof value !== "string" || !value.trim()) return null;
  try {
    const url = new URL(value.trim());
    return url.protocol === "http:" || url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function sourceLabel(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./i, "");
  } catch {
    return url;
  }
}

function headingFromText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const match = value.match(/^#\s+(.+)$/m);
  return match?.[1]?.trim() || null;
}

function textValue(record: Record<string, unknown>, keys: string[]): string | null {
  for (const key of keys) {
    const value = record[key];
    if (typeof value === "string" && value.trim()) return value.trim();
    if (typeof value === "number" && Number.isFinite(value)) return String(value);
  }
  return null;
}

function webSearchCitations(result: unknown): RawCitation[] {
  if (typeof result !== "string") return objectCitations(result);
  const lines = result.split(/\r?\n/);
  const citations: RawCitation[] = [];
  for (let index = 0; index < lines.length; index += 1) {
    const titleMatch = lines[index].trim().match(/^\d+\.\s+(.+)$/);
    if (!titleMatch) continue;
    for (let next = index + 1; next < Math.min(lines.length, index + 4); next += 1) {
      const url = safeHttpUrl(lines[next].trim());
      if (!url) continue;
      citations.push({ title: titleMatch[1].trim(), url });
      break;
    }
  }
  return citations;
}

function objectCitations(value: unknown): RawCitation[] {
  const citations: RawCitation[] = [];
  const visit = (candidate: unknown, fallbackTitle?: string) => {
    if (Array.isArray(candidate)) {
      candidate.forEach((item) => visit(item, fallbackTitle));
      return;
    }
    if (!candidate || typeof candidate !== "object") return;
    const record = candidate as Record<string, unknown>;
    const url = safeHttpUrl(record.finalUrl) ?? safeHttpUrl(record.url);
    if (url && !record.error) {
      const title = textValue(record, ["title", "subject", "name"])
        ?? headingFromText(record.text)
        ?? fallbackTitle
        ?? sourceLabel(url);
      citations.push({
        title,
        url,
        source: textValue(record, ["forum", "site"]) ?? undefined,
      });
    }
    for (const key of ["topics", "posts", "results", "items", "sources"]) {
      visit(record[key], fallbackTitle);
    }
  };
  visit(value);
  return citations;
}

function citationsFromEvent(event: ToolProgressEvent): UIMessageCitation[] {
  const name = typeof event.name === "string" ? event.name : "";
  if (event.phase !== "end") return [];
  if (!SOURCE_TOOL_NAMES.has(name) && !name.startsWith("canvas_")) return [];
  const result = parseToolResult(event.result);
  const raw = name === "web_search" ? webSearchCitations(result) : objectCitations(result);
  return raw.map(({ title, url, source }) => ({
    title,
    url,
    source: name.startsWith("piazza_")
      ? "Piazza"
      : name.startsWith("discourse_")
        ? source || "Discourse"
        : source || sourceLabel(url),
  }));
}

export function citationsForTurn(messages: UIMessage[]): UIMessageCitation[] {
  const citations: UIMessageCitation[] = [];
  const seen = new Set<string>();
  const add = (citation: UIMessageCitation) => {
    const url = safeHttpUrl(citation.url);
    if (!url || seen.has(url) || citations.length >= MAX_CITATIONS) return;
    seen.add(url);
    citations.push({ ...citation, url });
  };

  for (const message of messages) {
    message.citations?.forEach(add);
    for (const event of message.toolEvents ?? []) {
      citationsFromEvent(event).forEach(add);
    }
  }
  return citations;
}

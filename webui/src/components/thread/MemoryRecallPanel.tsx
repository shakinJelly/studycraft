import { useState } from "react";
import { Brain, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";
import type { UIMemoryChat } from "@/lib/types";

/** Turn the backend "YYYY-MM-DD HH:MM" stamp into a short relative day
 * ("Today" / "Yesterday" / "Mar 3, 2026"). Falls back to the raw string. */
function relativeDay(ts: string | undefined, t: (k: string, o: Record<string, unknown>) => string): string {
  if (!ts) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ts.trim());
  if (!m) return ts;
  const [, y, mo, d] = m;
  const date = new Date(Number(y), Number(mo) - 1, Number(d));
  if (Number.isNaN(date.getTime())) return ts;
  const startOfDay = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diffDays = Math.round((startOfDay(new Date()) - startOfDay(date)) / 86_400_000);
  if (diffDays <= 0) return t("message.memoryToday", { defaultValue: "Today" });
  if (diffDays === 1) return t("message.memoryYesterday", { defaultValue: "Yesterday" });
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

/**
 * "Memory · N" disclosure listing the past conversations recalled into the
 * current turn's context. The data is exactly what the backend injected as
 * Recent History — a transparent, non-fabricated view of what informed the
 * answer, mirroring the memory-reference panels in ChatGPT/Claude.
 */
export function MemoryRecallPanel({ chats }: { chats: UIMemoryChat[] }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (!chats.length) return null;

  return (
    <div className="w-full">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "group flex max-w-full items-center gap-1.5 rounded-md px-1 py-1",
          "text-[12.5px] text-muted-foreground/72 transition-colors hover:text-muted-foreground",
        )}
        aria-expanded={open}
        data-testid="memory-recall-toggle"
      >
        <Brain className="h-3.5 w-3.5 shrink-0 text-muted-foreground/60" aria-hidden />
        <span className="font-medium">
          {t("message.memoryRecall", { defaultValue: "Memory" })}
          <span className="ml-1 tabular-nums text-muted-foreground/55">· {chats.length}</span>
        </span>
        <ChevronRight
          aria-hidden
          className={cn(
            "h-3.5 w-3.5 shrink-0 transition-transform duration-200",
            open && "rotate-90",
          )}
        />
      </button>
      {open && (
        <ul className="ml-1 mt-1 flex flex-col gap-1 pl-2" data-testid="memory-recall-list">
          {chats.map((chat, index) => {
            const day = relativeDay(chat.timestamp, t);
            return (
              <li
                key={`${chat.key}-${index}`}
                className="min-w-0 text-[12px] leading-snug text-muted-foreground/85"
              >
                <span className="text-muted-foreground/55">
                  {chat.is_current
                    ? t("message.memoryThisChat", { defaultValue: "This chat" })
                    : t("message.memoryPastChat", { defaultValue: "Past chat" })}
                </span>
                {chat.title ? (
                  <span className="font-medium text-muted-foreground">: {chat.title}</span>
                ) : null}
                {day ? <span className="text-muted-foreground/55"> ({day})</span> : null}
                {chat.snippet ? (
                  <span className="text-muted-foreground/75"> — {chat.snippet}</span>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

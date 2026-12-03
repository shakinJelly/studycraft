import { useEffect, useRef, useState } from "react";
import { ChevronRight, CircleDashed } from "lucide-react";
import { useTranslation } from "react-i18next";

import { StreamingLabelSheen } from "@/components/MessageBubble";
import { cn } from "@/lib/utils";

/** Format elapsed milliseconds the same way the activity cluster does
 * (``Thinking for {{duration}}``), so the pre-token indicator and the live
 * reasoning timeline read as one continuous "thinking" duration. */
function formatThinkingDuration(ms: number): string {
  const seconds = ms > 0 && ms < 1000 ? 1 : Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return rest ? `${minutes}m ${rest}s` : `${minutes}m`;
}

/**
 * Pre-first-token "Thinking…" indicator.
 *
 * Rendered under the latest user turn while the agent is working but has not
 * yet emitted any reasoning, tool trace, or answer text — the window that
 * previously showed only a bare spinner (or nothing at all), leaving the user
 * unsure whether the system was frozen. As soon as the model streams reasoning
 * or an answer, an assistant/activity unit takes over and this unmounts, so the
 * elapsed timer flows straight into the "Thinking for {{duration}}" header.
 *
 * The label is a toggle (matching the activity cluster's expandable header): a
 * click reveals a short "the model's thinking will appear here" affordance so
 * the indicator is no longer a dead-end. The moment reasoning starts streaming,
 * this hands off to the activity cluster — which is already expanded while the
 * turn is live — so the reasoning streams in continuously.
 */
export function PendingTurnIndicator({ startedAtMs }: { startedAtMs?: number }) {
  const { t } = useTranslation();
  // Prefer the caller's turn-start timestamp when it is a plausible epoch-ms
  // value; otherwise anchor to mount time so a bad/legacy timestamp can never
  // produce a nonsensical elapsed reading.
  const anchorRef = useRef(
    typeof startedAtMs === "number" && startedAtMs > 1_000_000_000_000
      ? startedAtMs
      : Date.now(),
  );
  const [now, setNow] = useState(() => Date.now());
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(id);
  }, []);

  const elapsed = Math.max(0, now - anchorRef.current);
  const label =
    elapsed >= 1000
      ? t("message.activityThinkingFor", {
          duration: formatThinkingDuration(elapsed),
          defaultValue: "Thinking for {{duration}}",
        })
      : t("message.reasoningStreaming", { defaultValue: "Thinking…" });

  return (
    <div
      className="flex w-full flex-col"
      data-testid="pending-turn-indicator"
      role="status"
      aria-live="polite"
      aria-label={label}
    >
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className={cn(
          "group flex max-w-full items-center gap-1.5 rounded-md px-1 py-1",
          "text-[12.5px] text-muted-foreground/72 transition-colors hover:text-muted-foreground",
        )}
      >
        <CircleDashed
          className="h-3.5 w-3.5 shrink-0 animate-spin text-muted-foreground/55"
          strokeWidth={1.8}
          aria-hidden
        />
        <StreamingLabelSheen active className="min-w-0">
          {label}
        </StreamingLabelSheen>
        <ChevronRight
          aria-hidden
          className={cn(
            "h-3.5 w-3.5 shrink-0 transition-transform duration-200",
            expanded && "rotate-90",
          )}
        />
      </button>

      {expanded ? (
        <div className="ml-1 mt-1 pl-1">
          <div className="min-w-0 border-l border-muted-foreground/14 pl-3">
            <p className="text-[12.5px] italic leading-5 text-muted-foreground/70">
              {t("message.reasoningPending", {
                defaultValue: "The model's thinking will appear here as it starts.",
              })}
            </p>
            <div className="mt-1.5 space-y-1.5" aria-hidden>
              <span className="block h-2 w-4/5 animate-pulse rounded-full bg-muted-foreground/12" />
              <span className="block h-2 w-3/5 animate-pulse rounded-full bg-muted-foreground/12 [animation-delay:150ms]" />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

import { Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  RESEARCH_ACTIONS,
  type ResearchActionKey,
} from "@/components/thread/ResearchWorkspace";

const COLLAPSED_STORAGE_KEY = "nanobot.webui.researchCompanionCollapsed.v1";
const COMPLETE_FEEDBACK_MS = 2400;

type CompanionStatus = "idle" | "working" | "complete";

const STATUS_ASSET: Record<CompanionStatus, string> = {
  idle: "/brand/blue-tiger/idle.webp",
  working: "/brand/blue-tiger/working.webp",
  complete: "/brand/blue-tiger/complete.webp",
};

function readCollapsed(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(COLLAPSED_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

interface ResearchCompanionProps {
  isStreaming: boolean;
  hasError?: boolean;
  onSelectAction: (key: ResearchActionKey) => void;
}

export function ResearchCompanion({
  isStreaming,
  hasError = false,
  onSelectAction,
}: ResearchCompanionProps) {
  const { t } = useTranslation();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [showComplete, setShowComplete] = useState(false);
  const previousStreamingRef = useRef(isStreaming);

  useEffect(() => {
    const wasStreaming = previousStreamingRef.current;
    previousStreamingRef.current = isStreaming;

    if (isStreaming) {
      setShowComplete(false);
      return undefined;
    }
    if (!wasStreaming || hasError) return undefined;

    setShowComplete(true);
    const timeout = window.setTimeout(() => setShowComplete(false), COMPLETE_FEEDBACK_MS);
    return () => window.clearTimeout(timeout);
  }, [hasError, isStreaming]);

  const status: CompanionStatus = isStreaming
    ? "working"
    : showComplete
      ? "complete"
      : "idle";
  const statusLabel = t(`thread.research.companion.status.${status}`);

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current;
      try {
        window.localStorage.setItem(COLLAPSED_STORAGE_KEY, next ? "1" : "0");
      } catch {
        // The companion remains usable when storage is unavailable.
      }
      return next;
    });
  };

  return (
    <div
      className="research-companion"
      data-collapsed={collapsed ? "true" : "false"}
      data-status={status}
      data-testid="research-companion"
    >
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            className="research-companion-trigger"
            aria-label={t("thread.research.companion.open", { status: statusLabel })}
          >
            <span className="research-companion-orbit" aria-hidden />
            <img
              src={STATUS_ASSET[status]}
              alt=""
              className="research-companion-full-image"
              draggable={false}
            />
            <img
              src="/brand/blue-tiger/compact.webp"
              alt=""
              className="research-companion-compact-image"
              draggable={false}
            />
            <span className="research-companion-status">{statusLabel}</span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          side="top"
          align="end"
          sideOffset={10}
          className="research-companion-menu w-[17rem] rounded-lg p-1.5"
        >
          <DropdownMenuLabel className="flex items-center justify-between gap-3 px-2 py-1.5">
            <span>{t("thread.research.companion.name")}</span>
            <span className="font-normal text-muted-foreground">{statusLabel}</span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          {RESEARCH_ACTIONS.map(({ key, icon: Icon }) => (
            <DropdownMenuItem
              key={key}
              className="rounded-md"
              onSelect={() => onSelectAction(key)}
            >
              <Icon className="h-4 w-4 text-primary" aria-hidden />
              <span>{t(`thread.research.actions.${key}.title`)}</span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator className="md:hidden" />
          <DropdownMenuItem
            className="rounded-md md:hidden"
            onSelect={toggleCollapsed}
          >
            {collapsed ? (
              <Maximize2 className="h-4 w-4" aria-hidden />
            ) : (
              <Minimize2 className="h-4 w-4" aria-hidden />
            )}
            <span>
              {t(
                collapsed
                  ? "thread.research.companion.expand"
                  : "thread.research.companion.collapse",
              )}
            </span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

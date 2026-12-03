import type { ReactNode } from "react";
import {
  FileSearch,
  LayoutDashboard,
  MessagesSquare,
  Route,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { ResearchInformationFlow } from "@/components/thread/ResearchInformationFlow";

export const RESEARCH_ACTION_KEYS = [
  "meeting",
  "course",
  "paper",
  "roadmap",
] as const;

export type ResearchActionKey = (typeof RESEARCH_ACTION_KEYS)[number];

interface ResearchActionDefinition {
  key: ResearchActionKey;
  icon: LucideIcon;
  tone: "cyan" | "gold" | "green" | "rose";
}

export const RESEARCH_ACTIONS: ResearchActionDefinition[] = [
  { key: "meeting", icon: MessagesSquare, tone: "cyan" },
  { key: "course", icon: LayoutDashboard, tone: "gold" },
  { key: "paper", icon: FileSearch, tone: "green" },
  { key: "roadmap", icon: Route, tone: "rose" },
];

interface ResearchWorkspaceProps {
  greeting: string;
  companion?: ReactNode;
  token?: string;
  onSelectAction?: (key: ResearchActionKey) => void;
}

export function ResearchWorkspace({
  greeting,
  companion,
  token,
}: ResearchWorkspaceProps) {
  const { t } = useTranslation();

  return (
    <section
      className="research-workspace w-full"
      aria-label={t("thread.research.ariaLabel")}
    >
      {companion ? (
        <div className="research-workspace-companion">{companion}</div>
      ) : null}
      <header className="research-workspace-heading text-center">
        <div className="research-workspace-kicker">
          <Sparkles className="h-3.5 w-3.5" aria-hidden />
          <span>{t("thread.research.kicker")}</span>
        </div>
        <h1 className="text-balance text-[34px] font-normal leading-tight tracking-normal text-foreground sm:text-[44px]">
          {greeting}
        </h1>
      </header>

      <ResearchInformationFlow token={token} />

    </section>
  );
}

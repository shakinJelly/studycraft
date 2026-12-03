import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  Check,
  ExternalLink,
  Github,
  Globe,
  GraduationCap,
  Loader2,
  MessageSquare,
  MessagesSquare,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
} from "lucide-react";

import { SegmentedControl } from "@/components/settings/SettingsView";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  createCustomSite,
  createDiscourseSite,
  deleteCustomSite,
  deleteDiscourseSite,
  updateCanvasIntegration,
  updateCustomSite,
  updateDiscourseSite,
  updateFeishuIntegration,
  updateGithubIntegration,
  updatePiazzaIntegration,
} from "@/lib/api";
import type {
  CustomSiteInfo,
  DiscourseSiteInfo,
  IntegrationsPayload,
  SettingsPayload,
} from "@/lib/types";

type AuthKind = "cookie" | "bearer" | "header";

const EMPTY_INTEGRATIONS: IntegrationsPayload = {
  canvas: { configured: false, env_fallback: false },
  github: { configured: false, gh_cli_available: false, env_fallback: false },
  piazza: { configured: false, env_fallback: false },
  discourse_sites: [],
  feishu: { configured: false, enabled: false, domain: "feishu" },
  custom_sites: [],
};

const DEFAULT_CANVAS_BASE_URL = "https://oc.sjtu.edu.cn";

function canvasProfileSettingsUrl(baseUrl: string): string {
  try {
    const url = new URL(baseUrl.trim() || DEFAULT_CANVAS_BASE_URL);
    if (url.protocol !== "https:" && url.protocol !== "http:") {
      return `${DEFAULT_CANVAS_BASE_URL}/profile/settings`;
    }
    url.pathname = "/profile/settings";
    url.search = "";
    url.hash = "";
    return url.toString();
  } catch {
    return `${DEFAULT_CANVAS_BASE_URL}/profile/settings`;
  }
}

export function IntegrationsSettings({
  settings,
  token,
  onApplied,
  onRestart,
  isRestarting = false,
  requiresRestartPending = false,
  onBrowseApps,
}: {
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
  onRestart?: () => void;
  isRestarting?: boolean;
  requiresRestartPending?: boolean;
  onBrowseApps?: () => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const integrations = settings.integrations ?? EMPTY_INTEGRATIONS;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-1">
        <p className="max-w-[42rem] text-[13px] leading-6 text-muted-foreground">
          {tx(
            "settings.integrations.description",
            "Connect the apps and sites nanobot can read from in chat. Each connection stays on this machine.",
          )}
        </p>
      </div>

      {requiresRestartPending && onRestart ? (
        <div className="flex min-h-[48px] items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-50/60 px-4 py-3 dark:bg-amber-500/10">
          <p className="text-[13px] leading-5 text-amber-900 dark:text-amber-200">
            {tx(
              "settings.integrations.restartNotice",
              "Connection saved. Restart the engine to load or unload its tools.",
            )}
          </p>
          <Button
            size="sm"
            variant="ghost"
            onClick={onRestart}
            disabled={isRestarting}
            className="shrink-0 rounded-full"
          >
            {isRestarting ? (
              <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden />
            ) : (
              <RotateCcw className="mr-1.5 h-3.5 w-3.5" aria-hidden />
            )}
            {isRestarting ? t("app.system.restarting") : t("app.system.restart")}
          </Button>
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2">
        <CanvasCard settings={settings} token={token} onApplied={onApplied} />
        <PiazzaCard settings={settings} token={token} onApplied={onApplied} />
        <GithubCard settings={settings} token={token} onApplied={onApplied} />
        {!settings.personal_runtime ? (
          <FeishuCard settings={settings} token={token} onApplied={onApplied} />
        ) : null}
      </div>

      <DiscourseSitesSection
        sites={integrations.discourse_sites ?? []}
        token={token}
        onApplied={onApplied}
      />

      <CustomSitesSection
        sites={integrations.custom_sites}
        token={token}
        onApplied={onApplied}
      />

      {onBrowseApps ? (
        <button
          type="button"
          onClick={onBrowseApps}
          className="inline-flex items-center gap-1 text-[12.5px] font-medium text-muted-foreground hover:text-foreground"
        >
          {tx("settings.integrations.browseApps", "Browse all app CLIs & MCP servers")}
          <ExternalLink className="h-3.5 w-3.5" aria-hidden />
        </button>
      ) : null}
    </div>
  );
}

// --- Card shell -------------------------------------------------------------

function IntegrationCard({
  icon,
  title,
  subtitle,
  connected,
  children,
}: {
  icon: ReactNode;
  title: string;
  subtitle: string;
  connected: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border/60 bg-card/60 p-4">
      <div className="flex items-start gap-3">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-muted text-foreground/80">
          {icon}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-[13.5px] font-medium text-foreground">{title}</span>
            {connected ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-1.5 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:text-emerald-300">
                <Check className="h-3 w-3" aria-hidden />
                {tx("settings.integrations.connected", "Connected")}
              </span>
            ) : null}
          </div>
          <p className="mt-0.5 line-clamp-2 text-[12px] leading-4 text-muted-foreground">{subtitle}</p>
        </div>
      </div>
      <div className="mt-auto flex items-center justify-end gap-2">{children}</div>
    </div>
  );
}

function GuidanceLink({ href, label }: { href: string; label: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 text-[12px] font-medium text-primary hover:underline"
    >
      {label}
      <ExternalLink className="h-3 w-3" aria-hidden />
    </a>
  );
}

function useAsyncAction(onApplied: (payload: SettingsPayload) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<SettingsPayload>, after?: () => void) => {
    setBusy(true);
    setError(null);
    try {
      const payload = await fn();
      onApplied(payload);
      after?.();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

// --- Canvas -----------------------------------------------------------------

function CanvasCard({
  settings,
  token,
  onApplied,
}: {
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const canvas = settings.integrations?.canvas ?? EMPTY_INTEGRATIONS.canvas;
  const [open, setOpen] = useState(false);
  const [accessToken, setAccessToken] = useState("");
  const [baseUrl, setBaseUrl] = useState(canvas.base_url ?? "");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (open) {
      setAccessToken("");
      setBaseUrl(canvas.base_url ?? "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  return (
    <IntegrationCard
      icon={<GraduationCap className="h-4.5 w-4.5" />}
      title={tx("settings.integrations.canvas.title", "Canvas LMS")}
      subtitle={tx(
        "settings.integrations.canvas.subtitle",
        "Read courses, files, assignments, and grades from your Canvas account.",
      )}
      connected={canvas.configured}
    >
      <Button size="sm" variant={canvas.configured ? "outline" : "default"} onClick={() => setOpen(true)} className="rounded-full">
        {canvas.configured
          ? tx("settings.integrations.manage", "Manage")
          : tx("settings.integrations.connect", "Connect")}
      </Button>

      <Dialog open={open} onOpenChange={setOpen} modal={false}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{tx("settings.integrations.canvas.title", "Canvas LMS")}</DialogTitle>
            <DialogDescription>
              {tx(
                "settings.integrations.canvas.help",
                "Create an access token in Canvas → Account → Settings → Approved Integrations, then paste it here.",
              )}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <LabeledField label={tx("settings.integrations.canvas.token", "Access token")}>
              <Input
                type="password"
                value={accessToken}
                onChange={(e) => setAccessToken(e.target.value)}
                placeholder={canvas.token_hint ?? "1234~…"}
                className="h-9 rounded-lg text-[13px]"
              />
            </LabeledField>
            <LabeledField label={tx("settings.integrations.canvas.baseUrl", "Canvas URL")}>
              <Input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://oc.sjtu.edu.cn"
                className="h-9 rounded-lg text-[13px]"
              />
            </LabeledField>
            <GuidanceLink
              href={canvasProfileSettingsUrl(baseUrl)}
              label={tx(
                "settings.integrations.canvas.openSettings",
                "Open Canvas account settings",
              )}
            />
            {canvas.env_fallback ? (
              <p className="text-[11.5px] text-muted-foreground">
                {tx(
                  "settings.integrations.canvas.envNote",
                  "A CANVAS_ACCESS_TOKEN environment variable is set and used as a fallback.",
                )}
              </p>
            ) : null}
            {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
          </div>
          <DialogFooter className="gap-2 sm:justify-between">
            {canvas.configured ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => run(() => updateCanvasIntegration(token, { token: "" }), () => setOpen(false))}
                disabled={busy}
                className="rounded-full text-destructive hover:text-destructive"
              >
                {tx("settings.integrations.disconnect", "Disconnect")}
              </Button>
            ) : (
              <span />
            )}
            <Button
              size="sm"
              onClick={() =>
                run(
                  () =>
                    updateCanvasIntegration(token, {
                      ...(accessToken.trim() ? { token: accessToken.trim() } : {}),
                      baseUrl: baseUrl.trim(),
                    }),
                  () => setOpen(false),
                )
              }
              disabled={busy || (!accessToken.trim() && !canvas.configured)}
              className="rounded-full"
            >
              {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {tx("settings.integrations.save", "Save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </IntegrationCard>
  );
}

// --- Piazza -----------------------------------------------------------------

function PiazzaCard({
  settings,
  token,
  onApplied,
}: {
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const piazza = settings.integrations?.piazza ?? EMPTY_INTEGRATIONS.piazza;
  const [open, setOpen] = useState(false);
  const [cookie, setCookie] = useState("");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (open) setCookie("");
  }, [open]);

  return (
    <IntegrationCard
      icon={<MessagesSquare className="h-4.5 w-4.5" />}
      title={tx("settings.integrations.piazza.title", "Piazza")}
      subtitle={tx(
        "settings.integrations.piazza.subtitle",
        "Read your Piazza courses, feeds, and Q&A threads in chat.",
      )}
      connected={piazza.configured}
    >
      <Button size="sm" variant={piazza.configured ? "outline" : "default"} onClick={() => setOpen(true)} className="rounded-full">
        {piazza.configured
          ? tx("settings.integrations.manage", "Manage")
          : tx("settings.integrations.connect", "Connect")}
      </Button>

      <Dialog open={open} onOpenChange={setOpen} modal={false}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{tx("settings.integrations.piazza.title", "Piazza")}</DialogTitle>
            <DialogDescription>
              {tx(
                "settings.integrations.piazza.help",
                "Log in to piazza.com in your browser, open DevTools → Network, click any request, and copy the full Cookie request header. nanobot reads Piazza with it (read-only) — no password is stored.",
              )}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <LabeledField label={tx("settings.integrations.piazza.cookie", "Session cookie")}>
              <Textarea
                value={cookie}
                onChange={(e) => setCookie(e.target.value)}
                placeholder={piazza.cookie_hint ?? "session_id=…; piazza_session=…"}
                className="min-h-[68px] rounded-lg text-[12.5px]"
              />
            </LabeledField>
            {piazza.env_fallback ? (
              <p className="text-[11.5px] text-muted-foreground">
                {tx(
                  "settings.integrations.piazza.envNote",
                  "A PIAZZA_SESSION_COOKIE environment variable is set and used as a fallback.",
                )}
              </p>
            ) : null}
            <p className="text-[11.5px] leading-4 text-muted-foreground">
              {tx(
                "settings.integrations.piazza.expiryNote",
                "Piazza sessions expire after a while. If tools stop working, reconnect with a fresh cookie.",
              )}
            </p>
            {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
          </div>
          <DialogFooter className="gap-2 sm:justify-between">
            {piazza.configured ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => run(() => updatePiazzaIntegration(token, { sessionCookie: "" }), () => setOpen(false))}
                disabled={busy}
                className="rounded-full text-destructive hover:text-destructive"
              >
                {tx("settings.integrations.disconnect", "Disconnect")}
              </Button>
            ) : (
              <span />
            )}
            <Button
              size="sm"
              onClick={() => run(() => updatePiazzaIntegration(token, { sessionCookie: cookie.trim() }), () => setOpen(false))}
              disabled={busy || (!cookie.trim() && !piazza.configured)}
              className="rounded-full"
            >
              {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {tx("settings.integrations.save", "Save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </IntegrationCard>
  );
}

// --- GitHub -----------------------------------------------------------------

function GithubCard({
  settings,
  token,
  onApplied,
}: {
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const github = settings.integrations?.github ?? EMPTY_INTEGRATIONS.github;
  const [open, setOpen] = useState(false);
  const [pat, setPat] = useState("");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (open) setPat("");
  }, [open]);

  return (
    <IntegrationCard
      icon={<Github className="h-4.5 w-4.5" />}
      title={tx("settings.integrations.github.title", "GitHub")}
      subtitle={tx(
        "settings.integrations.github.subtitle",
        "Let nanobot use the gh CLI to read repos, issues, PRs, and CI runs.",
      )}
      connected={github.configured}
    >
      <Button size="sm" variant={github.configured ? "outline" : "default"} onClick={() => setOpen(true)} className="rounded-full">
        {github.configured
          ? tx("settings.integrations.manage", "Manage")
          : tx("settings.integrations.connect", "Connect")}
      </Button>

      <Dialog open={open} onOpenChange={setOpen} modal={false}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{tx("settings.integrations.github.title", "GitHub")}</DialogTitle>
            <DialogDescription>
              {tx(
                "settings.integrations.github.help",
                "Paste a personal access token. nanobot exports it as GH_TOKEN so the gh CLI authenticates.",
              )}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            {!github.gh_cli_available ? (
              <p className="rounded-lg bg-amber-50/70 px-3 py-2 text-[12px] text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
                {tx(
                  "settings.integrations.github.noCli",
                  "The gh CLI was not found on this machine. Install it for GitHub tools to run.",
                )}
              </p>
            ) : null}
            <LabeledField label={tx("settings.integrations.github.pat", "Personal access token")}>
              <Input
                type="password"
                value={pat}
                onChange={(e) => setPat(e.target.value)}
                placeholder={github.token_hint ?? "ghp_…"}
                className="h-9 rounded-lg text-[13px]"
              />
            </LabeledField>
            <GuidanceLink
              href="https://github.com/settings/tokens"
              label={tx("settings.integrations.github.createToken", "Create a token on GitHub")}
            />
            {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
          </div>
          <DialogFooter className="gap-2 sm:justify-between">
            {github.configured ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => run(() => updateGithubIntegration(token, { token: "" }), () => setOpen(false))}
                disabled={busy}
                className="rounded-full text-destructive hover:text-destructive"
              >
                {tx("settings.integrations.disconnect", "Disconnect")}
              </Button>
            ) : (
              <span />
            )}
            <Button
              size="sm"
              onClick={() => run(() => updateGithubIntegration(token, { token: pat.trim() }), () => setOpen(false))}
              disabled={busy || !pat.trim()}
              className="rounded-full"
            >
              {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {tx("settings.integrations.save", "Save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </IntegrationCard>
  );
}

// --- Feishu -----------------------------------------------------------------

function FeishuCard({
  settings,
  token,
  onApplied,
}: {
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const feishu = settings.integrations?.feishu ?? EMPTY_INTEGRATIONS.feishu;
  const [open, setOpen] = useState(false);
  const [appId, setAppId] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [domain, setDomain] = useState<"feishu" | "lark">((feishu.domain as "feishu" | "lark") || "feishu");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (open) {
      setAppId("");
      setAppSecret("");
      setDomain((feishu.domain as "feishu" | "lark") || "feishu");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  return (
    <IntegrationCard
      icon={<MessageSquare className="h-4.5 w-4.5" />}
      title={tx("settings.integrations.feishu.title", "Feishu / Lark")}
      subtitle={tx(
        "settings.integrations.feishu.subtitle",
        "Connect a Feishu bot so nanobot can chat inside Feishu / Lark.",
      )}
      connected={feishu.configured}
    >
      <Button size="sm" variant={feishu.configured ? "outline" : "default"} onClick={() => setOpen(true)} className="rounded-full">
        {feishu.configured
          ? tx("settings.integrations.manage", "Manage")
          : tx("settings.integrations.connect", "Connect")}
      </Button>

      <Dialog open={open} onOpenChange={setOpen} modal={false}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{tx("settings.integrations.feishu.title", "Feishu / Lark")}</DialogTitle>
            <DialogDescription>
              {tx(
                "settings.integrations.feishu.help",
                "Create a bot in the Feishu Open Platform, then paste its App ID and App Secret.",
              )}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <LabeledField label={tx("settings.integrations.feishu.appId", "App ID")}>
              <Input
                value={appId}
                onChange={(e) => setAppId(e.target.value)}
                placeholder={feishu.app_id_hint ?? "cli_…"}
                className="h-9 rounded-lg text-[13px]"
              />
            </LabeledField>
            <LabeledField label={tx("settings.integrations.feishu.appSecret", "App Secret")}>
              <Input
                type="password"
                value={appSecret}
                onChange={(e) => setAppSecret(e.target.value)}
                placeholder="••••••••"
                className="h-9 rounded-lg text-[13px]"
              />
            </LabeledField>
            <LabeledField label={tx("settings.integrations.feishu.domain", "Domain")}>
              <SegmentedControl
                value={domain}
                options={[
                  { value: "feishu", label: "Feishu" },
                  { value: "lark", label: "Lark" },
                ]}
                onChange={(value) => setDomain(value as "feishu" | "lark")}
              />
            </LabeledField>
            <GuidanceLink
              href="https://open.feishu.cn/app"
              label={tx("settings.integrations.feishu.openPlatform", "Open the Feishu developer console")}
            />
            {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
          </div>
          <DialogFooter className="gap-2 sm:justify-between">
            {feishu.configured ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  run(() => updateFeishuIntegration(token, { enabled: false }), () => setOpen(false))
                }
                disabled={busy}
                className="rounded-full"
              >
                {tx("settings.integrations.feishu.disable", "Disable bot")}
              </Button>
            ) : (
              <span />
            )}
            <Button
              size="sm"
              onClick={() =>
                run(
                  () =>
                    updateFeishuIntegration(token, {
                      ...(appId.trim() ? { appId: appId.trim() } : {}),
                      ...(appSecret.trim() ? { appSecret: appSecret.trim() } : {}),
                      domain,
                      enabled: true,
                    }),
                  () => setOpen(false),
                )
              }
              disabled={busy || (!feishu.configured && (!appId.trim() || !appSecret.trim()))}
              className="rounded-full"
            >
              {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {tx("settings.integrations.feishu.saveEnable", "Save & enable")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </IntegrationCard>
  );
}

// --- Discourse forums -------------------------------------------------------

function DiscourseSitesSection({
  sites,
  token,
  onApplied,
}: {
  sites: DiscourseSiteInfo[];
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const [editing, setEditing] = useState<DiscourseSiteInfo | null>(null);
  const [creating, setCreating] = useState(false);
  const { busy, run } = useAsyncAction(onApplied);

  return (
    <div className="space-y-3 rounded-2xl border border-border/60 bg-card/60 p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-muted text-foreground/80">
            <MessagesSquare className="h-4.5 w-4.5" />
          </div>
          <div>
            <p className="text-[13.5px] font-medium text-foreground">
              {tx("settings.integrations.discourse.title", "Discourse forums")}
            </p>
            <p className="mt-0.5 text-[12px] leading-4 text-muted-foreground">
              {tx(
                "settings.integrations.discourse.subtitle",
                "Connect Discourse forums (e.g. 水源 shuiyuan, GCAC) so nanobot can search their discussions by concept and read threads.",
              )}
            </p>
          </div>
        </div>
        <Button size="sm" onClick={() => setCreating(true)} className="shrink-0 rounded-full">
          <Plus className="mr-1 h-3.5 w-3.5" aria-hidden />
          {tx("settings.integrations.discourse.add", "Add forum")}
        </Button>
      </div>

      {sites.length ? (
        <ul className="divide-y divide-border/50 rounded-xl border border-border/50">
          {sites.map((site) => (
            <li key={site.name} className="flex items-center justify-between gap-3 px-3 py-2">
              <div className="min-w-0">
                <p className="flex items-center gap-2 truncate text-[13px] font-medium text-foreground">
                  {site.name}
                  {site.configured ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                      <Check className="h-2.5 w-2.5" aria-hidden />
                      {tx("settings.integrations.connected", "Connected")}
                    </span>
                  ) : null}
                </p>
                <p className="truncate text-[11.5px] text-muted-foreground">{site.base_url}</p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <Button size="icon" variant="ghost" onClick={() => setEditing(site)} className="h-7 w-7 rounded-full" aria-label={tx("settings.integrations.custom.edit", "Edit")}>
                  <Pencil className="h-3.5 w-3.5" aria-hidden />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => run(() => deleteDiscourseSite(token, site.name))}
                  disabled={busy}
                  className="h-7 w-7 rounded-full text-destructive hover:text-destructive"
                  aria-label={tx("settings.integrations.custom.remove", "Remove")}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl border border-dashed border-border/60 px-3 py-4 text-center text-[12.5px] text-muted-foreground">
          {tx("settings.integrations.discourse.empty", "No forums connected yet.")}
        </p>
      )}

      <DiscourseSiteDialog
        mode="create"
        open={creating}
        onOpenChange={setCreating}
        token={token}
        onApplied={onApplied}
      />
      <DiscourseSiteDialog
        mode="edit"
        site={editing ?? undefined}
        open={editing !== null}
        onOpenChange={(next) => {
          if (!next) setEditing(null);
        }}
        token={token}
        onApplied={onApplied}
      />
    </div>
  );
}

function DiscourseSiteDialog({
  mode,
  site,
  open,
  onOpenChange,
  token,
  onApplied,
}: {
  mode: "create" | "edit";
  site?: DiscourseSiteInfo;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const [name, setName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [cookie, setCookie] = useState("");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (!open) return;
    setName(site?.name ?? "");
    setBaseUrl(site?.base_url ?? "");
    setCookie("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const submit = () => {
    if (mode === "create") {
      return run(
        () =>
          createDiscourseSite(token, {
            name: name.trim(),
            baseUrl: baseUrl.trim(),
            sessionCookie: cookie.trim(),
          }),
        () => onOpenChange(false),
      );
    }
    return run(
      () =>
        updateDiscourseSite(token, {
          name: name.trim(),
          baseUrl: baseUrl.trim(),
          ...(cookie.trim() ? { sessionCookie: cookie.trim() } : {}),
        }),
      () => onOpenChange(false),
    );
  };

  const canSubmit =
    !busy &&
    baseUrl.trim() &&
    (mode === "edit" || (name.trim() && cookie.trim()));

  return (
    <Dialog open={open} onOpenChange={onOpenChange} modal={false}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>
            {mode === "create"
              ? tx("settings.integrations.discourse.addTitle", "Connect a Discourse forum")
              : tx("settings.integrations.discourse.editTitle", "Edit forum")}
          </DialogTitle>
          <DialogDescription>
            {tx(
              "settings.integrations.discourse.help",
              "Log in to the forum in your browser, open DevTools → Network, click any request, and copy the full Cookie request header. nanobot searches and reads it (read-only) — no password is stored.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <LabeledField label={tx("settings.integrations.discourse.name", "Name")}>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={mode === "edit"}
              placeholder="shuiyuan"
              className="h-9 rounded-lg text-[13px]"
            />
          </LabeledField>
          <LabeledField label={tx("settings.integrations.discourse.baseUrl", "Forum URL")}>
            <Input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://shuiyuan.sjtu.edu.cn"
              className="h-9 rounded-lg text-[13px]"
            />
          </LabeledField>
          <LabeledField
            label={
              mode === "edit"
                ? tx("settings.integrations.discourse.cookieReplace", "Replace session cookie (optional)")
                : tx("settings.integrations.discourse.cookie", "Session cookie")
            }
          >
            <Textarea
              value={cookie}
              onChange={(e) => setCookie(e.target.value)}
              placeholder={site?.cookie_hint ?? "_forum_session=…; _t=…"}
              className="min-h-[68px] rounded-lg text-[12.5px]"
            />
          </LabeledField>
          <p className="text-[11.5px] leading-4 text-muted-foreground">
            {tx(
              "settings.integrations.discourse.expiryNote",
              "Forum sessions expire after a while. If search stops working, reconnect with a fresh cookie.",
            )}
          </p>
          {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
        </div>
        <DialogFooter>
          <Button size="sm" onClick={submit} disabled={!canSubmit} className="rounded-full">
            {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
            {mode === "create"
              ? tx("settings.integrations.discourse.connect", "Connect forum")
              : tx("settings.integrations.save", "Save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --- Custom sites -----------------------------------------------------------

function CustomSitesSection({
  sites,
  token,
  onApplied,
}: {
  sites: CustomSiteInfo[];
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const [editing, setEditing] = useState<CustomSiteInfo | null>(null);
  const [creating, setCreating] = useState(false);
  const { busy, run } = useAsyncAction(onApplied);

  return (
    <div className="space-y-3 rounded-2xl border border-border/60 bg-card/60 p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-muted text-foreground/80">
            <Globe className="h-4.5 w-4.5" />
          </div>
          <div>
            <p className="text-[13.5px] font-medium text-foreground">
              {tx("settings.integrations.custom.title", "Connected websites")}
            </p>
            <p className="mt-0.5 text-[12px] leading-4 text-muted-foreground">
              {tx(
                "settings.integrations.custom.subtitle",
                "Add any other authenticated site so nanobot can read and analyze its pages. (For Piazza, use the Piazza card above — it reads the Q&A API, not just page HTML.)",
              )}
            </p>
          </div>
        </div>
        <Button size="sm" onClick={() => setCreating(true)} className="shrink-0 rounded-full">
          <Plus className="mr-1 h-3.5 w-3.5" aria-hidden />
          {tx("settings.integrations.custom.add", "Add website")}
        </Button>
      </div>

      {sites.length ? (
        <ul className="divide-y divide-border/50 rounded-xl border border-border/50">
          {sites.map((site) => (
            <li key={site.name} className="flex items-center justify-between gap-3 px-3 py-2">
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium text-foreground">{site.name}</p>
                <p className="truncate text-[11.5px] text-muted-foreground">
                  {site.base_url} · {site.auth_kind}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <Button size="icon" variant="ghost" onClick={() => setEditing(site)} className="h-7 w-7 rounded-full" aria-label={tx("settings.integrations.custom.edit", "Edit")}>
                  <Pencil className="h-3.5 w-3.5" aria-hidden />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => run(() => deleteCustomSite(token, site.name))}
                  disabled={busy}
                  className="h-7 w-7 rounded-full text-destructive hover:text-destructive"
                  aria-label={tx("settings.integrations.custom.remove", "Remove")}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl border border-dashed border-border/60 px-3 py-4 text-center text-[12.5px] text-muted-foreground">
          {tx("settings.integrations.custom.empty", "No websites connected yet.")}
        </p>
      )}

      <CustomSiteDialog
        mode="create"
        open={creating}
        onOpenChange={setCreating}
        token={token}
        onApplied={onApplied}
      />
      <CustomSiteDialog
        mode="edit"
        site={editing ?? undefined}
        open={editing !== null}
        onOpenChange={(next) => {
          if (!next) setEditing(null);
        }}
        token={token}
        onApplied={onApplied}
      />
    </div>
  );
}

function CustomSiteDialog({
  mode,
  site,
  open,
  onOpenChange,
  token,
  onApplied,
}: {
  mode: "create" | "edit";
  site?: CustomSiteInfo;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const [name, setName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [authKind, setAuthKind] = useState<AuthKind>("cookie");
  const [authValue, setAuthValue] = useState("");
  const { busy, error, run } = useAsyncAction(onApplied);

  useEffect(() => {
    if (!open) return;
    setName(site?.name ?? "");
    setBaseUrl(site?.base_url ?? "");
    setAuthKind((site?.auth_kind as AuthKind) ?? "cookie");
    setAuthValue("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const authHint = useMemo(() => {
    if (authKind === "cookie") {
      return tx(
        "settings.integrations.custom.cookieHint",
        "Log in to the site, open DevTools → Network, and copy the full Cookie request header.",
      );
    }
    if (authKind === "bearer") {
      return tx("settings.integrations.custom.bearerHint", "Paste the API/bearer token (without the 'Bearer' prefix).");
    }
    return tx("settings.integrations.custom.headerHint", "Enter a custom header as 'Header-Name: value'.");
  }, [authKind]);

  const submit = () => {
    if (mode === "create") {
      return run(
        () =>
          createCustomSite(token, {
            name: name.trim(),
            baseUrl: baseUrl.trim(),
            authKind,
            authValue,
          }),
        () => onOpenChange(false),
      );
    }
    return run(
      () =>
        updateCustomSite(token, {
          name: name.trim(),
          baseUrl: baseUrl.trim(),
          authKind,
          ...(authValue ? { authValue } : {}),
        }),
      () => onOpenChange(false),
    );
  };

  const canSubmit =
    !busy &&
    baseUrl.trim() &&
    (mode === "edit" || (name.trim() && authValue.trim()));

  return (
    <Dialog open={open} onOpenChange={onOpenChange} modal={false}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>
            {mode === "create"
              ? tx("settings.integrations.custom.addTitle", "Connect a website")
              : tx("settings.integrations.custom.editTitle", "Edit connection")}
          </DialogTitle>
          <DialogDescription>
            {tx(
              "settings.integrations.custom.help",
              "nanobot will fetch pages on this domain with your credential and extract readable text.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <LabeledField label={tx("settings.integrations.custom.name", "Name")}>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={mode === "edit"}
              placeholder="piazza"
              className="h-9 rounded-lg text-[13px]"
            />
          </LabeledField>
          <LabeledField label={tx("settings.integrations.custom.baseUrl", "Site URL")}>
            <Input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://piazza.com/class/xxxxxxxx"
              className="h-9 rounded-lg text-[13px]"
            />
          </LabeledField>
          <LabeledField label={tx("settings.integrations.custom.authKind", "Authentication")}>
            <SegmentedControl
              value={authKind}
              options={[
                { value: "cookie", label: tx("settings.integrations.custom.cookie", "Cookie") },
                { value: "bearer", label: tx("settings.integrations.custom.bearer", "Bearer") },
                { value: "header", label: tx("settings.integrations.custom.header", "Header") },
              ]}
              onChange={(value) => setAuthKind(value as AuthKind)}
            />
          </LabeledField>
          <LabeledField
            label={
              mode === "edit"
                ? tx("settings.integrations.custom.authValueReplace", "Replace credential (optional)")
                : tx("settings.integrations.custom.authValue", "Credential")
            }
          >
            <Textarea
              value={authValue}
              onChange={(e) => setAuthValue(e.target.value)}
              placeholder={authKind === "header" ? "X-Api-Key: abc123" : "…"}
              className="min-h-[68px] rounded-lg text-[12.5px]"
            />
          </LabeledField>
          <p className="text-[11.5px] leading-4 text-muted-foreground">{authHint}</p>
          <p className="text-[11.5px] leading-4 text-muted-foreground">
            {tx(
              "settings.integrations.custom.ssrfNote",
              "Only public sites are reachable. Internal hosts require adding them to the SSRF allowlist.",
            )}
          </p>
          {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
        </div>
        <DialogFooter>
          <Button size="sm" onClick={submit} disabled={!canSubmit} className="rounded-full">
            {busy ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
            {mode === "create"
              ? tx("settings.integrations.custom.connect", "Connect site")
              : tx("settings.integrations.save", "Save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function LabeledField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-[12px] font-medium text-foreground/80">{label}</span>
      {children}
    </label>
  );
}

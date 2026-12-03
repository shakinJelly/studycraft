import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronRight, Loader2, Server, SlidersHorizontal } from "lucide-react";

import {
  ModelIdPicker,
  ModelPresetPicker,
  ProviderPicker,
  SegmentedControl,
  defaultPreset,
  editableDefaultProvider,
  normalizeContextWindowTokens,
  settingsProviderConfigured,
  uniqueProviders,
} from "@/components/settings/SettingsView";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { updateProviderSettings, updateSettings } from "@/lib/api";
import type { SettingsPayload } from "@/lib/types";
import { cn } from "@/lib/utils";

// Providers that run a local OpenAI-compatible server (weights hosted locally).
const LOCAL_PROVIDERS = new Set(["vllm", "ollama", "lm_studio", "atomic_chat", "ovms"]);
const CONTEXT_OPTIONS = [
  { value: "65536", label: "64K" },
  { value: "262144", label: "256K" },
];

export function ComposerModelMenu({
  open,
  onOpenChange,
  settings,
  token,
  onApplied,
  onOpenAdvanced,
  showBrandLogos = true,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  settings: SettingsPayload;
  token: string;
  onApplied: (payload: SettingsPayload) => void;
  onOpenAdvanced: () => void;
  showBrandLogos?: boolean;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });

  const [modelPreset, setModelPreset] = useState(settings.agent.model_preset || "default");
  const [provider, setProvider] = useState(settings.agent.provider);
  const [model, setModel] = useState(settings.agent.model);
  const [effort, setEffort] = useState(settings.agent.reasoning_effort ?? "none");
  const [contextTokens, setContextTokens] = useState(
    normalizeContextWindowTokens(settings.agent.context_window_tokens),
  );
  const [apiKey, setApiKey] = useState("");
  const [apiBase, setApiBase] = useState("");
  const [showConnection, setShowConnection] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savingConnection, setSavingConnection] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedProviderRow = settings.providers.find((row) => row.name === provider);
  const isLocalProvider = LOCAL_PROVIDERS.has(provider);

  // Seed the draft from live settings each time the menu opens.
  useEffect(() => {
    if (!open) return;
    setModelPreset(settings.agent.model_preset || "default");
    setProvider(settings.agent.provider);
    setModel(settings.agent.model);
    setEffort(settings.agent.reasoning_effort ?? "none");
    setContextTokens(normalizeContextWindowTokens(settings.agent.context_window_tokens));
    setApiKey("");
    setError(null);
    setShowConnection(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // Keep the API-base field in sync with the selected provider.
  useEffect(() => {
    const row = settings.providers.find((item) => item.name === provider);
    setApiBase(row?.api_base ?? "");
  }, [provider, settings.providers]);

  const providerOptions = useMemo(() => {
    const configured = settings.providers.filter((row) => row.configured);
    const showAuto = defaultPreset(settings)?.provider === "auto" || provider === "auto";
    const selectable = uniqueProviders(configured);
    return showAuto
      ? [{ name: "auto", label: tx("settings.values.auto", "Auto") }, ...selectable]
      : selectable;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings, provider]);
  const providerValue = providerOptions.some((row) => row.name === provider) ? provider : "";
  const providerConfigured = settingsProviderConfigured(settings, provider);
  const effortOptions = [
    { value: "none", label: tx("settings.effort.none", "Off") },
    { value: "low", label: tx("settings.effort.low", "Low") },
    { value: "medium", label: tx("settings.effort.medium", "Medium") },
    { value: "high", label: tx("settings.effort.high", "High") },
  ];

  const applyPreset = async (name: string) => {
    const preset = settings.model_presets.find((item) => item.name === name);
    setModelPreset(name);
    if (preset) {
      setModel(preset.model);
      setProvider(preset.is_default ? editableDefaultProvider(settings) : preset.provider);
      setEffort(preset.reasoning_effort ?? "none");
      setContextTokens(normalizeContextWindowTokens(preset.context_window_tokens));
    }
    setSaving(true);
    setError(null);
    try {
      const payload = await updateSettings(token, { modelPreset: name });
      onApplied(payload);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const applyModel = async () => {
    if (!model.trim() || !provider.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const payload = await updateSettings(token, {
        model: model.trim(),
        provider,
        reasoningEffort: effort,
        contextWindowTokens: contextTokens,
      });
      onApplied(payload);
      onOpenChange(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const applyConnection = async () => {
    if (!provider.trim() || provider === "auto") return;
    setSavingConnection(true);
    setError(null);
    try {
      const payload = await updateProviderSettings(token, {
        provider,
        ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
        apiBase: apiBase.trim(),
      });
      onApplied(payload);
      setApiKey("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSavingConnection(false);
    }
  };

  // The reused model/provider pickers render Radix dropdowns portaled to
  // <body>. A modal dialog would lock body pointer-events and close on any
  // outside interaction, breaking those dropdowns — so run non-modal and only
  // ignore outside interactions that originate from a floating popper.
  const guardPopperInteraction = (event: Event) => {
    const target = event.target as HTMLElement | null;
    if (target?.closest("[data-radix-popper-content-wrapper]")) {
      event.preventDefault();
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange} modal={false}>
      <DialogContent
        className="max-w-md gap-0 overflow-hidden rounded-2xl p-0"
        onInteractOutside={guardPopperInteraction}
        onPointerDownOutside={guardPopperInteraction}>
        <DialogHeader className="space-y-1 px-5 pb-3 pt-5">
          <DialogTitle className="text-[15px]">
            {tx("composer.modelMenu.title", "Model & effects")}
          </DialogTitle>
          <DialogDescription className="text-[12.5px]">
            {tx(
              "composer.modelMenu.subtitle",
              "Pick the model, thinking effort, and connection for new replies.",
            )}
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-[70vh] space-y-5 overflow-y-auto px-5 pb-5">
          <Field label={tx("composer.modelMenu.preset", "Preset")}>
            <ModelPresetPicker
              presets={settings.model_presets}
              value={modelPreset}
              settings={settings}
              draftModel={model}
              draftProvider={provider}
              providerConfigured={providerConfigured}
              showProviderLogos={showBrandLogos}
              onChange={applyPreset}
              onCreateConfiguration={onOpenAdvanced}
            />
          </Field>

          <Separator />

          <Field label={tx("settings.rows.provider", "Provider")}>
            <ProviderPicker
              providers={providerOptions}
              value={providerValue}
              emptyLabel={tx("settings.byok.noConfiguredProviders", "No configured providers")}
              showProviderLogos={showBrandLogos}
              onChange={(next) => {
                setProvider(next);
                setModel(next === provider ? model : "");
              }}
            />
          </Field>

          <Field label={tx("settings.rows.model", "Model")}>
            <ModelIdPicker
              token={token}
              settings={settings}
              provider={provider}
              value={model}
              showProviderLogos={showBrandLogos}
              onChange={setModel}
            />
          </Field>

          <Field label={tx("composer.modelMenu.effort", "Effects (thinking)")}>
            <SegmentedControl value={effort} options={effortOptions} onChange={setEffort} />
          </Field>

          <Field label={tx("settings.rows.contextWindow", "Context window")}>
            <SegmentedControl
              value={String(contextTokens)}
              options={CONTEXT_OPTIONS}
              onChange={(value) => setContextTokens(normalizeContextWindowTokens(Number(value)))}
            />
          </Field>

          <div className="flex items-center justify-end gap-2">
            <Button
              size="sm"
              onClick={applyModel}
              disabled={saving || !model.trim() || !provider.trim()}
              className="rounded-full"
            >
              {saving ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {tx("composer.modelMenu.apply", "Use this model")}
            </Button>
          </div>

          <Separator />

          <button
            type="button"
            onClick={() => setShowConnection((prev) => !prev)}
            className="flex w-full items-center justify-between rounded-lg px-1 py-1 text-[13px] font-medium text-foreground/85 hover:text-foreground"
          >
            <span className="flex items-center gap-2">
              {isLocalProvider ? (
                <Server className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
              ) : (
                <SlidersHorizontal className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
              )}
              {isLocalProvider
                ? tx("composer.modelMenu.localWeights", "Local model server")
                : tx("composer.modelMenu.apiConfig", "API configuration")}
            </span>
            <ChevronRight
              className={cn("h-4 w-4 text-muted-foreground transition-transform", showConnection && "rotate-90")}
              aria-hidden
            />
          </button>

          {showConnection ? (
            <div className="space-y-3 rounded-xl border border-border/60 bg-muted/25 p-3">
              {isLocalProvider ? (
                <p className="text-[12px] leading-4 text-muted-foreground">
                  {tx(
                    "composer.modelMenu.localHint",
                    "Point this at your local server (e.g. http://localhost:11434/v1) and pick the served model above.",
                  )}
                </p>
              ) : null}
              {!isLocalProvider ? (
                <Field label={tx("settings.byok.apiKey", "API key")}>
                  <Input
                    type="password"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    placeholder={selectedProviderRow?.api_key_hint ?? "sk-…"}
                    className="h-8 rounded-full text-[13px]"
                  />
                </Field>
              ) : null}
              <Field
                label={
                  isLocalProvider
                    ? tx("composer.modelMenu.serverUrl", "Server URL")
                    : tx("settings.byok.apiBase", "API base URL")
                }
              >
                <Input
                  value={apiBase}
                  onChange={(event) => setApiBase(event.target.value)}
                  placeholder={selectedProviderRow?.default_api_base ?? "https://…"}
                  className="h-8 rounded-full text-[13px]"
                />
              </Field>
              <div className="flex justify-end">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={applyConnection}
                  disabled={savingConnection || !provider || provider === "auto"}
                  className="rounded-full"
                >
                  {savingConnection ? (
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden />
                  ) : null}
                  {tx("composer.modelMenu.saveConnection", "Save connection")}
                </Button>
              </div>
            </div>
          ) : null}

          {error ? (
            <p className="text-[12.5px] text-destructive" role="alert">
              {error}
            </p>
          ) : null}
        </div>

        <div className="flex items-center justify-between border-t border-border/60 px-5 py-3">
          <button
            type="button"
            onClick={() => {
              onOpenChange(false);
              onOpenAdvanced();
            }}
            className="inline-flex items-center gap-1 text-[12.5px] font-medium text-muted-foreground hover:text-foreground"
          >
            {tx("composer.modelMenu.advanced", "Advanced settings")}
            <ChevronRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="shrink-0 text-[12.5px] font-medium text-foreground/80">{label}</span>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

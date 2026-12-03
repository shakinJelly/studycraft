import type {
  CustomSiteCreate,
  CustomSiteUpdate,
  DiscourseSiteCreate,
  DiscourseSiteUpdate,
  GithubIntegrationUpdate,
  McpPresetsPayload,
  PiazzaIntegrationUpdate,
  SettingsPayload,
  WebSearchSettingsUpdate,
  CanvasIntegrationUpdate,
} from "./types";

export const PERSONAL_RUNTIME_STORAGE_KEY = "nanobot-webui.personal-runtime.v1";

export interface PersonalRuntimeConfig {
  schema_version: 1;
  integrations: {
    canvas: { token: string; base_url: string };
    github: { token: string };
    piazza: { session_cookie: string; base_url: string; use_proxy: boolean };
    discourse_sites: Array<{
      name: string;
      base_url: string;
      session_cookie: string;
      use_proxy: boolean;
    }>;
    custom_sites: Array<{
      name: string;
      base_url: string;
      auth_kind: "cookie" | "bearer" | "header";
      auth_value: string;
    }>;
  };
  web_search: {
    provider: string;
    api_key: string;
    base_url: string;
    max_results: number;
    timeout: number;
    use_jina_reader: boolean;
  };
  mcp_servers: Record<string, Record<string, unknown>>;
}

type PersonalRuntimeSync = (config: PersonalRuntimeConfig) => void;

let personalMode = false;
let runtimeSync: PersonalRuntimeSync | null = null;

function asObject(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function boundedInt(value: unknown, fallback: number, min: number, max: number): number {
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? Math.max(min, Math.min(Math.trunc(parsed), max)) : fallback;
}

function defaultConfig(): PersonalRuntimeConfig {
  return {
    schema_version: 1,
    integrations: {
      canvas: { token: "", base_url: "" },
      github: { token: "" },
      piazza: { session_cookie: "", base_url: "", use_proxy: false },
      discourse_sites: [],
      custom_sites: [],
    },
    web_search: {
      provider: "duckduckgo",
      api_key: "",
      base_url: "",
      max_results: 5,
      timeout: 10,
      use_jina_reader: true,
    },
    mcp_servers: {},
  };
}

export function normalizePersonalRuntimeConfig(value: unknown): PersonalRuntimeConfig {
  const root = asObject(value);
  const integrations = asObject(root.integrations);
  const canvas = asObject(integrations.canvas);
  const github = asObject(integrations.github);
  const piazza = asObject(integrations.piazza);
  const search = asObject(root.web_search ?? root.webSearch);
  const rawDiscourse = Array.isArray(integrations.discourse_sites)
    ? integrations.discourse_sites
    : [];
  const rawCustom = Array.isArray(integrations.custom_sites)
    ? integrations.custom_sites
    : [];
  const rawMcp = asObject(root.mcp_servers ?? root.mcpServers);
  const mcpServers: Record<string, Record<string, unknown>> = {};
  Object.entries(rawMcp).forEach(([name, server]) => {
    if (/^[a-z0-9][a-z0-9_-]{0,63}$/i.test(name) && Object.keys(asObject(server)).length) {
      mcpServers[name.toLowerCase()] = asObject(server);
    }
  });

  return {
    schema_version: 1,
    integrations: {
      canvas: {
        token: text(canvas.token),
        base_url: text(canvas.base_url ?? canvas.baseUrl),
      },
      github: { token: text(github.token) },
      piazza: {
        session_cookie: text(piazza.session_cookie ?? piazza.sessionCookie),
        base_url: text(piazza.base_url ?? piazza.baseUrl),
        use_proxy: Boolean(piazza.use_proxy ?? piazza.useProxy),
      },
      discourse_sites: rawDiscourse.flatMap((row) => {
        const item = asObject(row);
        const name = text(item.name);
        const baseUrl = text(item.base_url ?? item.baseUrl);
        if (!name || !baseUrl) return [];
        return [{
          name,
          base_url: baseUrl,
          session_cookie: text(item.session_cookie ?? item.sessionCookie),
          use_proxy: Boolean(item.use_proxy ?? item.useProxy),
        }];
      }),
      custom_sites: rawCustom.flatMap((row) => {
        const item = asObject(row);
        const name = text(item.name);
        const baseUrl = text(item.base_url ?? item.baseUrl);
        const rawKind = text(item.auth_kind ?? item.authKind);
        const authKind = ["cookie", "bearer", "header"].includes(rawKind)
          ? (rawKind as "cookie" | "bearer" | "header")
          : "cookie";
        if (!name || !baseUrl) return [];
        return [{
          name,
          base_url: baseUrl,
          auth_kind: authKind,
          auth_value: text(item.auth_value ?? item.authValue),
        }];
      }),
    },
    web_search: {
      provider: text(search.provider) || "duckduckgo",
      api_key: text(search.api_key ?? search.apiKey),
      base_url: text(search.base_url ?? search.baseUrl),
      max_results: boundedInt(search.max_results ?? search.maxResults, 5, 1, 20),
      timeout: boundedInt(search.timeout, 10, 1, 120),
      use_jina_reader: search.use_jina_reader === undefined
        ? (search.useJinaReader === undefined ? true : Boolean(search.useJinaReader))
        : Boolean(search.use_jina_reader),
    },
    mcp_servers: mcpServers,
  };
}

export function loadPersonalRuntimeConfig(): PersonalRuntimeConfig {
  if (typeof window === "undefined") return defaultConfig();
  try {
    const raw = window.localStorage.getItem(PERSONAL_RUNTIME_STORAGE_KEY);
    return raw ? normalizePersonalRuntimeConfig(JSON.parse(raw)) : defaultConfig();
  } catch {
    return defaultConfig();
  }
}

export function clearPersonalRuntimeConfig(): void {
  try {
    window.localStorage.removeItem(PERSONAL_RUNTIME_STORAGE_KEY);
  } catch {
    // ignore
  }
}

function persist(config: PersonalRuntimeConfig): PersonalRuntimeConfig {
  const normalized = normalizePersonalRuntimeConfig(config);
  try {
    window.localStorage.setItem(PERSONAL_RUNTIME_STORAGE_KEY, JSON.stringify(normalized));
  } catch {
    // The runtime still receives the in-memory value when storage is unavailable.
  }
  runtimeSync?.(normalized);
  return normalized;
}

function update(mutator: (config: PersonalRuntimeConfig) => void): PersonalRuntimeConfig {
  const config = loadPersonalRuntimeConfig();
  mutator(config);
  return persist(config);
}

export function configurePersonalRuntimeMode(
  enabled: boolean,
  sync: PersonalRuntimeSync | null = null,
): void {
  personalMode = enabled;
  runtimeSync = enabled ? sync : null;
  if (enabled) runtimeSync?.(loadPersonalRuntimeConfig());
}

export function isPersonalRuntimeMode(): boolean {
  return personalMode;
}

function secretHint(secret: string): string | null {
  if (!secret) return null;
  return secret.length <= 4 ? "••••" : `••••${secret.slice(-4)}`;
}

export function overlayPersonalSettings(payload: SettingsPayload): SettingsPayload {
  if (!personalMode) return payload;
  const config = loadPersonalRuntimeConfig();
  const integrations = payload.integrations;
  const canvas = config.integrations.canvas;
  const github = config.integrations.github;
  const piazza = config.integrations.piazza;
  return {
    ...payload,
    personal_runtime: true,
    integrations: {
      canvas: {
        configured: Boolean(canvas.token),
        token_hint: secretHint(canvas.token),
        base_url: canvas.base_url || null,
        env_fallback: false,
      },
      github: {
        configured: Boolean(github.token),
        token_hint: secretHint(github.token),
        gh_cli_available: integrations?.github.gh_cli_available ?? false,
        env_fallback: false,
      },
      piazza: {
        configured: Boolean(piazza.session_cookie),
        cookie_hint: secretHint(piazza.session_cookie),
        env_fallback: false,
      },
      discourse_sites: config.integrations.discourse_sites.map((site) => ({
        name: site.name,
        base_url: site.base_url,
        configured: Boolean(site.session_cookie),
        cookie_hint: secretHint(site.session_cookie),
      })),
      feishu: {
        configured: false,
        enabled: false,
        app_id_hint: null,
        domain: integrations?.feishu.domain ?? "feishu",
      },
      custom_sites: config.integrations.custom_sites.map((site) => ({
        name: site.name,
        base_url: site.base_url,
        auth_kind: site.auth_kind,
        auth_value_hint: secretHint(site.auth_value),
      })),
    },
    web_search: {
      ...payload.web_search,
      provider: config.web_search.provider,
      api_key_hint: secretHint(config.web_search.api_key),
      base_url: config.web_search.base_url || null,
      max_results: config.web_search.max_results,
      timeout: config.web_search.timeout,
    },
    web: {
      ...payload.web,
      search: {
        ...payload.web.search,
        max_results: config.web_search.max_results,
        timeout: config.web_search.timeout,
      },
      fetch: {
        ...payload.web.fetch,
        use_jina_reader: config.web_search.use_jina_reader,
      },
    },
    advanced: {
      ...payload.advanced,
      mcp_server_count: Object.keys(config.mcp_servers).length,
    },
    requires_restart: false,
    restart_required_sections: [],
  };
}

export function savePersonalCanvas(updateValue: CanvasIntegrationUpdate): void {
  update((config) => {
    if (updateValue.token !== undefined) config.integrations.canvas.token = updateValue.token;
    if (updateValue.baseUrl !== undefined) config.integrations.canvas.base_url = updateValue.baseUrl;
  });
}

export function savePersonalGithub(updateValue: GithubIntegrationUpdate): void {
  update((config) => {
    if (updateValue.token !== undefined) config.integrations.github.token = updateValue.token;
  });
}

export function savePersonalPiazza(updateValue: PiazzaIntegrationUpdate): void {
  update((config) => {
    if (updateValue.sessionCookie !== undefined) {
      config.integrations.piazza.session_cookie = updateValue.sessionCookie;
    }
  });
}

export function createPersonalCustomSite(site: CustomSiteCreate): void {
  update((config) => {
    if (config.integrations.custom_sites.some((item) => item.name === site.name)) {
      throw new Error(`A custom site named '${site.name}' already exists.`);
    }
    config.integrations.custom_sites.push({
      name: site.name,
      base_url: site.baseUrl,
      auth_kind: site.authKind,
      auth_value: site.authValue,
    });
  });
}

export function updatePersonalCustomSite(site: CustomSiteUpdate): void {
  update((config) => {
    const current = config.integrations.custom_sites.find((item) => item.name === site.name);
    if (!current) throw new Error(`Unknown custom site '${site.name}'.`);
    if (site.baseUrl !== undefined) current.base_url = site.baseUrl;
    if (site.authKind !== undefined) current.auth_kind = site.authKind;
    if (site.authValue !== undefined) current.auth_value = site.authValue;
  });
}

export function deletePersonalCustomSite(name: string): void {
  update((config) => {
    config.integrations.custom_sites = config.integrations.custom_sites.filter(
      (site) => site.name !== name,
    );
  });
}

export function createPersonalDiscourseSite(site: DiscourseSiteCreate): void {
  update((config) => {
    if (config.integrations.discourse_sites.some((item) => item.name === site.name)) {
      throw new Error(`A Discourse site named '${site.name}' already exists.`);
    }
    config.integrations.discourse_sites.push({
      name: site.name,
      base_url: site.baseUrl,
      session_cookie: site.sessionCookie,
      use_proxy: false,
    });
  });
}

export function updatePersonalDiscourseSite(site: DiscourseSiteUpdate): void {
  update((config) => {
    const current = config.integrations.discourse_sites.find((item) => item.name === site.name);
    if (!current) throw new Error(`Unknown Discourse site '${site.name}'.`);
    if (site.baseUrl !== undefined) current.base_url = site.baseUrl;
    if (site.sessionCookie !== undefined) current.session_cookie = site.sessionCookie;
  });
}

export function deletePersonalDiscourseSite(name: string): void {
  update((config) => {
    config.integrations.discourse_sites = config.integrations.discourse_sites.filter(
      (site) => site.name !== name,
    );
  });
}

export function savePersonalWebSearch(updateValue: WebSearchSettingsUpdate): void {
  update((config) => {
    config.web_search.provider = updateValue.provider;
    if (updateValue.apiKey !== undefined) config.web_search.api_key = updateValue.apiKey;
    if (updateValue.baseUrl !== undefined) config.web_search.base_url = updateValue.baseUrl;
    if (updateValue.maxResults !== undefined) config.web_search.max_results = updateValue.maxResults;
    if (updateValue.timeout !== undefined) config.web_search.timeout = updateValue.timeout;
    if (updateValue.useJinaReader !== undefined) {
      config.web_search.use_jina_reader = updateValue.useJinaReader;
    }
  });
}

export function persistPersonalMcpPayload(payload: McpPresetsPayload): McpPresetsPayload {
  if (!personalMode || !payload.personal_mcp_servers) return payload;
  update((config) => {
    config.mcp_servers = payload.personal_mcp_servers ?? {};
  });
  return payload;
}

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  clearPersonalRuntimeConfig,
  configurePersonalRuntimeMode,
  loadPersonalRuntimeConfig,
  persistPersonalMcpPayload,
  savePersonalGithub,
  savePersonalWebSearch,
} from "@/lib/personal-runtime";

describe("personal browser runtime", () => {
  afterEach(() => {
    configurePersonalRuntimeMode(false);
    clearPersonalRuntimeConfig();
  });

  it("persists browser-owned credentials and syncs each mutation", () => {
    const sync = vi.fn();
    configurePersonalRuntimeMode(true, sync);

    savePersonalGithub({ token: "github-device-only" });
    savePersonalWebSearch({
      provider: "brave",
      apiKey: "brave-device-only",
      maxResults: 7,
    });

    const saved = loadPersonalRuntimeConfig();
    expect(saved.integrations.github.token).toBe("github-device-only");
    expect(saved.web_search).toMatchObject({
      provider: "brave",
      api_key: "brave-device-only",
      max_results: 7,
    });
    expect(sync).toHaveBeenLastCalledWith(saved);
  });

  it("keeps the secret-bearing MCP snapshot in browser storage", () => {
    configurePersonalRuntimeMode(true, vi.fn());

    persistPersonalMcpPayload({
      presets: [],
      installed_count: 1,
      personal_mcp_servers: {
        private: {
          type: "streamableHttp",
          url: "https://mcp.example.test",
          headers: { Authorization: "Bearer device-secret" },
        },
      },
    });

    expect(loadPersonalRuntimeConfig().mcp_servers.private).toMatchObject({
      headers: { Authorization: "Bearer device-secret" },
    });
  });
});

import { Capacitor } from "@capacitor/core";

/**
 * Single source of truth for the gateway origin the WebUI talks to.
 *
 * On the web the UI is served by the gateway, so the base is "" (same-origin)
 * and everything behaves exactly as before. In the native app (Capacitor) the
 * bundled UI is not served by the gateway, so it must target a configured
 * remote origin captured during QR pairing.
 */

const GATEWAY_URL_KEY = "nanobot-webui.gateway-url";
// Shared with bootstrap.ts's saveSecret/loadSavedSecret so the secret entered
// on the pairing screen is picked up by the existing bootstrap flow.
export const SECRET_STORAGE_KEY = "nanobot-webui.bootstrap-secret";

// Read synchronously by getApiBase()/resolveApiUrl() everywhere; seeded once at
// startup by loadGatewayConfig() and updated by setGatewayConfig().
let apiBase = "";

export function isNative(): boolean {
  try {
    return Capacitor.isNativePlatform();
  } catch {
    return false;
  }
}

export function getApiBase(): string {
  return apiBase;
}

function normalizeBase(url: string): string {
  return url.trim().replace(/\/+$/, "");
}

function lsGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function lsSet(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // ignore storage errors (private mode, etc.)
  }
}

function lsRemove(key: string): void {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // ignore
  }
}

export interface GatewayConfig {
  url: string;
  secret: string;
}

/**
 * Seed the module-level base from persisted config.
 *
 * Web: always same-origin (""), returning any saved secret. Native: returns the
 * saved {url, secret} and sets the base, or null when the app is not yet paired
 * (so the caller can show the pairing screen).
 */
export function loadGatewayConfig(): GatewayConfig | null {
  if (!isNative()) {
    apiBase = "";
    return { url: "", secret: lsGet(SECRET_STORAGE_KEY) ?? "" };
  }
  const url = lsGet(GATEWAY_URL_KEY);
  if (!url) {
    apiBase = "";
    return null;
  }
  apiBase = normalizeBase(url);
  return { url: apiBase, secret: lsGet(SECRET_STORAGE_KEY) ?? "" };
}

export function setGatewayConfig(config: GatewayConfig): void {
  apiBase = normalizeBase(config.url);
  if (apiBase) lsSet(GATEWAY_URL_KEY, apiBase);
  lsSet(SECRET_STORAGE_KEY, config.secret);
}

export function clearGatewayConfig(): void {
  apiBase = "";
  lsRemove(GATEWAY_URL_KEY);
  lsRemove(SECRET_STORAGE_KEY);
}

/**
 * Prefix a root-relative path with the configured gateway base so requests and
 * media resolve against the gateway rather than the app's own origin
 * (capacitor://localhost). Absolute (scheme://), data:, and blob: URLs are
 * returned unchanged. A no-op on the web where the base is "".
 */
export function resolveApiUrl(path: string): string {
  if (!path) return path;
  if (path.startsWith("data:") || path.startsWith("blob:")) return path;
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(path)) return path;
  if (path.startsWith("/")) return `${apiBase}${path}`;
  return path;
}

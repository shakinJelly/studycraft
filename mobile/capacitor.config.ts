import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "ai.nanobot.app",
  appName: "nanobot",
  // The WebUI build output (also bundled into the Python wheel) doubles as the
  // native web assets. Run `npm run build:webui` before `cap sync`.
  webDir: "../nanobot/web/dist",
  plugins: {
    // Route fetch/XHR through native HTTP so cross-origin requests to a remote
    // gateway aren't blocked by WebView CORS. WebSocket + signed <img> media
    // are not CORS-gated, so they work without this.
    CapacitorHttp: {
      enabled: true,
    },
  },
};

export default config;

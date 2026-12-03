import ReactDOM from "react-dom/client";

import App from "./App";
import { isNative } from "./lib/gateway";
import { installMobileViewport } from "./lib/mobile-viewport";
import "./globals.css";
import "./i18n";

// Keep the app shell sized to the visible area while the on-screen keyboard
// is open (no-op on desktop / non-touch devices).
installMobileViewport();

// `crypto.randomUUID` is only defined in secure contexts (HTTPS or localhost).
// LAN access over plain HTTP leaves it undefined, which crashes components that
// generate client-side message IDs. Shim a v4-ish fallback so call sites stay
// uniform across secure and non-secure contexts.
if (typeof globalThis.crypto !== "undefined" && !("randomUUID" in globalThis.crypto)) {
  Object.defineProperty(globalThis.crypto, "randomUUID", {
    value: () =>
      "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        const v = c === "x" ? r : (r & 0x3) | 0x8;
        return v.toString(16);
      }),
    configurable: true,
  });
}

const root = document.getElementById("root");
if (!root) throw new Error("root element missing");

/* StrictMode disabled: dev double-invokes state updaters; delta accumulation must stay pure — see useNanobotStream. */
ReactDOM.createRoot(root).render(<App />);

// Register the PWA service worker only in production builds served by the
// gateway. Skipping it under Vite dev (import.meta.env.PROD === false) avoids
// caching hot-reloaded dev assets; skipping it in the native app avoids running
// a worker under the capacitor:// origin.
if (import.meta.env.PROD && !isNative() && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* Installability is a progressive enhancement; ignore registration errors. */
    });
  });
}

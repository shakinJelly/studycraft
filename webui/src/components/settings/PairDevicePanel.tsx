import { useEffect, useMemo, useState } from "react";
import { Check, Copy, Smartphone } from "lucide-react";
import QRCode from "qrcode";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { loadSavedSecret } from "@/lib/bootstrap";
import { copyTextToClipboard } from "@/lib/clipboard";

/** Build the QR payload the native app's scanner understands. */
export function buildPairPayload(url: string, secret: string): string {
  return JSON.stringify({ v: 1, url: url.replace(/\/+$/, ""), secret });
}

/**
 * "Pair a device" panel: renders a QR encoding {url, secret} so the native
 * nanobot app can scan it and connect to this gateway. Fully client-side — the
 * WebUI already knows its own origin and the saved access secret.
 */
export function PairDevicePanel() {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });

  const defaultOrigin = typeof window !== "undefined" ? window.location.origin : "";
  const [url, setUrl] = useState(defaultOrigin);
  const [dataUrl, setDataUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const secret = useMemo(() => loadSavedSecret(), []);
  const payload = useMemo(() => buildPairPayload(url, secret), [url, secret]);

  useEffect(() => {
    let cancelled = false;
    if (!url.trim()) {
      setDataUrl(null);
      return;
    }
    QRCode.toDataURL(payload, { margin: 1, width: 240, errorCorrectionLevel: "M" })
      .then((out) => {
        if (!cancelled) setDataUrl(out);
      })
      .catch(() => {
        if (!cancelled) setDataUrl(null);
      });
    return () => {
      cancelled = true;
    };
  }, [payload, url]);

  const isLocalhost = /^(https?:\/\/)?(localhost|127\.0\.0\.1|\[::1\])/i.test(url.trim());

  return (
    <section className="space-y-4 rounded-2xl border border-border/60 bg-card/60 p-4">
      <div className="flex items-start gap-3">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-muted text-foreground/80">
          <Smartphone className="h-4.5 w-4.5" />
        </div>
        <div>
          <p className="text-[13.5px] font-medium text-foreground">
            {tx("settings.pair.title", "Pair a mobile device")}
          </p>
          <p className="mt-0.5 text-[12px] leading-4 text-muted-foreground">
            {tx(
              "settings.pair.subtitle",
              "Scan this QR from the nanobot mobile app to connect it to this gateway.",
            )}
          </p>
        </div>
      </div>

      <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
        <div className="grid h-[240px] w-[240px] shrink-0 place-items-center rounded-xl border border-border/60 bg-white p-2">
          {dataUrl ? (
            <img src={dataUrl} alt={tx("settings.pair.qrAlt", "Pairing QR code")} className="h-full w-full" />
          ) : (
            <span className="text-[12px] text-muted-foreground">
              {tx("settings.pair.enterUrl", "Enter a reachable URL")}
            </span>
          )}
        </div>

        <div className="min-w-0 flex-1 space-y-3">
          <label className="block space-y-1">
            <span className="text-[12px] font-medium text-foreground/80">
              {tx("settings.pair.gatewayUrl", "Gateway address (reachable from the phone)")}
            </span>
            <Input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://your-host:8765"
              className="h-9 rounded-lg text-[13px]"
            />
          </label>

          <Button
            size="sm"
            variant="outline"
            onClick={async () => {
              const ok = await copyTextToClipboard(payload);
              if (ok) {
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1500);
              }
            }}
            className="rounded-full"
          >
            {copied ? <Check className="mr-1.5 h-3.5 w-3.5" aria-hidden /> : <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden />}
            {copied
              ? tx("settings.pair.copied", "Copied")
              : tx("settings.pair.copyPayload", "Copy pairing text")}
          </Button>

          {isLocalhost ? (
            <p className="text-[11.5px] leading-4 text-amber-600 dark:text-amber-400">
              {tx(
                "settings.pair.localhostWarn",
                "This is a localhost address — replace it with your machine's LAN IP or HTTPS hostname so the phone can reach it (needs host \"0.0.0.0\" + a secret).",
              )}
            </p>
          ) : null}
          {!secret ? (
            <p className="text-[11.5px] leading-4 text-muted-foreground">
              {tx(
                "settings.pair.noSecret",
                "No access secret is set for this session. Set tokenIssueSecret on the gateway so remote devices can authenticate.",
              )}
            </p>
          ) : null}
          <p className="text-[11.5px] leading-4 text-muted-foreground">
            {tx(
              "settings.pair.securityNote",
              "This code contains your access secret — only show it to devices you trust. Prefer HTTPS so traffic isn't sent in the clear.",
            )}
          </p>
        </div>
      </div>
    </section>
  );
}

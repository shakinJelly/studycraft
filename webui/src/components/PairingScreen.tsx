import { useState } from "react";
import { Loader2, QrCode } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { isNative } from "@/lib/gateway";

export interface PairPayload {
  url: string;
  secret: string;
}

/** Parse a scanned QR value: either the JSON pairing blob produced by the
 * "Pair a device" panel, or a bare gateway URL. */
export function parsePairPayload(raw: string): PairPayload | null {
  const text = raw.trim();
  if (!text) return null;
  try {
    const data = JSON.parse(text) as { url?: unknown; secret?: unknown };
    if (data && typeof data.url === "string" && data.url) {
      return { url: data.url, secret: typeof data.secret === "string" ? data.secret : "" };
    }
  } catch {
    // not JSON — fall through to bare-URL handling
  }
  if (/^https?:\/\//i.test(text)) {
    return { url: text, secret: "" };
  }
  return null;
}

/**
 * First-run pairing screen for the native app: scan the QR shown by the
 * gateway's WebUI ("Pair a device"), or type the gateway URL + secret manually.
 */
export function PairingScreen({
  failed,
  onPair,
}: {
  failed: boolean;
  onPair: (config: PairPayload) => void;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState("");
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scan = async () => {
    setError(null);
    setScanning(true);
    try {
      const { BarcodeScanner } = await import("@capacitor-mlkit/barcode-scanning");
      const perm = await BarcodeScanner.requestPermissions();
      if (perm.camera !== "granted" && perm.camera !== "limited") {
        setError(tx("app.pairing.cameraDenied", "Camera permission is required to scan the code."));
        return;
      }
      const { barcodes } = await BarcodeScanner.scan();
      const raw = barcodes[0]?.rawValue ?? "";
      const parsed = parsePairPayload(raw);
      if (!parsed) {
        setError(tx("app.pairing.badCode", "That QR code isn't a nanobot pairing code."));
        return;
      }
      onPair(parsed);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setScanning(false);
    }
  };

  const submitManual = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = url.trim();
    if (!trimmed) return;
    onPair({ url: trimmed, secret: secret.trim() });
  };

  return (
    <div className="flex h-full w-full items-center justify-center px-6">
      <div className="flex w-full max-w-sm flex-col gap-5">
        <div className="flex flex-col items-center gap-1 text-center">
          <img src="/brand/nanobot_icon.png" alt="" className="mb-1 h-10 w-10 object-contain" />
          <p className="text-lg font-semibold">{tx("app.pairing.title", "Connect to your gateway")}</p>
          <p className="text-sm text-muted-foreground">
            {tx(
              "app.pairing.hint",
              "Open the nanobot WebUI on your computer, go to Settings → Pair a device, and scan the QR code.",
            )}
          </p>
        </div>

        {failed ? (
          <p className="text-center text-sm text-destructive">
            {tx("app.pairing.failed", "Couldn't connect. Check the address and secret, then try again.")}
          </p>
        ) : null}

        {isNative() ? (
          <Button type="button" onClick={scan} disabled={scanning} className="h-11 rounded-xl">
            {scanning ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />
            ) : (
              <QrCode className="mr-2 h-4 w-4" aria-hidden />
            )}
            {tx("app.pairing.scan", "Scan QR code")}
          </Button>
        ) : null}

        <div className="flex items-center gap-3 text-[11px] uppercase tracking-wide text-muted-foreground/70">
          <span className="h-px flex-1 bg-border" />
          {tx("app.pairing.or", "or enter manually")}
          <span className="h-px flex-1 bg-border" />
        </div>

        <form onSubmit={submitManual} className="flex flex-col gap-3">
          <Input
            type="url"
            inputMode="url"
            autoCapitalize="none"
            autoCorrect="off"
            placeholder={tx("app.pairing.urlPlaceholder", "https://your-host:8765")}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <Input
            type="password"
            placeholder={tx("app.pairing.secretPlaceholder", "Access secret")}
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
          />
          {error ? <p className="text-sm text-destructive">{error}</p> : null}
          <Button type="submit" variant="outline" disabled={!url.trim()} className="h-11 rounded-xl">
            {tx("app.pairing.connect", "Connect")}
          </Button>
        </form>
      </div>
    </div>
  );
}

import { afterEach, describe, expect, it } from "vitest";

import { clearGatewayConfig, resolveApiUrl, setGatewayConfig } from "@/lib/gateway";
import { parsePairPayload } from "@/components/PairingScreen";
import { buildPairPayload } from "@/components/settings/PairDevicePanel";

describe("resolveApiUrl", () => {
  afterEach(() => clearGatewayConfig());

  it("is a no-op with no configured base (same-origin web)", () => {
    clearGatewayConfig();
    expect(resolveApiUrl("/api/settings")).toBe("/api/settings");
  });

  it("prefixes root-relative paths with the configured gateway origin", () => {
    setGatewayConfig({ url: "https://host:8765/", secret: "s" });
    expect(resolveApiUrl("/api/settings")).toBe("https://host:8765/api/settings");
    expect(resolveApiUrl("/webui/bootstrap")).toBe("https://host:8765/webui/bootstrap");
  });

  it("leaves absolute, data:, and blob: URLs untouched", () => {
    setGatewayConfig({ url: "https://host:8765", secret: "s" });
    expect(resolveApiUrl("https://cdn.example/x.png")).toBe("https://cdn.example/x.png");
    expect(resolveApiUrl("data:image/png;base64,AAAA")).toBe("data:image/png;base64,AAAA");
    expect(resolveApiUrl("blob:abc")).toBe("blob:abc");
  });
});

describe("pairing payload", () => {
  it("round-trips build -> parse", () => {
    const payload = buildPairPayload("https://host:8765/", "sekret");
    expect(JSON.parse(payload)).toEqual({ v: 1, url: "https://host:8765", secret: "sekret" });
    expect(parsePairPayload(payload)).toEqual({ url: "https://host:8765", secret: "sekret" });
  });

  it("accepts a bare gateway URL", () => {
    expect(parsePairPayload("https://host:8765")).toEqual({ url: "https://host:8765", secret: "" });
  });

  it("rejects non-pairing text", () => {
    expect(parsePairPayload("hello world")).toBeNull();
    expect(parsePairPayload("")).toBeNull();
    expect(parsePairPayload('{"nope":true}')).toBeNull();
  });
});

import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { Preview } from "./Preview";
import { BuilderClient } from "./client";
import { makePreview, PREVIEW_SANDBOX } from "./preview-document";

const html =
  "<html><head><title>Test</title></head><body><script>window.started = true;</script><button>完成</button></body></html>";

beforeAll(() => {
  // Browser DOMParser documents are inert; prevent happy-dom from executing injected scripts.
  (
    window as unknown as {
      happyDOM: { settings: { disableJavaScriptEvaluation: boolean } };
    }
  ).happyDOM.settings.disableJavaScriptEvaluation = true;
});

describe("isolated application preview", () => {
  it("places the restrictive policy and storage SDK before generated code", () => {
    const result = makePreview(html, "test-channel");
    expect(result.indexOf("Content-Security-Policy")).toBeLessThan(
      result.indexOf("Object.defineProperty"),
    );
    expect(result.indexOf("Object.defineProperty")).toBeLessThan(
      result.indexOf("window.started"),
    );
    expect(result).toContain("connect-src 'none'");
    expect(result).toContain("loadState");
    expect(result).toContain("saveState");
    expect(PREVIEW_SANDBOX).toBe("allow-scripts allow-forms");
    expect(PREVIEW_SANDBOX).not.toContain("allow-same-origin");
  });

  it("rejects spoofed storage requests and binds real requests to the host project", async () => {
    const client = new BuilderClient();
    const request = vi
      .spyOn(client, "request")
      .mockResolvedValue({ data: {}, version: 0 });
    render(
      <Preview
        client={client}
        projectId="owned-project"
        html={html}
        reload={0}
        onSaved={() => {}}
      />,
    );
    const frame = screen.getByTitle("生成的学习应用") as HTMLIFrameElement;
    const document = new DOMParser().parseFromString(frame.srcdoc, "text/html");
    const script = document.querySelector("script")!.textContent!;
    const channel = JSON.parse(script.match(/const channel = ("[^"]+");/)![1]);
    const data = {
      source: "studycraft-preview",
      channel,
      kind: "storage",
      id: "1",
      operation: "load",
      project_id: "victim",
    };
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", { source: window, origin: "null", data }),
      );
    });
    expect(request).not.toHaveBeenCalled();
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          source: frame.contentWindow,
          origin: "https://attacker.invalid",
          data,
        }),
      );
    });
    expect(request).not.toHaveBeenCalled();
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          source: frame.contentWindow,
          origin: "null",
          data: { ...data, channel: "wrong-channel" },
        }),
      );
    });
    expect(request).not.toHaveBeenCalled();
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          source: frame.contentWindow,
          origin: "null",
          data,
        }),
      );
    });
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith("builder.state.load", {
        project_id: "owned-project",
      }),
    );
  });
});

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IntegrationsSettings } from "@/components/settings/IntegrationsSettings";
import { PairDevicePanel } from "@/components/settings/PairDevicePanel";
import { setAppLanguage } from "@/i18n";
import type { IntegrationsPayload, SettingsPayload } from "@/lib/types";

function jsonResponse(body: unknown): Response {
  return { ok: true, status: 200, json: async () => body } as Response;
}

function settingsWith(integrations: IntegrationsPayload): SettingsPayload {
  return { integrations } as unknown as SettingsPayload;
}

const EMPTY: IntegrationsPayload = {
  canvas: { configured: false, env_fallback: false },
  github: { configured: false, gh_cli_available: true, env_fallback: false },
  piazza: { configured: false, env_fallback: false },
  discourse_sites: [],
  feishu: { configured: false, enabled: false, domain: "feishu" },
  custom_sites: [],
};

function renderPanel(integrations: IntegrationsPayload = EMPTY) {
  const onApplied = vi.fn();
  const fetchMock = vi.fn(async () => jsonResponse(settingsWith(integrations)));
  vi.stubGlobal("fetch", fetchMock);
  render(
    <IntegrationsSettings
      settings={settingsWith(integrations)}
      token="tok"
      onApplied={onApplied}
    />,
  );
  return { onApplied, fetchMock };
}

describe("IntegrationsSettings", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders the curated integration set", () => {
    renderPanel();
    expect(screen.getByText("Canvas LMS")).toBeInTheDocument();
    expect(screen.getByText("Piazza")).toBeInTheDocument();
    expect(screen.getByText("GitHub")).toBeInTheDocument();
    expect(screen.getByText("Feishu / Lark")).toBeInTheDocument();
    expect(screen.getByText("Discourse forums")).toBeInTheDocument();
    expect(screen.getByText("Connected websites")).toBeInTheDocument();
  });

  it("localizes connection and mobile pairing copy in Simplified Chinese", async () => {
    await setAppLanguage("zh-CN");
    renderPanel({
      ...EMPTY,
      canvas: { configured: true, env_fallback: false },
      github: { configured: true, gh_cli_available: true, env_fallback: false },
    });

    expect(screen.getByText("在聊天中读取 Canvas 账户的课程、文件、作业和成绩。")).toBeInTheDocument();
    expect(screen.getByText("让 nanobot 通过 gh CLI 读取仓库、议题、拉取请求和 CI 运行记录。")).toBeInTheDocument();
    expect(screen.getAllByText("已连接")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "管理" })).toHaveLength(2);
    expect(screen.getByRole("button", { name: "添加论坛" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "添加网站" })).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "管理" })[0]);
    const canvasSettingsLink = await screen.findByRole("link", {
      name: "打开 Canvas 账户设置",
    });
    expect(canvasSettingsLink).toHaveAttribute(
      "href",
      "https://oc.sjtu.edu.cn/profile/settings",
    );

    render(<PairDevicePanel />);
    expect(screen.getByText("配对移动设备")).toBeInTheDocument();
    expect(screen.getByText("网关地址（手机需要能够访问）")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "复制配对信息" })).toBeInTheDocument();
    expect(screen.queryByText("Pair a mobile device")).not.toBeInTheDocument();
  });

  it("creates a Discourse forum via the discourse endpoint", async () => {
    const { fetchMock } = renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /Add forum/ }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByPlaceholderText("shuiyuan"), {
      target: { value: "shuiyuan" },
    });
    fireEvent.change(
      within(dialog).getByPlaceholderText("https://shuiyuan.sjtu.edu.cn"),
      { target: { value: "https://shuiyuan.sjtu.edu.cn" } },
    );
    fireEvent.change(within(dialog).getByPlaceholderText("_forum_session=…; _t=…"), {
      target: { value: "_forum_session=abc" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Connect forum" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/api/settings/integrations/discourse/create");
    expect(url).toContain("name=shuiyuan");
    expect(url).toContain("session_cookie=");
  });

  it("connects Canvas by posting the token to the canvas endpoint", async () => {
    const { fetchMock, onApplied } = renderPanel();
    // Canvas is the first card; open its connect dialog.
    fireEvent.click(screen.getAllByRole("button", { name: "Connect" })[0]);
    const dialog = await screen.findByRole("dialog");
    const tokenInput = within(dialog).getByPlaceholderText("1234~…");
    const canvasUrlInput = within(dialog).getByPlaceholderText("https://oc.sjtu.edu.cn");
    const settingsLink = within(dialog).getByRole("link", {
      name: "Open Canvas account settings",
    });
    expect(settingsLink).toHaveAttribute(
      "href",
      "https://oc.sjtu.edu.cn/profile/settings",
    );
    fireEvent.change(canvasUrlInput, {
      target: { value: "https://canvas.example.edu/courses" },
    });
    expect(settingsLink).toHaveAttribute(
      "href",
      "https://canvas.example.edu/profile/settings",
    );
    fireEvent.change(tokenInput, { target: { value: "canvas-secret" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/api/settings/integrations/canvas/update");
    expect(url).toContain("token=canvas-secret");
    await waitFor(() => expect(onApplied).toHaveBeenCalledTimes(1));
  });

  it("creates a custom site (e.g. Piazza) via the custom-sites endpoint", async () => {
    const { fetchMock } = renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /Add website/ }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByPlaceholderText("piazza"), {
      target: { value: "piazza" },
    });
    fireEvent.change(
      within(dialog).getByPlaceholderText("https://piazza.com/class/xxxxxxxx"),
      { target: { value: "https://piazza.com/class/abc" } },
    );
    fireEvent.change(within(dialog).getByPlaceholderText("…"), {
      target: { value: "session=xyz" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Connect site" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/api/settings/integrations/custom-sites/create");
    expect(url).toContain("name=piazza");
    expect(url).toContain("auth_kind=cookie");
  });
});

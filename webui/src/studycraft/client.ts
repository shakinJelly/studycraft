import type { BuilderEvent, ConnectionStatus } from "./types";

export class BuilderClient {
  private socket: WebSocket | null = null;
  private stopped = false;
  private attempt = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private pending = new Map<
    string,
    {
      resolve: (data: unknown) => void;
      reject: (error: Error) => void;
      timer: ReturnType<typeof setTimeout>;
    }
  >();
  private listeners = new Set<(event: BuilderEvent) => void>();
  status: ConnectionStatus = "connecting";
  model = "";
  configured = false;
  onStatus: (status: ConnectionStatus) => void = () => {};

  subscribe(callback: (event: BuilderEvent) => void) {
    this.listeners.add(callback);
    return () => {
      this.listeners.delete(callback);
    };
  }

  private setStatus(status: ConnectionStatus) {
    this.status = status;
    this.onStatus(status);
  }

  async connect() {
    this.stopped = false;
    this.setStatus("connecting");
    try {
      const response = await fetch("/webui/bootstrap", {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("暂时无法连接服务器");
      const data = await response.json();
      if (this.stopped) return;
      this.model = data.model;
      this.configured = data.model_configured;
      const url = new URL("/ws", window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.searchParams.set("token", data.token);
      const socket = new WebSocket(url);
      this.socket = socket;
      socket.onmessage = ({ data: raw }) => {
        let event: BuilderEvent;
        try {
          event = JSON.parse(raw);
        } catch {
          return;
        }
        if (event.type === "builder.ready") {
          this.attempt = 0;
          this.setStatus("ready");
        }
        const waiting = event.request_id
          ? this.pending.get(event.request_id)
          : undefined;
        if (waiting && event.request_id) {
          clearTimeout(waiting.timer);
          this.pending.delete(event.request_id);
          if (event.type === "builder.error")
            waiting.reject(new Error(event.message || "操作失败"));
          else waiting.resolve(event.data);
        }
        this.listeners.forEach((listener) => listener(event));
      };
      socket.onclose = () => {
        for (const item of this.pending.values()) {
          clearTimeout(item.timer);
          item.reject(new Error("连接中断，请重新连接后检查结果。"));
        }
        this.pending.clear();
        this.retry();
      };
      socket.onerror = () => socket.close();
    } catch {
      this.retry();
    }
  }

  private retry() {
    if (this.stopped) return;
    this.setStatus("offline");
    clearTimeout(this.timer);
    this.timer = setTimeout(
      () => {
        void this.connect();
      },
      Math.min(1000 * 2 ** this.attempt++, 15000),
    );
  }

  request<T>(
    type: string,
    data: Record<string, unknown> = {},
    requestId = crypto.randomUUID(),
  ): Promise<T> {
    if (this.status !== "ready" || this.socket?.readyState !== WebSocket.OPEN)
      return Promise.reject(new Error("正在重新连接，请稍候。"));
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(requestId);
        reject(new Error("响应超时，请刷新检查操作结果。"));
      }, 15000);
      this.pending.set(requestId, {
        resolve: (value) => resolve(value as T),
        reject,
        timer,
      });
      this.socket!.send(
        JSON.stringify({ ...data, type, request_id: requestId }),
      );
    });
  }

  close() {
    this.stopped = true;
    clearTimeout(this.timer);
    this.socket?.close();
    for (const item of this.pending.values()) {
      clearTimeout(item.timer);
      item.reject(new Error("连接已关闭"));
    }
    this.pending.clear();
  }
}

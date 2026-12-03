import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, LoaderCircle } from "lucide-react";
import { BuilderClient } from "./client";
import { makePreview, PREVIEW_SANDBOX } from "./preview-document";
import type { AppState } from "./types";

interface Props {
  client: BuilderClient;
  projectId: string;
  html: string;
  reload: number;
  onSaved: () => void;
}

export function Preview({ client, projectId, html, reload, onSaved }: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const channel = useMemo(() => crypto.randomUUID(), [projectId, html, reload]);
  const srcDoc = useMemo(() => makePreview(html, channel), [html, channel]);
  const onSavedRef = useRef(onSaved);
  onSavedRef.current = onSaved;

  useEffect(() => {
    setError("");
    setReady(false);
    const timer = setTimeout(() => {
      setReady(true);
      setError("预览尚未准备好，可以刷新预览或描述问题让 AI 修改。");
    }, 15000);
    let active = true;
    const receive = async (event: MessageEvent) => {
      const data = event.data;
      const source = frame.current?.contentWindow;
      if (
        !active ||
        !source ||
        event.source !== source ||
        event.origin !== "null" ||
        !data ||
        data.source !== "studycraft-preview" ||
        data.channel !== channel
      )
        return;
      if (data.kind === "ready") {
        clearTimeout(timer);
        setReady(true);
        return;
      }
      if (data.kind === "error") {
        setError(String(data.message).slice(0, 400));
        return;
      }
      if (
        data.kind !== "storage" ||
        typeof data.id !== "string" ||
        data.id.length > 40 ||
        !["load", "save"].includes(data.operation)
      )
        return;
      let result: unknown;
      let failure: string | undefined;
      try {
        if (data.operation === "load")
          result = await client.request<AppState>("builder.state.load", {
            project_id: projectId,
          });
        else {
          result = await client.request("builder.state.save", {
            project_id: projectId,
            data: data.data,
            version: data.version,
          });
          if (active) onSavedRef.current();
        }
      } catch (caught) {
        failure = caught instanceof Error ? caught.message : "保存失败";
        if (active) setError(failure);
      }
      if (active && frame.current?.contentWindow === source)
        source.postMessage(
          {
            source: "studycraft-host",
            channel,
            id: data.id,
            result,
            error: failure,
          },
          "*",
        );
    };
    window.addEventListener("message", receive);
    return () => {
      active = false;
      clearTimeout(timer);
      window.removeEventListener("message", receive);
    };
  }, [channel, client, projectId]);

  return (
    <div className="preview-frame-wrap">
      {error && (
        <div className="preview-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
          <button onClick={() => setError("")} aria-label="关闭预览提示">
            ×
          </button>
        </div>
      )}
      {!ready && (
        <div className="preview-loading">
          <LoaderCircle className="spin" size={20} /> 正在打开应用
        </div>
      )}
      <iframe
        key={channel}
        ref={frame}
        title="生成的学习应用"
        sandbox={PREVIEW_SANDBOX}
        srcDoc={srcDoc}
        referrerPolicy="no-referrer"
      />
    </div>
  );
}

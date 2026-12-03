// No allow-same-origin: generated code cannot read host cookies, DOM or credentials.
// allow-forms permits local submit handlers; CSP form-action 'none' still forbids navigation/submission.
export const PREVIEW_SANDBOX = "allow-scripts allow-forms";
export const PREVIEW_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; font-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";

export function makePreview(html: string, channel: string): string {
  const document = new DOMParser().parseFromString(html, "text/html");
  const policy = document.createElement("meta");
  policy.httpEquiv = "Content-Security-Policy";
  policy.content = PREVIEW_CSP;
  const script = document.createElement("script");
  script.textContent = `(() => {
    const channel = ${JSON.stringify(channel)};
    const pending = new Map(); let counter = 0; let version = 0;
    let saves = Promise.resolve();
    const post = (kind, extra = {}) => parent.postMessage({source: 'studycraft-preview', channel, kind, ...extra}, '*');
    function call(operation, payload = {}) {
      return new Promise((resolve, reject) => {
        const id = String(++counter);
        const timer = setTimeout(() => {pending.delete(id); reject(new Error('保存服务暂时无响应，请刷新重试。'));}, 20000);
        pending.set(id, {resolve, reject, timer}); post('storage', {id, operation, ...payload});
      });
    }
    addEventListener('message', event => {
      const data = event.data;
      if (event.source !== parent || !data || data.source !== 'studycraft-host' || data.channel !== channel) return;
      const item = pending.get(data.id); if (!item) return;
      clearTimeout(item.timer); pending.delete(data.id);
      data.error ? item.reject(new Error(data.error)) : item.resolve(data.result);
    });
    Object.defineProperty(window, 'studyApp', {value: Object.freeze({
      async loadState() {const result = await call('load'); version = result.version; return result.data;},
      saveState(data) {
        const snapshot = JSON.parse(JSON.stringify(data));
        const next = saves.then(async () => {
          const result = await call('save', {data: snapshot, version}); version = result.version;
        });
        saves = next.catch(() => {}); return next;
      }
    }), writable: false});
    addEventListener('error', event => post('error', {message: String(event.message || '页面运行出错').slice(0,400)}));
    addEventListener('unhandledrejection', event => post('error', {message: String(event.reason?.message || event.reason || '操作未完成').slice(0,400)}));
    addEventListener('DOMContentLoaded', () => post('ready'));
  })();`;
  document.head.prepend(script);
  document.head.prepend(policy);
  return "<!doctype html>\n" + document.documentElement.outerHTML;
}

import { type Api } from "./bridge";

/** WebView may expose an empty API object before publishing its RPC wrappers. */
export function watchDesktopApi(
  required: readonly string[],
  onReady: (api: Api) => void,
  onWaiting: () => void,
): () => void {
  let finished = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = performance.now() + 15_000;

  function stop() {
    finished = true;
    clearTimeout(timer);
    window.removeEventListener("pywebviewready", probe);
    window.removeEventListener("focus", probe);
  }
  function probe() {
    if (finished) return;
    const api = window.pywebview?.api;
    const methods = api as unknown as Record<string, unknown> | undefined;
    if (!api || !methods || !required.every(method => typeof methods[method] === "function")) return;
    stop();
    onReady(api);
  }
  function retry() {
    probe();
    if (finished) return;
    if (performance.now() >= deadline) {
      // A very late native event or focusing the window can still recover.
      onWaiting();
      return;
    }
    timer = setTimeout(retry, 100);
  }
  window.addEventListener("pywebviewready", probe);
  window.addEventListener("focus", probe);
  retry();
  return stop;
}

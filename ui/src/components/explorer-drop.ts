import { useEffect, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from "react";
import type { Entry, Folder } from "../bridge";

type Destination = { entry: Entry; root: Folder };
type Gesture = {
  entry: Entry; parentId: string; button: HTMLButtonElement;
  pointerId: number; x: number; y: number; active: boolean;
};
const threshold = 6;
const expandDelay = 550;
const isExternalType = (item: string) => item === "Files" || item === "text/uri-list";

/** Explorer moves stay in the workbench: no OS drag session, file paths or
 * DataTransfer formats. This also handles WebView2 hosts that consume a
 * native HTML drag before the folder can receive its drop event. */
export function useExplorerDrop({ enabled, canStart, expand, move }: {
  enabled: boolean;
  canStart: (entry: Entry) => boolean;
  expand: (entry: Entry, root: Folder) => void;
  move: (entry: Entry, target: Entry, root: Folder) => Promise<void>;
}) {
  const callbacks = useRef({ canStart, expand, move });
  callbacks.current = { canStart, expand, move };
  const source = useRef<Gesture | null>(null);
  const targets = useRef(new WeakMap<Element, Destination>());
  const hover = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const busy = useRef(false);
  const skipPointerClick = useRef(false);
  const [targetId, setTargetId] = useState<string | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);

  function mark(destination: Destination | null) {
    const id = destination?.entry.id ?? null;
    if (hover.current === id) return;
    window.clearTimeout(timer.current);
    hover.current = id;
    setTargetId(id);
    if (destination) {
      timer.current = window.setTimeout(() => {
        const drag = source.current;
        if (drag?.active && hover.current === id)
          callbacks.current.expand(destination.entry, destination.root);
      }, expandDelay);
    }
  }

  function stop() {
    const drag = source.current;
    source.current = null;
    if (drag?.active) setDragId(null);
    if (drag?.button.hasPointerCapture(drag.pointerId)) drag.button.releasePointerCapture(drag.pointerId);
    mark(null);
  }

  function inspect(event: PointerEvent, drag: Gesture) {
    const element = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-explorer-drop-id]");
    const destination = element && targets.current.get(element);
    if (!destination || destination.entry.id === drag.parentId || destination.entry.id === drag.entry.id ||
        destination.entry.ancestors?.some((ancestor) => ancestor.id === drag.entry.id)) return null;
    return destination;
  }

  useEffect(() => {
    if (!enabled) return;
    const clearClick = () => { skipPointerClick.current = false; };
    const cancelClick = (event: MouseEvent) => {
      if (event.detail && skipPointerClick.current) {
        skipPointerClick.current = false;
        event.preventDefault();
        event.stopPropagation();
      }
    };
    function onMove(event: PointerEvent) {
      const drag = source.current;
      if (!drag || event.pointerId !== drag.pointerId) return;
      if (!(event.buttons & 1) || !drag.button.isConnected) { stop(); return; }
      if (!drag.active) {
        if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < threshold) return;
        skipPointerClick.current = true;
        if (!callbacks.current.canStart(drag.entry)) { stop(); return; }
        drag.active = true;
        setDragId(drag.entry.id);
        try { drag.button.setPointerCapture(event.pointerId); }
        catch { stop(); return; }
      }
      event.preventDefault();
      mark(inspect(event, drag));
    }
    function onUp(event: PointerEvent) {
      const drag = source.current;
      if (!drag || event.pointerId !== drag.pointerId) return;
      const destination = drag.active && drag.button.isConnected ? inspect(event, drag) : null;
      stop();
      if (!destination) return;
      event.preventDefault();
      busy.current = true;
      void callbacks.current.move(drag.entry, destination.entry, destination.root).finally(() => { busy.current = false; });
    }
    function onCancel(event: PointerEvent) {
      if (source.current?.pointerId === event.pointerId) stop();
    }
    const cancelByKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && source.current) {
        event.preventDefault();
        event.stopPropagation();
        stop();
      }
    };
    window.addEventListener("pointerdown", clearClick, true);
    window.addEventListener("click", cancelClick, true);
    window.addEventListener("pointermove", onMove, { capture: true, passive: false });
    window.addEventListener("pointerup", onUp, true);
    window.addEventListener("pointercancel", onCancel, true);
    window.addEventListener("lostpointercapture", onCancel, true);
    window.addEventListener("keydown", cancelByKey, true);
    window.addEventListener("blur", stop);
    return () => {
      window.removeEventListener("pointerdown", clearClick, true);
      window.removeEventListener("click", cancelClick, true);
      window.removeEventListener("pointermove", onMove, true);
      window.removeEventListener("pointerup", onUp, true);
      window.removeEventListener("pointercancel", onCancel, true);
      window.removeEventListener("lostpointercapture", onCancel, true);
      window.removeEventListener("keydown", cancelByKey, true);
      window.removeEventListener("blur", stop);
      stop();
    };
  }, [enabled]);

  function sourceProps(entry: Entry, root: Folder) {
    if (!enabled || (entry.kind !== "file" && entry.kind !== "dir") || !entry.id || entry.id === root.id) return {};
    return {
      "data-explorer-drag-source": entry.id,
      "data-explorer-dragging": dragId === entry.id ? "true" : undefined,
      onPointerDown(event: ReactPointerEvent<HTMLButtonElement>) {
        if (event.button !== 0 || !event.isPrimary || event.pointerType === "touch" || busy.current) return;
        const parentId = entry.ancestors?.at(-1)?.id || root.id;
        source.current = { entry, parentId, button: event.currentTarget, pointerId: event.pointerId,
                           x: event.clientX, y: event.clientY, active: false };
      },
      onDragStart: (event: DragEvent<HTMLButtonElement>) => event.preventDefault(),
    };
  }

  function destinationProps(entry: Entry, root: Folder) {
    if (!enabled || entry.kind !== "dir" || !entry.id) return {};
    return {
      "data-explorer-drop-id": entry.id,
      "data-explorer-drop-target": targetId === entry.id ? "move" : undefined,
      ref: (el: HTMLButtonElement | null) => { if (el) targets.current.set(el, { entry, root }); },
    };
  }

  function preventExternalFiles(event: DragEvent<HTMLElement>) {
    // Do not let the WebView navigate to a file or URL dropped from another window.
    if (Array.from(event.dataTransfer.types).some(isExternalType)) {
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    }
  }

  return { sourceProps, destinationProps, preventExternalFiles };
}

export type ExplorerDrop = ReturnType<typeof useExplorerDrop>;

import { useEffect, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from "react";
import type { Entry, Folder } from "../bridge";

type Destination = { entry: Entry; root: Folder };
type Inspection =
  | { destination: Destination; chatTarget?: never; reason?: never }
  | { destination: null; chatTarget: true; reason?: never }
  | { destination: null; chatTarget?: never; reason: "choose-folder" | "same-folder" | "inside-itself" | "choose-file" };
type Feedback = { point: { x: number; y: number }; entry: Entry; inspection: Inspection };

function createFeedbackStore() {
  let snapshot: Feedback | null = null;
  let pending: Feedback | null = null;
  let frame = 0;
  const listeners = new Set<() => void>();
  const publish = () => {
    frame = 0;
    if (snapshot === pending) return;
    snapshot = pending;
    listeners.forEach(listener => listener());
  };
  return {
    getSnapshot: () => snapshot,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    set(value: Feedback | null) {
      pending = value;
      if (value) {
        if (!frame) frame = window.requestAnimationFrame(publish);
      } else {
        window.cancelAnimationFrame(frame);
        publish();
      }
    },
  };
}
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
export function useExplorerDrop({ enabled, canStart, expand, move, chatDropEnabled = false, onDropToChat }: {
  enabled: boolean;
  canStart: (entry: Entry) => boolean;
  expand: (entry: Entry, root: Folder) => void;
  move: (entry: Entry, target: Entry, root: Folder) => Promise<void>;
  chatDropEnabled?: boolean;
  onDropToChat?: (entry: Entry) => Promise<void> | void;
}) {
  const callbacks = useRef({ canStart, expand, move, chatDropEnabled, onDropToChat });
  callbacks.current = { canStart, expand, move, chatDropEnabled, onDropToChat };
  const source = useRef<Gesture | null>(null);
  const targets = useRef(new WeakMap<Element, Destination>());
  const hover = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const busy = useRef(false);
  const skipPointerClick = useRef(false);
  const [targetId, setTargetId] = useState<string | null>(null);
  const [chatTarget, setChatTarget] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);
  const [feedback] = useState(createFeedbackStore);

  function mark(destination: Destination | null, overChat = false) {
    setChatTarget(prev => prev === overChat ? prev : overChat);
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
    feedback.set(null);
    if (drag?.button.hasPointerCapture(drag.pointerId)) drag.button.releasePointerCapture(drag.pointerId);
    mark(null);
  }

  function inspect(event: PointerEvent, drag: Gesture): Inspection {
    const pointed = document.elementFromPoint(event.clientX, event.clientY);
    if (callbacks.current.chatDropEnabled && pointed?.closest("[data-agent-chat-drop-zone]")) {
      return drag.entry.kind === "file"
        ? { destination: null, chatTarget: true }
        : { destination: null, reason: "choose-file" };
    }
    // The workspace root's separate reorder grip lives in its header row.
    // It may not start a file move, but the whole row is a folder destination.
    const element = pointed?.closest("[data-explorer-drop-id]") ??
      pointed?.closest(".explorer-root-header")?.querySelector(":scope > [data-explorer-drop-id]");
    const destination = element ? targets.current.get(element) : undefined;
    if (!destination) return { destination: null, reason: "choose-folder" };
    if (destination.entry.id === drag.entry.id ||
        destination.entry.ancestors?.some((ancestor) => ancestor.id === drag.entry.id))
      return { destination: null, reason: "inside-itself" };
    if (destination.entry.id === drag.parentId) return { destination: null, reason: "same-folder" };
    return { destination };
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
      const inspection = inspect(event, drag);
      mark(inspection.destination, Boolean(inspection.chatTarget));
      feedback.set({ point: {x: event.clientX, y: event.clientY}, entry: drag.entry, inspection });
    }
    function onUp(event: PointerEvent) {
      const drag = source.current;
      if (!drag || event.pointerId !== drag.pointerId) return;
      const inspection = drag.active && drag.button.isConnected ? inspect(event, drag) : null;
      const destination = inspection?.destination ?? null;
      stop();
      if (inspection?.chatTarget) {
        event.preventDefault();
        void callbacks.current.onDropToChat?.(drag.entry);
        return;
      }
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
        if (event.button !== 0 || !event.isPrimary || event.pointerType === "touch" || source.current || busy.current) return;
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

  return { sourceProps, destinationProps, preventExternalFiles, feedback, targetId, chatTarget };
}

export type ExplorerDrop = ReturnType<typeof useExplorerDrop>;

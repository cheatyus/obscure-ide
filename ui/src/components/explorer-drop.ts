import { useEffect, useRef, useState, type DragEvent } from "react";
import type { Entry, Folder } from "../bridge";

/** Only our own Explorer tree exports this marker, never real paths or bytes.
 * A matching in-memory source is required; drops from other windows are inert. */
const type = "application/x-obscure-explorer-file";
const expandDelay = 550;
const isExternalType = (item: string) => item === "Files" || item === "text/uri-list";
const isInternal = (event: DragEvent) => {
  const formats = Array.from(event.dataTransfer.types);
  return formats.includes(type) && !formats.some(isExternalType);
};

export function useExplorerDrop({ enabled, canStart, expand, move }: {
  enabled: boolean;
  canStart: (entry: Entry) => boolean;
  expand: (entry: Entry, root: Folder) => void;
  move: (entry: Entry, target: Entry, root: Folder) => Promise<void>;
}) {
  const source = useRef<{ entry: Entry; parentId: string } | null>(null);
  const hover = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const busy = useRef(false);
  const [targetId, setTargetId] = useState<string | null>(null);

  function setTarget(id: string | null) {
    if (hover.current === id) return;
    window.clearTimeout(timer.current);
    timer.current = undefined;
    hover.current = id;
    setTargetId(id);
  }

  function stop() {
    source.current = null;
    setTarget(null);
  }

  useEffect(() => {
    if (!enabled) stop();
    // Also clean up if the source row was remounted during a tree refresh.
    window.addEventListener("dragend", stop);
    return () => {
      window.removeEventListener("dragend", stop);
      window.clearTimeout(timer.current);
    };
  }, [enabled]);

  function sourceProps(entry: Entry, root: Folder) {
    if (!enabled || entry.kind !== "file" || !entry.id) return {};
    return {
      draggable: true,
      onDragStart(event: DragEvent<HTMLButtonElement>) {
        if (busy.current || !canStart(entry)) {
          event.preventDefault();
          return;
        }
        const parentId = entry.ancestors?.at(-1)?.id || root.id;
        source.current = { entry, parentId };
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData(type, "move");
      },
      onDragEnd: stop,
    };
  }

  function destinationProps(entry: Entry, root: Folder) {
    if (!enabled || entry.kind !== "dir" || !entry.id) return {};
    function accepts(event: DragEvent) {
      return source.current && !busy.current && isInternal(event) && source.current.parentId !== entry.id;
    }
    return {
      "data-explorer-drop-target": targetId === entry.id ? "move" : undefined,
      onDragOver(event: DragEvent<HTMLButtonElement>) {
        if (!accepts(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        if (hover.current === entry.id) return;
        setTarget(entry.id);
        timer.current = window.setTimeout(() => {
          if (source.current && hover.current === entry.id) expand(entry, root);
        }, expandDelay);
      },
      onDragLeave(event: DragEvent<HTMLButtonElement>) {
        if (hover.current === entry.id &&
            !(event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)))
          setTarget(null);
      },
      onDrop(event: DragEvent<HTMLButtonElement>) {
        if (!accepts(event)) return;
        event.preventDefault();
        event.stopPropagation();
        const original = source.current!.entry;
        stop();
        busy.current = true;
        void move(original, entry, root).finally(() => { busy.current = false; });
      },
    };
  }

  function preventExternalFiles(event: DragEvent<HTMLElement>) {
    // Suppress the WebView's native "navigate to the dropped file" behavior
    // in this pane without advertising an OS import/drop target.
    if (Array.from(event.dataTransfer.types).some(isExternalType)) {
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    }
  }

  return { sourceProps, destinationProps, preventExternalFiles };
}

export type ExplorerDrop = ReturnType<typeof useExplorerDrop>;

import { useEffect, useRef, useState, type MouseEvent, type PointerEvent } from "react";
import { panelPositions, type PanelPosition } from "../workbench-layout";
import { useI18n } from "../i18n";

const threshold = 6;
const names: Record<PanelPosition, string> = {
  top: "Topo", bottom: "Embaixo", left: "Esquerda", right: "Direita",
};

type Gesture = { id: number; x: number; y: number; source: HTMLButtonElement; started: boolean };

/** Pointer capture works even when the host disables WebView2 external drag-and-drop.
 * Only the grip begins a dock gesture; no external transfer payload is accepted. */
export function usePanelDockDrop(enabled: boolean, move: (position: PanelPosition) => void, settings: () => void) {
  const gesture = useRef<Gesture | null>(null);
  const suppressedClick = useRef(false);
  const overlay = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const [hovered, setHovered] = useState<PanelPosition | null>(null);

  function target(x: number, y: number) {
    const node = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-dock-target]");
    return node && overlay.current?.contains(node)
      ? panelPositions.find(position => position === node.dataset.dockTarget) ?? null : null;
  }

  function end() {
    const active = gesture.current;
    if (!active) return;
    gesture.current = null;
    if (active.started) {
      suppressedClick.current = true;
      setDragging(false);
      setHovered(null);
    }
    if (active.source.hasPointerCapture(active.id)) active.source.releasePointerCapture(active.id);
  }

  useEffect(() => {
    if (!enabled) end();
  }, [enabled]);

  useEffect(() => {
    function esc(event: KeyboardEvent) {
      if (event.key === "Escape" && gesture.current) {
        event.preventDefault();
        event.stopPropagation();
        end();
      }
    }
    window.addEventListener("keydown", esc, true);
    window.addEventListener("blur", end);
    return () => {
      window.removeEventListener("keydown", esc, true);
      window.removeEventListener("blur", end);
      const active = gesture.current;
      gesture.current = null;
      if (active?.source.hasPointerCapture(active.id)) active.source.releasePointerCapture(active.id);
    };
  }, []);

  return {
    dragging, hovered, overlay,
    grip: {
      onPointerDown(event: PointerEvent<HTMLButtonElement>) {
        if (!enabled || !event.isPrimary || event.button !== 0 || gesture.current) return;
        const source = event.currentTarget;
        suppressedClick.current = false;
        gesture.current = { id: event.pointerId, x: event.clientX, y: event.clientY, source, started: false };
        source.setPointerCapture(event.pointerId);
      },
      onPointerMove(event: PointerEvent<HTMLButtonElement>) {
        const active = gesture.current;
        if (active?.id !== event.pointerId) return;
        if (!active.started) {
          if (Math.hypot(event.clientX - active.x, event.clientY - active.y) < threshold) return;
          active.started = true;
          setDragging(true);
        }
        event.preventDefault();
        setHovered(target(event.clientX, event.clientY));
      },
      onPointerUp(event: PointerEvent<HTMLButtonElement>) {
        const active = gesture.current;
        if (active?.id !== event.pointerId) return;
        const position = active.started ? target(event.clientX, event.clientY) : null;
        end();
        if (position) move(position);
      },
      onPointerCancel(event: PointerEvent<HTMLButtonElement>) {
        if (gesture.current?.id === event.pointerId) end();
      },
      onLostPointerCapture(event: PointerEvent<HTMLButtonElement>) {
        if (gesture.current?.id === event.pointerId) end();
      },
      onClick(event: MouseEvent<HTMLButtonElement>) {
        if (event.detail > 0 && suppressedClick.current) {
          suppressedClick.current = false;
          event.preventDefault();
          return;
        }
        settings();
      },
    },
  };
}

export type PanelDockDrag = ReturnType<typeof usePanelDockDrop>;

export function PanelDockDrop({ drag }: { drag: PanelDockDrag }) {
  const { t } = useI18n();
  return drag.dragging ? <div className="panel-dock-targets" ref={drag.overlay} aria-hidden="true">
    {panelPositions.map(position => <div key={position} data-dock-target={position}
      data-hovered={drag.hovered === position || undefined}>
      <span>{t(names[position])}</span>
    </div>)}
  </div> : null;
}

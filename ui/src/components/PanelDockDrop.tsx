import { useRef, useState, type DragEvent } from "react";
import { panelPositions, type PanelPosition } from "../workbench-layout";
import { useI18n } from "../i18n";

const format = "application/x-obscure-panel-dock";
const names: Record<PanelPosition, string> = {
  top: "Topo", bottom: "Embaixo", left: "Esquerda", right: "Direita",
};

export function usePanelDockDrop(move: (position: PanelPosition) => void) {
  const active = useRef(false);
  const [dragging, setDragging] = useState(false);
  const [hovered, setHovered] = useState<PanelPosition | null>(null);
  const allowed = (event: DragEvent) => active.current && Array.from(event.dataTransfer.types).includes(format);

  function end() {
    active.current = false;
    setDragging(false);
    setHovered(null);
  }
  function start(event: DragEvent<HTMLButtonElement>) {
    active.current = true;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData(format, "panel");
    setDragging(true);
  }
  return {
    dragging, hovered, start, end,
    over(event: DragEvent, target: PanelPosition) {
      if (!allowed(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      setHovered(target);
    },
    leave(event: DragEvent, position: PanelPosition) {
      if (!(event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)))
        setHovered(current => current === position ? null : current);
    },
    drop(event: DragEvent, position: PanelPosition) {
      if (!allowed(event)) return;
      event.preventDefault();
      event.stopPropagation();
      end();
      move(position);
    },
  };
}

export type PanelDockDrag = ReturnType<typeof usePanelDockDrop>;

export function PanelDockDrop({ drag }: { drag: PanelDockDrag }) {
  const { t } = useI18n();
  return drag.dragging ? <div className="panel-dock-targets" aria-hidden="true">
    {panelPositions.map(position => <div key={position} data-dock-target={position}
      data-hovered={drag.hovered === position || undefined}
      onDragEnter={event => drag.over(event, position)} onDragOver={event => drag.over(event, position)}
      onDragLeave={event => drag.leave(event, position)}
      onDrop={event => drag.drop(event, position)}>
      <span>{t(names[position])}</span>
    </div>)}
  </div> : null;
}

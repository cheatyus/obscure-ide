import { useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  CheckSquare, Columns2, Copy, FilePlus2, FileText, FolderOpen, FolderPlus,
  History, Image, ListTree, MessageSquare, Pencil, Pin, Scissors, Settings2,
  SquareArrowOutUpRight, SquarePlus, Trash2, Workflow,
} from "lucide-react";
import "./context-menu.css";

export type ContextPosition = { x: number; y: number };
export type ExplorerAction = {
  label: string;
  run: () => void;
  disabled?: boolean;
  title?: string;
  danger?: boolean;
  key?: string;
  group?: string;
};

const GAP = 6;
const WIDTH = 252;
const MAX_HEIGHT = 348;

function iconFor(label: string): ReactNode {
  const Icon =
    label === "Abrir" ? FileText :
    label === "Abrir ao lado" ? Columns2 :
    label.startsWith("Abrir com") ? SquareArrowOutUpRight :
    label.startsWith("Prévia") ? Image :
    label.startsWith("Novo arquivo") ? FilePlus2 :
    label.startsWith("Nova pasta") || label.startsWith("Adicionar pasta") ? FolderPlus :
    label.startsWith("Revelar") ? FolderOpen :
    label.startsWith("Recortar") ? Scissors :
    label.startsWith("Copiar") ? Copy :
    label === "Colar" ? SquarePlus :
    label.startsWith("Selecionar") ? Pin :
    label.startsWith("Comparar") ? Workflow :
    label.includes("rascunho") ? MessageSquare :
    label.includes("tempo") ? History :
    label.startsWith("Configurar") ? Settings2 :
    label.startsWith("Renomear") ? Pencil :
    label.startsWith("Excluir") || label.startsWith("Remover") ? Trash2 :
    label.startsWith("☑") ? CheckSquare : ListTree;
  return <Icon size={14} aria-hidden="true" />;
}

function availableViewport() {
  const v = window.visualViewport;
  return {
    left: v?.offsetLeft ?? 0,
    top: v?.offsetTop ?? 0,
    width: v?.width ?? document.documentElement.clientWidth,
    height: v?.height ?? document.documentElement.clientHeight,
  };
}

export function ExplorerContext({ title, position, actions, dismiss }: {
  title: string; position: ContextPosition; actions: ExplorerAction[]; dismiss: () => void;
}) {
  const menu = useRef<HTMLDivElement>(null);
  const dismissRef = useRef(dismiss);
  dismissRef.current = dismiss;
  const { x, y } = position;

  useLayoutEffect(() => {
    const surface = menu.current;
    if (!surface) return;
    const origin = document.activeElement;
    const place = () => {
      const v = availableViewport();
      const viewportRight = v.left + v.width, viewportBottom = v.top + v.height;
      surface.style.width = Math.min(WIDTH, Math.max(48, v.width - GAP * 2)) + "px";
      surface.style.maxHeight = Math.min(MAX_HEIGHT, Math.max(28, v.height - GAP * 2)) + "px";
      const { width, height } = surface.getBoundingClientRect();
      const left = x + width + GAP <= viewportRight ? x + 1 : x - width;
      const top = y + height + GAP <= viewportBottom ? y + 1 : y - height;
      surface.style.left = Math.max(v.left + GAP, Math.min(left, viewportRight - width - GAP)) + "px";
      surface.style.top = Math.max(v.top + GAP, Math.min(top, viewportBottom - height - GAP)) + "px";
      surface.style.visibility = "visible";
    };
    place();
    surface.querySelector<HTMLButtonElement>("[role=menuitem]:not(:disabled)")?.focus({preventScroll:true});
    const outside = (e: PointerEvent) => {
      if (!surface.contains(e.target as Node)) dismissRef.current();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopImmediatePropagation();
        dismissRef.current();
        if (origin instanceof HTMLElement && origin.isConnected) origin.focus({preventScroll:true});
        return;
      }
      if (e.key === "Tab") { dismissRef.current(); return }
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
      const rows = Array.from(surface.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not(:disabled)"));
      if (!rows.length) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const current = rows.indexOf(document.activeElement as HTMLButtonElement);
      const index = e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 :
        current < 0 ? (e.key === "ArrowDown" ? 0 : rows.length - 1) :
        (current + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
      rows[index].focus({preventScroll:true});
      rows[index].scrollIntoView({block:"nearest",inline:"nearest"});
    };
    window.addEventListener("pointerdown", outside, true);
    window.addEventListener("keydown", key, true);
    window.addEventListener("resize", place);
    const visual = window.visualViewport;
    visual?.addEventListener("resize", place);
    visual?.addEventListener("scroll", place);
    return () => {
      window.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("keydown", key, true);
      window.removeEventListener("resize", place);
      visual?.removeEventListener("resize", place);
      visual?.removeEventListener("scroll", place);
    };
  }, [x,y,actions.length]);

  const sections: {group:string;rows:ExplorerAction[]}[] = [];
  for (const action of actions) {
    const group = action.group ?? "";
    if (!sections.length || sections[sections.length - 1].group !== group) sections.push({ group, rows: [] });
    sections[sections.length - 1].rows.push(action);
  }
  return createPortal(
    <div className="obscure-context-menu" role="menu" aria-label={title} data-context-menu ref={menu}>
      {sections.map(({group,rows},i)=>(
        <div role="group" key={i} aria-label={group||undefined}>
          {i>0&&<div className="context-menu-divider" role="separator"/>}
          {group&&<div className="context-menu-heading" aria-hidden="true">{group}</div>}
          {rows.map(a=>(
            <button key={a.label} type="button" className={a.danger?"context-menu-row is-destructive":"context-menu-row"}
              title={a.title||a.label} aria-label={a.label} role="menuitem" disabled={a.disabled} tabIndex={-1}
              onClick={()=>{dismissRef.current();a.run()}}>
              <span className="context-menu-icon">{iconFor(a.label)}</span>
              <span className="context-menu-label">{a.label}</span>
              {a.key&&<kbd aria-hidden="true">{a.key}</kbd>}
            </button>
          ))}
        </div>
      ))}
    </div>, document.body
  );
}

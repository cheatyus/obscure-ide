import { useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import {
  ArrowLeft, Check, ChevronRight, Columns2, Copy, FilePlus2, FileText,
  Folder, FolderOpen, FolderPlus, History, Image, ListTree, MessageSquare,
  Pencil, Pin, Scissors, Settings2, SquareArrowOutUpRight, SquarePlus,
  Trash2, Workflow, type LucideIcon,
} from "lucide-react";
import "./context-menu.css";

export type ContextPosition = { x: number; y: number } | { anchor: HTMLElement };
type MenuItemBase = {
  label: string;
  disabled?: boolean;
  title?: string;
  danger?: boolean;
  group?: string;
  icon?: LucideIcon;
};
export type MenuAction = MenuItemBase & (
  | { run: () => void; key?: string; checked?: boolean; children?: never }
  | { children: readonly MenuAction[]; run?: never; key?: never; checked?: never }
);

const GAP = 6, WIDTH = 252, MAX_HEIGHT = 348;
const ROW_SELECTOR = "button[data-menu-row]:not(:disabled)";

function iconFor(label: string): LucideIcon {
  if (label === "Abrir") return FileText;
  if (label === "Abrir ao lado") return Columns2;
  if (label.startsWith("Abrir com")) return SquareArrowOutUpRight;
  if (label.startsWith("Prévia")) return Image;
  if (label.startsWith("Novo arquivo")) return FilePlus2;
  if (label.startsWith("Nova pasta") || label.startsWith("Adicionar pasta")) return FolderPlus;
  if (label.startsWith("Revelar")) return FolderOpen;
  if (label.startsWith("Copiar")) return Copy;
  if (label.startsWith("Recortar")) return Scissors;
  if (label === "Colar") return SquarePlus;
  if (label.startsWith("Marcar")) return Pin;
  if (label.startsWith("Comparar")) return Workflow;
  if (/rascunho/i.test(label)) return MessageSquare;
  if (label.includes("tempo")) return History;
  if (label.startsWith("Configurar")) return Settings2;
  if (label.startsWith("Renomear")) return Pencil;
  if (label.startsWith("Excluir") || label.startsWith("Remover")) return Trash2;
  if (label === "Localização") return Folder;
  return ListTree;
}

export function ContextMenu({ title, position, actions, dismiss, kind }: {
  title: string;
  position: ContextPosition;
  actions: readonly MenuAction[];
  dismiss: () => void;
  kind: "top" | "tree" | "overflow" | "terminal" | "editor";
}) {
  const menu = useRef<HTMLDivElement>(null);
  const origin = useRef<HTMLElement | null>(null);
  const focusLabel = useRef<string | null>(null);
  const [path, setPath] = useState<string[]>([]);
  const anchor = "anchor" in position ? position.anchor : null;
  const x = "x" in position ? position.x : 0, y = "y" in position ? position.y : 0;
  let current = actions;
  for (const label of path) current = current.find(a => a.label === label)?.children ?? actions;

  const sections: { group: string; rows: MenuAction[] }[] = [];
  for (const action of current) {
    const group = action.group ?? "";
    if (sections.at(-1)?.group !== group) sections.push({ group, rows: [] });
    sections[sections.length - 1].rows.push(action);
  }

  function exit(restore: boolean) {
    const target = anchor ?? origin.current;
    if (restore && target?.isConnected) target.focus({ preventScroll: true });
    dismiss();
  }
  function back() {
    focusLabel.current = path.at(-1) ?? null;
    setPath(path.slice(0, -1));
  }
  useLayoutEffect(() => {
    if (!origin.current && document.activeElement instanceof HTMLElement) origin.current = document.activeElement;
    const surface = menu.current;
    if (!surface) return;
    function place() {
      if (!surface) return;
      const visual = window.visualViewport;
      const vx = visual?.offsetLeft ?? 0, vy = visual?.offsetTop ?? 0;
      const vw = visual?.width ?? document.documentElement.clientWidth;
      const vh = visual?.height ?? document.documentElement.clientHeight;
      surface.style.width = Math.min(WIDTH, Math.max(1, vw - GAP * 2)) + "px";
      surface.style.maxHeight = Math.min(MAX_HEIGHT, Math.max(1, vh - GAP * 2)) + "px";
      const { width, height } = surface.getBoundingClientRect();
      const bounds = anchor?.getBoundingClientRect();
      const left = bounds?.left ?? (x + width + GAP <= vx + vw ? x + 1 : x - width);
      const below = bounds ? bounds.bottom + 4 : y + 1;
      const top = below + height + GAP <= vy + vh ? below : (bounds?.top ?? y) - height - (bounds ? 4 : 0);
      surface.style.left = Math.max(vx + GAP, Math.min(left, vx + vw - width - GAP)) + "px";
      surface.style.top = Math.max(vy + GAP, Math.min(top, vy + vh - height - GAP)) + "px";
      surface.style.visibility = "visible";
    }
    surface.scrollTop = 0;
    place();
    const rows = Array.from(surface.querySelectorAll<HTMLButtonElement>(ROW_SELECTOR));
    const initialFocus = rows.find(row => row.getAttribute("aria-label") === focusLabel.current) ??
      rows.find(row => !row.hasAttribute("data-menu-back")) ?? rows[0] ?? surface;
    initialFocus.focus({ preventScroll: true });
    focusLabel.current = null;
    const visual = window.visualViewport;
    window.addEventListener("resize", place);
    visual?.addEventListener("resize", place);
    visual?.addEventListener("scroll", place);
    const observer = new ResizeObserver(place);
    if (anchor) observer.observe(anchor);
    return () => {
      window.removeEventListener("resize", place);
      visual?.removeEventListener("resize", place);
      visual?.removeEventListener("scroll", place);
      observer.disconnect();
    };
  }, [x, y, anchor, path, current.length, kind]);

  useLayoutEffect(() => {
    function outside(e: PointerEvent) {
      const target = e.target as Node | null;
      if (!target || menu.current?.contains(target) || anchor?.contains(target)) return;
      dismiss();
    }
    window.addEventListener("pointerdown", outside, true);
    return () => window.removeEventListener("pointerdown", outside, true);
  }, [anchor, dismiss]);

  function keydown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "Tab") { exit(true); return }
    if (e.key === "Escape" || (e.key === "ArrowLeft" && path.length)) {
      e.preventDefault();
      e.stopPropagation();
      if (path.length) back();
      else exit(true);
      return;
    }
    const active = document.activeElement as HTMLButtonElement;
    if (e.key === "ArrowRight" && active?.getAttribute("aria-haspopup") === "menu") {
      e.preventDefault();
      active.click();
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    const rows = Array.from(menu.current?.querySelectorAll<HTMLButtonElement>(ROW_SELECTOR) ?? []);
    if (!rows.length) return;
    e.preventDefault();
    const i = rows.indexOf(active);
    const next = e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 :
      i < 0 ? (e.key === "ArrowDown" ? 0 : rows.length - 1) :
      (i + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
    rows[next].focus({ preventScroll: true });
    rows[next].scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  // Editor menus start focusable; the layout effect positions them before paint.
  return createPortal(
    <div className="obscure-context-menu" role="menu" aria-label={[title, ...path].join(" · ")}
      style={kind === "editor" ? { visibility: "visible" } : undefined}
      data-context-menu data-menu-kind={kind} data-menu-depth={path.length}
      ref={menu} tabIndex={-1} onKeyDown={keydown}>
      {path.length > 0 && (
        <>
          <button className="context-menu-row context-menu-back" type="button" role="menuitem"
            aria-label="Voltar" title="Voltar ao menu anterior (←)" data-menu-row data-menu-back tabIndex={-1}
            onClick={back}>
            <span className="context-menu-icon"><ArrowLeft size={14} aria-hidden="true" /></span>
            <span className="context-menu-label">Voltar</span>
            <span className="context-menu-current" aria-hidden="true">{path.at(-1)}</span>
          </button>
          <div className="context-menu-divider" role="separator" />
        </>
      )}
      {sections.map(({group,rows},i)=>(
        <div role="group" key={i} aria-label={group || undefined}>
          {i > 0 && <div className="context-menu-divider" role="separator" />}
          {rows.map(a=>{
            const Icon = a.icon ?? iconFor(a.label);
            return (
              <button key={a.label} type="button" data-menu-row
                className={a.danger ? "context-menu-row is-destructive" : "context-menu-row"}
                title={a.title || a.label} aria-label={a.label}
                role={a.checked === undefined ? "menuitem" : "menuitemcheckbox"} aria-checked={a.checked}
                aria-haspopup={a.children ? "menu" : undefined} disabled={a.disabled} tabIndex={-1}
                onClick={()=>{
                  if (a.children) setPath([...path, a.label]);
                  else { exit(true); a.run(); }
                }}>
                <span className={"context-menu-icon" + (a.checked ? " is-checked" : "")}>
                  {a.checked === undefined ? <Icon size={14} aria-hidden="true" /> :
                    a.checked && <Check size={14} strokeWidth={2.8} aria-hidden="true" />}
                </span>
                <span className="context-menu-label">{a.label}</span>
                {a.children && <ChevronRight className="context-menu-chevron" size={14} aria-hidden="true" />}
                {a.key && <kbd aria-hidden="true">{a.key}</kbd>}
              </button>
            );
          })}
        </div>
      ))}
    </div>, document.body
  );
}

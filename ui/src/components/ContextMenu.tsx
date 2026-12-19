import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { createPortal } from "react-dom";
import {
  Check, ChevronRight, Columns2, Copy, FilePlus2, FileText,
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

const GAP = 6, FLYOUT_GAP = 3;
const OPEN_DELAY = 135, TRAVERSE_GRACE = 280;
type Branch = { index: number; label: string; trigger: HTMLButtonElement };
type FocusRequest = { depth: number; trigger?: HTMLButtonElement };
const identity = (label: string) => label;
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

export function ContextMenu({ title, position, actions, dismiss, kind, translateLabels = identity }: {
  title: string;
  translateLabels?: (label:string)=>string;
  position: ContextPosition;
  actions: readonly MenuAction[];
  dismiss: () => void;
  kind: "top" | "tree" | "overflow" | "terminal" | "editor" | "editor-group" | "editor-run";
}) {
  const id = useId();
  const surfaces = useRef(new Map<number, HTMLDivElement>());
  const origin = useRef<HTMLElement | null>(null);
  const focusRequest = useRef<FocusRequest | null>({ depth: 0 });
  const dismissRef = useRef(dismiss);
  dismissRef.current = dismiss;
  const openTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [path, setPath] = useState<Branch[]>([]);
  const pathRef = useRef(path);
  pathRef.current = path;
  const anchor = "anchor" in position ? position.anchor : null;
  const x = "x" in position ? position.x : 0, y = "y" in position ? position.y : 0;

  const levels: { actions: readonly MenuAction[]; label: string; key: string; branch?: Branch }[] = [
    { actions, label: title, key: "root" },
  ];
  for (const branch of path) {
    const parent = levels.at(-1)!;
    const item = parent.actions[branch.index];
    if (!item?.children || item.disabled || item.label !== branch.label) break;
    levels.push({ actions: item.children, label: parent.label + " · " + translateLabels(item.label),
      key: parent.key + ":" + branch.index + ":" + branch.label, branch });
  }

  function clearOpen() {
    clearTimeout(openTimer.current);
    openTimer.current = undefined;
  }
  function clearTimers() {
    clearOpen();
    clearTimeout(closeTimer.current);
    closeTimer.current = undefined;
  }
  function updatePath(next: Branch[]) {
    pathRef.current = next;
    setPath(next);
  }
  function focusLevel(depth: number, trigger?: HTMLButtonElement) {
    const target = trigger?.isConnected ? trigger :
      surfaces.current.get(depth)?.querySelector<HTMLButtonElement>(ROW_SELECTOR) ?? surfaces.current.get(depth);
    if (!target) return false;
    target.focus({ preventScroll: true });
    return true;
  }
  function exit(restore: boolean) {
    clearTimers();
    if (restore) {
      const target = anchor ?? origin.current;
      if (target?.isConnected) target.focus({ preventScroll: true });
    }
    dismissRef.current();
  }
  function closeAfter(depth: number, restore?: HTMLButtonElement) {
    const previous = pathRef.current;
    if (previous.length <= depth) return;
    let target = restore;
    if (!target && [...surfaces.current].some(([level, surface]) =>
      level > depth && surface.contains(document.activeElement))) {
      target = previous[depth]?.trigger;
    }
    if (target && !focusLevel(depth, target)) focusRequest.current = { depth, trigger: target };
    updatePath(previous.slice(0, depth));
  }
  function openChild(depth: number, index: number, item: MenuAction, trigger: HTMLButtonElement, focus: boolean) {
    clearTimers();
    if (!item.children?.length || item.disabled || !trigger.isConnected) return;
    const previous = pathRef.current;
    if (previous[depth]?.trigger === trigger) {
      if (focus && !focusLevel(depth + 1)) focusRequest.current = { depth: depth + 1 };
      return;
    }
    if (focus) focusRequest.current = { depth: depth + 1 };
    else if ([...surfaces.current].some(([level, panel]) => level > depth && panel.contains(document.activeElement)))
      focusLevel(depth, trigger);
    updatePath([...previous.slice(0, depth), { index, label: item.label, trigger }]);
  }

  function pointerRow(event: PointerEvent<HTMLButtonElement>, depth: number, index: number, item: MenuAction) {
    if (event.pointerType !== "mouse") return;
    clearTimers();
    const trigger = event.currentTarget;
    const sameBranch = pathRef.current[depth]?.trigger === trigger;
    if (sameBranch) return;
    const switching = pathRef.current.length > depth;
    if (item.children?.length && !item.disabled) {
      openTimer.current = setTimeout(() => openChild(depth, index, item, trigger, false),
        switching ? TRAVERSE_GRACE : OPEN_DELAY);
    } else if (switching) {
      closeTimer.current = setTimeout(() => closeAfter(depth), TRAVERSE_GRACE);
    }
  }
  function pointerLeave(event: PointerEvent) {
    if (event.pointerType !== "mouse") return;
    const next = event.relatedTarget;
    if (next instanceof Node && (anchor?.contains(next) ||
      [...surfaces.current.values()].some(panel => panel.contains(next)))) return;
    clearTimers();
    // Keep the main context menu open. Just fold the branch if the pointer
    // leaves the whole cascade, allowing travel through the small physical gap.
    closeTimer.current = setTimeout(() => closeAfter(0), TRAVERSE_GRACE);
  }

  function placeMenus() {
    const visual = window.visualViewport;
    const vx = visual?.offsetLeft ?? 0, vy = visual?.offsetTop ?? 0;
    const layoutWidth = document.documentElement.clientWidth, layoutHeight = document.documentElement.clientHeight;
    const vw = Math.min(visual?.width ?? layoutWidth, layoutWidth);
    const vh = Math.min(visual?.height ?? layoutHeight, layoutHeight);
    const leftEdge = vx + GAP, rightEdge = vx + vw - GAP;
    const topEdge = vy + GAP, bottomEdge = vy + vh - GAP;
    for (let depth = 0; depth < levels.length; depth++) {
      const panel = surfaces.current.get(depth);
      if (!panel) continue;
      panel.style.setProperty("--menu-viewport-width", Math.max(1, vw - GAP * 2) + "px");
      panel.style.setProperty("--menu-viewport-height", Math.max(1, vh - GAP * 2) + "px");
      const { width, height } = panel.getBoundingClientRect();
      let left: number, top: number;
      if (depth === 0) {
        const bounds = anchor?.getBoundingClientRect();
        left = bounds?.left ?? (x + width + 1 <= rightEdge ? x + 1 : x - width);
        const below = bounds ? bounds.bottom + 4 : y + 1;
        top = below + height <= bottomEdge ? below : (bounds?.top ?? y) - height - (bounds ? 4 : 0);
      } else {
        const parent = surfaces.current.get(depth - 1);
        const trigger = levels[depth].branch?.trigger;
        if (!parent || !trigger) continue;
        const bounds = parent.getBoundingClientRect(), row = trigger.getBoundingClientRect();
        const right = bounds.right + FLYOUT_GAP, leftward = bounds.left - FLYOUT_GAP - width;
        const fitsRight = right + width <= rightEdge, fitsLeft = leftward >= leftEdge;
        const preferLeft = parent.dataset.menuSide === "left";
        const openedLeft = fitsLeft !== fitsRight ? fitsLeft
          : fitsLeft ? preferLeft
          : bounds.left - leftEdge > rightEdge - bounds.right;
        left = openedLeft ? leftward : right;
        top = row.top - 5; // Match the first row to its opener, except at screen edges.
        panel.dataset.menuSide = openedLeft ? "left" : "right";
      }
      panel.style.left = Math.max(leftEdge, Math.min(left, rightEdge - width)) + "px";
      panel.style.top = Math.max(topEdge, Math.min(top, bottomEdge - height)) + "px";
    }
  }

  useLayoutEffect(() => {
    if (!origin.current && document.activeElement instanceof HTMLElement) origin.current = document.activeElement;
    placeMenus();
    const request = focusRequest.current;
    if (request && focusLevel(request.depth, request.trigger)) focusRequest.current = null;
    const visual = window.visualViewport;
    const observer = new ResizeObserver(placeMenus);
    if (anchor) observer.observe(anchor);
    for (const panel of surfaces.current.values()) observer.observe(panel);
    window.addEventListener("resize", placeMenus);
    visual?.addEventListener("resize", placeMenus);
    visual?.addEventListener("scroll", placeMenus);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", placeMenus);
      visual?.removeEventListener("resize", placeMenus);
      visual?.removeEventListener("scroll", placeMenus);
    };
  }, [x, y, anchor, path, levels.map(level => JSON.stringify(level.actions.map(item => item.group ?? ""))).join("|")]);

  useLayoutEffect(() => {
    function outside(event: globalThis.PointerEvent) {
      const target = event.target;
      if (!(target instanceof Node) || anchor?.contains(target) ||
        [...surfaces.current.values()].some(surface => surface.contains(target))) return;
      exit(false);
    }
    window.addEventListener("pointerdown", outside, true);
    return () => window.removeEventListener("pointerdown", outside, true);
  }, [anchor]);
  useLayoutEffect(() => clearTimers, []);

  function panelScrolled(depth: number) {
    const parent = surfaces.current.get(depth);
    const opener = pathRef.current[depth]?.trigger;
    if (parent && opener) {
      const panel = parent.getBoundingClientRect(), row = opener.getBoundingClientRect();
      if (row.bottom <= panel.top || row.top >= panel.bottom) {
        clearTimers();
        closeAfter(depth);
        return;
      }
    }
    placeMenus();
  }

  function switchTop(direction: number) {
    const bar = kind === "top" ? anchor?.closest(".menus") : null;
    if (!bar) return false;
    const buttons = Array.from(bar.querySelectorAll<HTMLButtonElement>('button[aria-haspopup="menu"]:not(:disabled)'));
    if (!anchor || !buttons.length) return false;
    const index = buttons.indexOf(anchor as HTMLButtonElement);
    if (index < 0) return false;
    buttons[(index + direction + buttons.length) % buttons.length].click();
    return true;
  }
  function keydown(event: KeyboardEvent<HTMLDivElement>, depth: number) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Tab") { exit(true); return }
    if (event.key === "Escape") {
      event.preventDefault(); event.stopPropagation();
      clearTimers();
      const current = pathRef.current;
      if (current.length) closeAfter(current.length - 1, current.at(-1)?.trigger);
      else exit(true);
      return;
    }
    if (event.key === "ArrowLeft") {
      if (depth > 0) closeAfter(depth - 1, pathRef.current[depth - 1]?.trigger);
      else if (pathRef.current.length) closeAfter(0, pathRef.current[0]?.trigger);
      else if (!switchTop(-1)) return;
      clearTimers(); event.preventDefault(); event.stopPropagation();
      return;
    }
    const active = document.activeElement as HTMLButtonElement;
    if (event.key === "ArrowRight") {
      const index = Number(active?.dataset.menuIndex ?? -1);
      const item = levels[depth]?.actions[index];
      if (item?.children?.length && !item.disabled) openChild(depth, index, item, active, true);
      else if (depth !== 0 || !switchTop(1)) return;
      event.preventDefault(); event.stopPropagation();
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const rows = Array.from(surfaces.current.get(depth)?.querySelectorAll<HTMLButtonElement>(ROW_SELECTOR) ?? []);
    if (!rows.length) return;
    event.preventDefault();
    const i = rows.indexOf(active);
    const next = event.key === "Home" ? 0 : event.key === "End" ? rows.length - 1 :
      i < 0 ? (event.key === "ArrowDown" ? 0 : rows.length - 1) :
      (i + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
    const target = rows[next];
    clearTimers();
    if (pathRef.current[depth]?.trigger !== target) closeAfter(depth);
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  return createPortal(<>
    {levels.map(({ actions: rows, label, key }, depth) => {
      const groups: {group: string; rows: { item: MenuAction; index: number }[]}[] = [];
      for (const [index, item] of rows.entries()) {
        const group = item.group ?? "";
        if (groups.at(-1)?.group !== group) groups.push({ group, rows: [] });
        groups[groups.length - 1].rows.push({ item, index });
      }
      return <div className="obscure-context-menu" key={key} id={id + "-" + depth} role="menu" aria-label={label}
        data-context-menu data-menu-kind={kind} data-menu-depth={depth}
        style={{ zIndex: 100 + depth }}
        ref={node => { if (node) surfaces.current.set(depth, node); else surfaces.current.delete(depth); }}
        tabIndex={-1}
        onKeyDown={event => keydown(event, depth)}
        onScroll={() => panelScrolled(depth)}
        onPointerEnter={event => { if (event.pointerType === "mouse") clearTimers(); }}
        onPointerLeave={pointerLeave}>
        {groups.map(({group, rows}, sectionIndex) => (
          <div role="group" key={sectionIndex} aria-label={group ? translateLabels(group) : undefined}>
            {sectionIndex > 0 && <div className="context-menu-divider" role="separator" />}
            {rows.map(({item, index}) => {
              const Icon = item.icon ?? iconFor(item.label);
              const name = translateLabels(item.label);
              const hasKids = !!item.children?.length;
              const expanded = levels[depth + 1]?.branch?.index === index;
              return <button key={item.label + ":" + index} type="button" data-menu-row data-menu-index={index}
                className={item.danger ? "context-menu-row is-destructive" : "context-menu-row"}
                title={item.title ? translateLabels(item.title) : name} aria-label={name}
                role={item.checked === undefined ? "menuitem" : "menuitemcheckbox"} aria-checked={item.checked}
                aria-haspopup={hasKids ? "menu" : undefined}
                aria-expanded={hasKids ? expanded : undefined}
                aria-controls={expanded ? id + "-" + (depth + 1) : undefined}
                disabled={item.disabled} tabIndex={-1}
                onPointerEnter={event => pointerRow(event, depth, index, item)}
                onPointerLeave={event => { if (event.pointerType === "mouse") clearOpen(); }}
                onClick={event => {
                  if (hasKids) openChild(depth, index, item, event.currentTarget, true);
                  else if (item.run) { exit(true); item.run(); }
                }}>
                <span className={"context-menu-icon" + (item.checked ? " is-checked" : "")}>
                  {item.checked === undefined ? <Icon size={14} aria-hidden="true" /> :
                    item.checked && <Check size={14} strokeWidth={2.8} aria-hidden="true" />}
                </span>
                <span className="context-menu-label">{name}</span>
                {hasKids && <ChevronRight className="context-menu-chevron" size={14} aria-hidden="true" />}
                {item.key && <kbd aria-hidden="true">{item.key}</kbd>}
              </button>;
            })}
          </div>
        ))}
      </div>;
    })}
  </>, document.body);
}

import { useI18n } from "../i18n";
import { useId, useLayoutEffect, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

export type WorkbenchOption = {
  value: string;
  label: string;
  detail?: string;
  group?: string;
  disabled?: boolean;
};

type Props = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly WorkbenchOption[];
  icon: ReactNode;
  placeholder?: string;
  triggerLabel?: string;
  disabled?: boolean;
  className?: string;
};

const EDGE = 8;
const GAP = 4;

export function WorkbenchPicker({
  label, value, onChange, options, icon, placeholder, triggerLabel, disabled,
  className = "",
}: Props) {
  const { t } = useI18n();
  const nameId = useId();
  const menuId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const revealActive = useRef(true);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState("");
  const [layout, setLayout] = useState<CSSProperties>();
  const selected = options.find(option => option.value === value);
  const groups = new Map<string, WorkbenchOption[]>();
  for (const option of options) {
    const key = option.group ?? "";
    const group = groups.get(key);
    if (group) group.push(option);
    else groups.set(key, [option]);
  }
  const enabled = Array.from(groups.values()).flat().filter(option => !option.disabled);
  const optionId = (key: string) => menuId + "-option-" + options.findIndex(item => item.value === key);

  function openMenu(last = false) {
    if (disabled) return;
    revealActive.current = true;
    setActive((!selected?.disabled && selected?.value) || enabled.at(last ? -1 : 0)?.value || "");
    setOpen(true);
  }

  function close(focus = true) {
    setOpen(false);
    if (focus) trigger.current?.focus({ preventScroll: true });
  }

  function commit(option?: WorkbenchOption) {
    if (!option || option.disabled) return;
    onChange(option.value);
    close();
  }

  function move(key: string) {
    if (!enabled.length) return;
    revealActive.current = true;
    const found = enabled.findIndex(item => item.value === active);
    const index = key === "Home" ? 0 : key === "End" ? enabled.length - 1
      : found < 0 ? (key === "ArrowUp" ? enabled.length - 1 : 0)
      : Math.max(0, Math.min(enabled.length - 1, found + (key === "ArrowUp" ? -1 : 1)));
    setActive(enabled[index].value);
  }

  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Tab") {
      close();
      return;
    }
    if (event.key === "Escape") close();
    else if (event.key === " " || event.key === "Enter") commit(options.find(item => item.value === active));
    else if (["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) move(event.key);
    else if (event.key.length === 1 && !event.altKey && !event.ctrlKey && !event.metaKey) {
      const prefix = event.key.toLocaleLowerCase();
      const found = enabled.findIndex(item => item.value === active);
      const ordered = [...enabled.slice(found + 1), ...enabled.slice(0, found + 1)];
      const match = ordered.find(item => item.label.toLocaleLowerCase().startsWith(prefix));
      if (match) { revealActive.current = true; setActive(match.value); }
    } else return;
    event.preventDefault();
    event.stopPropagation();
  }

  useLayoutEffect(() => {
    if (!open || disabled) return;
    const place = () => {
      const anchor = trigger.current?.getBoundingClientRect();
      if (!anchor) return;
      const viewportWidth = document.documentElement.clientWidth;
      const viewportHeight = document.documentElement.clientHeight;
      const width = Math.min(viewportWidth - EDGE * 2, Math.max(198, anchor.width));
      const below = Math.max(0, viewportHeight - anchor.bottom - EDGE - GAP);
      const above = Math.max(0, anchor.top - EDGE - GAP);
      const needed = Math.min(236, 8 + options.length * 30 + Array.from(groups.keys()).filter(Boolean).length * 23);
      const flipped = below < needed && above > below;
      setLayout({
        width,
        maxHeight: Math.min(236, flipped ? above : below),
        left: Math.max(EDGE, Math.min(anchor.left, viewportWidth - width - EDGE)),
        ...(flipped ? { bottom: viewportHeight - anchor.top + GAP } : { top: anchor.bottom + GAP }),
      });
    };
    // Scrolling the options does not move the external trigger. Repositioning
    // there would measure and update React state on every wheel frame.
    const onAncestorScroll = (event: Event) => {
      if (event.target instanceof Node && popup.current?.contains(event.target)) return;
      place();
    };
    const outside = (event: PointerEvent) => {
      const target = event.target;
      if (target instanceof Node && !trigger.current?.contains(target) && !popup.current?.contains(target)) {
        const returnFocus = popup.current === document.activeElement;
        setOpen(false);
        if (returnFocus && target instanceof HTMLElement && !target.closest("button, input, select, textarea, a[href], [tabindex], [contenteditable=true]"))
          trigger.current?.focus({ preventScroll: true });
      }
    };
    place();
    popup.current?.focus({ preventScroll: true });
    window.addEventListener("resize", place);
    document.addEventListener("scroll", onAncestorScroll, true);
    document.addEventListener("pointerdown", outside, true);
    return () => {
      window.removeEventListener("resize", place);
      document.removeEventListener("scroll", onAncestorScroll, true);
      document.removeEventListener("pointerdown", outside, true);
    };
    // Options can refresh as terminal state changes; their number determines popup height.
  }, [open, disabled, options.length, groups.size]);

  useLayoutEffect(() => {
    if (!open || !active || !revealActive.current) return;
    const index = options.findIndex(item => item.value === active);
    const element = popup.current?.querySelector<HTMLElement>('[data-option-index="' + index + '"]');
    element?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [open, active]);

  return <>
    <button type="button" ref={trigger} className={"wb-picker " + className}
      disabled={disabled} aria-label={label} aria-describedby={nameId}
      aria-haspopup="listbox" aria-controls={open ? menuId : undefined}
      aria-expanded={open} data-selected-value={value}
      title={triggerLabel ?? selected?.label ?? label}
      onClick={() => open ? close() : openMenu()}
      onKeyDown={event => {
        if (!open && ["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
          openMenu(event.key === "ArrowUp" || event.key === "End");
          event.preventDefault();
          event.stopPropagation();
        }
      }}>
      {icon}
      <span id={nameId}>{triggerLabel || selected?.label || placeholder || t("Selecionar")}</span>
      <ChevronDown className="wb-picker-chevron" size={13} aria-hidden="true" />
    </button>
    {open && !disabled && createPortal(
      <div className="wb-picker-popup" id={menuId} aria-label={label}
        ref={popup} role="listbox" tabIndex={-1} style={layout}
        aria-activedescendant={active ? optionId(active) : undefined} onKeyDown={keys}>
        {[...groups].map(([group, items]) => <div key={group} role={group ? "group" : "presentation"}
          aria-label={group || undefined} className="wb-picker-group">
          {group && <div className="wb-picker-caption" aria-hidden="true">{group}</div>}
          {items.map(option => <div key={option.value} role="option"
            id={optionId(option.value)} data-option-index={options.indexOf(option)}
            aria-selected={value === option.value}
            aria-disabled={option.disabled || undefined}
            data-active={active === option.value || undefined}
            className="wb-picker-option"
            onPointerMove={event => {
              if (event.pointerType === "touch" || option.disabled || active === option.value) return;
              // A partly clipped row is already under the pointer. Scrolling
              // it into view here would shift the list away from that pointer.
              revealActive.current = false;
              setActive(option.value);
            }}
            onPointerDown={event => event.preventDefault()}
            onClick={() => commit(option)}>
            <span className="wb-picker-option-copy">{option.label}
              {option.detail && <small>{option.detail}</small>}
            </span>
            {value === option.value && <Check size={13} aria-hidden="true" />}
          </div>)}
        </div>)}
      </div>,
      document.body,
    )}
  </>;
}

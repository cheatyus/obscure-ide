import { useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import type { EditorView } from "@codemirror/view";
import { useI18n } from "../i18n";
import { minimapInk, minimapPalette, type Ink } from "./minimapInk";

const rows = 9;
const maxColumns = 144;

export function MinimapLens({ id, track, view, line, pinned, onStep, onClose }: {
  id: string;
  track: HTMLElement;
  view: EditorView;
  line: number;
  pinned: boolean;
  onStep: (step: number) => void;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const ref = useRef<HTMLElement>(null);
  const total = view.state.doc.lines;
  const center = Math.max(1, Math.min(line, total));
  const first = Math.max(1, Math.min(total - rows + 1, center - Math.floor(rows / 2)));
  const last = Math.min(total, first + rows - 1);

  useLayoutEffect(() => {
    const card = ref.current;
    if (!card) return;
    const align = () => {
      const map = track.getBoundingClientRect();
      const screen = window.visualViewport;
      const width = screen?.width || document.documentElement.clientWidth;
      const height = screen?.height || document.documentElement.clientHeight;
      const edge = 8;
      const actualWidth = Math.min(410, Math.max(170, map.left - edge * 2), width - edge * 2);
      card.style.width = actualWidth + "px";
      card.style.left = Math.max(edge, Math.min(map.left - actualWidth - edge, width - actualWidth - edge)) + "px";
      const logicalTop = Number(track.dataset.mapTop) || 0;
      const logicalHeight = Number(track.dataset.mapHeight) || track.clientHeight;
      const scale = track.clientHeight ? map.height / track.clientHeight : 1;
      const anchor = map.top + (logicalTop + (center - .5) / total * logicalHeight) * scale;
      const lower = Math.max(edge, map.top);
      const upper = Math.max(lower, Math.min(height - edge, map.bottom) - card.offsetHeight);
      card.style.top = Math.max(lower, Math.min(upper, anchor - card.offsetHeight / 2)) + "px";
    };
    align();
    window.addEventListener("resize", align);
    window.visualViewport?.addEventListener("resize", align);
    return () => {
      window.removeEventListener("resize", align);
      window.visualViewport?.removeEventListener("resize", align);
    };
  }, [center, last, pinned, total, track]);

  useLayoutEffect(() => {
    if (pinned) ref.current?.focus({ preventScroll: true });
  }, [pinned]);

  const colors = minimapPalette(track);
  const tint = minimapInk(view.state);
  return createPortal(
    <section ref={ref} id={id} className="obscure-minimap-lens" data-pinned={pinned || undefined}
      aria-label={t("Prévia ampliada do minimapa")} tabIndex={pinned ? -1 : undefined}
      data-first-line={first} data-last-line={last} data-current-line={center}
      onKeyDown={event => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          onClose();
        }
      }}>
      <header className="obscure-minimap-lens-head">
        <span>{t("Linhas {from}–{to} de {total}", { from: first, to: last, total })}</span>
        {pinned && <div className="obscure-minimap-lens-actions">
          <button type="button" aria-label={t("Linhas anteriores da prévia")} title={t("Linhas anteriores da prévia")}
            disabled={first === 1} onClick={() => onStep(-rows)}><ChevronUp size={14} /></button>
          <button type="button" aria-label={t("Próximas linhas da prévia")} title={t("Próximas linhas da prévia")}
            disabled={last === total} onClick={() => onStep(rows)}><ChevronDown size={14} /></button>
          <button type="button" aria-label={t("Fechar prévia do minimapa")} title={t("Fechar prévia do minimapa")}
            onClick={onClose}><X size={14} /></button>
        </div>}
      </header>
      <div className="obscure-minimap-lens-lines" style={{ tabSize: view.state.tabSize }}>
        {Array.from({ length: last - first + 1 }, (_, index) => {
          const number = first + index;
          const line = view.state.doc.line(number);
          const text = line.text.slice(0, maxColumns);
          const inks = tint(text, line.from);
          const runs: ReactNode[] = [];
          let start = 0, color: Ink = inks[0] || "text";
          for (let i = 1; i <= text.length; i++) {
            if (i < text.length && inks[i] === color) continue;
            runs.push(<span key={start} style={color === "text" ? undefined : { color: colors[color] }}>
              {text.slice(start, i)}
            </span>);
            start = i;
            color = inks[i];
          }
          return <div className="obscure-minimap-lens-line" key={number}
            data-line={number} aria-current={number === center ? "true" : undefined}>
            <span className="obscure-minimap-lens-number">{number}</span>
            <code>{runs}{line.length > maxColumns ? "…" : ""}</code>
          </div>;
        })}
      </div>
    </section>,
    document.body,
  );
}

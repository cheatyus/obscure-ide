import { minimapFlexBasis } from "./editor-minimap-lane";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { EditorView } from "@codemirror/view";
import { syntaxTree } from "@codemirror/language";
import { minimapInk, minimapPalette, type Ink } from "./minimapInk";
import { ZoomIn } from "lucide-react";
import { useI18n } from "../i18n";
import { MinimapLens } from "./MinimapLens";

type Invalidator = (bitmap: boolean) => void;
const subscribers = new WeakMap<EditorView, Invalidator>();
const sampleLimit = 680;
const columns = 112;
const mapMargin = 3;
const maxPixelsPerLine = 5;
const minimumHitSize = 22;
const boundaryInset = .08;

function projectLines(trackHeight: number, lineCount: number) {
  const top = Math.min(mapMargin, trackHeight / 2);
  const height = Math.max(0, Math.min(trackHeight - top * 2, lineCount * maxPixelsPerLine));
  return { top, height, lineCount, pitch: height / lineCount };
}

function scrollGeometry(view: EditorView) {
  const scroll = view.scrollDOM;
  // CodeMirror's BlockInfo heights and documentTop are both screen-space values,
  // including CSS transforms/zoom. scrollTop/clientHeight here are layout values.
  view.lineBlockAtHeight(0); // Flush pending measurements before reading scale and origin.
  const scale = view.scaleY || 1;
  const rect = scroll.getBoundingClientRect();
  return {
    top: rect.top + scroll.clientTop * scale - view.documentTop,
    // clientHeight is integral; cap it to the fractional physical clip at zoom.
    height: Math.min(scroll.clientHeight * scale, Math.max(0, rect.height - scroll.clientTop * scale)),
    scale,
    max: Math.max(0, scroll.scrollHeight - scroll.clientHeight),
  };
}

export const minimapUpdates = EditorView.updateListener.of(update => {
  const changedTree = update.state.doc.lines <= 1400 && syntaxTree(update.startState) !== syntaxTree(update.state);
  if (update.docChanged || update.geometryChanged || update.heightChanged || changedTree)
    subscribers.get(update.view)?.(update.docChanged || changedTree);
});

function paintCanvas(canvas: HTMLCanvasElement, track: HTMLElement, view: EditorView) {
  const width = track.clientWidth;
  const height = track.clientHeight;
  if (!width || !height) return;
  const scale = Math.min(2, devicePixelRatio || 1);
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) return;
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const doc = view.state.doc;
  const map = projectLines(height, doc.lines);
  const glyphs = map.pitch >= 3.35;
  track.dataset.mapRendering = glyphs ? "glyphs" : "marks";
  track.dataset.mapChromatic = "0";
  track.dataset.mapSamples = "0";
  if (!map.pitch || !doc.length) return;
  const palette = minimapPalette(track);
  ctx.fillStyle = palette.text;
  if (doc.lines === 1 && doc.length > 120_000) {
    ctx.fillRect(4, map.top + map.pitch / 4, width - 8, map.pitch / 2);
    return;
  }
  const margin = 5;
  const font = Math.min(4.65, map.pitch * .91);
  ctx.font = font + "px monospace";
  ctx.textBaseline = "middle";
  const glyphAdvance = Math.max(1, ctx.measureText("M").width);
  const advance = glyphs ? Math.max(1.35, Math.min(glyphAdvance, (width - margin * 2) / 61))
    : Math.max(.4, (width - margin * 2) / columns);
  const fit = Math.min(columns, Math.floor((width - margin * 2) / advance));
  const rows = Math.max(1, Math.min(sampleLimit, doc.lines, Math.floor(map.height)));
  const rowStep = map.height / rows;
  const stroke = Math.max(.24, Math.min(1.22, rowStep * .72));
  const tabWidth = view.state.tabSize;
  const ink = minimapInk(view.state);
  const seen = new Set<Ink>();
  let painted = 0;
  ctx.save();
  ctx.beginPath();
  ctx.rect(margin, map.top, width - margin * 2, map.height);
  ctx.clip();
  for (let index = 0; index < rows; index++) {
    const lo = Math.floor(index * doc.lines / rows);
    const hi = Math.floor((index + 1) * doc.lines / rows);
    // At most three lines per bucket, each clipped to a bounded prefix.
    let line = doc.line(lo + 1);
    if (!line.length && hi - lo > 1) line = doc.line(Math.min(doc.lines, lo + 2));
    if (!line.length && hi - lo > 2) line = doc.line(Math.min(doc.lines, hi));
    if (!line.length) continue;
    const text = line.text.slice(0, columns);
    const colors = ink(text, line.from);
    const y = map.top + index * rowStep;
    let column = 0, part = "", startColumn = 0, kind: Ink = "text";
    function flush() {
      if (!part) return;
      ctx!.fillStyle = palette[kind];
      if (kind !== "text") seen.add(kind);
      if (glyphs) {
        const x = margin + startColumn * advance;
        ctx!.fillText(part, x, y + rowStep / 2, Math.min(part.length * glyphAdvance, part.length * advance));
      } else {
        ctx!.fillRect(margin + startColumn * advance, y + rowStep * .13,
          Math.max(.65, part.length * advance), stroke);
      }
      part = "";
    }
    for (let i = 0; i < text.length && column < fit; i++) {
      const ch = text[i];
      if (ch === " " || ch === "\\t") {
        flush();
        column += ch === "\\t" ? tabWidth - column % tabWidth : 1;
        continue;
      }
      const next = colors[i];
      if (part && kind !== next) flush();
      if (!part) { startColumn = column; kind = next; }
      part += ch;
      column++;
    }
    flush();
    painted++;
  }
  ctx.restore();
  track.dataset.mapChromatic = String(seen.size);
  track.dataset.mapSamples = String(painted);
}

// The height map can round the last fraction of a rendered row differently
// from the WebView when zoomed. Check the estimated edge and its neighbour
// against the actual rendered line boxes; never walk the entire document.
function renderedLine(view: EditorView, number: number) {
  const doc = view.state.doc;
  if (number < 1 || number > doc.lines) return null;
  const line = doc.line(number);
  if (line.from < view.viewport.from || line.from > view.viewport.to) return null;
  for (const pos of [Math.min(line.from + 1, line.to), line.from, line.to]) {
    const { node, offset } = view.domAtPos(pos, 1);
    const element = node instanceof Element ? node : node.parentElement;
    const row = (element?.closest(".cm-line") ?? node.childNodes[offset]) as Element | undefined;
    if (!(row instanceof HTMLElement) || !row.classList.contains("cm-line")) continue;
    if (doc.lineAt(view.posAtDOM(row, 0)).number !== number) continue;
    return row.getBoundingClientRect();
  }
  return null;
}

function bounds(track: HTMLElement, view: EditorView) {
  const scroll = scrollGeometry(view);
  const doc = view.state.doc;
  const map = projectLines(track.clientHeight, doc.lines);
  const maxDocY = Math.max(0, view.contentHeight - view.documentPadding.top - view.documentPadding.bottom);
  const fromY = Math.min(maxDocY, Math.max(0, scroll.top + boundaryInset));
  const toY = Math.max(fromY, Math.min(maxDocY, scroll.top + scroll.height - boundaryInset));
  let first = doc.lineAt(view.lineBlockAtHeight(fromY).from).number;
  let last = doc.lineAt(view.lineBlockAtHeight(toY).to).number;
  if (first < last) {
    const clipTop = view.documentTop + scroll.top + boundaryInset;
    const clipBottom = view.documentTop + scroll.top + scroll.height - boundaryInset;
    const firstRect = renderedLine(view, first);
    const lastRect = renderedLine(view, last);
    const previous = renderedLine(view, first - 1);
    const next = renderedLine(view, last + 1);
    if (firstRect && firstRect.bottom <= clipTop) first++;
    else if (previous && previous.bottom > clipTop && previous.top < clipBottom) first--;
    if (last >= first) {
      if (lastRect && lastRect.top >= clipBottom && last > first) last--;
      else if (next && next.top < clipBottom && next.bottom > clipTop) last++;
    } else last = first;
  }
  const top = map.top + (first - 1) * map.pitch;
  const thumbHeight = (last - first + 1) * map.pitch;
  // The visual range is exact even when only a few pixels high. Make the
  // pointer's grab area more forgiving without painting extra document lines.
  const hitHeight = Math.min(track.clientHeight, Math.max(minimumHitSize, thumbHeight));
  const hitTop = Math.max(0, Math.min(track.clientHeight - hitHeight, top + (thumbHeight - hitHeight) / 2));
  const value = scroll.max ? Math.max(0, Math.min(100, Math.round(100 * view.scrollDOM.scrollTop / scroll.max))) : 0;
  return { map, scroll, first, last, top, thumbHeight, hitTop, hitBottom: hitTop + hitHeight, value };
}

function pointerY(event: PointerEvent<HTMLDivElement>) {
  const rail = event.currentTarget;
  const rect = rail.getBoundingClientRect();
  const scale = rail.offsetHeight ? rect.height / rail.offsetHeight : 1;
  return (event.clientY - rect.top) / (scale || 1);
}

export function EditorMinimap({ view }: { view: EditorView | null }) {
  const track = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const thumb = useRef<HTMLDivElement>(null);
  const drag = useRef<{ pointer: number; offset: number } | null>(null);
  const scrollId = useId();
  const lensId = scrollId + "-lens";
  const toggle = useRef<HTMLButtonElement>(null);
  const hoverTimer = useRef(0);
  const hoverFrame = useRef(0);
  const hoverLine = useRef(0);
  const lastPeek = useRef<{ line: number; time: number } | null>(null);
  const [lens, setLens] = useState<{line:number; mode:"hover"|"keyboard"|"pinned"} | null>(null);
  const snapshot = useRef(lens);
  snapshot.current = lens;
  const { t } = useI18n();

  useEffect(() => {
    const rail = track.current;
    const image = canvas.current;
    const marker = thumb.current;
    if (!view || !rail || !image || !marker) return;
    if (!view.scrollDOM.id) view.scrollDOM.id = scrollId + "-editor-scroll";
    rail.setAttribute("aria-controls", view.scrollDOM.id);
    let frame = 0, paintTimer = 0;
    function move() {
      if (!rail || !marker || !view) return;
      const size = bounds(rail, view);
      marker.style.height = size.thumbHeight + "px";
      marker.style.transform = "translateY(" + size.top + "px)";
      marker.hidden = !view.state.doc.length || !size.map.pitch || !size.scroll.height;
      rail.dataset.firstLine = String(size.first);
      rail.dataset.lastLine = String(size.last);
      rail.dataset.mapTop = String(size.map.top);
      rail.dataset.mapHeight = String(size.map.height);
      rail.dataset.mapLines = String(size.map.lineCount);
      rail.setAttribute("aria-valuenow", String(size.value));
      rail.setAttribute("aria-valuetext", t("Linhas {from}–{to} de {total}", {
        from: size.first, to: size.last, total: size.map.lineCount,
      }));
      rail.setAttribute("aria-disabled", String(size.scroll.max <= 0));
      const current = snapshot.current;
      if (current && (!rail.clientWidth || !rail.clientHeight)) setLens(null);
      else if (current?.mode === "keyboard") {
        const middle = Math.floor((size.first + size.last) / 2);
        if (middle !== current.line) setLens({ ...current, line: middle });
      }
    }
    function schedule(bitmap: boolean) {
      if (!rail || !view || !image) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(move);
      if (bitmap && !paintTimer) {
        paintTimer = window.setTimeout(() => {
          paintTimer = 0;
          paintCanvas(image, rail, view);
          if (snapshot.current) setLens(current => current && { ...current });
        }, view.state.doc.lines > 3000 ? 150 : 46);
      }
    }
    function scroll() { schedule(false); }
    const geometry = new ResizeObserver(() => schedule(true));
    const theme = new MutationObserver(() => schedule(true));
    geometry.observe(rail);
    geometry.observe(view.scrollDOM);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-contrast", "class", "style"] });
    view.scrollDOM.addEventListener("scroll", scroll, { passive: true });
    subscribers.set(view, schedule);
    schedule(true);
    return () => {
      subscribers.delete(view);
      geometry.disconnect();
      theme.disconnect();
      view.scrollDOM.removeEventListener("scroll", scroll);
      if (view.scrollDOM.id === scrollId + "-editor-scroll") view.scrollDOM.removeAttribute("id");
      cancelAnimationFrame(frame);
      window.clearTimeout(paintTimer);
      drag.current = null;
      delete rail.dataset.dragging;
    };
  }, [scrollId, view, t]);

  useEffect(() => {
    setLens(null);
    lastPeek.current = null;
    return () => {
      window.clearTimeout(hoverTimer.current);
      window.cancelAnimationFrame(hoverFrame.current);
      hoverTimer.current = 0;
      hoverFrame.current = 0;
    };
  }, [view]);

  function cancelHover() {
    window.clearTimeout(hoverTimer.current);
    window.cancelAnimationFrame(hoverFrame.current);
    hoverTimer.current = 0;
    hoverFrame.current = 0;
    hoverLine.current = 0;
    setLens(current => current?.mode === "hover" ? null : current);
  }

  function showKeyboard() {
    if (!view || !track.current || drag.current || snapshot.current?.mode === "pinned") return;
    const size = bounds(track.current, view);
    setLens({ line: Math.floor((size.first + size.last) / 2), mode: "keyboard" });
  }

  function togglePin() {
    if (!view || !track.current) return;
    if (snapshot.current?.mode === "pinned") {
      setLens(null);
      return;
    }
    const size = bounds(track.current, view);
    const recent = lastPeek.current;
    setLens({
      line: snapshot.current?.line ?? (recent && Date.now() - recent.time < 1600
        ? recent.line : Math.floor((size.first + size.last) / 2)),
      mode: "pinned",
    });
  }

  function peek(event: PointerEvent<HTMLDivElement>) {
    if (!view || event.pointerType === "touch" || snapshot.current?.mode === "pinned") return;
    const position = pointerY(event);
    const map = projectLines(event.currentTarget.clientHeight, view.state.doc.lines);
    if (!map.pitch || position < map.top - 2 || position > map.top + map.height + 2) {
      cancelHover();
      return;
    }
    hoverLine.current = Math.max(1, Math.min(map.lineCount, Math.floor((position - map.top) / map.pitch) + 1));
    const show = () => {
      const line = hoverLine.current;
      if (!line || drag.current) return;
      lastPeek.current = { line, time: Date.now() };
      setLens(current => current?.mode === "pinned" || (current?.mode === "hover" && current.line === line)
        ? current : { line, mode: "hover" });
    };
    if (snapshot.current?.mode === "hover") {
      if (!hoverFrame.current) hoverFrame.current = window.requestAnimationFrame(() => {
        hoverFrame.current = 0; show();
      });
    } else if (!hoverTimer.current) hoverTimer.current = window.setTimeout(() => {
      hoverTimer.current = 0; show();
    }, 165);
  }

  function seek(rail: HTMLElement, y: number, center = false) {
    if (!view) return;
    const map = projectLines(rail.clientHeight, view.state.doc.lines);
    const scroll = scrollGeometry(view);
    if (!map.pitch || !scroll.max) return;
    const logical = Math.max(0, Math.min(map.lineCount - .0001, (y - map.top) / map.pitch));
    const index = Math.floor(logical);
    const line = view.state.doc.line(index + 1);
    const block = view.lineBlockAt(line.from);
    const at = block.top + (logical - index) * block.height;
    const target = view.scrollDOM.scrollTop + (at - scroll.top - (center ? scroll.height / 2 : 0)) / scroll.scale;
    view.scrollDOM.scrollTop = Math.max(0, Math.min(scroll.max, target));
  }
  function down(event: PointerEvent<HTMLDivElement>) {
    if (!view || event.button !== 0 || !event.isPrimary) return;
    const rail = event.currentTarget;
    cancelHover();
    let size = bounds(rail, view);
    if (!size.scroll.max || !size.map.pitch) return;
    const y = pointerY(event);
    const grabbed = y >= size.hitTop && y <= size.hitBottom;
    if (!grabbed) {
      seek(rail, y, true);
      size = bounds(rail, view);
    }
    drag.current = { pointer: event.pointerId, offset: y - size.top };
    setLens(current => current?.mode === "pinned" ? current : null);
    rail.setPointerCapture(event.pointerId);
    rail.dataset.dragging = "true";
    rail.focus({ preventScroll: true });
    event.preventDefault();
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointer === event.pointerId) seek(event.currentTarget, pointerY(event) - drag.current.offset);
    else if (!drag.current) peek(event);
  }
  function end(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointer !== event.pointerId) return;
    drag.current = null;
    delete event.currentTarget.dataset.dragging;
  }
  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (!view || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Enter" || event.key === " " || (event.key === "Escape" && snapshot.current)) {
      if (event.key === "Escape") setLens(null);
      else togglePin();
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    const scroll = view.scrollDOM;
    if (scroll.scrollHeight <= scroll.clientHeight) return;
    const step = Math.max(12, view.defaultLineHeight / (view.scaleY || 1)) * 3;
    if (event.key === "ArrowUp") scroll.scrollTop -= step;
    else if (event.key === "ArrowDown") scroll.scrollTop += step;
    else if (event.key === "PageUp") scroll.scrollTop -= scroll.clientHeight * .9;
    else if (event.key === "PageDown") scroll.scrollTop += scroll.clientHeight * .9;
    else if (event.key === "Home") scroll.scrollTop = 0;
    else if (event.key === "End") scroll.scrollTop = scroll.scrollHeight;
    else return;
    showKeyboard();
    event.preventDefault();
    event.stopPropagation();
  }

  return <div className="obscure-minimap-shell" style={{flexBasis:minimapFlexBasis}}>
    <button type="button" ref={toggle} className="obscure-minimap-lens-toggle" disabled={!view}
      aria-label={t("Lupa do minimapa")} title={t("Lupa do minimapa")}
      aria-pressed={lens?.mode === "pinned"} aria-controls={lens ? lensId : undefined} onClick={togglePin}>
      <ZoomIn size={12} aria-hidden="true" /> {t("Lupa")}
    </button>
    <div ref={track} className="obscure-minimap" role="scrollbar" tabIndex={0}
      aria-label={t("Minimapa do editor")} aria-orientation="vertical" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={0} aria-disabled="true"
      aria-description={t("Clique, arraste ou use as setas para navegar no arquivo")}
      onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
      onPointerLeave={cancelHover} onLostPointerCapture={end} onKeyDown={keys}
      onFocus={event => { if (event.currentTarget.matches(":focus-visible")) showKeyboard(); }}
      onBlur={() => setLens(current => current?.mode === "keyboard" ? null : current)}>
      <canvas ref={canvas} aria-hidden="true" />
      <div className="obscure-minimap-viewport" ref={thumb} aria-hidden="true" hidden />
    </div>
    {lens && view && track.current && <MinimapLens id={lensId} track={track.current}
      view={view} line={lens.line} pinned={lens.mode === "pinned"}
      onStep={step => setLens(current => current ? { ...current,
        line: Math.max(1, Math.min(view.state.doc.lines, current.line + step)),
      } : current)}
      onClose={() => {
        setLens(null);
        if (lens.mode === "pinned") toggle.current?.focus({ preventScroll: true });
      }} />}
  </div>;
}

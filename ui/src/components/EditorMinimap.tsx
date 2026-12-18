import { useEffect, useId, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { EditorView } from "@codemirror/view";

type Invalidator = (bitmap: boolean) => void;
const subscribers = new WeakMap<EditorView, Invalidator>();
const sampleLimit = 680;
const columns = 112;
const mapMargin = 3;
const maxPixelsPerLine = 1.75;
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
    height: scroll.clientHeight * scale,
    scale,
    max: Math.max(0, scroll.scrollHeight - scroll.clientHeight),
  };
}

export const minimapUpdates = EditorView.updateListener.of(update => {
  if (update.docChanged || update.geometryChanged || update.heightChanged)
    subscribers.get(update.view)?.(update.docChanged);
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
  ctx.fillStyle = getComputedStyle(track).color;
  const doc = view.state.doc;
  const map = projectLines(height, doc.lines);
  if (!map.pitch || !doc.length) return;
  if (doc.lines === 1 && doc.length > 120_000) {
    ctx.fillRect(4, map.top + map.pitch / 4, width - 8, map.pitch / 2);
    return;
  }
  const margin = 5;
  const xscale = Math.max(.4, (width - margin * 2) / columns);
  const rows = Math.max(1, Math.min(sampleLimit, doc.lines, Math.floor(map.height)));
  const rowStep = map.height / rows;
  const stroke = Math.max(.24, Math.min(1.12, rowStep * .65));
  const tabWidth = view.state.tabSize;
  for (let index = 0; index < rows; index++) {
    const lo = Math.floor(index * doc.lines / rows);
    const hi = Math.floor((index + 1) * doc.lines / rows);
    // At most three sampled lines per bucket; no copy or scan of the full file.
    let line = doc.line(lo + 1).text;
    if (!line && hi - lo > 1) line = doc.line(Math.min(doc.lines, lo + 2)).text;
    if (!line && hi - lo > 2) line = doc.line(Math.min(doc.lines, hi)).text;
    if (!line) continue;
    const text = line.length > columns ? line.slice(0, columns) : line;
    const y = map.top + (index + .12) * rowStep;
    let col = 0;
    let start = -1;
    for (const ch of text) {
      if (col >= columns) break;
      if (ch === " " || ch === "\t") {
        if (start >= 0) {
          ctx.fillRect(margin + start * xscale, y, Math.max(.75, (col - start) * xscale), stroke);
          start = -1;
        }
        col += ch === "\t" ? tabWidth - col % tabWidth : 1;
      } else {
        if (start < 0) start = col;
        col++;
      }
    }
    if (start >= 0) ctx.fillRect(margin + start * xscale, y, Math.max(.75, (col - start) * xscale), stroke);
  }
}

function bounds(track: HTMLElement, view: EditorView) {
  const scroll = scrollGeometry(view);
  const doc = view.state.doc;
  const map = projectLines(track.clientHeight, doc.lines);
  const maxDocY = Math.max(0, view.contentHeight - view.documentPadding.top - view.documentPadding.bottom);
  const fromY = Math.min(maxDocY, Math.max(0, scroll.top + boundaryInset));
  const toY = Math.max(fromY, Math.min(maxDocY, scroll.top + scroll.height - boundaryInset));
  const first = doc.lineAt(view.lineBlockAtHeight(fromY).from).number;
  const last = doc.lineAt(view.lineBlockAtHeight(toY).to).number;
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
      rail.setAttribute("aria-valuetext", "Linhas " + size.first + "–" + size.last + " de " + size.map.lineCount);
      rail.setAttribute("aria-disabled", String(size.scroll.max <= 0));
    }
    function schedule(bitmap: boolean) {
      if (!rail || !view || !image) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(move);
      if (bitmap && !paintTimer) {
        paintTimer = window.setTimeout(() => {
          paintTimer = 0;
          paintCanvas(image, rail, view);
        }, view.state.doc.lines > 3000 ? 120 : 28);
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
  }, [scrollId, view]);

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
    let size = bounds(rail, view);
    if (!size.scroll.max || !size.map.pitch) return;
    const y = pointerY(event);
    const grabbed = y >= size.hitTop && y <= size.hitBottom;
    if (!grabbed) {
      seek(rail, y, true);
      size = bounds(rail, view);
    }
    drag.current = { pointer: event.pointerId, offset: y - size.top };
    rail.setPointerCapture(event.pointerId);
    rail.dataset.dragging = "true";
    rail.focus({ preventScroll: true });
    event.preventDefault();
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointer !== event.pointerId) return;
    seek(event.currentTarget, pointerY(event) - drag.current.offset);
  }
  function end(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointer !== event.pointerId) return;
    drag.current = null;
    delete event.currentTarget.dataset.dragging;
  }
  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (!view || event.altKey || event.ctrlKey || event.metaKey) return;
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
    event.preventDefault();
    event.stopPropagation();
  }

  return <div ref={track} className="obscure-minimap" role="scrollbar" tabIndex={0}
    aria-label="Minimapa do editor" aria-orientation="vertical" aria-valuemin={0} aria-valuemax={100}
    aria-valuenow={0} aria-disabled="true"
    title="Clique, arraste ou use as setas para navegar no arquivo"
    onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
    onLostPointerCapture={end} onKeyDown={keys}>
    <canvas ref={canvas} aria-hidden="true" />
    <div className="obscure-minimap-viewport" ref={thumb} aria-hidden="true" hidden />
  </div>;
}

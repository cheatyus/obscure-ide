import { useI18n } from "../i18n";
import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useFrameValue } from "./useFrameValue";

export type LayoutResize = {
  value: number;
  min: number;
  max: number;
  preview: (value: number) => void;
  finish: (value?: number) => void;
};

export function LayoutDivider({
  label, direction, sign = 1, className, title, value, min, max, preview, finish,
}: LayoutResize & {
  label: string;
  title?: string;
  direction: "vertical" | "horizontal";
  sign?: 1 | -1;
  className: string;
}) {
  const { t } = useI18n();
  const active = useRef<{ id: number; start: number; value: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const resize = useFrameValue(preview);
  const clamp = (n: number) => Math.max(min, Math.min(max, Math.round(n)));
  const coordinate = (event: PointerEvent<HTMLDivElement>) => direction === "vertical" ? event.clientX : event.clientY;

  function begin(event: PointerEvent<HTMLDivElement>) {
    if (!event.isPrimary || event.button !== 0 || max <= min) return;
    active.current = { id: event.pointerId, start: coordinate(event), value };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.currentTarget.focus({ preventScroll: true });
    setDragging(true);
    event.preventDefault();
  }
  function next(event: PointerEvent<HTMLDivElement>, start: NonNullable<typeof active.current>) {
    return clamp(start.value + sign * (coordinate(event) - start.start));
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    const drag = active.current;
    if (drag?.id === event.pointerId) resize.queue(next(event, drag));
  }
  function end(event: PointerEvent<HTMLDivElement>) {
    const drag = active.current;
    if (drag?.id !== event.pointerId) return;
    active.current = null;
    resize.flush();
    setDragging(false);
    const amount = next(event, drag);
    finish(event.type === "pointerup" && amount !== drag.value ? amount : undefined);
  }
  function key(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && active.current) {
      active.current = null;
      resize.flush();
      setDragging(false);
      finish();
      event.preventDefault();
      return;
    }
    const [less, more] = direction === "vertical" ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
    const step = event.shiftKey ? 36 : 12;
    const amount = event.key === "Home" ? min : event.key === "End" ? max
      : event.key === less ? clamp(value - sign * step) : event.key === more ? clamp(value + sign * step) : null;
    if (amount === null) return;
    event.preventDefault();
    if (amount !== value) finish(amount);
  }
  return <div className={className} role="separator" tabIndex={0}
    aria-label={label} aria-orientation={direction}
    aria-valuemin={min} aria-valuemax={max} aria-valuenow={value}
    aria-valuetext={t("{count} pixels", { count: value })} title={title}
    data-dragging={dragging || undefined}
    onPointerDown={begin} onPointerMove={move} onPointerUp={end}
    onPointerCancel={end} onLostPointerCapture={end} onKeyDown={key} />;
}

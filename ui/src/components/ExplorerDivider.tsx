import { useFrameValue } from "./useFrameValue";
import { useI18n } from "../i18n";
import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react";

type Props = {
  width: number;
  setWidth: (width: number) => void;
  min?: number;
  max?: number;
};

export function ExplorerDivider({
  width,
  setWidth,
  min = 145,
  max = 540,
}: Props) {
  const { t: tr } = useI18n();
  const active = useRef<{ id: number; startX: number; startWidth: number } | null>(
    null,
  );
  const [dragging, setDragging] = useState(false);
  const ceiling = Math.max(min, max);
  const clamp = (value: number) =>
    Math.round(Math.min(ceiling, Math.max(min, value)));

  const size = useFrameValue(setWidth);

  function begin(e: PointerEvent<HTMLDivElement>) {
    if (!e.isPrimary || e.button !== 0) return;
    const divider = e.currentTarget;
    active.current = { id: e.pointerId, startX: e.clientX, startWidth: width };
    divider.setPointerCapture(e.pointerId);
    divider.focus({ preventScroll: true });
    setDragging(true);
    e.preventDefault();
  }

  function move(e: PointerEvent<HTMLDivElement>) {
    const drag = active.current;
    if (drag?.id !== e.pointerId) return;
    size.queue(clamp(drag.startWidth + e.clientX - drag.startX));
  }

  function end(e: PointerEvent<HTMLDivElement>) {
    if (active.current?.id !== e.pointerId) return;
    if (e.type === "pointerup") move(e);
    size.flush();
    active.current = null;
    setDragging(false);
  }

  function keyboard(e: KeyboardEvent<HTMLDivElement>) {
    let next = width;
    const step = e.shiftKey ? 36 : 12;
    if (e.key === "ArrowLeft") next -= step;
    else if (e.key === "ArrowRight") next += step;
    else if (e.key === "Home") next = min;
    else if (e.key === "End") next = ceiling;
    else return;
    e.preventDefault();
    setWidth(clamp(next));
  }

  return (
    <div
      className="explorer-divider"
      role="separator"
      aria-label={tr("Largura da barra lateral")}
      aria-orientation="vertical"
      aria-valuemin={min}
      aria-valuemax={ceiling}
      aria-valuenow={clamp(width)}
      aria-valuetext={tr("{count} pixels", {count:clamp(width)})}
      data-dragging={dragging || undefined}
      title={tr("Arraste para redimensionar a barra lateral")}
      tabIndex={0}
      onPointerDown={begin}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
      onKeyDown={keyboard}
    />
  );
}

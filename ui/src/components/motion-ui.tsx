import { useRef, type PointerEvent, type ReactNode } from "react";
import { m, useReducedMotion } from "motion/react";
import { cn } from "../lib/utils";
import "./motion-ui.css";

/**
 * Blur-fade entrance adapted from Magic UI: compositor-only opacity + Y slide,
 * skipping initial offset under prefers-reduced-motion.
 */
export function BlurFade({
  children,
  className,
  delay = 0,
  duration = 0.24,
  yOffset = 6,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
  duration?: number;
  yOffset?: number;
}) {
  const reduced = useReducedMotion();
  return (
    <m.div
      className={className}
      initial={reduced ? { opacity: 1 } : { opacity: 0, y: yOffset }}
      animate={{ opacity: 1, y: 0 }}
      transition={reduced ? { duration: 0 } : { duration, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </m.div>
  );
}

/**
 * Subtle luminous text sweep adapted from Motion Primitives TextShimmer.
 */
export function TextShimmer({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return <span className={cn("obs-text-shimmer", className)}>{children}</span>;
}

/**
 * Smooth pointer spotlight + edge proximity border illumination adapted from
 * React Bits (SpotlightCard + BorderGlow). Writes CSS custom properties on the
 * DOM element inside requestAnimationFrame to prevent React re-renders.
 */
export function SpotlightBorderSurface({
  children,
  className,
  asButton,
  active,
  disabled,
  onClick,
  title,
  "aria-label": ariaLabel,
}: {
  children: ReactNode;
  className?: string;
  asButton?: boolean;
  active?: boolean;
  disabled?: boolean;
  onClick?: () => void;
  title?: string;
  "aria-label"?: string;
}) {
  const rootRef = useRef<HTMLDivElement & HTMLButtonElement>(null);
  const rafRef = useRef(0);
  const pendingRef = useRef<{ x: number; y: number; angle: number; edge: number } | null>(null);
  const reduced = useReducedMotion();

  function commitPointer(data: { x: number; y: number; angle: number; edge: number }) {
    const el = rootRef.current;
    if (!el) return;
    el.style.setProperty("--spot-x", `${data.x.toFixed(1)}%`);
    el.style.setProperty("--spot-y", `${data.y.toFixed(1)}%`);
    el.style.setProperty("--cursor-angle", `${data.angle.toFixed(1)}deg`);
    el.style.setProperty("--edge-proximity", data.edge.toFixed(3));
  }

  function handlePointerMove(event: PointerEvent<HTMLElement>) {
    if (reduced) return;
    const el = event.currentTarget;
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    const cx = rect.width * 0.5;
    const cy = rect.height * 0.5;
    const dx = px - cx;
    const dy = py - cy;
    let deg = Math.atan2(dy, dx) * (180 / Math.PI) + 90;
    if (deg < 0) deg += 360;
    const kx = dx !== 0 ? cx / Math.abs(dx) : Infinity;
    const ky = dy !== 0 ? cy / Math.abs(dy) : Infinity;
    const edge = Math.min(1, Math.max(0, 1 / Math.min(kx, ky)));
    pendingRef.current = {
      x: Math.max(0, Math.min(100, (px / rect.width) * 100)),
      y: Math.max(0, Math.min(100, (py / rect.height) * 100)),
      angle: deg,
      edge,
    };
    if (!rafRef.current) {
      rafRef.current = requestAnimationFrame(() => {
        rafRef.current = 0;
        if (pendingRef.current) commitPointer(pendingRef.current);
      });
    }
  }

  function handlePointerLeave() {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = 0;
    }
    const el = rootRef.current;
    if (!el) return;
    el.style.setProperty("--edge-proximity", "0");
    el.style.setProperty("--spot-x", "50%");
    el.style.setProperty("--spot-y", "50%");
  }

  const sharedClass = cn("obs-spotlight-surface", active && "is-active", className);
  if (asButton) {
    return (
      <button
        ref={rootRef}
        type="button"
        className={sharedClass}
        disabled={disabled}
        title={title}
        aria-label={ariaLabel}
        onClick={onClick}
        onPointerMove={handlePointerMove}
        onPointerLeave={handlePointerLeave}
      >
        <span className="obs-spotlight-border" aria-hidden="true" />
        <span className="obs-spotlight-fill" aria-hidden="true" />
        {children}
      </button>
    );
  }
  return (
    <div
      ref={rootRef}
      className={sharedClass}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
    >
      <span className="obs-spotlight-border" aria-hidden="true" />
      <span className="obs-spotlight-fill" aria-hidden="true" />
      {children}
    </div>
  );
}

/**
 * Tabular-nums value display with subtle animated highlight pulse when changed.
 */
export function SlidingNumber({
  value,
  className,
}: {
  value: number | string;
  className?: string;
}) {
  return (
    <span className={cn("obs-sliding-number tabular-nums", className)}>
      {value}
    </span>
  );
}

/**
 * Grid-stacked stateful button preventing horizontal layout shift between labels.
 */
export function StatefulButton({
  busy,
  idleLabel,
  busyLabel,
  className,
  disabled,
  onClick,
  title,
  "aria-label": ariaLabel,
}: {
  busy: boolean;
  idleLabel: ReactNode;
  busyLabel?: ReactNode;
  className?: string;
  disabled?: boolean;
  onClick?: () => void;
  title?: string;
  "aria-label"?: string;
}) {
  return (
    <button
      type="button"
      className={cn("obs-stateful-btn", className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      title={title}
      aria-label={ariaLabel}
      onClick={onClick}
    >
      <span className={cn("obs-stateful-layer", busy && "is-hidden")}>{idleLabel}</span>
      <span className={cn("obs-stateful-layer", !busy && "is-hidden")} aria-hidden={!busy}>
        {busyLabel ?? idleLabel}
      </span>
    </button>
  );
}

/**
 * Tactile two-state icon swap inspired by transitions.dev: keeps layout stable
 * inside a 1x1 CSS grid while cross-scaling between default and alternate glyphs.
 */
export function IconSwap({
  active,
  idleIcon,
  activeIcon,
  className,
}: {
  active: boolean;
  idleIcon: ReactNode;
  activeIcon: ReactNode;
  className?: string;
}) {
  return (
    <span className={cn("obs-icon-swap", className)} data-swapped={active ? "true" : undefined} aria-hidden="true">
      <span className="obs-icon-swap-layer obs-icon-idle">{idleIcon}</span>
      <span className="obs-icon-swap-layer obs-icon-active">{activeIcon}</span>
    </span>
  );
}

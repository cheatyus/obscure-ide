import { useEffect, useRef } from "react";

/** Collapse a pointer-event burst into one size update per paint. Deliberately
 * flush a final pending position when capture ends, even on a very fast drag. */
export function useFrameValue(apply: (value: number) => void) {
  const callback = useRef(apply);
  callback.current = apply;
  const frame = useRef<number | null>(null);
  const latest = useRef<number | null>(null);

  function emit() {
    frame.current = null;
    const value = latest.current;
    latest.current = null;
    if (value !== null) callback.current(value);
  }
  function queue(value: number) {
    latest.current = value;
    if (frame.current === null) frame.current = requestAnimationFrame(emit);
  }
  function flush() {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    emit();
  }
  useEffect(() => () => {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    latest.current = null;
  }, []);
  return { queue, flush };
}

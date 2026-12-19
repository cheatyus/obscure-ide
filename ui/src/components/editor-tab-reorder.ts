import "./editor-tab-reorder.css";

export type EditorTabInsertion = {
  /** Insertion slot in the rendered strip, before removing the source tab. */
  index: number;
  markerUid?: string;
  after?: boolean;
  unchanged?: boolean;
};

type StripHit = { strip: HTMLElement; left: number; right: number; rtl: boolean };

function hitStrip(group: HTMLElement, x: number, y: number): StripHit | null {
  const strip = group.querySelector<HTMLElement>(".tabs[role=tablist]");
  if (!strip || strip.closest("[data-editor-group]") !== group) return null;
  const rect = strip.getBoundingClientRect();
  if (!strip.clientWidth || !strip.clientHeight) return null;
  const scaleX = strip.offsetWidth ? rect.width / strip.offsetWidth : 1;
  const scaleY = strip.offsetHeight ? rect.height / strip.offsetHeight : 1;
  const left = rect.left + strip.clientLeft * scaleX;
  const top = rect.top + strip.clientTop * scaleY;
  const right = Math.min(rect.right, left + strip.clientWidth * scaleX);
  const bottom = Math.min(rect.bottom, top + strip.clientHeight * scaleY);
  // Ignore the scrollbar and the fixed trailing + / editor group buttons.
  if (x < left || x >= right || y < top || y >= bottom) return null;
  return { strip, left, right, rtl: getComputedStyle(strip).direction === "rtl" };
}

/** Choose a stable insertion slot by the visible strip and each tab midpoint. */
export function editorTabInsertion(group: HTMLElement, x: number, y: number, sourceUid: string): EditorTabInsertion | null {
  const hit = hitStrip(group, x, y);
  if (!hit) return null;
  const tabs = Array.from(hit.strip.children)
    .filter((node): node is HTMLElement => node instanceof HTMLElement && !!node.dataset.editorTab);
  const source = tabs.findIndex(tab => tab.dataset.editorTab === sourceUid);
  // Compare physical viewport coordinates. scrollLeft, CSS zoom and RTL are
  // already reflected in the tab rectangles, including partially hidden tabs.
  let index = tabs.length;
  for (let i = 0; i < tabs.length; i++) {
    if (i === source) continue;
    const box = tabs[i].getBoundingClientRect();
    const middle = (box.left + box.right) / 2;
    if (hit.rtl ? x > middle : x < middle) {
      index = i;
      break;
    }
  }
  if (source >= 0 && (index === source || index === source + 1)) return { index, unchanged: true };
  if (index < tabs.length) return { index, markerUid: tabs[index].dataset.editorTab };
  return { index, markerUid: tabs.at(-1)?.dataset.editorTab, after: true };
}

/** Edge velocity in scroll layout pixels. Call while the gesture is active. */
export function editorTabAutoScroll(group: HTMLElement, x: number, y: number): { strip: HTMLElement; delta: number } | null {
  const hit = hitStrip(group, x, y);
  if (!hit) return null;
  const { strip, left, right, rtl } = hit;
  const overflow = strip.scrollWidth - strip.clientWidth;
  if (overflow <= 1) return null;
  const band = Math.min(36, (right - left) / 3);
  const fromLeft = x - left;
  const fromRight = right - x;
  const direction = fromLeft < band ? -1 : fromRight < band ? 1 : 0;
  if (!direction) return null;
  const move = 2 + 15 * (1 - (direction < 0 ? fromLeft : fromRight) / band);
  const target = Math.max(rtl ? -overflow : 0, Math.min(rtl ? 0 : overflow, strip.scrollLeft + direction * move));
  const delta = target - strip.scrollLeft;
  return Math.abs(delta) >= .5 ? { strip, delta } : null;
}

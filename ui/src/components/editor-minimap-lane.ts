import { useLayoutEffect, useState, type RefObject } from "react";
import type { GridNode, GroupId } from "../editor-layout-tree";

export type HorizontalPanelPosition = "top" | "bottom";
type EditorEdge = { group: GroupId; width: number; treePath: string };

// Match editor-navigation.css's container query. The CSS basis below is also
// applied to the real lane, so the drop preview and canvas use one scale.
const hideMinimapAt = 340;
const minLane = 72, maxLane = 126, laneRatio = .1175;
export const minimapFlexBasis = `clamp(${minLane}px, ${laneRatio * 100}cqi, ${maxLane}px)`;

export function projectedMinimapLane(width: number): number {
  return width <= hideMinimapAt ? 0 : Math.min(maxLane, Math.max(minLane, width * laneRatio));
}

/** At the panel's touching edge, use the outer-right group, never a focused
 * interior group. Column branches fill CSS fr tracks with one border on the
 * trailing cell; vertical branches select only the row adjoining the panel. */
export function panelAdjacentEditor(node: GridNode, edge: HorizontalPanelPosition, width: number, parentPath = ""): EditorEdge {
  const treePath = parentPath + "/" + node.id;
  if (node.kind === "group") return {group:node.id, width, treePath};
  const columns = node.axis === "columns";
  const at = columns || edge === "bottom" ? node.children.length - 1 : 0;
  const sum = columns ? node.sizes.reduce((a, b) => a + b, 0) : 1;
  const size = columns ? Math.max(0, width * node.sizes[at] / sum - 1) : width;
  return panelAdjacentEditor(node.children[at], edge, size, treePath);
}

/** Measure the live canvas lane, including its divider. The parent is observed
 * for container queries, and observing the lane catches display:none toggles.
 * Ignore interior minimaps (e.g. a Markdown reading pane to their right). */
export function useEditorMinimapLane(
  editor: RefObject<HTMLDivElement | null>, group: GroupId, identity: string | undefined,
) {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const host = editor.current;
    const owner = host && group && Array.from(host.querySelectorAll<HTMLElement>("[data-editor-group]"))
      .find(node => node.dataset.editorGroup === group);
    const lane = owner && owner.querySelector<HTMLElement>(".obscure-minimap-shell");
    if (!host || !owner || !lane || !identity) { setWidth(0); return; }

    const measure = () => {
      const slot = host.getBoundingClientRect(), map = lane.getBoundingClientRect();
      const inset = map.width > 0 && map.height > 0 && Math.abs(slot.right - map.right) <= 1
        ? slot.right - map.left : 0;
      setWidth(inset);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(host);
    observer.observe(owner);
    observer.observe(lane);
    measure();
    return () => observer.disconnect();
  }, [editor, group, identity]);
  return width;
}

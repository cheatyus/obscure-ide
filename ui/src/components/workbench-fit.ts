import { layoutLimits, type PanelPosition, type WorkbenchLayout } from "../workbench-layout";

type Dimensions = Pick<WorkbenchLayout, "primaryWidth" | "secondaryWidth" | "panelWidth" | "panelHeight">;
export type LayoutDimension = keyof Dimensions;
type Size = { value: number; min: number; max: number };

const rounded = (width: number) => Math.max(0, Math.floor(width));
function fit(value: number, limit: {min: number; max: number}, available: number): Size {
  const max = Math.min(limit.max, rounded(available));
  const min = Math.min(limit.min, max);
  return { min, max, value: Math.max(min, Math.min(max, value)) };
}

export function fitWorkbenchShell(layout: WorkbenchLayout, dimensions: Dimensions, {
  width, height, rail, primary, secondary, panel,
}: { width: number; height: number; rail: number; primary: boolean; secondary: boolean; panel: boolean }) {
  const remainingWidth = rounded(width - rail - 8 * (Number(primary) + Number(secondary)));
  const sidebarMinimum = (primary ? layoutLimits.primaryWidth.min : 0)
    + (secondary ? layoutLimits.secondaryWidth.min : 0);
  // Fit a real editor + panel, or temporarily dock below. Keep saved layout
  // unchanged so a later resize immediately restores the preferred side.
  const side = layout.panelPosition === "left" || layout.panelPosition === "right";
  const effectivePanel: PanelPosition = side && remainingWidth < sidebarMinimum + 320
    ? "bottom" : layout.panelPosition;
  const vertical = effectivePanel === "left" || effectivePanel === "right";
  const reserveSidePanel = panel && vertical ? 150 : 0;
  const editorMinimum = Math.min(260, Math.max(142, rounded(remainingWidth * .32)));
  const sideBudget = Math.max(0, remainingWidth - editorMinimum - reserveSidePanel);
  const primaryRatio = secondary ? (width < 620 ? .31 : .35) : (width < 620 ? .42 : .48);
  const primarySize = fit(dimensions.primaryWidth, layoutLimits.primaryWidth, primary
    ? Math.min(width * primaryRatio, sideBudget - (secondary ? layoutLimits.secondaryWidth.min : 0)) : 0);
  const secondarySize = fit(dimensions.secondaryWidth, layoutLimits.secondaryWidth, secondary
    ? Math.min(width * (width < 620 ? .24 : .33), sideBudget - primarySize.value) : 0);
  const editorColumnWidth = rounded(remainingWidth - primarySize.value - secondarySize.value);
  const panelSize = !vertical
    ? fit(dimensions.panelHeight, layoutLimits.panelHeight, height * .45)
    : fit(dimensions.panelWidth, layoutLimits.panelWidth, Math.min(editorColumnWidth * .56, editorColumnWidth - editorMinimum));
  return { primarySize, secondarySize, panelSize, panelPosition: effectivePanel };
}

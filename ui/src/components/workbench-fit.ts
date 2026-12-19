import { layoutLimits, panelFootprint, type PanelPosition, type WorkbenchLayout } from "../workbench-layout";

import type { HorizontalPanelPosition } from "./editor-minimap-lane";

type Dimensions = Pick<WorkbenchLayout, "primaryWidth" | "secondaryWidth" | "panelWidth" | "panelHeight">;
export type LayoutDimension = keyof Dimensions;
type Size = { value: number; min: number; max: number };

const rounded = (width: number) => Math.max(0, Math.floor(width));
function fit(value: number, limit: {min: number; max: number}, available: number): Size {
  const max = Math.min(limit.max, rounded(available));
  const min = Math.min(limit.min, max);
  return { min, max, value: Math.max(min, Math.min(max, value)) };
}

export type WorkbenchBounds = {
  width:number; height:number; rail:number; primary:boolean; secondary:boolean; panel:boolean; commandHeight?:number; chatWidth?:number;
};
export type PanelRect = {left:number;width:number;height:number;top?:number;bottom?:number};

export function fitWorkbenchShell(layout: WorkbenchLayout, dimensions: Dimensions, {
  width, height, rail, primary, secondary, panel, chatWidth = 0,
}: WorkbenchBounds) {
  const remainingWidth = rounded(width - rail - chatWidth - 8 * (Number(primary) + Number(secondary)));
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


/** Predicted panel geometry in body coordinates. It uses the same fitted
 * minima and preferred sizes as the renderer, without moving any views. */
export function previewWorkbenchPanel(layout:WorkbenchLayout, dimensions:Dimensions, bounds:WorkbenchBounds,
  horizontalRailHeight:number, editorInset?: (width:number, position:HorizontalPanelPosition)=>number):PanelRect {
  const fitted=fitWorkbenchShell(layout,dimensions,{...bounds,panel:true});
  const sidebarOnLeft=layout.primarySide==="left";
  const startRail=sidebarOnLeft?bounds.rail:0, endRail=sidebarOnLeft?0:bounds.rail;
  const primary=fitted.primarySize.value+(bounds.primary?8:0);
  const secondary=fitted.secondarySize.value+(bounds.secondary?8:0);
  const start=startRail+(sidebarOnLeft?primary:secondary);
  const end=endRail+(sidebarOnLeft?secondary:primary);
  const editorWidth=Math.max(0,bounds.width-start-end-(bounds.chatWidth ?? 0));
  const top=layout.activityPosition==="top"?horizontalRailHeight:0;
  const position=fitted.panelPosition;
  const commandHeight=bounds.commandHeight??0;
  if(position==="left"||position==="right")
    return {left:position==="left"?start:start+editorWidth-fitted.panelSize.value,
      width:fitted.panelSize.value,height:Math.max(0,bounds.height-commandHeight),top:top+commandHeight};
  const {left,right}=panelFootprint(layout.panelPosition,layout.panelAlignment);
  const x=left?startRail:start;
  const minimap=layout.panelAlignment==="center" ? editorInset?.(editorWidth,position) || 0 : 0;
  // Only a centered panel is contained in the editor stage. Wide alignments
  // use the outer workbench tracks and retain their full span below/above Chat.
  const chat=layout.panelAlignment==="center" ? bounds.chatWidth ?? 0 : 0;
  const width=Math.max(0,bounds.width-x-(right?endRail:end)-minimap-chat);
  return {left:x,width,height:fitted.panelSize.value,
    ...(position==="top"?{top:top+(layout.panelAlignment==="center"?commandHeight:0)}
      :{bottom:layout.activityPosition==="bottom"?horizontalRailHeight:0})};
}

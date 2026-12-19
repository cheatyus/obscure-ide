/** Persistent workbench desires, not the current measured geometry.
 * A hidden region retains its size. Window resizing fits the rendered shell
 * without writing those temporary dimensions to the active profile.
 */
export const primarySides = ["left", "right"] as const;
export const panelPositions = ["bottom", "top", "left", "right"] as const;
export const panelAlignments = ["center", "justify", "left", "right"] as const;
export const activityPositions = ["side", "top", "bottom", "hidden"] as const;
export const layoutPresets = ["default", "focus", "terminal"] as const;

export type PrimarySide = typeof primarySides[number];
export type PanelPosition = typeof panelPositions[number];
export type PanelAlignment = typeof panelAlignments[number];
export type ActivityPosition = typeof activityPositions[number];
export type LayoutPreset = typeof layoutPresets[number];

export const layoutLimits = {
  primaryWidth: {min:140, max:720},
  secondaryWidth: {min:120, max:640},
  panelWidth: {min:180, max:760},
  panelHeight: {min:106, max:480},
} as const;
export type LayoutDimension = keyof typeof layoutLimits;
export type WorkbenchLayout = Record<LayoutDimension, number> & {
  primarySide:PrimarySide;
  panelPosition:PanelPosition;
  panelAlignment:PanelAlignment;
  activityPosition:ActivityPosition;
  statusBarVisible:boolean;
};

export const defaultWorkbenchLayout: Readonly<WorkbenchLayout> = {
  primarySide:"left", panelPosition:"bottom", panelAlignment:"center", activityPosition:"side", statusBarVisible:true,
  primaryWidth:260, secondaryWidth:220, panelWidth:360, panelHeight:195,
};

type LayoutPatch = {
  primarySidebar:boolean;
  secondarySidebar:boolean;
  panel:boolean;
  layout:WorkbenchLayout;
};

const enumValue = <T extends string>(options: readonly T[], value:unknown, fallback:T):T =>
  typeof value === "string" && options.includes(value as T) ? value as T : fallback;

export function clampLayoutSize(key:LayoutDimension, value:unknown):number {
  const {min, max} = layoutLimits[key];
  return typeof value === "number" && Number.isFinite(value)
    ? Math.round(Math.max(min, Math.min(max,value))) : defaultWorkbenchLayout[key];
}

export function cleanWorkbenchLayout(value:unknown):WorkbenchLayout {
  const s = value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string,unknown> : {};
  return {
    primarySide:enumValue(primarySides,s.primarySide,defaultWorkbenchLayout.primarySide),
    panelPosition:enumValue(panelPositions,s.panelPosition,defaultWorkbenchLayout.panelPosition),
    panelAlignment:enumValue(panelAlignments,s.panelAlignment,defaultWorkbenchLayout.panelAlignment),
    activityPosition:enumValue(activityPositions,s.activityPosition,defaultWorkbenchLayout.activityPosition),
    statusBarVisible:typeof s.statusBarVisible === "boolean" ? s.statusBarVisible : defaultWorkbenchLayout.statusBarVisible,
    primaryWidth:clampLayoutSize("primaryWidth",s.primaryWidth),
    secondaryWidth:clampLayoutSize("secondaryWidth",s.secondaryWidth),
    panelWidth:clampLayoutSize("panelWidth",s.panelWidth),
    panelHeight:clampLayoutSize("panelHeight",s.panelHeight),
  };
}

/** Presets establish useful placements/visibility, retaining the user's preferred sizes. */
export function layoutPreset(id:LayoutPreset, current:WorkbenchLayout = defaultWorkbenchLayout):LayoutPatch {
  if (id === "focus") return {
    primarySidebar:false, secondarySidebar:false, panel:false,
    layout:{...current, activityPosition:"hidden", statusBarVisible:false},
  };
  return {
    primarySidebar:true, secondarySidebar:false, panel:id === "terminal",
    layout:{...current, primarySide:id === "default" ? "left" : current.primarySide,
      panelPosition:"bottom", panelAlignment:"center", activityPosition:"side", statusBarVisible:true},
  };
}

/** The explicit reset also restores resize defaults; it is not a profile reset. */
export const resetWorkbenchLayout = ():LayoutPatch => layoutPreset("default");


/** Code - OSS setPanelAlignment: choosing an alignment brings a vertical panel
 * back to the bottom. Position changes alone remember the horizontal alignment. */
export function choosePanelAlignment(layout:WorkbenchLayout, panelAlignment:PanelAlignment):
  Pick<WorkbenchLayout,"panelPosition"|"panelAlignment"> {
  const { panelPosition }=layout;
  return {panelAlignment,panelPosition:panelPosition==="left" || panelPosition==="right" ? "bottom" : panelPosition};
}

/** Which *physical* sides are above/below a horizontal panel, not covered by it. */
export function panelFootprint(position:PanelPosition, alignment:PanelAlignment) {
  const horizontal=position==="bottom" || position==="top";
  return {
    left:horizontal&&(alignment==="left" || alignment==="justify"),
    right:horizontal&&(alignment==="right" || alignment==="justify"),
  };
}

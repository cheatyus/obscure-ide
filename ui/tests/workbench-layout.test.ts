import assert from "node:assert/strict";
import {test} from "node:test";
import {
  choosePanelAlignment, cleanWorkbenchLayout, defaultWorkbenchLayout, layoutPreset, panelFootprint, resetWorkbenchLayout,
} from "../src/workbench-layout.ts";

test("old or invalid profile data normalizes only supported layout fields", () => {
  assert.deepEqual(cleanWorkbenchLayout(undefined), defaultWorkbenchLayout);
  assert.deepEqual(cleanWorkbenchLayout({
    primarySide:"right", panelPosition:"middle", activityPosition:null, statusBarVisible:0,
    primaryWidth:9999, secondaryWidth:111, panelWidth:277.7, panelHeight:Number.NaN,
    run:"never",
  }), {
    ...defaultWorkbenchLayout, primarySide:"right", primaryWidth:720, secondaryWidth:120, panelWidth:278,
  });
});

test("presets keep preferred sizes; explicit reset also restores default sizes", () => {
  const current = cleanWorkbenchLayout({
    primarySide:"right", panelPosition:"left", activityPosition:"top",
    statusBarVisible:false, panelHeight:288, primaryWidth:418, panelWidth:660,
  });
  const {layout:focus,...focusVisibility} = layoutPreset("focus",current);
  assert.deepEqual(focusVisibility,{primarySidebar:false,secondarySidebar:false,panel:false});
  assert.deepEqual(focus,{...current,activityPosition:"hidden"});
  const {layout:terminal,...terminalVisibility} = layoutPreset("terminal",focus);
  assert.deepEqual(terminalVisibility,{primarySidebar:true,secondarySidebar:false,panel:true});
  assert.deepEqual(terminal,{...current,panelPosition:"bottom",activityPosition:"side",statusBarVisible:true});
  assert.deepEqual(layoutPreset("default",current).layout,{...terminal,primarySide:"left"});
  assert.deepEqual(resetWorkbenchLayout(),{
    primarySidebar:true,secondarySidebar:false,panel:false,layout:defaultWorkbenchLayout,
  });
});

test("Code OSS alignment spans only the selected physical side for horizontal docks", () => {
  for (const position of ["top","bottom"] as const) {
    assert.deepEqual(panelFootprint(position,"center"),{left:false,right:false});
    assert.deepEqual(panelFootprint(position,"justify"),{left:true,right:true});
    assert.deepEqual(panelFootprint(position,"left"),{left:true,right:false});
    assert.deepEqual(panelFootprint(position,"right"),{left:false,right:true});
  }
  assert.deepEqual(panelFootprint("left","justify"),{left:false,right:false});
  assert.deepEqual(panelFootprint("right","justify"),{left:false,right:false});
  assert.deepEqual(choosePanelAlignment({...defaultWorkbenchLayout,panelPosition:"right"},"center"),
    {panelPosition:"bottom",panelAlignment:"center"});
  assert.deepEqual(choosePanelAlignment({...defaultWorkbenchLayout,panelPosition:"top"},"justify"),
    {panelPosition:"top",panelAlignment:"justify"});
});

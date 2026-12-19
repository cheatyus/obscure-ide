import { test } from "node:test";
import assert from "node:assert/strict";
import {
  resetToolLayout, cleanToolLayout, locateToolView, moveToolView, moveToolGroup,
  resizeToolSplit, toolViews, type ToolLayout,
} from "../src/tool-layout.ts";

function groupOf(layout:ToolLayout, view:typeof toolViews[number]) {
  const found=locateToolView(layout,view);
  assert.ok(found);
  return found.group;
}

test("center joins mixed tools, edges create nested splits, and group moves retain ordering",()=>{
  let layout=resetToolLayout();
  const explorer=groupOf(layout,"explorer").id;
  layout=moveToolView(layout,"terminal",{region:"primary",group:explorer,mode:"join",before:"extensions"});
  assert.deepEqual(groupOf(layout,"terminal").views,["explorer","terminal","extensions"]);
  layout=moveToolView(layout,"output",{region:"primary",group:explorer,mode:"right"});
  const output=groupOf(layout,"output").id;
  const outer=layout.regions.primary;
  assert.equal(outer?.kind,"split"); assert.equal(outer.axis,"columns");
  layout=moveToolView(layout,"debug",{region:"primary",group:output,mode:"bottom"});
  const tree=layout.regions.primary;
  assert.equal(tree?.kind,"split"); assert.equal(tree.second.kind,"split"); assert.equal(tree.second.axis,"rows");
  const resized=resizeToolSplit(layout,"primary",tree.second.id,.62);
  const root=resized.regions.primary;
  assert.equal(root?.kind,"split");assert.equal(root.second.kind,"split");assert.equal(root.second.ratio,.62);
  assert.deepEqual(cleanToolLayout(JSON.parse(JSON.stringify(resized))),resized);
  const merged=moveToolGroup(resized,explorer,{region:"panel",group:groupOf(resized,"ports").id,mode:"join"});
  assert.deepEqual(groupOf(merged,"terminal").views,["problems","ports","explorer","terminal","extensions"]);
  assert.equal(merged.regions.primary?.kind,"split");
  assert.deepEqual(toolViews.map(view=>Boolean(locateToolView(merged,view))),toolViews.map(()=>true));
});

test("reorder in place, prune an empty branch, and do not accept ambiguous or self drops",()=>{
  const layout=resetToolLayout();
  const panel=groupOf(layout,"ports").id;
  const beside=moveToolView(layout,"ports",{region:"panel",group:panel,mode:"left"});
  assert.equal(beside.regions.panel?.kind,"split");
  assert.equal(beside.regions.panel.first.kind,"group");
  assert.deepEqual(beside.regions.panel.first.views,["ports"]);
  assert.equal(moveToolGroup(layout,panel,{region:"panel",group:panel,mode:"left"}),layout);
  assert.equal(moveToolView(layout,"ports",{region:"panel",group:panel,mode:"join"}),layout);
  assert.equal(moveToolGroup(layout,panel,{region:"primary",mode:"join"}),layout);
  const next=moveToolView(layout,"ports",{region:"panel",group:panel,mode:"join",before:"problems"});
  assert.deepEqual(groupOf(next,"ports").views,["ports","problems","output","debug","terminal"]);
  const split=moveToolView(next,"ports",{region:"secondary",group:"tools-secondary",mode:"top"});
  assert.equal(split.regions.secondary?.kind,"split");
  const joined=moveToolView(split,"ports",{region:"panel",group:panel,mode:"join",before:"problems"});
  assert.equal(joined.regions.secondary?.kind,"group");
  assert.deepEqual(joined,next);
});

test("a corrupt profile recovers one copy of each built-in view and never persists paths or session fields",()=>{
  const malformed={version:1,regions:{
    primary:{kind:"split",id:"duplicate",axis:"columns",ratio:900,
      first:{kind:"group",id:"duplicate",views:["terminal","ports","terminal","C:/private"]},
      second:{kind:"group",id:"duplicate",views:["output","ports"],sessionSecret:"hidden"}},
    secondary:null, panel:{kind:"group",id:"duplicate",views:["debug"]},
  }};
  const clean=cleanToolLayout(malformed);
  assert.equal(clean.regions.primary?.kind,"split");
  assert.equal(clean.regions.primary.ratio,.85);
  assert.ok(!JSON.stringify(clean).includes("private"));
  assert.ok(!JSON.stringify(clean).includes("sessionSecret"));
  assert.deepEqual(cleanToolLayout(clean),clean);
  const flatten=(n:ToolLayout["regions"]["primary"]):string[]=> !n ? [] : n.kind==="group" ? n.views : [...flatten(n.first),...flatten(n.second)];
  assert.deepEqual(Object.values(clean.regions).flatMap(flatten).sort(),[...toolViews].sort());
});

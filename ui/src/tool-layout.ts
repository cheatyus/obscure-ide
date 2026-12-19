/** Serializable tool placement only. Editor documents and terminal sessions live elsewhere. */
export const toolRegions = ["primary", "secondary", "panel"] as const;
export const toolViews = ["explorer", "extensions", "outline", "timeline", "problems", "output", "debug", "terminal", "ports"] as const;
export type ToolRegion = typeof toolRegions[number];
export type ToolViewId = typeof toolViews[number];
export type ToolGroup = { kind:"group"; id:string; views:ToolViewId[] };
export type ToolSplit = { kind:"split"; id:string; axis:"rows"|"columns"; ratio:number; first:ToolNode; second:ToolNode };
export type ToolNode = ToolGroup | ToolSplit;
export type ToolLayout = { version:1; regions: Record<ToolRegion,ToolNode | null> };
export type ToolDropMode = "join"|"left"|"right"|"top"|"bottom";
export type ToolDropTarget = { region:ToolRegion; group?:string; mode:ToolDropMode; before?:ToolViewId };
const maxDepth = 8;
const validId = /^[a-z0-9-]{1,40}$/;
const isView = (value:unknown): value is ToolViewId => typeof value === "string" && (toolViews as readonly string[]).includes(value);
const validRatio = (value:unknown) => typeof value === "number" && Number.isFinite(value)
  ? Math.min(.85, Math.max(.15, Math.round(value * 10000) / 10000)) : .5;

const group = (id:string, views:ToolViewId[]):ToolGroup => ({kind:"group", id, views});
export const resetToolLayout = ():ToolLayout => ({
  version:1, regions:{
    primary:group("tools-primary",["explorer","extensions"]),
    secondary:group("tools-secondary",["outline","timeline"]),
    panel:group("tools-main",["problems","output","debug","terminal","ports"]),
  },
});
export const defaultToolLayout = resetToolLayout();

function record(value:unknown):Record<string, unknown> | null {
  return !!value && typeof value === "object" && !Array.isArray(value) ? value as Record<string,unknown> : null;
}
function newId(ids:Set<string>):string {
  let seq=1;
  while(ids.has("dock-"+seq)) seq++;
  const value="dock-"+seq;
  ids.add(value);
  return value;
}
function walk(node:ToolNode | null, visit:(item:ToolNode)=>void) {
  if (!node) return;
  visit(node);
  if(node.kind==="split") {walk(node.first,visit);walk(node.second,visit);}
}
function replace(node:ToolNode | null, id:string, change:(item:ToolNode)=>ToolNode | null):ToolNode|null {
  if(!node || node.id===id) return node ? change(node) : null;
  if(node.kind==="group") return node;
  const first=replace(node.first,id,change), second=replace(node.second,id,change);
  if(!first || !second) return first || second;
  return first===node.first && second===node.second ? node : {...node,first,second};
}
function regionWith(layout:ToolLayout, region:ToolRegion, node:ToolNode|null):ToolLayout {
  return layout.regions[region]===node ? layout : {...layout,regions:{...layout.regions,[region]:node}};
}
function nodeById(node:ToolNode|null, id:string):ToolNode|undefined {
  if(!node) return;
  return node.id===id ? node : node.kind==="split" ? nodeById(node.first,id) ?? nodeById(node.second,id) : undefined;
}
function firstGroup(node:ToolNode|null):ToolGroup|undefined {
  return !node ? undefined : node.kind==="group" ? node : firstGroup(node.first);
}

/** Repair invalid saved states without dropping tools or creating duplicates. */
export function cleanToolLayout(value:unknown):ToolLayout {
  const source=record(value), regionSource=source?.version===1 ? record(source.regions) : null;
  if(!regionSource) return resetToolLayout();
  const ids=new Set<string>(), seen=new Set<ToolViewId>();
  function takeId(raw:unknown) {
    if(typeof raw==="string" && validId.test(raw) && !ids.has(raw)) {ids.add(raw);return raw;}
    return newId(ids);
  }
  function clean(raw:unknown, depth:number):ToolNode|null {
    const node=record(raw);
    if(!node || depth>maxDepth) return null;
    if(node.kind==="group" && Array.isArray(node.views)) {
      const views:ToolViewId[]=[];
      for(const token of node.views.slice(0,toolViews.length)) if(isView(token)&&!seen.has(token)) {
        views.push(token);seen.add(token);
      }
      return views.length ? group(takeId(node.id),views) : null;
    }
    if(node.kind!=="split" || (node.axis!=="rows" && node.axis!=="columns")) return null;
    const first=clean(node.first,depth+1),second=clean(node.second,depth+1);
    if(!first || !second) return first || second;
    return {kind:"split",id:takeId(node.id),axis:node.axis,ratio:validRatio(node.ratio),first,second};
  }
  let result:ToolLayout={version:1,regions:{
    primary:clean(regionSource.primary,0),secondary:clean(regionSource.secondary,0),panel:clean(regionSource.panel,0),
  }};
  for(const region of toolRegions) {
    const defaultGroup=defaultToolLayout.regions[region] as ToolGroup;
    const missing=defaultGroup.views.filter(view=>!seen.has(view));
    if(!missing.length) continue;
    const existing=result.regions[region];
    const target=firstGroup(existing);
    result=regionWith(result,region,target ? replace(existing,target.id,()=>({...target,views:[...target.views,...missing]}))
      : group(takeId(defaultGroup.id),missing));
  }
  return result;
}

export function locateToolView(layout:ToolLayout, view:ToolViewId):{region:ToolRegion;group:ToolGroup}|undefined {
  for(const region of toolRegions) {
    let found:ToolGroup|undefined;
    walk(layout.regions[region],node=>{if(node.kind==="group" && node.views.includes(view)) found=node;});
    if(found) return {region,group:found};
  }
}
function launchMove(layout:ToolLayout, origin:{region:ToolRegion;group:ToolGroup}, selected:ToolViewId[], target:ToolDropTarget):ToolLayout {
  if(!toolRegions.includes(target.region) || !["join","left","right","top","bottom"].includes(target.mode)) return layout;
  const orig=origin.group;
  const destination=target.group ? nodeById(layout.regions[target.region],target.group) : undefined;
  if(target.group && destination?.kind!=="group" || !target.group && layout.regions[target.region]) return layout;
  const dest=destination as ToolGroup|undefined;
  const same=dest?.id===orig.id;
  const all=selected.length===orig.views.length;
  if(same && (all || (target.mode==="join" && (!target.before || selected.includes(target.before))))) return layout;
  const moving=new Set(selected);
  const kept=orig.views.filter(view=>!moving.has(view));
  const ids=new Set<string>();
  for(const region of toolRegions) walk(layout.regions[region],node=>ids.add(node.id));
  const placed=all ? orig : group(newId(ids),selected);
  let result=regionWith(layout,origin.region,replace(layout.regions[origin.region],orig.id,()=>kept.length ? {...orig,views:kept} : null));
  if(!dest) return regionWith(result,target.region,placed);
  const node=result.regions[target.region];
  const live=nodeById(node,dest.id);
  if(live?.kind!=="group") return layout;
  if(target.mode==="join") {
    const index=target.before ? live.views.indexOf(target.before) : -1;
    if(target.before && index<0) return layout;
    const at=index<0 ? live.views.length : index;
    const views=[...live.views.slice(0,at),...selected,...live.views.slice(at)];
    if(same && views.every((view,i)=>view===orig.views[i])) return layout;
    return regionWith(result,target.region,replace(node,live.id,()=>({...live,views})));
  }
  const isFirst=target.mode==="left" || target.mode==="top";
  const split:ToolSplit={kind:"split",id:newId(ids),axis:target.mode==="top"||target.mode==="bottom"?"rows":"columns",
    ratio:.5,first:isFirst?placed:live,second:isFirst?live:placed};
  const changed=replace(node,live.id,()=>split);
  function depth(item:ToolNode|null):number {return !item || item.kind==="group" ? 0 : 1+Math.max(depth(item.first),depth(item.second));}
  return depth(changed)>maxDepth ? layout : regionWith(result,target.region,changed);
}
export function moveToolView(layout:ToolLayout,view:ToolViewId,target:ToolDropTarget):ToolLayout {
  const origin=locateToolView(layout,view);
  return origin ? launchMove(layout,origin,[view],target) : layout;
}
export function moveToolGroup(layout:ToolLayout,id:string,target:ToolDropTarget):ToolLayout {
  for(const region of toolRegions) {
    const node=nodeById(layout.regions[region],id);
    if(node?.kind==="group") return launchMove(layout,{region,group:node},node.views,target);
  }
  return layout;
}
export function resizeToolSplit(layout:ToolLayout,region:ToolRegion,id:string,value:number):ToolLayout {
  if(!toolRegions.includes(region) || !Number.isFinite(value)) return layout;
  const ratio=validRatio(value);
  return regionWith(layout,region,replace(layout.regions[region],id,node=>
    node.kind==="split"&&node.ratio!==ratio ? {...node,ratio} : node));
}

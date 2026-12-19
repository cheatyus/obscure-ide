/** Editor-group geometry and session membership. No filesystem or React dependency. */
export type GroupId = string;
export type GridAxis = "columns" | "rows";
export type DropEdge = "left" | "right" | "top" | "bottom";
export type GroupNode = {kind:"group"; id:GroupId};
export type SplitNode = {kind:"split"; id:string; axis:GridAxis; children:GridNode[]; sizes:number[]};
export type GridNode = GroupNode | SplitNode;
export type EditorGroup = {tabs:string[]; selected:string};
export type EditorGrid = {root:GridNode; groups:Record<GroupId,EditorGroup>; focus:GroupId};
export type EditorGridGeometry = {version:1; root:GridNode; focus:GroupId};

export const MAX_EDITOR_GROUPS = 16;
export const MIN_EDITOR_GROUP_SIZE = 120;
const ratioFloor = 1e-8;
const nodeLimit = 2 * MAX_EDITOR_GROUPS - 1;
const isId = (id:unknown):id is string => typeof id === "string"
  && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(id)
  && !Object.hasOwn(Object.prototype,id) && id !== "prototype";
const isTab = (tab:unknown):tab is string => typeof tab === "string" && tab.length > 0;
const record = (value:unknown):value is Record<string,unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const leaf = (id:GroupId):GroupNode => ({kind:"group",id});
const group = (grid:EditorGrid,id:GroupId):EditorGroup|undefined =>
  Object.hasOwn(grid.groups,id) ? grid.groups[id] : undefined;

export function normalizeSizes(raw:unknown,count:number):number[] {
  if (!Number.isInteger(count) || count < 1 || count > MAX_EDITOR_GROUPS) return [];
  if (!Array.isArray(raw) || raw.length !== count) return Array(count).fill(1/count);
  // Indexed loop rejects sparse arrays as well; normalize by the maximum first
  // to avoid overflow and maintain a positive track for very small weights.
  let max=0;
  for(let i=0;i<count;i++){
    const n=raw[i];
    if(typeof n!=="number" || !Number.isFinite(n) || n<=0) return Array(count).fill(1/count);
    max=Math.max(n,max);
  }
  const weights=raw.map(n=>Math.max(ratioFloor,n/max));
  const sum=weights.reduce((a,b)=>a+b,0);
  return weights.map(n=>n/sum);
}

/** App supplies track-only pixels (excluding sashes). Pressed minima never force window overflow. */
export function fitSplitSizes(sizes:readonly number[],total:number,min:number|readonly number[]=MIN_EDITOR_GROUP_SIZE):number[] {
  const ratios=normalizeSizes(sizes,sizes.length);
  if(!ratios.length)return [];
  const space=Number.isFinite(total)?Math.max(0,total):0;
  const mins=ratios.map((_,i)=>{
    const value=typeof min==="number"?min:min[i];
    return Number.isFinite(value)?Math.max(0,value):MIN_EDITOR_GROUP_SIZE;
  });
  const needed=mins.reduce((a,b)=>a+b,0);
  if(needed>=space && needed>0){
    const largest=Math.max(...mins), scaled=mins.map(n=>n/largest);
    const sum=scaled.reduce((a,b)=>a+b,0);
    return scaled.map(n=>space*(n/sum));
  }
  const fitted=Array(ratios.length).fill(0) as number[];
  let pending=ratios.map((_,i)=>i), available=space;
  while(pending.length){
    const weight=pending.reduce((sum,i)=>sum+ratios[i],0);
    const frozen=pending.filter(i=>available*(ratios[i]/weight)<mins[i]);
    if(!frozen.length){
      for(const i of pending) fitted[i]=available*(ratios[i]/weight);
      break;
    }
    for(const i of frozen){ fitted[i]=mins[i]; available-=mins[i]; }
    pending=pending.filter(i=>!frozen.includes(i));
  }
  return fitted;
}

export function minimumGroupExtent(node:GridNode,axis:GridAxis,leafMin=MIN_EDITOR_GROUP_SIZE,divider=0):number {
  if(node.kind==="group")return leafMin;
  const mins=node.children.map(child=>minimumGroupExtent(child,axis,leafMin,divider));
  return node.axis===axis ? mins.reduce((a,b)=>a+b,0)+divider*(mins.length-1) : Math.max(...mins);
}

function makeGroup(tabs:readonly string[],selected:string):EditorGroup {
  const members=[...new Set(tabs.filter(isTab))];
  return {tabs:members,selected:members.includes(selected)?selected:members[0]??""};
}

export function createEditorGrid(id:GroupId="main",tabs:readonly string[]=[],selected=""):EditorGrid {
  if(!isId(id))id="main";
  return {root:leaf(id),groups:{[id]:makeGroup(tabs,selected)},focus:id};
}

export function listGroups(root:GridNode):GroupId[] {
  return root.kind==="group"?[root.id]:root.children.flatMap(listGroups);
}

export function groupContainingTab(grid:EditorGrid,tab:string):GroupId|undefined {
  return listGroups(grid.root).find(id=>group(grid,id)?.tabs.includes(tab));
}

function containsNode(node:GridNode,id:string):boolean {
  return node.id===id || node.kind==="split" && node.children.some(child=>containsNode(child,id));
}

function replace(root:GridNode,id:string,make:(node:GridNode)=>GridNode):GridNode {
  if(root.id===id)return make(root);
  if(root.kind==="group")return root;
  const children=root.children.map(child=>replace(child,id,make));
  return children.some((child,i)=>child!==root.children[i]) ? {...root,children} : root;
}

function detach(root:GridNode,id:GroupId):GridNode|null {
  if(root.kind==="group")return root.id===id?null:root;
  const children:GridNode[]=[], sizes:number[]=[];
  let changed=false;
  root.children.forEach((child,i)=>{
    const current=detach(child,id);
    if(current!==child)changed=true;
    if(current){ children.push(current); sizes.push(root.sizes[i]); }
  });
  if(!changed)return root;
  if(children.length===1)return children[0];
  if(children.length===0)return null;
  return {...root,children,sizes:children.length===root.children.length?root.sizes:normalizeSizes(sizes,children.length)};
}

export function focusGroup(grid:EditorGrid,id:GroupId):EditorGrid {
  return group(grid,id) && grid.focus!==id?{...grid,focus:id}:grid;
}

export function selectGroupTab(grid:EditorGrid,id:GroupId,tab:string):EditorGrid {
  const current=group(grid,id);
  if(!current?.tabs.includes(tab))return grid;
  if(current.selected===tab)return focusGroup(grid,id);
  return {...grid,groups:{...grid.groups,[id]:{...current,selected:tab}},focus:id};
}

export function addGroupTab(grid:EditorGrid,id:GroupId,tab:string,select=true):EditorGrid {
  const current=group(grid,id);
  if(!current || !isTab(tab))return grid;
  const previous=groupContainingTab(grid,tab);
  if(previous)return select?selectGroupTab(grid,previous,tab):grid;
  return {...grid,groups:{...grid.groups,[id]:{
    tabs:[...current.tabs,tab],selected:select||!current.selected?tab:current.selected,
  }},focus:select?id:grid.focus};
}

function withoutTab(current:EditorGroup,tab:string):EditorGroup {
  const index=current.tabs.indexOf(tab);
  const tabs=current.tabs.filter(member=>member!==tab);
  return {tabs,selected:current.selected!==tab?current.selected:tabs[Math.min(index,tabs.length-1)]??""};
}

/** Empty groups survive; an explicit close/collapse controls geometry. */
export function removeGroupTab(grid:EditorGrid,tab:string):EditorGrid {
  const owner=groupContainingTab(grid,tab);
  return owner ? {...grid,groups:{...grid.groups,[owner]:withoutTab(grid.groups[owner],tab)}} : grid;
}

const axisFor=(edge:DropEdge):GridAxis=>edge==="left"||edge==="right"?"columns":"rows";
const beforeEdge=(edge:DropEdge)=>edge==="left"||edge==="top";
const validEdge=(edge:DropEdge)=>edge==="left"||edge==="right"||edge==="top"||edge==="bottom";
function beside(root:GridNode,target:GroupId,moving:GroupId,edge:DropEdge,splitId:string):GridNode {
  return replace(root,target,node=>({
    kind:"split",id:splitId,axis:axisFor(edge),sizes:[.5,.5],
    children:beforeEdge(edge)?[leaf(moving),node]:[node,leaf(moving)],
  }));
}

export function splitGroup(grid:EditorGrid,target:GroupId,edge:DropEdge,newGroupId:GroupId,newSplitId:string):EditorGrid {
  if(!group(grid,target) || !validEdge(edge) || !isId(newGroupId) || !isId(newSplitId)
      || newGroupId===newSplitId || containsNode(grid.root,newGroupId) || containsNode(grid.root,newSplitId)
      || listGroups(grid.root).length>=MAX_EDITOR_GROUPS)return grid;
  return {root:beside(grid.root,target,newGroupId,edge,newSplitId),
    groups:{...grid.groups,[newGroupId]:makeGroup([],"")},focus:newGroupId};
}

/** Index is an insertion slot in the original destination list, before any removal. */
export function moveTab(grid:EditorGrid,tab:string,target:GroupId,index?:number):EditorGrid {
  const destination=group(grid,target), source=groupContainingTab(grid,tab);
  if(!destination || !source)return grid;
  if(source===target && index===undefined)return selectGroupTab(grid,target,tab);
  const current=grid.groups[source];
  const tabs=source===target?current.tabs.filter(member=>member!==tab):[...destination.tabs];
  let slot=typeof index==="number" && Number.isFinite(index)
    ? Math.max(0,Math.min(destination.tabs.length,Math.trunc(index))) : destination.tabs.length;
  if(source===target && current.tabs.indexOf(tab)<slot)slot--;
  tabs.splice(slot,0,tab);
  return {...grid,focus:target,groups:{...grid.groups,
    ...(source===target?{}:{[source]:withoutTab(current,tab)}),
    [target]:{tabs,selected:tab},
  }};
}

/** If the two panes already share the requested axis, keep the parent ID and each pane's size. */
function reorderSibling(root:GridNode,source:GroupId,target:GroupId,edge:DropEdge):GridNode|undefined {
  if(root.kind==="group")return;
  const from=root.children.findIndex(child=>child.id===source);
  const to=root.children.findIndex(child=>child.id===target);
  if(root.axis===axisFor(edge) && from>=0 && to>=0){
    const children=[...root.children], sizes=[...root.sizes];
    const [moving]=children.splice(from,1),[size]=sizes.splice(from,1);
    const slot=to-Number(from<to)+Number(!beforeEdge(edge));
    if(slot===from)return root;
    children.splice(slot,0,moving);
    sizes.splice(slot,0,size);
    return {...root,children,sizes};
  }
  for(let i=0;i<root.children.length;i++){
    const child=reorderSibling(root.children[i],source,target,edge);
    if(child){
      if(child===root.children[i])return root;
      const children=[...root.children]; children[i]=child;
      return {...root,children};
    }
  }
}

export function moveGroup(grid:EditorGrid,source:GroupId,target:GroupId,edge:DropEdge,newSplitId:string):EditorGrid {
  if(source===target || !group(grid,source) || !group(grid,target) || !validEdge(edge)
      || !isId(newSplitId) || containsNode(grid.root,newSplitId))return grid;
  const reordered=reorderSibling(grid.root,source,target,edge);
  if(reordered)return reordered===grid.root?focusGroup(grid,source):{...grid,root:reordered,focus:source};
  const remaining=detach(grid.root,source);
  return remaining ? {...grid,root:beside(remaining,target,source,edge,newSplitId),focus:source} : grid;
}

export function joinGroups(grid:EditorGrid,source:GroupId,target:GroupId):EditorGrid {
  const from=group(grid,source), to=group(grid,target);
  if(source===target || !from || !to)return grid;
  const root=detach(grid.root,source);
  if(!root)return grid;
  const groups={...grid.groups};
  delete groups[source];
  groups[target]=makeGroup([...to.tabs,...from.tabs],(grid.focus===source?from.selected:to.selected)||to.selected||from.selected);
  return {root,groups,focus:target};
}

export function closeGroup(grid:EditorGrid,id:GroupId,fallback?:GroupId):EditorGrid {
  const ids=listGroups(grid.root), index=ids.indexOf(id);
  if(index<0 || ids.length===1)return grid;
  const target=fallback && fallback!==id && ids.includes(fallback) ? fallback : ids[index+1]??ids[index-1];
  const merged=joinGroups(grid,id,target);
  return grid.focus!==id?focusGroup(merged,grid.focus):merged;
}

export function resizeSplit(grid:EditorGrid,id:string,sizes:readonly number[]):EditorGrid {
  const root=replace(grid.root,id,node=>{
    if(node.kind!=="split" || sizes.length!==node.children.length
        || Array.from(sizes).some(n=>typeof n!=="number" || !Number.isFinite(n) || n<=0))return node;
    const next=normalizeSizes(sizes,node.children.length);
    return next.every((n,i)=>Math.abs(n-node.sizes[i])<1e-10)?node:{...node,sizes:next};
  });
  return root===grid.root?grid:{...grid,root};
}

/** Copy allowlisted fields only. Structural corruption is rejected instead of dropping groups. */
export function parseLayoutGeometry(raw:unknown):EditorGridGeometry|null {
  if(!record(raw) || raw.version!==1)return null;
  const ids=new Set<string>(), leaves=new Set<GroupId>(), seen=new Set<object>();
  function parse(node:unknown,depth:number):GridNode|null {
    if(!record(node) || depth>=MAX_EDITOR_GROUPS || seen.size>=nodeLimit || seen.has(node)
        || !isId(node.id) || ids.has(node.id))return null;
    seen.add(node);ids.add(node.id);
    if(node.kind==="group"){
      leaves.add(node.id);
      return leaves.size<=MAX_EDITOR_GROUPS?leaf(node.id):null;
    }
    if(node.kind!=="split" || node.axis!=="columns" && node.axis!=="rows"
        || !Array.isArray(node.children) || !node.children.length || node.children.length>MAX_EDITOR_GROUPS)return null;
    const children:GridNode[]=[];
    for(const child of node.children){
      const next=parse(child,depth+1);
      if(!next)return null;
      children.push(next);
    }
    if(children.length===1)return children[0];
    return {kind:"split",id:node.id,axis:node.axis,children,sizes:normalizeSizes(node.sizes,children.length)};
  }
  const root=parse(raw.root,0);
  return root?{version:1,root,focus:isId(raw.focus) && leaves.has(raw.focus)?raw.focus:listGroups(root)[0]}:null;
}

/** Persist geometry only; neither tab IDs nor paths/text exist in the wire shape. */
export function layoutGeometry(grid:EditorGrid):EditorGridGeometry {
  return parseLayoutGeometry({version:1,root:grid.root,focus:grid.focus})
    ?? {version:1,root:leaf("main"),focus:"main"};
}

export function restoreEditorGrid(raw:unknown,tabs:readonly string[]=[],selected=""):EditorGrid {
  const geometry=parseLayoutGeometry(raw);
  if(!geometry)return createEditorGrid("main",tabs,selected);
  const {root,focus}=geometry;
  const groups=Object.fromEntries(listGroups(root).map(id=>[id,makeGroup(id===focus?tabs:[],selected)]));
  return {root,groups,focus};
}

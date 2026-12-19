import assert from "node:assert/strict";
import {test} from "node:test";
import {
  addGroupTab, closeGroup, createEditorGrid, fitSplitSizes, focusGroup, groupContainingTab,
  joinGroups, layoutGeometry, listGroups, MAX_EDITOR_GROUPS, minimumGroupExtent, moveGroup,
  moveTab, normalizeSizes, parseLayoutGeometry, removeGroupTab, resizeSplit, restoreEditorGrid,
  selectGroupTab, splitGroup, type DropEdge, type EditorGrid, type GridNode,
} from "../src/editor-layout-tree.ts";

const sum=(numbers:readonly number[])=>numbers.reduce((a,b)=>a+b,0);
const near=(value:number,expected:number)=>assert.ok(Math.abs(value-expected)<1e-8,[value,expected].join(" != "));
const tabsOf=(layout:EditorGrid)=>Object.values(layout.groups).flatMap(group=>group.tabs).sort();

function check(grid:EditorGrid) {
  const names=listGroups(grid.root);
  assert.ok(names.length>0 && names.length<=MAX_EDITOR_GROUPS);
  assert.equal(new Set(names).size,names.length);
  assert.deepEqual([...names].sort(),Object.keys(grid.groups).sort());
  assert.ok(names.includes(grid.focus));
  const tabs=tabsOf(grid);
  assert.equal(tabs.length,new Set(tabs).size);
  const ids=new Set<string>();
  function tree(node:GridNode) {
    assert.ok(!ids.has(node.id));ids.add(node.id);
    if(node.kind==="split"){
      assert.ok(node.children.length>=2);
      assert.equal(node.children.length,node.sizes.length);
      assert.ok(node.sizes.every(n=>n>0&&Number.isFinite(n)));
      near(sum(node.sizes),1);
      node.children.forEach(tree);
    }else{
      const group=grid.groups[node.id];
      if(group.tabs.length)assert.ok(group.tabs.includes(group.selected));
      else assert.equal(group.selected,"");
    }
  }
  tree(grid.root);
}

test("forms nested splits along four edges and focuses the new seat",()=>{
  let grid=createEditorGrid("a",["first","first","second"],"second");
  grid=splitGroup(grid,"a","right","b","cols");
  grid=splitGroup(grid,"b","top","c","rows");
  grid=splitGroup(grid,"a","left","d","nested");
  grid=splitGroup(grid,"c","bottom","e","inner");
  assert.deepEqual(listGroups(grid.root),["d","a","c","e","b"]);
  assert.equal(grid.focus,"e");
  assert.equal(grid.root.kind,"split");
  assert.equal(grid.root.axis,"columns");
  assert.equal(grid.groups.a.selected,"second");
  assert.deepEqual(tabsOf(grid),["first","second"]);
  check(grid);
});

test("moves nested groups, retains unrelated sashes, reorders siblings with their preferred sizes",()=>{
  let grid=createEditorGrid("a",["one"]);
  grid=splitGroup(grid,"a","right","b","cols");
  grid=addGroupTab(grid,"b","two");
  grid=splitGroup(grid,"b","bottom","c","rows");
  grid=addGroupTab(grid,"c","three");
  grid=resizeSplit(grid,"cols",[3,1]);
  grid=resizeSplit(grid,"rows",[1,2]);
  const moved=moveGroup(grid,"c","a","top","newRows");
  assert.equal(moved.root.kind,"split");
  assert.equal(moved.root.id,"cols");
  assert.deepEqual(moved.root.sizes,[.75,.25]);
  assert.deepEqual(listGroups(moved.root),["c","a","b"]);
  assert.equal(moved.focus,"c");
  assert.equal(moved.groups,grid.groups);
  assert.equal(moved.root.children[1].kind,"group");
  const swapped=moveGroup(moved,"a","c","top","unused");
  assert.equal(swapped.root.kind,"split");
  assert.equal(swapped.root.children[0].id,"newRows");
  assert.deepEqual(listGroups(swapped.root),["a","c","b"]);
  assert.equal(swapped.focus,"a");
  const resized=resizeSplit(swapped,"newRows",[20,80]);
  const swappedAgain=moveGroup(resized,"c","a","top","unusedAgain");
  assert.equal(swappedAgain.root.kind,"split");
  const branch=swappedAgain.root.children[0];
  assert.equal(branch.kind,"split");
  assert.deepEqual(branch.sizes,[.8,.2]);
  assert.deepEqual(tabsOf(swappedAgain),["one","three","two"]);
  check(swappedAgain);
});

test("moves and orders tabs once, keeps empty groups, and closes without losing an editor",()=>{
  let grid=createEditorGrid("a",["one","two","three"],"two");
  grid=splitGroup(grid,"a","bottom","b","rows");
  grid=addGroupTab(grid,"b","four");
  grid=addGroupTab(grid,"b","two");
  assert.equal(groupContainingTab(grid,"two"),"a");
  assert.equal(grid.focus,"a");
  grid=moveTab(grid,"one","a",2);
  assert.deepEqual(grid.groups.a.tabs,["two","one","three"]);
  grid=moveTab(grid,"two","b",0);
  assert.equal(grid.groups.a.selected,"one");
  assert.deepEqual(grid.groups.b.tabs,["two","four"]);
  grid=removeGroupTab(grid,"one");
  grid=removeGroupTab(grid,"three");
  assert.deepEqual(grid.groups.a,{tabs:[],selected:""});
  grid=addGroupTab(grid,"a","five");
  grid=selectGroupTab(grid,"b","two");
  grid=closeGroup(grid,"a");
  assert.equal(grid.root.kind,"group");
  assert.equal(grid.root.id,"b");
  assert.deepEqual(grid.groups.b,{tabs:["two","four","five"],selected:"two"});
  assert.equal(closeGroup(grid,"b"),grid);
  check(grid);
});

test("closing a middle pane collapses unary parents, active tab follows; n-ary remaining sizes renormalize",()=>{
  let grid=restoreEditorGrid({version:1,focus:"b",root:{
    kind:"split",id:"s",axis:"columns",children:["a","b","c"].map(id=>({kind:"group",id})),sizes:[3,4,5],
  }},["selected"]);
  grid=addGroupTab(grid,"c","last",false);
  grid=joinGroups(grid,"b","c");
  assert.equal(grid.root.kind,"split");
  assert.deepEqual(listGroups(grid.root),["a","c"]);
  near(grid.root.sizes[0],.375);
  near(grid.root.sizes[1],.625);
  assert.equal(grid.groups.c.selected,"selected");
  grid=closeGroup(grid,"c","a");
  assert.deepEqual(grid.root,{kind:"group",id:"a"});
  assert.deepEqual(grid.groups.a,{tabs:["last","selected"],selected:"selected"});
  check(grid);
});

test("fitting respects recursive minima, shrinks when constrained and never returns NaN",()=>{
  const grid=splitGroup(splitGroup(createEditorGrid("a"),"a","bottom","b","rows"),"b","right","c","cols");
  assert.equal(minimumGroupExtent(grid.root,"rows",100,6),206);
  assert.equal(minimumGroupExtent(grid.root,"columns",100,6),206);
  assert.deepEqual(fitSplitSizes([.9,.1],500,[140,160]),[340,160]);
  const squeezed=fitSplitSizes([.9,.1],150,[140,160]);
  near(squeezed[0],70);
  near(squeezed[1],80);
  const ample=fitSplitSizes([9,1,1],800,[180,90,90]);
  near(ample[0],620);near(ample[1],90);near(ample[2],90);
  assert.deepEqual(fitSplitSizes([.5,.5],Number.NaN),[0,0]);
  assert.deepEqual(fitSplitSizes([.5,.5],300,[1e308,1e308]),[150,150]);
  assert.deepEqual(normalizeSizes([1e308,1e308],2),[.5,.5]);
  assert.deepEqual(normalizeSizes(Array(2),2),[.5,.5]);
  assert.deepEqual(normalizeSizes([1,-1],2),[.5,.5]);
});

test("persisting geometry stores no tab or file information, copies input, validates malformed trees",()=>{
  let grid=createEditorGrid("base",["private/path","unpublished text"],"unpublished text");
  grid=splitGroup(grid,"base","left","side","split");
  grid=resizeSplit(grid,"split",[1,3]);
  const geometry=layoutGeometry(grid);
  const raw=JSON.stringify(geometry);
  assert.ok(!raw.includes("private")&&!raw.includes("unpublished")&&!raw.includes("tabs")&&!raw.includes("selected"));
  const restored=restoreEditorGrid(JSON.parse(raw),["sole"],"sole");
  assert.deepEqual(restored.root,grid.root);
  assert.notEqual(restored.root,grid.root);
  assert.equal(restored.focus,"side");
  assert.equal(restored.groups.base.tabs.length,0);
  assert.deepEqual(restored.groups.side,{tabs:["sole"],selected:"sole"});
  const a={kind:"group",id:"a"}, b={kind:"group",id:"b"};
  const parent={kind:"split",id:"parent",axis:"rows",children:[a,b],sizes:[null,0]};
  assert.deepEqual(parseLayoutGeometry({version:1,root:{...parent,extra:"discard"},focus:"unknown"}),{
    version:1,root:{...parent,sizes:[.5,.5]},focus:"a",
  });
  assert.deepEqual(parseLayoutGeometry({version:1,root:{...parent,children:[a]}}),{version:1,root:a,focus:"a"});
  assert.equal(parseLayoutGeometry({version:1,root:{...parent,children:[a,{...a}]}}),null);
  assert.equal(parseLayoutGeometry({version:1,root:{...parent,id:"a"}}),null);
  assert.equal(parseLayoutGeometry({version:1,root:{...parent,children:[a,a]}}),null);
  assert.equal(parseLayoutGeometry({version:1,root:{...parent,children:[]}}),null);
  assert.equal(parseLayoutGeometry({version:1,root:{...a,id:"C:\\source.txt"}}),null);
  assert.equal(parseLayoutGeometry({version:1,root:{...a,id:"constructor"}}),null);
  assert.deepEqual(restoreEditorGrid({version:8,root:a},["kept"]),createEditorGrid("main",["kept"]));
  const cyclic:Record<string,unknown>={...parent};cyclic.children=[a,cyclic];
  assert.equal(parseLayoutGeometry({version:1,root:cyclic}),null);
  check(restored);
});

test("deepest supported layout round trips and refuses additional or duplicated IDs",()=>{
  let grid=createEditorGrid("g0",["keep"]);
  for(let i=1;i<MAX_EDITOR_GROUPS;i++)
    grid=splitGroup(grid,"g"+(i-1),"right","g"+i,"s"+i);
  check(grid);
  assert.equal(listGroups(grid.root).length,MAX_EDITOR_GROUPS);
  assert.equal(splitGroup(grid,"g0","left","pastLimit","extra"),grid);
  assert.equal(moveGroup(grid,"g0","g1","top","g1"),grid);
  const geometry=layoutGeometry(grid);
  assert.deepEqual(parseLayoutGeometry(geometry),geometry);
  const deeper={...geometry,root:{kind:"split",id:"extra",axis:"columns",children:[geometry.root]}};
  assert.equal(parseLayoutGeometry(deeper),null);
  const collapsed=closeGroup(grid,"g"+(MAX_EDITOR_GROUPS-1));
  assert.equal(listGroups(collapsed.root).length,MAX_EDITOR_GROUPS-1);
  assert.deepEqual(tabsOf(collapsed),["keep"]);
});

test("deterministic operation mix keeps every group ID and editor exactly once",()=>{
  let grid=createEditorGrid("g0",["tab0"]);
  const edges:DropEdge[]=["left","right","top","bottom"];
  let state=853;
  const pick=(n:number)=>(state=(state*48271)%2147483647)%n;
  const expected=new Set(["tab0"]);
  for(let i=1;i<=350;i++){
    const groups=listGroups(grid.root);
    const current=groups[pick(groups.length)], other=groups[pick(groups.length)];
    const owned=tabsOf(grid);
    switch(pick(8)){
      case 0:grid=splitGroup(grid,current,edges[pick(4)],"g"+i,"s"+i);break;
      case 1:grid=moveGroup(grid,current,other,edges[pick(4)],"s"+i);break;
      case 2:grid=closeGroup(grid,current,other);break;
      case 3:grid=joinGroups(grid,current,other);break;
      case 4:grid=addGroupTab(grid,current,"tab"+i);expected.add("tab"+i);break;
      case 5:if(owned.length)grid=moveTab(grid,owned[pick(owned.length)],current,pick(12));break;
      case 6:if(owned.length){const tab=owned[pick(owned.length)];grid=removeGroupTab(grid,tab);expected.delete(tab);}break;
      case 7:grid=focusGroup(grid,other);break;
    }
    check(grid);
    assert.deepEqual(tabsOf(grid),[...expected].sort());
  }
  assert.equal(splitGroup(grid,"missing","right","g999","s999"),grid);
  assert.equal(resizeSplit(grid,grid.root.id,[0,1]),grid);
});

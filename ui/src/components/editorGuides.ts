import {getIndentUnit,syntaxTree,syntaxTreeAvailable} from "@codemirror/language";
import {Decoration,EditorView,ViewPlugin,type DecorationSet,type ViewUpdate} from "@codemirror/view";
import type {Range} from "@codemirror/state";
import {activeBracket,indentColumns,syntaxPair,visibleStem,type DelimiterPair,type ScopeSelection} from "./scope-brackets";

const pairs=Array.from({length:4},(_,i)=>Decoration.mark({class:"obs-bracket-pair obs-bracket-"+i}));
const activeOpen=Decoration.mark({class:"obs-scope-delimiter obs-scope-start"});
const activeClose=Decoration.mark({class:"obs-scope-delimiter obs-scope-end"});
const unmatched=Decoration.mark({class:"obs-scope-unmatched"});

function decorations(view:EditorView,active:ScopeSelection|undefined):DecorationSet{
  const ranges:Range<Decoration>[]=[],doc=view.state.doc;
  const tree=syntaxTree(view.state),unit=Math.max(1,getIndentUnit(view.state)),rendered=new Set<number>();
  let tokens=0;
  for(const span of view.visibleRanges){
    const from=doc.lineAt(span.from).number,to=doc.lineAt(span.to).number;
    for(let number=from;number<=to&&rendered.size<420;number++){
      if(rendered.has(number))continue;
      rendered.add(number);
      const line=doc.line(number);
      const columns=Math.floor(Math.min(128,indentColumns(line.text,view.state.tabSize))/unit)*unit;
      if(columns)ranges.push(Decoration.line({attributes:{class:"obs-indent-guides",
        style:"--obs-guide-width:"+columns+"ch;--obs-guide-step:"+unit+"ch"}}).range(line.from));
    }
    if(!tree.length||tokens>=600)continue;
    const last=Math.min(span.to,span.from+24_000);
    tree.iterate({from:span.from,to:last,enter(ref){
      if(tokens>=600||ref.type.isError)return false;
      if(ref.to-ref.from>2||ref.from<span.from||ref.to>last)return;
      const parent=ref.node.parent;
      if(!parent)return;
      const pair=syntaxPair(doc,parent);
      if(!pair||(pair.open.start!==ref.from&&pair.close.start!==ref.from))return;
      if(pair.open.start===active?.pair?.open.start&&pair.close.end===active.pair.close.end)return;
      let depth=0;
      for(let ancestor=parent.parent,n=0;ancestor&&n<45;ancestor=ancestor.parent,n++)
        if(syntaxPair(doc,ancestor))depth++;
      ranges.push(pairs[depth%pairs.length].range(ref.from,ref.to));
      tokens++;
    }});
  }
  if(active?.pair){
    ranges.push(activeOpen.range(active.pair.open.start,active.pair.open.end));
    ranges.push(activeClose.range(active.pair.close.start,active.pair.close.end));
  }else if(active?.unmatched)ranges.push(unmatched.range(active.unmatched.start,active.unmatched.end));
  return Decoration.set(ranges,true);
}

type Guide={x:number;top:number;height:number;open:boolean;close:boolean};
function measure(view:EditorView,pair:DelimiterPair):Guide|undefined{
  const {from,to}=view.viewport;
  if(pair.close.end<from||pair.open.start>to)return;
  const content=view.contentDOM.getBoundingClientRect(),frame=view.dom.getBoundingClientRect();
  const viewport=view.scrollDOM.getBoundingClientRect();
  const gutter=view.scrollDOM.querySelector(".cm-gutters")?.getBoundingClientRect();
  const row=view.contentDOM.querySelector<HTMLElement>(".cm-line");
  const padding=row?parseFloat(getComputedStyle(row).paddingInlineStart)||0:10;
  const start=view.state.doc.lineAt(pair.open.start);
  const indent=indentColumns(start.text,view.state.tabSize);
  const sx=view.scaleX||1,sy=view.scaleY||1;
  const clipTop=viewport.top+view.scrollDOM.clientTop*sy;
  const clipBottom=clipTop+view.scrollDOM.clientHeight*sy;
  const railX=content.left+(padding-3)*sx+indent*view.defaultCharacterWidth;
  if(railX<Math.max(viewport.left,gutter?.right??viewport.left)||railX>=viewport.right)return;
  const canSee=(pos:number)=>view.visibleRanges.some(r=>pos>=r.from&&pos<r.to);
  const y=(pos:number)=>{const rect=canSee(pos)&&view.coordsAtPos(pos,1);return rect?(rect.top+rect.bottom)/2:null;};
  const stem=visibleStem(y(pair.open.start),y(pair.close.start),pair.open.start<from,pair.close.start>=to,
    Math.max(clipTop,frame.top),Math.min(clipBottom,frame.bottom));
  if(!stem)return;
  return {x:(railX-frame.left)/sx,top:(stem.top-frame.top)/sy,height:(stem.bottom-stem.top)/sy,open:stem.openCap,close:stem.closeCap};
}

export const editorGuides=ViewPlugin.fromClass(class{
  decorations:DecorationSet;
  private active:ScopeSelection|undefined;
  private readonly view:EditorView;
  private readonly layer:HTMLDivElement;
  private readonly cache=new Map<string,boolean>();
  private dead=false;
  constructor(view:EditorView){
    this.view=view;
    this.layer=view.dom.ownerDocument.createElement("div");
    this.layer.className="obs-scope-stem";
    this.layer.setAttribute("aria-hidden","true");
    this.layer.hidden=true;
    view.dom.append(this.layer);
    view.scrollDOM.addEventListener("scroll",this.measure,{passive:true});
    this.active=this.select();
    this.decorations=decorations(view,this.active);
    this.measure();
  }
  private select(){
    const {state}=this.view;
    return activeBracket(state.doc,syntaxTree(state),state.selection.main.head,
      syntaxTreeAvailable(state,state.doc.length),this.cache);
  }
  private measure=()=>this.view.requestMeasure({key:this,read:()=>{
    return !this.dead&&this.active?.pair?measure(this.view,this.active.pair):undefined;
  },write:(plan)=>{
    if(this.dead)return;
    this.layer.hidden=!plan;
    if(!plan)return;
    this.layer.style.left=plan.x+"px";
    this.layer.style.top=plan.top+"px";
    this.layer.style.height=plan.height+"px";
    this.layer.toggleAttribute("data-start",plan.open);
    this.layer.toggleAttribute("data-end",plan.close);
  }});
  update(update:ViewUpdate){
    const syntaxChanged=update.docChanged||syntaxTree(update.startState)!==syntaxTree(update.state);
    if(syntaxChanged)this.cache.clear();
    if(syntaxChanged||update.selectionSet)this.active=this.select();
    if(syntaxChanged||update.viewportChanged||update.selectionSet||update.startState.tabSize!==update.state.tabSize
      ||getIndentUnit(update.startState)!==getIndentUnit(update.state))this.decorations=decorations(update.view,this.active);
    if(syntaxChanged||update.viewportChanged||update.selectionSet||update.geometryChanged)this.measure();
  }
  destroy(){
    this.dead=true;
    this.view.scrollDOM.removeEventListener("scroll",this.measure);
    this.layer.remove();
  }
},{decorations:instance=>instance.decorations});

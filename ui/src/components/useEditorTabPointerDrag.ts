import { useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import { MAX_EDITOR_GROUPS, type DropEdge, type GroupId } from "../editor-layout-tree";
import { editorTabAutoScroll, editorTabInsertion } from "./editor-tab-reorder";
import { createEditorDragTrace } from "./EditorDragCue";

type Handle = Pick<ComponentProps<"button">, "onPointerDown" | "onPointerMove" | "onPointerUp" |
  "onPointerCancel" | "onLostPointerCapture" | "onKeyDown" | "onClickCapture">;
export type EditorDragSource={kind:"tab";id:string}|{kind:"group";id:GroupId};
export type EditorDropZone="center"|DropEdge;
export type EditorDrop={target:GroupId;zone:EditorDropZone;insert?:NonNullable<ReturnType<typeof editorTabInsertion>>};
export type EditorTabDrag = (uid:string)=>Handle;
type Gesture = {
  source:EditorDragSource; pointerId:number; x:number; y:number;
  button:HTMLButtonElement; layout:HTMLElement;
  sourceGroup:HTMLElement; targets:Map<HTMLElement,GroupId>; active:boolean;
  lastX:number; lastY:number;
};
const threshold = 6;

/** Native Pointer Events only: WebView2 keeps external drops disabled. */
export function useEditorTabPointerDrag(enabled:boolean, move:(source:EditorDragSource,drop:EditorDrop)=>void) {
  const pending = useRef<Gesture|null>(null);
  const suppressClick = useRef<HTMLButtonElement|null>(null);
  const onMove = useRef(move);
  onMove.current = move;
  const [drop,setDrop] = useState<EditorDrop|null>(null);
  const [carried,setCarried]=useState<EditorDragSource|null>(null);
  const [trace]=useState(createEditorDragTrace);
  const edgeFrame=useRef<number|null>(null);
  const updatePreview=useCallback((drag:Gesture)=>{
    const next=destination(drag,drag.lastX,drag.lastY);
    setDrop(prev=>prev?.target===next?.target && prev?.zone===next?.zone &&
      prev?.insert?.index===next?.insert?.index && prev?.insert?.markerUid===next?.insert?.markerUid &&
      prev?.insert?.unchanged===next?.insert?.unchanged &&
      prev?.insert?.after===next?.insert?.after ? prev : next);
    trace.move({x:drag.lastX,y:drag.lastY});
  },[trace]);
  const drawFrame=useCallback(function tick(){
    edgeFrame.current=null;
    const drag=pending.current;
    if(!drag?.active)return;
    const group=drag.source.kind==="tab" ? locateGroup(drag,drag.lastX,drag.lastY) : null;
    const scroll=group && editorTabAutoScroll(group,drag.lastX,drag.lastY);
    updatePreview(drag);
    if(scroll){
      scroll.strip.scrollLeft+=scroll.delta;
      edgeFrame.current=requestAnimationFrame(tick);
    }
  },[updatePreview]);

  const clear = useCallback((id?:number) => {
    const drag = pending.current;
    if (!drag || (id!==undefined && drag.pointerId!==id)) return;
    pending.current=null;
    if(edgeFrame.current!==null)cancelAnimationFrame(edgeFrame.current);
    edgeFrame.current=null;
    setDrop(null);
    setCarried(null);
    trace.move(null);
    if (drag.button.hasPointerCapture(drag.pointerId)) drag.button.releasePointerCapture(drag.pointerId);
  },[trace]);
  useEffect(()=>{if(!enabled)clear();},[enabled,clear]);
  useEffect(()=>()=>{if(edgeFrame.current!==null)cancelAnimationFrame(edgeFrame.current);},[]);

  const bind=useCallback((source:EditorDragSource):Handle=>({
    onPointerDown(event) {
      if (!event.isPrimary || event.button!==0 || event.pointerType==="touch") return;
      clear();
      suppressClick.current=null;
      const button=event.currentTarget;
      const sourceGroup=button.closest<HTMLElement>("[data-editor-group]");
      const layout=sourceGroup?.closest<HTMLElement>(".editor-group-layout");
      if(!layout || !sourceGroup) return;
      const targets=new Map<HTMLElement,GroupId>();
      for(const node of layout.querySelectorAll<HTMLElement>("[data-editor-group]"))
        if(node.dataset.editorGroup && node.closest(".editor-group-layout")===layout)
          targets.set(node,node.dataset.editorGroup);
      if(!targets.has(sourceGroup))return;
      try {button.setPointerCapture(event.pointerId);} catch {return;}
      pending.current={source,pointerId:event.pointerId,x:event.clientX,y:event.clientY,
        button,layout,sourceGroup,targets,active:false,lastX:event.clientX,lastY:event.clientY};
    },
    onPointerMove(event) {
      const drag=pending.current;
      if(!drag || drag.pointerId!==event.pointerId || drag.button!==event.currentTarget) return;
      if(event.pointerType==="mouse" && !(event.buttons&1)) {clear(event.pointerId);return;}
      if(!drag.active) {
        if(Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<threshold)return;
        drag.active=true;
        setCarried(drag.source);
      }
      suppressClick.current=drag.button;
      event.preventDefault();
      drag.lastX=event.clientX;drag.lastY=event.clientY;
      if(edgeFrame.current===null)edgeFrame.current=requestAnimationFrame(drawFrame);
    },
    onPointerUp(event) {
      const drag=pending.current;
      if(!drag || drag.pointerId!==event.pointerId || drag.button!==event.currentTarget) return;
      const result=drag.active ? destination(drag,event.clientX,event.clientY) : null;
      clear(event.pointerId);
      if(drag.active)event.preventDefault();
      if(result && !result.insert?.unchanged)onMove.current(drag.source,result);
    },
    onPointerCancel:event=>clear(event.pointerId),
    onLostPointerCapture:event=>clear(event.pointerId),
    onKeyDown(event) {
      const drag=pending.current;
      if(event.key==="Escape" && drag?.button===event.currentTarget){
        event.preventDefault();
        clear(drag.pointerId);
        return;
      }
      if(drag || source.kind!=="tab" || !event.altKey || !event.shiftKey || event.ctrlKey || event.metaKey
          || !["ArrowLeft","ArrowRight"].includes(event.key))return;
      const tab=event.currentTarget.closest<HTMLElement>("[data-editor-tab]");
      const group=tab?.closest<HTMLElement>("[data-editor-group]");
      const siblings=Array.from(tab?.parentElement?.children || []).filter(n=>n.hasAttribute("data-editor-tab"));
      const at=tab ? siblings.indexOf(tab) : -1, id=group?.dataset.editorGroup;
      if(at<0 || !id)return;
      const rtl=getComputedStyle(tab!.parentElement!).direction==="rtl";
      const forward=(event.key==="ArrowRight")!==rtl;
      event.preventDefault();event.stopPropagation();
      if(forward ? at+1<siblings.length : at>0)
        onMove.current(source,{target:id,zone:"center",insert:{index:at+(forward?2:-1)}});
    },
    onClickCapture(event) {
      if(event.detail!==0 && suppressClick.current===event.currentTarget){
        suppressClick.current=null;
        event.preventDefault();event.stopPropagation();
      }
    },
  }),[clear,drawFrame]);
  const dragTab=useCallback<EditorTabDrag>(id=>bind({kind:"tab",id}),[bind]);
  return {drop,carried,trace,dragTab:enabled?dragTab:undefined,dragGroup:(id:GroupId)=>bind({kind:"group",id})};
}
function locateGroup(drag:Gesture,x:number,y:number){
  if(!drag.button.isConnected || !drag.layout.isConnected)return null;
  const group=drag.button.ownerDocument.elementFromPoint(x,y)?.closest<HTMLElement>("[data-editor-group]");
  if(!group || !drag.layout.contains(group) || drag.targets.get(group)!==group.dataset.editorGroup)return null;
  return drag.targets.has(group) ? group : null;
}
function destination(drag:Gesture,x:number,y:number):EditorDrop|null {
  const group=locateGroup(drag,x,y);
  if(!group)return null;
  const id=drag.targets.get(group)!;
  const r=group.getBoundingClientRect();
  if(!r.width || !r.height)return null;
  const fx=(x-r.left)/r.width, fy=(y-r.top)/r.height;
  if(drag.source.kind==="tab"){
    const insert=editorTabInsertion(group,x,y,drag.source.id);
    if(insert)return {target:id,zone:"center",insert};
  }
  // Match Code OSS distinction between insertion and docking: tabs split
  // within the outer tenth; whole groups have a wider side band (default
  // split-to-the-right orientation), while the middle joins the destination.
  // Within the edge area choose a horizontal neighbor first in the outer
  // thirds, so the corner preview is stable when crossing diagonally.
  const lateralBand=drag.source.kind==="group" ? .3 : .1;
  const inMiddle=fx>lateralBand && fx<1-lateralBand && fy>.1 && fy<.9;
  const zone:EditorDropZone=inMiddle?"center":fx<1/3?"left":fx>2/3?"right":fy<.5?"top":"bottom";
  if(group===drag.sourceGroup && (zone==="center" || drag.source.kind==="group"))return null;
  if(drag.source.kind==="tab" && zone!=="center" && drag.targets.size>=MAX_EDITOR_GROUPS)return null;
  return {target:id,zone};
}

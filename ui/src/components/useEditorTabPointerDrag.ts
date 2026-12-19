import { useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import type { DropEdge, GroupId } from "../editor-layout-tree";

type Handle = Pick<ComponentProps<"button">, "onPointerDown" | "onPointerMove" | "onPointerUp" |
  "onPointerCancel" | "onLostPointerCapture" | "onKeyDown" | "onClickCapture">;
export type EditorDragSource={kind:"tab";id:string}|{kind:"group";id:GroupId};
export type EditorDropZone="center"|DropEdge;
export type EditorDrop={target:GroupId;zone:EditorDropZone};
export type EditorTabDrag = (uid:string)=>Handle;
type Gesture = {
  source:EditorDragSource; pointerId:number; x:number; y:number;
  button:HTMLButtonElement; layout:HTMLElement;
  sourceGroup:HTMLElement; targets:Map<HTMLElement,GroupId>; active:boolean;
};
const threshold = 6;

/** Native Pointer Events only: WebView2 keeps external drops disabled. */
export function useEditorTabPointerDrag(enabled:boolean, move:(source:EditorDragSource,drop:EditorDrop)=>void) {
  const pending = useRef<Gesture|null>(null);
  const suppressClick = useRef<HTMLButtonElement|null>(null);
  const onMove = useRef(move);
  onMove.current = move;
  const [drop,setDrop] = useState<EditorDrop|null>(null);

  const clear = useCallback((id?:number) => {
    const drag = pending.current;
    if (!drag || (id!==undefined && drag.pointerId!==id)) return;
    pending.current=null;
    setDrop(null);
    if (drag.button.hasPointerCapture(drag.pointerId)) drag.button.releasePointerCapture(drag.pointerId);
  },[]);
  useEffect(()=>{if(!enabled)clear();},[enabled,clear]);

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
        button,layout,sourceGroup,targets,active:false};
    },
    onPointerMove(event) {
      const drag=pending.current;
      if(!drag || drag.pointerId!==event.pointerId || drag.button!==event.currentTarget) return;
      if(event.pointerType==="mouse" && !(event.buttons&1)) {clear(event.pointerId);return;}
      if(!drag.active && Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<threshold) return;
      drag.active=true;
      suppressClick.current=drag.button;
      event.preventDefault();
      const next=destination(drag,event.clientX,event.clientY);
      setDrop(prev=>prev?.target===next?.target && prev?.zone===next?.zone ? prev : next);
    },
    onPointerUp(event) {
      const drag=pending.current;
      if(!drag || drag.pointerId!==event.pointerId || drag.button!==event.currentTarget) return;
      const result=drag.active ? destination(drag,event.clientX,event.clientY) : null;
      clear(event.pointerId);
      if(drag.active)event.preventDefault();
      if(result)onMove.current(drag.source,result);
    },
    onPointerCancel:event=>clear(event.pointerId),
    onLostPointerCapture:event=>clear(event.pointerId),
    onKeyDown(event) {
      const drag=pending.current;
      if(event.key==="Escape" && drag?.button===event.currentTarget){
        event.preventDefault();
        clear(drag.pointerId);
      }
    },
    onClickCapture(event) {
      if(event.detail!==0 && suppressClick.current===event.currentTarget){
        suppressClick.current=null;
        event.preventDefault();event.stopPropagation();
      }
    },
  }),[clear]);
  const dragTab=useCallback<EditorTabDrag>(id=>bind({kind:"tab",id}),[bind]);
  return {drop,dragTab:enabled?dragTab:undefined,dragGroup:(id:GroupId)=>bind({kind:"group",id})};
}
function destination(drag:Gesture,x:number,y:number):EditorDrop|null {
  if(!drag.button.isConnected || !drag.layout.isConnected)return null;
  const group=drag.button.ownerDocument.elementFromPoint(x,y)?.closest<HTMLElement>("[data-editor-group]");
  if(!group || !drag.layout.contains(group))return null;
  const id=drag.targets.get(group);
  if(!id || group.dataset.editorGroup!==id)return null;
  const r=group.getBoundingClientRect();
  if(!r.width || !r.height)return null;
  const fx=(x-r.left)/r.width, fy=(y-r.top)/r.height;
  const d=Math.min(fx,1-fx,fy,1-fy);
  const zone=d>.22 ? "center" : d===fx ? "left" : d===1-fx ? "right" : d===fy ? "top" : "bottom";
  if(group===drag.sourceGroup && (zone==="center" || drag.source.kind==="group"))return null;
  return {target:id,zone};
}

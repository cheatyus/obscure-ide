import { useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import type { EditorSeat } from "../editor-groups";

type TabEvents = Pick<ComponentProps<"button">, "onPointerDown" | "onPointerMove" | "onPointerUp" |
  "onPointerCancel" | "onLostPointerCapture" | "onKeyDown" | "onClickCapture">;
export type EditorTabDrag = (uid:string)=>TabEvents;
type Gesture = {
  uid:string;
  id:number;
  x:number;
  y:number;
  button:HTMLButtonElement;
  destination:HTMLElement;
  seat:EditorSeat;
  active:boolean;
};
const threshold = 6;

/** Internal tab moves work with WebView2 native drops disabled. No text/path payload
 * is published, and only the other group from this editor can receive a move. */
export function useEditorTabPointerDrag(enabled:boolean, move:(uid:string,seat:EditorSeat)=>void) {
  const pending = useRef<Gesture|null>(null);
  const suppressClick = useRef("");
  const onMove = useRef(move);
  onMove.current = move;
  const [dropSeat, setDropSeat] = useState<EditorSeat|null>(null);

  const clear = useCallback((id?:number) => {
    const drag = pending.current;
    if (!drag || (id !== undefined && drag.id !== id)) return;
    pending.current = null;
    setDropSeat(null);
    if (drag.button.hasPointerCapture(drag.id)) drag.button.releasePointerCapture(drag.id);
  },[]);
  useEffect(()=>{if(!enabled) clear();},[enabled,clear]);

  const dragTab = useCallback<EditorTabDrag>((uid)=>({
    onPointerDown(event) {
      if (!event.isPrimary || event.button !== 0 || event.pointerType==="touch") return;
      clear();
      suppressClick.current = "";
      const button=event.currentTarget;
      const group=button.closest<HTMLElement>("[data-editor-group]");
      const layout=group?.parentElement;
      if (!layout?.classList.contains("editor-group-layout")) return;
      const seat=group?.dataset.editorGroup==="main" ? "side" : "main";
      const destination=layout.querySelector<HTMLElement>(`:scope > [data-editor-group="${seat}"]`);
      if (!destination) return;
      try { button.setPointerCapture(event.pointerId); } catch { return; }
      pending.current={uid,id:event.pointerId,x:event.clientX,y:event.clientY,button,destination,seat,active:false};
    },
    onPointerMove(event) {
      const drag=pending.current;
      if (!drag || drag.id!==event.pointerId || drag.uid!==uid) return;
      if (event.pointerType==="mouse" && !(event.buttons&1)) {clear(event.pointerId);return;}
      if (!drag.active && Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<threshold) return;
      drag.active=true;
      suppressClick.current=uid;
      event.preventDefault();
      setDropSeat(atDestination(drag,event.clientX,event.clientY) ? drag.seat : null);
    },
    onPointerUp(event) {
      const drag=pending.current;
      if (!drag || drag.id!==event.pointerId || drag.uid!==uid) return;
      const moved=drag.active && atDestination(drag,event.clientX,event.clientY);
      clear(event.pointerId);
      if (drag.active) event.preventDefault();
      if (moved) onMove.current(drag.uid,drag.seat);
    },
    onPointerCancel:event=>clear(event.pointerId),
    onLostPointerCapture:event=>clear(event.pointerId),
    onKeyDown(event) {
      const drag=pending.current;
      if (event.key==="Escape" && drag?.uid===uid) {
        event.preventDefault();
        clear(drag.id);
      }
    },
    onClickCapture(event) {
      if (event.detail!==0 && suppressClick.current===uid) {
        suppressClick.current="";
        event.preventDefault();
        event.stopPropagation();
      }
    },
  }),[clear]);

  return {dropSeat, dragTab:enabled ? dragTab : undefined};
}

function atDestination(drag:Gesture,x:number,y:number) {
  const node=drag.button.ownerDocument.elementFromPoint(x,y);
  return drag.button.isConnected && drag.destination.isConnected && !!node && drag.destination.contains(node);
}

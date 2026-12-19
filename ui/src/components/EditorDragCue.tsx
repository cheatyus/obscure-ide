import { useSyncExternalStore, type ReactNode } from "react";
import { DragPreview } from "./DragPreview";

type DragPoint={x:number;y:number};
export function createEditorDragTrace() {
  const listeners=new Set<()=>void>();
  let point:DragPoint|null=null;
  return {
    subscribe(listener:()=>void) {listeners.add(listener);return ()=>listeners.delete(listener);},
    read:()=>point,
    move(next:DragPoint|null) {
      if(point?.x===next?.x && point?.y===next?.y)return;
      point=next;
      listeners.forEach(listener=>listener());
    },
  };
}
export type EditorDragTrace=ReturnType<typeof createEditorDragTrace>;

/** A moving pointer should repaint the carried chip, not every editor and tab. */
export function EditorDragCue({trace,label,detail,icon,allowed}:{
  trace:EditorDragTrace;
  label:string;
  detail?:string;
  icon?:ReactNode;
  allowed:boolean;
}) {
  const point=useSyncExternalStore(trace.subscribe,trace.read);
  return <DragPreview point={label ? point : null} label={label} detail={detail}
    icon={icon} kind="editor" allowed={allowed}/>;
}

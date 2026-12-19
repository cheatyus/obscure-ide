import { useSyncExternalStore, type ReactNode } from "react";
import { ArrowDownToLine, ArrowLeftToLine, ArrowRightToLine, ArrowUpToLine, Layers2, Move } from "lucide-react";
import { DragPreview } from "./DragPreview";
import "./editor-drag-cue.css";

const intentIcons = {
  idle: Move, unchanged: Move, before: ArrowLeftToLine, after: ArrowRightToLine,
  left: ArrowLeftToLine, right: ArrowRightToLine, top: ArrowUpToLine, bottom: ArrowDownToLine, center: Layers2,
};
export type EditorDragIntent = keyof typeof intentIcons;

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
export function EditorDragCue({trace,label,detail,subtitle,icon,dirty,intent}:{
  trace:EditorDragTrace;
  label:string;
  detail:string;
  subtitle?:string;
  icon:ReactNode;
  dirty?:boolean;
  intent:EditorDragIntent;
}) {
  const point=useSyncExternalStore(trace.subscribe,trace.read);
  const IntentIcon=intentIcons[intent];
  const allowed=intent!=="idle" && intent!=="unchanged";
  // The portal never intercepts hits; the card starts below the real strip,
  // not over the destination label, even when the UI scale changes.
  const strip=point && document.elementFromPoint(point.x,point.y)?.closest(".tab-strip");
  const offsetY=point && strip ? Math.max(12,strip.getBoundingClientRect().bottom-point.y+6) : 12;
  return <DragPreview point={label ? point : null} label={label} kind="editor" offsetY={offsetY}
    allowed={allowed || undefined} content={
      <div className="editor-drag-card" data-editor-drag-intent={intent}>
        <div className="editor-drag-document">
          <span className="editor-drag-file-glyph">{icon}</span>
          <div className="editor-drag-name">
            <bdi data-editor-drag-label>{label}</bdi>
            {subtitle && <bdi className="editor-drag-subtitle">{subtitle}</bdi>}
          </div>
          {dirty && <i className="editor-drag-unsaved" />}
        </div>
        <div className="editor-drag-destination" data-editor-drag-destination>
          <IntentIcon size={13} strokeWidth={1.75} />
          <bdi>{detail}</bdi>
        </div>
      </div>
    }/>;
}

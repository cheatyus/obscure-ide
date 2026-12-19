import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ArrowRight, Ban, Move } from "lucide-react";
import { createPortal } from "react-dom";
import "./drag-preview.css";

export type DragPreviewPoint = {x:number; y:number};
export type DragPreviewProps = {
  point:DragPreviewPoint | null;
  label:string;
  detail?:string;
  icon?:ReactNode;
  kind?:"editor"|"explorer"|"tool";
  allowed?:boolean;
  content?:ReactNode;
  offsetY?:number;
};
const edge=7;
function place(pointer:number,size:number,viewport:number,offset:number) {
  const near=pointer+offset+size+edge>viewport ? pointer-offset-size : pointer+offset;
  return Math.round(Math.max(edge,Math.min(near,viewport-size-edge)));
}

/** Visual feedback only: never the hit target, drag payload or source of truth. */
export function DragPreview({point,label,detail,icon,kind,allowed,content,offsetY=12}:DragPreviewProps) {
  const preview=useRef<HTMLDivElement|null>(null);
  const [size,setSize]=useState({w:0,h:0});
  const visible=point!==null;
  useLayoutEffect(()=>{
    const node=preview.current;
    if(!visible||!node)return;
    const update=()=>{
      const rect=node.getBoundingClientRect();
      setSize(value=>value.w===rect.width&&value.h===rect.height?value:{w:rect.width,h:rect.height});
    };
    const resize=new ResizeObserver(update);
    resize.observe(node);
    update();
    return ()=>resize.disconnect();
  },[visible]);
  if(!point)return null;
  const x=place(point.x,size.w,window.innerWidth,19),y=place(point.y,size.h,window.innerHeight,offsetY);
  // Preserve the extension when a long filename has to be elided. Generic
  // tool/group names and dotfiles still read as one intact label.
  const extension=(kind==="explorer" || kind==="editor") ? label.match(/[^./]([.][a-z0-9+_-]{1,8})$/i)?.[1] : undefined;
  return createPortal(<div aria-hidden="true" data-drag-preview={kind||"generic"}
    data-drag-allowed={allowed===undefined?undefined:String(allowed)} className="obscure-drag-preview"
    ref={preview} style={{transform:`translate3d(${x}px, ${y}px, 0)`}}>
    {content ?? <div className="obscure-drag-preview-card">
      <span className="obscure-drag-preview-icon">{icon||<Move size={15}/>}</span>
      <div className="obscure-drag-preview-copy">
        <strong className="obscure-drag-preview-label">
          <span>{extension ? label.slice(0,-extension.length) : label}</span>{extension&&<span className="obscure-drag-preview-ext">{extension}</span>}
        </strong>
        {detail&&<span className="obscure-drag-preview-detail">
          {allowed===true ? <ArrowRight size={11}/> : allowed===false ? <Ban size={11}/> : null}
          <span>{detail}</span>
        </span>}
      </div>
    </div>}
  </div>,document.body);
}

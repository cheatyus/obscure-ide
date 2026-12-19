import { Fragment, useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { useI18n } from "../i18n";
import { minimumGroupExtent, type GridNode, type GroupId } from "../editor-layout-tree";
import { useFrameValue } from "./useFrameValue";

type Branch = Extract<GridNode,{kind:"split"}>;
type Props = {
  node:GridNode;
  renderGroup:(id:GroupId)=>ReactNode;
  resize:(id:string,sizes:readonly number[])=>void;
  persist:()=>void;
};
export function EditorGrid({node,renderGroup,resize,persist}:Props) {
  if (node.kind==="group") return <>{renderGroup(node.id)}</>;
  return <Split node={node} renderGroup={renderGroup} resize={resize} persist={persist}/>;
}

function Split({node,renderGroup,resize,persist}:Omit<Props,"node">&{node:Branch}) {
  const host=useRef<HTMLDivElement>(null);
  const columns = node.axis==="columns";
  const sum = node.sizes.reduce((a,b)=>a+b,0) || 1;
  const tracks = node.sizes.map(w=>`minmax(0,${w}fr)`).join(" ");
  let offset=0;
  return <div className="editor-grid-branch" ref={host} data-grid-split={node.id} data-axis={node.axis}
    style={columns ? {gridTemplateColumns:tracks} : {gridTemplateRows:tracks}}>
    {node.children.map((child,i)=>{
      offset+=node.sizes[i]/sum;
      return <Fragment key={child.id}>
        <div className="editor-grid-cell"><EditorGrid node={child} renderGroup={renderGroup} resize={resize} persist={persist}/></div>
        {i+1<node.children.length && <GridSash axis={node.axis} node={node} index={i}
          offset={offset} host={host} resize={sizes=>resize(node.id,sizes)} persist={persist}/>}
      </Fragment>;
    })}
  </div>;
}

function GridSash({axis,node,index,offset,host,resize,persist}:{
  axis:Branch["axis"]; node:Branch; index:number; offset:number;
  host:React.RefObject<HTMLDivElement|null>; resize:(sizes:readonly number[])=>void; persist:()=>void;
}) {
  const {t}=useI18n();
  const horizontal = axis==="columns";
  const drag = useRef<{id:number; at:number; size:number; weights:readonly number[]}|null>(null);
  const frame=useFrameValue((delta)=>{
    const start=drag.current;
    if(start)resize(adjusted(start.weights,start.size,delta));
  });
  const point=(e:PointerEvent)=>horizontal?e.clientX:e.clientY;
  const length=()=>{
    const box=host.current?.getBoundingClientRect();
    return box ? (horizontal?box.width:box.height) : 0;
  };
  function adjusted(weights:readonly number[], length:number, delta:number) {
    if(length<=0) return weights;
    const sum=weights.reduce((a,b)=>a+b,0);
    const total=weights[index]+weights[index+1];
    const floor=horizontal?150:100;
    const min=minimumGroupExtent(node.children[index],axis,floor), nextMin=minimumGroupExtent(node.children[index+1],axis,floor);
    const available=total/sum*length;
    // In a viewport too small for both preferred minima, keep both children
    // usable by shrinking the minima evenly; never generate zero-sized tracks.
    const compression=Math.min(1,available/(min+nextMin+1));
    const lo=Math.max(total*.01,min*compression*sum/length);
    const hi=Math.min(total*.99,total-nextMin*compression*sum/length);
    const value = Math.min(Math.max(lo,hi),Math.max(Math.min(lo,hi),weights[index]+delta*sum/length));
    return weights.map((weight,i)=>i===index?value:i===index+1?total-value:weight);
  }
  function begin(e:PointerEvent<HTMLDivElement>) {
    if(e.button!==0 || !e.isPrimary) return;
    const size=length();
    if(!size) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.focus({preventScroll:true});
    drag.current={id:e.pointerId,at:point(e),size,weights:node.sizes};
    e.currentTarget.dataset.resizing="true";
    e.preventDefault();
  }
  function move(e:PointerEvent<HTMLDivElement>) {
    const start=drag.current;
    if(start?.id===e.pointerId) frame.queue(point(e)-start.at);
  }
  function end(e:PointerEvent<HTMLDivElement>) {
    const start=drag.current;
    if(start?.id!==e.pointerId) return;
    if(e.type==="pointerup") {
      move(e);
      frame.flush();
      persist();
    } else {
      drag.current=null;
      frame.flush();
      resize(start.weights);
    }
    drag.current=null;
    delete e.currentTarget.dataset.resizing;
  }
  function key(e:KeyboardEvent<HTMLDivElement>) {
    const min=horizontal?"ArrowLeft":"ArrowUp", max=horizontal?"ArrowRight":"ArrowDown";
    const step=e.shiftKey?34:12, size=length();
    if(e.key===min || e.key===max || e.key==="Home" || e.key==="End") {
      e.preventDefault();
      resize(adjusted(node.sizes,size,e.key===min?-step:e.key===max?step:e.key==="Home"?-size:size));
      persist();
    }
  }
  function equalize() {
    const sum=node.sizes.reduce((a,b)=>a+b,0);
    const half=(node.sizes[index]+node.sizes[index+1])/2;
    const size=length();
    resize(adjusted(node.sizes,size,(half-node.sizes[index])/sum*size));
    persist();
  }
  const instructions=t(horizontal ? "Arraste ou use ← e → para ajustar os grupos" : "Arraste ou use ↑ e ↓ para ajustar os grupos");
  return <div className="editor-grid-sash" tabIndex={0} role="separator"
    aria-label={t("Redimensionar grupos de editores")} aria-description={instructions} title={instructions}
    aria-orientation={horizontal?"vertical":"horizontal"} aria-valuemin={0} aria-valuemax={100}
    aria-valuenow={Math.round(offset*100)}
    style={horizontal?{insetInlineStart:offset*100+"%"}:{insetBlockStart:offset*100+"%"}}
    onPointerDown={begin} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
    onLostPointerCapture={end} onKeyDown={key} onDoubleClick={equalize}>
    <span className="editor-grid-sash-grip" aria-hidden="true"/>
  </div>;
}

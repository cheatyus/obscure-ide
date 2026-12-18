import "./window-resize.css";

const edges = ["top","right","bottom","left","top-left","top-right","bottom-left","bottom-right"] as const;

export function WindowResize({enabled, begin}: {enabled:boolean;begin:()=>void}) {
  if (!enabled) return null;
  return <div className="obscure-window-resize" aria-hidden="true">
    {edges.map(edge=><div className={"window-resize-zone "+edge} key={edge} data-resize-edge={edge}
      onPointerDown={e=>{
        if(e.pointerType!=="mouse"||e.button!==0)return;
        e.preventDefault();e.stopPropagation();begin();
      }}/>)}
  </div>;
}

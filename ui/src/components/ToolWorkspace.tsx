import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { LayoutGroup, m, useReducedMotion } from "motion/react";
import { GripVertical, Move, PanelBottom } from "lucide-react";
import { useI18n } from "../i18n";
import {
  locateToolView, moveToolGroup, moveToolView, resizeToolSplit, toolRegions, toolViews,
  type ToolDropMode, type ToolDropTarget, type ToolLayout, type ToolNode, type ToolGroup, type ToolRegion, type ToolViewId,
} from "../tool-layout";
import { ContextMenu, type MenuAction } from "./ContextMenu";
import { LayoutDivider } from "./LayoutDivider";
import { DragPreview, type DragPreviewPoint } from "./DragPreview";
import type { PanelRect } from "./workbench-fit";
import "./tool-workspace.css";

export const toolLabels: Record<ToolViewId,string> = {
  explorer:"Explorador", extensions:"Extensões", outline:"Estrutura", timeline:"Linha do tempo",
  problems:"Problemas", output:"Saída", debug:"Console de depuração", terminal:"Terminal", ports:"Portas",
};
const regions: Record<ToolRegion,string> = {primary:"Barra lateral principal",secondary:"Barra lateral secundária",panel:"Painel"};
const modes: Record<ToolDropMode,string> = {
  join:"Juntar às abas", left:"Dividir à esquerda", right:"Dividir à direita", top:"Dividir acima", bottom:"Dividir abaixo",
};
const edges: readonly ToolDropMode[]=["left","right","top","bottom"];
type DockBelow = { belowEditor:true };
const below: DockBelow = {belowEditor:true};
type DropHit = ToolDropTarget | DockBelow;
const isBelow = (target:DropHit|null): target is DockBelow => !!target && "belowEditor" in target;
const sameTarget = (a:DropHit|null,b:DropHit|null) =>
  isBelow(a) || isBelow(b) ? isBelow(a) && isBelow(b) :
    a?.region === b?.region && a?.group === b?.group && a?.mode === b?.mode && a?.before === b?.before;
type DragSource = { view:ToolViewId; group?:never } | { group:string; view?:never };
type GripGesture = { source:DragSource; id:number; x:number; y:number; node:HTMLButtonElement; started:boolean };

export function toolGroups(node:ToolNode|null):ToolGroup[] {
  return !node ? [] : node.kind==="group" ? [node] : [...toolGroups(node.first),...toolGroups(node.second)];
}

export function useToolWorkspace(layout: ToolLayout, commit: (value:ToolLayout)=>void, reveal: (region:ToolRegion)=>void,
  activeProfile: string, enabled: boolean, dockTerminalBelow: () => void) {
  const [hosts] = useState(() => {
    const elements = new Map<ToolViewId,HTMLDivElement>();
    for (const view of toolViews) {
      const host=document.createElement("div");
      host.className="tool-view-host";
      host.dataset.toolContent=view;
      elements.set(view,host);
    }
    return elements;
  });
  const [active,setActive]=useState<Record<string,ToolViewId>>({"tools-main":"terminal"});
  const [focus,setFocus]=useState<ToolViewId | null>(null);
  const [source,setSource]=useState<DragSource | null>(null);
  const [preview,setPreview]=useState<DropHit | null>(null);
  const [point,setPoint]=useState<DragPreviewPoint | null>(null);
  const [menu,setMenu]=useState<{source:DragSource;anchor:HTMLElement}|null>(null);
  const gesture=useRef<GripGesture|null>(null), suppressed=useRef(false);

  function activate(view:ToolViewId,{revealRegion=false,sendFocus=false}: {revealRegion?:boolean;sendFocus?:boolean}={},
    placements=layout) {
    const here=locateToolView(placements,view);
    if(!here) return;
    setActive(previous=>previous[here.group.id]===view?previous:{...previous,[here.group.id]:view});
    if(revealRegion) reveal(here.region);
    if(sendFocus) setFocus(view);
  }
  function activeIn(group:ToolGroup) {
    const remembered=active[group.id];
    return group.views.includes(remembered)?remembered:group.views[0];
  }
  function moved(from:DragSource,to:ToolDropTarget) {
    return from.view ? moveToolView(layout,from.view,to) : moveToolGroup(layout,from.group,to);
  }
  function apply(from:DragSource,to:ToolDropTarget) {
    if(!enabled) return;
    const next=moved(from,to);
    if(next===layout) return;
    const original=from.group ? toolRegions.flatMap(region=>toolGroups(layout.regions[region]))
      .find(group=>group.id===from.group) : undefined;
    const view=from.view ?? (original && activeIn(original));
    if(!view) return;
    const here=locateToolView(next,view);
    if(!here) return;
    commit(next);
    setActive(previous=>({...previous,[here.group.id]:view}));
    setFocus(view);
    reveal(here.region);
  }
  function end() {
    const current=gesture.current;
    gesture.current=null;
    setSource(null);setPreview(null);setPoint(null);
    if(current?.started) suppressed.current=true;
    if(current?.node.hasPointerCapture(current.id)) current.node.releasePointerCapture(current.id);
  }
  useLayoutEffect(()=>{
    // A shortcut may hide the source region while a pointer is captured.
    // The old button cannot dispatch lostcapture once it is unmounted.
    if(gesture.current && !gesture.current.node.isConnected)end();
  });
  useEffect(() => {
    const escape=(event:globalThis.KeyboardEvent)=>{
      if(event.key==="Escape"&&gesture.current){
        event.preventDefault();event.stopPropagation();end();
      }
    };
    window.addEventListener("keydown",escape,true);window.addEventListener("blur",end);
    return ()=>{
      window.removeEventListener("keydown",escape,true);window.removeEventListener("blur",end);
      const current=gesture.current;
      gesture.current=null;
      if(current?.node.hasPointerCapture(current.id)) current.node.releasePointerCapture(current.id);
    };
  },[]);
  useEffect(()=>{end();setMenu(null);setActive({"tools-main":"terminal"});setFocus(null);},[activeProfile]);
  useEffect(()=>{if(!enabled)end();},[enabled]);

  function targetAt(x:number,y:number, from:DragSource):DropHit|null {
    const element=document.elementFromPoint(x,y);
    if(from.view==="terminal" && element?.closest("[data-tool-dock-below-editor]"))return below;
    const target=element?.closest<HTMLElement>("[data-tool-drop]");
    const region=toolRegions.find(item=>item===target?.dataset.toolRegion);
    const mode=(["join",...edges] as const).find(item=>item===target?.dataset.toolDrop);
    if(!target || !region || !mode) return null;
    const before=toolViews.find(item=>item===target.dataset.toolBefore);
    const drop={region,group:target.dataset.toolGroup||undefined,mode,before};
    return moved(from,drop)===layout ? null : drop;
  }
  function grip(from:DragSource, pick?:()=>void) {
    return {
      onPointerDown(event:PointerEvent<HTMLButtonElement>) {
        if(!enabled||!event.isPrimary||event.button!==0||gesture.current) return;
        const node=event.currentTarget;
        suppressed.current=false;
        gesture.current={source:from,id:event.pointerId,x:event.clientX,y:event.clientY,node,started:false};
        node.setPointerCapture(event.pointerId);
      },
      onPointerMove(event:PointerEvent<HTMLButtonElement>) {
        const current=gesture.current;
        if(current?.id!==event.pointerId)return;
        if(!current.started){
          if(Math.hypot(event.clientX-current.x,event.clientY-current.y)<6)return;
          current.started=true;setSource(from);setMenu(null);
        }
        event.preventDefault();
        setPoint({x:event.clientX,y:event.clientY});
        const next=targetAt(event.clientX,event.clientY,current.source);
        setPreview(previous=>sameTarget(previous,next)?previous:next);
      },
      onPointerUp(event:PointerEvent<HTMLButtonElement>) {
        const current=gesture.current;
        if(current?.id!==event.pointerId)return;
        const next=current.started?targetAt(event.clientX,event.clientY,current.source):null;
        end();
        if(isBelow(next)) dockTerminalBelow();
        else if(next)apply(current.source,next);
      },
      onPointerCancel(event:PointerEvent<HTMLButtonElement>){if(gesture.current?.id===event.pointerId)end();},
      onLostPointerCapture(event:PointerEvent<HTMLButtonElement>){if(gesture.current?.id===event.pointerId)end();},
      onClick(event:MouseEvent<HTMLButtonElement>){
        if(event.detail>0&&suppressed.current){suppressed.current=false;event.preventDefault();return;}
        if(pick)pick();else setMenu({source:from,anchor:event.currentTarget});
      },
      onContextMenu(event:MouseEvent<HTMLButtonElement>){
        event.preventDefault();event.stopPropagation();setMenu({source:from,anchor:event.currentTarget});
      },
      onKeyDown(event:KeyboardEvent<HTMLButtonElement>){
        if(event.key==="ContextMenu"||(event.key==="F10"&&event.shiftKey)){
          event.preventDefault();event.stopPropagation();setMenu({source:from,anchor:event.currentTarget});
        }
      },
    };
  }
  return {layout,hosts,activeIn,activate,focus,setFocus,source,preview,point,grip,menu,setMenu,moved,apply,dockTerminalBelow,
    resize(region:ToolRegion,id:string,ratio:number) {
      const next=resizeToolSplit(layout,region,id,ratio);
      if(enabled&&next!==layout)commit(next);
    },
  };
}
export type ToolWorkbench = ReturnType<typeof useToolWorkspace>;

export function ToolSurface({view,tools,children}:{view:ToolViewId;tools:ToolWorkbench;children:ReactNode}) {
  return createPortal(children,tools.hosts.get(view)!,view);
}

export function ToolTitleGrip({view,tools,children}:{view:ToolViewId;tools:ToolWorkbench;children:ReactNode}) {
  const {t}=useI18n();
  const label=t("Mover visão: {view}",{view:t(toolLabels[view])});
  return <button type="button" className="tool-title-grip" data-tool-drag={view}
    title={label} aria-label={label} {...tools.grip({view})}>{children}</button>;
}

const attrs = (tools:ToolWorkbench,target:ToolDropTarget) => ({
  "data-tool-drop":target.mode,"data-tool-region":target.region,"data-tool-group":target.group,
  "data-tool-before":target.before,"data-tool-preview":sameTarget(tools.preview,target)||undefined,
});

export function ToolTabs({tools,group,region,onSelect,counters={},hideGroupGrip=false,end}:{
  tools:ToolWorkbench;group:ToolGroup;region:ToolRegion;onSelect?:(view:ToolViewId)=>void;
  counters?:Partial<Record<ToolViewId,number>>; hideGroupGrip?:boolean; end?:ReactNode;
}){
  const {t}=useI18n();
  const groupId=useId();
  const reduced=useReducedMotion();
  const active=tools.activeIn(group);
  const strip=useRef<HTMLDivElement>(null);
  function select(view:ToolViewId){tools.activate(view);onSelect?.(view);}
  function keyboard(event:KeyboardEvent<HTMLDivElement>){
    const index=group.views.indexOf(active), length=group.views.length;
    const i=event.key==="Home"?0:event.key==="End"?length-1:event.key==="ArrowLeft"?(index+length-1)%length:
      event.key==="ArrowRight"?(index+1)%length:null;
    if(i===null)return;
    event.preventDefault();event.stopPropagation();select(group.views[i]);
    strip.current?.querySelectorAll<HTMLButtonElement>("[role=tab]")[i]?.focus();
  }
  useLayoutEffect(()=>{
    const viewport=strip.current;
    if(!viewport)return;
    const reveal=()=>{
      const item=viewport.querySelector<HTMLElement>(`[data-tool-tab="${active}"]`);
      if(!item)return;
      const outer=viewport.getBoundingClientRect(), inner=item.getBoundingClientRect();
      if(inner.left<outer.left || inner.width>outer.width)
        viewport.scrollLeft += Math.floor(inner.left-outer.left);
      else if(inner.right>outer.right)
        viewport.scrollLeft += Math.ceil(inner.right-outer.right);
    };
    reveal();
    const size=new ResizeObserver(reveal);
    size.observe(viewport);
    return ()=>size.disconnect();
  },[active,group.views.join("|")]);
  useLayoutEffect(()=>{
    if(!tools.focus||!group.views.includes(tools.focus))return;
    const button=strip.current?.querySelector<HTMLButtonElement>(`[data-tool-tab="${tools.focus}"]`);
    if(button?.getClientRects().length){button.focus({preventScroll:true});tools.setFocus(null);}
  },[tools.focus,group]);
  return <div className="tool-strip">
    <LayoutGroup id={`obs-tool-tabs-${groupId}`}>
      <div role="tablist" className="wb-tabs tool-tabs" ref={strip} onKeyDown={keyboard}
        aria-label={t(region==="panel"?"Ferramentas do painel":regions[region])}>
        {group.views.map(view=><button type="button" className="tool-tab" role="tab"
          key={view} id={`workbench-tool-${view}`} data-tool-tab={view} data-tool-drag={view}
          aria-controls={`workbench-content-${view}`} aria-selected={active===view} tabIndex={active===view?0:-1}
          title={t(toolLabels[view])} {...attrs(tools,{region,group:group.id,mode:"join",before:view})}
          {...tools.grip({view},()=>select(view))}>
          {active===view && (
            <m.span
              layoutId="obs-tool-tab-indicator"
              className="obs-tool-tab-indicator"
              aria-hidden="true"
              transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 480, damping: 24, mass: 0.65 }}
            />
          )}
          <span className="tool-tab-text">{t(toolLabels[view])}</span>
          {!!counters[view]&&<span className="wb-count tabular-nums" aria-label={String(counters[view])}>{counters[view]}</span>}
        </button>)}
      </div>
    </LayoutGroup>
    {!hideGroupGrip && <button type="button" className="wb-icon-button tool-group-grip" title={t("Mover grupo de ferramentas")}
      aria-label={t("Mover grupo de ferramentas")} data-tool-group-grip={group.id} {...tools.grip({group:group.id})}>
      <GripVertical size={13} aria-hidden="true"/>
    </button>}
    {end}
  </div>;
}

function ToolLeaf({tools,group,region,hideTabs=false,onSelect,counters,end}:{
  tools:ToolWorkbench;group:ToolGroup;region:ToolRegion;hideTabs?:boolean;onSelect?:(view:ToolViewId)=>void;
  counters?:Partial<Record<ToolViewId,number>>; end?:ReactNode;
}) {
  const {t}=useI18n();
  const active=tools.activeIn(group), leaf=useRef<HTMLDivElement>(null);
  const [bounds,setBounds]=useState({x:0,y:0});
  useLayoutEffect(()=>{
    const node=leaf.current;
    if(!node)return;
    function measure(){
      if(!node)return;
      const x=node.clientWidth,y=node.clientHeight;
      setBounds(previous=>previous.x===x&&previous.y===y?previous:{x,y});
    }
    measure();
    let raf=0;
    const observer=new ResizeObserver(()=>{
      if(raf) cancelAnimationFrame(raf);
      raf=requestAnimationFrame(()=>{raf=0;measure();});
    });
    observer.observe(node);
    return ()=>{if(raf) cancelAnimationFrame(raf);observer.disconnect();};
  },[]);
  return <div className="tool-group" data-tool-container={group.id} ref={leaf}>
    {!hideTabs && <ToolTabs tools={tools} group={group} region={region} onSelect={onSelect} counters={counters} end={end}/>}
    <div className="tool-group-body">
      {group.views.map(view=><ToolSlot key={view} view={view} tools={tools} hidden={view!==active} />)}
      {tools.source && <div className="tool-drop-zones" aria-hidden="true">
        {(["join",...edges] as const).filter(mode=>(mode==="join" || ((mode==="left"||mode==="right")?bounds.x>=235:bounds.y>=130))
          && tools.moved(tools.source!,{region,group:group.id,mode})!==tools.layout)
          .map(mode=><div key={mode} {...attrs(tools,{region,group:group.id,mode})}>{t(modes[mode])}</div>)}
      </div>}
    </div>
  </div>;
}

function ToolSlot({view,tools,hidden}:{view:ToolViewId;tools:ToolWorkbench;hidden:boolean}) {
  const {t}=useI18n();
  const node=useRef<HTMLDivElement>(null);
  const host=tools.hosts.get(view)!;
  useLayoutEffect(()=>{
    if(hidden)return;
    const slot=node.current;
    if(!slot)return;
    const previouslyFocused=document.activeElement;
    if(host.parentElement!==slot)slot.append(host);
    if(previouslyFocused instanceof HTMLElement && host.contains(previouslyFocused))previouslyFocused.focus({preventScroll:true});
    return ()=>{if(host.parentElement===slot)host.remove();};
  },[host,hidden]);
  return <div ref={node} className="tool-slot" data-tool-slot={view} role="tabpanel"
    id={`workbench-content-${view}`} aria-label={t(toolLabels[view])}
    aria-labelledby={`workbench-tool-${view}`} hidden={hidden}/>;
}

function ToolFork({tools,region,node,onSelect,counters}:{tools:ToolWorkbench;region:ToolRegion;
  node:Extract<ToolNode,{kind:"split"}>;onSelect?:(view:ToolViewId)=>void;counters?:Partial<Record<ToolViewId,number>>;
}){
  const {t}=useI18n();
  const box=useRef<HTMLDivElement>(null);
  const [effective,setEffective]=useState({axis:node.axis,size:0});
  const [preview,show]=useState<number|null>(null);
  useLayoutEffect(()=>{
    const el=box.current;
    if(!el)return;
    const measure=()=>{
      // At narrow widths keep each side usable; do not save the fallback.
      const axis=node.axis==="columns"&&el.clientWidth<235?"rows":node.axis;
      const size=Math.max(0,(axis==="columns"?el.clientWidth:el.clientHeight)-6);
      setEffective(previous=>previous.axis===axis&&previous.size===size?previous:{axis,size});
    };
    measure();
    let raf=0;
    const observer=new ResizeObserver(()=>{
      if(raf) cancelAnimationFrame(raf);
      raf=requestAnimationFrame(()=>{raf=0;measure();});
    });
    observer.observe(el);
    return ()=>{if(raf) cancelAnimationFrame(raf);observer.disconnect();};
  },[node.axis]);
  const {axis,size}=effective, min=Math.ceil(size*.15), max=Math.max(min,Math.floor(size*.85));
  const value=Math.max(min,Math.min(max,Math.round(size*node.ratio)));
  return <div ref={box} className="tool-split" data-tool-split={node.id} data-tool-axis={axis}>
    <div className="tool-split-first" style={{flex:`0 0 ${preview??value}px`}}>
      <ToolTree tools={tools} region={region} node={node.first} onSelect={onSelect} counters={counters}/>
    </div>
    <LayoutDivider className="tool-split-divider" label={t("Redimensionar grupo de ferramentas")}
      direction={axis==="columns"?"vertical":"horizontal"} value={preview??value} min={min} max={max}
      preview={show} finish={(px)=>{if(px!==undefined&&size)tools.resize(region,node.id,px/size);show(null);}}/>
    <div className="tool-split-second">
      <ToolTree tools={tools} region={region} node={node.second} onSelect={onSelect} counters={counters}/>
    </div>
  </div>;
}

export function ToolTree({tools,node,region,hideRootTabs=false,onSelect,counters,end}:{
  tools:ToolWorkbench;node:ToolNode|null;region:ToolRegion;hideRootTabs?:boolean;
  onSelect?:(view:ToolViewId)=>void;counters?:Partial<Record<ToolViewId,number>>;end?:ReactNode;
}){
  const {t}=useI18n();
  if(node?.kind==="group") return <ToolLeaf key={node.id} tools={tools} region={region}
    group={node} hideTabs={hideRootTabs} onSelect={onSelect} counters={counters} end={end}/>;
  // A region without a root tabstrip still needs one stable close action,
  // independent of which groups/views happen to be docked there.
  return <>
    {end && <div className="sidebar-tool-actions">{end}</div>}
    {node ? <ToolFork key={node.id} tools={tools} region={region} node={node} onSelect={onSelect} counters={counters}/> :
      <div className="tool-region-empty" {...(tools.source ? attrs(tools,{region,mode:"join"}) : {})}>
        {t(tools.source?"Solte a ferramenta aqui":"Nenhuma ferramenta nesta região")}
      </div>}
  </>;
}

export function HiddenToolTargets({tools,hidden}:{tools:ToolWorkbench;hidden:readonly ToolRegion[]}) {
  const {t}=useI18n();
  if(!tools.source||!hidden.length)return null;
  return <div className="tool-hidden-targets" aria-hidden="true">
    {hidden.map(region=>{
      const group=toolGroups(tools.layout.regions[region])[0];
      const target:ToolDropTarget={region,group:group?.id,mode:"join"};
      return tools.moved(tools.source!,target)===tools.layout?null:
        <span key={region} {...attrs(tools,target)}>{t(regions[region])}</span>;
    })}
  </div>;
}

export function TerminalBelowTarget({tools,inset=0}:{tools:ToolWorkbench;inset?:number}) {
  const {t}=useI18n();
  if(tools.source?.view!=="terminal") return null;
  return <div className="terminal-below-target" data-tool-dock-below-editor=""
    data-tool-preview={isBelow(tools.preview)||undefined} style={{insetInlineEnd:inset}} aria-hidden="true">
    <PanelBottom size={14}/> {t("Acoplar abaixo do editor")}
  </div>;
}

export function TerminalBelowPreview({tools,rect}:{tools:ToolWorkbench;rect:PanelRect}) {
  return isBelow(tools.preview) && <div className="terminal-below-preview"
    data-tool-dock-footprint="" style={rect} aria-hidden="true"/>;
}

export function ToolDragPreview({tools}:{tools:ToolWorkbench}) {
  const {t}=useI18n();
  const view=tools.source?.view;
  return <DragPreview point={tools.point} kind="tool" allowed={!!tools.preview}
    label={t(view?toolLabels[view]:"Mover grupo de ferramentas")}
    detail={isBelow(tools.preview)?t("Acoplar abaixo do editor"):tools.preview?t(modes[tools.preview.mode]):undefined}/>;
}

export function ToolDestinationMenu({tools}:{tools:ToolWorkbench}) {
  const {t}=useI18n();
  if(!tools.menu)return null;
  const {source,anchor}=tools.menu;
  const options:MenuAction[]=toolRegions.map(region=>{
    const groups=toolGroups(tools.layout.regions[region]);
    const list=groups.length?groups:[undefined];
    const choices=list.flatMap((group,index)=>{
      const actions:MenuAction[]=[];
      for(const mode of (group ? ["join",...edges] as const : ["join"] as const)){
        const target:ToolDropTarget={region,group:group?.id,mode};
        if(tools.moved(source,target)!==tools.layout)
          actions.push({label:t(modes[mode]),run:()=>tools.apply(source,target)});
      }
      return !actions.length ? [] : list.length===1 ? actions :
        [{label:t("Grupo {number}: {view}",{number:index+1,view:t(toolLabels[group!.views[0]])}),children:actions}];
    });
    return {label:t(regions[region]),icon:Move,disabled:!choices.length,children:choices};
  });
  if(source.view==="terminal") options.unshift({
    label:t("Acoplar abaixo do editor"),run:tools.dockTerminalBelow,icon:PanelBottom,group:t("Painel"),
  });
  return <ContextMenu title={t("Mover ferramenta para…")} position={{anchor}} actions={options}
    dismiss={()=>tools.setMenu(null)} kind="overflow"/>;
}

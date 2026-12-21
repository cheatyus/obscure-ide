import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { LayoutGroup } from "motion/react";
import { EditorFileTab } from "./EditorFileTab";
import type { Tab } from "../bridge";
import type { EditorTabDrag } from "./useEditorTabPointerDrag";

export function EditorGroupTabStrip({tabs, active, label, activate, close, trailing, tools, drag, insertion, carrying}: {
  tabs: readonly Tab[];
  active: string;
  label: string;
  activate: (uid:string)=>void;
  close: (uid:string)=>void;
  trailing?: ReactNode;
  tools?: ReactNode;
  drag?: EditorTabDrag;
  carrying?:string;
  insertion?:{uid:string;side:"before"|"after"};
}) {
  const scroller=useRef<HTMLDivElement>(null);
  const stripId=useId();
  const membership=tabs.map(tab=>tab.uid).join("|");
  useLayoutEffect(()=>{
    const list=scroller.current;
    if(!list)return;
    function reveal() {
      if(!list)return;
      const tab=list.querySelector('[aria-selected="true"]')?.closest(".tab");
      if(!tab)return;
      const view=list.getBoundingClientRect(),item=tab.getBoundingClientRect();
      if(item.right>view.right)list.scrollLeft+=Math.ceil(item.right-view.right);
      else if(item.left<view.left&&item.width<=view.width)list.scrollLeft+=Math.floor(item.left-view.left);
    }
    reveal();
    const resize=new ResizeObserver(reveal);
    resize.observe(list);
    return ()=>resize.disconnect();
  },[active,membership,trailing!==undefined]);
  return <div className="tab-strip">
    <LayoutGroup id={`obs-tab-strip-${stripId}`}>
      <div className="tabs" ref={scroller} role="tablist" aria-label={label}>
        {tabs.map(tab=><EditorFileTab key={tab.uid} id={tab.uid} name={tab.name} selected={tab.uid===active}
          dirty={tab.text!==tab.saved} activate={activate} close={close} drag={drag} carrying={carrying===tab.uid}
          insert={insertion?.uid===tab.uid ? insertion.side : undefined}/>)}
        {trailing}
      </div>
    </LayoutGroup>
    {tools && <div className="editor-group-tools">{tools}</div>}
  </div>;
}

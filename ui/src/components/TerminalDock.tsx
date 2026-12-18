import { useLayoutEffect, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import "./terminal-dock.css";

/** Keep the same portal container when moving it, so React preserves the PTY store. */
export function TerminalDock({dock,editor,inEditor,children}:{
  dock:RefObject<HTMLDivElement|null>;
  editor:RefObject<HTMLDivElement|null>;
  inEditor:boolean;
  children:ReactNode;
}) {
  const [host] = useState(()=>{
    const node=document.createElement("div");
    node.className="terminal-portal-host";
    return node;
  });
  useLayoutEffect(()=>{
    const slot=(inEditor?editor:dock).current;
    if (!slot || host.parentElement === slot) return;
    const focused=document.activeElement;
    slot.append(host);
    if (focused instanceof HTMLElement && host.contains(focused)) focused.focus({preventScroll:true});
  },[dock,editor,inEditor,host]);
  useLayoutEffect(()=>()=>host.remove(),[host]);
  return createPortal(children,host);
}

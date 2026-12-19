import {useEffect,useId,useRef,useState,type KeyboardEvent} from "react";
import {Bookmark,Terminal} from "lucide-react";
import {useI18n} from "../i18n";
import type {AgentSkill} from "../agent-chat-state";

export function useChatSlashMenu({
  draft, skills, busy, write, pickSkill,
}:{
  draft:string; skills:AgentSkill[]; busy:boolean; write:(value:string)=>void;
  pickSkill:(id:string)=>void;
}) {
  const {t}=useI18n();
  const uid=useId();
  const list=useRef<HTMLDivElement>(null);
  const [dismissed,setDismissed]=useState<string>();
  const [selection,setSelection]=useState<{draft:string;index:number}>({draft:"",index:0});
  const raw=draft.trimStart();
  const take=raw.match(/^\/skill\s+(.*)$/iu);
  const filtered=take ? skills.filter(row=>row.label.normalize("NFC").toLocaleLowerCase()
    .includes(take[1].trim().normalize("NFC").toLocaleLowerCase())).slice(0,8) : [];
  const choices:{value:string;label:string;detail?:string}[]=take
    ? filtered.map(row=>({value:row.id,label:row.label,detail:row.description?.trim()}))
    : "/skill".startsWith(raw.toLowerCase()) && raw.startsWith("/") && !raw.includes("\n")
      ? [{value:"",label:"/skill",detail:t("Selecionar uma skill local")}] : [];
  const open=!busy && dismissed!==draft && choices.length>0;
  const index=selection.draft===draft ? Math.min(choices.length-1,selection.index) : 0;
  useEffect(()=>{
    if (dismissed!==undefined && dismissed!==draft) setDismissed(undefined);
  },[draft,dismissed]);
  useEffect(()=>{
    if (!open || !list.current) return;
    const menu=list.current;
    const item=menu.children[index];
    if (!item) return;
    const bounds=menu.getBoundingClientRect(), active=item.getBoundingClientRect();
    if (active.top<bounds.top) menu.scrollTop+=active.top-bounds.top;
    else if (active.bottom>bounds.bottom) menu.scrollTop+=active.bottom-bounds.bottom;
  },[draft,index,open]);
  function choose(value:string) {
    if (value) {
      pickSkill(value);
      setDismissed(draft);
    } else {
      write("/skill ");
    }
  }
  function onKey(event:KeyboardEvent<HTMLTextAreaElement>) {
    if (!open || event.nativeEvent.isComposing || event.keyCode===229) return false;
    if (event.key==="Escape") {
      event.preventDefault(); event.stopPropagation(); setDismissed(draft); return true;
    }
    if (event.key==="ArrowDown" || event.key==="ArrowUp") {
      event.preventDefault(); event.stopPropagation();
      const delta=event.key==="ArrowDown"?1:-1;
      setSelection({draft,index:(index+delta+choices.length)%choices.length});
      return true;
    }
    if (event.key==="Enter" && !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault(); event.stopPropagation(); choose(choices[index].value); return true;
    }
    return false;
  }
  return {
    onKey,
    props:{"aria-controls":open ? uid:undefined,"aria-activedescendant":open?uid+"-"+index:undefined,
      "aria-autocomplete":"list" as const},
    menu:open ? <div id={uid} ref={list} className="agent-chat-slash-menu" role="listbox" aria-label={t("Comandos disponíveis")}>
      {choices.map((row,i)=><button key={row.value} id={uid+"-"+i} role="option" type="button"
        tabIndex={-1} aria-selected={i===index} onPointerDown={event=>event.preventDefault()}
        onClick={()=>choose(row.value)}>
        {row.value
          ? <Bookmark size={14} strokeWidth={1.65} style={{flexShrink:0}} aria-hidden="true"/>
          : <Terminal size={14} strokeWidth={1.65} style={{flexShrink:0}} aria-hidden="true"/>}
        <bdi>{row.label}</bdi>{row.detail&&<small title={row.detail}>{row.detail}</small>}
      </button>)}
    </div> : null,
  };
}

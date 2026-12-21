import {useEffect,useId,useRef,useState,type KeyboardEvent} from "react";
import {Bookmark,ClipboardList,Lightbulb,Target,Terminal} from "lucide-react";
import {useI18n,type Locale} from "../i18n";
import type {AgentSkill} from "../agent-chat-state";

export type ChatSlashBuiltin = "plan"|"goal"|"advisor";

const builtinDetails:Record<Locale,Record<ChatSlashBuiltin,string>> = {
  "pt-BR":{plan:"Alterne entre Build e Plan.",goal:"Defina, veja ou limpe o objetivo desta conversa.",advisor:"Peça uma segunda opinião sobre a tarefa."},
  en:{plan:"Switch between Build and Plan.",goal:"Set, view or clear the goal for this chat.",advisor:"Get a second opinion on the task."},
  fr:{plan:"Alternez entre Build et Plan.",goal:"Définissez, affichez ou effacez l’objectif de cette conversation.",advisor:"Demandez un deuxième avis sur la tâche."},
  it:{plan:"Passa da Build a Plan e viceversa.",goal:"Imposta, mostra o cancella l’obiettivo della chat.",advisor:"Chiedi un secondo parere sull’attività."},
  ru:{plan:"Переключитесь между Build и Plan.",goal:"Задайте, просмотрите или сбросьте цель этого чата.",advisor:"Запросите второе мнение по задаче."},
};

type SlashChoice =
  | {kind:"skill";value:string;label:string;detail?:string}
  | {kind:"skill-root";value:"skill";label:string;detail:string}
  | {kind:"builtin";value:ChatSlashBuiltin;label:string;detail:string};

export function useChatSlashMenu({
  draft, skills, busy, write, pickSkill, builtins=[],
}:{
  draft:string; skills:AgentSkill[]; busy:boolean; write:(value:string)=>void;
  pickSkill:(id:string)=>void;
  // The caller lists only commands it can actually handle in this chat.
  builtins?:readonly ChatSlashBuiltin[];
}) {
  const {t,locale}=useI18n();
  const uid=useId();
  const list=useRef<HTMLDivElement>(null);
  const [dismissed,setDismissed]=useState<string>();
  const [selection,setSelection]=useState<{draft:string;index:number}>({draft:"",index:0});
  const raw=draft.trimStart();
  const take=raw.match(/^\/skill\s+(.*)$/iu);
  const commandQuery=raw.match(/^\/([^\s]*)$/u)?.[1];
  const queryText=take ? take[1].trim().normalize("NFC").toLocaleLowerCase()
    : commandQuery?.normalize("NFC").toLocaleLowerCase() ?? null;
  const enabledBuiltins=[...new Set(builtins)];
  const reserved=new Set<string>(["skill","plan","goal","advisor"]);
  const filtered=queryText!==null ? skills.filter(row=>{
    const label=row.label.normalize("NFC").toLocaleLowerCase();
    return (Boolean(take) || !reserved.has(label)) && (!queryText || label.includes(queryText));
  }).slice(0,12) : [];
  const choices:SlashChoice[]=take
    ? filtered.map(row=>({kind:"skill",value:row.id,label:row.label,detail:row.description?.trim()}))
    : queryText!==null
      ? [
          ...("skill".startsWith(queryText) ? [{kind:"skill-root" as const,value:"skill" as const,label:"/skill",detail:t("Selecionar uma skill local")}] : []),
          ...enabledBuiltins.filter(command=>command.startsWith(queryText)).map(command=>({
            kind:"builtin" as const,value:command,label:"/"+command,detail:builtinDetails[locale][command],
          })),
          ...filtered.map(row=>({
            kind:"skill" as const,value:row.id,label:"/"+row.label,detail:row.description?.trim(),
          })),
        ]
      : [];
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
  function choose(row:SlashChoice) {
    if (row.kind==="skill") {
      pickSkill(row.value);
      setDismissed(draft);
    } else {
      // Choosing a command only fills the composer; Enter/Send is separate.
      write("/"+row.value+" ");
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
      event.preventDefault(); event.stopPropagation(); choose(choices[index]); return true;
    }
    return false;
  }
  return {
    onKey,
    props:{"aria-controls":open ? uid:undefined,"aria-activedescendant":open?uid+"-"+index:undefined,
      "aria-autocomplete":"list" as const},
    menu:open ? <div id={uid} ref={list} className="agent-chat-slash-menu" role="listbox" aria-label={t("Comandos disponíveis")}>
      {choices.map((row,i)=>{
        const Icon=row.kind==="skill" ? Bookmark : row.kind==="skill-root" ? Terminal : row.value==="plan" ? ClipboardList : row.value==="goal" ? Target : Lightbulb;
        return <button key={row.kind+":"+row.value} id={uid+"-"+i} role="option" type="button"
          tabIndex={-1} aria-selected={i===index} onPointerDown={event=>event.preventDefault()}
          onClick={()=>choose(row)}>
          <Icon size={14} strokeWidth={1.65} style={{flexShrink:0}} aria-hidden="true"/>
          <bdi>{row.label}</bdi>{row.detail&&<small title={row.detail}>{row.detail}</small>}
        </button>;
      })}
    </div> : null,
  };
}

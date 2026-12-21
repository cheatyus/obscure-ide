import {memo,useId,useLayoutEffect,useRef,useState} from "react";
import {ArrowUpRight,Check,Circle,Loader2,TriangleAlert,Users,X} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type {WorkspaceActivity} from "../agent-chat-state";
import {useI18n,type Locale} from "../i18n";
import "./chat-subagents.css";

type ChildActivity = WorkspaceActivity & {
  subagent_task?:unknown;
  subagent_response?:unknown;
  subagent_progress?:unknown;
};
type ChildState = WorkspaceActivity["status"]|"unreported";
type Labels = {
  group:string; child:string; close:string; task:string; progress:string; answer:string; notes:string;
  missingTask:string; noAnswer:string; image:string;
  status:Record<ChildState,string>;
  phase:Record<"awaiting_approval"|"starting"|"responding"|"completed"|"interrupted"|"blocked"|"failed",string>;
};
const labels:Record<Locale,Labels> = {
  "pt-BR":{group:"Subagentes",child:"Subagente",close:"Fechar subagente",task:"Tarefa",progress:"Andamento",answer:"Resposta",notes:"Registro",
    missingTask:"A tarefa não foi registrada.",noAnswer:"Nenhuma resposta registrada.",image:"Imagem omitida",
    status:{running:"Em andamento",pending:"Aguardando",done:"Concluído",blocked:"Bloqueado",error:"Erro",unreported:"Sem encerramento registrado"},
    phase:{awaiting_approval:"Aguardando aprovação",starting:"Iniciando",blocked:"Bloqueado",failed:"Falhou",responding:"Produzindo resposta",completed:"Resposta concluída",interrupted:"Interrompido"}},
  en:{group:"Subagents",child:"Subagent",close:"Close subagent",task:"Task",progress:"Progress",answer:"Response",notes:"Record",
    missingTask:"No task was recorded.",noAnswer:"No response recorded.",image:"Image omitted",
    status:{running:"Running",pending:"Waiting",done:"Complete",blocked:"Blocked",error:"Error",unreported:"No final status recorded"},
    phase:{awaiting_approval:"Waiting for approval",starting:"Starting",blocked:"Blocked",failed:"Failed",responding:"Preparing response",completed:"Response complete",interrupted:"Interrupted"}},
  fr:{group:"Sous-agents",child:"Sous-agent",close:"Fermer le sous-agent",task:"Tâche",progress:"Progression",answer:"Réponse",notes:"Journal",
    missingTask:"La tâche n’a pas été enregistrée.",noAnswer:"Aucune réponse enregistrée.",image:"Image masquée",
    status:{running:"En cours",pending:"En attente",done:"Terminé",blocked:"Bloqué",error:"Interrompu",unreported:"Aucun état final enregistré"},
    phase:{awaiting_approval:"En attente d’approbation",starting:"Démarrage",blocked:"Bloqué",failed:"Échec",responding:"Réponse en cours",completed:"Réponse terminée",interrupted:"Interrompu"}},
  it:{group:"Sottoagenti",child:"Sottoagente",close:"Chiudi sottoagente",task:"Attività",progress:"Avanzamento",answer:"Risposta",notes:"Registro",
    missingTask:"L’attività non è stata registrata.",noAnswer:"Nessuna risposta registrata.",image:"Immagine omessa",
    status:{running:"In corso",pending:"In attesa",done:"Completato",blocked:"Bloccato",error:"Interrotto",unreported:"Nessuno stato finale registrato"},
    phase:{awaiting_approval:"In attesa di approvazione",starting:"In avvio",blocked:"Bloccato",failed:"Non riuscito",responding:"Risposta in corso",completed:"Risposta completata",interrupted:"Interrotto"}},
  ru:{group:"Субагенты",child:"Субагент",close:"Закрыть субагента",task:"Задача",progress:"Ход работы",answer:"Ответ",notes:"Журнал",
    missingTask:"Задача не записана.",noAnswer:"Нет сохранённого ответа.",image:"Изображение скрыто",
    status:{running:"В работе",pending:"Ожидает",done:"Завершено",blocked:"Заблокировано",error:"Прервано",unreported:"Конечный статус не записан"},
    phase:{awaiting_approval:"Ожидает одобрения",starting:"Запуск",blocked:"Заблокировано",failed:"Ошибка",responding:"Готовит ответ",completed:"Ответ завершён",interrupted:"Прервано"}},
};

const text=(value:unknown)=>typeof value==="string"?value.trim():"";

function childFields(activity:ChildActivity) {
  if(typeof activity.subagent_task==="string" || typeof activity.subagent_response==="string"){
    return {task:text(activity.subagent_task),response:text(activity.subagent_response),notes:""};
  }
  // Old saved sessions recorded task/response in a single known layout.
  const raw=text(activity.text).replace(/\r\n/g,"\n");
  const taskLabel=/(?:^|\n\n)Tarefa:[\t ]*\n/u.exec(raw);
  const taskOffset=taskLabel ? taskLabel.index+taskLabel[0].length : 0;
  const rest=raw.slice(taskOffset);
  const responseLabel=/(?:^|\n\n)Resposta:[\t ]*\n/u.exec(rest);
  const titleTask=/^subagent-\d+$/u.test(activity.id)?text(activity.target):"";
  return {
    task:taskLabel?rest.slice(0,responseLabel?.index??rest.length).trim():titleTask,
    response:responseLabel?rest.slice(responseLabel.index+responseLabel[0].length).trim():"",
    notes:!taskLabel&&!responseLabel?raw:"",
  };
}

function truthfulState(activity:WorkspaceActivity,parentRunning:boolean):ChildState {
  return !parentRunning&&(activity.status==="running"||activity.status==="pending")?"unreported":activity.status;
}

function StateIcon({state}:{state:ChildState}) {
  return state==="running"?<Loader2 size={13} className="agent-chat-spin" aria-hidden="true"/>:
    state==="done"?<Check size={13} aria-hidden="true"/>:
      state==="blocked"||state==="error"?<TriangleAlert size={13} aria-hidden="true"/>:<Circle size={11} aria-hidden="true"/>;
}

const ChildMarkdown=memo(function ChildMarkdown({response,image}:{response:string;image:string}) {
  return <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} urlTransform={()=>""} components={{
    a:({children})=><span>{children}</span>,
    img:({alt})=><span>{alt||image}</span>,
    table:({children})=><div className="agent-chat-subagent-table"><table>{children}</table></div>,
  }}>{response}</ReactMarkdown>;
});

function ChildView({activity,title,parentRunning,l,onClose}:{
  activity:ChildActivity;title:string;parentRunning:boolean;l:Labels;onClose:()=>void;
}){
  const dialog=useRef<HTMLDialogElement>(null);
  const close=useRef<HTMLButtonElement>(null);
  const titleId=useId();
  const state=truthfulState(activity,parentRunning);
  const fields=childFields(activity);
  const rawProgress=text(activity.subagent_progress);
  const progressCode=rawProgress.toLowerCase().replace(/[ -]/g,"_");
  const progress=Object.prototype.hasOwnProperty.call(l.phase,progressCode)
    ? l.phase[progressCode as keyof Labels["phase"]] : rawProgress;
  useLayoutEffect(()=>{
    const node=dialog.current;
    if(!node) return;
    if(!node.open) node.showModal();
    close.current?.focus({preventScroll:true});
    return ()=>{if(node.open) node.close();};
  },[]);
  return <dialog ref={dialog} aria-labelledby={titleId} className="agent-chat-subagent-dialog" data-chat-subagent-view={activity.id}
    onCancel={event=>{event.preventDefault();onClose();}}>
    <header className="agent-chat-subagent-dialog-head">
      <Users size={16} aria-hidden="true"/><h3 id={titleId} dir="auto">{title}</h3>
      <button ref={close} type="button" aria-label={l.close} title={l.close} onClick={onClose}><X size={16} aria-hidden="true"/></button>
    </header>
    <div className="agent-chat-subagent-dialog-body" tabIndex={0}>
      <div className="agent-chat-subagent-meta">
        <span role="status" className="agent-chat-subagent-state" data-child-state={state}><StateIcon state={state}/>{l.status[state]}</span>
        {activity.detail?.trim()&&<span dir="auto">{activity.detail}</span>}
      </div>
      <section className="agent-chat-subagent-task">
        <h4>{l.task}</h4>
        <p dir="auto">{fields.task||l.missingTask}</p>
      </section>
      {progress&&<section className="agent-chat-subagent-progress"><h4>{l.progress}</h4><p dir="auto">{progress}</p></section>}
      <section className="agent-chat-subagent-answer">
        <h4>{l.answer}</h4>
        {fields.response?<div className="agent-chat-markdown" dir="auto"><ChildMarkdown response={fields.response} image={l.image}/></div>:
          <p>{l.noAnswer}</p>}
      </section>
      {fields.notes&&<section className="agent-chat-subagent-notes"><h4>{l.notes}</h4><p dir="auto">{fields.notes}</p></section>}
    </div>
  </dialog>;
}

export function ChatSubagentViews({activities,parentRunning}:{
  activities?:readonly ChildActivity[];parentRunning:boolean;
}){
  const {locale}=useI18n();
  const titleId=useId();
  const opener=useRef<HTMLButtonElement|null>(null);
  const [selected,setSelected]=useState<string|null>(null);
  const unique=new Map<string,ChildActivity>();
  for(const item of activities??[]) if(item.kind==="subagent"&&item.id) unique.set(item.id,item);
  const children=[...unique.values()];
  if(!children.length) return null;
  const l=labels[locale];
  const names=children.map(child=>text(child.title)||l.child);
  const namesCount=new Map<string,number>();
  for(const name of names) namesCount.set(name,(namesCount.get(name)??0)+1);
  const childTitle=(i:number)=>namesCount.get(names[i])!==1?names[i]+" "+(i+1):names[i];
  const index=children.findIndex(child=>child.id===selected);
  function close(){
    setSelected(null);
    requestAnimationFrame(()=>{
      if(!document.activeElement||document.activeElement===document.body) opener.current?.focus({preventScroll:true});
    });
  }
  return <>
    <section className="agent-chat-subagent-group" aria-labelledby={titleId} data-chat-subagents>
      <h3 id={titleId}><Users size={13} aria-hidden="true"/>{l.group} <span>{children.length}</span></h3>
      <ul>
        {children.map((child,i)=>{
          const state=truthfulState(child,parentRunning);
          return <li key={child.id}>
            <button type="button" className="agent-chat-subagent-open" data-chat-subagent-id={child.id}
              aria-haspopup="dialog" onClick={event=>{opener.current=event.currentTarget;setSelected(child.id);}}>
              <bdi>{childTitle(i)}</bdi><span className="agent-chat-subagent-state" data-child-state={state}>
                <StateIcon state={state}/><span>{l.status[state]}</span>
              </span><ArrowUpRight size={12} aria-hidden="true"/>
            </button>
          </li>;
        })}
      </ul>
    </section>
    {index>=0&&<ChildView key={children[index].id} activity={children[index]} title={childTitle(index)} parentRunning={parentRunning} l={l} onClose={close}/>}
  </>;
}

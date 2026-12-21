import {memo,useId,useLayoutEffect,useRef,useState} from "react";
import {ArrowUpRight,Check,ClipboardList,MessageSquare,X} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {useI18n,type Locale} from "../i18n";
import type {AgentTurn} from "../agent-chat-state";
import "./chat-plan-review.css";

type Props = Readonly<{
  markdown:string;
  status:AgentTurn["status"];
  decision?:AgentTurn["planDecision"];
  restored?:boolean;
  busy?:boolean;
  canReview:boolean;
  blockedReason?:string;
  onApprove:()=>void|Promise<void>;
  onReject:()=>void;
}>;

type Labels = Readonly<{
  title:string; open:string; close:string; writing:string; ready:string; waiting:string;
  approved:string; rejected:string; incomplete:string; hint:string; approve:string; reject:string; image:string;
}>;
const labels:Record<Locale,Labels> = {
  "pt-BR":{title:"Plano",open:"Abrir plano",close:"Fechar plano",writing:"Preparando",ready:"Somente leitura",waiting:"Para revisão",
    approved:"Aprovado",rejected:"Ajustes solicitados",incomplete:"Incompleto",hint:"Confira o escopo, as mudanças e os testes antes de aprovar.",
    approve:"Aprovar e executar",reject:"Rejeitar",image:"Imagem omitida"},
  en:{title:"Plan",open:"Open plan",close:"Close plan",writing:"Preparing",ready:"Read only",waiting:"For review",
    approved:"Approved",rejected:"Changes requested",incomplete:"Incomplete",hint:"Check the scope, changes and tests before approving.",
    approve:"Approve and run",reject:"Reject",image:"Image omitted"},
  fr:{title:"Plan",open:"Ouvrir le plan",close:"Fermer le plan",writing:"Préparation",ready:"Lecture seule",waiting:"À valider",
    approved:"Approuvé",rejected:"Ajustements demandés",incomplete:"Incomplet",hint:"Vérifiez le périmètre, les changements et les tests avant de valider.",
    approve:"Approuver et exécuter",reject:"Rejeter",image:"Image masquée"},
  it:{title:"Piano",open:"Apri piano",close:"Chiudi piano",writing:"In preparazione",ready:"Sola lettura",waiting:"Da approvare",
    approved:"Approvato",rejected:"Modifiche richieste",incomplete:"Incompleto",hint:"Controlla l’ambito, le modifiche e i test prima di approvare.",
    approve:"Approva ed esegui",reject:"Rifiuta",image:"Immagine omessa"},
  ru:{title:"План",open:"Открыть план",close:"Закрыть план",writing:"Подготовка",ready:"Только чтение",waiting:"На проверку",
    approved:"Одобрен",rejected:"Запрошены правки",incomplete:"Не завершён",hint:"Проверьте объём работ, изменения и тесты перед одобрением.",
    approve:"Одобрить и выполнить",reject:"Отклонить",image:"Изображение скрыто"},
};

const PlanMarkdown=memo(function PlanMarkdown({text,image}:{text:string;image:string}) {
  // A proposal is untrusted display data. No active links, images or HTML.
  return <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} urlTransform={()=>""}
    components={{
      a:({children})=><span className="agent-chat-plan-review-link">{children}</span>,
      img:({alt})=><span>{alt||image}</span>,
      table:({children})=><div className="agent-chat-plan-review-table"><table>{children}</table></div>,
    }}>{text}</ReactMarkdown>;
});

function PlanDialog({markdown,labels:l,statusLabel,review,blockedReason,approveDisabled,rejectDisabled,onClose,onApprove,onReject}:{
  markdown:string;labels:Labels;statusLabel:string;review:boolean;blockedReason?:string;approveDisabled:boolean;rejectDisabled:boolean;
  onClose:()=>void;onApprove:()=>void;onReject:()=>void;
}){
  const dialogRef=useRef<HTMLDialogElement>(null);
  const closeRef=useRef<HTMLButtonElement>(null);
  const titleId=useId();
  const detailId=useId();
  useLayoutEffect(()=>{
    const dialog=dialogRef.current;
    if(!dialog) return;
    if(!dialog.open) dialog.showModal();
    closeRef.current?.focus({preventScroll:true});
    return ()=>{if(dialog.open) dialog.close();};
  },[]);
  useLayoutEffect(()=>{
    if(!review || approveDisabled || rejectDisabled){
      const active=document.activeElement;
      if(active===document.body || (active instanceof HTMLButtonElement && active.disabled)){
        closeRef.current?.focus({preventScroll:true});
      }
    }
  },[review,approveDisabled,rejectDisabled]);
  return <dialog ref={dialogRef} className="agent-chat-plan-dialog" aria-labelledby={titleId}
    aria-describedby={review?detailId:undefined} onCancel={event=>{event.preventDefault();onClose();}}>
    <header className="agent-chat-plan-dialog-head">
      <ClipboardList size={16} aria-hidden="true"/>
      <h3 id={titleId}>{l.title}</h3>
      <span className="agent-chat-plan-dialog-state">{statusLabel}</span>
      <button ref={closeRef} type="button" aria-label={l.close} title={l.close} onClick={onClose}>
        <X size={16} aria-hidden="true"/>
      </button>
    </header>
    <div className="agent-chat-markdown agent-chat-plan-dialog-markdown" dir="auto" tabIndex={0}>
      <PlanMarkdown text={markdown} image={l.image}/>
    </div>
    {review&&<footer className="agent-chat-plan-dialog-foot">
      <p id={detailId} className="agent-chat-plan-review-note">{blockedReason||l.hint}</p>
      <div className="agent-chat-plan-review-actions">
        <button type="button" disabled={rejectDisabled} onClick={onReject}>
          <MessageSquare size={13} aria-hidden="true"/>{l.reject}
        </button>
        <button type="button" className="agent-chat-plan-review-approve" disabled={approveDisabled} onClick={onApprove}>
          <Check size={13} aria-hidden="true"/>{l.approve}
        </button>
      </div>
    </footer>}
  </dialog>;
}

/** Render only a compact trigger in the transcript; the parent retains all approval gates. */
export function ChatPlanReview({markdown,status,decision,restored=false,busy=false,canReview,blockedReason,onApprove,onReject}:Props) {
  const {locale}=useI18n();
  const [open,setOpen]=useState(false);
  const [acting,setActing]=useState(false);
  const actionLock=useRef(false);
  const trigger=useRef<HTMLButtonElement>(null);
  const statusId=useId();
  const writing=status==="running";
  const hasPlan=Boolean(markdown.trim());
  if(!writing && !hasPlan) return null;
  const l=labels[locale];
  const showReview=status==="complete"&&!restored&&!decision;
  const rejectUnavailable=busy||acting;
  const approveUnavailable=!canReview||rejectUnavailable;
  const statusLabel=writing?l.writing:decision==="approved"?l.approved:decision==="rejected"?l.rejected:
    status!=="complete"?l.incomplete:showReview?l.waiting:l.ready;
  function close(){
    setOpen(false);
    requestAnimationFrame(()=>trigger.current?.focus({preventScroll:true}));
  }
  async function approve(){
    if(!showReview||approveUnavailable||actionLock.current) return;
    actionLock.current=true;
    setActing(true);
    try { await onApprove(); }
    finally { actionLock.current=false; setActing(false); }
  }
  function reject(){
    if(!showReview||rejectUnavailable||actionLock.current) return;
    close();
    onReject();
  }
  return <>
    <div className="agent-chat-plan-open-card" data-agent-chat-plan-card>
      <button ref={trigger} type="button" className="agent-chat-plan-open-button" disabled={writing||!hasPlan}
        aria-haspopup="dialog" aria-describedby={statusId} onClick={()=>setOpen(true)}>
        <ClipboardList size={15} aria-hidden="true"/><span>{l.open}</span><ArrowUpRight size={12} aria-hidden="true"/>
      </button>
      <span id={statusId} className="agent-chat-plan-open-state">{statusLabel}</span>
    </div>
    {open&&!writing&&hasPlan&&<PlanDialog markdown={markdown} labels={l} statusLabel={statusLabel}
      review={showReview} blockedReason={!canReview?blockedReason:undefined} approveDisabled={approveUnavailable} rejectDisabled={rejectUnavailable}
      onClose={close} onApprove={()=>void approve()} onReject={reject}/>}
  </>;
}

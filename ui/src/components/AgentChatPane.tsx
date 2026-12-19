import {Fragment,memo,useId,useLayoutEffect,useRef,useState,type CSSProperties,type KeyboardEvent,type MouseEvent} from "react";
import {ArrowUp, Bookmark, Bot, Check, ChevronDown, ChevronRight, Command, Eye, Gauge, Mic, Paperclip, Plus, RotateCcw, ShieldCheck, SlidersHorizontal, Square, X, Zap} from "lucide-react";
import ReactMarkdown from "react-markdown";
import {AGENT_TEXT_LIMIT,canIncludeAgentTurn,
  type AgentChatController,type AgentEffort,type AgentTurn} from "../agent-chat-state";
import type {Entry} from "../bridge";
import {useI18n} from "../i18n";
import {FileGlyph} from "./FileIcon";

import "./agent-chat.css";
import {useChatSlashMenu} from "./ChatSlashMenu";

type ComposerMenu = "add" | "access" | "model" | "agent" | "effort";
type MenuItem = {value:string; label:string; detail?:string; disabled?:boolean};

const AssistantText=memo(function AssistantText({text}:{text:string}) {
  const {t}=useI18n();
  return <ReactMarkdown skipHtml urlTransform={()=>""} components={{
    a:({children})=><span className="agent-chat-link">{children}</span>,
    img:({alt})=><span>{alt || t("Imagem externa omitida")}</span>,
  }}>{text}</ReactMarkdown>;
});

function References({references,remove}:{references:readonly Entry[];remove:(id:string)=>void}) {
  const {t}=useI18n();
  if (!references.length) return null;
  return <div className="agent-chat-references">
    <span>{t("Referências locais (não enviadas)")}</span>
    {references.map(item=><button type="button" key={item.id}
      aria-label={t("Retirar {name}",{name:item.name})} title={t("Retirar {name}",{name:item.name})}
      onClick={()=>remove(item.id)}>
      <FileGlyph name={item.name} kind={item.kind} size={14}/>
      <bdi>{item.name}</bdi><X size={12} aria-hidden="true"/>
    </button>)}
  </div>;
}

function TranscriptTurn({turn,running,toggle}:{turn:AgentTurn;running:boolean;toggle:()=>void}) {
  const {t}=useI18n();
  return <article className="agent-chat-turn" data-agent-turn={turn.status}>
    <div className="agent-chat-user">
      <strong>{t("Você")}</strong>
      <div className="agent-chat-plain" dir="auto">{turn.prompt}</div>
    </div>
    <div className="agent-chat-answer">
      <div className="agent-chat-reply-heading">
        <strong><bdi>{turn.providerLabel}</bdi> <span>· <bdi>{turn.modelLabel}</bdi></span></strong>
        {canIncludeAgentTurn(turn) && <button type="button" className="agent-chat-icon agent-chat-bookmark"
          aria-label={t("Usar neste histórico")} title={t("Usar neste histórico")}
          aria-pressed={!turn.excluded} disabled={running} onClick={toggle}>
          <Bookmark size={13} aria-hidden="true"/>
        </button>}
      </div>
      {turn.response ? turn.status==="complete" ? <div className="agent-chat-markdown" dir="auto">
        <AssistantText text={turn.response}/>
      </div> : <div className="agent-chat-plain" dir="auto">{turn.response}</div>
      : <p className="agent-chat-muted">{t(turn.status==="running" ? "Aguardando a resposta…" : "Nenhum texto recebido.")}</p>}
      {turn.message && <p className="agent-chat-muted" role={turn.status==="failed"?"alert":undefined}>{turn.message}</p>}
      {turn.status==="cancelled" && <p className="agent-chat-muted">{t("Resposta interrompida.")}</p>}
      {turn.status==="failed" && !turn.message && <p className="agent-chat-muted" role="alert">{t("O provedor não concluiu a resposta.")}</p>}
      {turn.clipped && <p className="agent-chat-muted">{t("O restante da resposta foi omitido pelo limite de visualização.")}</p>}

    </div>
  </article>;
}

export function AgentChatPane({chat,references,removeReference,openSettings}:{
  chat:AgentChatController;references:readonly Entry[];removeReference:(id:string)=>void;openSettings:()=>void;
}) {
  const {t}=useI18n();
  const scroller=useRef<HTMLDivElement>(null);
  const input=useRef<HTMLTextAreaElement>(null);
  const follow=useRef(true);
  const [menu,setMenu]=useState<ComposerMenu|null>(null);
  const popupId=useId();
  const popup=useRef<HTMLDivElement>(null);
  const opener=useRef<HTMLButtonElement|null>(null);
  const modelTrigger=useRef<HTMLButtonElement>(null);
  function closeMenu(restore=false) {
    setMenu(null);
    if(restore) opener.current?.focus({preventScroll:true});
  }
  function triggerProps(kind:ComposerMenu,label:string,role:"menu"|"listbox"|"dialog") {
    return {
      type:"button" as const,"aria-label":label,title:label,"aria-haspopup":role,
      "aria-expanded":menu===kind,"aria-controls":menu===kind?popupId:undefined,
      onClick:(event:MouseEvent<HTMLButtonElement>)=>{
        const closing=menu===kind;
        opener.current=event.currentTarget;setMenu(closing?null:kind);
      },
      onKeyDown:(event:KeyboardEvent<HTMLButtonElement>)=>{
        if(event.key==="ArrowDown" || event.key==="ArrowUp"){
          event.preventDefault();event.stopPropagation();opener.current=event.currentTarget;setMenu(kind);
        }
      },
    };
  }
  useLayoutEffect(()=>{
    if(!menu) return;
    const box=popup.current;
    const focusable=box?.querySelector<HTMLElement>(
      menu==="effort"?'input[type=range]':'button[aria-selected=true]:not(:disabled)'
    )??box?.querySelector<HTMLElement>("button:not(:disabled)");
    (focusable??box)?.focus({preventScroll:true});
    focusable?.scrollIntoView({block:"nearest",inline:"nearest"});
    function outside(e:Event){
      if(e.target instanceof Node && !box?.contains(e.target) && !opener.current?.contains(e.target)) setMenu(null);
    }
    document.addEventListener("pointerdown",outside,true);
    document.addEventListener("focusin",outside,true);
    return ()=>{
      document.removeEventListener("pointerdown",outside,true);
      document.removeEventListener("focusin",outside,true);
    };
  },[menu]);
  useLayoutEffect(()=>{
    if(chat.running||chat.configuring) setMenu(null);
  },[chat.running,chat.configuring]);
  function popupKeys(e:KeyboardEvent<HTMLDivElement>){
    if(e.key==="Escape"){
      e.preventDefault();e.stopPropagation();closeMenu(true);return;
    }
    if(e.key==="Tab" && menu!=="effort"){
      // Reinsert keyboard traversal at the trigger, not the element before the textarea.
      closeMenu(true);return;
    }
    if(menu==="effort" || e.altKey || e.ctrlKey || e.metaKey) return;
    const choices=Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
    if(!choices.length) return;
    const current=choices.indexOf(document.activeElement as HTMLButtonElement);
    let next:HTMLButtonElement|undefined;
    if(e.key==="ArrowDown") next=choices[(current+1)%choices.length];
    else if(e.key==="ArrowUp") next=choices[(current-1+choices.length)%choices.length];
    else if(e.key==="Home") next=choices[0];
    else if(e.key==="End") next=choices.at(-1);
    else if(e.key.length===1 && e.key.trim()) {
      next=[...choices.slice(current+1),...choices.slice(0,current+1)].find(
        item=>item.textContent?.trimStart().toLocaleLowerCase().startsWith(e.key.toLocaleLowerCase())
      );
    }
    if(next){e.preventDefault();e.stopPropagation();next.focus({preventScroll:true});next.scrollIntoView({block:"nearest"});}
  }

  const api=window.pywebview?.api, provider=chat.provider;
  const showCatalog=typeof api?.agent_chat_local_catalog==="function";
  const choice=chat.choice;
  const slash=useChatSlashMenu({draft:chat.draft,skills:chat.skills,busy:chat.running,
      write:chat.setDraft,pickSkill:chat.chooseSkillCommand});
  const effortLabels:Record<AgentEffort,string>={none:"Sem raciocínio",minimal:"Mínimo",low:"Baixo",medium:"Médio",high:"Alto",xhigh:"Extra High",max:"Máximo"};
  const modelValue=choice?.type==="listed" ? "model:"+choice.id : choice?.type??"";
  const modelName=choice?.type==="listed"
    ? chat.availableModels.find(row=>row.id===choice.id)?.label ?? choice.id
    : choice?.type==="manual" ? choice.id.trim() : choice?.type==="default" ? t("Padrão") : "";
  const modelCaption=modelName||t("Escolha um modelo");
  const effortSupported=chat.reasoningEfforts.length>0;
  const effortCaption=chat.reasoning?t(effortLabels[chat.reasoning]):t("Padrão");
  const effortUnsupported=t("Este modelo não oferece ajuste de esforço.");
  const agentCaption=chat.agents.find(a=>a.id===chat.agentId)?.label||t("Agente");
  const modelOptions:MenuItem[]=provider?.available ? [
    ...(provider.supportsDefault?[{value:"default",label:t("Padrão"),detail:t("Seleção recomendada de modelos")}]:[]),
    ...chat.availableModels.map(item=>({value:"model:"+item.id,label:item.label})),
    ...(choice?.type==="manual"&&modelName?[{value:"manual",label:modelName}]:[]),
  ]:[];

  const agentOptions:MenuItem[]=[
    {value:"none",label:t("Sem agente local")},
    ...chat.agents.map(row=>({value:"local:"+row.id,label:row.label,detail:row.description})),
    {value:"settings",label:t("Gerenciar agentes e skills")},
  ];
  const accessOptions:MenuItem[]=[
    {value:"review",label:"Request View",detail:t("Pedir confirmação antes de cada ação."),disabled:true},
    {value:"auto",label:t("Automático"),detail:t("Usar as permissões configuradas."),disabled:true},
    {value:"turbo",label:"Turbo",detail:t("Executar tarefas sem aprovações intermediárias."),disabled:true},
  ];
  const addOptions:MenuItem[]=[
    ...(api?.agent_chat_attach_files?[{value:"attach",label:t("Anexar texto"),detail:t("Escolher arquivos de texto no computador.")}]:[]),
    ...(showCatalog?[{value:"commands",label:t("Comandos"),detail:t("Ver os comandos disponíveis com /."),disabled:!!chat.draft.trim()}]:[]),
  ];
  const menus={
    add:{label:t("Adicionar"),rows:addOptions,value:""},
    access:{label:t("Acesso do agente"),rows:accessOptions,value:""},
    model:{label:t("Modelo de chat"),rows:modelOptions,value:modelValue},
    agent:{label:t("Agente local"),rows:agentOptions,value:chat.agentId?"local:"+chat.agentId:"none"},
  };
  function selectMenu(value:string) {
    closeMenu(true);
    if(menu==="add"){
      if(value==="attach") void chat.addAttachments();
      if(value==="commands"){chat.setDraft("/");input.current?.focus();}
    }else if(menu==="model"){
      if(value==="default") chat.chooseModel({type:"default"});
      else if(value.startsWith("model:")) chat.chooseModel({type:"listed",id:value.slice(6)});
    }else if(menu==="agent"){
      if(value==="settings") openSettings();
      else chat.chooseAgent(value==="none"?"":value.slice(6));
    }
  }
  function showModelFromEffort() {
    opener.current=modelTrigger.current;setMenu("model");
  }

  const busy=chat.running||chat.configuring;
  const steps=[undefined,...chat.reasoningEfforts];
  const activeStep=Math.max(0,steps.indexOf(chat.reasoning));
  const readyToSend=chat.canSend || chat.canRunCommand;
  useLayoutEffect(()=>{
    if (scroller.current && follow.current) scroller.current.scrollTop=scroller.current.scrollHeight;
  },[chat.turns]);
  if (!chat.exposed) return <>
    <p className="explorer-hint">{t("Rascunho local · sem conexão. Nenhum arquivo é enviado.")}</p>
    <References references={references} remove={removeReference}/>
  </>;
  return <section className="agent-chat-pane" aria-label={t("Chat de agentes")} data-agent-chat="true">
    <div ref={scroller} className="agent-chat-transcript" role="log" aria-label={t("Conversas do chat")} aria-live="off"
      onScroll={e=>{const box=e.currentTarget;follow.current=box.scrollHeight-box.scrollTop-box.clientHeight<36;}}>
      {!chat.turns.length && <div className="agent-chat-empty">
        <Bot size={22} aria-hidden="true"/>
        <p>{t(provider?.available?"Comece uma conversa.":chat.providerStatus==="loading"?"Carregando provedores…":"Nenhum provedor encontrado")}</p>
        {!provider?.available && chat.providerStatus!=="loading" &&
          <button type="button" onClick={openSettings}>{t("Conectar provedor")}</button>}
      </div>}
      {chat.turns.map(turn=><TranscriptTurn key={turn.id} turn={turn} running={chat.running} toggle={()=>chat.toggleContext(turn.id)}/>)}
    </div>
    <form className="agent-chat-compose" onSubmit={event=>{event.preventDefault();if(readyToSend)void chat.send();}}>
      {chat.notice && <p role="status" className="agent-chat-error">{chat.notice}</p>}
      {chat.streamError && <div className="agent-chat-error" role="status">{chat.streamError}
        <button type="button" onClick={chat.retryStream}>{t("Retomar leitura")}</button>
      </div>}
      {chat.modelError && <p role="status" className="agent-chat-error">{chat.modelError}</p>}
      <References references={references} remove={removeReference}/>
      {!!chat.selectedSkills.length && <div className="agent-chat-context-chip">
        <button type="button" onClick={openSettings}>{t("Skills locais")} · {chat.selectedSkills.length}</button>
      </div>}
      <div className="agent-chat-composer-box">
        {!!chat.attachments.length && <ul className="agent-chat-attachments">
          {chat.attachments.map(file=><li key={file.id}><bdi>{file.name}</bdi>
            <button type="button" className="agent-chat-icon" disabled={chat.running||chat.configuring}
              aria-label={t("Retirar {name}",{name:file.name})} onClick={()=>void chat.removeAttachment(file.id)}><X size={13}/></button>
          </li>)}
        </ul>}
        {!menu && slash.menu}

        <textarea {...slash.props} ref={input} aria-label={t("Mensagem do chat")} value={chat.draft} maxLength={AGENT_TEXT_LIMIT}
          rows={3} spellCheck={false} placeholder={t("Escreva uma mensagem…")} onChange={e=>chat.setDraft(e.target.value)}
          onKeyDown={e=>{
            if (slash.onKey(e)) return;
            if (e.key==="Enter" && !e.shiftKey && !e.altKey && !e.nativeEvent.isComposing && e.nativeEvent.keyCode!==229) {
              e.preventDefault();e.stopPropagation();if(readyToSend)void chat.send();
            }
          }}/>
        <div className="agent-chat-compose-actions">
          <div className="agent-chat-toolstrip-left">
            {addOptions.length>0 && <button {...triggerProps("add",t("Adicionar"),"menu")}
              className="agent-chat-add agent-chat-icon" disabled={busy}><Plus size={16} aria-hidden="true"/></button>}
            <button {...triggerProps("access",t("Acesso do agente"),"listbox")} className="agent-chat-control agent-chat-access" disabled={busy}>
              <ShieldCheck size={14} aria-hidden="true"/><span className="agent-chat-control-label">{t("Só conversar")}</span>
              <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
            </button>
          </div>
          <div className="agent-chat-choices" data-agent-chat-recipient={provider?.id}>
            <div className="agent-chat-model-chip">
              <button {...triggerProps("model",t("Modelo de chat"),"listbox")} ref={modelTrigger} className="wb-picker agent-chat-picker agent-chat-model"
                disabled={busy} data-selected-value={modelValue} title={modelCaption}>
                <Zap size={14} aria-hidden="true"/><span className="wb-picker-label">{modelCaption}</span>
                <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
              </button>
              <button {...triggerProps("effort",t("Esforço de raciocínio"),"dialog")}
                className="agent-chat-effort-trigger" disabled={busy} title={effortSupported?t("Esforço de raciocínio: {effort}",{effort:effortCaption}):effortUnsupported}
                data-effort-supported={effortSupported}>
                <SlidersHorizontal size={13} aria-hidden="true"/>
                <span className="agent-chat-effort-label">{effortSupported?effortCaption:t("Esforço")}</span>
              </button>
              {chat.supportsFast && <button type="button" className="agent-chat-fast-trigger" disabled={busy}
                aria-label={t("Fast 1,5×")} aria-pressed={chat.fastEnabled}
                title={t("Fast 1,5×: a velocidade real pode variar e o modo pode consumir mais do plano.")}
                data-fast-enabled={chat.fastEnabled} onClick={chat.toggleFast}>
                <Gauge size={13} aria-hidden="true"/>
                <span className="agent-chat-fast-label">{t("Fast")}</span>
                <span className="agent-chat-fast-rate">1,5×</span>
              </button>}

            </div>

            {showCatalog && <button {...triggerProps("agent",t("Agente local"),"listbox")} className="wb-picker agent-chat-picker agent-chat-agent"
              disabled={busy} data-selected-value={chat.agentId?"local:"+chat.agentId:"none"} title={agentCaption}>
              <Bot size={14} aria-hidden="true"/><span className="wb-picker-label">{agentCaption}</span>
              <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
            </button>}
          </div>
          <button type="button" className="agent-chat-mic agent-chat-icon" disabled aria-label={t("Ditado indisponível")}
            title={t("Ditado indisponível nesta versão.")}><Mic size={14} aria-hidden="true"/></button>
          {chat.active ? <button type="button" className="agent-chat-accent agent-chat-icon agent-chat-send" disabled={chat.cancelling}
            title={t("Interromper resposta")} aria-label={t("Interromper resposta")} onClick={()=>void chat.cancel()}>
            <Square size={13} aria-hidden="true"/>
          </button> : <button type="submit" className="agent-chat-accent agent-chat-icon agent-chat-send" disabled={!readyToSend}
            title={t("Enviar mensagem")} aria-label={t("Enviar mensagem")}><ArrowUp size={16} aria-hidden="true"/></button>}
        </div>
        {menu && <div id={popupId} ref={popup} data-composer-menu={menu} className="agent-chat-popover" tabIndex={-1}
          role={menu==="effort"?"dialog":menu==="add"?"menu":"listbox"}
          aria-label={menu==="effort"?t("Esforço de raciocínio"):menus[menu].label}
          aria-describedby={menu==="access"?popupId+"-access-note":undefined} onKeyDown={popupKeys}>
          {menu==="effort"?<>
            <div className="agent-chat-effort-heading" data-effort-supported={effortSupported}>
              <Zap className="agent-chat-effort-bolt" size={16} aria-hidden="true"/>
              <div className="agent-chat-effort-header-copy">
                <output className="agent-chat-effort-value">{effortSupported?effortCaption:t("Esforço indisponível")}</output>
                <button type="button" className="agent-chat-effort-back" aria-label={t("Voltar à seleção de modelo")}
                  title={modelCaption} onClick={showModelFromEffort}>
                  <span>{modelCaption}</span><ChevronRight size={13} aria-hidden="true"/>
                </button>
              </div>
              <button type="button" className="agent-chat-effort-reset" aria-label={t("Restaurar padrão")}
                title={t("Restaurar padrão")} disabled={!effortSupported || activeStep===0}
                onClick={()=>chat.chooseReasoning(undefined)}><RotateCcw size={15} aria-hidden="true"/></button>
            </div>
            {effortSupported?<div className="agent-chat-effort-scale">
              <input className="agent-chat-effort-range" type="range" min={0} max={steps.length-1} step={1} value={activeStep}
                style={{"--agent-chat-effort-progress":(activeStep/(steps.length-1)*100)+"%"} as CSSProperties}
                aria-label={t("Esforço de raciocínio")} aria-valuetext={effortCaption}
                onChange={event=>chat.chooseReasoning(steps[event.currentTarget.valueAsNumber])}/>
            </div>:<p className="agent-chat-effort-unavailable">{effortUnsupported}</p>}
          </>:<>
            {menu==="model"&&<div aria-hidden="true" className="agent-chat-menu-caption agent-chat-menu-section">{t("Selecionar modelo")}</div>}
            {menu==="model"&&!modelOptions.length&&<p className="agent-chat-menu-caption">
              {t(chat.modelStatus==="loading"?"Carregando modelos.":"Nenhum modelo disponível.")}
            </p>}

            {menus[menu].rows.map((row,i)=>{
              const checked=menus[menu].value===row.value;
              const RowIcon=menu==="access"?(row.value==="review"?Eye:row.value==="auto"?ShieldCheck:Zap):
                menu==="add"?(row.value==="attach"?Paperclip:Command):null;
              return <Fragment key={row.value}>
                {menu!=="model" && i===0 &&
                  <div aria-hidden="true" className="agent-chat-menu-caption agent-chat-menu-section">{menu==="access"?t("Modos de acesso · prévia"):menus[menu].label}</div>}
                <button type="button" className="agent-chat-menu-item agent-chat-menu-row"
                  role={menu==="add"?"menuitem":"option"} tabIndex={-1} aria-selected={menu==="add"?undefined:checked}
                  disabled={row.disabled} aria-disabled={row.disabled||undefined} onClick={()=>selectMenu(row.value)}>
                  {RowIcon&&<RowIcon size={15} aria-hidden="true"/>}
                  <span className="agent-chat-menu-copy"><strong>{row.label}</strong>{row.detail&&<small>{row.detail}</small>}</span>
                  {checked&&<Check size={14} aria-hidden="true"/>}
                </button>
              </Fragment>;
            })}
            {menu==="access"&&<p id={popupId+"-access-note"} className="agent-chat-menu-caption agent-chat-access-note">
              {t("Somente o modo Só conversar está disponível nesta versão.")}
            </p>}
          </>}
        </div>}
      </div>
      {chat.starting && <span className="agent-chat-sr-only" role="status">{t("Iniciando conversa…")}</span>}
    </form>
  </section>;
}

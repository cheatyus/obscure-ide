import {memo,useLayoutEffect,useRef} from "react";
import {ArrowUp, Bookmark, Bot, Plus, Settings2, Square, X} from "lucide-react";
import ReactMarkdown from "react-markdown";
import {AGENT_TEXT_LIMIT,canIncludeAgentTurn,
  type AgentChatController,type AgentEffort,type AgentTurn} from "../agent-chat-state";
import type {Entry} from "../bridge";
import {useI18n} from "../i18n";
import {FileGlyph} from "./FileIcon";
import {WorkbenchPicker,type WorkbenchOption} from "./WorkbenchPicker";
import "./agent-chat.css";
import {useChatSlashMenu} from "./ChatSlashMenu";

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
  const api=window.pywebview?.api, provider=chat.provider;
  const showCatalog=typeof api?.agent_chat_local_catalog==="function";
  const choice=chat.choice;
  const slash=useChatSlashMenu({draft:chat.draft,skills:chat.skills,busy:chat.running,
      write:chat.setDraft,pickSkill:chat.chooseSkillCommand});
  const effortLabels:Record<AgentEffort,string>={low:"Baixo",medium:"Médio",high:"Alto",xhigh:"Extra High",max:"Máximo"};
  const modelValue=choice?.type==="listed" ? "model:"+choice.id : choice?.type??"";
  const modelName=choice?.type==="listed"
    ? chat.availableModels.find(row=>row.id===choice.id)?.label ?? choice.id
    : choice?.type==="manual" ? choice.id.trim() : choice?.type==="default" ? t("Padrão do provedor") : "";
  const selectedProvider=provider?.available ? provider.label : "";
  const modelOptions:WorkbenchOption[]=[
    ...(provider?.available ? [
      ...(provider.supportsDefault?[{value:"default",label:t("Padrão do provedor"),group:provider.label}]:[]),
      ...chat.availableModels.map(item=>({value:"model:"+item.id,label:item.label,group:provider.label})),
      ...(provider.manualModel?[{value:"manual",label:t("Informar ID do modelo"),group:provider.label}]:[]),
      ...(api?.agent_chat_models?[{value:"refresh",label:t("Consultar modelos no provedor"),group:provider.label,
        disabled:chat.modelStatus==="loading"}]:[]),
    ]:[]),
    ...(chat.reasoningEfforts.length ? [
      {value:"effort:default",label:t("Padrão do provedor"),group:t("Esforço de raciocínio")},
      ...chat.reasoningEfforts.map(effort=>({value:"effort:"+effort,
        label:t(effortLabels[effort])+(chat.reasoning===effort?" ✓":""),group:t("Esforço de raciocínio")})),
    ]:[]),
    ...chat.providers.map(row=>({value:"provider:"+row.id,label:row.label,group:t("Provedor de chat"),
      detail:row.available?undefined:t("Indisponível"),disabled:!row.available})),
    {value:"settings",label:t("Configurar conexões")},
  ];
  const agentOptions:WorkbenchOption[]=[
    {value:"none",label:t("Sem agente local")},
    ...chat.agents.map(row=>({value:"local:"+row.id,label:row.label,detail:row.description})),
    {value:"settings",label:t("Gerenciar agentes e skills")},
  ];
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
        {slash.menu}
        <textarea {...slash.props} ref={input} aria-label={t("Mensagem do chat")} value={chat.draft} maxLength={AGENT_TEXT_LIMIT}
          rows={3} spellCheck={false} placeholder={t("Escreva uma mensagem…")} onChange={e=>chat.setDraft(e.target.value)}
          onKeyDown={e=>{
            if (slash.onKey(e)) return;
            if (e.key==="Enter" && !e.shiftKey && !e.altKey && !e.nativeEvent.isComposing && e.nativeEvent.keyCode!==229) {
              e.preventDefault();e.stopPropagation();if(readyToSend)void chat.send();
            }
          }}/>
        <div className="agent-chat-compose-actions">
          {api?.agent_chat_attach_files && <button type="button" className="agent-chat-icon"
            title={t("Anexar texto")} aria-label={t("Anexar texto")} disabled={chat.running||chat.configuring}
            onClick={()=>void chat.addAttachments()}><Plus size={15} aria-hidden="true"/></button>}
          {showCatalog && <button type="button" className="agent-chat-icon"
            title={t("Comandos")} aria-label={t("Comandos")} disabled={chat.running||!!chat.draft.trim()}
            onClick={()=>{chat.setDraft("/");input.current?.focus();}}>
            <span aria-hidden="true">/</span>
          </button>}
          <div className="agent-chat-choices" data-agent-chat-recipient={provider?.id}>
            <WorkbenchPicker label={t("Modelo de chat")} value={modelValue} options={modelOptions}
              triggerLabel={selectedProvider ? [selectedProvider,modelName,chat.reasoning?t(effortLabels[chat.reasoning]):""].filter(Boolean).join(" · ") : undefined}
              onChange={value=>{
                if (value==="settings") openSettings();
                else if (value==="refresh") void chat.refreshModels();
                else if(value.startsWith("effort:")) chat.chooseReasoning(value==="effort:default"?undefined:value.slice(7) as AgentEffort);
                else if(value.startsWith("provider:")) chat.chooseProvider(value.slice(9));
                else if(value==="default") chat.chooseModel({type:"default"});
                else if(value==="manual") openSettings();
                else if(value.startsWith("model:")) chat.chooseModel({type:"listed",id:value.slice(6)});
              }} icon={<Settings2 size={13} aria-hidden="true"/>} className="agent-chat-picker"
              disabled={chat.running||chat.configuring} placeholder={t("Escolha um modelo")}/>
            {showCatalog && <WorkbenchPicker label={t("Agente local")} value={chat.agentId?"local:"+chat.agentId:"none"} options={agentOptions}
              onChange={value=>value==="settings"?openSettings():chat.chooseAgent(value==="none"?"":value.slice(6))}
              icon={<Bot size={14} aria-hidden="true"/>} className="agent-chat-picker" disabled={chat.running||chat.configuring}/>}
          </div>
          {chat.active ? <button type="button" className="agent-chat-accent agent-chat-icon" disabled={chat.cancelling}
            title={t("Interromper resposta")} aria-label={t("Interromper resposta")} onClick={()=>void chat.cancel()}>
            <Square size={13} aria-hidden="true"/>
          </button> : <button type="submit" className="agent-chat-accent agent-chat-icon" disabled={!readyToSend}
            title={t("Enviar mensagem")} aria-label={t("Enviar mensagem")}><ArrowUp size={16} aria-hidden="true"/></button>}
        </div>
      </div>
      {chat.starting && <span className="agent-chat-sr-only" role="status">{t("Iniciando conversa…")}</span>}
    </form>
  </section>;
}

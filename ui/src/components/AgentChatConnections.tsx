import {useEffect,useState,type FormEvent} from "react";
import {Link2, Plus, RefreshCw, Trash2} from "lucide-react";
import {normalizedAgentEndpoint,type AgentChatController,type AgentProviderInput} from "../agent-chat-state";
import {useI18n} from "../i18n";
import "./agent-chat.css";
import {ChatPlanConnection} from "./ChatPlanConnection";
import {ChatCodexConnection} from "./ChatCodexConnection";
import {ChatAntigravityConnection} from "./ChatAntigravityConnection";
import {AgentChatTools} from "./AgentChatTools";
import {WorkbenchPicker} from "./WorkbenchPicker";

function ProviderForm({busy,add,close}:{busy:boolean;add:(value:AgentProviderInput)=>Promise<boolean|undefined>;close:()=>void}) {
  const {t}=useI18n();
  const [label,setLabel]=useState(""),[address,setAddress]=useState(""),[model,setModel]=useState("");
  const [needsKey,setNeedsKey]=useState(true),[invalid,setInvalid]=useState(false);
  async function save(event:FormEvent) {
    event.preventDefault();
    const baseUrl=normalizedAgentEndpoint(address);
    if (!baseUrl || !label.trim()) {setInvalid(true);return;}
    setInvalid(false);
    if(await add({label:label.trim(),baseUrl,model:model.trim()||null,needsKey})) close();
  }
  return <form className="agent-chat-provider-form" aria-label={t("Cadastrar provedor")} onSubmit={event=>void save(event)}>
    <label>{t("Nome do provedor")}<input value={label} autoComplete="off" maxLength={80} required onChange={e=>setLabel(e.target.value)}/></label>
    <label>{t("Endereço base do provedor")}<input value={address} type="url" maxLength={512} required autoComplete="off"
      placeholder="https://api.example.com/v1" onChange={e=>{setAddress(e.target.value);setInvalid(false);}}/></label>
    <label>{t("ID do modelo inicial (opcional)")}<input value={model} maxLength={200} autoComplete="off" onChange={e=>setModel(e.target.value)}/></label>
    <label className="agent-chat-check"><input type="checkbox" checked={needsKey} onChange={e=>setNeedsKey(e.target.checked)}/>{t("Pedir chave na janela do desktop")}</label>
    <p className="agent-chat-muted">{t("Não coloque chaves no endereço. O painel nunca recebe a chave.")}</p>
    {invalid && <p role="alert">{t("Use HTTPS ou HTTP local, sem credenciais, consulta ou fragmento no endereço.")}</p>}
    <div className="agent-chat-buttons">
      <button type="button" disabled={busy} onClick={close}>{t("Cancelar")}</button>
      <button type="submit" disabled={busy} className="agent-chat-accent">{t("Cadastrar provedor")}</button>
    </div>
  </form>;
}

export function AgentChatConnections({chat}:{chat:AgentChatController}) {
  const {t}=useI18n();
  const [adding,setAdding]=useState(false);
  const api=window.pywebview?.api;
  const {exposed,providerStatus,refreshProviders}=chat;
  useEffect(()=>{
    if (exposed && providerStatus==="idle") void refreshProviders();
    // Discovery is local and should not repeat simply because App re-renders.
  },[exposed,providerStatus]);
  const busy=chat.running || chat.configuring;
  const providersBusy=busy || providerStatus==="loading";
  const providerLabel=t("Provedor de chat");
  return <section className="agent-chat-pane agent-chat-connections" aria-label={t("Conexões")}>
    <div className="agent-chat-heading"><Link2 size={16} aria-hidden="true"/><h3>{t("Conexões")}</h3></div>
    {!exposed ? <p className="agent-chat-muted">{t("Rascunho local · sem conexão. Nenhum arquivo é enviado.")}</p> : <>
      <div className="agent-chat-buttons">
        {api?.agent_chat_add_provider && <button type="button" className="agent-chat-accent agent-chat-custom-api"
          disabled={busy} aria-expanded={adding} onClick={()=>setAdding(open=>!open)}>
          <Plus size={14} aria-hidden="true"/>{t("API personalizada")}
        </button>}
        <button type="button" className="agent-chat-icon"
          disabled={busy||providerStatus==="loading"} title={t("Atualizar provedores locais")} aria-label={t("Atualizar provedores locais")}
          onClick={()=>void refreshProviders()}><RefreshCw size={14} aria-hidden="true"/></button>
      </div>
      <ChatAntigravityConnection blocked={busy} onChange={connected=>void refreshProviders(connected?"antigravity":undefined)}/>
      <ChatCodexConnection blocked={busy} onChange={connected=>void refreshProviders(connected?"codex":undefined)}/>
      <ChatPlanConnection blocked={busy} onChange={connected=>void refreshProviders(connected?"chatgpt-plan":undefined)}/>
      {adding && <ProviderForm busy={busy} add={chat.addProvider} close={()=>setAdding(false)}/>}
      {!!chat.providers.length && <WorkbenchPicker label={providerLabel} value={chat.provider?.id??""}
        className="agent-chat-picker agent-chat-provider-picker" icon={<Link2 size={14} aria-hidden="true"/>}
        placeholder={providerLabel} disabled={providersBusy}
        options={chat.providers.map(row=>({value:row.id,label:row.label,
          detail:row.available?undefined:t("Indisponível"),disabled:!row.available}))}
        onChange={id=>{
          if (!providersBusy && chat.providers.some(row=>row.id===id && row.available)) chat.chooseProvider(id);
        }}/>}
      {chat.provider?.available && api?.agent_chat_models && <div className="agent-chat-buttons">
        <button type="button" className="agent-chat-model-refresh"
          disabled={providersBusy || chat.modelStatus==="loading"}
          onClick={()=>void chat.refreshModels()}>
          <RefreshCw size={14} aria-hidden="true"/>{t("Consultar modelos no provedor")}
        </button>
      </div>}
      {chat.modelError && <p role="status" className="agent-chat-error">{chat.modelError}</p>}
      {chat.provider?.available&&chat.provider.manualModel && <label className="agent-chat-manual">
        {t("ID exato do modelo")} · <bdi>{chat.provider.label}</bdi>
        <input aria-label={t("ID exato do modelo")} value={chat.choice?.type==="manual"?chat.choice.id:chat.provider.preferredModel??""}
          maxLength={200} autoComplete="off" disabled={busy}
          onChange={e=>chat.chooseModel({type:"manual",id:e.target.value})}/>
      </label>}
      {chat.notice && <p role="alert" className="agent-chat-error">{chat.notice}</p>}
      {!!chat.providers.length && <ul className="agent-chat-connection-list">
        {chat.providers.map(row=><li key={row.id}>
          <div>
            <strong><bdi>{row.label}</bdi></strong>
            {!row.available && <small> · {t("Indisponível")}</small>}
            {row.detail && <p className="agent-chat-muted">{row.detail}</p>}
            {row.custom && row.baseUrl && <code><bdi>{row.baseUrl}</bdi></code>}
          </div>
          {row.custom && api?.agent_chat_remove_provider && <button type="button" className="agent-chat-icon"
            disabled={busy||providerStatus==="loading"} title={t("Remover provedor {name}",{name:row.label})}
            aria-label={t("Remover provedor {name}",{name:row.label})} onClick={()=>void chat.removeProvider(row.id)}>
            <Trash2 size={14} aria-hidden="true"/>
          </button>}
        </li>)}
      </ul>}
      {!chat.providers.length && !chat.notice &&
        <p role="status" className="agent-chat-muted">{t(providerStatus==="loading"?"Carregando provedores…":"Nenhum provedor encontrado")}</p>}
      <AgentChatTools chat={chat}/>
    </>}
  </section>;
}

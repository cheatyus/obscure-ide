import {useEffect,useState} from "react";
import {bridge,result,type ChatPlanStatus} from "../bridge";
import {useI18n} from "../i18n";
import {ChatUsagePanel} from "./ChatQuotaMeters";

export function ChatPlanConnection({blocked,onChange}:{blocked:boolean;onChange:(connected:boolean)=>void}) {
  const {t}=useI18n();
  const [status,setStatus]=useState<ChatPlanStatus>();
  const [busy,setBusy]=useState<"connect"|"disconnect"|null>(null);
  const [error,setError]=useState("");
  const api=window.pywebview?.api;
  useEffect(()=>{
    const statusCall=bridge().agent_chat_plan_status;
    if (!statusCall) return;
    let current=true;
    void result(statusCall()).then(value=>{if(current)setStatus(value);}).catch(reason=>{if(current)setError(String(reason.message??reason));});
    return ()=>{current=false;};
  },[api]);
  if (!api?.agent_chat_plan_connect || (!status?.supported && !error)) return null;
  async function change(kind:"connect"|"disconnect",id?:string) {
    const call=kind==="connect" ? bridge().agent_chat_plan_connect : bridge().agent_chat_plan_disconnect;
    if (!call || busy || blocked) return;
    setBusy(kind);setError("");
    try {
      const next=await result(call(id??null));
      if (next) {
        setStatus(next);
        if (next.revoked===false) setError(t("A conta saiu do Obscure, mas a autorização pode continuar no ChatGPT."));
        onChange(next.accounts.some(row=>row.id===next.active && row.connected));
      }
    } catch(reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {setBusy(null);}
  }
  async function cancel() {
    const call=bridge().agent_chat_plan_cancel;
    if (call) try { await result(call()); } catch(reason) { setError(String(reason)); }
  }
  const hasConnected=Boolean(status?.accounts.some(row=>row.connected));
  return <div className="agent-chat-plan" aria-label={t("ChatGPT · plano")}>
    <p className="agent-chat-muted">{t("Use a franquia elegível do ChatGPT. Isso não conecta as ferramentas do Codex.")}</p>
    {((status?.supported && !hasConnected) || busy==="connect") && <div className="agent-chat-buttons">
      {status?.supported && !hasConnected && <button type="button" disabled={blocked||!!busy} onClick={()=>void change("connect")}>
        {t("Entrar com ChatGPT")}
      </button>}
      {busy==="connect" && <button type="button" onClick={()=>void cancel()}>{t("Cancelar login")}</button>}
    </div>}
    {!!status?.accounts.length && <ul className="agent-chat-connection-list">
      {status.accounts.map(row=><li key={row.id}>
        <div><bdi>{row.label}</bdi><small> · {t(row.connected ? "Plano conectado" : "Plano não autorizado")}</small></div>
        {!row.connected && <button type="button" disabled={blocked||!!busy}
          onClick={()=>void change("connect",row.id)}>{t("Autorizar plano")}</button>}
        <button type="button" disabled={blocked||!!busy} onClick={()=>void change("disconnect",row.id)}>{t("Desconectar")}</button>
      </li>)}
    </ul>}
    {error && <p role="alert" className="agent-chat-error">{error}</p>}
    <ChatUsagePanel
      provider="chatgpt-plan"
      visible={Boolean(status?.accounts.some(row=>row.id===status.active && row.connected))}
      expectedScope={status?.active ?? null}
    />
  </div>;
}

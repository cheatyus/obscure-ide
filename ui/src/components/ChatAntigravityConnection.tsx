import {useEffect,useState} from "react";
import {bridge,result,type AntigravityStatus} from "../bridge";
import {useI18n} from "../i18n";
import {ChatUsagePanel} from "./ChatQuotaMeters";

export function ChatAntigravityConnection({blocked,onChange}:{blocked:boolean;onChange:(connected:boolean)=>void}) {
  const {t}=useI18n();
  const [status,setStatus]=useState<AntigravityStatus>();
  const [busy,setBusy]=useState<"connect"|"disconnect"|"install"|null>(null);
  const [error,setError]=useState("");
  const api=window.pywebview?.api;
  useEffect(()=>{
    const statusCall=bridge().agent_chat_antigravity_status;
    if (!statusCall) return;
    let current=true;
    void result(statusCall()).then(value=>{if(current)setStatus(value);}).catch(reason=>{if(current)setError(String(reason.message??reason));});
    return ()=>{current=false;};
  },[api]);
  if (!api?.agent_chat_antigravity_connect || (!status && !error)) return null;
  async function runAction(kind:"connect"|"disconnect"|"install") {
    const call=kind==="connect"
      ? bridge().agent_chat_antigravity_connect
      : kind==="disconnect"
        ? bridge().agent_chat_antigravity_disconnect
        : bridge().agent_chat_antigravity_install;
    if (!call || busy || blocked) return;
    setBusy(kind);setError("");
    try {
      const next=await result(call());
      if (next) {
        setStatus(next);
        onChange(next.connected);
      }
    } catch(reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {setBusy(null);}
  }
  async function cancel() {
    const call=bridge().agent_chat_antigravity_cancel;
    if (call) try { await result(call()); } catch(reason) { setError(String(reason)); }
  }
  return <div className="agent-chat-plan" aria-label={t("Antigravity · conta")}>
    <p className="agent-chat-muted">
      {t(status?.installed
        ? (status.connected ? "Conectado ao Antigravity via ACP oficial." : "Conecte sua conta do Antigravity para liberar seus modelos.")
        : "Instale o Antigravity CLI (agy) para conectar sua conta via ACP oficial.")}
    </p>
    <div className="agent-chat-buttons">
      {status && !status.installed && api?.agent_chat_antigravity_install && <button type="button" disabled={blocked||!!busy} onClick={()=>void runAction("install")}>
        {t(busy==="install" ? "Instalando Antigravity CLI…" : "Instalar Antigravity CLI (agy)")}
      </button>}
      {status?.installed && !status.connected && <button type="button" disabled={blocked||!!busy} onClick={()=>void runAction("connect")}>
        {t(busy==="connect" ? "Conectando Antigravity…" : "Entrar com Antigravity")}
      </button>}
      {status?.installed && status.connected && <button type="button" disabled={blocked||!!busy} onClick={()=>void runAction("disconnect")}>
        {t("Desconectar Antigravity")}
      </button>}
      {busy==="connect" && <button type="button" onClick={()=>void cancel()}>{t("Cancelar login")}</button>}
    </div>
    {error && <p role="alert" className="agent-chat-error">{error}</p>}
    <ChatUsagePanel provider="antigravity" visible={Boolean(status?.connected)}/>
  </div>;
}

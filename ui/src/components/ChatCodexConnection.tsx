import {useCallback,useEffect,useState} from "react";
import {bridge,result,type CodexStatus} from "../bridge";
import {useI18n} from "../i18n";
import {ChatUsagePanel} from "./ChatQuotaMeters";

export function ChatCodexConnection({blocked,onChange}:{blocked:boolean;onChange?:(connected:boolean)=>void}) {
  const {t}=useI18n();
  const [status,setStatus]=useState<CodexStatus>();
  const [busy,setBusy]=useState<"connect"|"disconnect"|"install"|null>(null);
  const [error,setError]=useState("");

  const load=useCallback(async()=>{
    const statusCall=bridge().agent_chat_codex_status;
    if (!statusCall) return;
    try { setStatus(await result(statusCall())); setError(""); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
  },[]);
  useEffect(()=>{ void load(); },[load]);

  const api=bridge();
  if (!api?.agent_chat_codex_connect || (!status && !error)) return null;

  const act=async(kind:"connect"|"disconnect"|"install")=>{
    const call=kind==="connect"
      ? bridge().agent_chat_codex_connect
      : kind==="disconnect"
        ? bridge().agent_chat_codex_disconnect
        : bridge().agent_chat_codex_install;
    if (!call) return;
    setBusy(kind); setError("");
    try {
      const next=await result(call());
      if (next) { setStatus(next); onChange?.(next.connected); }
      else await load();
    } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(null); }
  };

  const cancel=async()=>{
    const call=bridge().agent_chat_codex_cancel;
    if (call) await call().catch(()=>undefined);
    setBusy(null);
  };

  return <div className="agent-chat-plan" aria-label={t("Codex · conta")}>
    <div className="agent-chat-plan-head">
      <strong>{t("Codex · conta")}</strong>
      <p>{status?.installed
        ? (status.connected ? t("Conectado ao Codex CLI oficial.") : t("Conecte sua conta ChatGPT / Codex para ver o consumo real e liberar os modelos."))
        : t("Instale o Codex CLI (@openai/codex) para conectar sua conta e ver o consumo 5h/semanal.")}</p>
    </div>
    <div className="agent-chat-plan-actions">
      {status && !status.installed && api?.agent_chat_codex_install && <button type="button" onClick={()=>void act("install")} disabled={blocked||busy!==null}>
        {t(busy==="install" ? "Instalando Codex CLI…" : "Instalar Codex CLI (@openai/codex)")}
      </button>}
      {status?.installed && !status.connected && <button type="button" onClick={()=>void act("connect")} disabled={blocked||busy!==null}>
        {t(busy==="connect" ? "Conectando Codex…" : "Entrar com Codex (ChatGPT)")}
      </button>}
      {status?.connected && <button type="button" onClick={()=>void act("disconnect")} disabled={blocked||busy!==null}>
        {t("Desconectar Codex")}
      </button>}
      {busy==="connect" && <button type="button" onClick={()=>void cancel()}>{t("Cancelar")}</button>}
    </div>
    {error && <p className="agent-chat-err" role="alert">{error}</p>}
    <ChatUsagePanel provider="codex" visible={Boolean(status?.connected)} />
  </div>;
}

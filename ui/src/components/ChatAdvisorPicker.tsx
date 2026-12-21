import {useState} from "react";
import {bridge, result} from "../bridge";
import {AGENT_TEXT_LIMIT, type AgentModel, type AgentProvider} from "../agent-chat-state";
import {useI18n} from "../i18n";
import "./chat-advisor-picker.css";

type Row={key:number;provider:string;scope:string;model:string;effort:string;task:string;
  models:AgentModel[];state:"idle"|"loading"|"ready"|"error"};
const blank=(key:number):Row=>({key,provider:"",scope:"",model:"",effort:"default",task:"",models:[],state:"idle"});
const MAX_ROWS=4;
const wireEfforts=new Set(["default","none","minimal","low","medium","high","xhigh","max"]);
const builtInDirect=new Set(["chatgpt-plan","openai","anthropic"]);
export function advisorProviders(providers:readonly AgentProvider[]){
  return providers.filter(p=>p.available && /^[a-z0-9_-]{1,96}$/u.test(p.id) &&
    (builtInDirect.has(p.id)||p.custom===true) && (p.id!=="chatgpt-plan"||!!p.sessionScope));
}
const safeModel=(m:AgentModel)=>Boolean(m.id && m.id.length<=160 && !/[\x00-\x1f\x7f|]/u.test(m.id));
export function formatAdvisorRows(rows:readonly Pick<Row,"provider"|"model"|"effort"|"task">[]){
  if(!rows.length||rows.length>MAX_ROWS) return "";
  const clean=rows.map(row=>({...row,task:row.task.trim().replace(/[\r\n]+/gu," ")}));
  if(clean.some(r=>!/^[a-z0-9_-]{1,96}$/u.test(r.provider)||!r.model||r.model.length>160||
    /[\x00-\x1f\x7f|]/u.test(r.model)||!wireEfforts.has(r.effort)||!r.task||r.task.length>1000||
    /[\x00-\x1f\x7f]/u.test(r.task))) return "";
  const command="/advisor "+clean.map(r=>r.provider+" | "+r.model+" | "+r.effort+" :: "+r.task).join("\n");
  return command.length<=AGENT_TEXT_LIMIT?command:"";
}
const scopeKey=(p:AgentProvider)=>p.sessionScope??"";

export function ChatAdvisorPicker({providers,busy,onInsert,onClose}:{
  providers:readonly AgentProvider[];busy:boolean;onInsert:(text:string)=>void;onClose:()=>void;
}){
  const {t}=useI18n();
  const [rows,setRows]=useState<Row[]>([blank(0)]);
  const [next,setNext]=useState(1);
  const allowed=advisorProviders(providers);
  const update=(key:number,patch:Partial<Row>)=>setRows(current=>current.map(row=>row.key===key?{...row,...patch}:row));
  async function selectProvider(key:number,id:string){
    const provider=allowed.find(p=>p.id===id);
    if(!provider){update(key,{provider:"",scope:"",model:"",models:[],effort:"default",state:"idle"});return;}
    const scope=scopeKey(provider);
    update(key,{provider:id,scope,model:"",models:[],effort:"default",state:"loading"});
    try {
      const fetch=bridge().agent_chat_models;
      if(!fetch) throw new Error();
      const data=await result(fetch(id,scope||null));
      const duplicates=new Map<string,number>();
      data.forEach(model=>duplicates.set(model.id,(duplicates.get(model.id)??0)+1));
      const models=data.filter(m=>safeModel(m)&&duplicates.get(m.id)===1);
      setRows(current=>current.map(row=>row.key===key&&row.provider===id&&row.scope===scope?
        {...row,models,state:models.length?"ready":"error"}:row));
    } catch {
      setRows(current=>current.map(row=>row.key===key&&row.provider===id&&row.scope===scope?
        {...row,models:[],state:"error"}:row));
    }
  }
  const validRows=rows.every(row=>row.state==="ready"&&row.models.some(m=>m.id===row.model)&&
    allowed.some(p=>p.id===row.provider&&scopeKey(p)===row.scope));
  const draft=validRows?formatAdvisorRows(rows):"";
  return <section className="agent-chat-plan-review agent-chat-advisor-picker" aria-label={t("Modelos do Advisor")}>
    <header className="agent-chat-plan-review-heading"><h3>Advisor</h3>
      <button type="button" onClick={onClose}>{t("Fechar")}</button>
    </header>
    <p className="agent-chat-plan-review-note">{t("Escolha o modelo de cada consulta. Inserir no chat não envia nada.")}</p>
    {!allowed.length && <p className="agent-chat-plan-review-note">{t("Nenhuma conexão de texto compatível está disponível.")}</p>}
    {rows.map((row,index)=>{
      const accountCurrent=allowed.some(p=>p.id===row.provider&&scopeKey(p)===row.scope);
      const model=accountCurrent?row.models.find(m=>m.id===row.model):undefined;
      const efforts=[...new Set(model?.reasoningEfforts??[])].filter(e=>wireEfforts.has(e));
      return <fieldset key={row.key} className="agent-chat-advisor-row" disabled={busy}>
        <legend>{t("Consulta {count}",{count:index+1})}</legend>
        <div className="agent-chat-advisor-selects">
          <label>{t("Conexão")}
            <select value={accountCurrent?row.provider:""} onChange={event=>void selectProvider(row.key,event.currentTarget.value)} disabled={row.state==="loading"}>
              <option value="">{t("Escolher conexão")}</option>
              {allowed.map(p=><option value={p.id} key={p.id}>{p.label}</option>)}
            </select>
          </label>
          <label>{t("Modelo")}
            <select value={accountCurrent?row.model:""} onChange={event=>update(row.key,{model:event.currentTarget.value,effort:"default"})} disabled={!accountCurrent||row.state!=="ready"}>
              <option value="">{row.state==="loading"?t("Carregando modelos."):t("Escolher modelo")}</option>
              {accountCurrent && row.models.map(m=><option value={m.id} key={m.id}>{m.label||m.id}</option>)}
            </select>
          </label>
          <label>{t("Esforço")}
            <select value={row.effort} onChange={event=>update(row.key,{effort:event.currentTarget.value})} disabled={!model||!efforts.length}>
              <option value="default">{t("Padrão do modelo")}</option>
              {efforts.map(e=><option value={e} key={e}>{e}</option>)}
            </select>
          </label>
        </div>
        {row.state==="error" && <div className="agent-chat-advisor-actions">
          <span role="status">{t("Não foi possível carregar os modelos desta conexão.")}</span>
          <button type="button" onClick={()=>void selectProvider(row.key,row.provider)}>{t("Tentar de novo")}</button>
        </div>}
        <label>{t("Tarefa")}
          <textarea maxLength={1000} rows={2} value={row.task} onChange={event=>update(row.key,{task:event.currentTarget.value})} placeholder={t("Só a tarefa escrita aqui será compartilhada.")}/>
        </label>
        {rows.length>1 && <button type="button" onClick={()=>setRows(items=>items.filter(item=>item.key!==row.key))}>{t("Remover consulta")}</button>}
      </fieldset>
    })}
    {validRows && rows.every(row=>row.task.trim()) && !draft && <p role="status" className="agent-chat-plan-review-note">{t("Encurte as tarefas ou remova caracteres de controle antes de inserir.")}</p>}
    <footer className="agent-chat-plan-review-actions">
      <button type="button" disabled={busy||rows.length>=MAX_ROWS||!allowed.length} onClick={()=>{setRows(items=>[...items,blank(next)]);setNext(next+1);}}>{t("Adicionar consulta")}</button>
      <button type="button" className="agent-chat-plan-review-approve" disabled={busy||!draft} onClick={()=>onInsert(draft)}>{t("Inserir no chat")}</button>
    </footer>
  </section>;
}

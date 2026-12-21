import {useState,useRef,type FormEvent} from "react";
import {Bot, FilePlus2, RefreshCw, Search, X} from "lucide-react";
import {AGENT_SKILL_LIMIT,type AgentChatController} from "../agent-chat-state";
import {bridge,result} from "../bridge";
import {useI18n} from "../i18n";

function DocsSearch() {
  const {t}=useI18n();
  const [query,setQuery]=useState(""),[text,setText]=useState(""),[loading,setLoading]=useState(false);
  const busy=useRef(false);
  async function find(event:FormEvent) {
    event.preventDefault();
    if (!query.trim() || busy.current) return;
    busy.current=true;setLoading(true);setText("");
    try {
      const search=bridge().agent_chat_docs;
      if (search) setText(await result(search(query.trim())) ?? t("Nenhum resultado retornado."));
    } catch(error) { setText(error instanceof Error ? error.message : String(error)); }
    finally {setLoading(false);busy.current=false;}
  }
  return <details className="agent-chat-tools">
    <summary>{t("Documentação via MCP")}</summary>
    <p className="agent-chat-muted">{t("Somente a documentação oficial da OpenAI. A consulta não é enviada ao modelo.")}</p>
    <form className="agent-chat-docs-form" onSubmit={event=>void find(event)}>
      <input aria-label={t("Consulta de documentação")} value={query} maxLength={400} onChange={e=>setQuery(e.target.value)}/>
      <button type="submit" title={t("Buscar documentação")} aria-label={t("Buscar documentação")}
        disabled={!query.trim()||loading}><Search size={14}/></button>
    </form>
    {text && <pre className="agent-chat-docs-output" role="status">{text.slice(0,16000)}</pre>}
  </details>;
}

export function AgentChatTools({chat}:{chat:AgentChatController}) {
  const {t}=useI18n();
  const api=window.pywebview?.api;
  const showCatalog=typeof api?.agent_chat_local_catalog==="function";
  const showSkills=showCatalog||typeof api?.agent_chat_skills==="function"||typeof api?.agent_chat_builtin_skills==="function"||typeof api?.agent_chat_add_skill==="function";
  const [filter,setFilter]=useState("");
  if(!showSkills&&!api?.agent_chat_docs)return null;
  const query=filter.trim().toLocaleLowerCase();
  const matches=(row:{label:string;description?:string})=>[row.label,row.description??""]
    .some(text=>text.toLocaleLowerCase().includes(query));
  const agents=chat.agents.filter(matches),skills=chat.skills.filter(matches);
  const busy=chat.running||chat.configuring;
  return <div className="agent-chat-tools-settings">
    {showSkills && <details className="agent-chat-tools">
      <summary>{t("Agentes e skills locais")}</summary>
      {showCatalog && <>
        <button type="button" disabled={busy} onClick={()=>void chat.refreshSkills()}><RefreshCw size={14} aria-hidden="true"/>{t("Atualizar catálogo local")}</button>
        <p className="agent-chat-muted">{t("Agentes são arquivos Markdown em")} <code>~/.obscurecode/agents</code>.</p>
      </>}
      <label className="agent-chat-manual">{t("Buscar no catálogo local")}
        <input value={filter} onChange={e=>setFilter(e.target.value)} type="search"/>
      </label>
      {showCatalog && agents.length>0 && <div className="agent-chat-settings-list" aria-label={t("Agente local")} role="group">
        {agents.map(row=><button type="button" key={row.id} className="agent-chat-catalog-agent" disabled={busy}
          aria-pressed={chat.agentId===row.id} title={row.description}
          onClick={()=>chat.chooseAgent(chat.agentId===row.id?"":row.id)}><Bot size={14} aria-hidden="true"/><bdi>{row.label}</bdi></button>)}
      </div>}
      <p className="agent-chat-muted">{t("Só as skills marcadas são enviadas como instruções. Nenhum script é executado.")}</p>
      {!!skills.length && <div className="agent-chat-settings-list" aria-label={t("Skills locais")} role="group">
        {skills.map(skill=><div key={skill.id} className="agent-chat-skill">
          <label className="agent-chat-check" title={skill.description}>
            <input type="checkbox" checked={chat.selectedSkills.includes(skill.id)}
              disabled={!chat.provider?.available||busy||(!chat.selectedSkills.includes(skill.id)&&chat.selectedSkills.length>=AGENT_SKILL_LIMIT)}
              onChange={()=>chat.toggleSkill(skill.id)}/><bdi>{skill.label}</bdi>
            {skill.builtin && <small className="agent-chat-skill-badge">{t("Padrão")}</small>}
          </label>
          {!skill.fromFolder && !skill.builtin && api?.agent_chat_remove_skill && <button type="button" className="agent-chat-icon"
            aria-label={t("Remover skill {name}",{name:skill.label})} title={t("Remover skill {name}",{name:skill.label})}
            disabled={busy} onClick={()=>void chat.removeSkill(skill.id)}><X size={12} aria-hidden="true"/></button>}
        </div>)}
      </div>}
      {api?.agent_chat_add_skill && <button type="button" disabled={busy}
        onClick={()=>void chat.importSkill()}><FilePlus2 size={13} aria-hidden="true"/>{t("Adicionar SKILL.md")}</button>}
    </details>}
    {api?.agent_chat_docs && <DocsSearch/>}
  </div>;
}

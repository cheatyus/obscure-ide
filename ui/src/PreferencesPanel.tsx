import { useEffect, useRef, useState, type ReactNode } from "react";
import { Braces, Check, FileCode2, Keyboard, LayoutDashboard, Palette, Settings2, SquareTerminal, Users, X } from "lucide-react";
import { commands, comboOf, fixedShortcuts, isTerminalProfile, terminalProfiles, type CommandId, type Prefs } from "./prefs";
import "./compact.css";

const pages = {
  settings: {name:"Configurações",icon:Settings2}, terminal:{name:"Terminal",icon:SquareTerminal}, layout:{name:"Layout",icon:LayoutDashboard},
  profiles:{name:"Perfis",icon:Users}, shortcuts:{name:"Atalhos",icon:Keyboard},
  themes:{name:"Temas",icon:Palette}, snippets:{name:"Snippets",icon:Braces}, tasks:{name:"Tarefas",icon:FileCode2},
} as const;
export type PreferenceSection=keyof typeof pages;
type Props={
  prefs:Prefs;section:string;onClose():void;
  themes?:{id:string;label:string}[]; onSelectTheme?:(id:string)=>void;
  tasks?:{label:string;type?:string}[]; onOpenTasks?:()=>void;onOpenSnippets?:()=>void;
};
const sectionOf=(s:string):PreferenceSection=>Object.hasOwn(pages,s)?s as PreferenceSection:"settings";
function Line({label,hint,children}:{label:string;hint?:string;children:ReactNode}){
  return <div className="pref-row"><div><strong>{label}</strong>{hint&&<p>{hint}</p>}</div>{children}</div>;
}
function Toggle({label,checked,onChange}:{label:string;checked:boolean;onChange:(value:boolean)=>void}){
  return <label className="pref-toggle"><input aria-label={label} type="checkbox" checked={checked} onChange={e=>onChange(e.target.checked)}/><span aria-hidden="true"><i/></span></label>;
}
export function PreferencesPanel({prefs,section,onClose,onOpenSnippets,onOpenTasks,themes=[],onSelectTheme,tasks=[]}:Props){
  const [page,navigate]=useState<PreferenceSection>(()=>sectionOf(section)),[msg,setMsg]=useState(""),[newName,setNewName]=useState(""),[record,setRecord]=useState<CommandId|null>(null),[deleteName,setDelete]=useState("");
  const el=useRef<HTMLDialogElement>(null);
  const latestClose=useRef(onClose); latestClose.current=onClose;
  useEffect(()=>{navigate(sectionOf(section));},[section]);
  useEffect(()=>{
    const dialog=el.current; if(!dialog)return;
    const oldFocus=document.activeElement;dialog.showModal();
    dialog.querySelector<HTMLButtonElement>(".pref-close")?.focus();
    return ()=>{dialog.close();if(oldFocus instanceof HTMLElement&&oldFocus.isConnected)oldFocus.focus();};
  },[]);
  const {settings:s,update}=prefs;
  const go=(id:PreferenceSection)=>{setMsg("");setRecord(null);setDelete("");navigate(id);};
  const attempt=(f:()=>void)=>{try{f();setMsg("");return true;}catch(e){setMsg(e instanceof Error?e.message:String(e));return false;}};
  const exitAction=(action:()=>void)=>{onClose();action();};
  const toggle=(id:"primarySidebar"|"secondarySidebar"|"panel"|"autoSave"|"minimap",label:string,hint:string)=>
    <Line key={id} label={label} hint={hint}><Toggle label={label} checked={s[id]} onChange={x=>attempt(()=>update({[id]:x}))}/></Line>;
  const readableError=msg||prefs.error;
  return <dialog className="obs-preferences" ref={el} aria-labelledby="pref-title" onCancel={e=>{e.preventDefault();if(record){setRecord(null);return;}latestClose.current();}} onClick={e=>{
    if(e.target!==el.current)return;const r=el.current.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose();
  }}>
    <header className="pref-header"><Settings2 size={16}/><strong id="pref-title">Preferências</strong><span title="Perfil ativo"><Users size={13}/>{prefs.activeProfile}</span><button type="button" className="pref-close" aria-label="Fechar preferências" title="Fechar (Esc)" onClick={onClose}><X size={16}/></button></header>
    <div className="pref-content"><nav aria-label="Seções de preferências">{(Object.keys(pages) as PreferenceSection[]).map(id=>{const {icon:Icon,name}=pages[id];return <button key={id} aria-current={page===id?"page":undefined} onClick={()=>go(id)}><Icon size={15}/>{name}</button>})}</nav>
    <main className="pref-body"><h2>{pages[page].name}</h2>
    {!prefs.ready&&!readableError&&<p role="status">Carregando preferências…</p>}
    {readableError&&<p role="alert" className="pref-alert">{readableError}</p>}
    <fieldset disabled={!prefs.ready}>
      {page==="settings"&&<>
        <Line label="Densidade" hint="Compacta deixa mais linhas de arquivo visíveis."><select aria-label="Densidade" value={s.density} onChange={e=>attempt(()=>update({density:e.target.value==="compact"?"compact":"comfortable"}))}><option value="compact">Compacta</option><option value="comfortable">Confortável</option></select></Line>
        <Line label="Fonte do código" hint="Tamanho dos caracteres no editor, em pixels."><select aria-label="Fonte do código" value={s.fontSize} onChange={e=>attempt(()=>update({fontSize:Number(e.target.value)}))}>{Array.from({length:15},(_,i)=>i+10).map(n=><option key={n} value={n}>{n} px</option>)}</select></Line>
        <Line label="Escala da interface" hint="Ajusta menus, abas e linhas do explorador."><select aria-label="Escala da interface" value={s.uiZoom} onChange={e=>attempt(()=>update({uiZoom:Number(e.target.value)}))}>{[...new Set([80,90,100,110,125,150,s.uiZoom])].sort((a,b)=>a-b).map(n=><option key={n} value={n}>{n}%</option>)}</select></Line>
        {toggle("autoSave","Salvar automaticamente","Quando ativado, salva alterações em arquivos já nomeados.")}
      </>}
      {page==="terminal"&&<>
        <Line label="Perfil padrão do terminal" hint="Aplica-se a novas sessões; sessões abertas não são alteradas.">
          <select aria-label="Perfil padrão do terminal" value={s.terminalDefaultProfile} onChange={e=>{const id=e.target.value;if(isTerminalProfile(id))attempt(()=>update({terminalDefaultProfile:id}));}}>
            {terminalProfiles.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </Line>
      </>}
      {page==="layout"&&<>
        {toggle("primarySidebar","Barra lateral principal","Explorador de arquivos e extensões.")}
        {toggle("secondarySidebar","Barra lateral secundária","Área adicional de ferramentas ao lado do editor.")}
        {toggle("panel","Painel inferior","Problemas, saída, depuração e terminais na coluna do editor.")}
        {toggle("minimap","Minimapa","Mostra uma visão compacta do documento em editores com espaço.")}
        <button className="pref-action" onClick={()=>{if(attempt(()=>update({primarySidebar:true,secondarySidebar:false,panel:false})))setMsg("Visibilidade padrão restaurada.");}}>Restaurar regiões padrão</button>
      </>}
      {page==="profiles"&&<>
        <p className="pref-lead">Cada perfil guarda seu layout, tema, fonte, atalhos e salvamento automático.</p>
        <div className="pref-options" role="group" aria-label="Perfis disponíveis">{prefs.profiles.map(name=><div key={name} className="pref-option-row"><button className="pref-option" aria-pressed={name===prefs.activeProfile} onClick={()=>attempt(()=>prefs.selectProfile(name))}><Users size={15}/><span>{name}</span>{name===prefs.activeProfile&&<Check size={14}/>}</button>{name!=="Padrão"&&<button className="pref-icon" aria-label={"Excluir perfil "+name} title={"Excluir perfil "+name} onClick={()=>setDelete(name)}><X size={14}/></button>}</div>)}</div>
        {deleteName&&<div className="pref-confirm" role="group" aria-label="Confirmar exclusão de perfil"><p>Excluir as preferências do perfil “{deleteName}”? Seus arquivos não serão alterados.</p><button onClick={()=>setDelete("")}>Cancelar</button><button onClick={()=>{if(attempt(()=>prefs.deleteProfile(deleteName)))setDelete("");}}>Excluir perfil</button></div>}
        <form className="pref-form" onSubmit={e=>{e.preventDefault();if(attempt(()=>prefs.createProfile(newName)))setNewName("");}}><label htmlFor="profile-name">Novo perfil a partir do atual</label><div><input id="profile-name" value={newName} maxLength={40} autoComplete="off" placeholder="Nome do perfil" onChange={e=>setNewName(e.target.value)}/><button disabled={!newName.trim()}>Criar perfil</button></div></form>
      </>}
      {page==="shortcuts"&&<>
        <p className="pref-lead">Selecione um atalho e pressione a nova combinação. Esc cancela.</p>
        {(Object.keys(commands) as CommandId[]).map(id=><Line key={id} label={commands[id][0]}><button aria-label={"Alterar atalho: "+commands[id][0]} aria-pressed={record===id} className="pref-key" onClick={()=>{setRecord(record===id?null:id);setMsg("");}} onBlur={()=>{if(record===id)setRecord(null);}} onKeyDown={e=>{
          if(record!==id)return;e.preventDefault();e.stopPropagation();
          if(e.key==="Escape"){setRecord(null);return;}
          if(["Control","Shift","Alt","Meta"].includes(e.key))return;
          const combo=comboOf(e.nativeEvent);if(!combo){setMsg("Combinação reservada ou inválida. Use Ctrl (ou Ctrl+Shift) e uma letra, número ou F1–F12.");return;}
          if(attempt(()=>prefs.setBinding(id,combo)))setRecord(null);
        }}>{record===id?"Pressione as teclas…":<kbd>{prefs.bindings[id]}</kbd>}</button></Line>)}
        <button className="pref-action" onClick={()=>{if(attempt(prefs.resetBindings))setMsg("Atalhos padrão restaurados.");}}>Restaurar atalhos padrão</button>
        <details className="pref-details"><summary>Atalhos de edição e navegação fixos</summary>{Object.entries(fixedShortcuts).map(([kbd,label])=><Line key={kbd} label={label}><kbd>{kbd}</kbd></Line>)}</details>
      </>}
      {page==="themes"&&<>
        <p className="pref-lead">Escolha um tema para este perfil. Temas importados aparecem nesta lista.</p>
        <div className="pref-options pref-theme-options" role="group" aria-label="Temas disponíveis">{(themes.some(x=>x.id==="builtin")?themes:[{id:"builtin",label:"Dark+ (padrão)"},...themes]).map(t=><button className="pref-option pref-theme-option" key={t.id} title={t.label} aria-pressed={s.theme===t.id} onClick={()=>attempt(()=>{update({theme:t.id});onSelectTheme?.(t.id);})}><Palette size={15} aria-hidden="true"/><span>{t.label}</span>{s.theme===t.id&&<Check size={14} aria-hidden="true"/>}</button>)}</div>
      </>}
      {page==="snippets"&&<>
        <p className="pref-lead">Insira um trecho reutilizável no arquivo em edição. Os snippets importados ficam na biblioteca de extensões.</p>
        {onOpenSnippets?<button className="pref-action" onClick={()=>exitAction(onOpenSnippets)}>Abrir biblioteca de snippets</button>:<p className="pref-empty">Abra um arquivo de texto para inserir snippets.</p>}
      </>}
      {page==="tasks"&&<>
        <p className="pref-lead">Consulte as tarefas declaradas no projeto. Abrir esta tela nunca executa comandos.</p>
        {!!tasks.length&&<ul className="pref-tasks">{tasks.map((t,i)=><li key={i}><FileCode2 size={14}/><span>{t.label}</span><small>{t.type}</small></li>)}</ul>}
        {!tasks.length&&<p className="pref-empty">Nenhuma tarefa carregada nesta lista.</p>}
        {onOpenTasks&&<button className="pref-action" onClick={()=>exitAction(onOpenTasks)}>Ver tarefas do projeto</button>}
      </>}
    </fieldset></main></div>
  </dialog>;
}

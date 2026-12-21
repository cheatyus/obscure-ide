import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, LayoutGroup, m, useReducedMotion } from "motion/react";
import { Braces, Check, FileCode2, Keyboard, LayoutDashboard, MessageSquare, Palette, Settings2, SquareTerminal, Users, X } from "lucide-react";
import { commands, comboOf, fixedShortcuts, isTerminalProfile, terminalProfiles, type CommandId, type Prefs } from "./prefs";
import {isLocale, localeOptions, useI18n} from "./i18n";
import { activityPositions, choosePanelAlignment, layoutPreset, layoutPresets, panelAlignments, panelPositions, primarySides, resetWorkbenchLayout } from "./workbench-layout";
import { builtinThemeColors } from "./theme";
import "./compact.css";

const pages = {
  settings: {name:"Configurações",icon:Settings2}, terminal:{name:"Terminal",icon:SquareTerminal}, layout:{name:"Layout",icon:LayoutDashboard},
  chat:{name:"Chat",icon:MessageSquare},
  profiles:{name:"Perfis",icon:Users}, shortcuts:{name:"Atalhos",icon:Keyboard},
  themes:{name:"Temas",icon:Palette}, snippets:{name:"Snippets",icon:Braces}, tasks:{name:"Tarefas",icon:FileCode2},
} as const;
export type PreferenceSection=keyof typeof pages;
type Props={
  prefs:Prefs;section:string;onClose():void; chatConnections?:ReactNode;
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
const layoutLabels = {
  left:"Esquerda", right:"Direita", top:"Topo", bottom:"Embaixo", side:"Na lateral", hidden:"Oculta",
  center:"Centralizado", justify:"Justificado",
  default:"Padrão", focus:"Foco no editor", terminal:"Com painel",
} as const;
type LayoutChoice = keyof typeof layoutLabels;
function LayoutSelect<T extends LayoutChoice>({label, choices, value, onChange, custom, emptyLabel}:{
  label:string; choices:readonly T[]; value:T|""; onChange:(value:T)=>void; custom?:boolean; emptyLabel?:string;
}){
  const {t}=useI18n();
  return <select aria-label={label} value={value} onChange={e=>{
    const option=choices.find(key=>key===e.target.value);
    if(option)onChange(option);
  }}>
    {custom&&<option value="" disabled>{emptyLabel ?? t("Personalizado")}</option>}
    {choices.map(key=><option key={key} value={key}>{t(layoutLabels[key])}</option>)}
  </select>;
}

function LayoutPreferences({prefs,attempt,onReset}:{
  prefs:Prefs;attempt:(action:()=>void)=>boolean;onReset:()=>void;
}){
  const {t}=useI18n();
  const {settings:s,update,setLayout}=prefs;
  const layout=s.layout;
  const selected=layoutPresets.find(key=>{
    const next=layoutPreset(key,layout);
    return next.primarySidebar===s.primarySidebar && next.secondarySidebar===s.secondarySidebar && next.panel===s.panel
      && next.layout.primarySide===layout.primarySide && next.layout.panelPosition===layout.panelPosition
      && next.layout.panelAlignment===layout.panelAlignment && next.layout.activityPosition===layout.activityPosition && next.layout.statusBarVisible===layout.statusBarVisible;
  }) ?? "";
  const visibility=(id:"primarySidebar"|"secondarySidebar"|"panel"|"minimap",label:string,hint?:string)=>
    <Line label={label} hint={hint}><Toggle label={label} checked={s[id]} onChange={checked=>attempt(()=>update({[id]:checked}))}/></Line>;
  const select=<T extends LayoutChoice,>(label:string, choices:readonly T[], value:T|"", apply:(choice:T)=>void, custom=false)=>
    <Line label={label}><LayoutSelect label={label} choices={choices} value={value} onChange={choice=>attempt(()=>apply(choice))} custom={custom}/></Line>;
  const status=t("Mostrar barra de status"), alignmentLabel=t("Alinhamento do painel");
  const verticalPanel=layout.panelPosition==="left" || layout.panelPosition==="right";
  return <>
    {select(t("Modelos de disposição"),layoutPresets,selected,choice=>update(layoutPreset(choice,layout)),true)}
    {visibility("primarySidebar",t("Barra lateral principal"),t("Explorador de arquivos e extensões."))}
    {select(t("Posição da barra principal"),primarySides,layout.primarySide,primarySide=>setLayout({primarySide}))}
    {visibility("secondarySidebar",t("Barra lateral secundária"),t("Área adicional de ferramentas ao lado do editor."))}
    {visibility("panel",layout.panelPosition==="bottom"?t("Painel inferior"):t("Painel"),t("Problemas, saída, depuração e terminais na coluna do editor."))}
    {select(t("Posição do painel"),panelPositions,layout.panelPosition,panelPosition=>setLayout({panelPosition}))}
    <Line label={alignmentLabel}><LayoutSelect label={alignmentLabel} choices={panelAlignments}
      value={verticalPanel?"":layout.panelAlignment} custom={verticalPanel} emptyLabel={t("Sem alinhamento horizontal")}
      onChange={alignment=>attempt(()=>setLayout(choosePanelAlignment(layout,alignment)))}/></Line>
    {select(t("Posição da barra de atividades"),activityPositions,layout.activityPosition,activityPosition=>setLayout({activityPosition}))}
    <Line label={status}><Toggle label={status} checked={layout.statusBarVisible} onChange={value=>attempt(()=>setLayout({statusBarVisible:value}))}/></Line>
    {visibility("minimap",t("Minimapa"),t("Mostra uma visão compacta do documento em editores com espaço."))}
    <button type="button" className="pref-action" onClick={()=>{if(attempt(()=>update(resetWorkbenchLayout())))onReset();}}>{t("Restaurar regiões padrão")}</button>
  </>;
}
export function PreferencesPanel({prefs,section,onClose,onOpenSnippets,onOpenTasks,chatConnections,themes=[],onSelectTheme,tasks=[]}:Props){
  const {t}=useI18n();
  const navId = useId();
  const reduced = useReducedMotion();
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
  const toggle=(id:"autoSave",label:string,hint:string)=>
    <Line key={id} label={label} hint={hint}><Toggle label={label} checked={s[id]} onChange={x=>attempt(()=>update({[id]:x}))}/></Line>;
  const readableError=msg||prefs.error;
  return <dialog className="obs-preferences" ref={el} aria-labelledby="pref-title" onCancel={e=>{e.preventDefault();if(record){setRecord(null);return;}latestClose.current();}} onClick={e=>{
    if(e.target!==el.current)return;const r=el.current.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose();
  }}>
    <header className="pref-header">
      <i className="pref-header-badge" aria-hidden="true"><Settings2 size={15}/></i>
      <strong id="pref-title">{t("Preferências")}</strong>
      <span className="pref-profile-chip" title={t("Perfil ativo")}><Users size={13}/>{prefs.activeProfile==="Padrão"?t("Padrão"):prefs.activeProfile}</span>
      <button type="button" className="pref-close" aria-label={t("Fechar preferências")} title={t("Fechar (Esc)")} onClick={onClose}><X size={16}/></button>
    </header>
    <div className="pref-content">
      <LayoutGroup id={`obs-pref-nav-${navId}`}>
        <nav aria-label={t("Seções de preferências")}>
          {(Object.keys(pages) as PreferenceSection[]).map(id=>{
            const {icon:Icon,name}=pages[id];
            const active = page===id;
            return <button key={id} aria-current={active?"page":undefined} onClick={()=>go(id)}>
              {active && (
                <m.span
                  layoutId="obs-pref-nav-pill"
                  className="obs-pref-nav-pill"
                  aria-hidden="true"
                  transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 450, damping: 24, mass: 0.68 }}
                />
              )}
              <Icon size={15} aria-hidden="true"/>
              <span className="pref-nav-label">{t(name)}</span>
            </button>;
          })}
        </nav>
      </LayoutGroup>
    <main className="pref-body"><h2>{t(pages[page].name)}</h2>
    {!prefs.ready&&!readableError&&<p role="status">{t("Carregando preferências…")}</p>}
    {readableError&&<p role="alert" className="pref-alert">{readableError}</p>}
    <fieldset disabled={!prefs.ready}>
      <AnimatePresence mode="popLayout" initial={false}>
        <m.div
          key={page}
          className="pref-page-frame"
          initial={reduced ? { opacity: 1 } : { opacity: 0, y: 5 }}
          animate={{ opacity: 1, y: 0 }}
          exit={reduced ? { opacity: 0 } : { opacity: 0 }}
          transition={reduced ? { duration: 0 } : { duration: 0.14, ease: [0.22, 1, 0.36, 1] }}
        >
      {page==="settings"&&<>
        <Line label={t("Idioma da interface")} hint={t("A interface muda na hora; arquivos e comandos não mudam.")}>
          <select id="pref-language" aria-label={t("Idioma da interface")} value={s.locale} onChange={e=>{
            const id=e.target.value;
            if(isLocale(id))attempt(()=>update({locale:id}));
          }}>
            {localeOptions.map(option=><option key={option.id} value={option.id} lang={option.id}>{option.label}</option>)}
          </select>
        </Line>
        <Line label={t("Densidade")} hint={t("Compacta deixa mais linhas de arquivo visíveis.")}><select aria-label={t("Densidade")} value={s.density} onChange={e=>attempt(()=>update({density:e.target.value==="compact"?"compact":"comfortable"}))}><option value="compact">{t("Compacta")}</option><option value="comfortable">{t("Confortável")}</option></select></Line>
        <Line label={t("Fonte do código")} hint={t("Tamanho dos caracteres no editor, em pixels.")}><select aria-label={t("Fonte do código")} value={s.fontSize} onChange={e=>attempt(()=>update({fontSize:Number(e.target.value)}))}>{Array.from({length:15},(_,i)=>i+10).map(n=><option key={n} value={n}>{n} px</option>)}</select></Line>
        <Line label={t("Escala da interface")} hint={t("Ajusta menus, abas e linhas do explorador.")}><select aria-label={t("Escala da interface")} value={s.uiZoom} onChange={e=>attempt(()=>update({uiZoom:Number(e.target.value)}))}>{[...new Set([80,90,100,110,125,150,s.uiZoom])].sort((a,b)=>a-b).map(n=><option key={n} value={n}>{n}%</option>)}</select></Line>
        {toggle("autoSave",t("Salvar automaticamente"),t("Quando ativado, salva alterações em arquivos já nomeados."))}
      </>}
      {page==="terminal"&&<>
        <Line label={t("Perfil padrão do terminal")} hint={t("Aplica-se a novas sessões; sessões abertas não são alteradas.")}>
          <select aria-label={t("Perfil padrão do terminal")} value={s.terminalDefaultProfile} onChange={e=>{const id=e.target.value;if(isTerminalProfile(id))attempt(()=>update({terminalDefaultProfile:id}));}}>
            {terminalProfiles.map(p=><option key={p.id} value={p.id}>{p.id==="cmd"?t(p.label):p.label}</option>)}
          </select>
        </Line>
      </>}
      {page==="chat"&&chatConnections}
      {page==="layout"&&<LayoutPreferences prefs={prefs} attempt={attempt} onReset={()=>setMsg(t("Layout padrão restaurado."))}/>}
      {page==="profiles"&&<>
        <p className="pref-lead">{t("Cada perfil guarda seu layout, tema, fonte, atalhos e salvamento automático.")}</p>
        <div className="pref-options" role="group" aria-label={t("Perfis disponíveis")}>{prefs.profiles.map(name=><div key={name} className="pref-option-row"><button className="pref-option" aria-pressed={name===prefs.activeProfile} onClick={()=>attempt(()=>prefs.selectProfile(name))}><Users size={15}/><span>{name==="Padrão"?t("Padrão"):name}</span>{name===prefs.activeProfile&&<Check size={14}/>}</button>{name!=="Padrão"&&<button className="pref-icon" aria-label={t("Excluir perfil {name}",{name})} title={t("Excluir perfil {name}",{name})} onClick={()=>setDelete(name)}><X size={14}/></button>}</div>)}</div>
        {deleteName&&<div className="pref-confirm" role="group" aria-label={t("Confirmar exclusão de perfil")}><p>{t("Excluir as preferências do perfil “{name}”? Seus arquivos não serão alterados.",{name:deleteName})}</p><button onClick={()=>setDelete("")}>{t("Cancelar")}</button><button onClick={()=>{if(attempt(()=>prefs.deleteProfile(deleteName)))setDelete("");}}>{t("Excluir perfil")}</button></div>}
        <form className="pref-form" onSubmit={e=>{e.preventDefault();if(attempt(()=>prefs.createProfile(newName)))setNewName("");}}><label htmlFor="profile-name">{t("Novo perfil a partir do atual")}</label><div><input id="profile-name" value={newName} maxLength={40} autoComplete="off" placeholder={t("Nome do perfil")} onChange={e=>setNewName(e.target.value)}/><button disabled={!newName.trim()}>{t("Criar perfil")}</button></div></form>
      </>}
      {page==="shortcuts"&&<>
        <p className="pref-lead">{t("Selecione um atalho e pressione a nova combinação. Esc cancela.")}</p>
        {(Object.keys(commands) as CommandId[]).map(id=><Line key={id} label={t(commands[id][0])}><button aria-label={t("Alterar atalho: {command}",{command:t(commands[id][0])})} aria-pressed={record===id} className="pref-key" onClick={()=>{setRecord(record===id?null:id);setMsg("");}} onBlur={()=>{if(record===id)setRecord(null);}} onKeyDown={e=>{
          if(record!==id)return;e.preventDefault();e.stopPropagation();
          if(e.key==="Escape"){setRecord(null);return;}
          if(["Control","Shift","Alt","Meta"].includes(e.key))return;
          const combo=comboOf(e.nativeEvent);if(!combo){setMsg(t("Combinação reservada ou inválida. Use Ctrl (ou Ctrl+Shift) e uma letra, número ou F1–F12."));return;}
          if(attempt(()=>prefs.setBinding(id,combo)))setRecord(null);
        }}>{record===id?t("Pressione as teclas…"):<kbd>{prefs.bindings[id]}</kbd>}</button></Line>)}
        <button className="pref-action" onClick={()=>{if(attempt(prefs.resetBindings))setMsg(t("Atalhos padrão restaurados."));}}>{t("Restaurar atalhos padrão")}</button>
        <details className="pref-details"><summary>{t("Atalhos de edição e navegação fixos")}</summary>{Object.entries(fixedShortcuts).map(([kbd,label])=><Line key={kbd} label={t(label)}><kbd>{kbd}</kbd></Line>)}</details>
      </>}
      {page==="themes"&&<>
        <p className="pref-lead">{t("Escolha um tema para este perfil. Temas importados aparecem nesta lista.")}</p>
        <div className="pref-options pref-theme-options" role="group" aria-label={t("Temas disponíveis")}>{(themes.some(x=>x.id==="builtin")?themes:[{id:"builtin",label:"Dark+ (padrão)"},...themes]).map(item=>{const colors=builtinThemeColors(item.id);const wfBg=colors?.["editor.background"]||"#1b1f2a";const wfSide=colors?.["sideBar.background"]||colors?.["editor.background"]||"#141821";const wfAcc=colors?.["textLink.foreground"]||colors?.["focusBorder"]||colors?.["button.background"]||"#4daafc";const wfSyn=colors?.["syntax.keyword"]||colors?.["syntax.type"]||"#7dd3fc";const wfStr=colors?.["syntax.string"]||wfAcc;const wfFn=colors?.["syntax.function"]||colors?.["editor.foreground"]||"#cbd5e1";return <button className="pref-option pref-theme-option" key={item.id} title={item.id.startsWith("builtin")?t(item.label):item.label} aria-pressed={s.theme===item.id} onClick={()=>attempt(()=>{update({theme:item.id});onSelectTheme?.(item.id);})}><span className="pref-theme-wireframe" aria-hidden="true" style={{background:wfBg}}><span className="pref-wf-side" style={{background:wfSide}}><i style={{background:wfAcc}}/></span><span className="pref-wf-code"><span className="pref-wf-tab" style={{background:wfAcc}}/><span className="pref-wf-line w1" style={{background:wfSyn}}/><span className="pref-wf-line w2" style={{background:wfStr}}/><span className="pref-wf-line w3" style={{background:wfFn}}/></span></span><span className="pref-theme-meta"><Palette size={14} aria-hidden="true"/><span className="pref-theme-title">{item.id.startsWith("builtin")?t(item.label):item.label}</span><span className="pref-theme-swatches" aria-hidden="true">{[wfBg,wfAcc,wfSyn].map((c,idx)=><i key={idx} className="pref-theme-swatch" style={{background:c}}/>)}</span>{s.theme===item.id&&<Check size={14} aria-hidden="true"/>}</span></button>;})}</div>
      </>}
      {page==="snippets"&&<>
        <p className="pref-lead">{t("Insira um trecho reutilizável no arquivo em edição. Os snippets importados ficam na biblioteca de extensões.")}</p>
        {onOpenSnippets?<button className="pref-action" onClick={()=>exitAction(onOpenSnippets)}>{t("Abrir biblioteca de snippets")}</button>:<p className="pref-empty">{t("Abra um arquivo de texto para inserir snippets.")}</p>}
      </>}
      {page==="tasks"&&<>
        <p className="pref-lead">{t("Consulte as tarefas declaradas no projeto. Abrir esta tela nunca executa comandos.")}</p>
        {!!tasks.length&&<ul className="pref-tasks">{tasks.map((t,i)=><li key={i}><FileCode2 size={14}/><span>{t.label}</span><small>{t.type}</small></li>)}</ul>}
        {!tasks.length&&<p className="pref-empty">{t("Nenhuma tarefa carregada nesta lista.")}</p>}
        {onOpenTasks&&<button className="pref-action" onClick={()=>exitAction(onOpenTasks)}>{t("Ver tarefas do projeto")}</button>}
      </>}
        </m.div>
      </AnimatePresence>
    </fieldset></main></div>
  </dialog>;
}

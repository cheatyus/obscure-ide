import { useI18n } from "../i18n";
import { lazy, Suspense, useEffect, useReducer, useRef, useState } from "react";
import type { CSSProperties, FormEvent, KeyboardEvent, MouseEvent } from "react";
import {
  ArrowDown, ArrowUp, Bug, ChevronDown, ChevronRight, Code2, Columns2, Ellipsis,
  Folder, Hammer, History, Play, Plus, RefreshCw, Search, Terminal, X, Square,
  SquareArrowOutUpRight, Settings2, Trash2,
} from "lucide-react";
import { ContextMenu, type ContextPosition, type MenuAction } from "./ContextMenu";
import { WorkbenchPicker } from "./WorkbenchPicker";
import { TerminalLog } from "./TerminalLog";
import type { RunAction } from "../bridge";
import { shellDisplayName, type SessionTools, type WorkbenchSession } from "../workbenchSessions";

const XtermSurface = lazy(() => import("./XtermSurface"));

type FolderChoice = { id: string; name: string };
type CommandHistory = { items: string[]; index: number; draft: string };
type Meta = { name?: string; color?: "theme"|"ok"|"notice"; icon?: "terminal"|"code"|"folder" };
export type TerminalMemory = {
  recall: Map<string, CommandHistory>;
  drafts: Map<string, string>;
  meta: Map<string, Meta>;
  split: [string, string] | null;
  ratio: 35 | 50 | 65;
  recentFolders: string[];
};
export function terminalMemory(): TerminalMemory {
  return { recall: new Map(), drafts: new Map(), meta: new Map(), split: null, ratio: 50, recentFolders: [] };
}
type MenuKind = "launch" | "actions" | "session" | "tasks";
type Props = {
  shell: SessionTools;
  folderId: string | null;
  ready: boolean;
  selected: string;
  select: (id: string) => void;
  memory: TerminalMemory;
  defaultProfile?: string;
  onSetDefaultProfile?: (id: string) => void;
  onOpenInEditor?: () => void;
  onDockBelowEditor: () => void;
  dockedInEditor?: boolean;
  onOpenNewWindow?: (profile: string, folderId: string|null) => void;
  onOpenTerminalSettings?: () => void;
  onRunActiveFile?: () => void;
  activeFileAction?: RunAction;
  getSelectedText?: () => string;
  workingFolders: readonly FolderChoice[];
  launchDebug?: () => void;
};

export function TerminalPane({
  shell, folderId, ready, selected, select, memory, defaultProfile, onSetDefaultProfile,
  onOpenInEditor, onDockBelowEditor, dockedInEditor, onOpenNewWindow, onOpenTerminalSettings, onRunActiveFile, activeFileAction,
  getSelectedText, workingFolders, launchDebug,
}: Props) {
  const { t } = useI18n();
  const api = window.pywebview?.api;
  const sessions = shell.sessions.filter(session => session.kind !== "debug");
  const current = sessions.find(s => s.id === selected) ?? sessions.at(-1);
  const available = shell.profiles.find(p => p.id === (defaultProfile ?? "cmd") && p.available)
    ?? shell.profiles.find(p => p.available);
  const input = (current && memory.drafts.get(current.id)) ?? "";
  const [feedback, setFeedback] = useState("");
  const [search, showSearch] = useState(false);
  const [rename, setRename] = useState<string | null>(null);
  const [menu, showMenu] = useState<{ kind: MenuKind; position: ContextPosition } | null>(null);
  const [tasks, setTasks] = useState<readonly {id:string;label:string}[]>([]);
  const [taskFolder, setTaskFolder] = useState<string | null>(null);
  const [ , refresh] = useReducer((n:number) => n + 1, 0);
  const actionsAnchor = useRef<HTMLButtonElement>(null);
  const command = useRef<HTMLInputElement>(null);
  const isInteractive = (s?: WorkbenchSession) => !!s?.running && !["run", "task"].includes(s.kind);
  const liveTerminal = (s?: WorkbenchSession) => s?.interactive === true &&
    s.transport === "conpty" && typeof api?.session_terminal_write === "function";
  const displayName = (s: WorkbenchSession) => memory.meta.get(s.id)?.name ?? shellDisplayName(s.profile, s.label, t);
  const splitSessions = memory.split?.map(id => sessions.find(s => s.id === id)).filter((s):s is WorkbenchSession => !!s) ?? [];
  const split = splitSessions.length === 2 && splitSessions.some(s => s.id === current?.id);
  const rendered = split ? splitSessions : current ? [current] : [];

  useEffect(() => {
    setFeedback("");
    setRename(null);
    if (isInteractive(current) && !liveTerminal(current)) command.current?.focus({ preventScroll: true });
  }, [current?.id]);

  function setInput(value: string | ((previous: string) => string)) {
    if (!current) return;
    const next = typeof value === "function" ? value(memory.drafts.get(current.id) ?? "") : value;
    if (next) memory.drafts.set(current.id, next);
    else memory.drafts.delete(current.id);
    refresh();
  }
  function removeSession(id: string) {
    shell.remove(id);
    memory.meta.delete(id);
    memory.recall.delete(id);
    memory.drafts.delete(id);
  }

  function patch(id: string, value: Meta) {
    memory.meta.set(id, { ...memory.meta.get(id), ...value });
    refresh();
  }
  function rememberFolder(folder: string|null) {
    if (folder) memory.recentFolders = [folder, ...memory.recentFolders.filter(id => id !== folder)].slice(0, 10);
  }
  async function start(profile: string, folder = folderId, beside = false) {
    const newSession = await shell.start(profile, folder);
    if (!newSession) return;
    rememberFolder(folder);
    if (beside && current) memory.split = [current.id, newSession.id];
    select(newSession.id);
    refresh();
  }
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!current || !isInteractive(current) || shell.pending) return;
    const line = input;
    const id = current.id;
    const reply = await shell.send(id, line);
    if (!reply) return;
    const history = memory.recall.get(id) ?? { items: [], index: 0, draft: "" };
    if (line.trim() && history.items.at(-1) !== line) history.items = [...history.items.slice(-39), line];
    history.index = history.items.length;
    history.draft = "";
    memory.recall.set(id, history);
    setInput(prev => prev === line ? "" : prev);
    setFeedback("");
    command.current?.focus({ preventScroll: true });
  }
  function stepHistory(direction: -1|1) {
    const history = current && memory.recall.get(current.id);
    if (!history?.items.length) return;
    if (direction < 0 && history.index === history.items.length) history.draft = input;
    history.index = Math.min(history.items.length, Math.max(0, history.index + direction));
    setInput(history.items[history.index] ?? history.draft);
    command.current?.focus({ preventScroll: true });
  }
  function inputKeys(event: KeyboardEvent<HTMLInputElement>) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.nativeEvent.isComposing) return;
    if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
    stepHistory(event.key === "ArrowUp" ? -1 : 1);
    event.preventDefault();
  }
  function context(event: MouseEvent, kind: MenuKind) {
    event.preventDefault();
    event.stopPropagation();
    showMenu({kind, position:{x:event.clientX,y:event.clientY}});
  }
  function anchor(event: MouseEvent<HTMLElement>, kind: MenuKind) {
    showMenu(menu?.kind === kind ? null : {kind, position:{anchor:event.currentTarget}});
  }
  async function listTasks(folder: string) {
    const list = await shell.listTasks(folder);
    if (!list) return;
    setTasks(list.slice(0,100));
    setTaskFolder(folder);
    if (actionsAnchor.current) showMenu({kind:"tasks", position:{anchor:actionsAnchor.current}});
  }
  async function executeTask(id: string) {
    if (!taskFolder) return;
    const row = await shell.runTask(taskFolder, id);
    if (row) select(row.id);
  }
  async function executeSelected() {
    if (!current || !isInteractive(current)) return;
    const text = getSelectedText?.();
    if (!text?.trim() || /[\x00-\x1f\x7f]/.test(text) || new TextEncoder().encode(text).length > 4096) {
      setFeedback(t("Selecione uma única linha de comando válida no editor."));
      return;
    }
    // The native bridge displays the selected command and confirms before sending.
    await shell.runSelected(current.id, text);
  }

  const busy = !ready || !!shell.pending;
  const describe = (p: typeof shell.profiles[number]) => {
    const profile = shellDisplayName(p.id, p.label, t);
    return p.available ? profile : t("{profile} · indisponível", { profile });
  };
  const startup = shell.profiles.map((p):MenuAction => ({
    label: describe(p), icon: Terminal, group: t("Perfil"), disabled: busy || !p.available,
    run: () => void start(p.id),
  }));
  const launch: MenuAction[] = [
    ...startup,
    {label:t("JavaScript Debug"),group:t("Perfil"),icon:Bug,disabled:busy||!launchDebug,run:()=>launchDebug?.()},
    {
      label:t("Dividir terminal"),icon:Columns2,group:t("Sessão"),disabled:busy || !current || !available,
      children:shell.profiles.map(p=>({label:describe(p),icon:Terminal,disabled:!p.available,run:()=>void start(p.id,folderId,true)})),
    },
    ...(onSetDefaultProfile ? [{
      label:t("Definir perfil padrão"),icon:Settings2,group:t("Sessão"),disabled:busy || !available,
      children:shell.profiles.map(p=>({label:describe(p),disabled:!p.available,checked:p.id === available?.id,run:()=>onSetDefaultProfile(p.id)})),
    }] : []),
    ...(onOpenNewWindow ? [{
      label:t("Nova janela de terminal"),icon:SquareArrowOutUpRight,group:t("Sessão"),disabled:busy || !available,
      children:shell.profiles.map(p=>({label:describe(p),icon:Terminal,disabled:!p.available,run:()=>onOpenNewWindow(p.id,folderId)})),
    }] : []),
    {label:t("Atualizar perfis"),icon:RefreshCw,group:t("Perfis"),disabled:busy || shell.profilesStatus==="loading",run:()=>void shell.refresh()},
  ];
  const h = current && memory.recall.get(current.id);
  const folders = [...workingFolders].sort((a,b) =>
    (memory.recentFolders.indexOf(a.id)+11)%11 - (memory.recentFolders.indexOf(b.id)+11)%11);
  const selectedMeta = current && memory.meta.get(current.id);
  const sessionOptions: MenuAction[] = current ? [
    {label:t("Renomear sessão"),group:t("Sessão"),run:()=>setRename(displayName(current))},
    {label:t("Cor da sessão"),group:t("Sessão"),children:([
      ["theme",t("Padrão do tema")],["ok",t("Verde")],["notice",t("Âmbar")],
    ] as const).map(([color,label])=>({label,checked:(selectedMeta?.color??"theme")===color,run:()=>patch(current.id,{color})}))},
    {label:t("Ícone da sessão"),group:t("Sessão"),children:([
      ["terminal",t("Terminal")],["code",t("Código")],["folder",t("Pasta")],
    ] as const).map(([icon,label])=>({label,checked:(selectedMeta?.icon??"terminal")===icon,run:()=>patch(current.id,{icon})}))},
    {label:t("Largura da divisão"),group:t("Sessão"),disabled:!split,children:([35,50,65] as const).map(ratio=>({
      label:ratio===50 ? t("Painéis iguais") : ratio===65 ? t("Ampliar o painel esquerdo") : t("Ampliar o painel direito"),
      checked:memory.ratio===ratio,run:()=>{memory.ratio=ratio;refresh();},
    }))},
    ...(split ? [{label:t("Desfazer divisão"),icon:Columns2,group:t("Sessão"),run:()=>{memory.split=null;refresh();}}] : []),
    current.running
      ? {label:t("Encerrar sessão"),icon:Square,group:t("Encerramento"),danger:true,disabled:busy,run:()=>void shell.stop(current)}
      : {label:t("Remover sessão encerrada"),icon:X,group:t("Encerramento"),disabled:current.draining,run:()=>{removeSession(current.id);}},
  ] : [];
  const actions: MenuAction[] = [
    {label:t("Acoplar abaixo do editor"),icon:SquareArrowOutUpRight,group:t("Painel"),run:onDockBelowEditor},
    {label:t("Buscar na saída"),icon:Search,group:t("Saída"),disabled:!current,key:"Ctrl+F",run:()=>showSearch(true)},
    {label:t("Comando anterior"),icon:ArrowUp,group:t("Saída"),disabled:!isInteractive(current)||!h?.items.length,key:"↑",run:()=>stepHistory(-1)},
    {label:t("Próximo comando"),icon:ArrowDown,group:t("Saída"),disabled:!isInteractive(current)||!h?.items.length,key:"↓",run:()=>stepHistory(1)},
    {label:t("Limpar saída da sessão"),icon:Trash2,group:t("Saída"),disabled:!current||(!current.logs.length&&!current.clipped&&!current.screen?.logs.length&&!current.screen?.clipped),run:()=>{if(current) shell.clearLog(current.id)}},
    ...(activeFileAction && (api?.session_run_file || api?.session_file_action) ? [{label:t(activeFileAction==="build" ? "Compilar projeto ativo" : "Executar arquivo ativo"),
      icon:activeFileAction==="build" ? Hammer : Play,group:t("Executar"),disabled:busy||!onRunActiveFile,run:()=>onRunActiveFile?.()}] : []),
    ...(api?.session_run_selected && getSelectedText ? [{label:t("Executar seleção"),icon:Play,group:t("Executar"),disabled:busy||!isInteractive(current),run:()=>void executeSelected()}] : []),
    {label:t("Comandos recentes"),icon:History,group:t("Executar"),disabled:!isInteractive(current)||!h?.items.length,
      children:(h?.items.slice(-20).reverse()??[]).map((text,index)=>({
        label:(index+1)+". "+text.slice(0,100),title:t("Carregar no campo sem executar"),
        run:()=>{setInput(text); command.current?.focus({preventScroll:true});},
      }))},
    {label:t("Iniciar em uma pasta recente"),icon:Folder,group:t("Executar"),disabled:busy||!available||!folders.length,
      children:folders.slice(0,12).map((folder,index)=>({label:folder.name+(folders.some((x,i)=>i!==index&&x.name===folder.name)?" · "+(index+1):""),
        run:()=>{if(available) void start(available.id,folder.id);}}))},
    ...(api?.session_list_tasks && api?.session_run_task ? [{
      label:t("Executar tarefa"),icon:Play,group:t("Executar"),disabled:busy||(!folderId&&!folders.length),
      ...(folders.length>1 ? {children:folders.map((folder,index)=>({label:folder.name+(folders.some((x,i)=>i!==index&&x.name===folder.name)?" · "+(index+1):""),run:()=>void listTasks(folder.id)}))}
        : {run:()=>{const folder=folderId??folders[0]?.id;if(folder) void listTasks(folder)}}),
    } as MenuAction] : []),
    ...(sessionOptions.length ? [{label:t("Personalizar sessão"),icon:Settings2,group:t("Painel"),children:sessionOptions}] : []),
    ...(onOpenInEditor ? [{label:dockedInEditor?t("Mover para o painel"):t("Mover para a área do editor"),icon:SquareArrowOutUpRight,group:t("Painel"),run:onOpenInEditor}] : []),
    ...(onOpenTerminalSettings ? [{label:t("Configurações do terminal"),icon:Settings2,group:t("Painel"),run:onOpenTerminalSettings}] : []),
  ];
  const popup = menu?.kind === "launch" ? launch : menu?.kind === "session" ? sessionOptions : menu?.kind === "tasks"
    ? tasks.length ? tasks.map((t):MenuAction=>({label:t.label,icon:Play,run:()=>void executeTask(t.id)}))
      : [{label:t("Nenhuma tarefa npm nesta pasta"),disabled:true,run:()=>{}}] : actions;
  const popupTitle = menu?.kind === "launch" ? t("Opções de nova sessão") : menu?.kind === "session"
    ? t("Sessão do terminal") : menu?.kind === "tasks" ? t("Tarefas da pasta") : t("Ações do terminal");

  return <div className="wb-terminal-pane" onKeyDown={event=>{
    if (current && (event.ctrlKey||event.metaKey) && !event.altKey && event.key.toLowerCase()==="f") {
      event.preventDefault();event.stopPropagation();showSearch(value=>!value);
    }
  }}>
    <div className="wb-toolbar wb-terminal-toolbar">
      <div className="wb-launch-group" role="group" aria-label={t("Novo terminal")}>
        <button type="button" className="wb-icon-button" aria-label={t("Nova sessão")} title={available ? t("Nova sessão · {profile}", { profile: shellDisplayName(available.id, available.label, t) }) : t("Nova sessão")}
          disabled={busy || !available} onClick={()=>available&&void start(available.id)}><Plus size={16}/></button>
        <button type="button" className="wb-icon-button wb-launch-arrow" aria-label={t("Opções de nova sessão")} title={t("Opções de nova sessão")}
          aria-haspopup="menu" aria-expanded={menu?.kind==="launch"} disabled={!ready}
          onClick={event=>anchor(event,"launch")}><ChevronDown size={13}/></button>
      </div>
      <button ref={actionsAnchor} type="button" className="wb-icon-button" aria-label={t("Ações do terminal")} title={t("Ações do terminal")}
        aria-haspopup="menu" aria-expanded={menu?.kind==="actions"||menu?.kind==="tasks"}
        onClick={event=>anchor(event,"actions")}><Ellipsis size={17}/></button>
      <span className="wb-spacer"/>
      {!!sessions.length && <div className="wb-session-target" data-session-color={selectedMeta?.color}
        onContextMenu={event=>current&&context(event,"session")}>
        <WorkbenchPicker label={t("Selecionar sessão")} value={current?.id??""} onChange={select}
          icon={selectedMeta?.icon==="code"?<Code2 size={13}/>:selectedMeta?.icon==="folder"?<Folder size={13}/>:<Terminal size={13}/>}
          className="wb-session-picker"
          options={sessions.map((s,index)=>({value:s.id,label:(index+1)+". "+displayName(s),detail:s.running?undefined:t("Encerrada")}))}/>
      </div>}
      {current?.running && <button type="button" className="wb-icon-button" aria-label={t("Encerrar sessão")} title={t("Encerrar sessão")}
        disabled={busy} onClick={()=>void shell.stop(current)}><Square size={13}/></button>}
      {current && !current.running && <button type="button" className="wb-icon-button" aria-label={t("Remover sessão encerrada")} title={t("Remover sessão encerrada")}
        disabled={current.draining} onClick={()=>{removeSession(current.id);}}><X size={14}/></button>}
    </div>
    {rename !== null && current && <form className="wb-toolbar wb-rename-session" onSubmit={event=>{
      event.preventDefault();const value=rename.trim();if(value) patch(current.id,{name:value});setRename(null);
    }}>
      <input className="wb-field" autoFocus value={rename} aria-label={t("Nome da sessão")} maxLength={48} onChange={event=>setRename(event.target.value)}
        onKeyDown={event=>{if(event.key==="Escape"){event.stopPropagation();setRename(null)}}}/>
      <button type="submit" className="wb-action" disabled={!rename.trim()}>{t("Salvar nome")}</button>
      <button type="button" className="wb-icon-button" aria-label={t("Cancelar renomeação")} onClick={()=>setRename(null)}><X size={14}/></button>
    </form>}
    {rendered.length ? <div className="wb-terminal-shelves" data-split={split||undefined}
      style={{"--wb-split-ratio":memory.ratio+"%"} as CSSProperties}>
      {rendered.map(session=><div className="wb-terminal-shelf" key={session.id} data-current={session.id===current?.id||undefined}>
        {split && <button className="wb-split-heading" type="button" onClick={()=>select(session.id)}
          onContextMenu={event=>{select(session.id);context(event,"session")}}
          title={displayName(session)}>{displayName(session)}</button>}
        {liveTerminal(session) ? <Suspense fallback={<div className="wb-log-note">{t("Carregando…")}</div>}>
          <XtermSurface session={session} active={session.id===current?.id}
            resize={shell.resize} showSearch={session.id===current?.id&&search}
            select={()=>select(session.id)} toggleSearch={()=>showSearch(value=>!value)}
            closeSearch={()=>showSearch(false)}/>
        </Suspense> : <TerminalLog session={session} resize={shell.resize}
          showSearch={session.id===current?.id&&search} onCloseSearch={()=>showSearch(false)}/>}
        {session.id===current?.id && !liveTerminal(session) && isInteractive(session) && <form className="wb-command" onSubmit={event=>void send(event)}>
          <ChevronRight size={15} aria-hidden="true"/>
          <input ref={command} type="text" aria-label={t("Comando da sessão")} value={input}
            placeholder={t("Digite uma linha e pressione Enter")} autoComplete="off" autoCapitalize="off" spellCheck={false}
            maxLength={4096} onChange={event=>{setInput(event.target.value);if(feedback)setFeedback("")}}
            onPaste={event=>{if(/[\r\n\0]/.test(event.clipboardData.getData("text/plain"))){event.preventDefault();setFeedback(t("Envie apenas uma linha por vez."))}}}
            onKeyDown={inputKeys}/>
          <button type="submit" className="wb-action" disabled={!!shell.pending}>{t("Enviar")}</button>
        </form>}
      </div>)}
    </div> : <div className="wb-empty"><Terminal size={21}/><div><strong>{t("Abra um terminal local")}</strong>
      <p>{ready ? t("Use + para iniciar o perfil padrão ou escolha outro pela seta. Enter envia; ↑ e ↓ recuperam linhas.") : t("Aguardando o aplicativo desktop.")}</p></div></div>}
    {feedback && <div role="status" className="wb-hint">{feedback}</div>}
    {menu && <ContextMenu key={menu.kind} title={popupTitle} position={menu.position}
      kind="overflow" actions={popup} dismiss={()=>showMenu(null)}/>}
  </div>;
}

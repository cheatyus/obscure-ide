import { useEffect, useReducer, useRef, useState } from "react";
import type { CSSProperties, FormEvent, KeyboardEvent, MouseEvent } from "react";
import {
  ArrowDown, ArrowUp, Bug, ChevronDown, ChevronRight, Code2, Columns2, Ellipsis,
  Folder, History, Play, Plus, RefreshCw, Search, Terminal, X, Square,
  SquareArrowOutUpRight, Settings2, Trash2,
} from "lucide-react";
import { ContextMenu, type ContextPosition, type MenuAction } from "./ContextMenu";
import { WorkbenchPicker } from "./WorkbenchPicker";
import { TerminalLog } from "./TerminalLog";
import type { SessionTools, WorkbenchSession } from "../workbenchSessions";

type FolderChoice = { id: string; name: string };
type CommandHistory = { items: string[]; index: number; draft: string };
type Meta = { name?: string; color?: "theme"|"ok"|"notice"; icon?: "terminal"|"code"|"folder" };
export type TerminalMemory = {
  recall: Map<string, CommandHistory>;
  meta: Map<string, Meta>;
  split: [string, string] | null;
  ratio: 35 | 50 | 65;
  recentFolders: string[];
};
export function terminalMemory(): TerminalMemory {
  return { recall: new Map(), meta: new Map(), split: null, ratio: 50, recentFolders: [] };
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
  dockedInEditor?: boolean;
  onOpenNewWindow?: (profile: string, folderId: string|null) => void;
  onOpenTerminalSettings?: () => void;
  activeFile?: { id: string; name: string } | null;
  getSelectedText?: () => string;
  workingFolders: readonly FolderChoice[];
  launchDebug?: () => void;
};

export function TerminalPane({
  shell, folderId, ready, selected, select, memory, defaultProfile, onSetDefaultProfile,
  onOpenInEditor, dockedInEditor, onOpenNewWindow, onOpenTerminalSettings, activeFile,
  getSelectedText, workingFolders, launchDebug,
}: Props) {
  const api = window.pywebview?.api;
  const sessions = shell.sessions.filter(session => session.kind !== "debug");
  const current = sessions.find(s => s.id === selected) ?? sessions.at(-1);
  const available = shell.profiles.find(p => p.id === (defaultProfile ?? "cmd") && p.available)
    ?? shell.profiles.find(p => p.available);
  const [input, setInput] = useState("");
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
  const displayName = (s: WorkbenchSession) => memory.meta.get(s.id)?.name ?? s.label;
  const splitSessions = memory.split?.map(id => sessions.find(s => s.id === id)).filter((s):s is WorkbenchSession => !!s) ?? [];
  const split = splitSessions.length === 2 && splitSessions.some(s => s.id === current?.id);
  const rendered = split ? splitSessions : current ? [current] : [];

  useEffect(() => {
    setInput("");
    setFeedback("");
    setRename(null);
    if (isInteractive(current)) command.current?.focus({ preventScroll: true });
  }, [current?.id]);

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
  async function executeFile() {
    if (!activeFile) return;
    const row = await shell.runFile(activeFile.id);
    if (row) select(row.id);
  }
  async function executeSelected() {
    if (!current || !isInteractive(current)) return;
    const text = getSelectedText?.();
    if (!text?.trim() || /[\x00-\x1f\x7f]/.test(text) || new TextEncoder().encode(text).length > 4096) {
      setFeedback("Selecione uma única linha de comando válida no editor.");
      return;
    }
    // The native bridge displays the selected command and confirms before sending.
    await shell.runSelected(current.id, text);
  }

  const busy = !ready || !!shell.pending;
  const describe = (p: typeof shell.profiles[number]) => p.available ? p.label : p.label + " · indisponível";
  const startup = shell.profiles.map((p):MenuAction => ({
    label: describe(p), icon: Terminal, group: "Perfil", disabled: busy || !p.available,
    run: () => void start(p.id),
  }));
  const launch: MenuAction[] = [
    ...startup,
    {label:"JavaScript Debug",group:"Perfil",icon:Bug,disabled:busy||!launchDebug,run:()=>launchDebug?.()},
    {
      label:"Dividir terminal",icon:Columns2,group:"Sessão",disabled:busy || !current || !available,
      children:shell.profiles.map(p=>({label:describe(p),icon:Terminal,disabled:!p.available,run:()=>void start(p.id,folderId,true)})),
    },
    ...(onSetDefaultProfile ? [{
      label:"Definir perfil padrão",icon:Settings2,group:"Sessão",disabled:busy || !available,
      children:shell.profiles.map(p=>({label:describe(p),disabled:!p.available,checked:p.id === available?.id,run:()=>onSetDefaultProfile(p.id)})),
    }] : []),
    ...(onOpenNewWindow ? [{
      label:"Nova janela de terminal",icon:SquareArrowOutUpRight,group:"Sessão",disabled:busy || !available,
      children:shell.profiles.map(p=>({label:describe(p),icon:Terminal,disabled:!p.available,run:()=>onOpenNewWindow(p.id,folderId)})),
    }] : []),
    {label:"Atualizar perfis",icon:RefreshCw,group:"Perfis",disabled:busy || shell.profilesStatus==="loading",run:()=>void shell.refresh()},
  ];
  const h = current && memory.recall.get(current.id);
  const folders = [...workingFolders].sort((a,b) =>
    (memory.recentFolders.indexOf(a.id)+11)%11 - (memory.recentFolders.indexOf(b.id)+11)%11);
  const selectedMeta = current && memory.meta.get(current.id);
  const sessionOptions: MenuAction[] = current ? [
    {label:"Renomear sessão",group:"Sessão",run:()=>setRename(displayName(current))},
    {label:"Cor da sessão",group:"Sessão",children:([
      ["theme","Padrão do tema"],["ok","Verde"],["notice","Âmbar"],
    ] as const).map(([color,label])=>({label,checked:(selectedMeta?.color??"theme")===color,run:()=>patch(current.id,{color})}))},
    {label:"Ícone da sessão",group:"Sessão",children:([
      ["terminal","Terminal"],["code","Código"],["folder","Pasta"],
    ] as const).map(([icon,label])=>({label,checked:(selectedMeta?.icon??"terminal")===icon,run:()=>patch(current.id,{icon})}))},
    {label:"Largura da divisão",group:"Sessão",disabled:!split,children:([35,50,65] as const).map(ratio=>({
      label:ratio===50 ? "Painéis iguais" : ratio===65 ? "Ampliar o painel esquerdo" : "Ampliar o painel direito",
      checked:memory.ratio===ratio,run:()=>{memory.ratio=ratio;refresh();},
    }))},
    ...(split ? [{label:"Desfazer divisão",icon:Columns2,group:"Sessão",run:()=>{memory.split=null;refresh();}}] : []),
    current.running
      ? {label:"Encerrar sessão",icon:Square,group:"Encerramento",danger:true,disabled:busy,run:()=>void shell.stop(current)}
      : {label:"Remover sessão encerrada",icon:X,group:"Encerramento",disabled:current.draining,run:()=>{shell.remove(current.id);memory.meta.delete(current.id);memory.recall.delete(current.id);}},
  ] : [];
  const actions: MenuAction[] = [
    {label:"Buscar na saída",icon:Search,group:"Saída",disabled:!current,key:"Ctrl+F",run:()=>showSearch(true)},
    {label:"Comando anterior",icon:ArrowUp,group:"Saída",disabled:!isInteractive(current)||!h?.items.length,key:"↑",run:()=>stepHistory(-1)},
    {label:"Próximo comando",icon:ArrowDown,group:"Saída",disabled:!isInteractive(current)||!h?.items.length,key:"↓",run:()=>stepHistory(1)},
    {label:"Limpar saída da sessão",icon:Trash2,group:"Saída",disabled:!current||(!current.logs.length&&!current.clipped),run:()=>{if(current) shell.clearLog(current.id)}},
    ...(api?.session_run_file ? [{label:"Executar arquivo ativo",icon:Play,group:"Executar",disabled:busy||!activeFile,run:()=>void executeFile()}] : []),
    ...(api?.session_run_selected && getSelectedText ? [{label:"Executar seleção",icon:Play,group:"Executar",disabled:busy||!isInteractive(current),run:()=>void executeSelected()}] : []),
    {label:"Comandos recentes",icon:History,group:"Executar",disabled:!isInteractive(current)||!h?.items.length,
      children:(h?.items.slice(-20).reverse()??[]).map((text,index)=>({
        label:(index+1)+". "+text.slice(0,100),title:"Carregar no campo sem executar",
        run:()=>{setInput(text); command.current?.focus({preventScroll:true});},
      }))},
    {label:"Iniciar em uma pasta recente",icon:Folder,group:"Executar",disabled:busy||!available||!folders.length,
      children:folders.slice(0,12).map((folder,index)=>({label:folder.name+(folders.some((x,i)=>i!==index&&x.name===folder.name)?" · "+(index+1):""),
        run:()=>{if(available) void start(available.id,folder.id);}}))},
    ...(api?.session_list_tasks && api?.session_run_task ? [{
      label:"Executar tarefa",icon:Play,group:"Executar",disabled:busy||(!folderId&&!folders.length),
      ...(folders.length>1 ? {children:folders.map((folder,index)=>({label:folder.name+(folders.some((x,i)=>i!==index&&x.name===folder.name)?" · "+(index+1):""),run:()=>void listTasks(folder.id)}))}
        : {run:()=>{const folder=folderId??folders[0]?.id;if(folder) void listTasks(folder)}}),
    } as MenuAction] : []),
    ...(sessionOptions.length ? [{label:"Personalizar sessão",icon:Settings2,group:"Painel",children:sessionOptions}] : []),
    ...(onOpenInEditor ? [{label:dockedInEditor?"Mover para o painel":"Mover para a área do editor",icon:SquareArrowOutUpRight,group:"Painel",run:onOpenInEditor}] : []),
    ...(onOpenTerminalSettings ? [{label:"Configurações do terminal",icon:Settings2,group:"Painel",run:onOpenTerminalSettings}] : []),
  ];
  const popup = menu?.kind === "launch" ? launch : menu?.kind === "session" ? sessionOptions : menu?.kind === "tasks"
    ? tasks.length ? tasks.map((t):MenuAction=>({label:t.label,icon:Play,run:()=>void executeTask(t.id)}))
      : [{label:"Nenhuma tarefa npm nesta pasta",disabled:true,run:()=>{}}] : actions;
  const popupTitle = menu?.kind === "launch" ? "Opções de nova sessão" : menu?.kind === "session"
    ? "Sessão do terminal" : menu?.kind === "tasks" ? "Tarefas da pasta" : "Ações do terminal";

  return <div className="wb-terminal-pane" onKeyDown={event=>{
    if (current && (event.ctrlKey||event.metaKey) && !event.altKey && event.key.toLowerCase()==="f") {
      event.preventDefault();event.stopPropagation();showSearch(value=>!value);
    }
  }}>
    <div className="wb-toolbar wb-terminal-toolbar">
      <div className="wb-launch-group" role="group" aria-label="Novo terminal">
        <button type="button" className="wb-icon-button" aria-label="Nova sessão" title={available ? "Nova sessão · "+available.label : "Nova sessão"}
          disabled={busy || !available} onClick={()=>available&&void start(available.id)}><Plus size={16}/></button>
        <button type="button" className="wb-icon-button wb-launch-arrow" aria-label="Opções de nova sessão" title="Opções de nova sessão"
          aria-haspopup="menu" aria-expanded={menu?.kind==="launch"} disabled={!ready}
          onClick={event=>anchor(event,"launch")}><ChevronDown size={13}/></button>
      </div>
      <button ref={actionsAnchor} type="button" className="wb-icon-button" aria-label="Ações do terminal" title="Ações do terminal"
        aria-haspopup="menu" aria-expanded={menu?.kind==="actions"||menu?.kind==="tasks"}
        onClick={event=>anchor(event,"actions")}><Ellipsis size={17}/></button>
      <span className="wb-spacer"/>
      {!!sessions.length && <div className="wb-session-target" data-session-color={selectedMeta?.color}
        onContextMenu={event=>current&&context(event,"session")}>
        <WorkbenchPicker label="Selecionar sessão" value={current?.id??""} onChange={select}
          icon={selectedMeta?.icon==="code"?<Code2 size={13}/>:selectedMeta?.icon==="folder"?<Folder size={13}/>:<Terminal size={13}/>}
          className="wb-session-picker"
          options={sessions.map((s,index)=>({value:s.id,label:(index+1)+". "+displayName(s),detail:s.running?undefined:"Encerrada"}))}/>
      </div>}
      {current?.running && <button type="button" className="wb-icon-button" aria-label="Encerrar sessão" title="Encerrar sessão"
        disabled={busy} onClick={()=>void shell.stop(current)}><Square size={13}/></button>}
      {current && !current.running && <button type="button" className="wb-icon-button" aria-label="Remover sessão encerrada" title="Remover sessão encerrada"
        disabled={current.draining} onClick={()=>{shell.remove(current.id);memory.meta.delete(current.id);memory.recall.delete(current.id);}}><X size={14}/></button>}
    </div>
    {rename !== null && current && <form className="wb-toolbar wb-rename-session" onSubmit={event=>{
      event.preventDefault();const value=rename.trim();if(value) patch(current.id,{name:value});setRename(null);
    }}>
      <input className="wb-field" autoFocus value={rename} aria-label="Nome da sessão" maxLength={48} onChange={event=>setRename(event.target.value)}
        onKeyDown={event=>{if(event.key==="Escape"){event.stopPropagation();setRename(null)}}}/>
      <button type="submit" className="wb-action" disabled={!rename.trim()}>Salvar nome</button>
      <button type="button" className="wb-icon-button" aria-label="Cancelar renomeação" onClick={()=>setRename(null)}><X size={14}/></button>
    </form>}
    {rendered.length ? <div className="wb-terminal-shelves" data-split={split||undefined}
      style={{"--wb-split-ratio":memory.ratio+"%"} as CSSProperties}>
      {rendered.map(session=><div className="wb-terminal-shelf" key={session.id} data-current={session.id===current?.id||undefined}>
        {split && <button className="wb-split-heading" type="button" onClick={()=>select(session.id)}
          onContextMenu={event=>{select(session.id);context(event,"session")}}
          title={displayName(session)}>{displayName(session)}</button>}
        <TerminalLog session={session} resize={shell.resize}
          showSearch={session.id===current?.id&&search} onCloseSearch={()=>showSearch(false)}/>
        {session.id===current?.id && isInteractive(session) && <form className="wb-command" onSubmit={event=>void send(event)}>
          <ChevronRight size={15} aria-hidden="true"/>
          <input ref={command} type="text" aria-label="Comando da sessão" value={input}
            placeholder="Digite uma linha e pressione Enter" autoComplete="off" autoCapitalize="off" spellCheck={false}
            maxLength={4096} onChange={event=>{setInput(event.target.value);if(feedback)setFeedback("")}}
            onPaste={event=>{if(/[\r\n\0]/.test(event.clipboardData.getData("text/plain"))){event.preventDefault();setFeedback("Envie apenas uma linha por vez.")}}}
            onKeyDown={inputKeys}/>
          <button type="submit" className="wb-action" disabled={!!shell.pending}>Enviar</button>
        </form>}
      </div>)}
    </div> : <div className="wb-empty"><Terminal size={21}/><div><strong>Abra um terminal local</strong>
      <p>{ready ? "Use + para iniciar o perfil padrão ou escolha outro pela seta. Enter envia; ↑ e ↓ recuperam linhas." : "Aguardando o aplicativo desktop."}</p></div></div>}
    {feedback && <div role="status" className="wb-hint">{feedback}</div>}
    {menu && <ContextMenu key={menu.kind} title={popupTitle} position={menu.position}
      kind="overflow" actions={popup} dismiss={()=>showMenu(null)}/>}
  </div>;
}

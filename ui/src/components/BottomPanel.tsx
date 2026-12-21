import { LayoutDivider, type LayoutResize } from "./LayoutDivider";
import type { PanelDockDrag } from "./PanelDockDrop";
import type { PanelPosition } from "../workbench-layout";
import { useI18n } from "../i18n";
import { useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import type { ReactNode, Ref } from "react";
import type { GameConfiguration, ProjectRunChoice, RunAction } from "../bridge";
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowRight, ArrowUpFromLine, Bug, Check,
  ChevronRight, CircleHelp, Copy, Filter, GripVertical, Maximize2, Minimize2, PanelBottom, Pause, Play, Plug2,
  Search, Square, Trash2, X, Terminal as TerminalIcon,
} from "lucide-react";
import { BlurFade } from "./motion-ui";
import { copyWorkbenchText } from "./ExplorerActions";
import { shellDisplayName, useWorkbenchSessions } from "../workbenchSessions";
import type { LocalDebugAction, SessionTools, WorkbenchSession } from "../workbenchSessions";
import { belongsToRunSource, runProblemFile } from "../run-diagnostics";
import { WorkbenchPicker } from "./WorkbenchPicker";
import { TerminalLog } from "./TerminalLog";
import { TerminalPane, terminalMemory } from "./TerminalPane";
import { ToolSurface, ToolTabs, ToolTree, type ToolWorkbench } from "./ToolWorkspace";
import type { ToolGroup, ToolViewId } from "../tool-layout";
import "./bottom-panel.css";

export type PlayStatus = { id:string; label:string; state:"running" | "draining" };
export type WorkbenchContextTerminal = {
  id:string;label:string;profile:string;running:boolean;exitCode:number|null;folder:string|null;output:string;
};
export type WorkbenchContextSnapshot = {
  problems:DisplayProblem[];
  terminals:WorkbenchContextTerminal[];
};
export type FileRunHandle = {
  stopPlay: (id:string, onError:(message:string)=>void) => Promise<boolean>;
  run: (id: string, onError: (message: string) => void, action?: RunAction) => Promise<"terminal" | "debug" | null>;
  runGame: (id: string, choice: GameConfiguration, onError: (message: string) => void) => Promise<boolean>;
  launchExecutable: (id: string | null, onError: (message: string) => void) => Promise<boolean>;
  launchProject: (id: string, choice: ProjectRunChoice, onError: (message: string) => void) => Promise<boolean>;
  buildProject: (id: string, choice: GameConfiguration, onError: (message: string) => void) => Promise<boolean>;
  getContextSnapshot?: () => WorkbenchContextSnapshot;
};

export type WorkbenchDiagnostic = {
  line: number;
  column: number;
  message: string;
  severity: "error" | "warning" | "info";
  source?: string;
  fileLabel?: string;
};
type DisplayProblem = Omit<WorkbenchDiagnostic, "line" | "column"> & {
  line?: number;
  column?: number;
  jumpable?: boolean;
};
const runnerLabels: Readonly<Record<string,string>> = {
  cpp:"C++", rust:"Rust", dotnet:".NET", msbuild:"MSBuild", java:"Java", python:"Python",
  node:"Node.js", lua:"Lua", powershell:"PowerShell", cmd:"CMD",
};
type DebugFile = { id: string; name: string };
type Props = {
  onTab: (tab: ToolViewId) => void;
  open: boolean;
  tools: ToolWorkbench;
  terminalSolo?: boolean;
  onShowPanelGroups?: () => void;
  onDockBelowEditor: () => void;
  sideToolVisible?: boolean;
  fileRunRef: Ref<FileRunHandle>;
  onSessionBusy: (busy: boolean) => void;
  onPlayStatus: (status: PlayStatus | null) => void;
  onToggle: () => void;
  ready?: boolean;
  folderId?: string | null;
  diagnostics?: readonly WorkbenchDiagnostic[];
  diagnosticsBusy?: boolean;
  fileLabel?: string;
  fileId?: string;
  onJump?: (line: number, column: number) => void;
  debugFile?: DebugFile | null;
  position: PanelPosition;
  resize: LayoutResize;
  drag: PanelDockDrag;
  maximized?: boolean;
  onToggleMaximized?: () => void;
  onOpenTerminalSettings?: () => void;
  onRunActiveFile?: () => void;
  activeFileAction?: RunAction;
  getSelectedText?: () => string;
  workingFolders?: readonly { id: string; name: string }[];
  defaultProfile?: string;
  onSetDefaultProfile?: (id: string) => void;
  onOpenInEditor?: () => void;
  dockedInEditor?: boolean;
  onOpenNewWindow?: (profile: string, folderId: string | null) => void;
  launchRequest?: { profile: string; folderId: string | null; seq: number } | null;
  onTaskFinished?: (event: { kind: "done" | "error"; label: string; exitCode: number | null }) => void;
};

function Empty({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <BlurFade duration={0.2} yOffset={4} className="wb-empty">
      <span className="wb-empty-badge" aria-hidden="true">{icon}</span>
      <div>{children}</div>
    </BlurFade>
  );
}
function SessionChooser({ options, id, onSelect }: {
  options: readonly WorkbenchSession[];
  id: string;
  onSelect: (v: string) => void;
}) {
  const { t } = useI18n();
  if (!options.length) return null;
  return <WorkbenchPicker label={t("Selecionar sessão")} value={id} onChange={onSelect}
    icon={<TerminalIcon size={13} aria-hidden="true" />} className="wb-session-picker"
    options={options.map((session, index) => ({
      value: session.id,
      label: (index + 1) + ". " + shellDisplayName(session.profile, session.label, t),
      detail: session.running ? undefined : t("Encerrada"),
    }))} />;
}
function SessionStatus({ session }: { session: WorkbenchSession }) {
  const { t } = useI18n();
  return <span className="wb-session-status" title={session.folder || undefined}>
    <span data-running={session.running || undefined} aria-hidden="true" />
    {session.running ? t("Em execução") : session.draining ? t("Coletando saída final") : session.exitCode !== null ? t("Encerrada · {code}", { code: session.exitCode }) : t("Encerrada")}
  </span>;
}
function SessionToolsBar({ session, shell }: { session: WorkbenchSession; shell: SessionTools }) {
  const { t } = useI18n();
  return <>
    <SessionStatus session={session} />
    {session.running ? <button type="button" className="wb-icon-button" aria-label={t("Encerrar sessão")}
      title={t("Encerrar sessão")} disabled={!!shell.pending} onClick={() => void shell.stop(session)}>
      <Square size={14} />
    </button> : <button type="button" className="wb-icon-button" aria-label={t("Remover sessão encerrada")}
      title={t("Remover da lista")} disabled={session.draining} onClick={() => shell.remove(session.id)}>
      <X size={15} />
    </button>}
    <button type="button" aria-label={t("Limpar saída da sessão")} title={t("Limpar saída da sessão")} className="wb-icon-button"
      disabled={!session.logs.length && !session.clipped} onClick={() => shell.clearLog(session.id)}>
      <Trash2 size={14} />
    </button>
  </>;
}

function ProblemsPane({ diagnostics, busy, fileLabel, onJump }: {
  diagnostics?: readonly DisplayProblem[];
  busy?: boolean;
  fileLabel?: string;
  onJump?: (line: number, column: number) => void;
}) {
  const { t } = useI18n();
  const [query, filter] = useState("");
  const [extension, setExtension] = useState("");
  const [levels, setLevels] = useState({ error:true, warning:true, info:true });
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const term = query.trim().toLocaleLowerCase();
  const extensions = extension.toLocaleLowerCase().split(/[ ,;]+/).filter(Boolean).map(ext => ext.startsWith(".") ? ext : "." + ext);
  const groups = new Map<string, DisplayProblem[]>();
  for (const item of diagnostics ?? []) {
    const label = item.fileLabel ?? fileLabel ?? "";
    if (!levels[item.severity] || (extensions.length && !extensions.some(ext=>label.toLocaleLowerCase().endsWith(ext)))) continue;
    if (term && ![label,item.message,item.source??""].some(value=>value.toLocaleLowerCase().includes(term))) continue;
    const rows=groups.get(label);
    if (rows) rows.push(item);
    else groups.set(label,[item]);
  }
  const controls = [
    ["error",t("Mostrar erros")],["warning",t("Mostrar avisos")],["info",t("Mostrar informações")],
  ] as const;
  return <>
    <div className="wb-toolbar wb-problems-toolbar">
      <Search size={13} aria-hidden="true"/>
      <input type="search" className="wb-field" aria-label={t("Filtro de problemas")}
        placeholder={t("Filtrar problemas")} value={query} onChange={e=>filter(e.target.value)}/>
      <input type="search" className="wb-field wb-ext-filter" aria-label={t("Filtrar por extensão")}
        placeholder=".ts, .json" value={extension} onChange={e=>setExtension(e.target.value)}/>
      {controls.map(([level,label])=><button type="button" className="wb-icon-button wb-filter-level"
        key={level} title={label} aria-label={label} aria-pressed={levels[level]} data-level={level}
        onClick={()=>setLevels(previous=>({...previous,[level]:!previous[level]}))}><AlertCircle size={14}/></button>)}
    </div>
    {!diagnostics?.length ? (
      !fileLabel ? <Empty icon={<CircleHelp size={20} />}><strong>{t("Nenhum arquivo ativo")}</strong><p>{t("Abra um arquivo para ver os diagnósticos disponíveis.")}</p></Empty>
      : busy ? <Empty icon={<Activity size={20} />}><strong>{t("Analisando {file}…", { file: fileLabel })}</strong></Empty>
      : !diagnostics ? <Empty icon={<CircleHelp size={20} />}><strong>{t("Sem analisador para este arquivo")}</strong></Empty>
      : <Empty icon={<Activity size={21} />}><strong>{t("Nenhum erro de sintaxe encontrado")}</strong><p>{fileLabel}</p></Empty>
      )
      : !groups.size ? <Empty icon={<Filter size={20} />}><strong>{t("Nenhum problema corresponde aos filtros")}</strong><p>{t("Os filtros se aplicam aos diagnósticos do editor e da execução.")}</p></Empty>
      : <ul className="wb-items" aria-label={t("Lista de problemas")}>
        {[...groups].map(([label,rows])=><li key={label}>
          <button type="button" className="wb-problem-group" aria-expanded={!collapsed.has(label)} onClick={()=>setCollapsed(old=>{
            const next=new Set(old); if(next.has(label))next.delete(label);else next.add(label);return next;
          })}><ChevronRight size={13}/>{label}<small>{rows.length}</small></button>
          {!collapsed.has(label)&&<ul>{rows.map((diagnostic,index)=>{
            const {line, column, source} = diagnostic;
            const location = line && (column ? t("Linha {line}, coluna {column}", {line,column}) : t("Linha {line}", {line}));
            const detail = [location,source].filter(Boolean).join(" · ");
            const value=<>
              <AlertCircle size={15} data-level={diagnostic.severity}/>
              <span className="wb-item-body">{diagnostic.message}{detail && <small>{detail}</small>}</span>
            </>;
            return <li key={index}>{onJump && line && diagnostic.jumpable !== false
              ? <button type="button" className="wb-row" onClick={()=>onJump(line,column ?? 1)}>{value}</button>
              : <span className="wb-row">{value}</span>}</li>;
          })}</ul>}
        </li>)}
      </ul>}
  </>;
}

function OutputPane({ shell }: { shell: SessionTools }) {
  const { t, locale } = useI18n();
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const clearLabel = t("Limpar registros");
  const values = shell.events.filter(event => (filter === "all" || event.channel === filter)
    && (!query.trim() || event.text.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())));
  return <>
    <div className="wb-toolbar wb-output-toolbar">
      <WorkbenchPicker label={t("Filtrar saída")} value={filter} onChange={setFilter}
        icon={<Activity size={13} aria-hidden="true" />} className="wb-filter-picker"
        options={[
          { value: "all", label: t("Todos os registros") },
          { value: "terminal", label: t("Terminal") },
          { value: "debug", label: t("Depuração") },
          { value: "application", label: "Obscure" },
        ]} />
      <input type="search" className="wb-field" aria-label={t("Buscar nos registros")} placeholder={t("Buscar nos registros")}
        value={query} onChange={event=>setQuery(event.target.value)} />
      <span className="wb-spacer" />
      <button type="button" className="wb-action wb-output-clear" disabled={!shell.events.length}
        onClick={shell.clearEvents} aria-label={clearLabel} title={clearLabel}>
        <Trash2 size={14} aria-hidden="true" /> <span>{clearLabel}</span>
      </button>
    </div>
    {values.length ? <ul className="wb-items wb-events" aria-label={t("Registros da sessão")}>
      {values.map(event => <li key={event.id} className="wb-row" data-level={event.kind}>
        <time dateTime={new Date(event.time).toISOString()}>{new Date(event.time).toLocaleTimeString(locale)}</time>
        <span>{event.channel === "debug" ? t("Depuração") : event.channel === "terminal" ? t("Terminal") : "Obscure"}</span>
        <span className="wb-item-body">{event.text}</span>
      </li>)}
    </ul> : <Empty icon={<Activity size={20} />}><strong>{t("Nenhum registro neste canal")}</strong><p>{t("As atividades do painel aparecem aqui durante a sessão do editor.")}</p></Empty>}
  </>;
}

const DEBUG_ACTIONS = [
  { name: "pause", label: "Pausar", icon: Pause, needsPaused: false },
  { name: "continue", label: "Continuar", icon: Play, needsPaused: true },
  { name: "step_over", label: "Avançar sobre a chamada", icon: ArrowRight, needsPaused: true },
  { name: "step_into", label: "Entrar na chamada", icon: ArrowDownToLine, needsPaused: true },
  { name: "step_out", label: "Sair da chamada", icon: ArrowUpFromLine, needsPaused: true },
] as const satisfies readonly { name: LocalDebugAction; label: string; icon: typeof Pause; needsPaused: boolean }[];

function DebugPane({ shell, file, ready, selected, select }: {
  shell: SessionTools;
  file?: DebugFile | null;
  ready: boolean;
  selected: string;
  select: (id: string) => void;
}) {
  const { t } = useI18n();
  const list = shell.sessions.filter(session => session.kind === "debug");
  const session = list.find(s => s.id === selected) || list.at(-1);
  const state = session?.debugState;
  const available = typeof window.pywebview?.api.session_debug_start === "function"
    && shell.profiles.some(profile => profile.id === "node" && profile.available);
  const controls = typeof window.pywebview?.api.session_debug_action === "function";
  async function start() {
    if (!file || !available) return;
    const row = await shell.startDebug(file.id);
    if (row) select(row.id);
  }
  const fileName = state?.file?.replaceAll("\\", "/").split("/").at(-1);
  return <>
    <div className="wb-toolbar">
      <button type="button" className="wb-action" disabled={!file || !available || !ready || !!shell.pending}
        title={t("Confirmar e executar o JavaScript ativo")} onClick={() => void start()}>
        <Bug size={14} /> {t("Iniciar arquivo JS")}
      </button>
      <span className="wb-spacer" />
      <SessionChooser options={list} id={session?.id ?? ""} onSelect={select} />
      {session && <SessionToolsBar session={session} shell={shell} />}
    </div>
    {session ? <>
      {session.running && controls && <div className="wb-toolbar wb-debug-controls" role="group" aria-label={t("Controles de execução")}>
        {DEBUG_ACTIONS.map(({ name, label, icon: Icon, needsPaused }) => <button
          type="button" className="wb-icon-button" key={name} title={t(label)} aria-label={t(label)}
          disabled={!!shell.pending || !state?.connected || state.paused !== needsPaused}
          onClick={() => void shell.debugAction(session.id, name)}>
          <Icon size={15} />
        </button>)}
        <span className="wb-debug-status">
          {state?.connected ? state.paused ? t("Pausado") : t("Executando") : t("Conectando ao depurador…")}
          {state?.paused && fileName && " · " + fileName + (state.line ? ":" + state.line : "")}
        </span>
      </div>}
      <TerminalLog session={session} />
    </> : <Empty icon={<Bug size={20} />}>
      <strong>{t("Nenhuma sessão de depuração")}</strong>
      <p>{!available ? t("O Node.js com suporte à depuração não está disponível neste ambiente.")
        : !file ? t("Abra e salve um arquivo JavaScript para iniciar uma sessão com Node Inspector.")
        : t("Veja a saída e controle a execução: pausar, continuar ou avançar passo a passo. Ainda não há pontos de interrupção no editor.")}</p>
    </Empty>}
  </>;
}

function PortsPane({ sessions }: {sessions: readonly WorkbenchSession[]}) {
  const { t } = useI18n();
  const [copied, setCopied] = useState<string>("");
  const ports = sessions.flatMap(session => session.ports.filter(p =>
    ["127.0.0.1", "::1", "localhost", "0.0.0.0", "::"].includes(p.host)
    && Number.isInteger(p.port) && p.port > 0 && p.port <= 65535,
  ).map(p => ({ ...p, name: shellDisplayName(session.profile, session.label, t), id: session.id })));
  function copyAddr(address: string) {
    void copyWorkbenchText(address);
    setCopied(address);
    window.setTimeout(() => setCopied(current => current === address ? "" : current), 1600);
  }
  return ports.length ? <div className="wb-table-scroll">
    <table className="wb-ports">
      <thead><tr><th>{t("Endereço")}</th><th>{t("Sessão")}</th><th>{t("Tipo")}</th></tr></thead>
      <tbody>{ports.map((port, index) => {
        const addr = `${port.host.includes(":") ? "[" + port.host + "]" : port.host}:${port.port}`;
        return <tr key={port.id + ":" + port.host + ":" + port.port + ":" + index}>
          <td className="wb-port-cell">
            <span className="wb-port-live-dot" aria-hidden="true" />
            <code className="tabular-nums">{addr}</code>
            <button
              type="button"
              className="wb-icon-button wb-port-copy"
              title={t("Copiar endereço")}
              aria-label={t("Copiar endereço")}
              onClick={() => copyAddr(addr)}
            >
              {copied === addr ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
            </button>
          </td>
          <td>{port.name}</td>
          <td><span className="wb-port-kind">{port.kind === "node-inspector" ? "Node Inspector" : port.kind}</span></td>
        </tr>;
      })}</tbody>
    </table>
  </div> : <Empty icon={<Plug2 size={20} />}>
    <strong>{t("Nenhuma porta informada por uma sessão")}</strong>
    <p>{t("Este painel mostra apenas as portas registradas pelos processos iniciados aqui.")}</p>
  </Empty>;
}

export function BottomPanel({
  onTab, open, tools, terminalSolo, onShowPanelGroups, onDockBelowEditor, sideToolVisible, fileRunRef, onSessionBusy, onPlayStatus, onToggle, ready = true, folderId = null,
  diagnostics, diagnosticsBusy, fileLabel, fileId, onJump, debugFile, position, resize, drag,
  maximized, onToggleMaximized, onOpenTerminalSettings, onRunActiveFile, activeFileAction, getSelectedText,
  workingFolders = [], defaultProfile, onSetDefaultProfile, onOpenInEditor,
  dockedInEditor, onOpenNewWindow, launchRequest, onTaskFinished,
}: Props) {
  const { t } = useI18n();
  const fill = maximized || dockedInEditor;
  const effectiveDock = fill ? undefined : position;
  const vertical = effectiveDock === "left" || effectiveDock === "right";
  const [terminalSelected, setTerminalSelected] = useState("");
  const [debugSelected, setDebugSelected] = useState("");
  const shell = useWorkbenchSessions(open || !!sideToolVisible, ready);
  const { runFile, runGame, launchExecutable, launchProject, buildProject, stopRun } = shell;
  useImperativeHandle(fileRunRef, () => ({
    stopPlay: stopRun,
    async run(id, onError, action) {
      const session = await runFile(id, onError, action);
      if (!session) return null;
      if (session.kind === "debug") {
        setDebugSelected(session.id);
        return "debug";
      }
      setTerminalSelected(session.id);
      return "terminal";
    },
    async runGame(id, choice, onError) {
      const session = await runGame(id, choice, onError);
      if (!session) return false;
      setTerminalSelected(session.id);
      return true;
    },
    async launchExecutable(id, onError) {
      const session = await launchExecutable(id, onError);
      if (!session) return false;
      setTerminalSelected(session.id);
      return true;
    },
    async launchProject(id, choice, onError) {
      const session = await launchProject(id, choice, onError);
      if (!session) return false;
      setTerminalSelected(session.id);
      return true;
    },
    async buildProject(id, choice, onError) {
      const session = await buildProject(id, choice, onError);
      if (!session) return false;
      setTerminalSelected(session.id);
      return true;
    },
    getContextSnapshot() {
      return {
        problems: (problemsRef.current ?? []).slice(0, 60),
        terminals: sessionsRef.current.slice(-8).map((s) => ({
          id: s.id,
          label: s.label,
          profile: s.profile,
          running: s.running,
          exitCode: s.exitCode,
          folder: s.folder,
          output: s.logs.map((chunk) => chunk.text).join("").slice(-8000),
        })),
      };
    },
  }), [runFile, runGame, launchExecutable, launchProject, buildProject, stopRun]);
  const busy = !!shell.pending;
  useEffect(() => { onSessionBusy(busy); }, [busy, onSessionBusy]);
  const play = shell.sessions.find(row=>row.slot==="run" && (row.running || row.draining));
  const playId=play?.id, playLabel=play?.label;
  const playState=play?.running ? "running" : "draining";
  useEffect(()=>{
    onPlayStatus(playId ? {id:playId,label:playLabel??"",state:playState} : null);
  },[playId,playLabel,playState,onPlayStatus]);
  const onTaskFinishedRef = useRef(onTaskFinished);
  onTaskFinishedRef.current = onTaskFinished;
  const activeAutoTasksRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const active = activeAutoTasksRef.current;
    const currentIds = new Set<string>();
    for (const row of shell.sessions) {
      if (row.slot !== "run" && row.slot !== "build") continue;
      currentIds.add(row.id);
      if (row.running || row.draining) {
        active.add(row.id);
      } else if (active.has(row.id) && row.exitCode !== null) {
        active.delete(row.id);
        onTaskFinishedRef.current?.({
          kind: row.exitCode === 0 ? "done" : "error",
          label: row.label || runnerLabels[row.profile] || row.profile,
          exitCode: row.exitCode,
        });
      }
    }
    for (const id of Array.from(active)) {
      if (!currentIds.has(id)) active.delete(id);
    }
  }, [shell.sessions]);
  const [memory] = useState(terminalMemory);
  const launched = useRef<number|null>(null);
  useEffect(() => {
    if (!ready || !launchRequest || shell.pending || launched.current === launchRequest.seq) return;
    launched.current = launchRequest.seq;
    void shell.start(launchRequest.profile, launchRequest.folderId).then(session=>{
      if(session) { setTerminalSelected(session.id); onTab("terminal"); }
    });
  }, [ready, launchRequest, shell, onTab]);
  const canLaunchDebug = !!debugFile && typeof window.pywebview?.api.session_debug_start === "function"
    && shell.profiles.some(profile=>profile.id==="node"&&profile.available);
  const panelGroup = tools.layout.regions.panel;
  const editorGroup:ToolGroup = {kind:"group",id:"terminal-editor",views:["terminal"]};
  const shownGroup = dockedInEditor || terminalSolo ? editorGroup : panelGroup;
  const problems = useMemo(() => {
    const runRows: DisplayProblem[] = [];
    const recent = new Set<string>();
    for (let i=shell.sessions.length-1; i>=0 && runRows.length<360; i--) {
      const session = shell.sessions[i], sid = session.runSourceId;
      if (!sid || recent.has(sid)) continue;
      recent.add(sid);     // A fresh run replaces the prior problems for this source.
      for (const row of session.runProblems ?? []) {
        if (runRows.length>=360) break;
        runRows.push({
          message: row.message, severity: row.severity, line: row.line, column: row.column,
          fileLabel: runProblemFile(row.path) ?? session.label,
          source: [runnerLabels[session.profile] ?? session.profile,row.code].filter(Boolean).join(" "),
          jumpable: sid === fileId && belongsToRunSource(row.path,session.runSourcePath),
        });
      }
    }
    return runRows.length ? [...(diagnostics ?? []),...runRows] : diagnostics;
  }, [diagnostics, fileId, shell.sessions]);
  const problemsRef = useRef(problems);
  problemsRef.current = problems;
  const sessionsRef = useRef(shell.sessions);
  sessionsRef.current = shell.sessions;
  const counters = { problems: problems?.filter(entry=>entry.severity!=="info").length,
    ports:shell.sessions.reduce((n,s)=>n+s.ports.length,0),
    terminal:shell.sessions.filter(s=>s.kind!=="debug"&&s.running).length };
  return <><section aria-label={t(position === "bottom" || dockedInEditor ? "Painel inferior" : "Painel")} className="workbench-bottom" hidden={!open} data-dock={effectiveDock}
    style={fill ? undefined : vertical ? { width: resize.value } : { height: resize.value }}>
    {open && <>
      {!fill && <LayoutDivider className="wb-divider" key={position}
        direction={vertical ? "vertical" : "horizontal"} sign={position === "left" || position === "top" ? 1 : -1}
        label={t(vertical ? "Largura do painel" : position === "top" ? "Altura do painel" : "Altura do painel inferior")}
        title={t("Arraste para ajustar o tamanho do painel")} {...resize} />}
      <header className="wb-head">
        {!dockedInEditor && <button type="button" className="wb-icon-button wb-dock-grip"
          aria-label={t("Mover painel")} title={t("Arraste para encaixar o painel; clique para configurar")}
          {...drag.grip}>
          <GripVertical size={14} aria-hidden="true" />
        </button>}
        {shownGroup?.kind === "group" ? <ToolTabs tools={tools} group={shownGroup}
          region="panel" onSelect={onTab} counters={counters} hideGroupGrip={dockedInEditor || terminalSolo}/> : <span className="wb-spacer"/>}
        {onToggleMaximized && <button type="button" className="wb-icon-button"
          title={maximized?t("Restaurar painel"):t("Maximizar painel")} aria-label={maximized?t("Restaurar painel"):t("Maximizar painel")}
          onClick={onToggleMaximized}>{maximized?<Minimize2 size={14}/>:<Maximize2 size={14}/>}</button>}
        {terminalSolo && !dockedInEditor && onShowPanelGroups && <button type="button" className="wb-icon-button"
          title={t("Restaurar grupos do painel")} aria-label={t("Restaurar grupos do painel")}
          onClick={onShowPanelGroups}><PanelBottom size={14}/></button>}
        {dockedInEditor && onOpenInEditor && <button type="button" className="wb-icon-button" title={t("Mover para o painel")}
          aria-label={t("Mover para o painel")} onClick={onOpenInEditor}><PanelBottom size={14}/></button>}
        <button type="button" className="wb-icon-button wb-close-panel"
          title={t(position === "bottom" ? "Ocultar painel inferior" : "Ocultar painel")}
          aria-label={t(position === "bottom" ? "Ocultar painel inferior" : "Ocultar painel")} onClick={onToggle}><X size={16} /></button>
      </header>
      <div className="wb-content">
        {shell.error && <div className="wb-error" role="alert">
          <span>{shell.error}</span>
          <button type="button" className="wb-icon-button" aria-label={t("Dispensar mensagem")} onClick={shell.dismissError}><X size={14} /></button>
        </div>}
        <ToolTree tools={tools} node={shownGroup} region="panel"
          hideRootTabs={shownGroup?.kind === "group"} onSelect={onTab} counters={counters}/>
      </div>
    </>}
  </section>
  <ToolSurface view="terminal" tools={tools}>
    <TerminalPane shell={shell} folderId={folderId} ready={ready}
          selected={terminalSelected} select={setTerminalSelected} memory={memory}
          defaultProfile={defaultProfile} onSetDefaultProfile={onSetDefaultProfile} onOpenInEditor={onOpenInEditor}
          onDockBelowEditor={onDockBelowEditor}
          dockedInEditor={dockedInEditor} onOpenNewWindow={onOpenNewWindow}
          onOpenTerminalSettings={onOpenTerminalSettings} onRunActiveFile={onRunActiveFile} activeFileAction={activeFileAction} getSelectedText={getSelectedText}
          workingFolders={workingFolders} launchDebug={canLaunchDebug && debugFile ? () => {
            void shell.startDebug(debugFile.id).then(session=>{if(session){setDebugSelected(session.id);onTab("debug");}});
          } : undefined}/>
  </ToolSurface>
  <ToolSurface view="problems" tools={tools}>
    <ProblemsPane diagnostics={problems} busy={diagnosticsBusy} fileLabel={fileLabel} onJump={onJump}/>
  </ToolSurface>
  <ToolSurface view="output" tools={tools}><OutputPane shell={shell}/></ToolSurface>
  <ToolSurface view="debug" tools={tools}>
    <DebugPane shell={shell} file={debugFile} ready={ready} selected={debugSelected} select={setDebugSelected}/>
  </ToolSurface>
  <ToolSurface view="ports" tools={tools}><PortsPane sessions={shell.sessions}/></ToolSurface>
  </>;
}

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { ClipboardEvent, FormEvent, KeyboardEvent, PointerEvent, ReactNode } from "react";
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowRight, ArrowUpFromLine, Bug,
  ChevronRight, CircleHelp, Pause, Play, Plug2, Plus,
  RefreshCw, Square, Terminal as TerminalIcon, Trash2, X,
} from "lucide-react";
import { useWorkbenchSessions } from "../workbenchSessions";
import type { LocalDebugAction, SessionTools, WorkbenchSession } from "../workbenchSessions";
import { WorkbenchPicker } from "./WorkbenchPicker";
import "./bottom-panel.css";

const TABS = [
  ["problems", "Problemas"], ["output", "Saída"], ["debug", "Console de depuração"],
  ["terminal", "Terminal"], ["ports", "Portas"],
] as const;

export type BottomPanelTab = typeof TABS[number][0];
export type WorkbenchDiagnostic = {
  line: number;
  column: number;
  message: string;
  severity: "error" | "warning" | "info";
  source?: string;
  fileLabel?: string;
};
type DebugFile = { id: string; name: string };
type Props = {
  active: BottomPanelTab;
  onTab: (tab: BottomPanelTab) => void;
  open: boolean;
  onToggle: () => void;
  ready?: boolean;
  folderId?: string | null;
  diagnostics?: readonly WorkbenchDiagnostic[];
  diagnosticsBusy?: boolean;
  fileLabel?: string;
  onJump?: (line: number, column: number) => void;
  debugFile?: DebugFile | null;
  maxHeight?: number;
};

const preferredMinHeight = 106;
const viewportHeightLimit = () => Math.floor(Math.min(360, window.innerHeight * 0.46));

function PanelDivider({ height, min, max, setHeight }: {
  height: number;
  min: number;
  max: number;
  setHeight: (n: number) => void;
}) {
  const drag = useRef<{ id: number; y: number; h: number } | null>(null);
  const [held, setHeld] = useState(false);
  const set = (n: number) => setHeight(Math.max(min, Math.min(max, Math.round(n))));

  function start(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || !event.isPrimary) return;
    drag.current = { id: event.pointerId, y: event.clientY, h: height };
    event.currentTarget.setPointerCapture(event.pointerId);
    setHeld(true);
    event.preventDefault();
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    const value = drag.current;
    if (value?.id === event.pointerId) set(value.h + value.y - event.clientY);
  }
  function stop(event: PointerEvent<HTMLDivElement>) {
    if (event.pointerId !== drag.current?.id) return;
    drag.current = null;
    setHeld(false);
  }
  function key(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.shiftKey ? 56 : 16;
    if (event.key === "ArrowUp") set(height + step);
    else if (event.key === "ArrowDown") set(height - step);
    else if (event.key === "Home") set(min);
    else if (event.key === "End") set(max);
    else return;
    event.preventDefault();
  }
  return <div
    role="separator" tabIndex={0} aria-label="Altura do painel inferior"
    aria-orientation="horizontal" aria-valuemin={min} aria-valuemax={max}
    aria-valuenow={height} aria-valuetext={height + " pixels"}
    title="Arraste para ajustar a altura" className="wb-divider" data-dragging={held || undefined}
    onPointerDown={start} onPointerMove={move} onPointerUp={stop}
    onLostPointerCapture={stop} onPointerCancel={stop} onKeyDown={key}
  />;
}

function Empty({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return <div className="wb-empty">{icon}<div>{children}</div></div>;
}
function SessionChooser({ options, id, onSelect }: {
  options: readonly WorkbenchSession[];
  id: string;
  onSelect: (v: string) => void;
}) {
  if (!options.length) return null;
  return <WorkbenchPicker label="Selecionar sessão" value={id} onChange={onSelect}
    icon={<TerminalIcon size={13} aria-hidden="true" />} className="wb-session-picker"
    options={options.map((session, index) => ({
      value: session.id,
      label: (index + 1) + ". " + session.label,
      detail: session.running ? undefined : "Encerrada",
    }))} />;
}
function SessionStatus({ session }: { session: WorkbenchSession }) {
  return <span className="wb-session-status" title={session.folder || undefined}>
    <span data-running={session.running || undefined} aria-hidden="true" />
    {session.running ? "Em execução" : session.draining ? "Coletando saída final" : session.exitCode !== null ? "Encerrada · " + session.exitCode : "Encerrada"}
  </span>;
}
function LogPane({ session, resize }: { session: WorkbenchSession; resize?: SessionTools["resize"] }) {
  const scroll = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const box = scroll.current;
    follow.current = true;
    if (box) box.scrollTop = box.scrollHeight;
  }, [session.id]);
  useLayoutEffect(() => {
    const box = scroll.current;
    if (box && follow.current) box.scrollTop = box.scrollHeight;
  }, [session.logs]);
  useEffect(() => {
    const box = scroll.current;
    if (!resize || !box || !session.running || session.transport !== "conpty") return;
    const context = document.createElement("canvas").getContext("2d");
    const fontFamily = getComputedStyle(box).getPropertyValue("--font-mono");
    if (context) context.font = "12px " + fontFamily;
    const columnWidth = Math.max(5, context?.measureText("M").width || 7.25);
    let previous = "", timer = 0;
    const change = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (!box.clientWidth || !box.clientHeight) return;
        const cols = Math.max(20, Math.min(300, Math.floor((box.clientWidth - 26) / columnWidth)));
        const rows = Math.max(4, Math.min(100, Math.floor((box.clientHeight - 16) / 18)));
        const size = cols + "x" + rows;
        if (size !== previous) {
          previous = size;
          void resize(session.id, cols, rows);
        }
      }, 120);
    };
    const observer = new ResizeObserver(change);
    observer.observe(box);
    return () => { observer.disconnect(); window.clearTimeout(timer); };
  }, [resize, session.id, session.running, session.transport]);
  return <div className="wb-log" ref={scroll} tabIndex={0} aria-label="Saída da sessão"
    onScroll={event => {
      const element = event.currentTarget;
      follow.current = (element.scrollHeight - element.scrollTop - element.clientHeight) < 24;
    }}>
    {session.clipped && <div className="wb-log-note">A saída mais antiga foi descartada.</div>}
    {session.logs.length
      ? <pre>{session.logs.map(chunk => <span key={chunk.seq} className={chunk.stream === "stderr" ? "wb-stderr" : undefined}>{chunk.text}</span>)}</pre>
      : <span className="wb-log-note">{session.running ? "Aguardando saída da sessão…" : "Não houve saída nesta sessão."}</span>}
  </div>;
}

function SessionToolsBar({ session, shell }: { session: WorkbenchSession; shell: SessionTools }) {
  return <>
    <SessionStatus session={session} />
    {session.running ? <button type="button" className="wb-icon-button" aria-label="Encerrar sessão"
      title="Encerrar sessão" disabled={!!shell.pending} onClick={() => void shell.stop(session)}>
      <Square size={14} />
    </button> : <button type="button" className="wb-icon-button" aria-label="Remover sessão encerrada"
      title="Remover da lista" disabled={session.draining} onClick={() => shell.remove(session.id)}>
      <X size={15} />
    </button>}
    <button type="button" aria-label="Limpar saída da sessão" title="Limpar saída da sessão" className="wb-icon-button"
      disabled={!session.logs.length && !session.clipped} onClick={() => shell.clearLog(session.id)}>
      <Trash2 size={14} />
    </button>
  </>;
}

function TerminalPane({ shell, folderId, ready, selected, select }: {
  shell: SessionTools;
  folderId: string | null;
  ready: boolean;
  selected: string;
  select: (id: string) => void;
}) {
  const sessions = shell.sessions.filter(session => session.kind !== "debug");
  const [profile, setProfile] = useState("");
  const [input, setInput] = useState("");
  const [feedback, setFeedback] = useState("");
  const command = useRef<HTMLInputElement>(null);
  const recall = useRef(new Map<string, { items: string[]; index: number; draft: string }>());
  const available = shell.profiles.find(p => p.id === profile && p.available)
    || shell.profiles.find(p => p.available);
  const session = sessions.find(s => s.id === selected) || sessions.at(-1);

  useEffect(() => {
    setInput("");
    setFeedback("");
    if (session?.running) command.current?.focus({ preventScroll: true });
  }, [session?.id]);

  async function start() {
    if (!available) return;
    const newSession = await shell.start(available.id, folderId);
    if (newSession) select(newSession.id);
  }
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!session?.running || shell.pending) return;
    const line = input;
    const target = session.id;
    const reply = await shell.send(target, line);
    if (!reply) return;
    const h = recall.current.get(target) || { items: [], index: 0, draft: "" };
    if (line.trim() && h.items.at(-1) !== line) h.items = [...h.items.slice(-49), line];
    h.index = h.items.length;
    h.draft = "";
    recall.current.set(target, h);
    setInput(prev => prev === line ? "" : prev);
    setFeedback("");
    command.current?.focus({ preventScroll: true });
  }
  function history(event: KeyboardEvent<HTMLInputElement>) {
    if (!session || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    const h = recall.current.get(session.id);
    if (!h?.items.length) return;
    if (event.key === "ArrowUp" && h.index === h.items.length) h.draft = input;
    h.index = Math.min(h.items.length, Math.max(0, h.index + (event.key === "ArrowUp" ? -1 : 1)));
    setInput(h.items[h.index] ?? h.draft);
    event.preventDefault();
  }
  function checkPaste(event: ClipboardEvent<HTMLInputElement>) {
    if (/[\r\n\0]/.test(event.clipboardData.getData("text/plain"))) {
      event.preventDefault();
      setFeedback("A colagem tinha mais de uma linha. Envie uma linha por vez.");
    }
  }

  return <>
    <div className="wb-toolbar">
      <WorkbenchPicker label="Perfil de terminal" value={available?.id ?? ""} onChange={setProfile}
        icon={<TerminalIcon size={13} aria-hidden="true" />}
        disabled={!ready || !shell.profiles.length || !!shell.pending}
        placeholder={shell.profilesStatus === "loading" ? "Carregando perfis…" : "Sem perfil disponível"}
        options={shell.profiles.map(profile => ({
          value: profile.id,
          label: profile.label,
          group: /^(powershell|cmd|pwsh)/i.test(profile.id) ? "Shell do Windows" : "Ambientes interativos",
          disabled: !profile.available,
          detail: profile.available ? undefined : "Indisponível",
        }))} />
      <button type="button" className="wb-action" onClick={() => void start()}
        disabled={!ready || !available || !!shell.pending}>
        <Plus size={14} /> Nova sessão
      </button>
      <button type="button" className="wb-icon-button" aria-label="Atualizar perfis" title="Atualizar perfis"
        disabled={!ready || shell.profilesStatus === "loading"} onClick={() => void shell.refresh()}>
        <RefreshCw size={14} />
      </button>
      <span className="wb-spacer" />
      <SessionChooser options={sessions} id={session?.id ?? ""} onSelect={select} />
      {session && <SessionToolsBar session={session} shell={shell} />}
    </div>
    {session ? <>
      <LogPane session={session} resize={shell.resize} />
      {session.running && <form onSubmit={event => void send(event)} className="wb-command">
        <ChevronRight size={15} aria-hidden="true" />
        <input ref={command} type="text" aria-label="Comando da sessão" value={input}
          placeholder="Digite uma linha e pressione Enter" autoComplete="off"
          autoCapitalize="off" spellCheck={false} maxLength={4096}
          onChange={event => { setInput(event.target.value); if (feedback) setFeedback(""); }}
          onPaste={checkPaste} onKeyDown={history}
        />
        <button type="submit" className="wb-action" disabled={!!shell.pending}>Enviar</button>
      </form>}
      {feedback && <div role="status" className="wb-hint">{feedback}</div>}
    </> : <Empty icon={<TerminalIcon size={21} />}>
      {ready ? <><strong>Abra um terminal local</strong><p>Escolha um perfil e crie uma sessão. Use Enter para enviar e ↑/↓ para rever comandos. Programas de tela cheia não são suportados.</p></>
        : <><strong>Conectando ao desktop…</strong><p>O terminal só está disponível no aplicativo.</p></>}
    </Empty>}
  </>;
}

function ProblemsPane({ diagnostics, busy, fileLabel, onJump }: {
  diagnostics?: readonly WorkbenchDiagnostic[];
  busy?: boolean;
  fileLabel?: string;
  onJump?: (line: number, column: number) => void;
}) {
  if (!fileLabel) return <Empty icon={<CircleHelp size={20} />}>
    <strong>Nenhum arquivo ativo</strong><p>Abra um arquivo para ver os diagnósticos disponíveis.</p>
  </Empty>;
  if (busy) return <Empty icon={<Activity size={20} />}><strong>Analisando {fileLabel}…</strong></Empty>;
  if (!diagnostics) return <Empty icon={<CircleHelp size={20} />}>
    <strong>Sem analisador para este arquivo</strong><p>O editor continua disponível normalmente.</p>
  </Empty>;
  if (!diagnostics.length) return <Empty icon={<Activity size={21} />}>
    <strong>Nenhum erro de sintaxe encontrado</strong><p>{fileLabel}</p>
  </Empty>;
  return <ul className="wb-items" aria-label="Lista de problemas">
    {diagnostics.map((diagnostic, index) => {
      const value = <>
        <AlertCircle size={15} data-level={diagnostic.severity} />
        <span className="wb-item-body">{diagnostic.message}
          <small>{diagnostic.fileLabel || fileLabel} · linha {diagnostic.line}, coluna {diagnostic.column}
            {diagnostic.source ? " · " + diagnostic.source : ""}</small>
        </span>
      </>;
      return <li key={index}>{onJump
        ? <button type="button" className="wb-row" onClick={() => onJump(diagnostic.line, diagnostic.column)}>{value}</button>
        : <span className="wb-row">{value}</span>}</li>;
    })}
  </ul>;
}

function OutputPane({ shell }: { shell: SessionTools }) {
  const [filter, setFilter] = useState("all");
  const values = shell.events.filter(event => filter === "all" || event.channel === filter);
  return <>
    <div className="wb-toolbar">
      <WorkbenchPicker label="Filtrar saída" value={filter} onChange={setFilter}
        icon={<Activity size={13} aria-hidden="true" />} className="wb-filter-picker"
        options={[
          { value: "all", label: "Todos os registros" },
          { value: "terminal", label: "Terminal" },
          { value: "debug", label: "Depuração" },
          { value: "application", label: "Obscure" },
        ]} />
      <span className="wb-spacer" />
      <button type="button" className="wb-action" disabled={!shell.events.length} onClick={shell.clearEvents}>
        <Trash2 size={14} /> Limpar registros
      </button>
    </div>
    {values.length ? <ul className="wb-items wb-events" aria-label="Registros da sessão">
      {values.map(event => <li key={event.id} className="wb-row" data-level={event.kind}>
        <time dateTime={new Date(event.time).toISOString()}>{new Date(event.time).toLocaleTimeString("pt-BR")}</time>
        <span>{event.channel === "debug" ? "Depuração" : event.channel === "terminal" ? "Terminal" : "Obscure"}</span>
        <span className="wb-item-body">{event.text}</span>
      </li>)}
    </ul> : <Empty icon={<Activity size={20} />}><strong>Nenhum registro neste canal</strong><p>As atividades do painel aparecem aqui durante a sessão do editor.</p></Empty>}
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
        title="Confirmar e executar o JavaScript ativo" onClick={() => void start()}>
        <Bug size={14} /> Iniciar arquivo JS
      </button>
      <span className="wb-spacer" />
      <SessionChooser options={list} id={session?.id ?? ""} onSelect={select} />
      {session && <SessionToolsBar session={session} shell={shell} />}
    </div>
    {session ? <>
      {session.running && controls && <div className="wb-toolbar wb-debug-controls" role="group" aria-label="Controles de execução">
        {DEBUG_ACTIONS.map(({ name, label, icon: Icon, needsPaused }) => <button
          type="button" className="wb-icon-button" key={name} title={label} aria-label={label}
          disabled={!!shell.pending || !state?.connected || state.paused !== needsPaused}
          onClick={() => void shell.debugAction(session.id, name)}>
          <Icon size={15} />
        </button>)}
        <span className="wb-debug-status">
          {state?.connected ? state.paused ? "Pausado" : "Executando" : "Conectando ao depurador…"}
          {state?.paused && fileName && " · " + fileName + (state.line ? ":" + state.line : "")}
        </span>
      </div>}
      <LogPane session={session} />
    </> : <Empty icon={<Bug size={20} />}>
      <strong>Nenhuma sessão de depuração</strong>
      <p>{!available ? "O Node.js com suporte à depuração não está disponível neste ambiente."
        : !file ? "Abra e salve um arquivo JavaScript para iniciar uma sessão com Node Inspector."
        : "Veja a saída e controle a execução: pausar, continuar ou avançar passo a passo. Ainda não há pontos de interrupção no editor."}</p>
    </Empty>}
  </>;
}

function PortsPane({ sessions }: {sessions: readonly WorkbenchSession[]}) {
  const ports = sessions.flatMap(session => session.ports.filter(p =>
    ["127.0.0.1", "::1", "localhost", "0.0.0.0", "::"].includes(p.host)
    && Number.isInteger(p.port) && p.port > 0 && p.port <= 65535,
  ).map(p => ({ ...p, name: session.label, id: session.id })));
  return ports.length ? <div className="wb-table-scroll">
    <table className="wb-ports">
      <thead><tr><th>Endereço</th><th>Sessão</th><th>Tipo</th></tr></thead>
      <tbody>{ports.map((port, index) => <tr key={port.id + ":" + port.host + ":" + port.port + ":" + index}>
        <td><code>{port.host.includes(":") ? "[" + port.host + "]" : port.host}:{port.port}</code></td>
        <td>{port.name}</td>
        <td>{port.kind === "node-inspector" ? "Node Inspector" : port.kind}</td>
      </tr>)}</tbody>
    </table>
  </div> : <Empty icon={<Plug2 size={20} />}>
    <strong>Nenhuma porta informada por uma sessão</strong>
    <p>Este painel mostra apenas as portas registradas pelos processos iniciados aqui.</p>
  </Empty>;
}

export function BottomPanel({
  active, onTab, open, onToggle, ready = true, folderId = null,
  diagnostics, diagnosticsBusy, fileLabel, onJump, debugFile, maxHeight,
}: Props) {
  const [height, setHeight] = useState(195);
  const [viewportLimit, setViewportLimit] = useState(viewportHeightLimit);
  useEffect(() => {
    const measure = () => setViewportLimit(viewportHeightLimit());
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const max = Math.max(1, Math.min(viewportLimit, maxHeight ?? viewportLimit));
  const min = Math.min(max, preferredMinHeight);
  const actualHeight = Math.max(min, Math.min(height, max));
  const [terminalSelected, setTerminalSelected] = useState("");
  const [debugSelected, setDebugSelected] = useState("");
  const shell = useWorkbenchSessions(open, ready);
  const tabs = useRef<HTMLDivElement>(null);
  const id = useId();
  const diagnosticCount = diagnostics?.filter(entry => entry.severity !== "info").length;
  const portCount = shell.sessions.reduce((count, session) => count + session.ports.length, 0);
  const runningCount = shell.sessions.filter(session => session.kind !== "debug" && session.running).length;
  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    const i = TABS.findIndex(([key]) => key === active);
    let next = i;
    if (event.key === "ArrowLeft") next = (i + TABS.length - 1) % TABS.length;
    else if (event.key === "ArrowRight") next = (i + 1) % TABS.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = TABS.length - 1;
    else return;
    event.preventDefault();
    onTab(TABS[next][0]);
    tabs.current?.querySelectorAll("button")[next]?.focus();
  }
  return <section aria-label="Painel inferior" className="workbench-bottom" hidden={!open}
    style={{ height: actualHeight }}>
    {open && <>
      <PanelDivider height={actualHeight} min={min} max={max} setHeight={setHeight} />
      <header className="wb-head">
        <div className="wb-tabs" role="tablist" ref={tabs} onKeyDown={navigate} aria-label="Ferramentas do painel">
          {TABS.map(([key, label]) => {
            const count = key === "problems" ? diagnosticCount : key === "ports" ? portCount
              : key === "terminal" ? runningCount : 0;
            return <button type="button" role="tab" key={key} id={id + "-tab-" + key}
              tabIndex={key === active ? 0 : -1} aria-selected={key === active}
              aria-controls={id + "-body"} onClick={() => onTab(key)}>
              {label}{!!count && <span className="wb-count" aria-label={String(count)}>{count}</span>}
            </button>;
          })}
        </div>
        <button type="button" className="wb-icon-button wb-close-panel" title="Ocultar painel inferior"
          aria-label="Ocultar painel inferior" onClick={onToggle}><X size={16} /></button>
      </header>
      <div className="wb-content" id={id + "-body"} role="tabpanel" aria-labelledby={id + "-tab-" + active}>
        {shell.error && <div className="wb-error" role="alert">
          <span>{shell.error}</span>
          <button type="button" className="wb-icon-button" aria-label="Dispensar mensagem" onClick={shell.dismissError}><X size={14} /></button>
        </div>}
        {active === "terminal" && <TerminalPane shell={shell} folderId={folderId} ready={ready} selected={terminalSelected} select={setTerminalSelected} />}
        {active === "problems" && <ProblemsPane diagnostics={diagnostics} busy={diagnosticsBusy} fileLabel={fileLabel} onJump={onJump} />}
        {active === "output" && <OutputPane shell={shell} />}
        {active === "debug" && <DebugPane shell={shell} file={debugFile} ready={ready} selected={debugSelected} select={setDebugSelected} />}
        {active === "ports" && <PortsPane sessions={shell.sessions} />}
      </div>
    </>}
  </section>;
}

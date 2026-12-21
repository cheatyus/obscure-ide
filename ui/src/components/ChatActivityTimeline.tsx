import { memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import {
  AlertTriangle,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Eye,
  FileEdit,
  FilePlus2,
  FolderOpen,
  Globe,
  ListChecks,
  Loader2,
  Search,
  Terminal,
  Trash2,
  Users,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import type { AgentTurn, WorkspaceActivity, WorkspaceCommand, WorkspacePlanEntry } from "../agent-chat-state";
import { useI18n, type Locale } from "../i18n";
import { HighlightedLine, MarkdownCode, highlightCodeLines, useCodeLanguage, useSmartAutoScroll } from "./code-highlight";

const ThoughtMarkdown = memo(function ThoughtMarkdown({ text, running }: { text: string; running: boolean }) {
  const { t } = useI18n();
  const boxRef = useRef<HTMLDivElement>(null);
  useSmartAutoScroll(boxRef, text, running ? "live" : "done");
  return (
    <div ref={boxRef} className="agent-chat-markdown agent-chat-thinking-markdown" dir="auto">
      <ReactMarkdown
        skipHtml
        urlTransform={() => ""}
        components={{
          a: ({ children }) => <span className="agent-chat-link">{children}</span>,
          img: ({ alt }) => <span>{alt || t("Imagem externa omitida")}</span>,
          code: ({ className, children }) => <MarkdownCode className={className}>{children}</MarkdownCode>,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});

const ReadCodePreview = memo(function ReadCodePreview({
  target,
  text,
  startLine,
  endLine,
}: {
  target: string;
  text: string;
  startLine: number;
  endLine?: number;
}) {
  const { t } = useI18n();
  const lines = useMemo(() => text.split(/\r?\n/), [text]);
  const lang = useCodeLanguage(target);
  const highlighted = useMemo(() => highlightCodeLines(lines, lang), [lines, lang]);
  const computedEnd = endLine ?? startLine + Math.max(0, lines.length - 1);
  return (
    <div className="agent-chat-step-expand">
      <div className="agent-chat-read-wrap">
        <div className="agent-chat-read-header">
          <span className="agent-chat-read-badge">
            {t("Seleção L{start}–L{end}", { start: String(startLine), end: String(computedEnd) })}
          </span>
          <span className="agent-chat-read-meta">
            {t("{count} linhas", { count: String(lines.length) })}
          </span>
        </div>
        <div className="agent-chat-diff-scroll agent-chat-read-code">
          {lines.map((line, i) => (
            <div key={i} className="agent-chat-diff-row read-selected" data-line-no={startLine + i}>
              <span className="agent-chat-diff-ln" aria-hidden="true">{startLine + i}</span>
              <code className="agent-chat-diff-code">
                <HighlightedLine spans={highlighted[i] ?? (line ? [{ text: line }] : [])} />
              </code>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
});

function formatDuration(ms?: number): string {
  if (ms === undefined || ms < 0) return "0s";
  const sec = Math.floor(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}

function activityIcon(kind: string, status: WorkspaceActivity["status"]) {
  if (status === "running") return <Loader2 size={13} className="agent-chat-spin" aria-hidden="true" />;
  if (status === "error" || status === "blocked") {
    return <AlertTriangle size={13} aria-hidden="true" />;
  }
  switch (kind) {
    case "thought":
      return <Brain size={13} aria-hidden="true" />;
    case "read":
      return <Eye size={13} aria-hidden="true" />;
    case "list":
      return <FolderOpen size={13} aria-hidden="true" />;
    case "find":
      return <Search size={13} aria-hidden="true" />;
    case "create":
      return <FilePlus2 size={13} aria-hidden="true" />;
    case "update":
      return <FileEdit size={13} aria-hidden="true" />;
    case "delete":
      return <Trash2 size={13} aria-hidden="true" />;
    case "run":
      return <Terminal size={13} aria-hidden="true" />;
    case "subagent":
      return <Users size={13} aria-hidden="true" />;
    case "browser":
      return <Globe size={13} aria-hidden="true" />;
    default:
      return <Check size={13} aria-hidden="true" />;
  }
}

function activityKindLabel(kind: string, t: (s: string) => string): string {
  const labels: Record<string, string> = {
    read: t("Leu"),
    list: t("Listou pasta"),
    find: t("Buscou"),
    analyze: t("Analisou"),
    create: t("Criou arquivo"),
    update: t("Editou arquivo"),
    delete: t("Excluiu arquivo"),
    run: t("Executou comando"),
    subagent: t("Subagente"),
    browser: t("Navegou"),
    thought: t("Pensamento"),
    plan: t("Plano"),
  };
  return labels[kind] ?? t("Ação");
}

function attachCommandReceipts(activities:readonly WorkspaceActivity[],commands?:readonly WorkspaceCommand[]) {
  const unlinked=[...(commands??[])];
  const matched=new Map<string,WorkspaceCommand>();
  for(const activity of activities){
    const target=activity.target?.trim();
    if(activity.kind!=="run"||!target) continue;
    let index=unlinked.findIndex(command=>command.command===target);
    if(index<0) index=unlinked.findIndex(command=>command.command.startsWith(target));
    if(index>=0) matched.set(activity.id,unlinked.splice(index,1)[0]);
  }
  return {matched,unlinked};
}

const progressLabels:Record<Locale,{title:string;done:string;running:string;pending:string;lastKnown:string}> = {
  "pt-BR":{title:"Etapas do modelo",done:"Concluída",running:"Em andamento",pending:"Pendente",lastKnown:"último estado informado"},
  en:{title:"Model steps",done:"Completed",running:"In progress",pending:"Pending",lastKnown:"last reported status"},
  fr:{title:"Étapes du modèle",done:"Terminée",running:"En cours",pending:"En attente",lastKnown:"dernier état signalé"},
  it:{title:"Passaggi del modello",done:"Completata",running:"In corso",pending:"In attesa",lastKnown:"ultimo stato segnalato"},
  ru:{title:"Шаги модели",done:"Выполнено",running:"В работе",pending:"Ожидает",lastKnown:"последний полученный статус"},
};

export const ChatTurnProgress = memo(function ChatTurnProgress({entries,running,source}:{
  entries?:readonly WorkspacePlanEntry[];
  running:boolean;
  source?:unknown;
}) {
  const {locale}=useI18n();
  const headingId=useId();
  const plan=source==="model"&&Array.isArray(entries)?entries.filter(item=>item&&typeof item.content==="string"&&item.content.trim()&&
    (item.status==="pending"||item.status==="in_progress"||item.status==="completed")):[];
  if(!plan.length) return null;
  const labels=progressLabels[locale];
  const completed=plan.filter(item=>item.status==="completed").length;
  const current=running?plan.findIndex(item=>item.status==="in_progress"):-1;
  const n=new Intl.NumberFormat(locale);
  return (
    <section className="agent-chat-turn-progress" aria-labelledby={headingId} data-agent-chat-turn-progress data-plan-source="model">
      <div className="agent-chat-progress-head">
        <h3 id={headingId}><ListChecks size={13} aria-hidden="true"/>{labels.title}</h3>
        <span className="agent-chat-progress-count" role="status">
          {n.format(completed)}/{n.format(plan.length)}
          <span className="agent-chat-sr-only"> {labels.done}</span>
        </span>
      </div>
      <ul className="agent-chat-plan-list">
        {plan.map((item,i)=>{
          const status=item.status;
          const label=status==="completed"?labels.done:status==="in_progress"
            ? (running?labels.running:labels.running+" ("+labels.lastKnown+")") : labels.pending;
          return <li className="agent-chat-plan-item" key={i} data-plan-status={status}
            aria-current={i===current?"step":undefined}>
            <span className="agent-chat-plan-dot" title={label} aria-hidden="true">
              {status==="completed" ? <Check size={11}/> : status==="in_progress"
                ? (running?<Loader2 className="agent-chat-spin" size={11}/>:<Clock size={11}/>) : null}
            </span>
            <span className="agent-chat-sr-only">{label}: </span>
            <span className="agent-chat-plan-content" dir="auto">{item.content}</span>
          </li>;
        })}
      </ul>
    </section>
  );
});


export function ChatActivityTimeline({
  turn,
  commands,
}: {
  turn: AgentTurn;
  commands?: readonly WorkspaceCommand[];
}) {
  const { t } = useI18n();
  const running = turn.status === "running";
  const allActivities = turn.activities ?? [];
  const activities = allActivities.filter((step) => step.kind !== "subagent");
  const thinking = turn.thinking?.trim() || "";
  const hasChronologicalThoughts = activities.some((step) => step.kind === "thought" && Boolean(step.text));
  const [liveMs, setLiveMs] = useState<number>(turn.elapsedMs ?? 0);
  const [streamExpanded,setStreamExpanded]=useState(true);
  const [workedExpanded,setWorkedExpanded]=useState(false);
  const headerRef=useRef<HTMLButtonElement>(null);
  const bodyRef=useRef<HTMLDivElement>(null);
  const bodyId=useId();
  const [openSteps, setOpenSteps] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLiveMs(turn.elapsedMs ?? 0);
  }, [turn.elapsedMs]);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setLiveMs((prev) => prev + 1000), 1000);
    return () => window.clearInterval(id);
  }, [running]);

  const commandReceipts=attachCommandReceipts(activities,commands);
  const hasDetails = Boolean(thinking || activities.length || commandReceipts.unlinked.length);
  // Each turn gets fresh live and finished disclosure preferences. The first
  // terminal render is closed; later receipts or timers cannot undo a reopen.
  const expanded=hasDetails&&(running?streamExpanded:workedExpanded);
  useLayoutEffect(()=>{
    if(!expanded && bodyRef.current?.contains(document.activeElement)){
      headerRef.current?.focus({preventScroll:true});
    }
  },[expanded]);
  if (!running && !hasDetails && !liveMs) return null;

  function toggleTimeline(){
    if(!hasDetails) return;
    (running?setStreamExpanded:setWorkedExpanded)(previous=>!previous);
  }

  const durationText = formatDuration(liveMs);
  const stepCount = activities.length+commandReceipts.unlinked.length;
  const subagentSteps = allActivities.filter((step) => step.kind === "subagent");
  const activeSubagents = subagentSteps.filter((step) => step.status === "running");
  const stepSummary =
    stepCount > 0
      ? t("{count} etapas", { count: String(stepCount) })
      : thinking
        ? t("Pensamento")
        : "";

  const toggleStep = (id: string) => setOpenSteps((old) => ({ ...old, [id]: !old[id] }));

  return (
    <div className="agent-chat-timeline" data-running={running || undefined}>
      <button
        type="button"
        className="agent-chat-timeline-head"
        ref={headerRef}
        aria-expanded={hasDetails?expanded:undefined}
        aria-controls={expanded?bodyId:undefined}
        aria-disabled={!hasDetails||undefined}
        onClick={toggleTimeline}
      >
        <span className="agent-chat-timeline-indicator" aria-hidden="true">
          {running ? (
            <>
              <span className="agent-chat-timeline-pulse" />
              <Loader2 size={12} className="agent-chat-spin" />
            </>
          ) : (
            <Clock size={12} />
          )}
        </span>
        <span className="agent-chat-timeline-status">
          {running
            ? t("Trabalhando… {time}", { time: durationText })
            : t("Trabalhou por {time}", { time: durationText })}
        </span>
        {stepSummary && <span className="agent-chat-timeline-count">· {stepSummary}</span>}
        {activeSubagents.length > 0 && (
          <span className="agent-chat-timeline-subagent-live">
            <Users size={11} aria-hidden="true" />
            <span>{activeSubagents[0].title || t("Subagente")}</span>
          </span>
        )}
        {!activeSubagents.length && subagentSteps.length > 0 && (
          <span className="agent-chat-timeline-subagent-done">
            <Users size={11} aria-hidden="true" />
            <span>{t("{count} subagente(s)", { count: String(subagentSteps.length) })}</span>
          </span>
        )}
        {hasDetails && (
          <m.span
            className="agent-chat-timeline-chevron"
            aria-hidden="true"
            animate={{ rotate: expanded ? 90 : 0 }}
            transition={{ type: "spring", stiffness: 500, damping: 32 }}
          >
            <ChevronRight size={13} />
          </m.span>
        )}
      </button>

      <AnimatePresence initial={false}>
        {expanded && hasDetails && (
          <m.div
            key="timeline-body"
            id={bodyId}
            ref={bodyRef}
            className="agent-chat-timeline-body"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
            style={{ overflow: "hidden" }}
          >
          {thinking && !hasChronologicalThoughts && (
            <div className="agent-chat-thought-card" aria-label={t("Pensamento")}>
              <div className="agent-chat-thought-label">
                <Brain size={12} aria-hidden="true" />
                <span>{t("Pensamento")}</span>
              </div>
              <ThoughtMarkdown text={thinking} running={running} />
            </div>
          )}

          {stepCount>0 && (
            <ol className="agent-chat-activity-list" aria-label={t("Etapas executadas")}>
              {activities.map((step) => {
                if (step.kind === "thought") {
                  return (
                    <li key={step.id} className="agent-chat-thought-step" data-activity-status={step.status}>
                      <div className="agent-chat-thought-label">
                        {activityIcon("thought", step.status)}
                        <span>{t("Pensamento")}</span>
                        {step.duration_ms !== undefined && (
                          <span className="agent-chat-activity-detail">{formatDuration(step.duration_ms)}</span>
                        )}
                      </div>
                      {step.text && <ThoughtMarkdown text={step.text} running={step.status === "running"} />}
                    </li>
                  );
                }
                const cmdMatch = commandReceipts.matched.get(step.id);
                const hasReadPreview = step.kind === "read" && Boolean(step.text);
                const hasCmdPreview = step.kind === "run" && Boolean(cmdMatch || step.target);
                const isExpandable = hasReadPreview || hasCmdPreview;
                const stepOpen = Boolean(openSteps[step.id]);
                const lineBadge =
                  step.line_start !== undefined && step.line_end !== undefined
                    ? `L${step.line_start}–L${step.line_end}`
                    : step.line_start !== undefined
                      ? `L${step.line_start}+`
                      : undefined;
                const detailLabel = lineBadge || step.detail;
                const rowContent = (
                  <>
                    <span
                      className="agent-chat-activity-icon"
                      data-activity-kind={step.kind}
                      data-activity-status={step.status}
                    >
                      {activityIcon(step.kind, step.status)}
                    </span>
                    <span className="agent-chat-activity-kind">{activityKindLabel(step.kind, t)}</span>
                    <bdi className="agent-chat-activity-target" title={step.target || step.title}>
                      {step.target || step.title}
                    </bdi>
                    {detailLabel && <span className="agent-chat-activity-detail">{detailLabel}</span>}
                    {isExpandable && (
                      <span className="agent-chat-activity-chevron" aria-hidden="true">
                        {stepOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                      </span>
                    )}
                  </>
                );
                const startLine = step.line_start ?? 1;
                return (
                  <li key={step.id} className="agent-chat-activity-card" data-activity-kind={step.kind} data-activity-status={step.status}>
                    {isExpandable ? (
                      <button
                        type="button"
                        className="agent-chat-activity-row agent-chat-step-toggle"
                        aria-expanded={stepOpen}
                        onClick={() => toggleStep(step.id)}
                      >
                        {rowContent}
                      </button>
                    ) : (
                      <div className="agent-chat-activity-row">{rowContent}</div>
                    )}

                    {!!step.items?.length && (
                      <ul className="agent-chat-list-items" aria-label={step.target || t("Conteúdo da pasta")}>
                        {step.items.slice(0, 14).map((entry, idx) => (
                          <li key={idx} className="agent-chat-list-chip" title={entry}>{entry}</li>
                        ))}
                        {step.items.length > 14 && (
                          <li className="agent-chat-list-more">+{step.items.length - 14}</li>
                        )}
                      </ul>
                    )}

                    {stepOpen && hasReadPreview && step.text && (
                      <ReadCodePreview
                        target={step.target || step.title}
                        text={step.text}
                        startLine={startLine}
                        endLine={step.line_end}
                      />
                    )}

                    {stepOpen && hasCmdPreview && (
                      <div className="agent-chat-step-expand">
                        <div className="agent-chat-command-full-wrap">
                          <span className="agent-chat-command-label">{t("Comando executado")}</span>
                          <pre className="agent-chat-command-full">{cmdMatch?.command || step.target}</pre>
                          {cmdMatch?.cwd && <div className="agent-chat-command-meta">{cmdMatch.cwd}</div>}
                          {cmdMatch?.stdout && <pre className="agent-chat-command-out">{cmdMatch.stdout}</pre>}
                          {cmdMatch?.stderr && <pre className="agent-chat-command-err">{cmdMatch.stderr}</pre>}
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
              {commandReceipts.unlinked.map(cmd=>(
                <li key={"command-receipt:"+cmd.id} data-activity-kind="run" data-command-receipt={cmd.id}>
                  <details className="agent-chat-command-item">
                    <summary>
                      <Terminal size={12} aria-hidden="true"/>
                      <code className="agent-chat-command-line" title={cmd.command}>{cmd.command}</code>
                      <span className="agent-chat-command-exit" data-exit-ok={cmd.exit_code===0}>exit {cmd.exit_code}</span>
                    </summary>
                    {cmd.cwd&&<div className="agent-chat-command-meta">{cmd.cwd}</div>}
                    {cmd.stdout&&<pre className="agent-chat-command-out">{cmd.stdout}</pre>}
                    {cmd.stderr&&<pre className="agent-chat-command-err">{cmd.stderr}</pre>}
                  </details>
                </li>
              ))}

            </ol>
          )}
          </m.div>
        )}
      </AnimatePresence>
    </div>
  );
}

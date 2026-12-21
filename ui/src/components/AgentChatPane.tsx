import {Fragment,isValidElement,memo,useEffect,useId,useLayoutEffect,useRef,useState,type CSSProperties,type DragEvent,type KeyboardEvent,type MouseEvent,type ReactNode} from "react";
import {ChatActivityTimeline,ChatTurnProgress} from "./ChatActivityTimeline";
import {ChatSubagentViews} from "./ChatSubagentViews";
import {ChatPlanReview} from "./ChatPlanReview";
import {ChatAdvisorPicker,advisorProviders} from "./ChatAdvisorPicker";
import {ChatChangeSummary,type ChatFileChangeSummary} from "./ChatChangeSummary";
import {ArrowRight, ArrowUp, Bookmark, Bot, Check, ChevronDown, ChevronLeft, ChevronRight, Command, Copy, ExternalLink, Eye, GitBranch, History, Loader2, MessageSquare, Mic, Paperclip, Pencil, Plus, Repeat2, RotateCcw, ShieldAlert, ShieldCheck, Square, Terminal, ThumbsDown, ThumbsUp, Trash2, Undo2, Volume2, VolumeX, X, Zap} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {AGENT_TEXT_LIMIT,canIncludeAgentTurn,
  type AgentChatController,type AgentEffort,type AgentTurn,type WorkspaceMode,type WorkspaceApproval} from "../agent-chat-state";
import {result,type Entry} from "../bridge";
import {useI18n} from "../i18n";
import {MarkdownCode,useSmartAutoScroll} from "./code-highlight";
import {ChatUsageTrigger} from "./ChatQuotaMeters";
import {FileGlyph} from "./FileIcon";
import {IconSwap, TextShimmer} from "./motion-ui";
import {copyWorkbenchText} from "./ExplorerActions";

import "./agent-chat.css";
import {useChatSlashMenu} from "./ChatSlashMenu";

type ComposerMenu = "add" | "access" | "model" | "agent" | "voice";
type MenuItem = {value:string; label:string; detail?:string; badge?:string; disabled?:boolean};
type UndoPreview = NonNullable<ReturnType<AgentChatController["getUndoPreview"]>>;

type EffortTheme = {
  primary: string;
  secondary: string;
  glow: string;
  rgb1: readonly [number, number, number];
  rgb2: readonly [number, number, number];
  speed: number;
};

const EFFORT_THEMES: Record<AgentEffort, EffortTheme> = {
  none:       { primary: "#64748b", secondary: "#94a3b8", glow: "rgba(100,116,139,0.28)", rgb1: [100,116,139], rgb2: [148,163,184], speed: 0.25 },
  minimal:    { primary: "#38bdf8", secondary: "#7dd3fc", glow: "rgba(56,189,248,0.38)",  rgb1: [56,189,248],  rgb2: [125,211,252], speed: 0.75 },
  low:        { primary: "#06b6d4", secondary: "#22d3ee", glow: "rgba(6,182,212,0.42)",   rgb1: [6,182,212],   rgb2: [34,211,238],  speed: 1.4 },
  medium:     { primary: "#3b82f6", secondary: "#60a5fa", glow: "rgba(59,130,246,0.46)",  rgb1: [59,130,246],  rgb2: [96,165,250],  speed: 2.35 },
  high:       { primary: "#7c3aed", secondary: "#a78bfa", glow: "rgba(124,58,237,0.52)",  rgb1: [124,58,237],  rgb2: [167,139,250], speed: 3.8 },
  xhigh:      { primary: "#c026d4", secondary: "#f472b6", glow: "rgba(192,38,212,0.56)",  rgb1: [192,38,212],  rgb2: [244,114,182], speed: 5.5 },
  ultra:      { primary: "#f97316", secondary: "#fb923c", glow: "rgba(249,115,22,0.58)",  rgb1: [249,115,22],  rgb2: [251,146,60],  speed: 7.4 },
  persistent: { primary: "#eab308", secondary: "#fde047", glow: "rgba(234,179,8,0.58)",   rgb1: [234,179,8],   rgb2: [253,224,71],  speed: 8.6 },
  max:        { primary: "#ef4444", secondary: "#f59e0b", glow: "rgba(239,68,68,0.62)",   rgb1: [239,68,68],   rgb2: [245,158,11],  speed: 10.4 },
};

function EffortUniverseCanvas({ theme, fraction }: { theme: EffortTheme; fraction: number }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const targetRef = useRef({ theme, fraction });
  targetRef.current = { theme, fraction };

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = canvas?.parentElement;
    if (!canvas || !host) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reducedMotion = typeof window !== "undefined"
      && typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const stars = Array.from({ length: 76 }, (_, idx) => {
      const seed = (idx * 9301 + 49297) % 233280;
      const r1 = seed / 233280;
      const r2 = ((idx * 4391 + 17389) % 233280) / 233280;
      const r3 = ((idx * 7127 + 31991) % 233280) / 233280;
      return {
        x: r1,
        y: r2,
        z: 0.25 + r3 * 0.85,
        size: 0.55 + r3 * 1.15,
        phase: idx * 0.73,
        mix: (idx % 5) / 4,
      };
    });

    const cur = {
      speed: targetRef.current.theme.speed,
      frac: targetRef.current.fraction,
      r1: targetRef.current.theme.rgb1[0],
      g1: targetRef.current.theme.rgb1[1],
      b1: targetRef.current.theme.rgb1[2],
      r2: targetRef.current.theme.rgb2[0],
      g2: targetRef.current.theme.rgb2[1],
      b2: targetRef.current.theme.rgb2[2],
    };

    let width = 0;
    let height = 0;
    let dpr = 1;
    const syncSize = () => {
      const rect = host.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, Math.round(rect.width));
      height = Math.max(1, Math.round(rect.height));
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }
    };
    syncSize();
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(syncSize) : null;
    ro?.observe(host);

    let rafId = 0;
    let lastTs = performance.now();

    const draw = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
      lastTs = now;
      const damp = reducedMotion ? 1 : 1 - Math.exp(-9 * dt);
      const tgt = targetRef.current;
      cur.speed += (tgt.theme.speed - cur.speed) * damp;
      cur.frac += (tgt.fraction - cur.frac) * damp;
      cur.r1 += (tgt.theme.rgb1[0] - cur.r1) * damp;
      cur.g1 += (tgt.theme.rgb1[1] - cur.g1) * damp;
      cur.b1 += (tgt.theme.rgb1[2] - cur.b1) * damp;
      cur.r2 += (tgt.theme.rgb2[0] - cur.r2) * damp;
      cur.g2 += (tgt.theme.rgb2[1] - cur.g2) * damp;
      cur.b2 += (tgt.theme.rgb2[2] - cur.b2) * damp;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const nebulaX = width * (0.2 + cur.frac * 0.66);
      const nebulaY = height * 0.54;
      const grad = ctx.createRadialGradient(nebulaX, nebulaY, 4, nebulaX, nebulaY, width * 0.82);
      const intensity = 0.14 + Math.min(0.2, cur.frac * 0.18);
      grad.addColorStop(0, `rgba(${Math.round(cur.r1)}, ${Math.round(cur.g1)}, ${Math.round(cur.b1)}, ${intensity})`);
      grad.addColorStop(0.5, `rgba(${Math.round(cur.r2)}, ${Math.round(cur.g2)}, ${Math.round(cur.b2)}, ${intensity * 0.42})`);
      grad.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      const trailFactor = Math.max(0, cur.speed - 1.1) * 3.2;
      const driftPxPerSec = 10 + cur.speed * 26;

      for (const s of stars) {
        if (!reducedMotion) {
          s.x -= (driftPxPerSec * s.z * dt) / Math.max(120, width);
          if (s.x < -0.08) {
            s.x = 1.06;
            s.y = (s.y * 0.618 + 0.27) % 1;
          }
        }
        const sx = s.x * width;
        const sy = s.y * height;
        const twinkle = reducedMotion ? 0.72 : 0.48 + 0.52 * Math.sin(now * 0.0024 * (0.6 + cur.speed * 0.22) + s.phase);
        const alpha = Math.min(0.95, (0.28 + s.z * 0.56) * twinkle);
        const mr = Math.round(255 * (1 - s.mix * 0.55) + cur.r2 * (s.mix * 0.55));
        const mg = Math.round(255 * (1 - s.mix * 0.55) + cur.g2 * (s.mix * 0.55));
        const mb = Math.round(255 * (1 - s.mix * 0.55) + cur.b2 * (s.mix * 0.55));

        if (trailFactor > 0.4) {
          const streak = trailFactor * s.z;
          const lineGrad = ctx.createLinearGradient(sx, sy, sx + streak, sy);
          lineGrad.addColorStop(0, `rgba(255, 255, 255, ${alpha})`);
          lineGrad.addColorStop(0.35, `rgba(${mr}, ${mg}, ${mb}, ${alpha * 0.72})`);
          lineGrad.addColorStop(1, `rgba(${Math.round(cur.r1)}, ${Math.round(cur.g1)}, ${Math.round(cur.b1)}, 0)`);
          ctx.strokeStyle = lineGrad;
          ctx.lineWidth = Math.max(0.8, s.size * 0.9);
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(sx, sy);
          ctx.lineTo(sx + streak, sy);
          ctx.stroke();
        } else {
          ctx.fillStyle = `rgba(${mr}, ${mg}, ${mb}, ${alpha})`;
          ctx.beginPath();
          ctx.arc(sx, sy, s.size, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    rafId = window.requestAnimationFrame(draw);
    return () => {
      window.cancelAnimationFrame(rafId);
      ro?.disconnect();
    };
  }, [reducedMotionOrNull()]);

  return <div className="agent-chat-effort-backdrop" aria-hidden="true">
    <canvas ref={canvasRef} className="agent-chat-effort-universe"/>
  </div>;
}

function reducedMotionOrNull() { return 0; }

function UndoConfirmDialog({
  preview,
  busy,
  error,
  onCancel,
  onConfirm,
}:{
  preview: UndoPreview;
  busy: boolean;
  error: string;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const { t } = useI18n();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-undo-default]")?.focus();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, []);

  const followingCount = Math.max(0, preview.turnCount - 1);
  const actionLabel = (action: "create" | "update" | "delete") =>
    action === "create" ? t("Excluir criado")
      : action === "delete" ? t("Recriar apagado")
        : t("Restaurar anterior");

  return <dialog ref={dialogRef} className="agent-chat-undo-dialog" aria-labelledby={titleId}
    onCancel={e => { e.preventDefault(); if (!busy) onCancel(); }}>
    <header className="agent-chat-undo-dialog-head">
      <div className="agent-chat-undo-dialog-title">
        <Undo2 size={15} aria-hidden="true"/>
        <strong id={titleId}>{t("Desfazer mensagem?")}</strong>
      </div>
      <button type="button" className="agent-chat-icon" disabled={busy}
        aria-label={t("Fechar diálogo")} onClick={onCancel}>
        <X size={15} aria-hidden="true"/>
      </button>
    </header>
    <div className="agent-chat-undo-dialog-body">
      <p className="agent-chat-undo-desc">
        {followingCount > 0
          ? t("Esta mensagem e mais {count} seguintes serão removidas da conversa, e o texto desta mensagem voltará para a caixa de entrada.", { count: followingCount })
          : t("Apenas esta mensagem será removida da conversa e o texto voltará para a caixa de entrada.")}
      </p>
      {preview.fileOps.length > 0 ? (
        <div className="agent-chat-undo-files-box">
          <span className="agent-chat-undo-section-label">{t("Alterações de arquivo que serão revertidas:")}</span>
          <ul className="agent-chat-undo-files-list">
            {preview.fileOps.map(op => (
              <li key={op.path} className="agent-chat-undo-file-row">
                <FileGlyph name={op.path} kind="file" size={13}/>
                <bdi className="agent-chat-undo-file-path">{op.path}</bdi>
                <span className="agent-chat-undo-file-badge" data-action={op.action}>{actionLabel(op.action)}</span>
              </li>
            ))}
          </ul>
          {preview.fileOps.some(op => op.hasWarning) && (
            <small className="agent-chat-undo-note">{t("Alterações binárias podem exigir revisão manual.")}</small>
          )}
        </div>
      ) : (
        <p className="agent-chat-undo-empty-files">{t("Nenhum arquivo do projeto foi alterado neste trecho.")}</p>
      )}
      {preview.commandCount > 0 && (
        <p className="agent-chat-undo-warning" role="note">
          <Terminal size={13} aria-hidden="true"/>
          <span>{t("Comandos já executados no terminal não são desfeitos automaticamente ({count}).", { count: preview.commandCount })}</span>
        </p>
      )}
      {error && <p className="agent-chat-error" role="alert">{error}</p>}
    </div>
    <footer className="agent-chat-undo-dialog-foot">
      <button type="button" data-undo-default disabled={busy} onClick={onCancel}>{t("Cancelar")}</button>
      <button type="button" className="agent-chat-undo-confirm" disabled={busy} onClick={onConfirm}>
        {busy && <Loader2 size={13} className="agent-chat-spin" aria-hidden="true"/>}
        <span>{busy ? t("Desfazendo…") : t("Confirmar Undo")}</span>
      </button>
    </footer>
  </dialog>;
}

function safeExternalHref(raw?:string):string | undefined {
  if (!raw) return undefined;
  try {
    const parsed=new URL(raw.trim());
    return parsed.protocol==="https:" || parsed.protocol==="http:" ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}

function extractRawText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractRawText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return extractRawText(node.props.children);
  return "";
}

function ChatCodeBlock({ children }: { children?: ReactNode }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const langMatch = isValidElement<{ className?: string }>(children)
    ? /language-([\w#+.-]+)/i.exec(children.props.className || "")
    : null;
  const languageLabel = langMatch?.[1] || "código";
  function copyBlock() {
    const raw = extractRawText(children).replace(/\n$/, "");
    if (!raw) return;
    void copyWorkbenchText(raw);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  }
  return (
    <div className="agent-chat-code-card">
      <div className="agent-chat-code-head">
        <span>{languageLabel}</span>
        <button
          type="button"
          className="agent-chat-code-copy"
          aria-label={t("Copiar código")}
          title={t("Copiar código")}
          onClick={copyBlock}
        >
          {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
        </button>
      </div>
      <pre>{children}</pre>
    </div>
  );
}

const AssistantText=memo(function AssistantText({text}:{text:string}) {
  const {t,locale}=useI18n();
  return <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} urlTransform={url=>safeExternalHref(url) ?? ""} components={{
    a:({href,children})=>{
      const safe=safeExternalHref(href);
      if (!safe) return <span className="agent-chat-link-disabled">{children}</span>;
      return <a href={safe} className="agent-chat-link" title={safe} rel="noreferrer noopener"
        onClick={event=>{
          event.preventDefault();
          event.stopPropagation();
          const opener=window.pywebview?.api?.agent_chat_open_external_url;
          if (opener) void result(opener(safe)).catch(()=>{});
          else window.open(safe,"_blank","noopener,noreferrer");
        }}>
        <span>{children}</span>
        <ExternalLink size={11} className="agent-chat-link-icon" aria-hidden="true"/>
      </a>;
    },
    img:({alt})=><span>{alt || t("Imagem externa omitida")}</span>,
    pre:({children})=><ChatCodeBlock>{children}</ChatCodeBlock>,
    code:({className,children})=><MarkdownCode className={className}>{children}</MarkdownCode>,
  }}>{text}</ReactMarkdown>;
});

function References({references,remove}:{references:readonly Entry[];remove:(id:string)=>void}) {
  const {t,locale}=useI18n();
  if (!references.length) return null;
  return <div className="agent-chat-references">
    <span>{t("Referências locais (não enviadas)")}</span>
    {references.map(item=><button type="button" key={item.id}
      aria-label={t("Retirar {name}",{name:item.name})} title={t("Retirar {name}",{name:item.name})}
      onClick={()=>remove(item.id)}>
      <FileGlyph name={item.name} kind={item.kind} size={14}/>
      <bdi>{item.name}</bdi><X size={12} aria-hidden="true"/>
    </button>)}
  </div>;
}

function formatTurnTime(ts:number|undefined, nowMs:number, t:(key:string, vars?:Record<string,string|number>)=>string):string {
  if (!ts || ts<=0) return "";
  const diffSec=Math.max(0,Math.floor((nowMs-ts)/1000));
  if (diffSec<45) return t("agora");
  const mins=Math.floor(diffSec/60);
  if (mins<60) return t("há {n}m",{n:mins});
  const hours=Math.floor(mins/60);
  if (hours<24) return t("há {n}h",{n:hours});
  const days=Math.floor(hours/24);
  return t("há {n}d",{n:days});
}

function TranscriptTurn({turn,running,nowMs,toggle,decide,openChange,compareChange,deciding,onSpeak,speaking,stopSpeaking,onCopy,onFork,onUndo,onFeedback,planReview,resumePlan}:{
  turn:AgentTurn;running:boolean;nowMs:number;toggle:()=>void;planReview?:ReactNode;resumePlan?:()=>void;decide?:(p:WorkspaceApproval,allow:boolean)=>void;
  openChange?:(id:string,path:string)=>void;compareChange?:(file:ChatFileChangeSummary)=>void;deciding:boolean;
  onSpeak?:(text:string)=>void;speaking?:boolean;stopSpeaking?:()=>void;
  onCopy:(text:string)=>Promise<boolean>;onFork:(id:string)=>void;onUndo:(id:string)=>void;onFeedback:(id:string, vote:"up"|"down")=>void;
}) {
  const {t,locale}=useI18n();
  const [copiedReply,setCopiedReply]=useState(false);
  const [copiedPrompt,setCopiedPrompt]=useState(false);
  const copyTimer=useRef<number|null>(null);
  const promptCopyTimer=useRef<number|null>(null);
  useEffect(()=>()=>{
    if (copyTimer.current!==null) window.clearTimeout(copyTimer.current);
    if (promptCopyTimer.current!==null) window.clearTimeout(promptCopyTimer.current);
  },[]);
  const copyableText=(turn.response || turn.message || "").trim();
  const relTime=formatTurnTime(turn.createdAt,nowMs,t);
  return <article className="agent-chat-turn" data-agent-turn={turn.status}>
    <div className="agent-chat-user-group">
      <div className="agent-chat-user">
        {!!turn.attachments?.length && <ul className="agent-chat-turn-attachments" aria-label={t("Arquivos anexados")}>
          {turn.attachments.map((name,idx)=><li key={`${idx}-${name}`}>
            <FileGlyph name={name} kind="file" size={12}/>
            <bdi>{name}</bdi>
          </li>)}
        </ul>}
        <div className="agent-chat-plain" dir="auto">{turn.prompt}</div>
      </div>
      <div className="agent-chat-user-actions" role="group" aria-label={t("Ações da mensagem")}>
        <span className="agent-chat-user-time">{relTime}</span>
        <button type="button" className="agent-chat-turn-action"
          aria-label={t(copiedPrompt ? "Copiado" : "Copiar mensagem")}
          title={t(copiedPrompt ? "Copiado" : "Copiar mensagem")}
          data-copied={copiedPrompt || undefined}
          onClick={()=>{
            void onCopy(turn.prompt).then(ok=>{
              if (!ok) return;
              setCopiedPrompt(true);
              if (promptCopyTimer.current!==null) window.clearTimeout(promptCopyTimer.current);
              promptCopyTimer.current=window.setTimeout(()=>setCopiedPrompt(false),1500);
            });
          }}>
          <IconSwap
            active={copiedPrompt}
            idleIcon={<Copy size={13} aria-hidden="true"/>}
            activeIcon={<Check size={13} aria-hidden="true"/>}
          />
        </button>
        <button type="button" className="agent-chat-turn-action"
          disabled={running}
          aria-label={t("Desfazer mensagem")}
          title={t("Desfazer mensagem")}
          onClick={()=>onUndo(turn.id)}>
          <Undo2 size={13} aria-hidden="true"/>
        </button>
      </div>
    </div>
    <div className="agent-chat-answer">
      <div className="agent-chat-reply-heading">
        <strong className="agent-chat-reply-identity"><bdi>{turn.providerLabel}</bdi> <span>· <bdi>{turn.modelLabel}</bdi></span></strong>
        <div className="agent-chat-reply-head-actions">
          {turn.status==="complete" && Boolean(turn.response?.trim()) && onSpeak && (
            <button type="button" className="agent-chat-icon agent-chat-reply-head-btn"
              aria-label={t(speaking ? "Parar voz" : "Ouvir resposta")}
              title={t(speaking ? "Parar voz" : "Ouvir resposta")}
              onClick={()=>speaking ? stopSpeaking?.() : onSpeak(turn.response)}>
              {speaking ? <VolumeX size={13} aria-hidden="true"/> : <Volume2 size={13} aria-hidden="true"/>}
            </button>
          )}
          {canIncludeAgentTurn(turn) && <button type="button" className="agent-chat-icon agent-chat-reply-head-btn agent-chat-bookmark"
            aria-label={t("Usar neste histórico")} title={t("Usar neste histórico")}
            aria-pressed={!turn.excluded} disabled={running} onClick={toggle}>
            <Bookmark size={13} aria-hidden="true"/>
          </button>}
        </div>
      </div>
      <ChatActivityTimeline turn={turn} commands={turn.workspace?.commands}/>
      <ChatTurnProgress entries={turn.plan} running={turn.status==="running"} source={"planSource" in turn?turn.planSource:undefined}/>
      <ChatSubagentViews activities={turn.activities} parentRunning={turn.status==="running"}/>
      {turn.flow==="plan" && (turn.status==="running" || turn.status==="complete") ? planReview :
        turn.status==="running" ? <p className="agent-chat-muted" role="status" data-agent-answer-waiting>
          <TextShimmer>{t("Preparando a resposta.")}</TextShimmer>
        </p> :
        turn.status==="complete" && turn.response.trim() ? <div className="agent-chat-markdown" dir="auto" data-agent-final-answer>
          <AssistantText text={turn.response}/>
        </div> :
        turn.status==="complete" && !turn.message && !turn.workspace?.pending && !turn.workspace?.changes.length && !turn.workspace?.commands?.length
          && !turn.activities?.some(step=>step.kind!=="thought" && step.kind!=="plan")
          ? <p className="agent-chat-muted">{t("Nenhum texto recebido.")}</p> : null}
      {turn.message && <p className="agent-chat-muted" role={turn.status==="failed"?"alert":undefined}>{turn.message}</p>}
      {turn.status==="cancelled" && <p className="agent-chat-muted">{t("Resposta interrompida.")}</p>}
      {turn.status==="failed" && !turn.message && <p className="agent-chat-muted" role="alert">{t("O provedor não concluiu a resposta.")}</p>}
      {(turn.status==="failed" || turn.status==="cancelled") && !!turn.response.trim() &&
        <details className="agent-chat-partial-answer" data-agent-partial-answer>
          <summary>{t("Ver trecho recebido")}</summary>
          <div className="agent-chat-plain" dir="auto">{turn.response}</div>
        </details>}
      {turn.status!=="running" && turn.clipped && <p className="agent-chat-muted">{t("O restante da resposta foi omitido pelo limite de visualização.")}</p>}
      {turn.workspace?.pending && decide && (() => {
        const pending=turn.workspace.pending;
        const operations:Record<string,string>={
          list:"Listar pasta",read:"Ler arquivo",create:"Criar arquivo",update:"Editar arquivo",
          edit:"Editar arquivo",delete:"Apagar arquivo",run_command:"Executar comando",
          execute:"Executar comando",spawn_subagent:"Iniciar subagente",browser:"Usar navegador",windows_version:"Consultar versão do Windows",
        };
        const write=pending.action==="update" || pending.action==="create" || pending.action==="delete";
        const hasCmd=pending.action==="run_command" || !!pending.preview.command;
        const riskLevel=hasCmd || pending.action==="delete" ? "high" : write ? "medium" : "low";
        const riskLabel=riskLevel==="high" ? t("Alto impacto") : riskLevel==="medium" ? t("Edição") : t("Leitura");
        return <section className="agent-chat-workspace-review" data-risk-level={riskLevel} aria-label={t("Revisar ação do agente")}>
          <div className="agent-chat-workspace-review-head">
            <span className="agent-chat-workspace-review-title">
              {riskLevel==="low" ? <ShieldCheck size={13} aria-hidden="true"/> : <ShieldAlert size={13} aria-hidden="true"/>}
              <strong>{t(operations[pending.action]??"Operação do workspace")}</strong>
            </span>
            <span className="agent-chat-workspace-risk-badge" data-risk-level={riskLevel}>{riskLabel}</span>
          </div>
          {pending.path&&<bdi className="agent-chat-workspace-path">{pending.path}</bdi>}
          {hasCmd && pending.preview.command && <pre>{pending.preview.command}</pre>}
          {pending.preview.detail && <p className="agent-chat-muted">{pending.preview.detail}</p>}
          {write&&<div className="agent-chat-workspace-diff-stats"><span className="diff-add">+{pending.preview.added??0}</span><span>·</span><span className="diff-del">−{pending.preview.removed??0}</span></div>}
          {write&&<details><summary>{t("Ver antes e depois")}</summary>
            {pending.preview.before!=null&&<><span>{t("Antes")}</span><pre>{pending.preview.before}</pre></>}
            {pending.preview.after!=null&&<><span>{t("Depois")}</span><pre>{pending.preview.after}</pre></>}
          </details>}
          <div className="agent-chat-workspace-actions">
            <button type="button" className="agent-chat-workspace-approve" disabled={deciding} onClick={()=>decide(pending,true)}>
              <Check size={12} aria-hidden="true"/>
              <span>{t("Aprovar")}</span>
            </button>
            <button type="button" className="agent-chat-workspace-deny" disabled={deciding} onClick={()=>decide(pending,false)}>
              <X size={12} aria-hidden="true"/>
              <span>{t("Bloquear")}</span>
            </button>
          </div>
        </section>;
      })()}
      {turn.flow==="apply-plan" && (turn.status==="failed" || turn.status==="cancelled") &&
        <div className="agent-chat-apply-evidence" data-agent-chat-apply-evidence>
          <span>{!turn.workspace?.changes?.length
            ? t("A execução não foi concluída. Nenhuma alteração de arquivo foi registrada.")
            : turn.workspace.changes.every(change=>/\.(?:md|markdown)$/iu.test(change.path))
              ? t("A execução não foi concluída. Só arquivos Markdown foram registrados; não há registro de alteração no código.")
              : t("A execução não foi concluída. As alterações registradas não comprovam que a implementação terminou.")}</span>
          {resumePlan&&<button type="button" disabled={running||deciding} onClick={resumePlan}>{t("Retomar implementação")}</button>}
        </div>}
      <ChatChangeSummary changes={turn.workspace?.changes} running={turn.status==="running"} onOpenFile={openChange} onCompareFile={compareChange}/>
      {turn.status!=="running" && (
        <footer className="agent-chat-turn-footer" aria-label={t("Ações da resposta")}>
          <button type="button" className="agent-chat-turn-action" disabled={!copyableText}
            aria-label={t(copiedReply ? "Copiado" : "Copiar resposta")}
            title={t(copiedReply ? "Copiado" : "Copiar resposta")}
            data-copied={copiedReply || undefined}
            onClick={()=>{
              if (!copyableText) return;
              void onCopy(copyableText).then(ok=>{
                if (!ok) return;
                setCopiedReply(true);
                if (copyTimer.current!==null) window.clearTimeout(copyTimer.current);
                copyTimer.current=window.setTimeout(()=>setCopiedReply(false),1600);
              });
            }}>
            <IconSwap
              active={copiedReply}
              idleIcon={<Copy size={13} aria-hidden="true"/>}
              activeIcon={<Check size={13} aria-hidden="true"/>}
            />
          </button>
          <button type="button" className="agent-chat-turn-action" disabled={running}
            aria-label={t("Ramificar conversa a partir daqui")}
            title={t("Ramificar conversa a partir daqui")}
            onClick={()=>onFork(turn.id)}>
            <GitBranch size={13} aria-hidden="true"/>
          </button>
          <button type="button" className="agent-chat-turn-action"
            aria-label={t("Resposta útil")} title={t("Resposta útil")}
            aria-pressed={turn.feedback==="up"} data-feedback={turn.feedback==="up" ? "up" : undefined}
            onClick={()=>onFeedback(turn.id,"up")}>
            <ThumbsUp size={13} aria-hidden="true"/>
          </button>
          <button type="button" className="agent-chat-turn-action"
            aria-label={t("Resposta não ajudou")} title={t("Resposta não ajudou")}
            aria-pressed={turn.feedback==="down"} data-feedback={turn.feedback==="down" ? "down" : undefined}
            onClick={()=>onFeedback(turn.id,"down")}>
            <ThumbsDown size={13} aria-hidden="true"/>
          </button>
          {relTime && <span className="agent-chat-turn-time">{relTime}</span>}
        </footer>
      )}

    </div>
  </article>;
}

export function AgentChatPane({chat,references,removeReference,openSettings,hasDirty,openWorkspaceFile,openCompareFile,externalDropActive=false}:{
  chat:AgentChatController;references:readonly Entry[];removeReference:(id:string)=>void;openSettings:()=>void;
  hasDirty:()=>boolean;openWorkspaceFile:(entry:Entry)=>void;openCompareFile?:(file:ChatFileChangeSummary)=>void;
  externalDropActive?:boolean;
}) {
  const {t,locale}=useI18n();
  const [osDragOver,setOsDragOver]=useState(false);
  const [pendingUndo,setPendingUndo]=useState<UndoPreview|null>(null);
  const [undoBusy,setUndoBusy]=useState(false);
  const [undoError,setUndoError]=useState("");
  useEffect(()=>{
    if (!osDragOver) return;
    const clear=()=>setOsDragOver(false);
    window.addEventListener("dragend",clear);
    window.addEventListener("drop",clear);
    return ()=>{window.removeEventListener("dragend",clear);window.removeEventListener("drop",clear);};
  },[osDragOver]);
  const hasFileTransfer=(dt:DataTransfer|null)=>Boolean(dt && Array.from(dt.types).includes("Files"));
  const scroller=useRef<HTMLDivElement>(null);
  const input=useRef<HTMLTextAreaElement>(null);
  const {scrollToBottomNow}=useSmartAutoScroll(scroller,chat.turns,chat.chatId);
  const prevTurnCountRef=useRef(chat.turns.length);
  useEffect(()=>{
    if (chat.turns.length>prevTurnCountRef.current) scrollToBottomNow();
    prevTurnCountRef.current=chat.turns.length;
  },[chat.turns.length,scrollToBottomNow]);
  const [menu,setMenu]=useState<ComposerMenu|null>(null);
  const [pendingAccessMode,setPendingAccessMode]=useState<WorkspaceMode|null>(null);
  const [historyOpen,setHistoryOpen]=useState(false);
  const [advisorPickerOpen,setAdvisorPickerOpen]=useState(false);
  const advisorSetup=useRef<HTMLDivElement>(null);
  const [queueOpen,setQueueOpen]=useState(true);
  const [nowMs,setNowMs]=useState(()=>Date.now());
  useEffect(()=>{
    const id=window.setInterval(()=>setNowMs(Date.now()),30000);
    return ()=>window.clearInterval(id);
  },[]);
  const popupId=useId();
  const popup=useRef<HTMLDivElement>(null);
  const opener=useRef<HTMLButtonElement|null>(null);
  const [modelView,setModelView]=useState<"summary"|"list">("summary");
  function closeMenu(restore=false) {
    setMenu(null);
    setPendingAccessMode(null);
    if(restore) opener.current?.focus({preventScroll:true});
  }
  function triggerProps(kind:ComposerMenu,label:string,role:"menu"|"listbox"|"dialog") {
    return {
      type:"button" as const,"aria-label":label,title:label,"aria-haspopup":role,
      "aria-expanded":menu===kind,"aria-controls":menu===kind?popupId:undefined,
      onClick:(event:MouseEvent<HTMLButtonElement>)=>{
        const closing=menu===kind;
        if(kind==="model" && !closing) setModelView("summary");
        if(kind==="access") setPendingAccessMode(null);
        opener.current=event.currentTarget;setMenu(closing?null:kind);
      },
      onKeyDown:(event:KeyboardEvent<HTMLButtonElement>)=>{
        if(event.key==="ArrowDown" || event.key==="ArrowUp"){
          if(kind==="model" && menu!==kind) setModelView("summary");
          event.preventDefault();event.stopPropagation();opener.current=event.currentTarget;setMenu(kind);
        }
      },
    };
  }
  useLayoutEffect(()=>{
    if(!menu) return;
    const box=popup.current;
    const preference=menu==="model"
      ?modelView==="list"?'[role=listbox] button[aria-selected=true]:not(:disabled)':"[data-model-disclosure]"
      :"button[aria-selected=true]:not(:disabled)";
    const fallback=menu==="model"&&modelView==="list"?"[role=listbox] button:not(:disabled)":"button:not(:disabled)";
    const focusable=box?.querySelector<HTMLElement>(preference)??box?.querySelector<HTMLElement>(fallback)
      ??box?.querySelector<HTMLElement>("button:not(:disabled)");

    (focusable??box)?.focus({preventScroll:true});
    focusable?.scrollIntoView({block:"nearest",inline:"nearest"});
    function outside(e:Event){
      if(e.target instanceof Node && !box?.contains(e.target) && !opener.current?.contains(e.target)) setMenu(null);
    }
    document.addEventListener("pointerdown",outside,true);
    document.addEventListener("focusin",outside,true);
    return ()=>{
      document.removeEventListener("pointerdown",outside,true);
      document.removeEventListener("focusin",outside,true);
    };
  },[menu,modelView]);
  useLayoutEffect(()=>{
    if(chat.running||chat.configuring) setMenu(null);
  },[chat.running,chat.configuring]);
  function popupKeys(e:KeyboardEvent<HTMLDivElement>){
    if(e.key==="Escape"){
      e.preventDefault();e.stopPropagation();closeMenu(true);return;
    }
    if(e.key==="Tab" && menu!=="model"){
      // Reinsert keyboard traversal at the trigger, not the element before the textarea.
      closeMenu(true);return;
    }
    if(menu==="model" && modelView==="summary" || e.altKey || e.ctrlKey || e.metaKey) return;
    const selector=menu==="model"?"[role=listbox] button:not(:disabled)":"button:not(:disabled)";
    const choices=Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>(selector));
    if(!choices.length) return;
    const current=choices.indexOf(document.activeElement as HTMLButtonElement);
    let next:HTMLButtonElement|undefined;
    if(e.key==="ArrowDown") next=choices[(current+1)%choices.length];
    else if(e.key==="ArrowUp") next=choices[current<0?choices.length-1:(current-1+choices.length)%choices.length];
    else if(e.key==="Home") next=choices[0];
    else if(e.key==="End") next=choices.at(-1);
    else if(e.key.length===1 && e.key.trim()) {
      next=[...choices.slice(current+1),...choices.slice(0,current+1)].find(
        item=>item.textContent?.trimStart().toLocaleLowerCase().startsWith(e.key.toLocaleLowerCase())
      );
    }
    if(next){e.preventDefault();e.stopPropagation();next.focus({preventScroll:true});next.scrollIntoView({block:"nearest"});}
  }

  useEffect(()=>{
    if (!chat.voice.speaking) return;
    const onKey=(e:globalThis.KeyboardEvent)=>{
      if (e.code!=="Space" || e.altKey || e.ctrlKey || e.metaKey) return;
      const target=e.target as HTMLElement | null;
      if (target && (target.tagName==="TEXTAREA" || target.tagName==="INPUT" || target.isContentEditable)) return;
      e.preventDefault();
      chat.voice.stopSpeaking();
    };
    window.addEventListener("keydown",onKey);
    return ()=>window.removeEventListener("keydown",onKey);
  },[chat.voice.speaking,chat.voice.stopSpeaking]);

  const api=window.pywebview?.api, provider=chat.provider;
  const showCatalog=typeof api?.agent_chat_local_catalog==="function";
  const choice=chat.choice;
  const advisorAvailable=advisorProviders(chat.providers).length>0;
  const advisorDraft=chat.draft.trim().toLowerCase()==="/advisor";
  useEffect(()=>{
    if(!advisorDraft || !advisorAvailable) setAdvisorPickerOpen(false);
  },[advisorDraft,advisorAvailable]);
  useLayoutEffect(()=>{
    if(advisorPickerOpen && advisorDraft && advisorAvailable){
      advisorSetup.current?.querySelector<HTMLElement>("select:not(:disabled)")?.focus({preventScroll:true});
    }
  },[advisorPickerOpen,advisorDraft,advisorAvailable]);
  const slash=useChatSlashMenu({draft:chat.draft,skills:chat.skills,busy:chat.running,
      write:chat.setDraft,pickSkill:chat.chooseSkillCommand,
      builtins:advisorAvailable ? ["plan","goal","advisor"] : ["plan","goal"]});
  const effortLabels:Record<AgentEffort,string>={none:"Sem raciocínio",minimal:"Mínimo",low:"Baixo",medium:"Médio",high:"Alto",xhigh:"Extra High",ultra:"Ultra",persistent:"Persistente",max:"Máximo"};
  const formatSpeedBadge=(supportsFast?:boolean, multiplier?:string)=>
    multiplier ? (locale==="en" ? multiplier : multiplier.replace(".",",")).replace(/x$/i,"×")
      : supportsFast ? t("Fast") : undefined;
  const activeFastBadge=formatSpeedBadge(chat.supportsFast, chat.fastMultiplier);
  const modelValue=choice?.type==="listed" ? "model:"+choice.id : choice?.type??"";
  const modelName=choice?.type==="listed"
    ? chat.availableModels.find(row=>row.id===choice.id)?.label ?? choice.id
    : choice?.type==="manual" ? choice.id.trim() : choice?.type==="default" ? t("Padrão") : "";
  const modelCaption=modelName||t("Escolha um modelo");
  const effortSupported=chat.reasoningEfforts.length>0;
  const effortCaption=chat.reasoning?t(effortLabels[chat.reasoning]??chat.reasoning):"";
  const effortUnsupported=t("Este modelo não oferece ajuste de esforço.");
  const agentCaption=chat.agents.find(a=>a.id===chat.agentId)?.label||t("Agente");
  const modelOptions:MenuItem[]=provider?.available ? [
    ...(provider.supportsDefault?[{value:"default",label:t("Padrão"),detail:t("Seleção recomendada de modelos")}]:[]),
    ...chat.availableModels.map(item=>({
      value:"model:"+item.id,label:item.label,
      badge:formatSpeedBadge(item.supportsFast, item.fastMultiplier),
    })),
    ...(choice?.type==="manual"&&modelName?[{value:"manual",label:modelName}]:[]),
  ]:[];

  const agentOptions:MenuItem[]=[
    {value:"none",label:t("Sem agente local")},
    ...chat.agents.map(row=>({value:"local:"+row.id,label:row.label,detail:row.description})),
    {value:"settings",label:t("Gerenciar agentes e skills")},
  ];
  const accessLabels:Record<WorkspaceMode|"off",string>={
    off:t("Só conversar"),
    request:"Request View",
    automatic:t("Automático"),
    turbo:"Turbo",
    full_access:"Full Access",
  };
  const activeAccessMode:WorkspaceMode|"off"=chat.workspaceGrant?.mode??"off";
  const accessOptions:MenuItem[]=[
    {value:"off",label:t("Só conversar"),detail:t("Apenas conversa, sem alterar arquivos ou executar comandos.")},
    {value:"request",label:"Request View",detail:t("Pedir aprovação antes de cada ação ou comando."),disabled:!chat.workspaceAvailable},
    {value:"automatic",label:t("Automático"),detail:t("Leitura automática; alterações e comandos pedem revisão."),disabled:!chat.workspaceAvailable},
    {value:"turbo",label:"Turbo",detail:t("Leitura, criação e edição automáticas na pasta; comandos pedem revisão."),disabled:!chat.workspaceAvailable},
    {value:"full_access",label:"Full Access",detail:t("Acesso total no workspace e no PC, criando arquivos e rodando comandos automaticamente."),disabled:!chat.fullAccessAvailable},
  ];
  const addOptions:MenuItem[]=[
    ...(api?.agent_chat_attach_files?[{value:"attach",label:t("Anexar texto"),detail:t("Escolher arquivos de texto no computador.")}]:[]),
    {
      value:"workbench",
      label:chat.includeWorkbench?t("Remover Terminal e Problemas"):t("Incluir Terminal e Problemas"),
      detail:t("Permite que a IA leia a saída do terminal e os erros atuais."),
    },
    ...(showCatalog?[{value:"commands",label:t("Comandos"),detail:t("Ver os comandos disponíveis com /."),disabled:!!chat.draft.trim()}]:[]),
  ];
  const availableProviders=chat.providers.filter(row=>row.available);
  const menus={
    add:{label:t("Adicionar"),rows:addOptions,value:""},
    access:{label:t("Acesso do agente"),rows:accessOptions,value:activeAccessMode},
    model:{label:t("Modelo de chat"),rows:modelOptions,value:modelValue},
    agent:{label:t("Agente local"),rows:agentOptions,value:chat.agentId?"local:"+chat.agentId:"none"},
    voice:{label:t("Modo de voz"),rows:[] as MenuItem[],value:chat.voice.engine},
  };
  function selectMenu(value:string) {
    if(menu==="model"){
      if(value==="default") chat.chooseModel({type:"default"});
      else if(value.startsWith("model:")) chat.chooseModel({type:"listed",id:value.slice(6)});
      setModelView("summary");
      return;
    }
    if(menu==="access"){
      if(value==="off" || value===activeAccessMode){
        closeMenu(true);
        if(value==="off") void chat.setWorkspaceMode(null);
        return;
      }
      setPendingAccessMode(value as WorkspaceMode);
      return;
    }
    closeMenu(true);
    if(menu==="add"){
      if(value==="attach") void chat.addAttachments();
      if(value==="workbench") chat.toggleIncludeWorkbench();
      if(value==="commands"){chat.setDraft("/");input.current?.focus();}
    }else if(menu==="agent"){
      if(value==="settings") openSettings();
      else chat.chooseAgent(value==="none"?"":value.slice(6));
    }
  }

  const busy=chat.running||chat.configuring||chat.workspaceBusy;
  const steps=chat.reasoningEfforts;
  const activeStep=chat.reasoning?Math.max(0,steps.indexOf(chat.reasoning)):0;
  const effortFraction=steps.length>1?activeStep/(steps.length-1):1;
  const effortTheme=EFFORT_THEMES[chat.reasoning ?? "medium"] ?? EFFORT_THEMES.medium;
  const readyToSend=chat.canSend || chat.canRunCommand;
  if (!chat.exposed) return <div className="agent-chat-pane agent-chat-offline" data-agent-chat="true">
    <div className="agent-chat-empty">
      <Bot size={22} aria-hidden="true"/>
      <p className="agent-chat-empty-lead">{t("Rascunho local · sem conexão. Nenhum arquivo é enviado.")}</p>
    </div>
    <References references={references} remove={removeReference}/>
  </div>;
  const dropActive=osDragOver || externalDropActive;
  const handleDragOver=(event:DragEvent<HTMLElement>)=>{
    if (!hasFileTransfer(event.dataTransfer)) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect=busy ? "none" : "copy";
    if (!busy && !osDragOver) setOsDragOver(true);
  };
  const handleDragLeave=(event:DragEvent<HTMLElement>)=>{
    if (!osDragOver) return;
    const next=event.relatedTarget as Node | null;
    if (!next || !event.currentTarget.contains(next)) setOsDragOver(false);
  };
  const handleDrop=(event:DragEvent<HTMLElement>)=>{
    if (!hasFileTransfer(event.dataTransfer)) return;
    event.preventDefault();
    event.stopPropagation();
    setOsDragOver(false);
    if (!busy && event.dataTransfer.files.length) void chat.attachDroppedFiles(event.dataTransfer.files);
  };
  return <section className="agent-chat-pane" aria-label={t("Chat de agentes")} data-agent-chat="true"
    data-agent-chat-drop-zone="true" data-drop-active={dropActive || undefined}
    onDragEnter={handleDragOver} onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
    <div className="agent-chat-sessions-bar">
      <button type="button" className="agent-chat-sessions-toggle" aria-expanded={historyOpen}
        onClick={()=>{setHistoryOpen(open=>!open);void chat.refreshSessions();}}>
        <History size={13} aria-hidden="true"/>
        <bdi className="agent-chat-session-current">{chat.chatTitle || t("Novo chat")}</bdi>
        <span className="agent-chat-session-count">{chat.sessions.length}</span>
        {historyOpen ? <ChevronDown size={12} aria-hidden="true"/> : <ChevronRight size={12} aria-hidden="true"/>}
      </button>
      <button type="button" className="agent-chat-session-new" disabled={chat.running}
        title={t("Novo chat")} onClick={()=>{setHistoryOpen(false);chat.newChat();}}>
        <Plus size={13} aria-hidden="true"/>
        <span>{t("Novo chat")}</span>
      </button>
    </div>
    {historyOpen && <div className="agent-chat-sessions-drawer" role="region" aria-label={t("Chats salvos")}>
      {!chat.sessions.length ? <p className="agent-chat-muted">{t("Nenhum chat salvo ainda.")}</p> : (
        <ul className="agent-chat-sessions-list">
          {chat.sessions.map(item=><li key={item.id} className="agent-chat-session-row"
            data-session-active={item.id===chat.chatId || undefined}>
            <button type="button" className="agent-chat-session-open" disabled={chat.running}
              onClick={()=>{setHistoryOpen(false);void chat.openSession(item.id);}}>
              <bdi className="agent-chat-session-title">{item.title}</bdi>
              <span className="agent-chat-session-meta">
                {[item.workspaceName, `${item.turnCount} msg`, item.updatedAt?.slice(0,10)].filter(Boolean).join(" · ")}
              </span>
            </button>
            <button type="button" className="agent-chat-icon agent-chat-session-del"
              aria-label={t("Excluir chat {name}",{name:item.title})} title={t("Excluir chat")}
              onClick={()=>void chat.deleteSession(item.id)}>
              <Trash2 size={12} aria-hidden="true"/>
            </button>
          </li>)}
        </ul>
      )}
    </div>}
    <div ref={scroller} className="agent-chat-transcript" role="log" aria-label={t("Conversas do chat")} aria-live="off">
      {chat.goal && <section className="agent-chat-plan-review agent-chat-goal" aria-label={t("Missão do chat")}>
        <header className="agent-chat-plan-review-heading">
          <h3>{t("Missão do chat")}</h3>
          {chat.goalMission && <span>{chat.goalMission.steps.filter(step=>step.status==="done").length}/{chat.goalMission.steps.length}</span>}
        </header>
        <div className="agent-chat-plan-review-markdown">
          <p>{chat.goal}</p>
          {chat.goalMission ? <ol>{chat.goalMission.steps.map(step=><li key={step.id} data-step-status={step.status}>
            <strong>{step.status==="done" ? t("Concluída") : step.status==="running" ? t("Em andamento") : step.status==="blocked" ? t("Bloqueada") : t("Pendente")}:</strong> {step.text}
            {step.evidence && <small>{step.evidence}</small>}
          </li>)}</ol> : <p className="agent-chat-plan-review-note">{t("Defina as etapas com /goal steps etapa 1 | etapa 2.")}</p>}
        </div>
        {chat.goalMission && chat.goalMission.state!=="done" && <div className="agent-chat-plan-review-actions">
          {chat.goalMission.state==="running" ?
            <><button type="button" disabled={busy} onClick={()=>chat.pauseGoalMission()}>{t("Pausar")}</button>
             {chat.goalMission.steps.some(step=>step.status==="running" && !!step.evidence) ?
               <button type="button" disabled={busy} onClick={()=>{if(chat.completeGoalMissionStep()) void chat.runNextGoalStep();}}>{t("Validar e continuar")}</button> :
               <button type="button" disabled={busy||chat.goalMission.steps.some(step=>step.status==="running")} onClick={()=>void chat.runNextGoalStep()}>{t("Planejar próxima etapa")}</button>}
            </> :
            <button type="button" disabled={busy} onClick={()=>{if(chat.resumeGoalMission()) void chat.runNextGoalStep();}}>{t("Retomar missão")}</button>}
        </div>}
      </section>}
      {!chat.turns.length && !chat.goal && <div className="agent-chat-empty">
        <Bot size={22} aria-hidden="true"/>
        <p className="agent-chat-empty-lead">{t(provider?.available?"Comece uma conversa.":chat.providerStatus==="loading"?"Carregando provedores…":"Nenhum provedor encontrado")}</p>
        {provider?.available && (
          <div className="agent-chat-starter-chips">
            {[
              { label: t("Explicar o projeto"), prompt: t("Explique a arquitetura principal deste projeto.") },
              { label: t("Revisar problemas"), prompt: t("Verifique os erros ou avisos ativos no código e sugira correções.") },
              { label: t("Sugerir melhorias"), prompt: t("Quais refatorações rápidas melhorariam clareza e desempenho?") },
            ].map((chip) => (
              <button
                key={chip.label}
                type="button"
                className="agent-chat-starter-chip"
                onClick={() => {
                  chat.setDraft(chip.prompt);
                  input.current?.focus();
                }}
              >
                {chip.label}
              </button>
            ))}
          </div>
        )}
        {!provider?.available && chat.providerStatus!=="loading" &&
          <button type="button" className="agent-chat-connect-btn" onClick={openSettings}>{t("Conectar provedor")}</button>}
      </div>}
      {chat.turns.map(turn=><TranscriptTurn key={turn.id} turn={turn} running={chat.running} nowMs={nowMs} toggle={()=>chat.toggleContext(turn.id)}
          deciding={chat.workspaceDeciding}
          speaking={chat.voice.speaking}
          onSpeak={text=>void chat.voice.speakText(text)}
          stopSpeaking={chat.voice.stopSpeaking}
          onCopy={chat.copyChatText}
          onFork={id=>void chat.forkFromTurn(id)}
          onUndo={id=>{
            const preview=chat.getUndoPreview(id);
            if (!preview) return;
            setUndoError("");
            setPendingUndo(preview);
          }}
          onFeedback={chat.setTurnFeedback}
          resumePlan={chat.canResumePlan(turn)?()=>void chat.resumePlan(turn):undefined}
          planReview={turn.flow==="plan"
            ? <ChatPlanReview markdown={turn.response} status={turn.status} decision={turn.planDecision}
                restored={"planRestored" in turn && turn.planRestored===true}
                busy={chat.running||chat.starting||chat.workspaceBusy} canReview={chat.canApprovePlan(turn)}
                blockedReason={!chat.workspaceGrant
                  ? t("Escolha um modo de acesso para executar o plano.")
                  : t("Use a mesma pasta, conexão e modo de acesso deste plano ou gere um novo.")}
                onApprove={()=>chat.approvePlan(turn)} onReject={()=>chat.rejectPlan(turn)}/> : undefined}
          decide={chat.workspaceGrant?.token&&chat.workspaceGrant.token===turn.workspaceGrantToken
            ? (pending,allow)=>void chat.decideWorkspace(turn.id,pending,allow,hasDirty()) : undefined}
          compareChange={openCompareFile}
          openChange={(id,relPath)=>void chat.workspaceFile(id,relPath).then(entry=>{if(entry)openWorkspaceFile(entry);})}/>)}
    </div>
    <form className="agent-chat-compose" onSubmit={event=>{event.preventDefault();if(readyToSend)void chat.send();else if(chat.canQueue)chat.queueMessage();}}>
      {chat.notice && <p role="status" className="agent-chat-notice">{chat.notice}</p>}
      {chat.streamError && <div className="agent-chat-error" role="status">{chat.streamError}
        <button type="button" onClick={chat.retryStream}>{t("Retomar leitura")}</button>
      </div>}
      {chat.modelError && <p role="status" className="agent-chat-error">{chat.modelError}</p>}
      {advisorDraft && advisorAvailable && (
        advisorPickerOpen ? <div className="agent-chat-advisor-setup" ref={advisorSetup}>
          <ChatAdvisorPicker providers={chat.providers} busy={busy}
            onInsert={draft=>{
              chat.setDraft(draft); setAdvisorPickerOpen(false);
              input.current?.focus({preventScroll:true});
            }}
            onClose={()=>{setAdvisorPickerOpen(false);input.current?.focus({preventScroll:true});}}/>
        </div> : <div className="agent-chat-context-chip">
          <button type="button" disabled={busy} onClick={()=>setAdvisorPickerOpen(true)}>
            {t("Montar consultas")}
          </button>
        </div>
      )}
      <References references={references} remove={removeReference}/>
      {chat.includeWorkbench && <div className="agent-chat-context-chip">
        <button type="button" onClick={chat.toggleIncludeWorkbench}>
          <Terminal size={12} aria-hidden="true"/> {t("Terminal e Problemas")} · {t("incluído")} <X size={12} aria-hidden="true"/>
        </button>
      </div>}
      {!!chat.selectedSkills.length && <div className="agent-chat-context-chip">
        <button type="button" onClick={openSettings}>{t("Skills locais")} · {chat.selectedSkills.length}</button>
      </div>}
      {!!chat.queuedMessages.length && (
        <section className="agent-chat-queue-box" aria-label={t("Mensagens na fila")}>
          <button type="button" className="agent-chat-queue-head" aria-expanded={queueOpen}
            onClick={()=>setQueueOpen(v=>!v)}>
            <span className="agent-chat-queue-head-left">
              <strong>{t("Mensagens na fila")}</strong>
              <span className="agent-chat-queue-count">{chat.queuedMessages.length}</span>
              <span className="agent-chat-queue-hint">{t("Enviada após o agente concluir")}</span>
            </span>
            {queueOpen ? <ChevronDown size={13} aria-hidden="true"/> : <ChevronRight size={13} aria-hidden="true"/>}
          </button>
          {queueOpen && (
            <ul className="agent-chat-queue-list">
              {chat.queuedMessages.map(item=>(
                <li key={item.id} className="agent-chat-queue-item">
                  <div className="agent-chat-queue-preview">
                    {!!item.attachments.length && (
                      <span className="agent-chat-queue-thumbs" title={item.attachments.map(a=>a.name).join(", ")}>
                        {item.attachments.slice(0,2).map(att=>(
                          <span key={att.id} className="agent-chat-queue-thumb">
                            <FileGlyph name={att.name} kind="file" size={11}/>
                          </span>
                        ))}
                        {item.attachments.length>2 && <span className="agent-chat-queue-thumb-more">+{item.attachments.length-2}</span>}
                      </span>
                    )}
                    <span className="agent-chat-queue-text" dir="auto">{item.displayPrompt || item.prompt}</span>
                  </div>
                  <div className="agent-chat-queue-actions">
                    <button type="button" className="agent-chat-icon" disabled={chat.cancelling}
                      title={t("Enviar agora")} aria-label={t("Enviar agora")}
                      onClick={()=>void chat.sendQueuedNow(item.id)}>
                      <ArrowRight size={13} aria-hidden="true"/>
                    </button>
                    <button type="button" className="agent-chat-icon"
                      title={t("Editar na caixa de texto")} aria-label={t("Editar na caixa de texto")}
                      onClick={()=>{ chat.editQueuedMessage(item.id); input.current?.focus(); }}>
                      <Pencil size={12} aria-hidden="true"/>
                    </button>
                    <button type="button" className="agent-chat-icon"
                      title={t("Remover da fila")} aria-label={t("Remover da fila")}
                      onClick={()=>chat.removeQueuedMessage(item.id)}>
                      <Trash2 size={12} aria-hidden="true"/>
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      <div className="agent-chat-composer-box" data-drop-active={dropActive || undefined}>
        {dropActive && (
          <div className="agent-chat-drop-banner" role="status">
            <Paperclip size={13} aria-hidden="true"/>
            <span>{t("Solte para anexar ao chat")}</span>
          </div>
        )}
        {!!chat.attachments.length && <ul className="agent-chat-attachments" aria-label={t("Arquivos anexados")}>
          {chat.attachments.map(file=><li key={file.id}>
            <FileGlyph name={file.name} kind="file" size={12}/>
            <bdi>{file.name}</bdi>
            <span className="agent-chat-attachment-size">{file.size>=1024 ? `${(file.size/1024).toFixed(1)} KB` : `${file.size} B`}</span>
            <button type="button" className="agent-chat-icon" disabled={chat.running||chat.configuring}
              aria-label={t("Retirar {name}",{name:file.name})} onClick={()=>void chat.removeAttachment(file.id)}><X size={13}/></button>
          </li>)}
        </ul>}
        {!menu && slash.menu}
        {(chat.voice.live || chat.voice.recording || chat.voice.transcribing || chat.voice.speaking || chat.voice.ptVoiceInstalling) && (
          <div
            className="agent-chat-voice-bar"
            data-voice-state={
              chat.voice.transcribing ? "thinking"
                : chat.voice.speaking ? "speaking"
                : chat.voice.speakingDetected ? "capturing"
                : chat.voice.live ? "listening"
                : "recording"
            }
            role="status"
          >
            <div className="agent-chat-voice-bar-main">
              <div className="agent-chat-voice-bar-meta">
                <span
                  className="agent-chat-voice-orb"
                  style={{transform:`scale(${(1 + (chat.voice.speaking ? 0.24 : Math.min(0.45, chat.voice.level * 0.5))).toFixed(2)})`}}
                  aria-hidden="true"
                />
                {chat.voice.ptVoiceInstalling && !chat.voice.recording ? (
                  <>
                    <Loader2 size={12} className="agent-chat-spin" aria-hidden="true"/>
                    <span>{t("Baixando voz PT-BR natural…")}</span>
                  </>
                ) : chat.voice.transcribing ? (
                  <>
                    <Loader2 size={12} className="agent-chat-spin" aria-hidden="true"/>
                    <span>{t("Pensando…")} ({chat.voice.engine==="codex" ? "Codex" : "Antigravity"})</span>
                  </>
                ) : chat.voice.speaking ? (
                  <>
                    <Volume2 size={12} aria-hidden="true"/>
                    <span>{t("Falando…")}{chat.voice.live ? ` · ${t("Espaço para interromper")}` : ""}</span>
                  </>
                ) : chat.voice.live ? (
                  <>
                    <Mic size={12} aria-hidden="true"/>
                    <span>
                      {chat.voice.speakingDetected
                        ? `${t("Fala detectada…")} ${Math.floor(chat.voice.durationMs/1000)}s`
                        : chat.running
                          ? `${t("Voice Mode ativo")} · ${t("Agente trabalhando (pode falar)")}`
                          : `${t("Ouvindo você…")} (${chat.voice.engine==="codex" ? "Codex" : "Antigravity"})`}
                    </span>
                    <span className="agent-chat-voice-eq" aria-hidden="true">
                      {[0.45,0.8,1,0.72,0.5].map((w,idx)=>(
                        <span key={idx} style={{blockSize:`${Math.max(20,Math.round(Math.min(1,chat.voice.level*w*1.4)*100))}%`}}/>
                      ))}
                    </span>
                  </>
                ) : (
                  <>
                    <Mic size={12} aria-hidden="true"/>
                    <span>{t("Ouvindo…")} ({chat.voice.engine==="codex" ? "Codex" : "Antigravity"}) · {Math.floor(chat.voice.durationMs/1000)}s</span>
                    <span className="agent-chat-voice-meter" aria-hidden="true">
                      <span style={{inlineSize:`${Math.max(8,Math.round(chat.voice.level*100))}%`}}/>
                    </span>
                  </>
                )}
              </div>
              <div className="agent-chat-voice-bar-actions">
                {chat.voice.live && chat.voice.speakingDetected && !chat.voice.transcribing && (
                  <button type="button" onClick={()=>chat.flushVoice()}>{t("Enviar agora")}</button>
                )}
                {chat.voice.recording && !chat.voice.live && (
                  <button type="button" onClick={()=>void chat.toggleVoice()}>{t("Parar e enviar voz")}</button>
                )}
                {chat.voice.speaking && (
                  <button type="button" onClick={chat.voice.stopSpeaking}>{t("Interromper")}</button>
                )}
                {(chat.voice.live || chat.voice.recording) && (
                  <button type="button" className="agent-chat-voice-end" onClick={()=>void chat.voice.cancel()}>
                    {t(chat.voice.live ? "Encerrar" : "Cancelar")}
                  </button>
                )}
              </div>
            </div>
            {(chat.voice.lastHeard || chat.voice.lastReply || (chat.voice.ptVoiceInstalling && chat.voice.live)) && (
              <div className="agent-chat-voice-subtitles">
                {chat.voice.ptVoiceInstalling && <span className="agent-chat-voice-pill">{t("Preparando voz PT-BR natural…")}</span>}
                {chat.voice.lastHeard && <span className="agent-chat-voice-line"><b>{t("Você")}:</b> {chat.voice.lastHeard}</span>}
                {chat.voice.lastReply && <span className="agent-chat-voice-line"><b>{t("Voz")}:</b> {chat.voice.lastReply}</span>}
              </div>
            )}
          </div>
        )}

        <textarea {...slash.props} ref={input} aria-label={t("Mensagem do chat")} value={chat.draft} maxLength={AGENT_TEXT_LIMIT}
          rows={3} spellCheck={false} placeholder={t(chat.running ? "Escreva para colocar na fila…" : "Escreva uma mensagem…")} onChange={e=>chat.setDraft(e.target.value)}
          onKeyDown={e=>{
            if (slash.onKey(e)) return;
            if (e.key==="Enter" && !e.shiftKey && !e.altKey && !e.nativeEvent.isComposing && e.nativeEvent.keyCode!==229) {
              e.preventDefault();e.stopPropagation();
              if(readyToSend) void chat.send();
              else if(chat.canQueue) chat.queueMessage();
            }
          }}/>
        <div className="agent-chat-compose-actions">
          <div className="agent-chat-toolstrip-left">
            {addOptions.length>0 && <button {...triggerProps("add",t("Adicionar"),"menu")}
              className="agent-chat-add agent-chat-icon" disabled={busy}><Plus size={16} aria-hidden="true"/></button>}
            <button type="button" className="agent-chat-control agent-chat-plan-toggle" disabled={busy}
              aria-label="Build / Plan" aria-pressed={chat.planEnabled}
              data-workflow-mode={chat.planEnabled?"plan":"build"}
              title={chat.planEnabled?"Plan → Build":"Build → Plan"}
              onClick={()=>chat.setPlanEnabled(!chat.planEnabled)}>
              <Repeat2 size={13} aria-hidden="true"/><span>{chat.planEnabled?"Plan":"Build"}</span>
            </button>
            <button {...triggerProps("access",t("Acesso do agente"),"listbox")} className="agent-chat-control agent-chat-access" disabled={busy} data-workspace-mode={activeAccessMode}>
              <ShieldCheck size={14} aria-hidden="true"/><span className="agent-chat-control-label">{accessLabels[activeAccessMode]}</span>
              <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
            </button>
          </div>
          <div className="agent-chat-choices" data-agent-chat-recipient={provider?.id}>
            <div className="agent-chat-model-chip">
              <button {...triggerProps("model",t("Modelo de chat"),"dialog")} className="wb-picker agent-chat-picker agent-chat-model"
                disabled={busy} data-selected-value={modelValue} title={[
                  modelCaption,effortSupported?effortCaption:"",chat.fastEnabled&&activeFastBadge?t("Fast {rate} ativado",{rate:activeFastBadge}):"",
                ].filter(Boolean).join(" · ")}>
                <Zap size={14} aria-hidden="true"/><span className="wb-picker-label">{modelCaption}</span>
                {effortSupported&&<span className="agent-chat-model-effort">{effortCaption}</span>}
                {chat.fastEnabled&&activeFastBadge&&<span className="agent-chat-model-fast-active">{activeFastBadge}</span>}
                <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
              </button>
            </div>

            {showCatalog && <button {...triggerProps("agent",t("Agente local"),"listbox")} className="wb-picker agent-chat-picker agent-chat-agent"
              disabled={busy} data-selected-value={chat.agentId?"local:"+chat.agentId:"none"} title={agentCaption}>
              <Bot size={14} aria-hidden="true"/><span className="wb-picker-label">{agentCaption}</span>
              <ChevronDown className="wb-picker-chevron" size={12} aria-hidden="true"/>
            </button>}
          </div>
          <div className="agent-chat-voice-wrap" data-live={chat.voice.live || undefined}>
            <button type="button" className="agent-chat-mic agent-chat-voice-start-btn"
              data-recording={chat.voice.recording || undefined}
              data-live={chat.voice.live || undefined}
              disabled={!chat.voice.supported || chat.configuring || (chat.voice.mode==="dictation" && (busy || chat.voice.transcribing))}
              aria-label={t(
                chat.voice.live ? "Encerrar Voice Mode"
                  : chat.voice.mode==="dictation"
                    ? (chat.voice.recording ? "Parar e enviar voz" : "Iniciar gravação por voz")
                    : "Start Voice Mode"
              )}
              title={t(
                chat.voice.live ? "Encerrar Voice Mode"
                  : chat.voice.mode==="dictation"
                    ? (chat.voice.recording ? "Parar e enviar voz" : "Iniciar gravação por voz")
                    : "Start Voice Mode"
              )}
              onClick={()=>void chat.toggleVoice()}>
              {chat.voice.transcribing && !chat.voice.live ? <Loader2 size={14} className="agent-chat-spin" aria-hidden="true"/>
                : chat.voice.recording && !chat.voice.live ? <Square size={12} aria-hidden="true"/>
                : <Mic size={14} aria-hidden="true"/>}
              {chat.voice.live && (
                <span className="agent-chat-voice-start-label">{t("Live")}</span>
              )}
            </button>
            {chat.voice.supported && (
              <button {...triggerProps("voice",t("Configurar voz"),"dialog")}
                className="agent-chat-voice-mode-tag"
                disabled={chat.configuring || (chat.voice.mode==="dictation" && (busy || chat.voice.recording || chat.voice.transcribing))}>
                <span>{chat.voice.engine==="codex" ? "Codex" : "AG"}</span>
                <ChevronDown size={11} aria-hidden="true"/>
              </button>
            )}
          </div>
          {chat.active ? <>
            {chat.canQueue && (
              <button type="button" className="agent-chat-accent agent-chat-icon agent-chat-queue-send"
                title={t("Adicionar à fila")} aria-label={t("Adicionar à fila")} onClick={chat.queueMessage}>
                <ArrowUp size={15} aria-hidden="true"/>
              </button>
            )}
            <button type="button" className="agent-chat-accent agent-chat-icon agent-chat-send" disabled={chat.cancelling}
              title={t("Interromper resposta")} aria-label={t("Interromper resposta")} onClick={()=>void chat.cancel()}>
              <Square size={13} aria-hidden="true"/>
            </button>
          </> : <button type="submit" className="agent-chat-accent agent-chat-icon agent-chat-send" disabled={!readyToSend}
            title={t("Enviar mensagem")} aria-label={t("Enviar mensagem")}><ArrowUp size={16} aria-hidden="true"/></button>}
        </div>
        {menu && <div id={popupId} ref={popup} data-composer-menu={menu} data-model-view={menu==="model"?modelView:undefined}
          className="agent-chat-popover" tabIndex={-1}
          role={menu==="model"?"dialog":menu==="add"?"menu":"listbox"} aria-label={menus[menu].label}
          aria-describedby={menu==="access"?popupId+"-access-note":undefined} onKeyDown={popupKeys}>
          {menu==="voice" ? <div className="agent-chat-voice-menu">
            <div className="agent-chat-voice-section">
              <span className="agent-chat-voice-section-title">{t("Motor de voz")}</span>
              <div className="agent-chat-voice-cards">
                <button type="button" className="agent-chat-voice-card"
                  aria-pressed={chat.voice.engine==="antigravity"}
                  onClick={()=>void chat.voice.setSettings({engine:"antigravity"})}>
                  <strong>Antigravity</strong>
                  <small>{chat.voice.engines.antigravity ? t("Áudio nativo da conta Google") : t("Requer conexão")}</small>
                </button>
                <button type="button" className="agent-chat-voice-card"
                  aria-pressed={chat.voice.engine==="codex"}
                  onClick={()=>void chat.voice.setSettings({engine:"codex"})}>
                  <strong>Codex</strong>
                  <small>{!chat.voice.engines.codex ? t("Requer conexão") : chat.voice.realtimeCodexAvailable ? t("Realtime ativo com chave") : t("Ditado + resposta do Codex")}</small>
                </button>
              </div>
            </div>
            <div className="agent-chat-voice-section">
              <span className="agent-chat-voice-section-title">{t("Ação do microfone")}</span>
              <div className="agent-chat-voice-cards">
                <button type="button" className="agent-chat-voice-card"
                  aria-pressed={chat.voice.mode==="conversation"}
                  onClick={()=>void chat.voice.setSettings({mode:"conversation"})}>
                  <strong>{t("Voice Mode ao vivo")}</strong>
                  <small>{t("Mãos livres contínuo com envio automático")}</small>
                </button>
                <button type="button" className="agent-chat-voice-card"
                  aria-pressed={chat.voice.mode==="dictation"}
                  onClick={()=>void chat.voice.setSettings({mode:"dictation"})}>
                  <strong>{t("Ditado para texto")}</strong>
                  <small>{t("Transcrever para a caixa de texto")}</small>
                </button>
              </div>
            </div>
            <button type="button" className="agent-chat-voice-toggle"
              aria-pressed={chat.voice.speakReplies}
              onClick={()=>void chat.voice.setSettings({speak:!chat.voice.speakReplies})}>
              <span>{t("Ler respostas em voz alta")}</span>
              {chat.voice.speakReplies && <Check size={14} aria-hidden="true"/>}
            </button>
            <button type="button" className="agent-chat-voice-toggle"
              aria-pressed={chat.voice.bargeIn}
              onClick={()=>void chat.voice.setSettings({bargeIn:!chat.voice.bargeIn})}>
              <span>{t("Interromper falando (recomendado com fone)")}</span>
              {chat.voice.bargeIn && <Check size={14} aria-hidden="true"/>}
            </button>
            {locale.toLowerCase().startsWith("pt") && (
              <div className="agent-chat-voice-pack">
                {chat.voice.ptVoiceAvailable ? (
                  <span className="agent-chat-voice-pack-ok">
                    <Check size={13} aria-hidden="true"/> {t("Voz natural PT-BR ativa")}
                  </span>
                ) : (
                  <button type="button" className="agent-chat-voice-toggle"
                    disabled={chat.voice.ptVoiceInstalling}
                    onClick={()=>void chat.voice.installPtVoice()}>
                    <span>{t(chat.voice.ptVoiceInstalling ? "Baixando voz PT-BR natural…" : "Instalar voz PT-BR natural (~82 MB)")}</span>
                    {chat.voice.ptVoiceInstalling && <Loader2 size={13} className="agent-chat-spin" aria-hidden="true"/>}
                  </button>
                )}
                {chat.voice.ptVoiceError && <small className="agent-chat-muted">{chat.voice.ptVoiceError}</small>}
              </div>
            )}
          </div> : menu==="model"?<div className="agent-chat-model-view" key={modelView}
            data-effort={chat.reasoning || undefined}
            style={modelView==="summary" ? {
              "--effort-color": effortTheme.primary,
              "--effort-color-2": effortTheme.secondary,
              "--effort-glow": effortTheme.glow,
              "--agent-chat-effort-progress": (effortFraction * 100) + "%",
              "--agent-chat-effort-duration": Math.max(1.8, 12.5 - 10.7 * effortFraction).toFixed(2) + "s",
            } as CSSProperties : undefined}>
            {modelView==="summary"?<>
              <EffortUniverseCanvas theme={effortTheme} fraction={effortFraction}/>
              <div className="agent-chat-effort-heading" data-effort-supported={effortSupported}>
                {chat.supportsFast && activeFastBadge ? (
                  <button type="button" className="agent-chat-fast-toggle agent-chat-fast-bolt" disabled={busy}
                    aria-label={t("Fast {rate}",{rate:activeFastBadge})} aria-pressed={chat.fastEnabled} data-fast-enabled={chat.fastEnabled}
                    title={t("Fast {rate}: a velocidade real pode variar e o modo pode consumir mais do plano.",{rate:activeFastBadge})}
                    onClick={chat.toggleFast}>
                    <Zap size={16} aria-hidden="true"/>
                  </button>
                ) : (
                  <span className="agent-chat-effort-bolt-slot" aria-hidden="true">
                    <Zap className="agent-chat-effort-bolt" size={16}/>
                  </span>
                )}
                <div className="agent-chat-effort-header-copy">
                  <output className="agent-chat-effort-value">{effortSupported?effortCaption:t("Esforço indisponível")}</output>
                  <button type="button" className="agent-chat-model-disclosure agent-chat-effort-back" data-model-disclosure
                    aria-label={t("Selecionar modelo")} aria-haspopup="listbox" title={modelCaption}
                    onClick={()=>setModelView("list")}>
                    <span>{modelCaption}</span><ChevronRight size={13} aria-hidden="true"/>
                  </button>
                </div>
                <button type="button" className="agent-chat-effort-reset" aria-label={t("Restaurar padrão")}
                  title={t("Restaurar padrão")} disabled={!effortSupported || chat.reasoning===chat.defaultEffort}
                  onClick={()=>{
                    chat.chooseReasoning(undefined);
                    popup.current?.querySelector<HTMLInputElement>("input[type=range]")?.focus({preventScroll:true});
                  }}><RotateCcw size={14} aria-hidden="true"/></button>
              </div>
              {effortSupported?<div className="agent-chat-effort-scale" data-agent-chat-effort-step={activeStep}>
                <span className="agent-chat-effort-particles" aria-hidden="true"/>
                {steps.length > 1 && (
                  <span className="agent-chat-effort-ticks" aria-hidden="true">
                    {steps.map((stepKey, idx) => (
                      <span key={stepKey} className="agent-chat-effort-tick"
                        data-active={idx <= activeStep ? "true" : undefined}
                        style={{ "--tick-pos": `${(idx / (steps.length - 1)) * 100}%` } as CSSProperties}/>
                    ))}
                  </span>
                )}
                <input className="agent-chat-effort-range" type="range" min={0} max={Math.max(0,steps.length-1)} step={1} value={activeStep}
                  disabled={steps.length<=1}
                  aria-label={t("Esforço de raciocínio")} aria-valuetext={effortCaption}
                  onChange={event=>chat.chooseReasoning(steps[event.currentTarget.valueAsNumber])}/>
              </div>:<p className="agent-chat-effort-unavailable">{effortUnsupported}</p>}
              {provider?.available && (
                <ChatUsageTrigger
                  providerId={provider.id}
                  modelId={chat.model}
                  modelLabel={modelName}
                  usage={chat.usage}
                  loading={chat.usageStatus==="loading"}
                  onRefresh={()=>void chat.refreshUsage(true)}
                />
              )}
            </>:<>
              <button type="button" className="agent-chat-model-list-back" aria-label={t("Voltar ao modelo")}
                onClick={()=>setModelView("summary")}><ChevronLeft size={14} aria-hidden="true"/><span>{t("Selecionar modelo")}</span></button>
              {!!availableProviders.length && <div className="agent-chat-provider-tabs" role="group" aria-label={t("Provedor de chat")}>
                {availableProviders.map(row=><button key={row.id} type="button"
                  className="agent-chat-provider-tab" aria-pressed={row.id===provider?.id}
                  onClick={()=>{
                    chat.chooseProvider(row.id);
                    setModelView("list");
                  }}>{row.label}</button>)}
              </div>}
              <div role="listbox" className="agent-chat-model-list" aria-label={t("Modelo de chat")}>
                {!modelOptions.length&&<p className="agent-chat-menu-caption">
                  {t(chat.modelStatus==="loading"?"Carregando modelos.":"Nenhum modelo disponível.")}
                </p>}
                {!modelOptions.length && provider?.custom && api?.agent_chat_models && chat.modelStatus!=="loading" &&
                  <button type="button" className="agent-chat-menu-item agent-chat-menu-row"
                    onClick={()=>void chat.refreshModels()}>
                    <span className="agent-chat-menu-copy"><strong>{t("Consultar modelos no provedor")}</strong></span>
                  </button>}
                {modelOptions.map(row=><button key={row.value} type="button" className="agent-chat-menu-item agent-chat-menu-row"
                  role="option" tabIndex={-1} aria-selected={modelValue===row.value} onClick={()=>selectMenu(row.value)}>
                  <span className="agent-chat-menu-copy"><strong>{row.label}</strong>{row.detail&&<small>{row.detail}</small>}</span>
                  {row.badge&&<span className="agent-chat-model-fast-badge">{row.badge}</span>}
                  {modelValue===row.value&&<Check size={14} aria-hidden="true"/>}
                </button>)}
              </div>
            </>}
          </div>:menu==="access"&&pendingAccessMode ? (() => {
            const option=accessOptions.find(opt=>opt.value===pendingAccessMode);
            return <div className="agent-chat-access-confirm" role="region" aria-label={t("Confirmar permissão")}>
              <strong>{t("Ativar {mode}?",{mode:option?.label??pendingAccessMode})}</strong>
              {option?.detail && <p>{option.detail}</p>}
              <div className="agent-chat-access-confirm-actions">
                <button type="button" onClick={()=>setPendingAccessMode(null)}>{t("Cancelar")}</button>
                <button type="button" className="agent-chat-accent" onClick={()=>{
                  const chosen=pendingAccessMode;
                  closeMenu(true);
                  void chat.setWorkspaceMode(chosen,true);
                }}>{t("Aceitar e ativar")}</button>
              </div>
            </div>;
          })() : <>

            {menus[menu].rows.map((row,i)=>{
              const checked=menus[menu].value===row.value;
              const RowIcon=menu==="access"?(row.value==="off"?MessageSquare:row.value==="request"?Eye:row.value==="automatic"?ShieldCheck:row.value==="full_access"?ShieldAlert:Zap):
                menu==="add"?(row.value==="attach"?Paperclip:Command):null;
              return <Fragment key={row.value}>
                {i===0 &&
                  <div aria-hidden="true" className="agent-chat-menu-caption agent-chat-menu-section">{menu==="access"?t("Modos de acesso"):menus[menu].label}</div>}
                <button type="button" className="agent-chat-menu-item agent-chat-menu-row"
                  role={menu==="add"?"menuitem":"option"} tabIndex={-1} aria-selected={menu==="add"?undefined:checked}
                  disabled={row.disabled} aria-disabled={row.disabled||undefined} onClick={()=>selectMenu(row.value)}>
                  {RowIcon&&<RowIcon size={15} aria-hidden="true"/>}
                  <span className="agent-chat-menu-copy"><strong>{row.label}</strong>{row.detail&&<small>{row.detail}</small>}</span>
                  {checked&&<Check size={14} aria-hidden="true"/>}
                </button>
              </Fragment>;
            })}
            {menu==="access"&&<p id={popupId+"-access-note"} className="agent-chat-menu-caption agent-chat-access-note">
              {chat.workspaceGrant ? chat.workspaceGrant.root : chat.fullAccessAvailable ? t("Abra uma pasta para os modos do workspace ou escolha Full Access para o PC.") : t("Conecte um provedor compatível para liberar o acesso.")}
            </p>}
          </>}
        </div>}
      </div>
      {chat.starting && <span className="agent-chat-sr-only" role="status">{t("Iniciando conversa…")}</span>}
    </form>
    {pendingUndo && (
      <UndoConfirmDialog
        preview={pendingUndo}
        busy={undoBusy}
        error={undoError}
        onCancel={() => { if (!undoBusy) { setPendingUndo(null); setUndoError(""); } }}
        onConfirm={() => {
          if (undoBusy) return;
          setUndoBusy(true);
          setUndoError("");
          void chat.undoTurn(pendingUndo.turnId).then(ok => {
            setUndoBusy(false);
            setPendingUndo(null);
            if (ok) window.requestAnimationFrame(() => input.current?.focus());
          }).catch(err => {
            setUndoBusy(false);
            setUndoError(err instanceof Error ? err.message : String(err));
          });
        }}
      />
    )}
  </section>;
}

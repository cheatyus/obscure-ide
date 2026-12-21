import { useEffect, useId, useRef, useState } from "react";
import { ChevronRight, Gauge, RefreshCw } from "lucide-react";
import {
  bridge,
  result,
  type AgentProviderUsage,
  type AgentUsageGroup,
  type AgentUsageWindow,
} from "../bridge";
import { useI18n } from "../i18n";

function formatResetEta(iso?: string | null, t?: (s: string, p?: Record<string, string>) => string): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return "";
  const diffMin = Math.max(0, Math.round((ms - Date.now()) / 60_000));
  if (diffMin < 1) return t ? t("agora") : "now";
  if (diffMin < 60) return `${diffMin}m`;
  const hrs = Math.floor(diffMin / 60);
  const mins = diffMin % 60;
  if (hrs < 24) return mins > 0 ? `${hrs}h ${mins}m` : `${hrs}h`;
  const days = Math.floor(hrs / 24);
  const remH = hrs % 24;
  return remH > 0 ? `${days}d ${remH}h` : `${days}d`;
}

function windowLongLabel(win: AgentUsageWindow, t: (s: string) => string): string {
  if (win.window === "5h") return t("Limite de 5h");
  if (win.window === "weekly") return t("Limite semanal");
  return win.label || win.window;
}

function remainingTone(remainingPercent: number): "ok" | "warn" | "high" {
  if (remainingPercent <= 10) return "high";
  if (remainingPercent <= 30) return "warn";
  return "ok";
}

function pickGroupForModel(
  usage: AgentProviderUsage,
  modelId?: string | null,
  modelLabel?: string | null,
): AgentUsageGroup | null {
  const groups = usage.groups || [];
  if (!groups.length) return null;
  const candidates = [modelLabel, modelId].filter((v): v is string => Boolean(v?.trim())).map((v) => v.trim().toLowerCase());
  for (const cand of candidates) {
    const exact = groups.find((g) => g.models?.some((m) => m.toLowerCase() === cand));
    if (exact) return exact;
    if (cand.includes("claude") || cand.includes("gpt") || cand.includes("sonnet") || cand.includes("opus")) {
      const third = groups.find((g) => /claude|gpt|3p/i.test(g.name));
      if (third) return third;
    }
    if (cand.includes("gemini") || cand.includes("orchestrator")) {
      const gem = groups.find((g) => /gemini/i.test(g.name));
      if (gem) return gem;
    }
  }
  return groups[0];
}

function RingMeter({ percent }: { percent: number }) {
  const clamped = Math.max(0, Math.min(100, percent));
  const r = 6.5;
  const c = 2 * Math.PI * r;
  const dash = (clamped / 100) * c;
  return (
    <svg
      className="agent-chat-usage-ring"
      viewBox="0 0 18 18"
      width={16}
      height={16}
      aria-hidden="true"
      data-quota-tone={remainingTone(clamped)}
    >
      <circle className="agent-chat-usage-ring-track" cx={9} cy={9} r={r} />
      <circle
        className="agent-chat-usage-ring-fill"
        cx={9}
        cy={9}
        r={r}
        strokeDasharray={`${dash} ${c}`}
        transform="rotate(-90 9 9)"
      />
    </svg>
  );
}

function HatchedQuotaBar({
  percent,
  tone,
}: {
  percent: number;
  tone: "ok" | "warn" | "high";
}) {
  const uid = useId().replace(/:/g, "");
  const gradId = `qgrad-${uid}`;
  const hatchId = `qhatch-${uid}`;
  const trackHatchId = `qthatch-${uid}`;
  const clamped = Math.max(0, Math.min(100, percent));

  const stops =
    tone === "high"
      ? ["#ef4444", "#fb7185"]
      : tone === "warn"
        ? ["#f59e0b", "#fbbf24"]
        : ["var(--theme-success, #10b981)", "var(--theme-info, #38bdf8)"];

  return (
    <div className="agent-chat-usage-track" data-quota-tone={tone} aria-hidden="true">
      <svg
        className="agent-chat-usage-bar-svg"
        viewBox="0 0 200 10"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={stops[0]} stopOpacity="0.92" />
            <stop offset="100%" stopColor={stops[1]} stopOpacity="1" />
          </linearGradient>
          <pattern id={hatchId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="rgba(255,255,255,0.28)" strokeWidth="2.1" />
          </pattern>
          <pattern id={trackHatchId} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="7" stroke="currentColor" strokeOpacity="0.08" strokeWidth="1.4" />
          </pattern>
        </defs>
        <rect x="0" y="0" width="200" height="10" rx="5" fill={`url(#${trackHatchId})`} />
        {clamped > 0 && (
          <g className="agent-chat-usage-bar-group">
            <rect
              className="agent-chat-usage-bar-fill"
              x="0"
              y="0"
              width={clamped * 2}
              height="10"
              rx="5"
              fill={`url(#${gradId})`}
            />
            <rect
              x="0"
              y="0"
              width={clamped * 2}
              height="10"
              rx="5"
              fill={`url(#${hatchId})`}
            />
          </g>
        )}
      </svg>
    </div>
  );
}

function QuotaOverviewGauge({
  usage,
  activeGroupName,
}: {
  usage: AgentProviderUsage;
  activeGroupName?: string;
}) {
  const { t } = useI18n();
  const uid = useId().replace(/:/g, "");
  const gradId = `qarc-${uid}`;
  const groups = usage.groups?.length
    ? usage.groups
    : usage.windows?.length
      ? [{ name: usage.provider, description: "", models: [], buckets: usage.windows }]
      : [];
  const focusGroup = (activeGroupName && groups.find((g) => g.name === activeGroupName)) || groups[0];
  if (!focusGroup?.buckets.length) return null;

  const minRemaining = Math.round(
    Math.min(...focusGroup.buckets.map((b) => Math.max(0, Math.min(100, b.remainingPercent)))),
  );
  const nextResetBucket = focusGroup.buckets.find((b) => Boolean(b.resetAt));
  const eta = formatResetEta(nextResetBucket?.resetAt, t);
  const tone = remainingTone(minRemaining);
  const r = 21;
  const c = 2 * Math.PI * r;
  const dash = (minRemaining / 100) * c;
  const strokeStops =
    tone === "high"
      ? ["#ef4444", "#fb7185"]
      : tone === "warn"
        ? ["#f59e0b", "#fde047"]
        : ["var(--theme-success, #22c55e)", "var(--accent, #38bdf8)"];

  return (
    <div className="agent-chat-usage-overview" data-quota-tone={tone}>
      <div className="agent-chat-usage-gauge-wrap" aria-hidden="true">
        <svg className="agent-chat-usage-gauge" viewBox="0 0 54 54" width={48} height={48}>
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor={strokeStops[0]} />
              <stop offset="100%" stopColor={strokeStops[1]} />
            </linearGradient>
          </defs>
          <circle className="agent-chat-usage-gauge-track" cx={27} cy={27} r={r} />
          <circle
            className="agent-chat-usage-gauge-arc"
            cx={27}
            cy={27}
            r={r}
            stroke={`url(#${gradId})`}
            strokeDasharray={`${dash} ${c}`}
            transform="rotate(-90 27 27)"
          />
        </svg>
        <span className="agent-chat-usage-gauge-val">{minRemaining}%</span>
      </div>
      <div className="agent-chat-usage-overview-copy">
        <div className="agent-chat-usage-overview-top">
          <strong className="agent-chat-usage-overview-name">{focusGroup.name}</strong>
          {activeGroupName && focusGroup.name === activeGroupName && (
            <span className="agent-chat-usage-group-badge">{t("Ativo")}</span>
          )}
        </div>
        <span className="agent-chat-usage-overview-sub">
          {t("{pct}% restante", { pct: String(minRemaining) })}
          {eta ? ` · ${t("Renova em {time}", { time: eta })}` : ""}
        </span>
      </div>
    </div>
  );
}

function QuotaRow({ win }: { win: AgentUsageWindow }) {
  const { t } = useI18n();
  const remaining = Math.max(0, Math.min(100, Math.round(win.remainingPercent)));
  const eta = formatResetEta(win.resetAt, t);
  const resetExact = win.resetAt ? new Date(win.resetAt).toLocaleString() : "";
  const tone = remainingTone(remaining);
  return (
    <div className="agent-chat-usage-row" data-quota-tone={tone} title={resetExact || win.description || ""}>
      <div className="agent-chat-usage-row-top">
        <div className="agent-chat-usage-row-meta">
          <span className="agent-chat-usage-row-title">{windowLongLabel(win, t)}</span>
          {eta && <span className="agent-chat-usage-row-reset">{t("Renova em {time}", { time: eta })}</span>}
        </div>
        <div className="agent-chat-usage-row-val">
          <span>{t("{pct}% restante", { pct: String(remaining) })}</span>
          <RingMeter percent={remaining} />
        </div>
      </div>
      <HatchedQuotaBar percent={remaining} tone={tone} />
    </div>
  );
}

function UsageCardBody({
  usage,
  activeGroupName,
  loading,
}: {
  usage?: AgentProviderUsage;
  activeGroupName?: string;
  loading?: boolean;
}) {
  const { t } = useI18n();
  if (loading && (!usage || !usage.groups?.length)) {
    return <p className="agent-chat-usage-card-empty">{t("Consultando cota…")}</p>;
  }
  if (!usage) {
    return <p className="agent-chat-usage-card-empty">{t("Consumo não disponível para este provedor.")}</p>;
  }
  if (!usage.supported) {
    const isPlan = usage.provider === "chatgpt-plan";
    const title = usage.provider === "chatgpt-plan" ? "ChatGPT" : usage.provider === "codex" ? "Codex" : usage.provider;
    return (
      <div className="agent-chat-usage-group">
        <div className="agent-chat-usage-group-title">{title}</div>
        <div className="agent-chat-usage-row">
          <div className="agent-chat-usage-row-meta">
            <span className="agent-chat-usage-row-title">
              {isPlan ? t("Sem acesso à cota via OAuth") : t("Consumo temporariamente indisponível.")}
            </span>
            {isPlan && <span className="agent-chat-usage-row-reset">chatgpt.com/settings/usage</span>}
          </div>
          <div className="agent-chat-usage-row-val agent-chat-muted">—</div>
        </div>
      </div>
    );
  }
  if (!usage.groups.length) {
    return (
      <>
        <QuotaOverviewGauge usage={usage} activeGroupName={activeGroupName} />
        <div className="agent-chat-usage-group">
          {usage.windows.map((win) => (
            <QuotaRow key={win.id} win={win} />
          ))}
        </div>
      </>
    );
  }
  return (
    <>
      <QuotaOverviewGauge usage={usage} activeGroupName={activeGroupName} />
      {usage.groups.map((grp) => (
        <div
          key={grp.name}
          className="agent-chat-usage-group"
          data-active={grp.name === activeGroupName || undefined}
        >
          <div className="agent-chat-usage-group-title" title={grp.description}>
            <span>{grp.name}</span>
            {grp.name === activeGroupName && (
              <span className="agent-chat-usage-group-badge">{t("Ativo")}</span>
            )}
          </div>
          {grp.buckets.map((win) => (
            <QuotaRow key={win.id} win={win} />
          ))}
        </div>
      ))}
    </>
  );
}

export function ChatUsageTrigger({
  providerId,
  modelId,
  modelLabel,
  usage,
  loading,
  onRefresh,
}: {
  providerId?: string;
  modelId?: string | null;
  modelLabel?: string | null;
  usage?: AgentProviderUsage;
  loading?: boolean;
  onRefresh: () => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [, setTick] = useState(0);
  const wrapRef = useRef<HTMLDivElement>(null);
  const leaveTimer = useRef<number | null>(null);

  useEffect(() => {
    if (!open) return;
    const id = window.setInterval(() => setTick((n) => n + 1), 60_000);
    const onOutside = (e: Event) => {
      if (e.target instanceof Node && !wrapRef.current?.contains(e.target)) {
        setPinned(false);
        setOpen(false);
      }
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPinned(false);
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onOutside, true);
    document.addEventListener("keydown", onEsc);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("pointerdown", onOutside, true);
      document.removeEventListener("keydown", onEsc);
    };
  }, [open]);

  useEffect(() => () => {
    if (leaveTimer.current !== null) window.clearTimeout(leaveTimer.current);
  }, []);

  if (providerId !== "antigravity" && providerId !== "chatgpt-plan" && providerId !== "codex") return null;

  const planTag = usage?.planType ? usage.planType.replace(/_/g, " ") : "";

  const activeGroup = usage ? pickGroupForModel(usage, modelId, modelLabel) : null;

  function cancelClose() {
    if (leaveTimer.current !== null) {
      window.clearTimeout(leaveTimer.current);
      leaveTimer.current = null;
    }
  }

  function scheduleClose() {
    if (pinned) return;
    cancelClose();
    leaveTimer.current = window.setTimeout(() => setOpen(false), 160);
  }

  return (
    <div
      ref={wrapRef}
      className="agent-chat-usage-anchor"
      onMouseEnter={() => {
        cancelClose();
        setOpen(true);
      }}
      onMouseLeave={scheduleClose}
    >
      <button
        type="button"
        className="agent-chat-usage-pill"
        aria-expanded={open}
        onClick={() => {
          const next = !(pinned && open);
          setPinned(next);
          setOpen(next);
        }}
      >
        <Gauge size={13} aria-hidden="true" />
        <span className="agent-chat-usage-pill-label">{t("Ver consumo")}</span>
        <ChevronRight size={13} className="agent-chat-usage-pill-chevron" aria-hidden="true" />
      </button>

      {open && (
        <div
          className="agent-chat-usage-card"
          role="dialog"
          aria-label={t("Consumo")}
          onMouseEnter={cancelClose}
          onMouseLeave={scheduleClose}
        >
          <div className="agent-chat-usage-card-head">
            <span>{t("Consumo")}{planTag ? ` · ${planTag}` : ""}</span>
            <button
              type="button"
              className="agent-chat-usage-card-refresh"
              disabled={loading}
              title={t("Atualizar consumo")}
              aria-label={t("Atualizar consumo")}
              onClick={(e) => {
                e.stopPropagation();
                onRefresh();
              }}
            >
              <RefreshCw size={11} className={loading ? "agent-chat-spin" : undefined} aria-hidden="true" />
            </button>
          </div>
          <UsageCardBody usage={usage} activeGroupName={activeGroup?.name} loading={loading} />
        </div>
      )}
    </div>
  );
}

export function ChatUsagePanel({
  provider,
  visible,
  expectedScope,
}: {
  provider: "antigravity" | "chatgpt-plan" | "codex";
  visible: boolean;
  expectedScope?: string | null;
}) {
  const { t } = useI18n();
  const [usage, setUsage] = useState<AgentProviderUsage | null>(null);
  const [loading, setLoading] = useState(false);

  async function load(force = false) {
    const call = bridge().agent_chat_usage;
    if (!call) return;
    setLoading(true);
    try {
      const data = await result(call(provider, force, expectedScope ?? null));
      setUsage(data);
    } catch {
      // Non-blocking inside settings.
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (visible) void load(false);
    else setUsage(null);
  }, [visible, provider, expectedScope]);

  if (!visible) return null;

  return (
    <div className="agent-chat-usage-panel" aria-label={t("Consumo")}>
      <div className="agent-chat-usage-panel-head">
        <strong>
          <Gauge size={13} aria-hidden="true" /> {t("Consumo")}{usage?.planType ? ` · ${usage.planType.replace(/_/g, " ")}` : ""}
        </strong>
        <button type="button" disabled={loading} onClick={() => void load(true)}>
          <RefreshCw size={12} className={loading ? "agent-chat-spin" : undefined} aria-hidden="true" />
          <span>{loading ? t("Atualizando…") : t("Atualizar")}</span>
        </button>
      </div>
      <UsageCardBody usage={usage ?? undefined} loading={loading} />
    </div>
  );
}

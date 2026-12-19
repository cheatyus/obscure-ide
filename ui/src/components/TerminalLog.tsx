import { useI18n } from "../i18n";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ChevronDown, ChevronUp, Search, X } from "lucide-react";
import type { SessionTools, WorkbenchSession } from "../workbenchSessions";

type Match = { start: number; end: number };
const limit = 1200;
function collectMatches(text: string, term: string) {
  const matches: Match[] = [];
  if (term) {
    const literal = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const match of text.matchAll(new RegExp(literal, "gi"))) {
      matches.push({ start: match.index, end: match.index + match[0].length });
      if (matches.length === limit) break;
    }
  }
  return matches;
}

function formatOutput(logs: WorkbenchSession["logs"], matches: readonly Match[], current: number) {
  let offset = 0;
  let hit = 0;
  return logs.map(chunk => {
    const start = offset;
    const end = offset += chunk.text.length;
    const nodes: ReactNode[] = [];
    let cursor = start;
    while (hit < matches.length && matches[hit].start < end) {
      const match = matches[hit];
      const matchedStart = Math.max(start, match.start);
      const matchedEnd = Math.min(end, match.end);
      if (cursor < matchedStart) nodes.push(chunk.text.slice(cursor - start, matchedStart - start));
      nodes.push(<mark key={chunk.seq + "-" + hit} data-wb-match={hit === current ? "active" : ""}>
        {chunk.text.slice(matchedStart - start, matchedEnd - start)}
      </mark>);
      cursor = matchedEnd;
      if (match.end > end) break;
      hit++;
    }
    if (cursor < end) nodes.push(chunk.text.slice(cursor - start));
    return <span key={chunk.seq} className={chunk.stream === "stderr" ? "wb-stderr" : undefined}>{nodes}</span>;
  });
}

export function TerminalLog({ session, resize, showSearch = false, onCloseSearch }: {
  session: WorkbenchSession;
  resize?: SessionTools["resize"];
  showSearch?: boolean;
  onCloseSearch?: () => void;
}) {
  const { t } = useI18n();
  const scroll = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const follow = useRef(true);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const matches = useMemo(() => showSearch && query ? collectMatches(session.logs.map(chunk => chunk.text).join(""), query) : [],
    [session.logs, query, showSearch]);
  const active = Math.min(index, matches.length - 1);
  const formatted = useMemo(() => formatOutput(session.logs, matches, active), [session.logs, matches, active]);

  useLayoutEffect(() => {
    follow.current = true;
    const box = scroll.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [session.id]);
  useLayoutEffect(() => {
    const box = scroll.current;
    if (box && follow.current && !showSearch) box.scrollTop = box.scrollHeight;
  }, [session.logs, showSearch]);
  useLayoutEffect(() => {
    if (showSearch) field.current?.focus({ preventScroll: true });
  }, [showSearch]);
  const activeOffset = matches[active]?.start;
  useLayoutEffect(() => {
    if (!showSearch || activeOffset === undefined) return;
    const box = scroll.current;
    const match = box?.querySelector("[data-wb-match=active]");
    if (!box || !match) return;
    const frame = box.getBoundingClientRect();
    const rect = match.getBoundingClientRect();
    if (rect.top < frame.top || rect.bottom > frame.bottom) {
      box.scrollTop += rect.top - frame.top - (frame.height - rect.height) / 2;
      follow.current = false;
    }
  }, [showSearch, activeOffset]);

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

  function move(delta: number) {
    if (matches.length) setIndex((active + delta + matches.length) % matches.length);
  }
  function close() {
    onCloseSearch?.();
    scroll.current?.focus({ preventScroll: true });
  }

  return <div className="wb-log-block">
    {showSearch && <div className="wb-terminal-search" role="search">
      <Search size={14} aria-hidden="true" />
      <input ref={field} type="search" value={query} maxLength={256} placeholder={t("Buscar na saída")}
        aria-label={t("Buscar na saída")}
        onChange={event => { setQuery(event.target.value); setIndex(0); }}
        onKeyDown={event => {
          if (event.key === "Enter") move(event.shiftKey ? -1 : 1);
          else if (event.key === "Escape") close();
          else return;
          event.preventDefault();
          event.stopPropagation();
        }} />
      <span className="wb-find-count" aria-live="polite">{query
        ? matches.length ? (active + 1) + " / " + matches.length + (matches.length === limit ? "+" : "") : "0"
        : ""}</span>
      <button type="button" className="wb-icon-button" aria-label={t("Resultado anterior")} title={t("Resultado anterior")}
        onClick={() => move(-1)} disabled={!matches.length}><ChevronUp size={14} /></button>
      <button type="button" className="wb-icon-button" aria-label={t("Próximo resultado")} title={t("Próximo resultado")}
        onClick={() => move(1)} disabled={!matches.length}><ChevronDown size={14} /></button>
      <button type="button" className="wb-icon-button" aria-label={t("Fechar busca na saída")} title={t("Fechar busca na saída")}
        onClick={close}><X size={14} /></button>
    </div>}
    <div className="wb-log" ref={scroll} tabIndex={0} aria-label={t("Saída da sessão")}
      onScroll={event => {
        const element = event.currentTarget;
        follow.current = (element.scrollHeight - element.scrollTop - element.clientHeight) < 24;
      }}>
      {session.clipped && <div className="wb-log-note">{t("A saída mais antiga foi descartada.")}</div>}
      {session.logs.length
        ? <pre>{formatted}</pre>
        : <span className="wb-log-note">{session.running ? t("Aguardando saída da sessão…") : t("Não houve saída nesta sessão.")}</span>}
    </div>
  </div>;
}

import {useEffect, useLayoutEffect, useRef, useState} from "react";
import {ChevronDown, ChevronUp, Search, X} from "lucide-react";
import {Terminal, type ITheme} from "@xterm/xterm";
import {FitAddon} from "@xterm/addon-fit";
import {SearchAddon, type ISearchOptions, type ISearchResultChangeEvent} from "@xterm/addon-search";
import {bridge, result} from "../bridge";
import {useI18n} from "../i18n";
import {writeClipboard} from "./hex-model";
import type {SessionTools, WorkbenchSession} from "../workbenchSessions";
import {terminalInputQueue} from "./terminal-input";
import "@xterm/xterm/css/xterm.css";
import "./xterm-surface.css";

type Props = {
  session: WorkbenchSession;
  active: boolean;
  resize: SessionTools["resize"];
  showSearch: boolean;
  select: () => void;
  toggleSearch: () => void;
  closeSearch: () => void;
};
type TerminalView = { terminal: Terminal; find: SearchAddon; fit: () => void; seq: number; version: number };
const blocking = () => true;
const blockedDEC = new Set([9,1000,1001,1002,1003,1004,1005,1006,1015,1016]);
const css = (style: CSSStyleDeclaration, name: string, fallback: string) =>
  style.getPropertyValue(name).trim() || fallback;
const failure = (error: unknown) => error instanceof Error ? error.message : String(error);

function colors(node: HTMLElement): ITheme {
  const light = document.documentElement.dataset.theme === "light";
  const style = getComputedStyle(node);
  const surface = css(style, "--panel", light ? "#ffffff" : "#1e1e1e");
  return {
    background: surface, foreground: css(style, "--panel-text", light ? "#222222" : "#dddddd"),
    cursor: css(style, "--panel-text", light ? "#222222" : "#ffffff"), cursorAccent: surface,
    selectionBackground: css(style, "--select", light ? "#bad6f6" : "#344f73"),
    black: light ? "#202124" : "#6b6b6b", red: light ? "#9c242d" : "#f17982",
    green: light ? "#206723" : "#8ac98d", yellow: light ? "#795100" : "#e8bf76",
    blue: light ? "#1c4b9f" : "#83a9ff", magenta: light ? "#7b3d8a" : "#cc95dc",
    cyan: light ? "#1c6571" : "#78c4cc", white: light ? "#565a60" : "#e3e3e3",
    brightBlack: light ? "#6d7379" : "#929292", brightRed: light ? "#ac242e" : "#ffa5ac",
    brightGreen: light ? "#236728" : "#a4e4a7", brightYellow: light ? "#815403" : "#ffe1a3",
    brightBlue: light ? "#214caf" : "#a8c4ff", brightMagenta: light ? "#813585" : "#ebb5fa",
    brightCyan: light ? "#136773" : "#a5eaf0", brightWhite: light ? "#303238" : "#ffffff",
  };
}

function restrictOutput(terminal: Terminal) {
  const parser = terminal.parser;
  // VT output may affect the terminal buffer but must not integrate with the
  // host (including OSC hyperlinks, clipboard, title, palette or focus).
  const hooks = [0,1,2,4,8,10,11,12,52,104,110,111,112].map(code => parser.registerOscHandler(code, blocking));
  for (const final of ["h","l"]) {
    hooks.push(parser.registerCsiHandler({ prefix:"?",final }, params => params.some(
      value => typeof value === "number" && blockedDEC.has(value),
    )));
  }
  for (const id of [
    {final:"t"}, {final:"c"}, {prefix:">",final:"c"}, {prefix:"=",final:"c"},
    {final:"n"}, {prefix:"?",final:"n"},
    {intermediates:"$",final:"p"}, {prefix:"?",intermediates:"$",final:"p"},
  ]) hooks.push(parser.registerCsiHandler(id,blocking));
  hooks.push(parser.registerDcsHandler({intermediates:"$",final:"q"},blocking));
  return hooks;
}

export default function XtermSurface(props: Props) {
  const {session, active, showSearch} = props, {t, locale} = useI18n();
  const latest = useRef({...props,t,locale});
  latest.current = {...props,t,locale};
  const host = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const view = useRef<TerminalView | null>(null);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<ISearchResultChangeEvent>({resultCount:0,resultIndex:-1});
  const [notice, setNotice] = useState("");
  const [shown, setShown] = useState(false);

  function validPaste(text: string) {
    const tr = latest.current.t;
    if (/[\r\n\0\u0085\u2028\u2029]/.test(text)) {
      setNotice(tr("Envie apenas uma linha por vez."));
      return false;
    }
    if (/[\x00-\x1f\x7f-\x9f]/.test(text) || text.length > 4096 || new TextEncoder().encode(text).length > 4096) {
      setNotice(tr("O texto para colar é inválido ou excede o limite."));
      return false;
    }
    return Boolean(text);
  }

  useLayoutEffect(() => {
    const node = host.current;
    if (!node) return;
    let disposed = false, timer = 0, frame = 0, previousSize = "";
    let lastSearchTheme: ITheme | null = null;
    const terminal = new Terminal({
      // The pinned first-party search addon uses decorations; no extensions or
      // terminal objects are exposed to workspace content.
      allowProposedApi: true, cols: 80, rows: 24, scrollback: 1500,
      cursorBlink: false, cursorStyle:"block", convertEol:false, windowsPty:{backend:"conpty"},
      fontFamily: css(getComputedStyle(node), "--font-mono", "monospace"), fontSize: 13,
      theme: colors(node), windowOptions: {}, linkHandler:{ activate: () => {} },
      disableStdin: !latest.current.session.running,
    });
    const hooks = restrictOutput(terminal);
    const dimensions = new FitAddon();
    const find = new SearchAddon({highlightLimit:400});
    terminal.loadAddon(dimensions);
    terminal.loadAddon(find);
    terminal.open(node);
    terminal.textarea?.setAttribute("aria-label", latest.current.t("Terminal interativo"));
    const send = terminalInputQueue(async text => {
      if (!latest.current.session.running || disposed) return;
      const api = bridge();
      if (typeof api.session_terminal_write === "function")
        await result(api.session_terminal_write(session.id,text));
    }, error => {
      if (!disposed && latest.current.session.running)
        setNotice(error ? failure(error) : latest.current.t("Entrada longa demais ou terminal ocupado."));
    });
    // onBinary is intentionally not subscribed (legacy mouse reports).
    hooks.push(terminal.onData(data => {
      if (latest.current.session.running) {
        setNotice("");
        send(data);
      }
    }), find.onDidChangeResults(value => { if (!disposed) setFound(value); }));
    let clipboardBusy = false;
    const asyncPaste = async () => {
      if (clipboardBusy || !latest.current.session.running) return;
      clipboardBusy = true;
      try {
        const api = bridge();
        const text = typeof api.clipboard_text === "function"
          ? await result(api.clipboard_text())
          : await navigator.clipboard?.readText?.();
        // The access was explicitly requested for this focused shell. Never
        // deliver pending clipboard text into a different or hidden session.
        if (disposed || !latest.current.active || !latest.current.session.running ||
            !node.contains(document.activeElement)) return;
        if (text === undefined) setNotice(latest.current.t("A área de transferência não está disponível."));
        else if (validPaste(text)) terminal.paste(text);
      } catch (error) {
        if (!disposed) setNotice(failure(error));
      } finally {
        clipboardBusy = false;
      }
    };
    terminal.attachCustomKeyEventHandler(event => {
      if (event.type !== "keydown" || !(event.ctrlKey || event.metaKey) || event.altKey) return true;
      const key = event.key.toLowerCase();
      if (key === "f") {
        event.preventDefault(); event.stopPropagation();
        latest.current.toggleSearch();
        return false;
      }
      if (event.shiftKey && (key === "c" || key === "v")) {
        event.preventDefault(); event.stopPropagation();
        if (!event.isTrusted || event.repeat || !node.contains(document.activeElement)) return false;
        if (key === "c") {
          const selected = terminal.getSelection();
          if (selected) void writeClipboard(selected,latest.current.locale).catch(error => {
            if (!disposed) setNotice(failure(error));
          });
        } else void asyncPaste();
        return false;
      }
      // Plain Ctrl+C reaches ConPTY as ETX; it is not a clipboard request.
      return true;
    });
    const fit = () => {
      if (disposed || !node.clientWidth || !node.clientHeight) return;
      const range = dimensions.proposeDimensions();
      if (!range || !Number.isFinite(range.cols) || !Number.isFinite(range.rows)) return;
      const cols = Math.min(300, Math.max(20, range.cols));
      const rows = Math.min(100, Math.max(4, range.rows));
      if (terminal.cols !== cols || terminal.rows !== rows) terminal.resize(cols,rows);
      const size = cols+"x"+rows;
      if (size !== previousSize && latest.current.session.running) {
        previousSize = size;
        void latest.current.resize(session.id,cols,rows);
      }
    };
    const onSize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(fit, 45);
    };
    const resize = new ResizeObserver(onSize);
    resize.observe(node);
    const theme = new MutationObserver(() => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        const next = colors(node);
        if (!lastSearchTheme || JSON.stringify(lastSearchTheme) !== JSON.stringify(next)) {
          lastSearchTheme = next;
          terminal.options.theme = next;
        }
      });
    });
    theme.observe(document.documentElement, {attributes:true, attributeFilter:["style","data-theme","data-contrast"]});
    view.current = {terminal,find,fit,seq:0,version:0};
    fit();
    void document.fonts.ready.then(fit);
    setShown(true);
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      window.cancelAnimationFrame(frame);
      theme.disconnect();
      resize.disconnect();
      hooks.forEach(hook => hook.dispose());
      view.current = null;
      terminal.dispose();
    };
  }, [session.id]);

  useLayoutEffect(() => {
    if (!shown) return;
    const mounted = view.current, screen = session.screen;
    if (!mounted || !screen) return;
    if (screen.version !== mounted.version) {
      if (screen.reset === "gap") mounted.terminal.reset();
      else mounted.terminal.clear();
      mounted.version = screen.version;
    }
    const next = screen.logs.filter(row => row.seq > mounted.seq);
    if (!next.length) return;
    mounted.seq = next.at(-1)!.seq;
    mounted.terminal.write(next.map(row => row.text).join(""));
  }, [shown,session.screen]);

  useLayoutEffect(() => {
    if (!view.current) return;
    view.current.terminal.options.disableStdin = !session.running;
    view.current.terminal.textarea?.setAttribute("aria-label", t("Terminal interativo"));
  }, [shown, session.running, t]);
  useLayoutEffect(() => {
    if (!active || showSearch) return;
    const frame = window.requestAnimationFrame(() => {
      if (host.current?.clientHeight) view.current?.terminal.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [shown,active,showSearch,session.id]);
  useLayoutEffect(() => {
    if (showSearch) field.current?.focus({preventScroll:true});
  }, [showSearch,shown]);

  function search(term: string, delta = 1, incremental = false) {
    const mounted = view.current, node = host.current;
    if (!mounted || !node) return;
    if (!term) {
      mounted.find.clearDecorations();
      setFound({resultIndex:-1,resultCount:0});
      return;
    }
    const style = getComputedStyle(node);
    const focus = css(style,"--theme-focus","#5797db");
    const marked = css(style,"--find-current-bg","#8a6a29");
    const options: ISearchOptions = {incremental, decorations:{
      matchBorder:focus, matchOverviewRuler:focus,
      activeMatchBorder:focus, activeMatchColorOverviewRuler:focus,
      activeMatchBackground:/^#[a-f0-9]{6}$/i.test(marked) ? marked : undefined,
    }};
    if (delta < 0) mounted.find.findPrevious(term,options);
    else mounted.find.findNext(term,options);
  }
  useEffect(() => {
    if (showSearch) search(query,1,true);
    else view.current?.find.clearDecorations();
  }, [showSearch,query,shown]);

  function close() {
    props.closeSearch();
    view.current?.terminal.focus();
  }
  return <div className="wb-log-block wb-xterm-block">
    {showSearch && <div className="wb-terminal-search" role="search">
      <Search size={14} aria-hidden="true" />
      <input ref={field} type="search" value={query} maxLength={256}
        aria-label={t("Buscar na saída")} placeholder={t("Buscar na saída")}
        onChange={event => setQuery(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter") search(query,event.shiftKey ? -1 : 1);
          else if (event.key === "Escape") close();
          else return;
          event.preventDefault(); event.stopPropagation();
        }} />
      <span className="wb-find-count" aria-live="polite">{query && (found.resultCount
        ? (found.resultIndex < 0 ? "—" : found.resultIndex+1) + " / " + found.resultCount : "0")}</span>
      <button type="button" className="wb-icon-button" aria-label={t("Resultado anterior")} title={t("Resultado anterior")}
        onClick={() => search(query,-1)} disabled={!found.resultCount}><ChevronUp size={14} /></button>
      <button type="button" className="wb-icon-button" aria-label={t("Próximo resultado")} title={t("Próximo resultado")}
        onClick={() => search(query)} disabled={!found.resultCount}><ChevronDown size={14} /></button>
      <button type="button" className="wb-icon-button" aria-label={t("Fechar busca na saída")} title={t("Fechar busca na saída")}
        onClick={close}><X size={14} /></button>
    </div>}
    {session.screen?.clipped && <div className="wb-xterm-notice">{t("A saída mais antiga foi descartada.")}</div>}
    <div ref={host} className="wb-xterm-host" data-pty-session={session.id}
      onFocusCapture={() => { if (!active) props.select(); }}
      onPasteCapture={event => {
        if (validPaste(event.clipboardData.getData("text/plain"))) return;
        event.preventDefault(); event.stopPropagation();
      }} />
    {notice && <div className="wb-xterm-notice" role="status">{notice}</div>}
  </div>;
}

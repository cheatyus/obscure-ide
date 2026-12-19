import { useI18n } from "../i18n";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clipboard,
  Crosshair,
  Hash,
  Search,
  X,
} from "lucide-react";
import { bridge, result, type HexPage } from "../bridge";
import {
  cleanQuery,
  COLS,
  displayASCII,
  offsetLabel,
  PAGE_SIZE,
  pageFor,
  parseOffset,
  ROW_HEIGHT,
  writeClipboard,
} from "./hex-model";
import "./hex-workbench.css";

type Selection = { anchor: number; extent: number; cursor: number };
type Match = { key: string; offset: number; length: number };
type Feedback = { text: string; error?: boolean };
const pad = Array.from({ length: COLS }, (_, i) =>
  i.toString(16).toUpperCase().padStart(2, "0"),
);
const describe = (e: unknown) => (e instanceof Error ? e.message : String(e));
const from = (s: Selection | null) => (s ? Math.min(s.anchor, s.extent) : 0);
const to = (s: Selection | null) => (s ? Math.max(s.anchor, s.extent) : -1);

export function HexViewer({ id, name }: { id: string; name: string }) {
  const { t, locale } = useI18n();
  const numberFormat = useMemo(() => new Intl.NumberFormat(locale), [locale]);
  const [offset, setOffset] = useState(0),
    [page, setPage] = useState<HexPage | null>(null),
    [size, setSize] = useState<number | null>(null),
    [pageError, setPageError] = useState(""),
    [revision, reload] = useState(0),
    [selection, setSelection] = useState<Selection | null>(null),
    [jump, setJump] = useState(""),
    [base, setBase] = useState<10 | 16>(16),
    [query, setQuery] = useState(""),
    [mode, setMode] = useState<"text" | "hex">("text"),
    [match, setMatch] = useState<Match | null>(null),
    [feedback, setFeedback] = useState<Feedback | null>(null),
    [busy, setBusy] = useState(false),
    [scrollTop, setScrollTop] = useState(0),
    [viewport, setViewport] = useState(550),
    [copying, setCopying] = useState(false);
  const scroller = useRef<HTMLDivElement>(null),
    findField = useRef<HTMLInputElement>(null),
    serial = useRef(0),
    wantScroll = useRef<number | null>(null);

  useEffect(() => {
    let alive = true;
    setPage(null);
    setPageError("");
    void result(bridge().read_hex(id, offset))
      .then((p) => {
        if (!alive) return;
        if (p.offset !== offset)
          throw Error(
            t("A página de bytes retornou um offset diferente do solicitado."),
          );
        setPage(p);
        setSize(p.size);
      })
      .catch((e) => {
        if (alive) setPageError(describe(e));
      });
    return () => {
      alive = false;
    };
  }, [id, offset, revision]);
  useEffect(() => {
    const node = scroller.current;
    if (!node) return;
    const resize = new ResizeObserver(() => setViewport(node.clientHeight));
    resize.observe(node);
    return () => resize.disconnect();
  }, []);
  useEffect(
    () => () => {
      serial.current++;
    },
    [],
  );
  useEffect(() => {
    if (
      !page ||
      page.offset !== offset ||
      !scroller.current ||
      wantScroll.current === null
    ) return;
    const row = Math.floor((wantScroll.current - page.offset) / COLS);
    wantScroll.current = null;
    if (row < 0) return;
    const node = scroller.current,
      pos = row * ROW_HEIGHT;
    const height = Math.max(ROW_HEIGHT, node.clientHeight - 32);
    if (pos < node.scrollTop || pos + ROW_HEIGHT > node.scrollTop + height)
      node.scrollTop = Math.max(0, pos - height / 3);
  }, [page, offset, selection?.cursor]);

  function select(byte: number, extend = false, reveal = false) {
    if (
      size === null ||
      !Number.isSafeInteger(byte) ||
      byte < 0 ||
      byte >= size
    )
      return;
    setSelection((previous) => ({
      anchor: extend && previous ? previous.anchor : byte,
      extent: byte,
      cursor: byte,
    }));
    if (reveal) wantScroll.current = byte;
    const target = pageFor(byte);
    if (target !== offset) {
      if (scroller.current) scroller.current.scrollTop = 0;
      setScrollTop(0);
      setOffset(target);
    }
  }
  function go() {
    setFeedback(null);
    try {
      serial.current++;
      setBusy(false);
      setMatch(null);
      const n = parseOffset(jump, base, size || 0, locale);
      select(n, false, true);
      scroller.current?.focus({ preventScroll: true });
    } catch (e) {
      setFeedback({ text: describe(e), error: true });
    }
  }
  function cancelSearch() {
    serial.current++;
    setBusy(false);
    setFeedback({ text: t("Busca interrompida.") });
  }
  async function find(direction: "next" | "prev") {
    if (size === null || !size) return;
    if (busy) return;
    const call = ++serial.current;
    try {
      const cleaned = cleanQuery(query, mode, locale),
        key = mode + "\0" + cleaned;
      const start =
        match?.key === key
          ? match.offset + (direction === "next" ? 1 : -1)
          : (selection?.cursor ?? offset);
      if (start < 0 || start >= size) {
        setFeedback({
          text:
            direction === "next"
              ? t("Fim do arquivo. Não há outra ocorrência adiante.")
              : t("Início do arquivo. Não há outra ocorrência antes."),
        });
        return;
      }
      let next: number | null = start;
      let scanned = 0;
      setBusy(true);
      setFeedback({ text: t("Buscando…") });
      while (next !== null) {
        if (serial.current !== call) return;
        const currentOffset: number = next;
        const response = await result(
          bridge().find_bytes(id, cleaned, mode, currentOffset, direction),
        );
        if (serial.current !== call) return;
        scanned += response.scanned || 0;
        if (response.offset !== null) {
          const pos = response.offset,
            len = response.length;
          if (pos < 0 || pos >= size || len < 1 || pos + len > size)
            throw Error(t("A busca retornou uma posição inválida."));
          setMatch({ key, offset: pos, length: len });
          wantScroll.current = pos;
          setSelection({ anchor: pos, extent: pos + len - 1, cursor: pos });
          const pageOffset = pageFor(pos);
          if (pageOffset !== offset) {
            if (scroller.current) scroller.current.scrollTop = 0;
            setScrollTop(0);
            setOffset(pageOffset);
          }
          setFeedback({
            text: len === 1
              ? t("Ocorrência em {offset} · 1 byte", { offset: offsetLabel(pos) })
              : t("Ocorrência em {offset} · {count} bytes", { offset: offsetLabel(pos), count: numberFormat.format(len) }),
          });
          return;
        }
        next = response.next_offset ?? null;
        if (next !== null) {
          if (
            direction === "next" ? next <= currentOffset : next >= currentOffset
          )
            throw Error(t("A busca não conseguiu avançar."));
          setFeedback({
            text: t("{count} MiB verificados…", { count: numberFormat.format(Math.floor(scanned / 1024 / 1024)) }),
          });
          await new Promise<void>((resolve) => setTimeout(resolve, 0));
        }
      }
      setFeedback({
        text:
          direction === "next"
            ? t("Nenhuma ocorrência adiante.")
            : t("Nenhuma ocorrência antes deste offset."),
      });
    } catch (e) {
      if (serial.current === call)
        setFeedback({ text: describe(e), error: true });
    } finally {
      if (serial.current === call) setBusy(false);
    }
  }
  function changeQuery(value: string) {
    serial.current++;
    setBusy(false);
    setQuery(value);
    setMatch(null);
    setFeedback(null);
  }
  async function copy(format: "hex" | "text") {
    if (!selection || copying) return;
    const start = from(selection),
      end = to(selection);
    if (end - start + 1 > 65536) {
      setFeedback({
        text: t("Selecione até 64 KiB para copiar de uma vez."),
        error: true,
      });
      return;
    }
    setCopying(true);
    try {
      const hexParts: string[] = [];
      for (let at = pageFor(start); at <= end; at += PAGE_SIZE) {
        const part =
          page?.offset === at ? page : await result(bridge().read_hex(id, at));
        const begin = Math.max(start - at, 0) * 2,
          finish = Math.min(end - at + 1, PAGE_SIZE) * 2;
        const content = part.hex.slice(begin, finish);
        if (content.length !== finish - begin)
          throw Error(t("O arquivo mudou. Atualize a seleção para copiar."));
        hexParts.push(content);
      }
      const bytesHex = hexParts.join("").match(/.{2}/g) || [];
      const value =
        format === "hex"
          ? bytesHex.join(" ").toUpperCase()
          : new TextDecoder().decode(
              Uint8Array.from(bytesHex, (b) => parseInt(b, 16)),
            );
      await writeClipboard(value, locale);
      setFeedback({
        text: bytesHex.length === 1
          ? t(format === "hex" ? "1 byte copiado em hex." : "1 byte copiado como UTF-8.")
          : t(format === "hex" ? "{count} bytes copiados em hex." : "{count} bytes copiados como UTF-8.",
              { count: numberFormat.format(bytesHex.length) }),
      });
    } catch (e) {
      setFeedback({ text: describe(e), error: true });
    } finally {
      setCopying(false);
    }
  }
  function handleGridKeys(e: KeyboardEvent<HTMLDivElement>) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
      e.preventDefault();
      e.stopPropagation();
      findField.current?.focus();
      findField.current?.select();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
      if (selection) {
        e.preventDefault();
        void copy("hex");
      }
      return;
    }
    const step: Record<string, number> = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowUp: -COLS,
      ArrowDown: COLS,
      PageUp: -Math.max(COLS, Math.floor(viewport / ROW_HEIGHT) * COLS),
      PageDown: Math.max(COLS, Math.floor(viewport / ROW_HEIGHT) * COLS),
    };
    if (!(e.key in step) && e.key !== "Home" && e.key !== "End") return;
    if (!size) return;
    e.preventDefault();
    const n = selection?.cursor ?? offset;
    const target =
      e.key === "Home"
        ? e.ctrlKey || e.metaKey
          ? 0
          : n - (n % COLS)
        : e.key === "End"
          ? e.ctrlKey || e.metaKey
            ? size - 1
            : n - (n % COLS) + COLS - 1
          : n + step[e.key];
    select(Math.max(0, Math.min(size - 1, target)), e.shiftKey, true);
  }

  const shown = page?.offset === offset ? page : null;
  const rows = shown ? Math.ceil(shown.hex.length / (COLS * 2)) : 0;
  const rowStart = Math.min(
    rows,
    Math.max(0, Math.floor(scrollTop / ROW_HEIGHT) - 6),
  );
  const rowEnd = Math.min(
    rows,
    rowStart + Math.ceil(viewport / ROW_HEIGHT) + 13,
  );
  const rangeStart = from(selection),
    rangeEnd = to(selection);
  const selectionBytes = rangeEnd - rangeStart + 1;
  const cursor = selection?.cursor;
  const byteOffset = shown && cursor !== undefined ? cursor - shown.offset : -1;
  const currentHex =
    shown && byteOffset >= 0
      ? shown.hex.slice(byteOffset * 2, byteOffset * 2 + 2)
      : "";
  const byteValue = currentHex.length === 2 ? parseInt(currentHex, 16) : null;
  const begin = offset + 1;
  const stop = Math.min(size || 0, offset + PAGE_SIZE);
  const rowClass = (n: number) =>
    "hex-byte" +
    (selection && n >= rangeStart && n <= rangeEnd ? " selected" : "") +
    (cursor === n ? " caret" : "");
  return (
    <section
      className="binary-view hex-workbench"
      aria-label={t("Visualizador hexadecimal")}
    >
      <header className="hex-title">
        <span className="hex-title-glyph">
          <Hash size={17} />
        </span>
        <span className="hex-title-name">
          <strong>{t("Hexadecimal")}</strong>
          <span>{name}</span>
        </span>
        <span className="read-only">{t("Somente leitura")}</span>
        <span className="flex-1" />
        <div className="hex-pages" aria-label={t("Paginação hexadecimal")}>
          <span className="hex-range">
            {size === null
              ? "—"
              : size > 0
                ? t("{from}–{to} / {size} bytes", { from: numberFormat.format(begin), to: numberFormat.format(stop), size: numberFormat.format(size) })
                : t("0 bytes")}
          </span>
          <button
            type="button"
            title={t("Página anterior de bytes")}
            aria-label={t("Página anterior de bytes")}
            disabled={!shown || offset === 0}
            onClick={() => select(offset - PAGE_SIZE, false, true)}
          >
            <ChevronLeft size={16} />
          </button>
          <button
            type="button"
            title={t("Próxima página de bytes")}
            aria-label={t("Próxima página de bytes")}
            disabled={shown?.next_offset == null}
            onClick={() => select(shown!.next_offset!, false, true)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </header>
      <div className="hex-toolbar">
        <form
          className="hex-search-group"
          aria-label={t("Busca em bytes")}
          onSubmit={(e) => {
            e.preventDefault();
            void find("next");
          }}
        >
          <Search size={15} aria-hidden="true" />
          <select
            aria-label={t("Modo de busca")}
            value={mode}
            onChange={(e) => {
              changeQuery("");
              setMode(e.target.value as "hex" | "text");
            }}
          >
            <option value="text">{t("Texto UTF-8")}</option>
            <option value="hex">Hex</option>
          </select>
          <input
            ref={findField}
            aria-label={t("Buscar bytes")}
            value={query}
            maxLength={4096}
            placeholder={mode === "hex" ? "41 42 00" : t("Texto literal")}
            disabled={size === 0}
            onChange={(e) => changeQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && e.shiftKey) {
                e.preventDefault();
                void find("prev");
              }
            }}
          />
          <button
            type="button"
            title={t("Ocorrência anterior (Shift+Enter)")}
            aria-label={t("Ocorrência anterior")}
            disabled={!size || busy}
            onClick={() => void find("prev")}
          >
            <ChevronUp size={15} />
          </button>
          <button
            type="submit"
            title={t("Próxima ocorrência (Enter)")}
            aria-label={t("Próxima ocorrência")}
            disabled={!size || busy}
          >
            <ChevronDown size={15} />
          </button>
          {busy && (
            <button
              type="button"
              title={t("Parar busca")}
              aria-label={t("Parar busca")}
              onClick={cancelSearch}
            >
              <X size={14} />
            </button>
          )}
        </form>
        <form
          className="hex-jump-group"
          aria-label={t("Ir para offset")}
          onSubmit={(e) => {
            e.preventDefault();
            go();
          }}
        >
          <Crosshair size={15} aria-hidden="true" />
          <select
            aria-label={t("Base do offset")}
            value={base}
            onChange={(e) => setBase(Number(e.target.value) as 10 | 16)}
          >
            <option value="16">Hex</option>
            <option value="10">{t("Decimal")}</option>
          </select>
          <input
            aria-label={t("Offset")}
            placeholder={base === 16 ? "0x1000" : "4096"}
            maxLength={20}
            value={jump}
            onChange={(e) => setJump(e.target.value)}
          />
          <button type="submit" aria-label={t("Ir ao offset")} disabled={!size}>
            {t("Ir")}
          </button>
        </form>
        <div className="hex-copy-group">
          <button
            type="button"
            title={t("Copiar hex (Ctrl+C)")}
            disabled={!selection || copying}
            onClick={() => void copy("hex")}
          >
            <Clipboard size={14} /> {t("Copiar hex")}
          </button>
          <button
            type="button"
            title={t("Copiar texto UTF-8")}
            disabled={!selection || copying}
            onClick={() => void copy("text")}
          >
            {t("Copiar texto")}
          </button>
        </div>
      </div>
      {feedback && (
        <div
          className={
            "hex-feedback" + (feedback.error ? " hex-feedback-error" : "")
          }
          role={feedback.error ? "alert" : "status"}
        >
          {feedback.text}
        </div>
      )}
      <div
        className="hex-scroll"
        tabIndex={0}
        aria-label={t("Grade de bytes")}
        ref={scroller}
        onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
        onKeyDown={handleGridKeys}
        onClick={(e) => {
          const frame = (e.target as Element).closest<HTMLElement>(
            "[data-byte-offset]",
          );
          if (!frame?.dataset.byteOffset) return;
          select(Number(frame.dataset.byteOffset), e.shiftKey);
          scroller.current?.focus({ preventScroll: true });
        }}
      >
        {pageError ? (
          <div className="hex-empty" role="alert">
            {pageError}
            <button onClick={() => reload((n) => n + 1)}>{t("Tentar de novo")}</button>
          </div>
        ) : !shown ? (
          <div className="hex-empty">{t("Carregando bytes…")}</div>
        ) : !shown.size ? (
          <div className="hex-empty">{t("Arquivo vazio.")}</div>
        ) : (
          <table className="hex-grid" aria-label={t("Grade hexadecimal e ASCII")}>
            <colgroup>
              <col className="hex-col-offset" />
              {pad.map((i) => (
                <col className="hex-col-byte" key={i} />
              ))}
              <col className="hex-col-ascii" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">{t("Offset")}</th>
                {pad.map((i) => (
                  <th scope="col" key={i}>
                    {i}
                  </th>
                ))}
                <th scope="col">ASCII</th>
              </tr>
            </thead>
            <tbody>
              {rowStart > 0 && (
                <tr aria-hidden="true" className="hex-spacer">
                  <td colSpan={18} style={{ height: rowStart * ROW_HEIGHT }} />
                </tr>
              )}
              {Array.from({ length: rowEnd - rowStart }, (_, k) => {
                const row = rowStart + k,
                  first = shown.offset + row * COLS;
                const values = pad.map((_, col) =>
                  shown.hex.slice(
                    (row * COLS + col) * 2,
                    (row * COLS + col) * 2 + 2,
                  ),
                );
                return (
                  <tr key={row}>
                    <th scope="row">{offsetLabel(first)}</th>
                    {values.map((hex, j) => (
                      <td key={j}>
                        {hex && (
                          <span
                            className={rowClass(first + j)}
                            data-byte-offset={first + j}
                            data-representation="hex"
                            aria-selected={
                              !!selection &&
                              first + j >= rangeStart &&
                              first + j <= rangeEnd
                            }
                          >
                            {hex.toUpperCase()}
                          </span>
                        )}
                      </td>
                    ))}
                    <td className="hex-ascii">
                      <div>
                        {values.map((hex, j) =>
                          hex ? (
                            <span
                              key={j}
                              className={rowClass(first + j)}
                              data-byte-offset={first + j}
                              data-representation="ascii"
                              aria-selected={
                                !!selection &&
                                first + j >= rangeStart &&
                                first + j <= rangeEnd
                              }
                            >
                              {displayASCII(parseInt(hex, 16))}
                            </span>
                          ) : (
                            <span key={j} />
                          ),
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {rowEnd < rows && (
                <tr aria-hidden="true" className="hex-spacer">
                  <td
                    colSpan={18}
                    style={{ height: (rows - rowEnd) * ROW_HEIGHT }}
                  />
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>
      <footer className="hex-status" aria-label={t("Seleção hexadecimal")}>
        {selection ? (
          <>
            <span>
              {t("Offset")} <strong>{offsetLabel(selection.cursor)}</strong>
            </span>
            {byteValue !== null && (
              <span>
                {t("Byte")} <strong>0x{currentHex.toUpperCase()}</strong> · {byteValue}{" "}
                dec · <strong>{displayASCII(byteValue)}</strong>
              </span>
            )}
            {selectionBytes > 1 && (
              <span>
                {t("{count} bytes selecionados", { count: numberFormat.format(selectionBytes) })}
              </span>
            )}
          </>
        ) : (
          <span>{t("Clique em um byte para inspecionar.")}</span>
        )}
        <span className="flex-1" />
        <span>{t("16 bytes por linha")}</span>
      </footer>
    </section>
  );
}

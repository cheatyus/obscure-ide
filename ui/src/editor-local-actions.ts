import type { Tab } from "./bridge";

export type Span = { from: number; to: number };
export type CodeEdit = Span & { insert: string };
export type EditorPick = Span & { cursor: number; text: string };
export type EditorActionTarget = EditorPick & { uid: string; source: string; name: string };

const identifier = /^[\p{ID_Start}$_][\p{ID_Continue}$_\u200c\u200d]*$/u;
const part = /^[\p{ID_Continue}$_\u200c\u200d]$/u;

export function isEditable(tab?: Tab): tab is Tab {
  return !!tab && !tab.hexView && !tab.readonlyMode;
}

export function wordAt(source: string, offset: number): (Span & {text: string}) | null {
  const start = Math.max(0, offset - 240), end = Math.min(source.length, offset + 240);
  for (const match of source.slice(start, end).matchAll(/[\p{ID_Start}$_][\p{ID_Continue}$_\u200c\u200d]*/gu)) {
    const from = start + match.index, to = from + match[0].length;
    if (from <= offset && offset <= to) return {from, to, text:match[0]};
  }
  return null;
}

const isPart = (char: string | undefined) => !!char && part.test(char);
function wholeWord(source: string, start: number, end: number) {
  return !isPart(Array.from(source.slice(Math.max(start - 2, 0), start)).at(-1))
    && !isPart(Array.from(source.slice(end, end + 2))[0]);
}

export function occurrences(source: string, pick: EditorPick): {ranges: Span[]; primary: number} {
  const chosen = pick.from !== pick.to ? pick : wordAt(source, pick.cursor);
  if (!chosen || !chosen.text.trim() || chosen.text.length > 240 || /[\r\n]/.test(chosen.text))
    throw Error("Selecione uma palavra ou um trecho curto de apenas uma linha.");
  const boundary = identifier.test(chosen.text) && wholeWord(source, chosen.from, chosen.to);
  const ranges: Span[] = [];
  let cursor = 0, primary = -1;
  while ((cursor = source.indexOf(chosen.text, cursor)) !== -1) {
    const from = cursor, to = from + chosen.text.length;
    cursor = to;
    if (boundary && !wholeWord(source, from, to)) continue;
    if (ranges.length >= 200) throw Error("Há mais de 200 ocorrências neste arquivo. Selecione um trecho mais específico.");
    if (from === chosen.from) primary = ranges.length;
    ranges.push({from, to});
  }
  return {ranges, primary: Math.max(0, primary)};
}

export const isJson = (name: string) => /\.json$/i.test(name);

/** Validate the grammar, but reuse tokens. No JSON.stringify numeric/key conversion. */
export function formatJson(source: string, tabSize = 2) {
  if (source.length > 512_000) throw Error("A formatação de JSON aceita arquivos de até 512 mil caracteres.");
  try { JSON.parse(source); } catch { throw Error("Corrija o JSON inválido antes de formatar."); }
  const step = " ".repeat(Math.min(8, Math.max(1, Math.floor(tabSize))));
  const tokens = [...source.matchAll(/"(?:\\.|[^"\\])*"|[-0-9][0-9eE.+-]*|true|false|null|[[\]{},:]/g)].map(match => match[0]);
  let depth = 0;
  const lines: string[] = [];
  let line = "";
  const wrap = () => {
    if (line) lines.push(line);
    line = step.repeat(depth);
  };
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i], next = tokens[i + 1];
    if (token === "{" || token === "[") {
      const close = token === "{" ? "}" : "]";
      line += token;
      if (next === close) {
        line += close;
        i++;
      } else {
        if (++depth > 100) throw Error("O documento JSON tem mais de 100 níveis de aninhamento.");
        wrap();
      }
    } else if (token === "}" || token === "]") {
      if (line.trim()) {
        lines.push(line);
        line = "";
      }
      line = step.repeat(--depth) + token;
    } else if (token === ",") {
      line += ",";
      wrap();
    } else {
      line += token === ":" ? ": " : token;
    }
  }
  if (line) lines.push(line);
  return lines.join("\n") + (/\r?\n\s*$/.test(source) ? "\n" : "");
}

export function virtualPath(tab: Tab) {
  const segment = (value: string) => value === "." || value === ".."
    ? value.replaceAll(".", "_") : value.replace(/[/\\\0]/g, "_");
  const file = segment(tab.name);
  if (!tab.workspace) return "/arquivo-avulso/" + segment(tab.uid) + "/" + file;
  return ["/workspace", segment(tab.workspace.id), ...(tab.ancestors || []).map(a => segment(a.name)), file].join("/");
}

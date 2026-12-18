import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, type CSSProperties } from "react";
import { Compartment, EditorState, Prec, type Extension } from "@codemirror/state";
import {
  EditorView,
  keymap,
  lineNumbers,
  highlightActiveLine,
  highlightActiveLineGutter,
  drawSelection,
  highlightSpecialChars,
} from "@codemirror/view";
import {
  defaultKeymap,
  history,
  historyKeymap,
  indentWithTab,
} from "@codemirror/commands";
import {
  search,
  searchKeymap,
  openSearchPanel,
  closeSearchPanel,
  searchPanelOpen,
} from "@codemirror/search";
import {
  indentOnInput,
  indentUnit,
  bracketMatching,
  syntaxHighlighting,
  HighlightStyle,
  StreamLanguage,
} from "@codemirror/language";
import { tags as t } from "@lezer/highlight";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { xml } from "@codemirror/lang-xml";
import { markdown } from "@codemirror/lang-markdown";
import { python } from "@codemirror/lang-python";
import { powerShell } from "@codemirror/legacy-modes/mode/powershell";
import type { Tab } from "../bridge";
import { isMd } from "../bridge";
import { floatingFindPanel } from "./FindPanel";
import "./editor-settings.css";

function batch() {
  return StreamLanguage.define({
    token(s) {
      if (s.sol() && s.match(/^\s*(?:rem\b|::).*/i)) return "comment";
      if (s.match(/^%[^%\s]+%|^%[0-9*]/)) return "variableName";
      if (s.match(/^"(?:[^"]|"")*"/)) return "string";
      if (
        s.match(
          /^(?:@?echo|setlocal|endlocal|set|if|else|for|in|do|call|goto|exit|pushd|popd|pause)\b/i,
        )
      )
        return "keyword";
      s.next();
      return null;
    },
  });
}
function language(name: string): Extension {
  if (isMd(name)) return markdown();
  const ext = name.toLowerCase().split(".").pop();
  switch (ext) {
    case "js":
    case "mjs":
    case "cjs":
    case "jsx":
      return javascript({ jsx: true });
    case "ts":
    case "tsx":
      return javascript({ jsx: ext === "tsx", typescript: true });
    case "json":
    case "jsonc":
      return json();
    case "xml":
    case "html":
    case "xhtml":
    case "svg":
      return xml();
    case "py":
    case "pyw":
      return python();
    case "ps1":
    case "psm1":
    case "psd1":
      return StreamLanguage.define(powerShell);
    case "bat":
    case "cmd":
      return batch();
    default:
      return [];
  }
}
const highlighting = HighlightStyle.define([
  { tag: [t.keyword, t.modifier, t.operatorKeyword], color: "var(--syntax-keyword, #c59bed)" },
  { tag: t.string, color: "var(--syntax-string, #a4c99c)" },
  { tag: [t.number, t.bool, t.null], color: "var(--syntax-number, #deb68e)" },
  { tag: t.comment, color: "var(--syntax-comment, #858998)", fontStyle: "italic" },
  { tag: [t.propertyName, t.attributeName], color: "var(--syntax-property, #9dc7de)" },
  { tag: [t.typeName, t.className, t.tagName], color: "var(--syntax-type, #e7ba90)" },
  { tag: [t.heading, t.strong], color: "var(--syntax-heading, #d8b9ff)", fontWeight: "bold" },
  { tag: t.link, color: "var(--syntax-link, #a7b5ff)" },
  {
    tag: [t.function(t.variableName), t.function(t.propertyName)],
    color: "var(--syntax-function, #c2c8ed)",
  },
]);
function closeFind(view: EditorView): boolean {
  const closed = closeSearchPanel(view);
  if (closed) view.focus();
  return closed;
}
function toggleFind(view: EditorView): boolean {
  return searchPanelOpen(view.state) ? closeFind(view) : openSearchPanel(view);
}

const findKeymap = Prec.highest(
  keymap.of([
    {
      key: "Mod-f",
      run: toggleFind,
      scope: "editor search-panel",
      preventDefault: true,
    },
    { key: "Escape", run: closeFind, scope: "editor search-panel" },
  ]),
);
const searchPhrases = EditorState.phrases.of({
  Find: "Localizar",
  Replace: "Substituir",
  next: "Próximo",
  previous: "Anterior",
  all: "Todos",
  "match case": "Maiúsculas/minúsculas",
  regexp: "Regex",
  "by word": "Palavra inteira",
  replace: "Substituir",
  "replace all": "Substituir todos",
  close: "Fechar busca",
  "current match": "Correspondência atual",
  "on line": "na linha",
});

export type ScopedEditorSettings = {
  wordWrap?: boolean | "on" | "off";
  lineNumbers?: boolean | "on" | "off";
  tabSize?: number;
  fontFamily?: string;
  fontSize?: number;
};

const scopedConfig = new Compartment();
function boundedInteger(value: number | undefined, min: number, max: number) {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.min(max, Math.max(min, Math.round(value))) : undefined;
}

function localFontFamily(value: string | undefined): string | undefined {
  if (typeof value !== "string" || !value.length || value.length > 160) return;
  const familyNames = value.split(",").map(name => name.trim().replace(/^(['"])(.*)\1$/, "$2"));
  if (!familyNames.length || familyNames.length > 8) return;
  // Font settings accept installed family names only: no functions, URLs, or CSS markup.
  if (familyNames.some(name => !/^[\p{L}\p{N} ._-]{1,64}$/u.test(name))) return;
  const families = familyNames.map(name => {
    const lower = name.toLowerCase();
    if (["monospace", "sans-serif", "serif", "system-ui", "ui-monospace"].includes(lower)) return lower;
    return '"' + (lower === "jetbrains mono" ? "JetBrains Mono Variable" : name) + '"';
  });
  return families.join(", ") + ", var(--font-mono)";
}

export interface EditAPI {
  focus(): void;
  find(): void;
  selectedText(): string;
  insert(text: string): void;
  jumpTo(line:number,column?:number):void;
}
interface Props {
  tab: Tab;
  onEdit: (uid: string, text: string) => void;
  onCursor: (a: number, b: number) => void;
  cache: Map<string, EditorState>;
  settings?: ScopedEditorSettings;
}
export const Editor = forwardRef<EditAPI, Props>(function Editor(
  { tab, onEdit, onCursor, cache, settings },
  ref,
) {
  const place = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const callbacks = useRef({ onEdit, onCursor });
  callbacks.current = { onEdit, onCursor };
  const wraps = settings?.wordWrap === true || settings?.wordWrap === "on";
  const numbers = settings?.lineNumbers !== false && settings?.lineNumbers !== "off";
  const tabSize = boundedInteger(settings?.tabSize, 1, 16);
  const family = localFontFamily(settings?.fontFamily);
  const fontSize = boundedInteger(settings?.fontSize, 8, 64);
  const currentOptions = useMemo<Extension[]>(() => [
    ...(wraps ? [EditorView.lineWrapping] : []),
    ...(numbers ? [lineNumbers(), highlightActiveLineGutter()] : []),
    ...(tabSize ? [EditorState.tabSize.of(tabSize), indentUnit.of(" ".repeat(tabSize))] : []),
  ], [numbers, wraps, tabSize]);
  const initialOptions = useRef(currentOptions);
  initialOptions.current = currentOptions;
  const fontOverrides = family || fontSize ? {
    "--obs-scoped-font-family": family,
    "--obs-code-font": fontSize ? fontSize + "px" : undefined,
  } as CSSProperties : undefined;

  useImperativeHandle(
    ref,
    () => ({
      focus: () => view.current?.focus(),
      find: () => {
        if (view.current) toggleFind(view.current);
      },
      selectedText: () => {
        const state = view.current?.state;
        const range = state?.selection.main;
        return range && !range.empty && range.to - range.from <= 4096
          ? state!.doc.sliceString(range.from, range.to) : "";
      },
      jumpTo: (line,column=1) => {
        const v=view.current;
        if(!v)return;
        const row=v.state.doc.line(Math.max(1,Math.min(v.state.doc.lines,Math.floor(line))));
        const pos=Math.min(row.to,row.from+Math.max(0,Math.floor(column)-1));
        v.dispatch({selection:{anchor:pos},effects:EditorView.scrollIntoView(pos,{y:"center"})});
        v.focus();
      },
      insert: (text) => {
        const v = view.current;
        if (v) {
          v.dispatch(v.state.replaceSelection(text));
          v.focus();
        }
      },
    }),
    [],
  );
  useEffect(() => {
    if (!place.current) return;
    const key = tab.uid + "|" + tab.name;
    const prev = cache.get(key);
    const state =
      prev?.doc.toString() === tab.text
        ? prev
        : EditorState.create({
            doc: tab.text,
            extensions: [
              scopedConfig.of(initialOptions.current),
              highlightActiveLine(),
              drawSelection(),
              highlightSpecialChars(),
              history(),
              indentOnInput(),
              bracketMatching(),
              syntaxHighlighting(highlighting),
              language(tab.name),
              search({ top: true }),
              searchPhrases,
              floatingFindPanel,
              findKeymap,
              keymap.of([
                indentWithTab,
                ...defaultKeymap,
                ...historyKeymap,
                ...searchKeymap,
              ]),
              EditorView.contentAttributes.of({
                "aria-label": "Editor de código",
                spellcheck: "false",
                autocapitalize: "off",
              }),
              EditorView.updateListener.of((u) => {
                if (u.docChanged)
                  callbacks.current.onEdit(tab.uid, u.state.doc.toString());
                if (u.docChanged || u.selectionSet) {
                  const head = u.state.selection.main.head,
                    line = u.state.doc.lineAt(head);
                  callbacks.current.onCursor(line.number, head - line.from + 1);
                }
              }),
            ],
          });
    const v = new EditorView({ state, parent: place.current });
    view.current = v;
    v.focus();
    const h = state.selection.main.head,
      l = state.doc.lineAt(h);
    callbacks.current.onCursor(l.number, h - l.from + 1);
    return () => {
      cache.set(key, v.state);
      v.destroy();
      view.current = null;
    };
  }, [tab.uid, tab.name, cache]);
  useEffect(() => {
    const editor = view.current;
    if (editor && scopedConfig.get(editor.state) !== currentOptions) {
      editor.dispatch({ effects: scopedConfig.reconfigure(currentOptions) });
    }
  }, [tab.uid, tab.name, currentOptions]);
  useEffect(() => view.current?.requestMeasure(), [family, fontSize]);
  return <div className="editor-host" data-testid="editor" ref={place}
    data-scoped-font-size={fontSize ? "true" : undefined} style={fontOverrides} />;
});

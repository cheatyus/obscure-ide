import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import { EditorState, Prec, type Extension } from "@codemirror/state";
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
  { tag: [t.keyword, t.modifier, t.operatorKeyword], color: "#c59bed" },
  { tag: t.string, color: "#a4c99c" },
  { tag: [t.number, t.bool, t.null], color: "#deb68e" },
  { tag: t.comment, color: "#858998", fontStyle: "italic" },
  { tag: [t.propertyName, t.attributeName], color: "#9dc7de" },
  { tag: [t.typeName, t.className, t.tagName], color: "#e7ba90" },
  { tag: [t.heading, t.strong], color: "#d8b9ff", fontWeight: "bold" },
  { tag: t.link, color: "#a7b5ff" },
  {
    tag: [t.function(t.variableName), t.function(t.propertyName)],
    color: "#c2c8ed",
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

export interface EditAPI {
  focus(): void;
  find(): void;
  insert(text: string): void;
}
interface Props {
  tab: Tab;
  onEdit: (uid: string, text: string) => void;
  onCursor: (a: number, b: number) => void;
  cache: Map<string, EditorState>;
}
export const Editor = forwardRef<EditAPI, Props>(function Editor(
  { tab, onEdit, onCursor, cache },
  ref,
) {
  const place = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const callbacks = useRef({ onEdit, onCursor });
  callbacks.current = { onEdit, onCursor };
  useImperativeHandle(
    ref,
    () => ({
      focus: () => view.current?.focus(),
      find: () => {
        if (view.current) toggleFind(view.current);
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
              lineNumbers(),
              highlightActiveLineGutter(),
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
  return <div className="editor-host" data-testid="editor" ref={place} />;
});

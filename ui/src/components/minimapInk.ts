import { highlightTree, tagHighlighter, tags as t } from "@lezer/highlight";
import { language, syntaxTree } from "@codemirror/language";
import type { EditorState } from "@codemirror/state";

const palette = {
  keyword: "--syntax-keyword", text: "--gutter", string: "--syntax-string", number: "--syntax-number",
  comment: "--syntax-comment", property: "--syntax-property", type: "--syntax-type",
  function: "--syntax-function", heading: "--syntax-heading", link: "--syntax-link",
  code: "--syntax-string", emphasis: "--syntax-number", quote: "--syntax-comment", fence: "--syntax-type",
} as const;
export type Ink = keyof typeof palette;
const known = (value: string): value is Ink => Object.hasOwn(palette, value);

const themeFallback: Partial<Record<Ink, string>> = {
  keyword: "#ad86cf", string: "#83a77b", number: "#c09960", comment: "#7e8d80",
  heading: "#a48bd0", link: "#799ccc", code: "#96ac74", emphasis: "#b19568", quote: "#849b89",
};
export function minimapPalette(track: HTMLElement) {
  const style = getComputedStyle(track);
  return Object.fromEntries(Object.entries(palette).map(([kind, css]) => [
    kind, style.getPropertyValue(css).trim() || (kind === "text" ? style.color
      : themeFallback[kind as Ink] || style.getPropertyValue("--accent").trim() || style.color),
  ])) as Record<Ink, string>;
}

const highlighter = tagHighlighter([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.bool, t.null], class: "keyword" },
  { tag: [t.string, t.regexp, t.escape], class: "string" },
  { tag: t.number, class: "number" },
  { tag: t.comment, class: "comment" },
  { tag: [t.propertyName, t.attributeName], class: "property" },
  { tag: [t.typeName, t.className, t.tagName], class: "type" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], class: "function" },
  { tag: t.heading, class: "heading" },
  { tag: [t.link, t.url], class: "link" },
  { tag: t.monospace, class: "code" },
  { tag: [t.strong, t.emphasis, t.strikethrough], class: "emphasis" },
  { tag: t.quote, class: "quote" },
]);

const jsWords = /\b(?:async|await|break|case|catch|class|const|continue|def|elif|else|enum|export|extends|false|finally|fn|for|from|function|if|impl|import|in|interface|let|match|new|null|pass|public|return|static|struct|throw|true|try|type|undefined|use|var|while|with|yield)\b/g;
const numbers = /\b(?:0x[\da-f]+|\d+(?:\.\d+)?)\b/gi;
const stringsAndComments = /"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?|\x60(?:\\.|[^\x60\\])*\x60?|\/\/.*|\/\*.*|\#.*$/g;
const mdCode = /\x60+[^\x60]*\x60+/g;
const mdLink = /\[[^\]]{1,88}\]\([^)]{1,88}\)|<https?:\/\/[^>]{1,96}>/g;
const mdEmphasis = /(?:(?:\*\*|__|~~)[^*_~]{1,80}(?:\*\*|__|~~)|(?:\*|_)[^*_]{1,80}(?:\*|_))/g;
const codeLanguage = /^(?:javascript|typescript|jsx|tsx|json|python|rust|cpp|csharp|java|go|sql|css|html|xml|powershell|batch|shell)$/i;

export function minimapInk(state: EditorState) {
  const tree = syntaxTree(state);
  const name = state.facet(language)?.name || "";
  const markdown = name === "markdown";
  let semanticRows = 380;
  return (text: string, from: number): Ink[] => {
    const values = Array<Ink>(text.length).fill("text");
    function apply(kind: Ink, a = 0, b = text.length) {
      for (let i = Math.max(0, a); i < Math.min(text.length, b); i++) values[i] = kind;
    }
    function match(pattern: RegExp, kind: Ink) {
      for (const item of text.matchAll(pattern)) apply(kind, item.index, item.index + item[0].length);
    }
    function lexicalCode(hashComment: boolean) {
      match(jsWords, "keyword");
      match(numbers, "number");
      for (const item of text.matchAll(stringsAndComments)) {
        const first = item[0][0];
        if (first === "#" && !hashComment) continue;
        apply(first === "/" || first === "#" ? "comment" : "string", item.index, item.index + item[0].length);
      }
    }

    let fenced = false;
    if (markdown && from < tree.length) {
      let node: ReturnType<typeof tree.resolveInner> | null = tree.resolveInner(from, 1);
      for (let depth = 0; node && depth < 10; depth++, node = node.parent) {
        if (node.name === "FencedCode" || node.name === "CodeBlock") {
          fenced = true;
          break;
        }
      }
    }
    const fenceMarker = markdown && /^\s{0,3}(?:\x60{3,}|~{3,})/.test(text);
    if (fenceMarker) apply("fence");
    else if (fenced) { apply("code"); lexicalCode(false); }
    else if (markdown) {
      if (/^\s{0,3}#{1,6}(?:\s|$)/.test(text)) apply("heading");
      else if (/^\s{0,3}>/.test(text)) apply("quote");
      match(mdLink, "link");
      match(mdEmphasis, "emphasis");
      match(mdCode, "code");
    } else if (codeLanguage.test(name)) lexicalCode(name.toLowerCase() === "python" || name.toLowerCase() === "powershell");

    if (from < tree.length && semanticRows-- > 0 && !fenceMarker) {
      highlightTree(tree, highlighter, (a, b, names) => {
        const kind = names.split(" ").find(known);
        if (kind && !(fenced && kind === "code")) apply(kind, a - from, b - from);
      }, from, Math.min(tree.length, from + text.length));
    }
    return values;
  };
}

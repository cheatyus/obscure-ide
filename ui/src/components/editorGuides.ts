import { getIndentUnit, syntaxTree } from "@codemirror/language";
import { Decoration, EditorView, ViewPlugin, type DecorationSet, type ViewUpdate } from "@codemirror/view";
import type { Range } from "@codemirror/state";

const scanLimit = 280;
const prefixLimit = 192;
const pairs: Readonly<Record<string, string>> = { "(": ")", "[": "]", "{": "}" };
const delims = "([{)]}";
const maxColors = 4;
const colors = Array.from({ length: maxColors }, (_, i) =>
  Decoration.mark({ class: "obs-bracket-pair obs-bracket-" + i }),
);
type TreeNode = ReturnType<typeof syntaxTree>["topNode"];

function indentation(text: string, tabWidth: number) {
  let columns = 0;
  let i = 0;
  for (; i < text.length && i < prefixLimit; i++) {
    if (text[i] === " ") columns++;
    else if (text[i] === "\t") columns += tabWidth - columns % tabWidth;
    else break;
  }
  return { columns: Math.min(columns, 128), blank: i === text.length };
}

function pairBoundaries(node: TreeNode) {
  const start = node.firstChild;
  const end = node.lastChild;
  if (start && end && start.to - start.from === 1 && end.to - end.from === 1
    && Object.hasOwn(pairs, start.name) && pairs[start.name] === end.name)
    return { start: start.from, end: end.from };
}

function markBrackets(view: EditorView, ranges: Range<Decoration>[]) {
  const doc = view.state.doc;
  const tree = syntaxTree(view.state);
  if (tree.length === 0) return;
  let budget = 600;
  for (const span of view.visibleRanges) {
    if (budget <= 0) return;
    const to = Math.min(span.to, span.from + 24_000);
    tree.iterate({ from: span.from, to, enter(node) {
      if (budget <= 0) return false;
      if (node.to - node.from !== 1 || node.from < span.from || node.to > to
        || node.name.length !== 1 || !delims.includes(node.name)) return;
      const parent = node.node.parent;
      if (!parent || doc.sliceString(node.from, node.to) !== node.name) return;
      const pair = pairBoundaries(parent);
      if (!pair || (pair.start !== node.from && pair.end !== node.from)) return;
      let depth = 0;
      // Measure only verified syntax pairs, not braces in a string or a comment.
      for (let ancestor = parent.parent, n = 0; ancestor && n < 44; ancestor = ancestor.parent, n++) {
        if (pairBoundaries(ancestor)) depth++;
      }
      ranges.push(colors[depth % maxColors].range(node.from, node.to));
      budget--;
    } });
  }
}

function guides(view: EditorView): DecorationSet {
  const ranges: Range<Decoration>[] = [];
  const doc = view.state.doc;
  const unit = Math.max(1, getIndentUnit(view.state));
  const tabWidth = view.state.tabSize;
  const active = doc.lineAt(view.state.selection.main.head);
  const activeColumns = Math.floor(indentation(active.text, tabWidth).columns / unit) * unit;
  let first = active.number;
  let last = active.number;
  if (activeColumns) {
    while (first > 1 && active.number - first < scanLimit) {
      const info = indentation(doc.line(first - 1).text, tabWidth);
      if (!info.blank && info.columns < activeColumns) break;
      first--;
    }
    while (last < doc.lines && last - active.number < scanLimit) {
      const info = indentation(doc.line(last + 1).text, tabWidth);
      if (!info.blank && info.columns < activeColumns) break;
      last++;
    }
  }
  const rendered = new Set<number>();
  for (const span of view.visibleRanges) {
    if (rendered.size >= 420) break;
    const startLine = doc.lineAt(span.from).number;
    const endLine = doc.lineAt(span.to).number;
    for (let number = startLine; number <= endLine && rendered.size < 420; number++) {
      if (rendered.has(number)) continue;
      rendered.add(number);
      const line = doc.line(number);
      const info = indentation(line.text, tabWidth);
      const activeScope = activeColumns > 0 && number >= first && number <= last;
      const columns = info.blank && activeScope
        ? Math.max(activeColumns, info.columns) : Math.floor(info.columns / unit) * unit;
      if (!columns) continue;
      const attributes = {
        class: "obs-indent-guides" + (activeScope ? " obs-active-indent" : ""),
        style: "--obs-guide-width:" + columns + "ch;"
          + "--obs-guide-step:" + unit + "ch;"
          + "--obs-active-guide:" + Math.max(0, activeColumns - unit) + "ch",
      };
      ranges.push(Decoration.line({ attributes }).range(line.from));
    }
  }
  markBrackets(view, ranges);
  return Decoration.set(ranges, true);
}

export const editorGuides = ViewPlugin.fromClass(class {
  decorations: DecorationSet;
  constructor(view: EditorView) {
    this.decorations = guides(view);
  }
  update(update: ViewUpdate) {
    if (update.docChanged || update.viewportChanged || update.selectionSet
      || update.startState.tabSize !== update.state.tabSize
      || getIndentUnit(update.startState) !== getIndentUnit(update.state)
      || syntaxTree(update.startState) !== syntaxTree(update.state)) {
      this.decorations = guides(update.view);
    }
  }
}, { decorations: instance => instance.decorations });

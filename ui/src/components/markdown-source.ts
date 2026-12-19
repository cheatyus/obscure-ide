/** Syntax for editable Markdown. Preview rendering and remote resources are unrelated. */
import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { cppLanguage } from "@codemirror/lang-cpp";
import { cssLanguage } from "@codemirror/lang-css";
import { htmlLanguage } from "@codemirror/lang-html";
import { javascriptLanguage, jsxLanguage, typescriptLanguage, tsxLanguage } from "@codemirror/lang-javascript";
import { jsonLanguage } from "@codemirror/lang-json";
import { pythonLanguage } from "@codemirror/lang-python";
import { xmlLanguage } from "@codemirror/lang-xml";
import { StreamLanguage, type Language } from "@codemirror/language";
import { powerShell } from "@codemirror/legacy-modes/mode/powershell";
import { shell } from "@codemirror/legacy-modes/mode/shell";

const fenced = new Map<string, Language>();
function register(lang: Language, ...names: string[]) {
  for (const name of names) fenced.set(name, lang);
}

register(cppLanguage, "c", "cpp", "c++", "cxx", "cc", "h", "hpp");
register(cssLanguage, "css");
register(htmlLanguage, "html", "htm");
register(xmlLanguage, "xml", "xhtml", "svg");
register(javascriptLanguage, "js", "javascript", "mjs", "cjs", "node");
register(jsxLanguage, "jsx");
register(typescriptLanguage, "ts", "typescript", "cts", "mts");
register(tsxLanguage, "tsx");
register(jsonLanguage, "json");
register(pythonLanguage, "py", "python", "python3");
register(StreamLanguage.define(powerShell), "ps1", "ps", "powershell", "pwsh");
register(StreamLanguage.define(shell), "sh", "bash", "zsh", "shell");
register(markdownLanguage, "md", "markdown");

// Lezer owns fence boundaries (including nested lists, longer fences and ~~~).
// Look up local parsers only. Missing/unknown info is deliberately plain code.
export const markdownSource = markdown({
  base: markdownLanguage,
  codeLanguages: info => fenced.get(info.toLowerCase()) ?? null,
});

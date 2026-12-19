/** Editable Markdown, with the same locally bundled modes used by source tabs. */
import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { languageForFence } from "./editor-languages";

export const markdownSource = markdown({
  base: markdownLanguage,
  codeLanguages: info => /^(?:md|markdown)$/i.test(info) ? markdownLanguage : languageForFence(info),
});

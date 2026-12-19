/// <reference types="vite/client" />
// TypeScript's own diagnostic keys (not translated editor text). Dynamic imports are
// bundled as local Vite JS assets, so the native host never serves arbitrary JSON.
import type { Locale } from "./i18n";
export type SemanticMessages = Record<string,string>;
const loaders = {
  "pt-BR": () => import("typescript/lib/pt-br/diagnosticMessages.generated.json?raw"),
  fr: () => import("typescript/lib/fr/diagnosticMessages.generated.json?raw"),
  it: () => import("typescript/lib/it/diagnosticMessages.generated.json?raw"),
  ru: () => import("typescript/lib/ru/diagnosticMessages.generated.json?raw"),
};
export async function loadSemanticMessages(locale: Locale): Promise<SemanticMessages | undefined> {
  return locale === "en" ? undefined : JSON.parse((await loaders[locale]()).default);
}

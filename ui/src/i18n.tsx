import { createContext, useContext, useLayoutEffect, useMemo, type ReactNode } from "react";
import { appLabels } from "./i18n/app";
import { agentChatLabels } from "./i18n/agent-chat";
import { menuLabels } from "./i18n/menus";
import { panelLabels } from "./i18n/panels";
import { preferenceLabels } from "./i18n/preferences";
import { workbenchLabels } from "./i18n/workbench";

export const localeOptions = [
  { id: "pt-BR", label: "Português (Brasil)" },
  { id: "en", label: "English" },
  { id: "ru", label: "Русский" },
  { id: "it", label: "Italiano" },
  { id: "fr", label: "Français" },
] as const;
export type Locale = typeof localeOptions[number]["id"];
export type TranslationArgs = Readonly<Record<string, string | number>>;
export type Translate = (source: string, args?: TranslationArgs) => string;
const indices = { en: 0, fr: 1, it: 2, ru: 3 } as const;
export const isLocale = (v:unknown): v is Locale => localeOptions.some(o => o.id === v);
type Phrases = Readonly<Record<string, readonly [string,string,string,string]>>;
const catalogs: Phrases[] = [preferenceLabels, workbenchLabels, panelLabels, appLabels, menuLabels, agentChatLabels];

// Catalog entries are developer-owned literals; substitutions are inserted once
// as React text. No lookup of paths, filenames, source, console output or user names.
export function translate(locale:Locale, source:string, args?:TranslationArgs):string {
  let result = source;
  if (locale !== "pt-BR" && Object.hasOwn(indices,locale)) {
    for (const map of catalogs) {
      if (!Object.hasOwn(map,source)) continue;
      result = map[source][indices[locale]] || source;
      break;
    }
  }
  return args ? result.replace(/\{([a-zA-Z][\w-]*)\}/g, (whole,key:string) =>
    Object.hasOwn(args,key) ? String(args[key]) : whole) : result;
}

const LanguageContext = createContext<Locale>("pt-BR");
export function I18nProvider({locale,children}: {locale:Locale;children:ReactNode}) {
  useLayoutEffect(() => { document.documentElement.lang = locale; },[locale]);
  return <LanguageContext.Provider value={locale}>{children}</LanguageContext.Provider>;
}
export function useI18n() {
  const locale=useContext(LanguageContext);
  return useMemo(() => ({ locale, t: ((source,args) => translate(locale,source,args)) as Translate }),[locale]);
}

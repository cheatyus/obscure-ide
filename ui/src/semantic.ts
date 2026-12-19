import { loadSemanticMessages } from "./semantic-locale";
import { translate, type Locale } from "./i18n";
import {supportsSemantic, type SemanticDoc, type SemanticRequest, type SemanticResult,
  type SemanticSpan, type SemanticLocation, type SemanticEdits, type SemanticFormat,
  type SemanticRefactor, type SemanticCallNode, type SemanticFix} from "./semantic-model";
export type {SemanticDoc, SemanticSpan, SemanticLocation, SemanticEdits, SemanticRefactor, SemanticCall, SemanticCallNode, SemanticFix} from "./semantic-model";

let worker: Worker | null = null;
let nextId = 0;
let currentLocale: Locale = "en";
let workerReady: Promise<void> | undefined;
// TypeScript stores diagnostic localization globally per realm. Each worker serves
// exactly one language, even when different windows analyze at the same time.
export function setSemanticLocale(locale: Locale) {
  if (locale === currentLocale) return;
  currentLocale = locale;
  release("O idioma mudou. Execute a ação novamente.");
}
let idleTimer: number | undefined;
const pending = new Map<number, {resolve(result: SemanticResult):void; reject(error: Error):void; timer:number}>();

function release(reason: string) {
  window.clearTimeout(idleTimer);
  idleTimer = undefined;
  worker?.terminate();
  worker = null;
  workerReady = undefined;
  for (const record of pending.values()) {
    window.clearTimeout(record.timer);
    record.reject(Error(translate(currentLocale,reason)));
  }
  pending.clear();
}

function runtime() {
  if (worker) return worker;
  worker = new Worker(new URL("./semantic.worker.ts", import.meta.url), { type: "module" });
  const instance = worker;
  workerReady = loadSemanticMessages(currentLocale).then(messages => {
    if (worker === instance) instance.postMessage({kind:"initialize", messages});
  });
  worker.onerror = () => release("Não foi possível iniciar o analisador local de JavaScript/TypeScript.");
  worker.onmessageerror = () => release("Não foi possível ler a resposta do analisador local.");
  worker.onmessage = ({data}: MessageEvent<{id:number;ok:boolean;data?:SemanticResult;error?:string}>) => {
    const record = pending.get(data.id);
    if (!record) return;
    pending.delete(data.id);
    window.clearTimeout(record.timer);
    if (data.ok && data.data) record.resolve(data.data);
    else record.reject(Error(translate(currentLocale, data.error || "A análise local não retornou um resultado.")));
    if (!pending.size) idleTimer = window.setTimeout(() => release("Analisador local em repouso."), 60_000);
  };
  return worker;
}

async function ask<T extends SemanticResult>(request: SemanticRequest): Promise<T> {
  if (pending.size >= 4) throw Error(translate(currentLocale, "Aguarde a análise das ações anteriores."));
  // Filter before cloning. The worker checks the same effective limits again.
  const docs = request.docs.filter(doc=>supportsSemantic(doc.name));
  if (docs.length>48 || docs.some(doc=>doc.text.length>300000) || docs.reduce((n,d)=>n+d.text.length,0)>1000000)
    throw Error(translate(currentLocale, "Abra menos arquivos JS/TS ou arquivos menores para usar a análise local."));
  if (!docs.some(doc=>doc.id===request.current))
    throw Error(translate(currentLocale, "Esta ação está disponível apenas para JavaScript/TypeScript em arquivos abertos."));
  window.clearTimeout(idleTimer);
  idleTimer = undefined;
  const instance = runtime(), id = ++nextId;
  try { await workerReady; }
  catch (error) { if (worker === instance) release("Não foi possível carregar o idioma da análise local."); throw Error(translate(currentLocale, "Não foi possível carregar o idioma da análise local.")); }
  if (instance !== worker) throw Error(translate(currentLocale, "O idioma mudou. Execute a ação novamente."));
  if (pending.size >= 4) throw Error(translate(currentLocale, "Aguarde a análise das ações anteriores."));
  return new Promise<SemanticResult>((resolve,reject) => {
    const timer = window.setTimeout(() => release("A análise local excedeu o tempo limite. Tente em menos abas."), 18000);
    pending.set(id,{resolve,reject,timer});
    try { instance.postMessage({id,request:{...request,docs}}); }
    catch(err) { pending.delete(id); window.clearTimeout(timer); reject(err); }
  }) as Promise<T>;
}

export const semantic = {
  supports: supportsSemantic,
  definition: (docs:SemanticDoc[], current:string, offset:number) => ask<SemanticLocation[]>({operation:"definition",docs,current,offset}),
  references: (docs:SemanticDoc[], current:string, offset:number) => ask<SemanticLocation[]>({operation:"references",docs,current,offset}),
  typeDefinition: (docs:SemanticDoc[], current:string, offset:number) => ask<SemanticLocation[]>({operation:"typeDefinition",docs,current,offset}),
  implementations: (docs:SemanticDoc[], current:string, offset:number) => ask<SemanticLocation[]>({operation:"implementations",docs,current,offset}),
  calls: (docs:SemanticDoc[], current:string, offset:number) => ask<SemanticCallNode[]>({operation:"calls",docs,current,offset}),
  codeFixes: (docs:SemanticDoc[], current:string, range:SemanticSpan, options?:SemanticFormat) => ask<SemanticFix[]>({operation:"codeFixes",docs,current,range,options}),
  rename: (docs:SemanticDoc[], current:string, offset:number, newName:string) => ask<SemanticEdits[]>({operation:"rename",docs,current,offset,newName}),
  format: (docs:SemanticDoc[], current:string, options?:SemanticFormat) => ask<SemanticEdits[]>({operation:"format",docs,current,options}),
  refactors: (docs:SemanticDoc[], current:string, range:SemanticSpan) => ask<SemanticRefactor[]>({operation:"refactors",docs,current,range}),
  refactor: (docs:SemanticDoc[], current:string, range:SemanticSpan, refactor:string, action:string) => ask<SemanticEdits[]>({operation:"refactor",docs,current,range,refactor,action}),
};

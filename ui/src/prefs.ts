import {useCallback, useEffect, useRef, useState} from "react";
import {isLocale, translate, type Locale, type TranslationArgs} from "./i18n";
import {watchDesktopApi} from "./desktop-ready";
import {cleanExplorerRoots, cleanExplorerSections, explorerSections, type ExplorerRootOrders, type ExplorerSectionId} from "./explorer-layout";
import {cleanToolLayout, resetToolLayout, type ToolLayout} from "./tool-layout";
import {cleanWorkbenchLayout, defaultWorkbenchLayout, type WorkbenchLayout} from "./workbench-layout";
import {parseLayoutGeometry, type EditorGridGeometry} from "./editor-layout-tree";

export const commands = {
  newFile: ["Novo arquivo de texto", "Ctrl+N"], openFile: ["Abrir arquivo", "Ctrl+O"],
  openFolder: ["Abrir pasta", "Ctrl+Shift+O"], save: ["Salvar", "Ctrl+S"],
  saveAs: ["Salvar como", "Ctrl+Shift+S"], closeEditor: ["Fechar editor", "Ctrl+W"],
  palette: ["Paleta de comandos", "Ctrl+Shift+P"], primarySidebar: ["Alternar barra principal", "Ctrl+B"],
  panel: ["Alternar painel inferior", "Ctrl+J"], settings: ["Abrir configurações", "Ctrl+,"],
} as const;
export type CommandId = keyof typeof commands;
export type Bindings = Record<CommandId,string>;
export const defaultBindings = Object.fromEntries(Object.entries(commands).map(([id,[, combo]])=>[id,combo])) as Bindings;
export const terminalProfiles = [
  {id:"cmd",label:"Prompt de Comando"},
  {id:"powershell",label:"PowerShell"},
  {id:"python",label:"Python"},
  {id:"node",label:"Node.js"},
] as const;
export type TerminalProfileId = typeof terminalProfiles[number]["id"];
export const isTerminalProfile = (id:unknown): id is TerminalProfileId =>
  terminalProfiles.some(profile => profile.id === id);

export type Settings = {
  locale:Locale;
  density:"compact"|"comfortable"; fontSize:number; uiZoom:number; autoSave:boolean;
  primarySidebar:boolean; secondarySidebar:boolean; panel:boolean; theme:string; terminalDefaultProfile:TerminalProfileId; minimap:boolean;
  layout:WorkbenchLayout;
  toolLayout:ToolLayout;
  editorLayout:EditorGridGeometry|null;
  explorerSections:ExplorerSectionId[]; explorerRoots:ExplorerRootOrders;
};
export const defaults:Settings={locale:"pt-BR",density:"compact",fontSize:13,uiZoom:100,autoSave:false,primarySidebar:true,secondarySidebar:false,panel:false,theme:"builtin",terminalDefaultProfile:"cmd",minimap:true,layout:{...defaultWorkbenchLayout},toolLayout:resetToolLayout(),editorLayout:null,explorerSections:[...explorerSections],explorerRoots:{}};
const baseName="Padrão", localKey="obscure.preferences.v1";
type Profile={settings:Settings;bindings:Bindings};
type Store={version:1;activeProfile:string;profiles:Record<string,Profile>};
const fresh=():Store=>({version:1,activeProfile:baseName,profiles:{[baseName]:{settings:{...defaults},bindings:{...defaultBindings}}}});
const object=(v:unknown): v is Record<string,unknown>=>!!v&&typeof v==="object"&&!Array.isArray(v);
const clamp=(v:unknown,init:number,min:number,max:number)=> typeof v==="number" && Number.isFinite(v)?Math.round(Math.min(max,Math.max(v,min))):init;
export const validName=(name:string)=>name===name.trim()&&name.length>=1&&name.length<=40&&!/[\u0000-\u001f\u007f]/.test(name)&&!Object.hasOwn(Object.prototype,name)&&name!=="prototype";
const cleanSettings=(data:unknown):Settings=>{
  const s=object(data)?data:{};
  return {locale:isLocale(s.locale)?s.locale:"pt-BR",density:s.density==="comfortable"?"comfortable":"compact",
    fontSize:clamp(s.fontSize,defaults.fontSize,10,24),uiZoom:clamp(s.uiZoom,100,80,150),
    autoSave:s.autoSave===true,primarySidebar:s.primarySidebar!==false,secondarySidebar:s.secondarySidebar===true,panel:s.panel===true,
    layout:cleanWorkbenchLayout(s.layout),
    toolLayout:cleanToolLayout(s.toolLayout),
    editorLayout:parseLayoutGeometry(s.editorLayout),
    minimap:s.minimap!==false,terminalDefaultProfile:isTerminalProfile(s.terminalDefaultProfile)?s.terminalDefaultProfile:defaults.terminalDefaultProfile,
    explorerSections:cleanExplorerSections(s.explorerSections),explorerRoots:cleanExplorerRoots(s.explorerRoots),
    theme:typeof s.theme==="string"&&s.theme.length>0&&s.theme.length<=200?s.theme:"builtin"};
};
export const fixedShortcuts:Record<string,string>={
  "Ctrl+F":"Localizar no arquivo","Ctrl+Shift+N":"Nova janela","Ctrl+Shift+M":"Prévia Markdown","Ctrl+Tab":"Próxima aba","Ctrl+Shift+Tab":"Aba anterior",
  "Alt+ArrowLeft":"Voltar","Alt+ArrowRight":"Avançar","Ctrl+C":"Copiar","Ctrl+X":"Recortar","Ctrl+V":"Colar",
  "Ctrl+Z":"Desfazer","Ctrl+Y":"Refazer","Ctrl+Shift+Z":"Refazer","Ctrl+A":"Selecionar tudo",
};
const safeCombo=(v:unknown):v is string=>typeof v==="string"&&/^(?:Ctrl\+(?:Shift\+)?|Alt\+Shift\+)(?:[A-Z0-9,.;]|F(?:[1-9]|1[0-2]))$/.test(v)&&!(v in fixedShortcuts);
// Limit combinations to intended editor gestures. Never capture plain typing, IME, or AltGr.
export function comboOf(e:Pick<KeyboardEvent,"key"|"ctrlKey"|"metaKey"|"shiftKey"|"altKey">&Partial<Pick<KeyboardEvent,"isComposing"|"getModifierState">>):string|null{
  if(e.isComposing||e.getModifierState?.("AltGraph")||e.metaKey||(e.altKey&&e.ctrlKey))return null;
  const combo=[e.ctrlKey?"Ctrl":"",e.altKey?"Alt":"",e.shiftKey?"Shift":"",e.key.toUpperCase()].filter(Boolean).join("+");
  return safeCombo(combo)?combo:null;
}
export function matchCommand(e:KeyboardEvent,bindings:Bindings):CommandId|null{
  const combo=comboOf(e);
  return combo?Object.keys(commands).find(k=>bindings[k as CommandId]===combo) as CommandId||null:null;
}
function cleanBindings(value:unknown):Bindings{
  const b={...defaultBindings};
  if (!object(value))return b;
  for(const k of Object.keys(b) as CommandId[]) if(safeCombo(value[k]))b[k]=value[k] as string;
  // A malformed or conflicting on-disk map never silently steals another command.
  return new Set(Object.values(b)).size===Object.keys(b).length?b:{...defaultBindings};
}
export function parseStore(value:unknown):Store{
  const empty=fresh();
  if (!object(value)||value.version!==1||!object(value.profiles)) return empty;
  const clean=Object.create(null) as Record<string,Profile>;
  for(const [name,raw] of Object.entries(value.profiles).slice(0,12)){
    if(!validName(name)||!object(raw))continue;
    clean[name]={settings:cleanSettings(raw.settings),bindings:cleanBindings(raw.bindings)};
  }
  if(!clean[baseName]){
    if(Object.keys(clean).length===12)delete clean[Object.keys(clean)[11]];
    clean[baseName]=empty.profiles[baseName];
  }
  const active=typeof value.activeProfile==="string"&&Object.hasOwn(clean,value.activeProfile)?value.activeProfile:baseName;
  return {version:1,activeProfile:active,profiles:clean};
}
export function applyPreferences(settings:Settings){
  const root=document.documentElement; root.dataset.density=settings.density;
  root.style.setProperty("--obs-ui-scale",String(settings.uiZoom/100));
  root.style.setProperty("--obs-code-font",settings.fontSize+"px");
}
type Api={load_preferences():Promise<unknown>;save_preferences(v:Store,expected_revision?:number):Promise<unknown>};
const nativeApi=()=>window.pywebview?.api as unknown as Partial<Api>|undefined;
function unwrap(reply:unknown,locale:Locale){
  if(object(reply)&&typeof reply.ok==="boolean"){
    if(!reply.ok)throw Error(String(reply.error||translate(locale,"Falha ao acessar as preferências.")));
    return reply.data;
  }
  return reply;
}
function errText(e:unknown){return e instanceof Error?e.message:String(e);}
export function usePreferences(){
  const [store,setStore]=useState<Store>(fresh), [ready,setReady]=useState(false),[error,setError]=useState("");
  const state=useRef(store), writable=useRef(false),diskRevision=useRef(0), revision=useRef(0), queue=useRef(Promise.resolve());
  const localeNow=()=>state.current.profiles[state.current.activeProfile].settings.locale;
  const message=(source:string,args?:TranslationArgs)=>translate(localeNow(),source,args);
  useEffect(()=>{
    let abandoned=false;
    const hydrate=async(native?:Api)=>{
      try{
        const value=native?unwrap(await native.load_preferences(),localeNow()):JSON.parse(localStorage.getItem(localKey)||"null");
        if(!abandoned){
          const loaded=parseStore(value);
          diskRevision.current=object(value)&&typeof value.revision==="number"?value.revision:0;
          state.current=loaded;setStore(loaded);writable.current=true;setReady(true);setError("");
        }
      }catch(e){
        if(!abandoned){setError(message("Preferências não carregadas: {error}",{error:errText(e)}));setReady(false);}
      }
    };
    const dev=!nativeApi()&&(import.meta as unknown as {env?:{DEV?:boolean}}).env?.DEV;
    if(dev)void hydrate();
    const stop=dev ? ()=>{} : watchDesktopApi(["load_preferences","save_preferences"], api=>{
      void hydrate(api as unknown as Api);
    },()=>{
      if(!abandoned)setError(message("Aguardando a conexão com o aplicativo."));
    });
    return ()=>{abandoned=true;writable.current=false;stop();};
  },[]);
  const commit=useCallback((change:(old:Store)=>Store)=>{
    if(!writable.current)throw Error(message("Aguarde o carregamento das configurações."));
    const next=change(state.current);
    const seq=++revision.current;state.current=next;setStore(next);
    queue.current=queue.current.catch(()=>{}).then(async()=>{
      if(seq!==revision.current)return;
      try{
        const api=nativeApi();
        if(api?.save_preferences){
          const answer=unwrap(await api.save_preferences(next,diskRevision.current),localeNow());
          diskRevision.current=object(answer)&&typeof answer.revision==="number"?answer.revision:diskRevision.current+1;
        }
        else if(!api&&(import.meta as unknown as {env?:{DEV?:boolean}}).env?.DEV)localStorage.setItem(localKey,JSON.stringify(next));
        else throw Error(message("Armazenamento de preferências indisponível."));
        if(seq===revision.current)setError("");
      }catch(e){
        // Invalidate pending snapshots too: none of them was derived from the
        // externally modified document. A later keystroke must not overwrite it.
        ++revision.current;
        writable.current=false;setReady(false);
        let reloaded=false;
        const api=nativeApi();
        if(api?.load_preferences){
          try {
            const result=unwrap(await api.load_preferences(),localeNow());
            if(object(result)&&typeof result.revision==="number"){
              diskRevision.current=result.revision;
              const latest=parseStore(result);state.current=latest;setStore(latest);reloaded=true;writable.current=true;setReady(true);
            }
          }catch{/* Keep the original storage error visible. */}
        }
        setError(message(reloaded?"Alteração não salva. Recarreguei as preferências: {error}":"Não foi possível salvar as preferências: {error}",{error:errText(e)}));
      }
    });
  },[]);
  const modifyProfile=(fn:(p:Profile)=>Profile)=>commit(s=>({...s,profiles:{...s.profiles,[s.activeProfile]:fn(s.profiles[s.activeProfile])}}));
  const update=(patch:Partial<Settings>)=>modifyProfile(p=>({...p,settings:cleanSettings({...p.settings,...patch})}));
  const setLayout=(patch:Partial<WorkbenchLayout>)=>modifyProfile(p=>({...p,settings:{
    ...p.settings,layout:cleanWorkbenchLayout({...p.settings.layout,...patch}),
  }}));
  const setBinding=(cmd:CommandId,combo:string)=>modifyProfile(p=>{
    if(!safeCombo(combo))throw Error(message("Use Ctrl ou Ctrl+Shift com uma letra, número ou tecla F. Atalhos de edição são reservados."));
    const collision=Object.entries(p.bindings).find(([id,key])=>id!==cmd&&key===combo);
    if(collision)throw Error(message("{shortcut} já está em uso por “{command}”.",{shortcut:combo,command:message(commands[collision[0] as CommandId][0])}));
    return {...p,bindings:{...p.bindings,[cmd]:combo}};
  });
  const createProfile=(raw:string)=>commit(s=>{
    const name=raw.trim();if(!validName(name))throw Error(message("Informe um nome válido com até 40 caracteres."));
    if(Object.keys(s.profiles).some(k=>k.toLowerCase()===name.toLowerCase()))throw Error(message("Já existe um perfil com esse nome."));
    if(Object.keys(s.profiles).length>=12)throw Error(message("O limite é de 12 perfis."));
    return {...s,activeProfile:name,profiles:{...s.profiles,[name]:structuredClone(s.profiles[s.activeProfile])}};
  });
  const selectProfile=(name:string)=>commit(s=>{if(!Object.hasOwn(s.profiles,name))throw Error(message("Perfil não encontrado."));return {...s,activeProfile:name};});
  const deleteProfile=(name:string)=>commit(s=>{
    if(name===baseName)throw Error(message("O perfil padrão não pode ser excluído."));
    const profiles={...s.profiles};delete profiles[name];return {...s,profiles,activeProfile:s.activeProfile===name?baseName:s.activeProfile};
  });
  const {settings,bindings}=store.profiles[store.activeProfile];
  useEffect(()=>{
    applyPreferences(settings);
    if(ready)document.documentElement.dataset.obscurePreferences="true";
    else delete document.documentElement.dataset.obscurePreferences;
    return ()=>{delete document.documentElement.dataset.obscurePreferences;};
  },[ready,settings]);
  const resetBindings=()=>modifyProfile(p=>({...p,bindings:{...defaultBindings}}));
  return {ready,error,settings,update,setLayout,bindings,setBinding,resetBindings,profiles:Object.keys(store.profiles),activeProfile:store.activeProfile,selectProfile,createProfile,deleteProfile};
}
export type Prefs=ReturnType<typeof usePreferences>;

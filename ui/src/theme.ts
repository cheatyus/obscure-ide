import themes from "./assets/themes/builtins.json";
import dracula from "./assets/themes/dracula.json";
import "./theme-surfaces.css";
import "./theme-selection.css";
import "./theme-motion.css";

type Colors = Record<string,string>;
type Mode = "dark"|"light"|"contrast";
const options = [...themes, dracula] as unknown as {id:string;label:string;mode:Mode;colors:Colors}[];
export const builtinThemes = options.map(({id,label,mode})=>({id,label,mode}));
export const builtinThemeColors = (id:string) => options.find(theme=>theme.id===id)?.colors;

function normal(value:unknown) {
  if(typeof value!=="string")return null;
  if (/^#[0-9a-f]{3}$/i.test(value)) return "#"+value.slice(1).split("").map(x=>x+x).join("");
  if (/^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(value)) return value;
  return null;
}
const rgb = (hex:string) => [1,3,5].map(i=>Number.parseInt(hex.slice(i,i+2),16));
const lum = (hex:string) => rgb(hex).reduce((sum,v,i)=>sum+[.2126,.7152,.0722][i]*(v/255<=.04045?v/3294.6:((v/255+.055)/1.055)**2.4),0);
const ratio = (a:string,b:string) => (Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05);
function blend(a:string,b:string,amount:number){
  const y=rgb(b);
  return "#"+rgb(a).map((v,i)=>Math.round(v*(1-amount)+y[i]*amount).toString(16).padStart(2,"0")).join("");
}
function legible(a:string,b:string,target=4.5){
  const anchor=ratio("#000000",b)>ratio("#ffffff",b)?"#000000":"#ffffff";
  let result=a;
  for(let i=0; i<20 && ratio(result,b)<target;i++)result=blend(a,anchor,(i+1)/20);
  return result.slice(0,7);
}
// CodeMirror draws its selection behind syntax spans: it needs a distinct
// tint that can share a readable foreground with unselected editor content.
function editorSelection(editor:string, accent:string, preferred:string, target:number) {
  const anchor=ratio("#000000",editor)>ratio("#ffffff",editor)?"#000000":"#ffffff";
  const alpha=preferred.length===9?Number.parseInt(preferred.slice(7),16)/255:1;
  const official=blend(editor,preferred,alpha);
  const foreground=(c:string,bg:string)=> {
    for(let i=0;i<=24;i++){
      const candidate=blend(c,anchor,i/24);
      if(ratio(candidate,editor)>=target && ratio(candidate,bg)>=target)return candidate;
    }
    return anchor;
  };
  const candidates=[official,...[.32,.39,.46,.54,.62,.71,.80].map(n=>blend(editor,accent,n))];
  const readable=candidates.filter(c=>ratio(c,anchor)>=target);
  const active=readable.find(c=>ratio(c,editor)>=(target===7?1.7:1.42))
    || readable.sort((a,b)=>ratio(b,editor)-ratio(a,editor))[0]
    || editor;
  const inactive=blend(editor,active,.62);
  return {active,inactive,foreground:(c:string)=>foreground(c,active)};
}
const syntaxDark={keyword:"#c59bed",string:"#a4c99c",number:"#deb68e",comment:"#858998",property:"#9dc7de",type:"#e7ba90",heading:"#d8b9ff",link:"#a7b5ff",function:"#c2c8ed"};
const syntaxLight={keyword:"#743999",string:"#285f2c",number:"#8a410c",comment:"#52626e",property:"#245d79",type:"#854213",heading:"#6536a3",link:"#214da4",function:"#30458d"};

export function applyTheme(colors:Colors|null){
  const theme=colors || builtinThemeColors("builtin") || {};
  const value=(k:string,fallback:string)=>normal(theme[k])||fallback;
  const editor=value("editor.background","#1c1c21").slice(0,7);
  const light=lum(editor)>.35;
  const high=theme["obscure.contrast"]==="high";
  const target=high?7:4.5;
  const txt=legible(value("editor.foreground",light?"#24232a":"#e2e0ea"),editor,target);
  const accent=legible(value("textLink.foreground",value("focusBorder",light?"#315a9d":"#3794ff")),editor,high?7:4.5);
  const shade=(bg:string,p:number)=>blend(bg,light?"#000000":"#ffffff",p);
  const side=value("sideBar.background",shade(editor,.055));
  const menu=value("menu.background",value("editorWidget.background",shade(editor,.08)));
  const top=value("titleBar.activeBackground",shade(editor,.045));
  const status=value("statusBar.background",top);
  const panel=value("panel.background",editor);
  const active=value("tab.activeBackground",shade(editor,.09));
  const selected=blend(editor,accent,light?.16:.22);
  const range=editorSelection(editor,accent,value("editor.selectionBackground",selected),target);
  const selection=range.active;
  // Composite VS Code's optional alpha colors against the actual canvas.
  const onEditor=(color:string)=>color.length===9 ? blend(editor,color,parseInt(color.slice(7),16)/255) : color;
  const codeText=range.foreground(txt);
  const syntax=Object.fromEntries(Object.entries(light?syntaxLight:syntaxDark)
    .map(([k,v])=>[k,range.foreground(value("syntax."+k,v))]));
  const ink=[codeText,...Object.values(syntax)];
  const customInactive=onEditor(value("editor.inactiveSelectionBackground",range.inactive));
  // An imported theme can use an opaque white selection on dark (or vice
  // versa). Prefer its exact inactive color, but never erase the actual code.
  const inactive=([customInactive,...[.8,.6,.4,.2].map(p=>blend(editor,customInactive,p)),range.inactive,editor]
    .find(bg=>ink.every(fg=>ratio(fg,bg)>=target)) ?? range.inactive).toLowerCase();
  // Independent Find colors: the active result has a definite edge, while
  // other occurrences use a quieter fill that doesn't obscure the spelling.
  const findCurrent=onEditor(value("editor.findMatchBackground",light?"#e9a43977":"#cf8c2480"));
  const findOther=onEditor(value("editor.findMatchHighlightBackground",light?"#e9a43945":"#cf8c243f"));
  const selectEdge=legible(accent,editor,high?7:3);
  const menuHover=blend(menu,accent,light?.14:.25);
  const themeChoice=blend(menu,accent,light?.18:.29);
  const field=value("input.background",shade(menu,.035));
  const check=legible(accent,field,3);
  const focus=legible(value("focusBorder",accent),field,high?4.5:3);
  const line=value("contrastBorder","#"+(light?"000000":"ffffff")+(high?"a0":light?"30":"28"));
  const muted=legible(value("descriptionForeground",light?"#545767":"#a6a3b3"),editor,target);
  const marked=legible(value("errorForeground",light?"#ab202b":"#f6a3ad"),menu);
  const statusText=legible(value("statusBar.foreground",txt),status,target);
  const error=legible(value("editorError.foreground",marked),editor,target);
  const warning=legible(value("editorWarning.foreground",light?"#8c4600":"#e6bb72"),editor,target);
  const success=legible(value("editorGutter.addedBackground",light?"#226138":"#93cba0"),editor,target);
  const info=legible(value("editorInfo.foreground",accent),editor,target);
  const button=value("button.background",accent);
  const buttonHover=value("button.hoverBackground",shade(button,.09));
  const vars: Record<string,string>={
    "--bg":top,"--editor":editor,"--rail":value("activityBar.background",top),"--sidebar":side,
    "--text":txt,"--muted":muted,"--dim":muted,"--accent":accent,"--accent-bold":accent,
    "--line":line,"--hover":light?"#00000012":"#ffffff13",
    "--shadow":light?"#00000033":"#00000099",
    "--scrim":light?"#10151e55":"#00000065",
    "--shell":top,"--soft-accent":blend(editor,accent,light?.11:.14),
    "--theme-error":error,"--theme-warning":warning,"--theme-success":success,"--theme-info":info,
    "--theme-error-soft":blend(editor,error,.13),"--theme-success-soft":blend(editor,success,.15),
    "--theme-warning-soft":blend(editor,warning,.13),
    "--brand-face":accent,"--brand-core":editor,"--window-close":light?"#b42133":"#b52c3b",
    "--tab":value("tab.inactiveBackground",top),"--active-tab":active,
    "--select":selection,
    "--selection-text":range.foreground(txt),
    "--code-select-inactive":inactive,"--code-select-edge":selectEdge,
    "--code-text":codeText,
    "--find-current-bg":findCurrent,"--find-other-bg":findOther,
    "--find-current-edge":value("editor.findMatchBorder",legible(accent,findCurrent,3)),
    "--find-other-edge":value("editor.findMatchHighlightBorder",high?legible(accent,findOther,4.5):"transparent"),
    "--find-current-fg":legible(value("editor.findMatchForeground",txt),findCurrent,target),
    "--find-other-fg":legible(value("editor.findMatchHighlightForeground",txt),findOther,target),
    "--theme-choice-bg":themeChoice,"--theme-choice-text":legible(value("menu.foreground",txt),themeChoice,target),
    "--theme-choice-mark":legible(accent,themeChoice,high?7:4.5),
    "--theme-focus":focus,"--theme-check":check,
    "--theme-check-ink":legible(light?"#ffffff":"#000000",check,high?7:4.5),
    "--theme-track":shade(editor,.035),"--theme-thumb":legible(shade(editor,.24),editor,3),
    "--theme-field-muted":legible(muted,field,target),
    "--gutter":legible(value("editorLineNumber.foreground",muted),editor),
    "--top-surface":top,"--top-text":legible(txt,top,target),
    // Keep the controls semantic even in themes that pick a non-green diff
    // tint or non-red error tint. Measure contrast against their actual bar.
    "--editor-play-ink":legible(lum(top)>.35?"#156d33":"#60d983",top,4.5),
    "--editor-stop-ink":legible(lum(top)>.35?"#b72636":"#ff626e",top,4.5),
    "--side-text":legible(value("sideBar.foreground",txt),side,target),
    "--rail-text":legible(txt,value("activityBar.background",top),target),
    "--tab-text":legible(txt,value("tab.inactiveBackground",top),target),
    "--active-text":legible(txt,active,target),
    "--panel":panel,"--panel-text":legible(txt,panel,target),
    "--menu-surface":menu,"--menu-text":legible(value("menu.foreground",txt),menu,target),
    "--menu-muted":legible(muted,menu,target),"--menu-icon":legible(muted,menu,target),"--menu-border":line,
    "--menu-focus":menuHover,
    "--menu-focus-text":legible(txt,menuHover,target),
    "--menu-focus-border":legible(accent,menu,3),"--menu-check":legible(accent,menu,high?7:4.5),
    "--menu-separator":line,"--menu-danger":marked,
    "--status-surface":status,"--status-text":statusText,
    "--field":field,"--field-text":legible(txt,field,target),
    "--theme-active":selected,"--theme-active-text":legible(txt,selected,target),
    "--theme-button":button,
    "--theme-button-hover":buttonHover,
    "--theme-button-text":legible(value("button.foreground",light?"#ffffff":"#141414"),button,target),
    "--theme-button-hover-text":legible(value("button.foreground",light?"#ffffff":"#141414"),buttonHover,target),
  };
  for(const [k,v] of Object.entries(syntax)) vars["--syntax-"+k]=v;
  const root=document.documentElement;root.dataset.theme=light?"light":"dark";root.dataset.contrast=high?"high":"normal";
  root.style.colorScheme=light?"light":"dark";
  for(const [key,v] of Object.entries(vars))root.style.setProperty(key,v);
}

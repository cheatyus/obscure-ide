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
const toLinear = (c:number) => { const s=c/255; return s<=0.04045 ? s/12.92 : ((s+0.055)/1.055)**2.4; };
const fromLinear = (c:number) => {
  const clamped = Math.max(0, Math.min(1, c));
  const s = clamped <= 0.0031308 ? 12.92 * clamped : 1.055 * (clamped ** (1 / 2.4)) - 0.055;
  return Math.round(Math.max(0, Math.min(255, s * 255)));
};
const lum = (hex:string) => rgb(hex).reduce((sum,v,i)=>sum+[.2126,.7152,.0722][i]*toLinear(v),0);
const ratio = (a:string,b:string) => (Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05);

function hexToOklch(hex:string): [number,number,number] {
  const [r,g,b] = rgb(hex).map(toLinear);
  const l = Math.cbrt(0.4122214708*r + 0.5363325363*g + 0.0514459929*b);
  const m = Math.cbrt(0.2119034982*r + 0.6806995451*g + 0.1073969566*b);
  const s = Math.cbrt(0.0883024619*r + 0.2817188376*g + 0.6299787005*b);
  const L = 0.2104542553*l + 0.7936177850*m - 0.0040720468*s;
  const A = 1.9779984951*l - 2.4285922050*m + 0.4505937099*s;
  const B = 0.0259040371*l + 0.7827717662*m - 0.8086757660*s;
  return [L, Math.hypot(A, B), Math.atan2(B, A)];
}

function oklchToHex(L:number, C:number, H:number): string {
  const clampL = Math.max(0, Math.min(1, L));
  const A = C * Math.cos(H), B = C * Math.sin(H);
  const toRgb = (cScale:number) => {
    const a = A * cScale, b = B * cScale;
    const l = (clampL + 0.3963377774*a + 0.2158037573*b)**3;
    const m = (clampL - 0.1055613458*a - 0.0638541728*b)**3;
    const s = (clampL - 0.0894841775*a - 1.2914855480*b)**3;
    return [
      +4.0767416621*l - 3.3077115913*m + 0.2309699292*s,
      -1.2684380046*l + 2.6097574011*m - 0.3413193965*s,
      -0.0041960863*l - 0.7034186147*m + 1.7076147010*s,
    ];
  };
  let lo = 0, hi = 1;
  const raw = toRgb(1);
  if (raw.some(v => v < -0.001 || v > 1.001)) {
    for (let i = 0; i < 12; i++) {
      const mid = (lo + hi) * 0.5;
      if (toRgb(mid).every(v => v >= -0.001 && v <= 1.001)) lo = mid; else hi = mid;
    }
  } else lo = 1;
  const finalRgb = toRgb(lo).map(fromLinear);
  return "#" + finalRgb.map(v => v.toString(16).padStart(2, "0")).join("");
}

function stepOklch(hex:string, deltaL:number, chromaScale = 0.88): string {
  const [L, C, H] = hexToOklch(hex.slice(0, 7));
  const nextL = Math.max(0.06, Math.min(0.995, L + deltaL));
  // Preserve neutral grays strictly gray without introducing chromatic tint.
  const nextC = C < 0.014 ? 0 : C * chromaScale;
  return oklchToHex(nextL, nextC, H);
}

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
const syntaxDark={keyword:"#c586c0",string:"#ce9178",number:"#b5cea8",comment:"#7a828e",property:"#9cdcfe",type:"#4ec9b0",heading:"#569cd6",link:"#75beff",function:"#dcdcaa"};
const syntaxLight={keyword:"#7c3aed",string:"#1f6f3c",number:"#9a4a0c",comment:"#5c6570",property:"#0f6292",type:"#854d0e",heading:"#1d4ed8",link:"#0369a1",function:"#1e40af"};

export function applyTheme(colors:Colors|null){
  const theme=colors || builtinThemeColors("builtin") || {};
  const value=(k:string,fallback:string)=>normal(theme[k])||fallback;
  const editor=value("editor.background","#1e1e1e").slice(0,7);
  const light=lum(editor)>.35;
  const high=theme["obscure.contrast"]==="high";
  const target=high?7:4.5;
  const txt=legible(value("editor.foreground",light?"#18181b":"#e4e4e7"),editor,target);
  const accent=legible(value("textLink.foreground",value("focusBorder",light?"#005fb8":"#4daafc")),editor,high?7:4.5);
  const shade=(bg:string,p:number)=>stepOklch(bg,light?-p*0.42:p*0.42,0.9);
  const sideRaw=value("sideBar.background",stepOklch(editor,light?-0.024:-0.022,0.92));
  const railRaw=value("activityBar.background",value("titleBar.activeBackground",stepOklch(editor,light?-0.036:-0.03,0.9)));
  const topRaw=value("titleBar.activeBackground",sideRaw);
  const panelRaw=value("panel.background",stepOklch(editor,light?-0.018:0.018,0.92));
  const collapsedChrome=!high && railRaw.toLowerCase()===sideRaw.toLowerCase() && topRaw.toLowerCase()===sideRaw.toLowerCase();
  const rail=collapsedChrome ? stepOklch(railRaw,light?-0.014:-0.012,0.92) : railRaw;
  const side=sideRaw;
  const top=collapsedChrome ? stepOklch(topRaw,light?-0.008:0.01,0.94) : topRaw;
  const panel=high ? panelRaw : panelRaw.toLowerCase()===editor.toLowerCase() || (collapsedChrome && panelRaw.toLowerCase()===sideRaw.toLowerCase())
    ? stepOklch(side,light?0.012:0.016,0.94) : panelRaw;
  const status=value("statusBar.background",collapsedChrome ? rail : top);
  const menu=value("menu.background",value("editorWidget.background",high ? editor : stepOklch(editor,light?0.015:0.055,0.88)));
  const active=value("tab.activeBackground",editor);
  const surface0=high ? editor : stepOklch(editor,light?-0.038:-0.032,0.85);
  const surface1=editor;
  const surface2=high ? side : (Math.abs(hexToOklch(side)[0]-hexToOklch(editor)[0])>=0.02 ? side : stepOklch(editor,light?-0.022:0.026,0.9));
  const surface3=menu;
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
  const field=value("input.background",high ? menu : stepOklch(surface0,light?0.024:-0.008,0.88));
  const check=legible(accent,field,3);
  const focus=legible(value("focusBorder",accent),field,high?4.5:3);
  const line=value("contrastBorder","#"+(light?"000000":"ffffff")+(high?"a0":light?"24":"20"));
  const lineHairline=high ? line : (light ? "rgba(15, 23, 42, 0.08)" : "rgba(255, 255, 255, 0.08)");
  const lineStrong=high ? line : (light ? "rgba(15, 23, 42, 0.18)" : "rgba(255, 255, 255, 0.19)");
  const muted=legible(value("descriptionForeground",light?"#52525b":"#a1a1aa"),editor,target);
  const marked=legible(value("errorForeground",light?"#ab202b":"#f6a3ad"),menu);
  const statusText=legible(value("statusBar.foreground",txt),status,target);
  const error=legible(value("editorError.foreground",marked),editor,target);
  const warning=legible(value("editorWarning.foreground",light?"#8c4600":"#e6bb72"),editor,target);
  const success=legible(value("editorGutter.addedBackground",light?"#226138":"#93cba0"),editor,target);
  const info=legible(value("editorInfo.foreground",accent),editor,target);
  const button=value("button.background",accent);
  const buttonHover=value("button.hoverBackground",shade(button,.09));
  const softAccent=blend(editor,accent,light?.11:.15);
  const accentInk=legible(accent,softAccent,target);
  const accentOnSolid=legible(light?"#ffffff":"#0d1117",accent,target);
  const vars: Record<string,string>={
    "--bg":top,"--editor":editor,"--rail":rail,"--sidebar":side,
    "--surface-0":surface0,"--surface-1":surface1,"--surface-2":surface2,"--surface-3":surface3,
    "--text":txt,"--muted":muted,"--dim":muted,"--accent":accent,"--accent-bold":accent,
    "--accent-ink":accentInk,"--accent-on-solid":accentOnSolid,
    "--line":line,"--line-hairline":lineHairline,"--line-strong":lineStrong,
    "--hover":light?"#00000012":"#ffffff14",
    "--shadow":light?"#00000033":"#00000099",
    "--catchlight-top":high?"none":(light?"inset 0 1px 0 rgba(255,255,255,0.85)":"inset 0 1px 0 rgba(255,255,255,0.08)"),
    "--catchlight-recess":high?"none":(light?"inset 0 1px 2px rgba(15,23,42,0.06)":"inset 0 1px 2px rgba(0,0,0,0.28)"),
    "--shadow-sm":high?"none":(light?"0 1px 2px rgba(15,23,42,0.06), 0 1px 1px rgba(15,23,42,0.04)":"0 1px 2px rgba(0,0,0,0.34), 0 1px 1px rgba(0,0,0,0.22)"),
    "--shadow-md":high?"none":(light?"0 6px 16px -4px rgba(15,23,42,0.10), 0 2px 6px rgba(15,23,42,0.05)":"0 6px 18px -4px rgba(0,0,0,0.44), 0 2px 6px rgba(0,0,0,0.28)"),
    "--shadow-lg":high?"none":(light?"0 14px 34px -6px rgba(15,23,42,0.14), 0 4px 10px rgba(15,23,42,0.06)":"0 14px 36px -6px rgba(0,0,0,0.56), 0 4px 12px rgba(0,0,0,0.32)"),
    "--shadow-xl":high?"none":(light?"0 24px 56px -10px rgba(15,23,42,0.18), 0 6px 16px rgba(15,23,42,0.08)":"0 24px 60px -10px rgba(0,0,0,0.68), 0 6px 18px rgba(0,0,0,0.38)"),
    "--scrim":light?"#10151e55":"#00000068",
    "--shell":top,"--soft-accent":softAccent,
    "--theme-error":error,"--theme-warning":warning,"--theme-success":success,"--theme-info":info,
    "--theme-error-soft":blend(editor,error,.14),"--theme-success-soft":blend(editor,success,.15),
    "--theme-warning-soft":blend(editor,warning,.14),"--theme-info-soft":blend(editor,info,.14),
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
    "--rail-text":legible(txt,rail,target),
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

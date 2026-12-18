/** Derive local workbench palettes from the Code - OSS checkout, license in public/notices. */
import ts from "typescript";
import {readFileSync, writeFileSync} from "node:fs";
import {resolve, dirname} from "node:path";
const root=resolve(process.argv[2],"extensions");
const chosen=[
  ["builtin","Dark+ (padrão)","dark","theme-defaults/themes/dark_plus.json"],
  ["builtin:dark-modern","Dark Modern","dark","theme-defaults/themes/dark_modern.json"],
  ["builtin:abyss","Abyss","dark","theme-abyss/themes/abyss-color-theme.json"],
  ["builtin:monokai","Monokai","dark","theme-monokai/themes/monokai-color-theme.json"],
  ["builtin:solarized-dark","Solarized Dark","dark","theme-solarized-dark/themes/solarized-dark-color-theme.json"],
  ["builtin:light-modern","Light Modern","light","theme-defaults/themes/light_modern.json"],
  ["builtin:solarized-light","Solarized Light","light","theme-solarized-light/themes/solarized-light-color-theme.json"],
  ["builtin:high-contrast","Alto contraste escuro","contrast","theme-defaults/themes/hc_black.json"],
  ["builtin:high-contrast-light","Alto contraste claro","contrast","theme-defaults/themes/hc_light.json"],
];
const scopes={keyword:["keyword.control","keyword","storage"],string:["string"],number:["constant.numeric","constant.language"],comment:["comment"],property:["variable.other.property","entity.other.attribute-name","variable.other"],type:["entity.name.type","support.class","entity.name.tag"],heading:["markup.heading","markup.bold"],link:["markup.underline.link"],function:["entity.name.function","support.function"]};
const allowed=/^(editor\.|editorLineNumber\.|sideBar\.|activityBar\.|tab\.|titleBar\.|statusBar\.|menu\.|list\.|panel\.|foreground$|focusBorder$|contrastBorder$|input\.|button\.|descriptionForeground$|editorWidget\.|notificationCenter\.|textLink\.|errorForeground$)/;
const hex=(c)=>typeof c==="string" && /^#[0-9a-f]{3,8}$/i.test(c);
function read(file){
  const {config:data,error}=ts.parseConfigFileTextToJson(file,readFileSync(file,"utf8"));
  if(error) throw Error(String(error.messageText));
  const parent=data.include?read(resolve(dirname(file),data.include)):{colors:{},tokens:[]};
  return {colors:{...parent.colors,...data.colors},tokens:[...parent.tokens,...(Array.isArray(data.tokenColors)?data.tokenColors:[])]};
}
function token(list,priority){
  for(const choice of priority){
    const match=list.findLast(t=>[].concat(t.scope??[]).flatMap(x=>x.split(",")).some(x=>x.trim()===choice)&&hex(t.settings?.foreground));
    if(match)return match.settings.foreground;
  }
}
const data=chosen.map(([id,label,mode,path])=>{
  const theme=read(resolve(root,path));
  const colors=Object.fromEntries(Object.entries(theme.colors).filter(([k,c])=>allowed.test(k)&&hex(c)));
  for(const [kind,candidates] of Object.entries(scopes)){
    const c=token(theme.tokens,candidates);
    if(c)colors["syntax."+kind]=c;
  }
  if(mode==="contrast"){
    colors["obscure.contrast"]="high";
    if(id==="builtin:high-contrast-light"){
      colors["editor.background"] ??= "#ffffff";
      colors["editor.foreground"] ??= "#292929";
      colors.contrastBorder ??= "#0F4A85";
    }else colors.contrastBorder ??= "#6fc3df";
  }
  return {id,label,mode,colors};
});
writeFileSync(new URL("../src/assets/themes/builtins.json",import.meta.url),JSON.stringify(data,null,2)+"\n");

/** Local lexers for script formats not provided by CodeMirror's mode pack. */
import { LanguageSupport, StreamLanguage } from "@codemirror/language";

export const batch = new LanguageSupport(StreamLanguage.define({
  name:"batch",
  token(s){
    if(s.sol() && s.match(/^\s*(?:rem\b|::).*/i))return "comment";
    if(s.match(/^%[^%\s]+%|^%[0-9*]/))return "variableName";
    if(s.match(/^"(?:[^"]|"")*"/))return "string";
    if(s.match(/^(?:@?echo|setlocal|endlocal|set|if|else|for|in|do|call|goto|exit|pushd|popd|pause)\b/i))return "keyword";
    s.next();
    return null;
  },
}));

const operators = new Set(("abs add arc bind begin closepath copy cos currentdict def dup end eq exch exec fill findfont for foreach ge grestore gsave gt if ifelse index le lineto load loop lt mod moveto mul neg newpath pop put repeat restore roll rotate save scale scalefont selectfont setfont setgray setlinewidth setrgbcolor show showpage sin sqrt stroke sub translate").split(" "));
export const postScript = new LanguageSupport(StreamLanguage.define({
  name:"postscript",
  startState:()=>({depth:0,hex:false}),
  languageData:{commentTokens:{line:"%"}},
  token(s,state){
    function literal(){
      while(!s.eol()){
        const ch=s.next();
        if(ch==="\\")s.next();
        else if(ch==="(")state.depth++;
        else if(ch===")" && --state.depth===0)break;
      }
      return "string";
    }
    function hex(){
      while(!s.eol())if(s.next()===">"){state.hex=false;break;}
      return "string";
    }
    if(state.depth)return literal();
    if(state.hex)return hex();
    if(s.eatSpace())return null;
    if(s.eat("%")){s.skipToEnd();return "comment";}
    if(s.eat("(")){state.depth=1;return literal();}
    if(s.match("<<") || s.match(">>"))return "bracket";
    if(s.eat("<")){state.hex=true;return hex();}
    if(s.match(/^\/?[^\s()[\]{}<>/%]+/)){
      const token=s.current();
      if(token.startsWith("/"))return "variableName";
      if(/^(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|\d+#[\da-z]+)$/i.test(token))return "number";
      if(token==="true" || token==="false")return "bool";
      if(token==="null")return "null";
      return operators.has(token)?"keyword":null;
    }
    s.next();
    return null;
  },
}));

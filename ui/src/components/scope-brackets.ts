/** Delimiters from concrete parser tokens, never from raw-source balance guesses. */
import type {Text} from "@codemirror/state";
import type {SyntaxNode,Tree} from "@lezer/common";

type Family = "("|"["|"{"|"\u0024{";
type End = {start:number;end:number;family:Family;opening:boolean};
export interface DelimiterPair {open:End;close:End;owner:SyntaxNode}
export type ScopeSelection = {pair:DelimiterPair;unmatched?:never}|{pair?:never;unmatched:End};
const scanNodes=20_000;
const opens:Record<string,Family>={"(":"(","[":"[","{":"{"};
const closes:Record<string,Family>={")":"(","]":"[","}":"{"};
const text=(doc:Text,node:SyntaxNode)=>doc.sliceString(node.from,node.to);

function edge(doc:Text,node:SyntaxNode):End|undefined {
  if(node.type.isError)return;
  const {name,from:start,to:end}=node;
  if(name==="InterpolationStart" && end-start===2 && text(doc,node)==="\u0024{")
    return {start,end,family:"\u0024{",opening:true};
  if(name==="InterpolationEnd" && end-start===1 && text(doc,node)==="}")
    return {start,end,family:"\u0024{",opening:false};
  if(end-start!==1 || name.length!==1 || text(doc,node)!==name)return;
  if(Object.hasOwn(opens,name))return {start,end,family:opens[name],opening:true};
  if(Object.hasOwn(closes,name))return {start,end,family:closes[name],opening:false};
}

export function syntaxPair(doc:Text,owner:SyntaxNode):DelimiterPair|undefined {
  if(owner.type.isError)return;
  const first=owner.firstChild,last=owner.lastChild;
  if(!first||!last)return;
  const open=edge(doc,first),close=edge(doc,last);
  if(open?.opening && close && !close.opening && open.family===close.family && open.end<=close.start)
    return {open,close,owner};
}

function balanced(doc:Text,pair:DelimiterPair) {
  // A recovered outer pair must not hide a crossed/unclosed inner token.
  const cursor=pair.owner.cursor(),expected:Family[]=[];
  let depth=0,count=0;
  for(;;){
    if(++count>scanNodes)return false;
    if(cursor.type.isError && /[()[\]{}]/.test(doc.sliceString(cursor.from,Math.min(cursor.to,cursor.from+256))))
      return false;
    if(cursor.to-cursor.from<=2){
      const token=edge(doc,cursor.node);
      if(token?.opening)expected.push(token.family);
      else if(token&&expected.pop()!==token.family)return false;
    }
    if(cursor.firstChild()){depth++;continue}
    while(depth>0 && !cursor.nextSibling()){cursor.parent();depth--}
    if(!depth)return !expected.length;
  }
}

export function activeBracket(doc:Text,tree:Tree,head:number,fullyParsed:boolean,
                              cache=new Map<string,boolean>()):ScopeSelection|undefined{
  const checked=(pair:DelimiterPair)=>{
    const key=pair.open.start+":"+pair.close.end;
    let valid=cache.get(key);
    if(valid===undefined){
      if(cache.size>=512)cache.clear();
      valid=balanced(doc,pair);
      cache.set(key,valid);
    }
    return valid;
  };
  const after=tree.resolveInner(head,1),before=tree.resolveInner(head,-1);
  for(const node of [after,before]){
    const token=edge(doc,node);
    if(!token || head<token.start || head>token.end)continue;
    const pair=node.parent && syntaxPair(doc,node.parent);
    if(pair && checked(pair))return {pair};
    return fullyParsed?{unmatched:token}:undefined;
  }
  const possibles=new Map<string,DelimiterPair>();
  for(const start of [after,before]){
    for(let node:SyntaxNode|null=start,steps=0;node&&steps<96;node=node.parent,steps++){
      const pair=syntaxPair(doc,node);
      if(pair&&head>=pair.open.end&&head<=pair.close.start)
        possibles.set(pair.open.start+":"+pair.close.end,pair);
    }
  }
  // An inline call must not interrupt the surrounding multiline guide.
  const multiline=(p:DelimiterPair)=>doc.lineAt(p.open.start).number!==doc.lineAt(p.close.start).number;
  const sorted=[...possibles.values()].sort((a,b)=>Number(multiline(b))-Number(multiline(a))||
      (a.close.end-a.open.start)-(b.close.end-b.open.start));
  const pair=sorted.find(checked);
  if(pair)return {pair};
}

export function indentColumns(text:string,tabWidth:number,cap=192){
  let columns=0;
  for(let i=0;i<text.length&&i<cap;i++){
    if(text[i]===" ")columns++;
    else if(text[i]==="\t")columns+=tabWidth-columns%tabWidth;
    else break;
  }
  return columns;
}

export function visibleStem(openY:number|null,closeY:number|null,openingAbove:boolean,closingBelow:boolean,
                            viewTop:number,viewBottom:number){
  // A coordinate missing inside the viewport may be folded. Never invent a cap.
  if((openY===null&&!openingAbove)||(closeY===null&&!closingBelow))return;
  const start=openY??viewTop,end=closeY??viewBottom;
  const top=Math.max(start,viewTop),bottom=Math.min(end,viewBottom);
  if(bottom-top<3)return;
  return {top,bottom,openCap:openY!==null&&openY>=viewTop&&openY<=viewBottom,
    closeCap:closeY!==null&&closeY>=viewTop&&closeY<=viewBottom};
}

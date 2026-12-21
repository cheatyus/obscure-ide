/**
 * Request-only history for the active chat. Compact excerpts never replace
 * transcript text or enter the saved conversation as synthetic messages.
 */
export type ConversationScope = {
  providerId:string;
  sessionScope?:string|null;
  workspaceId:string;
};

type HistoryTurn = {
  providerId:string;
  sessionScope?:string|null;
  workspaceId?:string;
  prompt:string;
  response:string;
  status:string;
  excluded:boolean;
  clipped?:boolean;
};

type Message = {role:"user"|"assistant";text:string};
type Pair = {index:number;turn:HistoryTurn;archive:boolean};

// The bridge requires alternating roles and accepts at most 15 messages.
// The OpenAI API connector has the tightest history cap (64 KiB).
export const CHAT_HISTORY_BYTES=56*1024;
const RECENT_PAIRS=5, ARCHIVE_PAIRS=2, MAX_PAIRS=7;
const SCAN_CHARS=12_000; // Per end, per message, for lexical retrieval only.
const ACCOUNT_SCOPED=new Set(["chatgpt-plan","codex","antigravity"]);
const encoder=new TextEncoder();
const stops=new Set((
  "ainda agora aquele aquilo aqui assim ate cada como com conforme coisa continuar depois " +
  "dessa desse disso dos ela ele eles essa esse esta estou isso mais mesmo meu minha muito " +
  "nao nesse neste nisto nossa nosso num numa onde para pela pelo pode por porque precisa " +
  "qual quando quanto que quero quem seja sem seu sua tambem tudo uma voce voces voltar " +
  "about after again also an and are ask back before been can change could from had has have " +
  "how into just let's like make may more must not one only other our please same should show " +
  "some than that the their them then there these they this those use using want was were what " +
  "when where which who will with would you your"
).split(" "));

export function isSameConversationScope(turn:HistoryTurn,scope:ConversationScope) {
  // The caller passes only the turns of the conversation the user has open, so
  // its transcript is always context. Only a different signed-in account of the
  // same provider (explicit, differing session scopes) is kept apart. Workspace
  // root IDs are per-launch tokens and providers without a session scope (Codex)
  // must not silently lose every previous turn.
  void ACCOUNT_SCOPED;
  const a=turn.sessionScope??null, b=scope.sessionScope??null;
  if(turn.providerId===scope.providerId && a && b && a!==b) return false;
  return true;
}

export const historyTextBytes=(value:string)=>encoder.encode(value).length;
const safe=(value:string)=>value.replace(/\0|[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g,"\uFFFD");
const sample=(value:string)=>value.length<=SCAN_CHARS*2?value:
  value.slice(0,SCAN_CHARS)+"\n"+value.slice(-SCAN_CHARS);
const words=(value:string)=>value.normalize("NFKD").replace(/\p{M}/gu,"")
  .toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)??[];
const hits=(value:string,terms:ReadonlySet<string>)=>{
  let count=0;
  for(const word of new Set(words(value))) if(terms.has(word)) count++;
  return count;
};

function takeBytes(value:string,budget:number){
  let length=0,end=0;
  for(const ch of value){
    const n=ch.codePointAt(0)!;
    const bytes=n<0x80?1:n<0x800?2:n<0x10000?3:4;
    if(length+bytes>budget) break;
    length+=bytes;end+=ch.length;
  }
  return value.slice(0,end);
}

function excerpt(value:string,terms:ReadonlySet<string>,budget:number){
  const text=safe(value).trim();
  if(historyTextBytes(text)<=budget) return text;
  // Choose an overlapping window rather than rewriting, so facts remain quoted.
  const snippets=sample(text).split("\n");
  let best="", bestScore=0;
  if(terms.size){
    for(const snippet of snippets){
      for(let at=0;at<snippet.length;at+=450){
        const part=safe(snippet.slice(at,at+800)).trim();
        const score=hits(part,terms);
        if(score>bestScore){bestScore=score;best=part;}
      }
    }
  }
  if(best){
    const window=takeBytes(best,budget-8).trim();
    if(window) return "… "+window+" …";
  }
  return takeBytes(text,budget-4).trimEnd()+" …";
}

/** The caller supplies only turns of the currently open conversation.  */
export function buildAgentHistory(turns:readonly HistoryTurn[], scope:ConversationScope, prompt:string):Message[] {
  const current:Message={role:"user",text:prompt};
  let remaining=CHAT_HISTORY_BYTES-historyTextBytes(prompt);
  if(remaining<=0) return [current]; // Never alter the user's current message.

  const previous=turns.flatMap((turn,index)=>isSameConversationScope(turn,scope)
    && turn.status==="complete" && !turn.excluded && turn.prompt.trim() && turn.response.trim()
    ? [{turn,index,archive:false}] : []);
  const terms=new Set(words(sample(prompt)).filter(word=>!stops.has(word)).slice(0,32));
  const archive=previous.length>RECENT_PAIRS && terms.size
    ? previous.slice(0,-RECENT_PAIRS).map(pair=>({
        ...pair,archive:true,
        score:2*hits(sample(pair.turn.prompt),terms)+hits(sample(pair.turn.response),terms),
      })).filter(pair=>pair.score>0)
        .sort((a,b)=>b.score-a.score || b.index-a.index).slice(0,ARCHIVE_PAIRS)
    : [];

  // The immediate exchange takes priority, but reserve space for any selected older excerpts.
  const archiveReserve=archive.length*2_400;
  const chosen:{index:number;messages:[Message,Message]}[]=[];
  const latest=previous.length?previous[previous.length-1].index:-1;
  function add(pair:Pair, reserve=0){
    // The immediately previous exchange is what follow-ups ("resuma", "continue")
    // refer to, so keep it (nearly) whole instead of a short excerpt.
    const last=!pair.archive && pair.index===latest;
    const user=excerpt(pair.turn.prompt,terms,pair.archive?950:last?6_000:3_000);
    const assistant=excerpt(pair.turn.response,terms,pair.archive?1_450:last?24_000:4_200);
    const cost=historyTextBytes(user)+historyTextBytes(assistant);
    if(!user || !assistant || cost>remaining-reserve) return;
    remaining-=cost;
    chosen.push({index:pair.index,messages:[{role:"user",text:user},{role:"assistant",text:assistant}]});
  }

  const older=new Set(archive.map(pair=>pair.index));
  for(const pair of previous.filter(pair=>!older.has(pair.index)).slice(-(MAX_PAIRS-archive.length)).reverse()){
    add(pair,remaining>=archiveReserve?archiveReserve:0);
  }
  for(const pair of archive) add(pair);
  return [...chosen.sort((a,b)=>a.index-b.index).flatMap(pair=>pair.messages),current];
}

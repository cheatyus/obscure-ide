import {memo,useId,useLayoutEffect,useMemo,useRef,useState,type CSSProperties} from "react";
import {Check,ChevronDown,ChevronRight,Columns2,Copy,ExternalLink,FileDiff} from "lucide-react";
import {useI18n,type Locale} from "../i18n";
import {HighlightedLine,highlightCodeLines,useCodeLanguage} from "./code-highlight";
import {FileGlyph} from "./FileIcon";
import {IconSwap} from "./motion-ui";

export type ChatFileChangeSummary = Readonly<{
  id:string;
  path:string;
  added:number;
  removed:number;
  action?:"create"|"update"|"delete";
  before?:string|null;
  after?:string|null;
  diff?:readonly string[];
  truncated?:boolean;
  binary?:boolean;
}>;

type Props = Readonly<{
  // Supply only workspace-verified results, never parsed model/message text.
  changes?:readonly ChatFileChangeSummary[];
  running?:boolean;
  onOpenFile?:(id:string,path:string)=>void;
  onCompareFile?:(file:ChatFileChangeSummary)=>void;
  onReview?:()=>void;
}>;

type SummaryLabels = Readonly<{
  one:string; many:string; few?:string; review:string; open:string;
}>;

const labels:Record<Locale,SummaryLabels> = {
  "pt-BR":{one:"arquivo alterado",many:"arquivos alterados",review:"Revisar",open:"Abrir"},
  en:{one:"file changed",many:"files changed",review:"Review",open:"Open"},
  fr:{one:"fichier modifié",many:"fichiers modifiés",review:"Examiner",open:"Ouvrir"},
  it:{one:"file modificato",many:"file modificati",review:"Rivedi",open:"Apri"},
  ru:{one:"файл изменён",few:"файла изменены",many:"файлов изменено",review:"Проверить",open:"Открыть"},
};

const containerStyle:CSSProperties = {
  marginTop:8,border:"1px solid var(--line)",borderRadius:8,
  background:"var(--chat-panel,var(--panel))",overflow:"hidden",minWidth:0,
};
const headerStyle:CSSProperties = {
  display:"flex",alignItems:"center",gap:6,padding:"6px 8px",
  borderBottom:"1px solid transparent",
};
const triggerStyle:CSSProperties = {
  display:"flex",alignItems:"center",gap:6,flex:"1 1 auto",minWidth:0,
  padding:"2px 4px",border:0,borderRadius:5,background:"transparent",
  color:"var(--text)",font:"inherit",fontSize:12,fontWeight:600,
  textAlign:"start",cursor:"pointer",
};
const labelStyle:CSSProperties = {
  overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap",
};
const countsStyle:CSSProperties = {
  display:"inline-flex",gap:6,flexShrink:0,fontSize:11,fontVariantNumeric:"tabular-nums",fontWeight:600,
};

function Counts({added,removed,format}:{added:number;removed:number;format:Intl.NumberFormat}) {
  return <span style={countsStyle}>
    <span style={{color:"var(--theme-success)"}}>+{format.format(added)}</span>
    <span style={{color:"var(--theme-error)"}}>−{format.format(removed)}</span>
  </span>;
}

type DiffRow = {kind:"hunk"|"add"|"del"|"ctx"; lineNo:string; text:string};

function buildDiffRows(file:ChatFileChangeSummary): DiffRow[] {
  if (file.diff?.length) {
    const out:DiffRow[]=[];
    let oldLine=0, newLine=0;
    for (const raw of file.diff) {
      if (raw.startsWith("+++") || raw.startsWith("---")) continue;
      if (raw.startsWith("@@")) {
        const m=/^@@\s*-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s*@@/.exec(raw);
        if (m) {
          oldLine=Number(m[1]);
          newLine=Number(m[2]);
        }
        out.push({kind:"hunk",lineNo:"@@",text:raw});
        continue;
      }
      if (raw.startsWith("+")) {
        out.push({kind:"add",lineNo:String(newLine || out.length + 1),text:raw});
        newLine++;
      } else if (raw.startsWith("-")) {
        out.push({kind:"del",lineNo:String(oldLine || ""),text:raw});
        oldLine++;
      } else {
        out.push({kind:"ctx",lineNo:String(newLine || ""),text:raw});
        oldLine++;
        newLine++;
      }
    }
    if (out.length) return out;
  }
  const source=file.action==="delete" ? (file.before ?? "") : (file.after ?? file.before ?? "");
  const prefix=file.action==="delete" ? "-" : "+";
  return source.split(/\r?\n/).slice(0,220).map((line,idx)=>({
    kind:file.action==="delete" ? "del" : "add",
    lineNo:String(idx+1),
    text:prefix+line,
  }));
}

const DiffRowsView=memo(function DiffRowsView({file}:{file:ChatFileChangeSummary}) {
  const rows=useMemo(()=>buildDiffRows(file),[file]);
  const lang=useCodeLanguage(file.path);
  const highlighted=useMemo(()=>{
    const codeIndices:number[]=[];
    const codeLines:string[]=[];
    rows.forEach((row,idx)=>{
      if (row.kind==="hunk") return;
      codeIndices.push(idx);
      const first=row.text[0];
      const hasMarker=first==="+" || first==="-" || first===" ";
      codeLines.push(hasMarker ? row.text.slice(1) : row.text);
    });
    const parsed=highlightCodeLines(codeLines,lang);
    const byIdx=new Map<number,{sign:string;spans:ReturnType<typeof highlightCodeLines>[number]}>();
    codeIndices.forEach((rowIdx,pos)=>{
      const raw=rows[rowIdx].text;
      const first=raw[0];
      const sign=first==="+" || first==="-" || first===" " ? first : "";
      byIdx.set(rowIdx,{sign,spans:parsed[pos] ?? []});
    });
    return byIdx;
  },[rows,lang]);
  return (
    <div className="agent-chat-diff-scroll">
      {rows.map((row,idx)=>{
        const entry=highlighted.get(idx);
        return (
          <div key={idx} className={`agent-chat-diff-row ${row.kind}`}>
            <span className="agent-chat-diff-ln" aria-hidden="true">{row.lineNo}</span>
            <code className="agent-chat-diff-code">
              {entry ? (
                <>
                  {entry.sign && <span className="agent-chat-diff-sign">{entry.sign}</span>}
                  <HighlightedLine spans={entry.spans}/>
                </>
              ) : row.text}
            </code>
          </div>
        );
      })}
    </div>
  );
});

export function ChatChangeSummary({changes,running=false,onOpenFile,onCompareFile,onReview}:Props) {
  const {t,locale}=useI18n();
  const disclosureId=useId();
  const summaryTrigger=useRef<HTMLButtonElement>(null);
  const disclosure=useRef<HTMLDivElement>(null);
  const previouslyRunning=useRef(running);
  const [expanded,setExpanded]=useState(running);
  const [openCodeIds,setOpenCodeIds]=useState<Record<string,boolean>>({});
  const [copiedId,setCopiedId]=useState<string|null>(null);
  useLayoutEffect(()=>{
    if(previouslyRunning.current && !running){
      // Collapse only on the status edge. A later terminal poll must not
      // override the user's decision to reopen this completed result.
      if(disclosure.current?.contains(document.activeElement)){
        summaryTrigger.current?.focus({preventScroll:true});
      }
      setExpanded(false);
      setOpenCodeIds({});
    }
    previouslyRunning.current=running;
  },[running]);

  if (!changes?.length) return null;
  const seen=new Set<string>();
  const files=changes.filter(file=>{
    if (!file.id.trim() || !file.path.trim() || seen.has(file.id)
      || !Number.isSafeInteger(file.added) || file.added<0
      || !Number.isSafeInteger(file.removed) || file.removed<0) return false;
    seen.add(file.id);
    return true;
  });
  if (!files.length) return null;

  const format=new Intl.NumberFormat(locale);
  const word=labels[locale];
  const plural=new Intl.PluralRules(locale).select(files.length);
  const text=`${format.format(files.length)} ${plural==="one"?word.one:plural==="few"?(word.few??word.many):word.many}`;
  const total=files.reduce((result,file)=>({
    added:result.added+file.added,removed:result.removed+file.removed,
  }),{added:0,removed:0});
  const Chevron=expanded?ChevronDown:ChevronRight;

  async function copyContent(file:ChatFileChangeSummary) {
    const content=file.after ?? file.before ?? file.diff?.join("\n") ?? "";
    if (!content) return;
    try {
      await navigator.clipboard?.writeText(content);
      setCopiedId(file.id);
      window.setTimeout(()=>setCopiedId(cur=>cur===file.id?null:cur),1600);
    } catch {
      // Clipboard may be unavailable inside isolated test contexts.
    }
  }

  return <div className="agent-chat-change-summary" style={containerStyle}>
    <div style={headerStyle}>
      <button ref={summaryTrigger} type="button" className="agent-chat-change-trigger" aria-expanded={expanded}
        aria-controls={disclosureId} style={triggerStyle} onClick={()=>setExpanded(open=>!open)}>
        <FileDiff size={13} aria-hidden="true" style={{flexShrink:0}}/>
        <span style={labelStyle} title={text}>{text}</span>
        <Counts {...total} format={format}/>
        <Chevron size={13} aria-hidden="true" style={{flexShrink:0}}/>
      </button>
      {onReview&&<button type="button" className="agent-chat-change-review"
        style={{...triggerStyle,flex:"0 0 auto",paddingInline:7,border:"1px solid var(--line)",
          background:"var(--field,var(--panel))",color:"var(--text)"}} onClick={onReview}>
        {word.review}
      </button>}
    </div>
    <div id={disclosureId} ref={disclosure} hidden={!expanded}>
      {expanded&&<ul aria-label={text} className="agent-chat-change-list">
        {files.map(file=>{
          const shortName=file.path.split(/[\\/]/).pop()||file.path;
          const hasPreview=Boolean(file.diff?.length || file.after || file.before);
          const codeVisible=hasPreview && (openCodeIds[file.id] ?? (running && files.length<=3));
          const canCompare=Boolean(onCompareFile && typeof file.before==="string" && typeof file.after==="string");
          const canOpen=Boolean(onOpenFile && file.action!=="delete");
          const actionLabel=file.action==="create" ? t("Criado") : file.action==="delete" ? t("Excluído") : t("Editado");
          return <li key={file.id} className="agent-chat-change-card" data-change-action={file.action ?? "update"}>
            <div className="agent-chat-change-card-head">
              <button type="button" className="agent-chat-change-file" title={file.path}
                aria-expanded={hasPreview ? codeVisible : undefined}
                aria-label={`${word.open} ${file.path}, +${format.format(file.added)}, −${format.format(file.removed)}`}
                onClick={()=>{
                  if (hasPreview) setOpenCodeIds(old=>({...old,[file.id]:!codeVisible}));
                  else if (canOpen) onOpenFile?.(file.id,file.path);
                }}>
                <FileGlyph name={shortName} kind="file" size={14}/>
                {file.action && <span className="agent-chat-change-badge" data-change-action={file.action}>
                  {actionLabel}
                </span>}
                <bdi className="agent-chat-change-path">{file.path}</bdi>
                <Counts added={file.added} removed={file.removed} format={format}/>
                {hasPreview && (codeVisible ? <ChevronDown size={13} aria-hidden="true"/> : <ChevronRight size={13} aria-hidden="true"/>)}
              </button>
              <div className="agent-chat-change-btns">
                {hasPreview && !file.binary && (
                  <button type="button" className="agent-chat-change-action"
                    title={t(copiedId===file.id ? "Copiado" : "Copiar conteúdo")}
                    aria-label={t(copiedId===file.id ? "Copiado" : "Copiar conteúdo")}
                    data-copied={copiedId===file.id || undefined}
                    onClick={()=>void copyContent(file)}>
                    <IconSwap
                      active={copiedId===file.id}
                      idleIcon={<Copy size={12} aria-hidden="true"/>}
                      activeIcon={<Check size={12} aria-hidden="true"/>}
                    />
                  </button>
                )}
                {canCompare && <button type="button" className="agent-chat-change-action"
                  title={t("Comparar alterações")} aria-label={`${word.review} ${file.path}`}
                  onClick={()=>onCompareFile?.(file)}>
                  <Columns2 size={12} aria-hidden="true"/>
                  <span>{t("Comparar")}</span>
                </button>}
                {canOpen && <button type="button" className="agent-chat-change-action"
                  title={t("Abrir no editor")} aria-label={`${word.open} ${file.path}`}
                  onClick={()=>onOpenFile?.(file.id,file.path)}>
                  <ExternalLink size={12} aria-hidden="true"/>
                  <span>{word.open}</span>
                </button>}
              </div>
            </div>
            {codeVisible && (
              <div className="agent-chat-diff-box" role="region" aria-label={file.path}>
                {file.binary
                  ? <p className="agent-chat-muted">{t("Arquivo binário modificado.")}</p>
                  : <DiffRowsView file={file}/>}
                {file.truncated && <div className="agent-chat-diff-note">{t("Prévia resumida — abra no editor para ver completo.")}</div>}
              </div>
            )}
          </li>;
        })}
      </ul>}
    </div>
  </div>;
}

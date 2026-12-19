import {useId,useState,type CSSProperties} from "react";
import {ChevronDown,ChevronRight,FileDiff} from "lucide-react";
import {useI18n,type Locale} from "../i18n";

export type ChatFileChangeSummary = Readonly<{
  id:string;
  path:string;
  added:number;
  removed:number;
}>;

type Props = Readonly<{
  // Supply only workspace-verified results, never parsed model/message text.
  changes?:readonly ChatFileChangeSummary[];
  onOpenFile?:(id:string)=>void;
  onReview?:()=>void;
}>;

type SummaryLabels = Readonly<{
  one:string; many:string; few?:string; review:string; open:string;
}>;
const labels:Record<Locale,SummaryLabels>={
  "pt-BR":{one:"arquivo alterado",many:"arquivos alterados",review:"Revisar",open:"Abrir alterações em"},
  en:{one:"file changed",many:"files changed",review:"Review",open:"Open changes in"},
  fr:{one:"fichier modifié",many:"fichiers modifiés",review:"Vérifier",open:"Ouvrir les modifications dans"},
  it:{one:"file modificato",many:"file modificati",review:"Rivedi",open:"Apri modifiche in"},
  ru:{one:"изменённый файл",few:"изменённых файла",many:"изменённых файлов",review:"Проверить",open:"Открыть изменения в"},
};

const containerStyle:CSSProperties={
  minWidth:0,border:"1px solid var(--theme-picker-border,var(--line))",
  borderRadius:8,fontSize:11,color:"var(--muted,var(--text))",overflow:"clip",
};
const headerStyle:CSSProperties={
  display:"flex",alignItems:"center",gap:4,minWidth:0,padding:"3px 4px",
};
const rowStyle:CSSProperties={
  display:"flex",alignItems:"center",gap:5,minWidth:0,minHeight:26,textAlign:"start",
};
const triggerStyle:CSSProperties={
  ...rowStyle,flex:"1 1 auto",background:"transparent",color:"inherit",
  border:"1px solid transparent",borderRadius:5,padding:"3px 5px",font:"inherit",cursor:"pointer",
};
const labelStyle:CSSProperties={
  display:"block",minWidth:0,overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap",
};
const countsStyle:CSSProperties={
  display:"inline-flex",flex:"none",gap:4,fontVariantNumeric:"tabular-nums",whiteSpace:"nowrap",
};

function Counts({added,removed,format}:{added:number;removed:number;format:Intl.NumberFormat}) {
  return <span style={countsStyle}>
    <span style={{color:"var(--theme-success)"}}>+{format.format(added)}</span>
    <span style={{color:"var(--theme-error)"}}>−{format.format(removed)}</span>
  </span>;
}

export function ChatChangeSummary({changes,onOpenFile,onReview}:Props) {
  const {locale}=useI18n();
  const disclosureId=useId();
  const [expanded,setExpanded]=useState(false);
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

  return <div className="agent-chat-change-summary" style={containerStyle}>
    <div style={headerStyle}>
      <button type="button" className="agent-chat-change-trigger" aria-expanded={expanded}
        aria-controls={disclosureId} style={triggerStyle} onClick={()=>setExpanded(open=>!open)}>
        <span style={labelStyle} title={text}>{text}</span>
        <Counts {...total} format={format}/>
        <Chevron size={13} aria-hidden="true" style={{flexShrink:0}}/>
      </button>
      {onReview&&<button type="button" className="agent-chat-change-review"
        style={{...triggerStyle,flex:"0 0 auto",paddingInline:7,borderColor:"var(--line)",
          background:"var(--field,var(--panel))",color:"var(--text)"}} onClick={onReview}>
        {word.review}
      </button>}
    </div>
    <div id={disclosureId} hidden={!expanded}>
      {expanded&&<ul aria-label={text} style={{
        margin:0,listStyle:"none",borderTop:"1px solid var(--line)",padding:"3px 4px",
        maxBlockSize:180,overflow:"auto",overscrollBehavior:"contain",
      }}>
        {files.map(file=>{
          const shortName=file.path.split(/[\\/]/).pop()||file.path;
          const body=<>
            <FileDiff size={13} aria-hidden="true" style={{flexShrink:0}}/>
            <bdi style={{...labelStyle,flex:"1 1 auto"}} title={file.path}>{shortName}</bdi>
            <Counts added={file.added} removed={file.removed} format={format}/>
          </>;
          return <li key={file.id}>
            {onOpenFile
              ? <button type="button" className="agent-chat-change-file" title={file.path}
                  aria-label={`${word.open} ${file.path}, +${format.format(file.added)}, −${format.format(file.removed)}`}
                  style={{...triggerStyle,width:"100%"}} onClick={()=>onOpenFile(file.id)}>{body}</button>
              : <span style={{...rowStyle,paddingInline:5}}>{body}</span>}
          </li>;
        })}
      </ul>}
    </div>
  </div>;
}

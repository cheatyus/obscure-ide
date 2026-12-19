import { useI18n } from "../i18n";
import { useEffect, useRef, useState } from "react";
import { FileCode2, X } from "lucide-react";
import "./editor-action-dialog.css";

export type ActionLocation = { id: string; name: string; path: string; start: number; end: number; line: number; column: number; label?: string };
export type RefactorChoice = { refactor: string; action: string; label: string; detail?: string };
export type EditSummary = { id: string; name: string; count: number; samples: readonly {before: string; after: string}[] };
export type EditorDialogModel =
  | { type: "locations"; title: string; locations: readonly ActionLocation[]; groups?: readonly { label: string; items: readonly ActionLocation[] }[]; choose: (row: ActionLocation) => void }
  | { type: "rename"; title: string; name: string; submit: (name: string) => Promise<void> }
  | { type: "refactors"; title: string; choices: readonly RefactorChoice[]; choose: (choice: RefactorChoice) => Promise<void> }
  | { type: "review"; title: string; files: readonly EditSummary[]; apply: () => void };

export function EditorActionDialog({ model, close }: {model: EditorDialogModel; close: () => void}) {
  const { t: tr } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(model.type === "rename" ? model.name : "");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const canRename = model.type === "rename" && name !== model.name
    && /^[$\p{ID_Start}_][$\p{ID_Continue}_\u200c\u200d]*$/u.test(name);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-first]")?.focus();
    if (model.type === "rename") dialog.querySelector("input")?.select();
    return () => dialog.close();
  }, []);

  async function attempt(action: () => void | Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await action(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  return <dialog ref={ref} className="editor-action-sheet" aria-label={model.title}
    onCancel={e=>{e.preventDefault();if(!busy)close();}}>
    <header><strong>{model.title}</strong>
      <button type="button" onClick={close} disabled={busy} aria-label={tr("Fechar diálogo")}><X size={16}/></button>
    </header>
    <div className="editor-action-body">
      {error && <p className="editor-action-error" role="alert">{error}</p>}
      {model.type === "locations" && <>
        <p>{tr("Resultados nos arquivos JS/TS abertos.")}</p>
        {(model.groups??[{label:"",items:model.locations}]).map((group,index)=>
          <section key={group.label+":"+index} className="editor-action-group" aria-label={group.label||undefined}>
            {group.label&&<h3>{group.label}</h3>}
            <div className="editor-action-list">
              {group.items.map((row,i)=><button type="button" key={row.id+":"+row.start+":"+i}
                data-first={(index===0&&i===0)||undefined} onClick={()=>void attempt(()=>model.choose(row))}>
                <FileCode2 size={14}/><span>{row.label ? row.label+" · "+row.name : row.name}</span><small>{row.line}:{row.column}</small>
              </button>)}
              {!group.items.length&&<small>{tr("Nenhuma chamada encontrada nas abas abertas.")}</small>}
            </div>
          </section>)}
      </>}
      {model.type === "rename" && <form onSubmit={e=>{e.preventDefault();if(canRename)void attempt(()=>model.submit(name))}}>
        <p>{tr("Analisa apenas os editores JS/TS abertos. Você poderá conferir as alterações antes de aplicar.")}</p>
        <label>{tr("Novo nome")}<input data-first value={name} maxLength={128} onChange={e=>setName(e.target.value)}
          autoComplete="off" spellCheck={false} disabled={busy}/></label>
        <div className="editor-action-buttons"><button type="button" onClick={close} disabled={busy}>{tr("Cancelar")}</button>
          <button className="primary" type="submit" disabled={!canRename||busy}>{tr(busy?"Calculando…":"Revisar alterações")}</button>
        </div>
      </form>}
      {model.type === "refactors" && <>
        <p>{tr("Opções da análise local em JS/TS. Nenhum arquivo é criado ou salvo automaticamente.")}</p>
        <div className="editor-action-list">
          {model.choices.map((choice,i)=><button type="button" key={choice.refactor+":"+choice.action} disabled={busy}
            data-first={i===0||undefined} onClick={()=>void attempt(()=>model.choose(choice))}>
            <FileCode2 size={14}/><span title={choice.detail}>{choice.label}{choice.detail && <small className="editor-action-detail">{choice.detail}</small>}</span>
          </button>)}
        </div>
      </>}
      {model.type === "review" && <>
        <p>{tr("As mudanças ficam nos editores abertos e só chegam ao disco ao salvar.")}</p>
        <ul className="editor-action-review">
          {model.files.map(file=><li key={file.id}><strong>{file.name}</strong><small>{tr("Alterações: {count}", {count:file.count})}</small>
            {file.samples.map((sample,i)=><div className="editor-action-diff" key={i}>
              <pre aria-label={tr("Antes")}>{sample.before || "∅"}</pre><pre aria-label={tr("Depois")}>{sample.after || "∅"}</pre>
            </div>)}
            {file.count>file.samples.length&&<small>{tr("e mais {count}", {count:file.count-file.samples.length})}</small>}
          </li>)}
        </ul>
        <div className="editor-action-buttons"><button type="button" data-first onClick={close} disabled={busy}>{tr("Cancelar")}</button>
          <button className="primary" type="button" onClick={()=>void attempt(model.apply)} disabled={busy}>{tr("Aplicar aos editores")}</button>
        </div>
      </>}
    </div>
  </dialog>;
}

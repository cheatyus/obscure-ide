import { useI18n } from "../i18n";
import { ChevronUp, Search, X } from "lucide-react";
import { LayoutGroup, m, useReducedMotion } from "motion/react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import "./command-picker.css";

export type PickerCommand = {
  label: string;
  key?: string;
  run: () => void;
  disabled?: boolean;
};

export function PaletteTrigger({
  shortcut,
  expanded,
  open,
  workspaceName,
  busy,
}: {
  shortcut: string;
  expanded: boolean;
  open: () => void;
  workspaceName?: string;
  busy?: boolean;
}) {
  const { t: tr } = useI18n();
  return <button type="button" className="command-button obscure-command-trigger"
    aria-label={tr("Paleta de comandos")} aria-haspopup="dialog" aria-expanded={expanded}
    onClick={open} title={tr("Paleta de comandos")+" ("+shortcut+")"}>
    <Search size={13} aria-hidden="true" />
    {busy && <i className="obscure-command-live-dot" aria-hidden="true" />}
    <span className="obscure-command-placeholder">
      {workspaceName ? <><bdi className="obscure-command-ws">{workspaceName}</bdi><span aria-hidden="true"> · </span></> : null}
      <span>{tr("Buscar comando")}</span>
    </span>
    <Shortcut keys={shortcut} />
  </button>;
}

export function Shortcut({keys}: {keys:string}) {
  return <kbd className="obscure-key-hint" aria-label={keys}>
    {keys.split("+").map((key,i)=>key === "Shift"
      ? <span key={i} className="obs-keycap" aria-hidden="true"><ChevronUp size={11} strokeWidth={2.7} /></span>
      : <span key={i} className="obs-keycap" aria-hidden="true">{key}</span>)}
  </kbd>;
}

const normalize = (text: string) => text.normalize("NFD").replace(/\p{Diacritic}/gu,"")
  .toLowerCase().trim();

export function CommandPicker({ commands, close, run }: {
  commands: readonly PickerCommand[];
  close: () => void;
  run: (command: PickerCommand) => void;
}) {
  const { t: tr } = useI18n();
  const groupId = useId();
  const reduced = useReducedMotion();
  const dialog = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [highlight, setHighlight] = useState<number | null>(null);
  const matches = commands.filter(cmd => normalize(cmd.label).includes(normalize(query)));
  const enabled = matches.map((cmd,i)=>cmd.disabled ? -1 : i).filter(i=>i>=0);

  useEffect(()=>{
    const modal=dialog.current;
    if(!modal) return;
    modal.showModal();
    search.current?.focus();
    return ()=>modal.close();
  },[]);

  function navigate(event:KeyboardEvent<HTMLDialogElement>) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.nativeEvent.isComposing) return;
    if (event.key === "Enter" && document.activeElement === search.current) {
      const command = matches[highlight ?? enabled[0]];
      if (command && !command.disabled) {
        event.preventDefault();
        run(command);
      }
    } else if ((event.key === "ArrowUp" || event.key === "ArrowDown") && enabled.length) {
      event.preventDefault();
      const current = highlight === null ? -1 : enabled.indexOf(highlight);
      const next = event.key === "ArrowDown"
        ? (current+1)%enabled.length
        : current < 0 ? enabled.length-1 : (current-1+enabled.length)%enabled.length;
      const index = enabled[next];
      setHighlight(index);
      const row = list.current?.querySelector<HTMLButtonElement>("[data-command-index='"+index+"']");
      row?.scrollIntoView({block:"nearest"});
      if (document.activeElement !== search.current) row?.focus({preventScroll:true});
    }
  }

  return <dialog ref={dialog} className="palette obscure-command-dialog" aria-label={tr("Paleta de comandos")}
    onKeyDown={navigate} onCancel={event=>{event.preventDefault();close()}}
    onClick={event=>{
      if(event.target!==dialog.current)return;
      const bounds=dialog.current.getBoundingClientRect();
      if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)close();
    }}>
    <div className="palette-input">
      <Search size={16} aria-hidden="true" />
      <input ref={search} value={query} aria-label={tr("Buscar um comando")} placeholder={tr("Buscar um comando…")}
        autoComplete="off" spellCheck={false} onChange={event=>{setQuery(event.target.value);setHighlight(null)}} />
      <span className="palette-match-count tabular-nums" aria-hidden="true">{matches.length}</span>
      <button type="button" title={tr("Fechar (Esc)")} aria-label={tr("Fechar paleta")} onClick={close}><X size={15} /></button>
    </div>
    <LayoutGroup id={`obs-palette-${groupId}`}>
      <div ref={list} className="obscure-command-results" aria-label={tr("Comandos")}>
        {!matches.length && <p role="status">{tr("Nenhum comando encontrado.")}</p>}
        {matches.map((command,i)=><button type="button" key={command.label+"-"+i} className="command-item"
          disabled={command.disabled} data-command-index={i} data-command-highlight={highlight===i||undefined}
          onMouseEnter={()=>setHighlight(command.disabled ? null : i)}
          onClick={()=>run(command)}>
          {highlight === i && (
            <m.span
              layoutId="obs-command-highlight-bg"
              className="obs-command-highlight-bg"
              aria-hidden="true"
              transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 480, damping: 24, mass: 0.65 }}
            />
          )}
          <span className="command-item-label">{command.label}</span>
          {command.key&&<Shortcut keys={command.key}/>}
        </button>)}
      </div>
    </LayoutGroup>
  </dialog>;
}

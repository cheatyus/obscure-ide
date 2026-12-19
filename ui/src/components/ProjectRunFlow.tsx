import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Hammer, X } from "lucide-react";
import { bridge, result, type GameConfiguration, type ProjectRunChoice, type ProjectRunTarget } from "../bridge";
import { useI18n } from "../i18n";
import { PlayGlyph } from "./PlayGlyph";
import "./editor-action-dialog.css";
import "./game-build-dialog.css";

export const samePair = (a: GameConfiguration, b: GameConfiguration) =>
  a.configuration === b.configuration && a.platform === b.platform;
export function preferredTarget(targets: readonly ProjectRunTarget[]) {
  const known = targets.filter(target=>target.preferred);
  return known.length===1 ? known[0] : targets.length===1 ? targets[0] : undefined;
}
type ProjectOptions = { id:string; pairs:GameConfiguration[]; builds:GameConfiguration[]; targets:ProjectRunTarget[] };
const emptyPair:GameConfiguration={configuration:"",platform:""};

export function useProjectOptions(id:string | undefined, name:string | undefined) {
  const [loaded,setLoaded]=useState<ProjectOptions>();
  const [choice,setChoice]=useState<GameConfiguration>(emptyPair);
  const [error,setError]=useState("");
  useEffect(()=>{
    if(!id)return;
    let live=true;
    const api=window.pywebview?.api;
    setLoaded(undefined);setChoice(emptyPair);setError("");
    void Promise.allSettled([
      Promise.resolve().then(()=>{
        const request=api?.session_project_run_targets?.(id);
        return request ? result(request) : [];
      }),
      Promise.resolve().then(()=>{
        const request=api?.session_project_build_configurations?.(id);
        return request ? result(request) : [];
      }),
    ]).then(([runnable,buildable])=>{
      if(!live)return;
      const targets=runnable.status==="fulfilled" ? runnable.value.filter(row=>row.id && row.configurations.length) : [];
      const builds=buildable.status==="fulfilled" ? buildable.value : [];
      const all=[...builds,...targets.flatMap(row=>row.configurations)];
      const pairs=all.filter((pair,i)=>all.findIndex(value=>samePair(value,pair))===i);
      const remembered=preferredTarget(targets)?.preferredConfiguration;
      const debug=pairs.filter(pair=>pair.configuration.toLowerCase()==="debug" && pair.platform.toLowerCase()==="x64");
      const selected=(remembered && pairs.find(pair=>samePair(pair,remembered))) ||
        (debug.length===1 ? debug[0] : pairs.length===1 ? pairs[0] : undefined);
      setChoice(selected ?? emptyPair);
      setLoaded({id,pairs,targets,builds});
      const failed=runnable.status==="rejected" ? runnable.reason : buildable.status==="rejected" ? buildable.reason : null;
      if(!pairs.length && failed instanceof Error)setError(failed.message);
    });
    return ()=>{live=false;};
  },[id,name]);
  const current=loaded?.id===id ? loaded : undefined;
  const pairs=current?.pairs ?? [];
  const selected=pairs.find(pair=>samePair(pair,choice));
  const eligible=selected ? (current?.targets ?? []).filter(target=>target.configurations.some(pair=>samePair(pair,selected))) : [];
  const buildable=!!selected && !!current?.builds.some(pair=>samePair(pair,selected));
  const configurations=[...new Set(pairs.map(pair=>pair.configuration))];
  const platforms=[...new Set(pairs.filter(pair=>pair.configuration===choice.configuration).map(pair=>pair.platform))];
  return {loading:!!id&&!current,error,choice,selected,eligible,buildable,configurations,platforms,
    configuration(configuration:string) {
      const choices=[...new Set(pairs.filter(pair=>pair.configuration===configuration).map(pair=>pair.platform))];
      setChoice(old=>({configuration,platform:choices.includes(old.platform) ? old.platform
        : choices.length===1 ? choices[0] : ""}));
    },
    platform(platform:string) { setChoice(old=>({...old,platform})); },
    remember(selection:ProjectRunChoice) {
      setLoaded(old=>old?.id===id && old ? {...old,targets:old.targets.map(row=>{
        const preferred=row.id===selection.targetId;
        return {...row,preferred,preferredConfiguration:preferred
          ? {configuration:selection.configuration,platform:selection.platform} : undefined};
      })} : old);
    },
  };
}
export type ProjectOptionsState = ReturnType<typeof useProjectOptions>;

export function ProjectToolbar({options, busy, canPlay, canBuild, play, build, solution, playKey, buildKey, playRef, stopControl, playOccupied, children}: {
  options:ProjectOptionsState; busy:boolean; canPlay:boolean; canBuild:boolean;
  play:(anchor:HTMLButtonElement)=>void; build:()=>void; solution:boolean; playKey?:string; buildKey?:string;
  playRef:React.Ref<HTMLButtonElement>; stopControl?:React.ReactNode; playOccupied?:boolean; children?:React.ReactNode;
}) {
  const {t}=useI18n();
  const start=t("Iniciar sem depurar");
  const buildName=t(solution ? "Compilar solução" : "Compilar projeto ativo");
  const next=preferredTarget(options.eligible);
  const unavailable=t(options.loading ? "Consultando configurações do projeto…"
    : "Selecione uma configuração e plataforma disponíveis.");
  const runHint=canPlay ? t("Executa o resultado já compilado, sem compilar.")
    : playOccupied ? t("Pare a execução atual antes de iniciar outra.") : options.error || (options.selected && !options.loading ? t("Nenhum projeto de inicialização foi encontrado.") : unavailable);
  return <div className="project-start-toolbar" role="group" aria-label={t("Controles do projeto")} data-project-start-toolbar>
    <select aria-label={t("Configuração")} title={t("Configuração")} data-project-run-configuration
      value={options.choice.configuration} disabled={busy || !options.configurations.length}
      onChange={event=>options.configuration(event.target.value)}>
      <option value="">{t("Configuração")}</option>
      {options.configurations.map(value=><option key={value} value={value}>{value}</option>)}
    </select>
    <select aria-label={t("Plataforma")} title={t("Plataforma")} data-project-run-platform
      value={options.choice.platform} disabled={busy || !options.platforms.length}
      onChange={event=>options.platform(event.target.value)}>
      <option value="">{t("Plataforma")}</option>
      {options.platforms.map(value=><option key={value} value={value}>{value}</option>)}
    </select>
    <button ref={playRef} type="button" data-launch-project aria-label={start} aria-keyshortcuts={playKey}
      aria-description={runHint} aria-disabled={!canPlay} aria-busy={busy || options.loading}
      title={canPlay ? start+(playKey ? " ("+playKey+")" : "") : runHint}
      onClick={event=>{if(canPlay)play(event.currentTarget);}}>
      <PlayGlyph size={14}/>
      {next && <span>{next.name}</span>}
    </button>
    {stopControl}
    <button type="button" data-run-active-file data-file-action="build" aria-label={buildName} aria-keyshortcuts={buildKey}
      aria-disabled={!canBuild} title={buildName+(buildKey ? " ("+buildKey+")" : "")}
      onClick={()=>{if(canBuild)build();}}><Hammer size={14} aria-hidden="true"/></button>
    {children}
  </div>;
}

export type ProjectRunIntent = {
  uid:string; id:string; name:string; anchor:HTMLButtonElement;
  choose?:boolean; pair:GameConfiguration; targets:ProjectRunTarget[];
};

export function ProjectRunFlow({intent,busy,launch,close,notify}: {
  intent:ProjectRunIntent; busy:boolean;
  launch:(choice:ProjectRunChoice,error:(message:string)=>void)=>Promise<boolean>;
  close:(restoreFocus:boolean)=>void; notify:(message:string)=>void;
}) {
  const {t}=useI18n();
  const latest=useRef({launch,close,notify,t});
  latest.current={launch,close,notify,t};
  const preferred=preferredTarget(intent.targets);
  const automatic=!intent.choose && !!preferred;
  const [selected,setSelected]=useState(preferred?.id ?? "");
  const [pending,setPending]=useState(false);
  const [error,setError]=useState("");
  const modal=useRef<HTMLDialogElement>(null);
  const confirming=useRef(false);
  const description=useId();
  const title=t("Iniciar sem depurar");

  useEffect(()=>{
    if(!automatic || !preferred)return;
    let live=true;
    void (async()=>{
      try {
        await latest.current.launch({targetId:preferred.id,...intent.pair},
          message=>{if(live)latest.current.notify(message);});
      } catch(cause) {
        if(live)latest.current.notify(cause instanceof Error && cause.message ? cause.message
          : latest.current.t("A execução deste projeto não está disponível."));
      }
      if(live)latest.current.close(false);
    })();
    return ()=>{live=false;};
  },[automatic,preferred,intent]);

  useEffect(()=>{
    if(automatic)return;
    const dialog=modal.current;
    dialog?.showModal();dialog?.querySelector("select")?.focus({preventScroll:true});
    return ()=>dialog?.close();
  },[automatic]);

  async function submit() {
    if(!selected || busy || pending || confirming.current)return;
    confirming.current=true;
    setPending(true);setError("");
    try {
      if(await launch({targetId:selected,...intent.pair},setError))close(false);
    } catch(cause) {
      setError(cause instanceof Error && cause.message ? cause.message : t("A execução deste projeto não está disponível."));
    } finally {
      confirming.current=false;setPending(false);
    }
  }
  return !automatic && createPortal(<dialog ref={modal} className="editor-action-sheet game-build-dialog" data-project-run-dialog
    aria-label={title} aria-describedby={description} onCancel={event=>{event.preventDefault();if(!pending)close(true);}}>
    <header><strong>{title}</strong>
      <button type="button" disabled={pending} onClick={()=>close(true)} aria-label={t("Fechar diálogo")}><X size={16}/></button>
    </header>
    <form className="editor-action-body" onSubmit={event=>{event.preventDefault();void submit();}}>
      <p className="game-build-project" title={intent.name}>{intent.name} · {intent.pair.configuration} | {intent.pair.platform}</p>
      <p id={description}>{t("Escolha o projeto de inicialização. O resultado já compilado será executado sem uma nova compilação.")}</p>
      {error && <p className="editor-action-error" role="alert">{error}</p>}
      <div className="game-build-options">
        <label className="project-run-target">{t("Projeto de inicialização")}
          <select data-project-run-target value={selected} disabled={pending}
            onChange={event=>{setSelected(event.target.value);setError("");}}>
            <option value="">{t("Selecionar…")}</option>
            {intent.targets.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
          </select>
        </label>
      </div>
      <div className="editor-action-buttons">
        <button type="button" onClick={()=>close(true)} disabled={pending}>{t("Cancelar")}</button>
        <button className="primary" type="submit" data-project-run-submit disabled={!selected || busy || pending}>{title}</button>
      </div>
    </form>
  </dialog>,document.body);
}

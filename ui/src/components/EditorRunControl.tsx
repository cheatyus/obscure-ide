import { useEffect, useRef, useState } from "react";
import { Bug, ChevronDown, FolderOpen, Gamepad2, Hammer, PackageCheck } from "lucide-react";
import type { FileActionCapability, RunAction, RunCapability } from "../bridge";
import { useI18n } from "../i18n";
import { defaultFileAction, fileActions } from "../run-active-file";
import { ContextMenu, type MenuAction } from "./ContextMenu";
import { PlayGlyph } from "./PlayGlyph";
import { GameBuildDialog, type GameProject } from "./GameBuildDialog";
import "./editor-run-control.css";

const labels = {
  run: { menu: "Executar", full: "Executar arquivo ativo", hint: "Executar com {tool}", icon: PlayGlyph },
  build: { menu: "Compilar", full: "Compilar projeto ativo", hint: "Compilar com {tool}", icon: Hammer },
  release: { menu: "Compilar em Release", full: "Compilar em Release", hint: "Compilar em Release com {tool}", icon: PackageCheck },
  debug: { menu: "Depurar", full: "Depurar arquivo ativo", hint: "Depurar com {tool}", icon: Bug },
} as const;

export function EditorRunControl({ capability, dirty, busy, run, game, chooseExecutable, chooseStartup, buildKey, hidePrimary, buildEnabled, playOccupied, runStop }: {
  capability: RunCapability;
  dirty: boolean;
  busy: boolean;
  run: (action: RunAction) => void;
  game?: GameProject;
  chooseExecutable?: () => void;
  chooseStartup?: (anchor:HTMLButtonElement) => void;
  buildKey?: string;
  hidePrimary?: boolean;
  buildEnabled?: boolean;
  playOccupied?: boolean;
  runStop?: React.ReactNode;
}) {
  const { t } = useI18n();
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const optionsButton = useRef<HTMLButtonElement>(null);
  const [gameOpen, setGameOpen] = useState(false);
  const actions = fileActions(capability);
  const api = window.pywebview?.api;
  const gameOption = game && typeof api?.session_game_configurations === "function"
    && typeof api.session_game_build_and_run === "function" ? game : undefined;
  const hasGameOption = !!gameOption;
  const hasMenu = actions.length > 1 || hasGameOption || !!chooseExecutable || !!chooseStartup;
  const primary = defaultFileAction(capability);
  useEffect(() => { if (!hasMenu) setAnchor(null); }, [hasMenu]);
  useEffect(() => { if (!hasGameOption) setGameOpen(false); }, [hasGameOption]);
  if (!primary) return null;
  const TitleIcon = labels[primary.id].icon;
  const primaryTitle = t(labels[primary.id].full);
  const menuLabel = t("Opções de execução");
  function blocked(action: FileActionCapability) {
    const build = action.id === "build" || action.id === "release";
    if (action.id==="run" && playOccupied) return t("Pare a execução atual antes de iniciar outra.");
    if (dirty) return t(build ? "Salve o projeto antes de compilar." : "Salve o arquivo antes de executar.");
    if (!action.available) return action.reason || t(build
      ? "A ferramenta para compilar este projeto não está disponível."
      : "A ferramenta para executar este arquivo não está disponível.");
    if (busy) return t("Aguarde a operação atual do terminal.");
    return "";
  }
  function hint(action: FileActionCapability) {
    return action.tool
      ? t(labels[action.id].hint, { tool: action.tool }) + (action.target ? " · " + action.target : "")
      : undefined;
  }
  const reason = blocked(primary), description = reason || hint(primary);
  const gameReason = gameOption && playOccupied ? t("Pare a execução atual antes de iniciar outra.") : gameOption ? blocked({
    id:"build",available:capability.gameBuildAndRunAvailable === true,reason:capability.gameBuildAndRunReason,
  }) : "";
  const items: MenuAction[] = anchor ? actions.map(action=>{
    const reason = blocked(action);
    return {label:t(labels[action.id].menu),title:reason || hint(action),icon:labels[action.id].icon,
      disabled:!!reason || (action.id==="build" && buildEnabled===false),key:action.id==="build" ? buildKey : undefined,run:()=>run(action.id)};
  }) : [];
  if (anchor && gameOption) items.push({
    label:t("Compilar e executar"),title:gameReason || t("Iniciar após compilar, sem depurador"),
    group:t("Projeto C++"),icon:Gamepad2,disabled:!!gameReason,run:()=>setGameOpen(true),
  });
  if (anchor && chooseStartup) items.push({
    label:t("Escolher projeto de inicialização…"),group:t("Outros"),icon:PlayGlyph,disabled:busy,
    run:()=>{if(optionsButton.current)chooseStartup(optionsButton.current);},
  });
  if (anchor && chooseExecutable) items.push({
    label:t("Escolher e executar .exe…"),title:t("Executa um .exe existente, sem compilar."),
    group:t("Outros"),icon:FolderOpen,disabled:busy||playOccupied,run:chooseExecutable,
  });
  return <div className="editor-run-control" role="group" aria-label={menuLabel}>
    {!hidePrimary && <button type="button" className="editor-run-file" data-run-active-file data-file-action={primary.id}
      aria-label={primaryTitle} aria-description={description} aria-disabled={!!reason}
      aria-keyshortcuts={primary.id==="build" ? buildKey : undefined}
      title={description || primaryTitle} onClick={()=>{if (!reason) run(primary.id);}}>
      <TitleIcon size={14} fill={primary.id === "run" ? "currentColor" : undefined} aria-hidden="true"/>
    </button>}
    {runStop}
    {hasMenu && <>
      <button ref={optionsButton} type="button" className="editor-run-options" data-run-file-options
        aria-label={menuLabel} title={menuLabel} aria-haspopup="menu" aria-expanded={!!anchor}
        onClick={event=>setAnchor(anchor ? null : event.currentTarget)} onKeyDown={event=>{
          if(event.key==="ArrowDown"){event.preventDefault();setAnchor(event.currentTarget);}
        }}>
        <ChevronDown size={12} aria-hidden="true"/>
      </button>
      {anchor && <ContextMenu kind="editor-run" title={menuLabel} position={{anchor}} dismiss={()=>setAnchor(null)}
        actions={items}/>}
    </>}
    {gameOpen && gameOption && <GameBuildDialog project={gameOption} blocked={gameReason}
      close={launched=>{
        setGameOpen(false);
        if (!launched) requestAnimationFrame(()=>optionsButton.current?.focus({preventScroll:true}));
      }}/>}
  </div>;
}

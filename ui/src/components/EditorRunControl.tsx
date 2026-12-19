import { useEffect, useState } from "react";
import { Bug, ChevronDown, Hammer, PackageCheck, Play } from "lucide-react";
import type { FileActionCapability, RunAction, RunCapability } from "../bridge";
import { useI18n } from "../i18n";
import { defaultFileAction, fileActions } from "../run-active-file";
import { ContextMenu } from "./ContextMenu";
import "./editor-run-control.css";

const labels = {
  run: { menu: "Executar", full: "Executar arquivo ativo", hint: "Executar com {tool}", icon: Play },
  build: { menu: "Compilar", full: "Compilar projeto ativo", hint: "Compilar com {tool}", icon: Hammer },
  release: { menu: "Compilar em Release", full: "Compilar em Release", hint: "Compilar em Release com {tool}", icon: PackageCheck },
  debug: { menu: "Depurar", full: "Depurar arquivo ativo", hint: "Depurar com {tool}", icon: Bug },
} as const;

export function EditorRunControl({ capability, dirty, busy, run }: {
  capability: RunCapability;
  dirty: boolean;
  busy: boolean;
  run: (action: RunAction) => void;
}) {
  const { t } = useI18n();
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const actions = fileActions(capability);
  const primary = defaultFileAction(capability);
  useEffect(() => { if (actions.length <= 1) setAnchor(null); }, [actions.length]);
  if (!primary) return null;
  const TitleIcon = labels[primary.id].icon;
  const primaryTitle = t(labels[primary.id].full);
  const menuLabel = t("Opções de execução");
  function blocked(action: FileActionCapability) {
    const build = action.id === "build" || action.id === "release";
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
  return <div className="editor-run-control" role="group" aria-label={menuLabel}>
    <button type="button" className="editor-run-file" data-run-active-file data-file-action={primary.id}
      aria-label={primaryTitle} aria-description={description} aria-disabled={!!reason}
      title={description || primaryTitle} onClick={()=>{if (!reason) run(primary.id);}}>
      <TitleIcon size={14} fill={primary.id === "run" ? "currentColor" : undefined} aria-hidden="true"/>
    </button>
    {actions.length > 1 && <>
      <button type="button" className="editor-run-options" data-run-file-options
        aria-label={menuLabel} title={menuLabel} aria-haspopup="menu" aria-expanded={!!anchor}
        onClick={event=>setAnchor(anchor ? null : event.currentTarget)} onKeyDown={event=>{
          if(event.key==="ArrowDown"){event.preventDefault();setAnchor(event.currentTarget);}
        }}>
        <ChevronDown size={12} aria-hidden="true"/>
      </button>
      {anchor && <ContextMenu kind="editor-run" title={menuLabel} position={{anchor}} dismiss={()=>setAnchor(null)}
        actions={actions.map(action=>{
          const reason = blocked(action);
          return {label:t(labels[action.id].menu),title:reason || hint(action),icon:labels[action.id].icon,
            disabled:!!reason,run:()=>run(action.id)};
        })}/>}
    </>}
  </div>;
}

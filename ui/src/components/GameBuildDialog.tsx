import { useEffect, useId, useRef, useState } from "react";
import { X } from "lucide-react";
import { createPortal } from "react-dom";
import { bridge, result, type GameConfiguration } from "../bridge";
import { useI18n } from "../i18n";
import "./editor-action-dialog.css";
import "./game-build-dialog.css";

export type GameProject = {
  id: string;
  name: string;
  run: (choice: GameConfiguration, error: (text: string) => void) => Promise<boolean>;
};

export function GameBuildDialog({ project, close, blocked }: {
  project: GameProject; close: (launched?: boolean) => void; blocked: string;
}) {
  const { t } = useI18n();
  const description = useId();
  const modal = useRef<HTMLDialogElement>(null);
  const configured = useRef<HTMLSelectElement>(null);
  const confirming = useRef(false);
  const [options, setOptions] = useState<GameConfiguration[] | null>(null);
  const [configuration, setConfiguration] = useState("");
  const [platform, setPlatform] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const configurations = [...new Set(options?.map(option=>option.configuration))];
  const platforms = [...new Set(options?.filter(option=>option.configuration===configuration).map(option=>option.platform))];
  const canStart = !!options?.some(option=>option.configuration===configuration && option.platform===platform)
    && !blocked && !pending;
  const title = t("Compilar e executar");

  useEffect(() => {
    const dialog = modal.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  useEffect(() => {
    let current = true;
    void (async () => {
      try {
        const request = bridge().session_game_configurations?.(project.id);
        if (!request) {
          setOptions([]);
          setError(t("Não foi possível consultar as configurações do projeto."));
          return;
        }
        const pairs = await result(request);
        if (!current) return;
        setOptions(pairs.filter(pair=>typeof pair.configuration === "string" && !!pair.configuration
          && typeof pair.platform === "string" && !!pair.platform));
      } catch (cause) {
        if (!current) return;
        setOptions([]);
        setError(cause instanceof Error && cause.message ? cause.message : t("Não foi possível consultar as configurações do projeto."));
      }
    })();
    return () => { current = false; };
  }, [project.id, t]);
  useEffect(() => {
    if (options?.length) configured.current?.focus({ preventScroll:true });
  }, [options]);

  async function submit() {
    if (!canStart || confirming.current) return;
    confirming.current = true;
    setPending(true);
    setError("");
    try {
      if (await project.run({configuration,platform}, setError)) close(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("Compilar e executar não está disponível para este projeto."));
    } finally {
      confirming.current = false;
      setPending(false);
    }
  }
  return createPortal(<dialog ref={modal} className="editor-action-sheet game-build-dialog" data-game-build-dialog
    aria-label={title} aria-describedby={description} onCancel={event=>{
      event.preventDefault(); if(!pending)close();
    }}>
    <header><strong>{title}</strong>
      <button type="button" disabled={pending} onClick={()=>close()} aria-label={t("Fechar diálogo")}><X size={16}/></button>
    </header>
    <form className="editor-action-body" onSubmit={event=>{event.preventDefault();void submit();}}>
      <p className="game-build-project" title={project.name}>{project.name}</p>
      <p id={description}>{t("Se a compilação for bem-sucedida, o aplicativo abre sem depurador.")}</p>
      {!options && <p role="status">{t("Consultando configurações do projeto…")}</p>}
      {error && <p className="editor-action-error" role="alert">{error}</p>}
      {options && !options.length && !error && <p role="status">{t("Nenhuma configuração de aplicativo foi encontrada neste projeto.")}</p>}
      {!!options?.length && <div className="game-build-options">
        <label>{t("Configuração")}<select ref={configured} data-game-configuration value={configuration} disabled={pending}
          onChange={event=>{setConfiguration(event.target.value);setPlatform("");setError("");}}>
          <option value="">{t("Selecionar…")}</option>
          {configurations.map(value=><option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>{t("Plataforma")}<select data-game-platform value={platform} disabled={!platforms.length || pending}
          onChange={event=>{setPlatform(event.target.value);setError("");}}>
          <option value="">{t("Selecionar…")}</option>
          {platforms.map(value=><option key={value} value={value}>{value}</option>)}
        </select></label>
      </div>}
      <div className="editor-action-buttons">
        <button type="button" onClick={()=>close()} disabled={pending}>{t("Cancelar")}</button>
        <button className="primary" type="submit" data-game-build-run disabled={!canStart}
          title={blocked || undefined}>{title}</button>
      </div>
    </form>
  </dialog>, document.body);
}

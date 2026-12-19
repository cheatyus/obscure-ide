import { useI18n } from "../i18n";
import {
  ArrowUpRight,
  FolderOpen,
  FilePlus2,
  FileCode2,
  Command,
  Keyboard,
} from "lucide-react";
export function Welcome({
  folder,
  file,
  newFile,
  commands,
}: {
  folder: () => void;
  file: () => void;
  newFile: () => void;
  commands: () => void;
}) {
  const { t: tr } = useI18n();
  return (
    <section className="welcome" data-testid="welcome">
      <div className="welcome-scroll">
        <div className="welcome-content">
          <div className="welcome-brand">
            <i />
            {tr("PROJETOS E ARQUIVOS")}
          </div>
          <h1>
            {tr("Espaço de trabalho")}<span>.</span>
          </h1>
          <p>{tr("Abra um projeto para começar a editar.")}</p>
          <div className="launchers">
            <button className="launch main-launch" onClick={folder}>
              <FolderOpen size={22} />
              <span>
                <strong>{tr("Abrir pasta")}</strong>
                <small>{tr("Explorar um projeto")}</small>
              </span>
              <ArrowUpRight size={14} />
            </button>
            <button className="launch" onClick={file}>
              <FileCode2 size={22} />
              <span>
                <strong>{tr("Abrir arquivo")}</strong>
                <small>{tr("Editar um documento")}</small>
              </span>
              <ArrowUpRight size={14} />
            </button>
          </div>
          <div className="shortcut-title">
            <Keyboard size={14} />
            <span>{tr("ACESSO RÁPIDO")}</span>
            <i />
          </div>
          <button className="shortcut" onClick={newFile}>
            <FilePlus2 size={15} />
            {tr("Novo arquivo")}
            <span>
              <kbd>Ctrl</kbd>
              <kbd>N</kbd>
            </span>
          </button>
          <button className="shortcut" onClick={commands}>
            <Command size={15} />
            {tr("Paleta de comandos")}
            <span>
              <kbd>Ctrl</kbd>
              <kbd>Shift</kbd>
              <kbd>P</kbd>
            </span>
          </button>
        </div>
      </div>
      <div className="welcome-watermark" aria-hidden="true">
        <span>O</span>
      </div>
    </section>
  );
}

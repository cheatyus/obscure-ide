import { useI18n } from "../i18n";
import { Copy, Minus, Square, X } from "lucide-react";

type Props = {
  minimize: () => void;
  toggleMaximize: () => void;
  close: () => void;
  maximized?: boolean;
};

export function WindowControls({
  minimize,
  toggleMaximize,
  close,
  maximized = false,
}: Props) {
  const { t: tr } = useI18n();
  const maximizeLabel = tr(maximized ? "Restaurar janela" : "Maximizar janela");
  return (
    <div className="app-window-controls" role="group" aria-label={tr("Controles da janela")}>
      <button
        type="button"
        aria-label={tr("Minimizar janela")}
        title={tr("Minimizar janela")}
        onClick={minimize}
      >
        <Minus aria-hidden="true" />
      </button>
      <button
        type="button"
        aria-label={maximizeLabel}
        title={maximizeLabel}
        onClick={toggleMaximize}
      >
        {maximized ? <Copy aria-hidden="true" /> : <Square aria-hidden="true" />}
      </button>
      <button
        type="button"
        className="app-window-close"
        aria-label={tr("Fechar janela")}
        title={tr("Fechar janela")}
        onClick={close}
      >
        <X aria-hidden="true" />
      </button>
    </div>
  );
}

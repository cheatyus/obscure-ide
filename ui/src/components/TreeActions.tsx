import { useI18n } from "../i18n";
import { useEffect, useRef, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import type { Entry } from "../bridge";

export type TreeAction = "rename" | "trash";
export type TreeMenu = { entry: Entry; x: number; y: number };
export type Mutation = { entry: Entry; kind: TreeAction };

export function MutationDialog({
  action,
  busy,
  error,
  onCancel,
  submit,
}: {
  action: Mutation;
  busy: boolean;
  error: string;
  onCancel: () => void;
  submit: (name: string) => void;
}) {
  const { t: tr } = useI18n();
  const [name, setName] = useState(action.entry.name);
  const isTrash = action.kind === "trash",
    changed = name !== action.entry.name;
  const invalid =
    !changed ||
    !name ||
    /[\x00-\x1f<>:"/\\|?*]/.test(name) ||
    /^[. ]+$/.test(name) ||
    /[. ]$/.test(name);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);
  return (
    <div className="backdrop">
      <form
        className="dialog"
        role={isTrash ? "alertdialog" : "dialog"}
        aria-modal="true"
        aria-label={
          tr(isTrash ? "Confirmar mover para recuperação" : "Renomear arquivo ou pasta")
        }
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy && (isTrash || !invalid)) submit(name);
        }}
      >
        <div className="dialog-icon">
          {isTrash ? <Trash2 size={20} /> : <Pencil size={20} />}
        </div>
        <h2>
          {tr(isTrash ? "Mover para recuperação?" : action.entry.kind === "dir" ? "Renomear pasta" : "Renomear arquivo")}
        </h2>
        {isTrash ? (
          <p>
            {tr(action.entry.kind === "dir"
              ? "A pasta {name} e seu conteúdo serão movidos para a pasta de recuperação do Obscure. Nada será apagado nesta operação."
              : "O arquivo {name} será movido para a pasta de recuperação do Obscure. Nada será apagado nesta operação.", {name:action.entry.name})}
          </p>
        ) : (
          <label style={{ display: "grid", gap: 8, margin: "12px 0 16px" }}>
            {tr("Novo nome")}
            <input
              ref={input}
              maxLength={240}
              value={name}
              disabled={busy}
              aria-label={tr("Novo nome")}
              onChange={(e) => setName(e.target.value)}
              style={{
                padding: "6px 8px",
                border: "1px solid var(--line)",
                borderRadius: 4,
              }}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="dialog-actions">
          <button
            type="button"
            autoFocus={isTrash}
            onClick={onCancel}
            disabled={busy}
          >
            {tr("Cancelar")}
          </button>
          <button
            type="submit"
            className="primary"
            disabled={busy || (!isTrash && invalid)}
          >
            {tr(isTrash ? "Mover para recuperação do Obscure" : "Renomear")}
          </button>
        </div>
      </form>
    </div>
  );
}

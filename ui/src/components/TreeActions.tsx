import { useEffect, useRef, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import type { Entry } from "../bridge";

export type TreeAction = "rename" | "trash";
export type TreeMenu = { entry: Entry; x: number; y: number };
export type Mutation = { entry: Entry; kind: TreeAction };

export function ExplorerMenu({
  menu,
  dismiss,
  select,
}: {
  menu: TreeMenu;
  dismiss: () => void;
  select: (kind: TreeAction) => void;
}) {
  const place = useRef<HTMLDivElement>(null);
  useEffect(() => {
    place.current?.querySelector("button")?.focus();
    const off = (e: MouseEvent) => {
      if (!place.current?.contains(e.target as Node)) dismiss();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        dismiss();
      }
    };
    window.addEventListener("click", off);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("click", off);
      window.removeEventListener("keydown", key);
    };
  }, [menu]);
  return (
    <div
      ref={place}
      className="tree-context dropdown"
      role="menu"
      aria-label={"Ações de " + menu.entry.name}
      style={{
        position: "fixed",
        zIndex: 50,
        left: Math.max(4, Math.min(menu.x, window.innerWidth - 225)),
        top: Math.max(4, Math.min(menu.y, window.innerHeight - 84)),
      }}
    >
      <button role="menuitem" onClick={() => select("rename")}>
        <Pencil size={14} /> Renomear
      </button>
      <button role="menuitem" onClick={() => select("trash")}>
        <Trash2 size={14} /> Mover para recuperação do Obscure
      </button>
    </div>
  );
}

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
          isTrash
            ? "Confirmar mover para recuperação"
            : "Renomear arquivo ou pasta"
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
          {isTrash
            ? "Mover para recuperação?"
            : "Renomear " + (action.entry.kind === "dir" ? "pasta" : "arquivo")}
        </h2>
        {isTrash ? (
          <p>
            <strong>{action.entry.name}</strong>{" "}
            {action.entry.kind === "dir"
              ? "e seu conteúdo serão movidos"
              : "será movido"}{" "}
            para a pasta de recuperação do Obscure. Nada será apagado nesta
            operação.
          </p>
        ) : (
          <label style={{ display: "grid", gap: 8, margin: "12px 0 16px" }}>
            Novo nome
            <input
              ref={input}
              maxLength={240}
              value={name}
              disabled={busy}
              aria-label="Novo nome"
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
            Cancelar
          </button>
          <button
            type="submit"
            className="primary"
            disabled={busy || (!isTrash && invalid)}
          >
            {isTrash ? "Mover para recuperação do Obscure" : "Renomear"}
          </button>
        </div>
      </form>
    </div>
  );
}

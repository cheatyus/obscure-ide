import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Circle,
  FilePlus2,
  FolderPlus,
  ListTree,
  MoreHorizontal,
  RefreshCw,
  X,
} from "lucide-react";
import type {
  Entry,
  RecentWorkspace,
  Tab,
  TimelineEvent,
  WorkspaceSettings,
} from "../bridge";
import { FileGlyph } from "./FileIcon";
import "./explorer-workbench.css";

export type ExplorerSection =
  | "editors"
  | "folders"
  | "outline"
  | "timeline"
  | "npm"
  | "chat";
export type ExplorerAction = {
  label: string;
  run: () => void;
  disabled?: boolean;
  title?: string;
  danger?: boolean;
  key?: string;
  breakBefore?: boolean;
};
export const sections: Record<ExplorerSection, string> = {
  editors: "Editores abertos",
  folders: "Pastas",
  outline: "Estrutura",
  timeline: "Linha do tempo",
  npm: "Scripts NPM",
  chat: "Rascunho de chat",
};
export const defaultSections = new Set<ExplorerSection>(["editors", "folders"]);
export type ContextPosition = { x: number; y: number };

export function ExplorerContext({
  title,
  position,
  actions,
  dismiss,
}: {
  title: string;
  position: ContextPosition;
  actions: ExplorerAction[];
  dismiss: () => void;
}) {
  const node = useRef<HTMLDivElement>(null);
  const height = Math.min(
    Math.max(actions.length * 31 + 12, 44),
    window.innerHeight - 30,
  );
  useEffect(() => {
    node.current
      ?.querySelector<HTMLButtonElement>("button:not([disabled])")
      ?.focus();
    const off = (e: MouseEvent) => {
      if (!node.current?.contains(e.target as Node)) dismiss();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        dismiss();
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const elements = Array.from(
          node.current?.querySelectorAll<HTMLButtonElement>(
            "button:not([disabled])",
          ) || [],
        );
        if (!elements.length) return;
        e.preventDefault();
        const i = elements.findIndex((el) => el === document.activeElement);
        elements[
          (i + (e.key === "ArrowDown" ? 1 : -1) + elements.length) %
            elements.length
        ]?.focus();
      }
    };
    window.addEventListener("mousedown", off);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("mousedown", off);
      window.removeEventListener("keydown", key);
    };
  }, [position.x, position.y]);
  return (
    <div
      ref={node}
      className="tree-context dropdown explorer-context"
      role="menu"
      aria-label={title}
      style={{
        left: Math.max(5, Math.min(position.x, window.innerWidth - 292)),
        top: Math.max(5, Math.min(position.y, window.innerHeight - height - 5)),
        maxHeight: height,
      }}
    >
      {actions.map((a) => (
        <button
          type="button"
          role="menuitem"
          key={a.label}
          disabled={a.disabled}
          title={a.title}
          className={
            (a.danger ? "menu-danger " : "") +
            (a.breakBefore ? "context-separator" : "")
          }
          onClick={() => {
            dismiss();
            a.run();
          }}
        >
          <span>{a.label}</span>
          {a.key && <kbd>{a.key}</kbd>}
        </button>
      ))}
    </div>
  );
}
export function ExplorerToolbar({
  create,
  refresh,
  collapse,
  sectionsMenu,
  canCreate,
}: {
  create: (kind: "file" | "dir") => void;
  refresh: () => void;
  collapse: () => void;
  sectionsMenu: () => void;
  canCreate: boolean;
}) {
  return (
    <div className="explorer-tools">
      <button
        title="Novo arquivo"
        aria-label="Criar arquivo na pasta"
        disabled={!canCreate}
        onClick={() => create("file")}
      >
        <FilePlus2 size={15} />
      </button>
      <button
        title="Nova pasta"
        aria-label="Criar pasta"
        disabled={!canCreate}
        onClick={() => create("dir")}
      >
        <FolderPlus size={15} />
      </button>
      <button
        title="Atualizar explorador"
        aria-label="Atualizar explorador"
        disabled={!canCreate}
        onClick={refresh}
      >
        <RefreshCw size={14} />
      </button>
      <button
        title="Recolher pastas"
        aria-label="Recolher pastas"
        disabled={!canCreate}
        onClick={collapse}
      >
        <ListTree size={14} />
      </button>
      <button
        title="Painéis do explorador"
        aria-label="Painéis do explorador"
        onClick={sectionsMenu}
      >
        <MoreHorizontal size={16} />
      </button>
    </div>
  );
}
export function ExplorerSectionBox({
  section,
  open,
  toggle,
  children,
  extra,
}: {
  section: ExplorerSection;
  open: boolean;
  toggle: () => void;
  children: ReactNode;
  extra?: ReactNode;
}) {
  return (
    <div className="explorer-section">
      <div className="explorer-section-header">
        <button type="button" aria-expanded={open} onClick={toggle}>
          {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          <span>{sections[section]}</span>
        </button>
        {extra}
      </div>
      {open && children}
    </div>
  );
}
export function OpenEditors({
  tabs,
  selected,
  open,
  close,
}: {
  tabs: Tab[];
  selected: string;
  open: (tab: Tab) => void;
  close: (uid: string) => void;
}) {
  if (!tabs.length)
    return <p className="explorer-hint">Nenhum editor aberto.</p>;
  return (
    <div className="open-editors">
      {tabs.map((t) => (
        <div
          className={"open-editor " + (t.uid === selected ? "selected" : "")}
          key={t.uid}
        >
          <button
            title={t.name}
            aria-label={"Ativar editor " + t.name}
            onClick={() => open(t)}
          >
            <FileGlyph name={t.name} />
            <span>{t.name}</span>
            {t.saved !== t.text && (
              <Circle size={7} fill="currentColor" aria-label="Alterado" />
            )}
          </button>
          <button
            className="editor-close-mini"
            title={"Fechar " + t.name}
            aria-label={"Fechar editor " + t.name}
            onClick={() => close(t.uid)}
          >
            <X size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}
export type OutlineItem = { line: number; label: string };
export function outlineFor(name: string, text: string): OutlineItem[] {
  const md =
    /^(readme)(?:\..*)?$/i.test(name) || /\.(md|markdown)$/i.test(name);
  const lines = text.slice(0, 300_000).split("\n");
  return lines
    .map((line, i) => {
      const match = md
        ? /^\s{0,3}#{1,6}\s+(.+)/.exec(line)
        : /^\s*(?:(?:export|public|private|static|async)\s+)*(?:class|interface|function|def|fn|struct|enum|type)\s+([\w$.-]+)/.exec(
            line,
          );
      return match ? { line: i + 1, label: match[1].trim() } : null;
    })
    .filter((entry): entry is OutlineItem => entry !== null)
    .slice(0, 150);
}
export function TimelineList({ events }: { events: TimelineEvent[] | null }) {
  if (events === null)
    return (
      <p className="explorer-hint">
        Selecione um arquivo para ver o histórico local.
      </p>
    );
  if (!events.length)
    return (
      <p className="explorer-hint">Nenhum evento registrado localmente.</p>
    );
  return (
    <ol className="timeline-list">
      {events.map((e, i) => (
        <li key={e.at + "-" + i}>
          <Check size={12} />
          <span>
            <b>{e.action}</b>
            {e.detail && <small>{e.detail}</small>}
            <time dateTime={e.at}>
              {Number.isFinite(Date.parse(e.at))
                ? new Date(e.at).toLocaleString("pt-BR")
                : e.at}
            </time>
          </span>
        </li>
      ))}
    </ol>
  );
}

export function WorkspaceDialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const focus = useRef<HTMLElement>(null);
  useEffect(() => {
    focus.current
      ?.querySelector<HTMLElement>("input,textarea,button:not([disabled])")
      ?.focus();
  }, []);
  return (
    <div className="backdrop">
      <section
        ref={focus}
        className="dialog workspace-dialog"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header>
          <h2>{title}</h2>
          <button onClick={close} title="Fechar" aria-label="Fechar diálogo">
            <X size={16} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}
export function CreateEntryDialog({
  kind,
  parent,
  create,
  close,
}: {
  kind: "file" | "dir";
  parent: Entry;
  create: (name: string) => Promise<void>;
  close: () => void;
}) {
  const [name, setName] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const invalid =
    !name ||
    /[\x00-\x1f<>:"/\\|?*]/.test(name) ||
    /^[. ]+$/.test(name) ||
    /[. ]$/.test(name);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || invalid) return;
    setBusy(true);
    setError("");
    try {
      await create(name);
      close();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <WorkspaceDialog
      title={kind === "file" ? "Novo arquivo" : "Nova pasta"}
      close={busy ? () => {} : close}
    >
      <p>
        Em <strong>{parent.name}</strong>
      </p>
      <form onSubmit={submit}>
        <label>
          Nome
          <input
            autoFocus
            aria-label="Nome"
            maxLength={240}
            value={name}
            placeholder={kind === "file" ? "arquivo.txt" : "nova-pasta"}
            disabled={busy}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" onClick={close} disabled={busy}>
            Cancelar
          </button>
          <button type="submit" className="primary" disabled={invalid || busy}>
            Criar
          </button>
        </div>
      </form>
    </WorkspaceDialog>
  );
}
export function RecentDialog({
  items,
  open,
  close,
}: {
  items: RecentWorkspace[];
  open: (id: string) => void;
  close: () => void;
}) {
  return (
    <WorkspaceDialog title="Abrir recente" close={close}>
      {items.length ? (
        <div className="recent-list">
          {items.map((x) => (
            <button key={x.id} onClick={() => open(x.id)}>
              {x.name}
              <small>{x.kind}</small>
            </button>
          ))}
        </div>
      ) : (
        <p>Nenhuma pasta ou workspace recente.</p>
      )}
    </WorkspaceDialog>
  );
}
export function JsonSettingsDialog({
  title,
  initial,
  save,
  close,
}: {
  title: string;
  initial: WorkspaceSettings;
  save: (v: WorkspaceSettings) => Promise<void>;
  close: () => void;
}) {
  const [draft, setDraft] = useState(JSON.stringify(initial, null, 2)),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const parsed: unknown = JSON.parse(draft);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object")
        throw Error("Use um objeto JSON de configurações.");
      await save(parsed as WorkspaceSettings);
      close();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <WorkspaceDialog title={title} close={busy ? () => {} : close}>
      <form onSubmit={submit}>
        <p>
          Configuração salva localmente. Quebra de linha, numeração, tabulação e
          fonte podem ser aplicadas aos editores. Tarefas e formatação
          automática não são executadas.
        </p>
        <textarea
          aria-label="Configuração JSON"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={9}
          disabled={busy}
          spellCheck={false}
        />
        {error && <p role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" onClick={close} disabled={busy}>
            Cancelar
          </button>
          <button type="submit" className="primary" disabled={busy}>
            Salvar
          </button>
        </div>
      </form>
    </WorkspaceDialog>
  );
}
export function copyWorkbenchText(value: string): Promise<void> {
  return (async () => {
    try {
      if (!navigator.clipboard?.writeText) throw Error();
      await navigator.clipboard.writeText(value);
    } catch {
      const el = document.createElement("textarea"),
        previous = document.activeElement as HTMLElement | null;
      el.value = value;
      el.setAttribute("readonly", "");
      el.style.cssText = "position:fixed;left:-10000px;top:0";
      document.body.append(el);
      el.select();
      try {
        if (!document.execCommand("copy"))
          throw Error("A área de transferência não está disponível.");
      } finally {
        el.remove();
        previous?.focus();
      }
    }
  })();
}

export type Compared = { aName: string; bName: string; a: string; b: string };
type Change = {
  a?: [string, number];
  b?: [string, number];
  mark: "equal" | "change" | "remove" | "add";
};
function diffRows(aText: string, bText: string): Change[] {
  const a = aText.split("\n").slice(0, 1200),
    b = bText.split("\n").slice(0, 1200);
  const result: Change[] = [];
  if (a.length * b.length <= 350_000) {
    const width = b.length + 1,
      values = new Uint16Array((a.length + 1) * width);
    for (let i = a.length - 1; i >= 0; i--)
      for (let j = b.length - 1; j >= 0; j--)
        values[i * width + j] =
          a[i] === b[j]
            ? 1 + values[(i + 1) * width + j + 1]
            : Math.max(values[(i + 1) * width + j], values[i * width + j + 1]);
    let i = 0,
      j = 0;
    while (i < a.length || j < b.length) {
      if (i < a.length && j < b.length && a[i] === b[j]) {
        result.push({ a: [a[i], i + 1], b: [b[j], j + 1], mark: "equal" });
        i++;
        j++;
      } else if (
        i < a.length &&
        (j === b.length ||
          values[(i + 1) * width + j] >= values[i * width + j + 1])
      ) {
        result.push({ a: [a[i], i + 1], mark: "remove" });
        i++;
      } else {
        result.push({ b: [b[j], j + 1], mark: "add" });
        j++;
      }
    }
  } else {
    for (let i = 0; i < Math.max(a.length, b.length); i++)
      result.push({
        a: a[i] === undefined ? undefined : [a[i], i + 1],
        b: b[i] === undefined ? undefined : [b[i], i + 1],
        mark: a[i] === b[i] ? "equal" : "change",
      });
  }
  return result;
}
export function ComparePanel({
  diff,
  close,
}: {
  diff: Compared;
  close: () => void;
}) {
  const rows = diffRows(diff.a, diff.b);
  return (
    <section className="compare-panel" aria-label="Comparação local">
      <header>
        <strong>Comparação · somente leitura</strong>
        <button onClick={close} aria-label="Fechar comparação">
          <X size={16} />
        </button>
      </header>
      <div className="compare-head">
        <span>{diff.aName}</span>
        <span>{diff.bName}</span>
      </div>
      <div className="compare-scroll">
        {rows.map((r, i) => (
          <div key={i} className={"compare-row " + r.mark}>
            <span>
              <i>{r.a?.[1] ?? ""}</i>
              <code>{r.a?.[0] ?? ""}</code>
            </span>
            <span>
              <i>{r.b?.[1] ?? ""}</i>
              <code>{r.b?.[0] ?? ""}</code>
            </span>
          </div>
        ))}
      </div>
      <footer>
        {Math.min(rows.length, 2400)} linhas comparadas · prévia até 1.200
        linhas por arquivo
      </footer>
    </section>
  );
}

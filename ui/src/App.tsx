import { useEffect, useRef, useState, type MouseEvent as ReactMouseEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Boxes,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  Command,
  Download,
  File,
  FilePlus2,
  Files,
  Folder,
  FolderOpen,
  FolderPlus,
  Hash,
  Keyboard,
  LayoutPanelLeft,
  List,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Plus,
  Puzzle,
  Save,
  Search,
  SquareTerminal,
  Upload,
  X,
} from "lucide-react";
import type { EditorState } from "@codemirror/state";
import { Editor, type EditAPI } from "./components/Editor";
import { Branch } from "./components/Explorer";
import { Breadcrumb } from "./components/Breadcrumb";
import {
  ExplorerMenu,
  MutationDialog,
  type Mutation,
  type TreeAction,
  type TreeMenu,
} from "./components/TreeActions";
import { ExplorerDivider } from "./components/ExplorerDivider";
import { WindowControls } from "./components/WindowControls";
import {
  asDirectory,
  below,
  moved,
  tabWithin,
  trailFor,
  useNavigation,
  visitFromTab,
  type Visit,
} from "./navigation";
import { FileGlyph, fileStyle } from "./components/FileIcon";
import { PreviewViewer } from "./components/PreviewViewer";
import { MarkdownPreview as Preview } from "./components/MarkdownPreview";
import { Welcome } from "./components/Welcome";
import {
  bridge,
  result,
  isMd,
  type Entry,
  type Folder as Workspace,
  type Plugin,
  type Tab,
} from "./bridge";
import { applyTheme } from "./theme";

type Panel = "explorer" | "extensions";
type Cmd = { label: string; key?: string; run: () => void; disabled?: boolean };
function Glyph() {
  return (
    <svg
      viewBox="0 0 32 32"
      width="24"
      height="24"
      fill="none"
      aria-hidden="true"
    >
      <path d="m16 2.7 11.6 6.6v13.4L16 29.3 4.4 22.7V9.3Z" fill="#8f76ee" />
      <path d="m16 7.3 7.6 4.4v8.6L16 24.7l-7.6-4.4v-8.6Z" fill="#241c37" />
      <path d="m16 11 4.4 2.5v5L16 21l-4.4-2.5v-5Z" fill="#c4b4ff" />
      <path d="m16 11 4.4 2.5-4.4 2.6-4.4-2.6Z" fill="#e3dbff" />
    </svg>
  );
}
function lang(name: string) {
  const ext = name.split(".").pop()?.toLowerCase() || "";
  return isMd(name)
    ? "Markdown"
    : {
        ts: "TypeScript",
        tsx: "TypeScript",
        js: "JavaScript",
        jsx: "JavaScript",
        json: "JSON",
        xml: "XML",
        py: "Python",
        bat: "Batch",
        cmd: "Batch",
        ps1: "PowerShell",
        psm1: "PowerShell",
        psd1: "PowerShell",
        ps: "PostScript",
        html: "HTML",
        css: "CSS",
      }[ext] || "Texto";
}
function rid() {
  return (
    globalThis.crypto?.randomUUID?.() ||
    Math.random().toString(36).slice(2) + Date.now()
  );
}
const DISPLAY_VERSION = "0.4.4";
export function App() {
  const [tabs, setTabs] = useState<Tab[]>([]),
    [active, setActive] = useState(""),
    [workspace, setWorkspace] = useState<Workspace | null>(null),
    [panel, setPanel] = useState<Panel>("explorer"),
    [sidebar, showSidebar] = useState(true),
    [previewHidden, setPreviewHidden] = useState<Set<string>>(new Set()),
    [palette, setPalette] = useState(false),
    [filter, setFilter] = useState(""),
    [menu, setMenu] = useState(""),
    [plugins, setPlugins] = useState<Plugin[]>([]),
    [ready, setReady] = useState(false),
    [notification, notify] = useState(""),
    [cursor, setCursor] = useState([1, 1]),
    [confirm, setConfirm] = useState<string | null>(null),
    [saving, setSaving] = useState(false);
  const [snippetDialog, setSnippetDialog] = useState(false),
    [themeNames, setThemeNames] = useState<Record<string, string>>({});
  const [sidebarWidth, setSidebarWidth] = useState(260),
    [maximized, setMaximized] = useState(false),
    [folderLocation, setFolderLocation] = useState<Visit | null>(null),
    [expanded, setExpanded] = useState<Set<string>>(new Set()),
    [treeFocus, setTreeFocus] = useState<{ id: string; nonce: number }>(),
    [treeEpoch, advanceTree] = useState(0),
    [treeMenu, setTreeMenu] = useState<TreeMenu | null>(null),
    [mutation, setMutation] = useState<Mutation | null>(null),
    [mutationBusy, setMutationBusy] = useState(false),
    [mutationError, setMutationError] = useState("");
  useEffect(() => {
    const onWindowState = (event: Event) => {
      const state = (event as CustomEvent<{ maximized?: unknown }>).detail;
      if (typeof state?.maximized === "boolean") setMaximized(state.maximized);
    };
    window.addEventListener("obscure-window-state", onWindowState);
    return () => window.removeEventListener("obscure-window-state", onWindowState);
  }, []);
  const history = useNavigation();
  const workspaceRef = useRef<Workspace | null>(null);
  workspaceRef.current = workspace;
  const rootLabel = useRef<HTMLDivElement>(null),
    tabList = useRef<HTMLDivElement>(null),
    shellBody = useRef<HTMLDivElement>(null),
    inMutation = useRef(false);
  const openBridge = useRef<(e: Entry) => Promise<void>>(async () => {});
  const focusSequence = useRef(0);
  const docs = useRef<Tab[]>([]);
  docs.current = tabs;
  const current = tabs.find((d) => d.uid === active);
  const orderedTabs = [
    ...tabs.filter((d) => d.text !== d.saved),
    ...tabs.filter((d) => d.text === d.saved),
  ];
  const trail = folderLocation
    ? trailFor(folderLocation.entry, folderLocation.workspace)
    : current?.id
      ? trailFor(
          {
            id: current.id,
            name: current.name,
            kind: "file",
            ancestors: current.ancestors,
          },
          current.workspace || null,
        )
      : trailFor(null, null);
  const draftTitle = current && !current.id ? current.name : "";
  const viewMode = current?.hexView ? "hex" : current?.readonlyMode;
  const preview =
    !!current && isMd(current.name) && !previewHidden.has(current.uid);
  function setMarkdownPreview(show: boolean) {
    if (!current) return;
    const uid = current.uid;
    setPreviewHidden((prev) => {
      const next = new Set(prev);
      show ? next.delete(uid) : next.add(uid);
      return next;
    });
  }

  const selected = useRef(active);
  selected.current = active;
  const live = useRef(false),
    count = useRef(0),
    opening = useRef(new Set<string>()),
    editor = useRef<EditAPI>(null),
    cache = useRef(new Map<string, EditorState>()),
    baseTheme = useRef<Record<string, string>>({}),
    lastDirty = useRef<boolean | null>(null);
  const dirty = tabs.some((d) => d.saved !== d.text);
  const showPalette = () => {
    setFilter("");
    setPalette(true);
    setMenu("");
  };
  const message = (e: unknown) =>
    notify(e instanceof Error ? e.message : String(e));
  function run(fn: () => void | Promise<void>) {
    return () => {
      setMenu("");
      setPalette(false);
      try {
        Promise.resolve(fn()).catch(message);
      } catch (e) {
        message(e);
      }
    };
  }
  function toggleTree(id: string) {
    setExpanded((prev) => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      return n;
    });
  }
  function revealFolder(
    entry: Entry,
    root: Workspace | null,
    { record = true, focus = true }: { record?: boolean; focus?: boolean } = {},
  ) {
    if (entry.kind !== "dir") return;
    const visit = { entry, workspace: root };
    if (record) history.record(visit);
    setFolderLocation(visit);
    if (root) setWorkspace(root);
    setPanel("explorer");
    showSidebar(true);
    setExpanded(
      (prev) =>
        new Set([
          ...prev,
          ...(entry.ancestors || []).map((x) => x.id),
          entry.id,
        ]),
    );
    if (focus) {
      if (root?.id === entry.id)
        window.setTimeout(() => rootLabel.current?.focus(), 0);
      else setTreeFocus({ id: entry.id, nonce: ++focusSequence.current });
    }
  }
  function activateTab(
    tab: Tab,
    {
      record = true,
      reveal = false,
    }: { record?: boolean; reveal?: boolean } = {},
  ) {
    setActive(tab.uid);
    setFolderLocation(null);
    const visit = visitFromTab(tab);
    if (record && visit) history.record(visit);
    if (reveal && visit?.workspace) {
      setWorkspace(visit.workspace);
      setPanel("explorer");
      showSidebar(true);
      setExpanded(
        (prev) =>
          new Set([...prev, ...(visit.entry.ancestors || []).map((x) => x.id)]),
      );
    }
  }
  function navigate(direction: -1 | 1) {
    const visit = history.step(direction);
    if (!visit) return;
    if (visit.entry.kind === "dir")
      revealFolder(visit.entry, visit.workspace, { record: false });
    else
      void openEntry(visit.entry, visit.workspace, false, true).catch(message);
  }
  async function openEntry(
    entry: Entry,
    root: Workspace | null = null,
    record = true,
    reveal = false,
  ) {
    const hit = docs.current.find((d) => d.id === entry.id);
    if (hit) {
      activateTab(hit, { record, reveal });
      return;
    }
    if (entry.kind !== "file" || opening.current.has(entry.id)) return;
    opening.current.add(entry.id);
    try {
      const uid = rid(),
        stub = {
          id: entry.id,
          uid,
          name: entry.name,
          ancestors: entry.ancestors,
          workspace: root,
          text: "",
          saved: "",
          encoding: "",
          newline: "",
        };
      let newTab: Tab;
      if (/\.png$/i.test(entry.name))
        newTab = { ...stub, language: "PNG", readonlyMode: "image" };
      else {
        try {
          const obj = await result(bridge().read_file(entry.id));
          newTab = { ...stub, ...obj, saved: obj.text };
        } catch (error) {
          try {
            await result(bridge().read_hex(entry.id, 0));
          } catch {
            throw error;
          }
          newTab = { ...stub, language: "Binário", readonlyMode: "hex" };
        }
      }
      setTabs((ts) => [...ts, newTab]);
      activateTab(newTab, { record, reveal });
    } finally {
      opening.current.delete(entry.id);
    }
  }
  openBridge.current = async (e) => openEntry(e);
  async function openFiles() {
    const files = await result(bridge().choose_files());
    for (const item of files || []) await openEntry(item);
  }
  async function openFolder() {
    const folder = await result(bridge().choose_folder());
    if (folder) revealFolder(asDirectory(folder), folder, { focus: false });
  }
  function newFile() {
    const uid = rid(),
      name = "Sem título " + ++count.current;
    setTabs((ts) => [
      ...ts,
      {
        uid,
        id: null,
        name,
        text: "",
        saved: "",
        encoding: "UTF-8",
        newline: "LF",
        language: "Texto",
      },
    ]);
    setActive(uid);
    setFolderLocation(null);
  }
  async function save(which = selected.current, as = false): Promise<boolean> {
    const d = docs.current.find((x) => x.uid === which);
    if (!d || d.readonlyMode || d.hexView || saving) return false;
    setSaving(true);
    try {
      const stored =
        !d.id || as
          ? await result(
              bridge().save_as(d.id ? d.name : "sem-titulo.txt", d.text),
            )
          : await result(bridge().save_file(d.id, d.text));
      if (!stored) return false;
      setTabs((ts) =>
        ts.map((x) =>
          x.uid === which
            ? {
                ...x,
                id: stored.id,
                name: stored.name,
                saved: d.text,
                language: lang(stored.name),
                ...(stored.id === d.id
                  ? {}
                  : { workspace: null, ancestors: undefined }),
              }
            : x,
        ),
      );
      if (d.uid === selected.current && stored.id !== d.id)
        history.record({
          entry: { id: stored.id, name: stored.name, kind: "file" },
          workspace: null,
        });
      notify("Arquivo salvo.");
      return true;
    } finally {
      setSaving(false);
    }
  }
  function remove(uid: string) {
    const ts = docs.current,
      i = ts.findIndex((x) => x.uid === uid),
      next = ts[i + 1] || ts[i - 1];
    setTabs((t) => t.filter((x) => x.uid !== uid));
    if (selected.current === uid) {
      if (next) activateTab(next, { record: false });
      else {
        setActive("");
        setFolderLocation(null);
      }
    }
    setConfirm(null);
    setPreviewHidden((prev) => {
      if (!prev.has(uid)) return prev;
      const next = new Set(prev);
      next.delete(uid);
      return next;
    });
    window.setTimeout(() => {
      for (const k of cache.current.keys())
        if (k.startsWith(uid + "|")) cache.current.delete(k);
    }, 0);
  }
  function requestClose(uid: string) {
    const t = docs.current.find((x) => x.uid === uid);
    if (!t) return;
    if (t.saved !== t.text) setConfirm(uid);
    else remove(uid);
  }
  function showTreeMenu(entry: Entry, e: ReactMouseEvent<HTMLButtonElement>) {
    if (entry.kind === "link" || entry.id === workspaceRef.current?.id) return;
    e.preventDefault();
    setMenu("");
    setTreeMenu({ entry, x: e.clientX, y: e.clientY });
  }
  function requestMutation(kind: TreeAction) {
    if (!treeMenu) return;
    const entry = treeMenu.entry;
    setTreeMenu(null);
    if (
      docs.current.some(
        (tab) => tabWithin(tab, entry.id) && tab.saved !== tab.text,
      )
    ) {
      notify("Salve ou feche as alterações neste item antes de continuar.");
      return;
    }
    setMutationError("");
    setMutation({ kind, entry });
  }
  async function submitMutation(name: string) {
    if (!mutation || inMutation.current) return;
    const { kind, entry } = mutation;
    if (
      docs.current.some(
        (tab) => tabWithin(tab, entry.id) && tab.saved !== tab.text,
      )
    ) {
      setMutationError(
        "Salve ou feche as alterações neste item antes de continuar.",
      );
      return;
    }
    inMutation.current = true;
    setMutationBusy(true);
    setMutationError("");
    try {
      if (kind === "rename") {
        const updated = await result(bridge().rename_entry(entry.id, name));
        setTabs((old) =>
          old.map((tab) =>
            tabWithin(tab, entry.id)
              ? {
                  ...tab,
                  name: tab.id === entry.id ? updated.name : tab.name,
                  language:
                    tab.id === entry.id && !tab.readonlyMode
                      ? lang(updated.name)
                      : tab.language,
                  ancestors:
                    tab.id === entry.id
                      ? updated.ancestors || tab.ancestors
                      : tab.ancestors?.map((dir) =>
                          dir.id === entry.id
                            ? { ...dir, name: updated.name }
                            : dir,
                        ),
                }
              : tab,
          ),
        );
        history.rename(updated);
        setFolderLocation((old) =>
          old ? { ...old, entry: moved(old.entry, updated) } : old,
        );
        setTreeFocus({ id: updated.id, nonce: ++focusSequence.current });
        notify("Renomeado: " + updated.name);
      } else {
        const response = await result(bridge().trash_entry(entry.id));
        if (!response?.trashed)
          throw Error("Não foi possível mover esse item para a recuperação.");
        const gone = docs.current.filter((tab) => tabWithin(tab, entry.id));
        const survivors = docs.current.filter(
          (tab) => !tabWithin(tab, entry.id),
        );
        setTabs(survivors);
        if (gone.some((x) => x.uid === selected.current))
          setActive(survivors.at(-1)?.uid || "");
        setFolderLocation((old) =>
          old && below(old.entry, entry.id) ? null : old,
        );
        setPreviewHidden(
          (prev) =>
            new Set(
              [...prev].filter((uid) => !gone.some((t) => t.uid === uid)),
            ),
        );
        window.setTimeout(() => {
          for (const k of cache.current.keys())
            if (gone.some((t) => k.startsWith(t.uid + "|")))
              cache.current.delete(k);
        }, 0);
        history.forget(entry.id);
        notify("Movido para a recuperação do Obscure.");
      }
      advanceTree((x) => x + 1);
      setMutation(null);
    } catch (e) {
      setMutationError(e instanceof Error ? e.message : String(e));
    } finally {
      inMutation.current = false;
      setMutationBusy(false);
    }
  }
  async function loadPlugins() {
    const p = await result(bridge().list_plugins());
    setPlugins(p || []);
    return p || [];
  }
  async function importPlugin() {
    const p = await result(bridge().import_plugin());
    if (p) {
      await loadPlugins();
      setPanel("extensions");
      showSidebar(true);
      notify("Extensão importada: " + p.name);
    }
  }
  function theme(id: string, n: string, items = plugins) {
    const c = items.find((x) => x.id === id)?.themes[n];
    if (c) {
      applyTheme({ ...baseTheme.current, ...c });
      setThemeNames({ [id]: n });
      try {
        localStorage.setItem("obs-theme", JSON.stringify([id, n]));
      } catch {}
    }
  }
  function resetTheme() {
    applyTheme(baseTheme.current);
    setThemeNames({});
    try {
      localStorage.removeItem("obs-theme");
    } catch {}
  }
  function changePanel(p: Panel) {
    if (sidebar && panel === p) showSidebar(false);
    else {
      setPanel(p);
      showSidebar(true);
    }
  }
  function search() {
    if (current && !viewMode) editor.current?.find();
  }
  function toggleHex() {
    if (!current?.id || current.readonlyMode === "hex") return;
    setTabs((ts) =>
      ts.map((t) =>
        t.uid === current.uid ? { ...t, hexView: !t.hexView } : t,
      ),
    );
  }
  function previewMd() {
    if (current && !viewMode && isMd(current.name))
      setMarkdownPreview(!preview);
    else notify("Abra um README ou Markdown para visualizar a prévia.");
  }
  const commands: Cmd[] = [
    { label: "Novo arquivo", key: "Ctrl+N", run: newFile },
    { label: "Abrir arquivo…", key: "Ctrl+O", run: run(openFiles) },
    { label: "Abrir pasta…", key: "Ctrl+Shift+O", run: run(openFolder) },
    {
      label: "Salvar",
      key: "Ctrl+S",
      run: run(async () => {
        await save();
      }),
      disabled: !current || !!viewMode,
    },
    {
      label: "Salvar como…",
      key: "Ctrl+Shift+S",
      run: run(async () => {
        await save(active, true);
      }),
      disabled: !current || !!viewMode,
    },
    {
      label: "Fechar aba",
      key: "Ctrl+W",
      run: () => requestClose(active),
      disabled: !current,
    },
    {
      label: "Localizar no arquivo",
      key: "Ctrl+F",
      run: search,
      disabled: !current || !!viewMode,
    },
    {
      label: "Prévia Markdown",
      key: "Ctrl+Shift+M",
      run: previewMd,
      disabled: !current || !!viewMode || !isMd(current.name),
    },
    {
      label: "Alternar barra lateral",
      key: "Ctrl+B",
      run: () => showSidebar((v) => !v),
    },
    { label: "Importar extensão…", run: run(importPlugin) },
    {
      label: "Inserir snippet…",
      run: () => setSnippetDialog(true),
      disabled: !current || !!viewMode,
    },
    {
      label: current?.hexView
        ? "Voltar à visualização normal"
        : "Visualizar bytes em hexadecimal",
      run: toggleHex,
      disabled: !current?.id || current.readonlyMode === "hex",
    },
  ];
  const menus: Record<string, Cmd[]> = {
    Arquivo: commands.slice(0, 6),
    Editar: [commands[6], commands[10]],
    Visualizar: [
      commands[7],
      commands[8],
      commands[11],
      { label: "Paleta de comandos", key: "Ctrl+Shift+P", run: showPalette },
    ],
    Extensões: [
      commands[9],
      {
        label: "Gerenciar extensões",
        run: () => {
          setPanel("extensions");
          showSidebar(true);
        },
      },
    ],
  };
  useEffect(() => {
    const init = async () => {
      if (live.current || !window.pywebview?.api) return;
      live.current = true;
      setReady(true);
      document.body.dataset.obscureReady = "true";
      window.obscureReady = true;
      try {
        baseTheme.current = (await result(bridge().builtin_theme())) || {};
        applyTheme(baseTheme.current);
        const p = await loadPlugins();
        try {
          const [id, n] = JSON.parse(localStorage.getItem("obs-theme") || "[]");
          if (id && n) theme(id, n, p);
        } catch {}
      } catch (e) {
        message(e);
      }
    };
    window.addEventListener("pywebviewready", init);
    void init();
    const t = window.setInterval(() => {
      if (live.current) window.clearInterval(t);
      else void init();
    }, 200);
    return () => {
      window.removeEventListener("pywebviewready", init);
      window.clearInterval(t);
    };
  }, []);
  useEffect(() => {
    window.obscureNeedsSave = () =>
      docs.current.some((x) => x.text !== x.saved);
    window.obscureOpenEntries = async (items) => {
      for (const e of items) await openBridge.current(e);
    };
    return () => {
      delete window.obscureNeedsSave;
      delete window.obscureOpenEntries;
    };
  }, []);
  useEffect(() => {
    if (ready && lastDirty.current !== dirty) {
      lastDirty.current = dirty;
      try {
        void result(bridge().set_dirty(dirty)).catch(message);
      } catch (e) {
        message(e);
      }
    }
  }, [dirty, ready]);
  useEffect(() => {
    if (!notification) return;
    const t = window.setTimeout(() => notify(""), 4800);
    return () => window.clearTimeout(t);
  }, [notification]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (mutation) {
          if (!mutationBusy) setMutation(null);
          return;
        }
        if (treeMenu) {
          setTreeMenu(null);
          return;
        }
        if (
          (e.target as Element)?.closest(".cm-editor") &&
          !menu &&
          !palette &&
          !snippetDialog &&
          !confirm
        )
          return;
        setMenu("");
        setPalette(false);
        setSnippetDialog(false);
        if (!saving) setConfirm(null);
        return;
      }
      if (confirm || snippetDialog || mutation) return;
      if (
        e.altKey &&
        !e.ctrlKey &&
        !e.metaKey &&
        (e.key === "ArrowLeft" || e.key === "ArrowRight")
      ) {
        e.preventDefault();
        e.stopPropagation();
        navigate(e.key === "ArrowLeft" ? -1 : 1);
        return;
      }
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      const k = e.key.toLowerCase();
      let action: undefined | (() => void);
      if (k === "p" && e.shiftKey) action = showPalette;
      else if (k === "o")
        action = e.shiftKey ? run(openFolder) : run(openFiles);
      else if (k === "n") action = newFile;
      else if (k === "s")
        action = run(async () => {
          await save(active, e.shiftKey);
        });
      else if (k === "w") action = () => requestClose(active);
      else if (
        k === "f" &&
        current &&
        !viewMode &&
        !(e.target as Element)?.closest(".cm-editor")
      )
        action = search;
      else if (k === "b") action = () => showSidebar((v) => !v);
      else if (k === "m" && e.shiftKey) action = previewMd;
      else if (k === "tab" && tabs.length > 1)
        action = () => {
          const i = orderedTabs.findIndex((t) => t.uid === active);
          activateTab(
            orderedTabs[
              (i + (e.shiftKey ? -1 : 1) + orderedTabs.length) %
                orderedTabs.length
            ],
          );
        };
      if (action) {
        e.preventDefault();
        e.stopPropagation();
        action();
      }
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  });
  useEffect(() => {
    if (!active || !tabList.current) return;
    tabList.current
      .querySelector('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active, orderedTabs.map((t) => t.uid).join("|")]);
  useEffect(() => {
    if (!menu) return;
    const off = (e: MouseEvent) => {
      if (!(e.target as Element).closest(".menu-slot")) setMenu("");
    };
    window.addEventListener("click", off);
    return () => window.removeEventListener("click", off);
  }, [menu]);
  const confirmTab = tabs.find((t) => t.uid === confirm),
    snippets = plugins.flatMap((p) =>
      p.snippets.map((s) => ({ ...s, plugin: p.name })),
    );
  return (
    <main className="workbench" data-obscure-version={DISPLAY_VERSION}>
      <header className="topbar">
        <span
          className="brand-mark"
          title="Obscure"
          role="img"
          aria-label="Obscure"
        >
          <Glyph />
        </span>
        <nav className="menus" aria-label="Menu principal">
          {Object.entries(menus).map(([name, items]) => (
            <div className="menu-slot" key={name}>
              <button
                className={menu === name ? "menu-on" : ""}
                aria-expanded={menu === name}
                onClick={() => setMenu(menu === name ? "" : name)}
              >
                {name}
              </button>
              {menu === name && (
                <div className="dropdown" role="menu">
                  {items.map((c) => (
                    <button
                      key={c.label}
                      disabled={c.disabled}
                      onClick={run(c.run)}
                      role="menuitem"
                    >
                      {c.label}
                      <kbd>{c.key}</kbd>
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className="history-nav" aria-label="Histórico de navegação">
          <button
            title="Voltar (Alt+←)"
            aria-label="Voltar na navegação"
            disabled={!history.canBack}
            onClick={() => navigate(-1)}
          >
            <ArrowLeft size={15} />
          </button>
          <button
            title="Avançar (Alt+→)"
            aria-label="Avançar na navegação"
            disabled={!history.canForward}
            onClick={() => navigate(1)}
          >
            <ArrowRight size={15} />
          </button>
        </div>
        <button
          className="command-button"
          onClick={showPalette}
          title="Paleta de comandos"
        >
          <Search size={13} />
          <span>Buscar comando</span>
          <kbd>Ctrl ⇧ P</kbd>
        </button>
        <div
          className="window-drag-region"
          aria-hidden="true"
          onMouseDown={(event) => {
            if (event.button !== 0 || event.target !== event.currentTarget || !ready)
              return;
            event.preventDefault();
            run(async () => {
              await result(bridge().begin_title_drag());
            })();
          }}
        />
        <WindowControls
          maximized={maximized}
          minimize={run(async () => {
            await result(bridge().minimize_window());
          })}
          toggleMaximize={run(async () => {
            const state = await result(bridge().toggle_maximize());
            setMaximized(state.maximized);
          })}
          close={run(async () => {
            await result(
              bridge().set_dirty(docs.current.some((d) => d.saved !== d.text)),
            );
            await result(bridge().close_window());
          })}
        />
      </header>
      <div className="body" ref={shellBody}>
        <nav className="rail" aria-label="Atividades">
          <button
            aria-label="Explorador"
            title="Explorador"
            className={sidebar && panel === "explorer" ? "active" : ""}
            onClick={() => changePanel("explorer")}
          >
            <Files />
          </button>
          <button
            aria-label="Buscar no arquivo"
            title="Buscar no arquivo (Ctrl+F)"
            disabled={!current || !!viewMode}
            onClick={search}
          >
            <Search />
          </button>
          <button
            aria-label="Extensões"
            title="Extensões"
            className={sidebar && panel === "extensions" ? "active" : ""}
            onClick={() => changePanel("extensions")}
          >
            <Puzzle />
          </button>
          <div className="rail-spacer" />
          <button
            aria-label="Alternar barra lateral"
            title="Alternar barra lateral"
            onClick={() => showSidebar((x) => !x)}
          >
            {sidebar ? <PanelLeftClose /> : <PanelLeftOpen />}
          </button>
        </nav>
        {sidebar && (
          <aside className="side" style={{ width: sidebarWidth }}>
            <div className="side-title">
              {panel === "explorer" ? "EXPLORADOR" : "EXTENSÕES"}
              <span>
                {panel === "explorer" ? (
                  <Files size={13} />
                ) : (
                  <Puzzle size={13} />
                )}
              </span>
            </div>
            {panel === "explorer" ? (
              <>
                <div className="workspace-label" ref={rootLabel} tabIndex={-1}>
                  <ChevronDown size={13} />
                  <strong>{workspace?.name || "Workspace"}</strong>
                  <button
                    aria-label="Novo arquivo"
                    title="Novo arquivo"
                    onClick={newFile}
                  >
                    <FilePlus2 size={15} />
                  </button>
                  <button
                    aria-label="Abrir pasta"
                    title="Abrir pasta"
                    onClick={run(openFolder)}
                  >
                    <FolderPlus size={15} />
                  </button>
                </div>
                {workspace ? (
                  <div className="tree">
                    <Branch
                      folder={workspace}
                      active={folderLocation?.entry.id || current?.id || null}
                      open={(e) =>
                        void openEntry(e, workspace, true).catch(message)
                      }
                      visit={(dir) =>
                        revealFolder(dir, workspace, { focus: false })
                      }
                      context={showTreeMenu}
                      error={notify}
                      expanded={expanded}
                      toggle={toggleTree}
                      focus={treeFocus}
                      epoch={treeEpoch}
                    />
                  </div>
                ) : (
                  <div className="side-empty">
                    <Folder size={22} />
                    <strong>Nenhuma pasta aberta</strong>
                    <p>Adicione uma pasta para navegar pelos arquivos.</p>
                    <button onClick={run(openFolder)}>
                      Abrir pasta <ChevronRight size={13} />
                    </button>
                  </div>
                )}
              </>
            ) : (
              <div className="extensions">
                <p>Temas e snippets locais.</p>
                <button className="primary sm" onClick={run(importPlugin)}>
                  <Download size={14} /> Importar pacote
                </button>
                {plugins.length === 0 ? (
                  <p className="muted">Nenhuma extensão instalada.</p>
                ) : (
                  plugins.map((p) => (
                    <div className="plugin" key={p.id}>
                      <strong>
                        <Boxes size={14} />
                        {p.name}
                      </strong>
                      <small>
                        {p.snippets.length} snippets ·{" "}
                        {Object.keys(p.themes).length} temas
                      </small>
                      {Object.keys(p.themes).length > 0 && (
                        <select
                          aria-label={"Selecionar tema de " + p.name}
                          value={themeNames[p.id] || ""}
                          onChange={(e) => theme(p.id, e.target.value)}
                        >
                          <option value="">Escolher tema…</option>
                          {Object.keys(p.themes).map((n) => (
                            <option key={n}>{n}</option>
                          ))}
                        </select>
                      )}
                      <button
                        onClick={run(async () => {
                          if (await result(bridge().export_plugin(p.id)))
                            notify("Extensão exportada.");
                        })}
                      >
                        <Upload size={13} />
                        Exportar
                      </button>
                    </div>
                  ))
                )}
                <button className="secondary sm" onClick={resetTheme}>
                  Restaurar tema padrão
                </button>
              </div>
            )}
          </aside>
        )}
        {sidebar && (
          <ExplorerDivider
            width={sidebarWidth}
            setWidth={setSidebarWidth}
            min={155}
            max={Math.max(160, (shellBody.current?.clientWidth || 1000) - 370)}
          />
        )}
        <section className="stage">
          {tabs.length > 0 && (
            <div className="tab-strip">
              <div
                className="tabs"
                ref={tabList}
                role="tablist"
                aria-label="Arquivos abertos"
              >
                {orderedTabs.map((t) => (
                  <div
                    className={
                      "tab " +
                      (t.uid === active ? "selected " : "") +
                      (t.text !== t.saved ? "tab-dirty" : "")
                    }
                    key={t.uid}
                  >
                    <button
                      role="tab"
                      aria-selected={t.uid === active}
                      title={t.name + " · " + fileStyle(t.name).type}
                      aria-description={fileStyle(t.name).type}
                      onClick={() => activateTab(t)}
                    >
                      <FileGlyph name={t.name} />
                      <span>{t.name}</span>
                      {t.saved !== t.text && <i className="dirty" />}
                    </button>
                    <button
                      className="tab-x"
                      aria-label={"Fechar " + t.name}
                      title="Fechar aba"
                      onClick={() => requestClose(t.uid)}
                    >
                      <X size={13} />
                    </button>
                  </div>
                ))}
              </div>
              <button
                title="Novo arquivo"
                aria-label="Nova aba"
                className="add-tab"
                onClick={newFile}
              >
                <Plus size={15} />
              </button>
            </div>
          )}
          {(current || folderLocation) && (
            <div className="crumb">
              <Breadcrumb
                trail={trail}
                reveal={(entry) =>
                  revealFolder(
                    entry,
                    folderLocation?.workspace || current?.workspace || null,
                  )
                }
              />
              {draftTitle && !folderLocation && <strong>{draftTitle}</strong>}
              <span className="flex-1" />
              {current && (
                <>
                  {viewMode && current.saved !== current.text && (
                    <small title="Os bytes exibidos correspondem à versão salva no disco.">
                      Rascunho preservado
                    </small>
                  )}
                  {isMd(current.name) && !viewMode && (
                    <button
                      title="Prévia Markdown"
                      aria-label="Prévia Markdown"
                      className={preview ? "on" : ""}
                      onClick={previewMd}
                    >
                      <PanelRightOpen size={15} />
                    </button>
                  )}
                  {current.id && current.readonlyMode !== "hex" && (
                    <button
                      title={
                        current.hexView
                          ? "Voltar à visualização normal"
                          : "Visualizar bytes em hexadecimal"
                      }
                      aria-label={
                        current.hexView
                          ? "Voltar à visualização normal"
                          : "Visualizar bytes em hexadecimal"
                      }
                      className={viewMode === "hex" ? "on" : ""}
                      onClick={toggleHex}
                    >
                      <Hash size={15} />
                    </button>
                  )}
                  {!viewMode && (
                    <button
                      title="Salvar"
                      aria-label="Salvar arquivo"
                      disabled={saving}
                      onClick={run(async () => {
                        await save();
                      })}
                    >
                      <Save size={14} />
                    </button>
                  )}
                </>
              )}
            </div>
          )}
          {current ? (
            <div className="edit-area">
              {viewMode && current.id ? (
                <PreviewViewer
                  key={current.uid + "|" + viewMode}
                  id={current.id}
                  name={current.name}
                  mode={viewMode}
                  showHex={toggleHex}
                />
              ) : (
                <>
                  <Editor
                    ref={editor}
                    tab={current}
                    cache={cache.current}
                    onCursor={(l, c) => setCursor([l, c])}
                    onEdit={(uid, text) =>
                      setTabs((xs) =>
                        xs.map((d) => (d.uid === uid ? { ...d, text } : d)),
                      )
                    }
                  />
                  {preview && isMd(current.name) && (
                    <Preview
                      key={current.uid}
                      text={current.text}
                      close={() => setMarkdownPreview(false)}
                    />
                  )}
                </>
              )}
            </div>
          ) : (
            <Welcome
              folder={run(openFolder)}
              file={run(openFiles)}
              newFile={newFile}
              commands={showPalette}
            />
          )}
        </section>
      </div>
      <footer className="statusbar">
        <span className="status-logo">
          <SquareTerminal size={13} />
        </span>
        <span className="status-ready">
          <i /> {ready ? "Local" : "Conectando"}
        </span>
        <div className="flex-1" />
        {!!viewMode && (
          <span>
            Somente leitura · {viewMode === "hex" ? "Hexadecimal" : "PNG"}
          </span>
        )}
        {current && !viewMode && (
          <>
            <span>
              Ln {cursor[0]}, Col {cursor[1]}
            </span>
            <span>{current.encoding?.toUpperCase()}</span>
            <span>
              {current.newline
                ?.replace("\r\n", "CRLF")
                .replace("\n", "LF")
                .replace("\r", "CR")}
            </span>
            <span>{current.language || lang(current.name)}</span>
          </>
        )}
        <button aria-label="Comandos" title="Comandos" onClick={showPalette}>
          <Command size={12} />
        </button>
      </footer>
      {treeMenu && (
        <ExplorerMenu
          menu={treeMenu}
          dismiss={() => setTreeMenu(null)}
          select={requestMutation}
        />
      )}
      {mutation && (
        <MutationDialog
          key={mutation.entry.id + mutation.kind}
          action={mutation}
          busy={mutationBusy}
          error={mutationError}
          onCancel={() => setMutation(null)}
          submit={(name) => void submitMutation(name)}
        />
      )}
      {notification && (
        <div role="status" className="toast">
          {notification}
          <button onClick={() => notify("")} aria-label="Fechar aviso">
            <X size={14} />
          </button>
        </div>
      )}
      {palette && (
        <div className="backdrop" onMouseDown={() => setPalette(false)}>
          <section
            className="palette"
            role="dialog"
            aria-label="Paleta de comandos"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="palette-input">
              <Search size={17} />
              <input
                autoFocus
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Buscar um comando…"
              />
              <kbd>Esc</kbd>
            </div>
            <div className="list-title">COMANDOS</div>
            {commands
              .filter((c) =>
                c.label
                  .toLocaleLowerCase()
                  .includes(filter.toLocaleLowerCase()),
              )
              .map((c) => (
                <button
                  className="command-item"
                  key={c.label}
                  disabled={c.disabled}
                  onClick={run(c.run)}
                >
                  {c.label}
                  <kbd>{c.key}</kbd>
                </button>
              ))}
          </section>
        </div>
      )}
      {confirmTab && (
        <div className="backdrop">
          <section
            className="dialog"
            role="alertdialog"
            aria-label="Alterações não salvas"
          >
            <div className="dialog-icon">
              <File size={20} />
            </div>
            <h2>Salvar alterações?</h2>
            <p>
              O arquivo <strong>{confirmTab.name}</strong> foi alterado. Fechar
              sem salvar descarta essas alterações.
            </p>
            <div className="dialog-actions">
              <button autoFocus onClick={() => setConfirm(null)}>
                Cancelar
              </button>
              <button disabled={saving} onClick={() => remove(confirmTab.uid)}>
                Descartar
              </button>
              <button
                className="primary"
                disabled={saving}
                onClick={run(async () => {
                  if (await save(confirmTab.uid)) remove(confirmTab.uid);
                })}
              >
                Salvar
              </button>
            </div>
          </section>
        </div>
      )}
      {snippetDialog && (
        <div className="backdrop" onMouseDown={() => setSnippetDialog(false)}>
          <section
            className="palette"
            role="dialog"
            aria-label="Inserir snippet"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="list-title">INSERIR SNIPPET</div>
            {snippets.length === 0 ? (
              <p className="p-4 muted">
                Importe um pacote com snippets para começar.
              </p>
            ) : (
              snippets.map((s, i) => (
                <button
                  className="command-item"
                  key={i}
                  onClick={() => {
                    editor.current?.insert(s.body);
                    setSnippetDialog(false);
                  }}
                >
                  {s.name}
                  <small>
                    {s.prefix} · {s.plugin}
                  </small>
                </button>
              ))
            )}
            <button
              className="command-item"
              onClick={() => setSnippetDialog(false)}
            >
              Fechar <kbd>Esc</kbd>
            </button>
          </section>
        </div>
      )}
    </main>
  );
}

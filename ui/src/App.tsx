import {
  useEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  Boxes,
  Settings,
  Settings2,
  Code2,
  Columns2,
  PanelBottom,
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
import {
  Editor,
  type EditAPI,
  type ScopedEditorSettings,
} from "./components/Editor";
import { Branch } from "./components/Explorer";
import { Breadcrumb } from "./components/Breadcrumb";
import {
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
import { fileCommands } from "./components/FileMenu";
import { ContextMenu, type MenuAction } from "./components/ContextMenu";
import { useWorkspaceState } from "./workspace-state";
import { isTerminalProfile, matchCommand, usePreferences } from "./prefs";
import { PreferencesPanel } from "./PreferencesPanel";
import { BottomPanel, type BottomPanelTab } from "./components/BottomPanel";
import { CommandPicker, PaletteTrigger } from "./components/CommandPicker";
import { TerminalDock } from "./components/TerminalDock";
import "./workbench-layout.css";
import { readNpmScripts, useLocalDiagnostics } from "./workbench-local";
import {
  ComparePanel,
  CreateEntryDialog,
  ExplorerSectionBox,
  ExplorerToolbar,
  JsonSettingsDialog,
  OpenEditors,
  RecentDialog,
  TimelineList,
  WorkspaceDialog,
  copyWorkbenchText,
  defaultSections,
  outlineFor,
  sections,
  type Compared,
  type ExplorerSection,
} from "./components/ExplorerActions";
import {
  bridge,
  result,
  isMd,
  type Entry,
  type Page,
  type RecentWorkspace,
  type TimelineEvent,
  type WorkspaceSettings,
  type Folder as Workspace,
  type Plugin,
  type Tab,
} from "./bridge";
import { applyTheme, builtinThemes, builtinThemeColors } from "./theme";
import { watchDesktopApi } from "./desktop-ready";

type Panel = "explorer" | "extensions";
type Cmd = {
  label: string;
  key?: string;
  run: () => void;
  disabled?: boolean;
  why?: string;
};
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
const DISPLAY_VERSION = "0.5.5";
export function App() {
  const project = useWorkspaceState();
  const { workspace, setWorkspace, roots } = project;
  const prefs = usePreferences();
  const [preferenceSection, setPreferenceSection] = useState<
    | "settings"
    | "profiles"
    | "shortcuts"
    | "snippets"
    | "tasks"
    | "terminal"
    | "themes"
    | "layout"
    | null
  >(null);
  const [bottomTab, setBottomTab] = useState<BottomPanelTab>("terminal");
  const [dockMaximized, setDockMaximized] = useState(false);
  const [terminalInEditor, setTerminalInEditor] = useState(false);
  const [terminalEditorActive, setTerminalEditorActive] = useState(false);
  const [startupPanelOpen, setStartupPanelOpen] = useState(false);
  const [launchRequest, setLaunchRequest] = useState<{profile:string;folderId:string|null;seq:number}|null>(null);
  const terminalSlots = { dock: useRef<HTMLDivElement>(null), editor: useRef<HTMLDivElement>(null) };
  const panelOpen = startupPanelOpen || prefs.settings.panel;
  const terminalEditorVisible = panelOpen && terminalInEditor && terminalEditorActive;
  const terminalExpanded = terminalInEditor ? terminalEditorVisible : panelOpen && dockMaximized;
  useEffect(() => {
    if (!panelOpen) {
      setTerminalEditorActive(false);
      setDockMaximized(false);
    }
  }, [panelOpen]);
  useEffect(() => {
    window.obscureOpenTerminal = (request) => {
      if (!isTerminalProfile(request?.profile) || !(request.folderId === null ||
          (typeof request.folderId === "string" && request.folderId.length > 0 && request.folderId.length < 256))) return;
      setBottomTab("terminal");
      setStartupPanelOpen(true);
      setTerminalInEditor(false);
      setTerminalEditorActive(false);
      setDockMaximized(true);
      setLaunchRequest((before) => ({ ...request, seq: (before?.seq ?? 0) + 1 }));
    };
    return () => { delete window.obscureOpenTerminal; };
  }, []);
  const [sideUid, setSideUid] = useState(""),
    [sideFocused, setSideFocused] = useState(false);
  const sideEditor = useRef<EditAPI>(null);
  const [renderEpoch, bumpEditor] = useState(0);
  const [sectionSet, setSectionSet] = useState(new Set(defaultSections)),
    [collapsedSections, setCollapsedSections] = useState(
      new Set<ExplorerSection>(),
    );
  const [collapsedRoots, setCollapsedRoots] = useState(new Set<string>());
  const [workspaceDialog, setWorkspaceDialog] = useState<
    null | "recent" | "revert"
  >(null);
  const [newEntry, setNewEntry] = useState<{
    parent: Entry;
    kind: "file" | "dir";
  } | null>(null);
  const [config, setConfig] = useState<{
    entry: Entry | null;
    data: WorkspaceSettings;
  } | null>(null);
  const [scopeWorkspace, setScopeWorkspace] = useState<WorkspaceSettings>({});
  const [scopeFolders, setScopeFolders] = useState<
    Record<string, WorkspaceSettings>
  >({});
  const [recents, setRecents] = useState<RecentWorkspace[]>([]);
  const [events, setEvents] = useState<TimelineEvent[] | null>(null);
  const [npmScripts, setNpmScripts] = useState<
    { name: string; command: string }[]
  >([]);
  const [npmError, setNpmError] = useState("");
  const [compareFrom, setCompareFrom] = useState<Entry | null>(null),
    [comparison, setComparison] = useState<Compared | null>(null);
  const [chatDraft, setChatDraft] = useState<Entry[]>([]);
  const [gallery, setGallery] = useState<{
    folder: Entry;
    root: Workspace | null;
    png: Entry[];
    limited: boolean;
  } | null>(null);
  const [treeDialog, setTreeDialog] = useState<HTMLButtonElement>();
  const [clipboardEntry, setClipboardEntry] = useState<{
    count: number;
    cut: boolean;
  } | null>(null);
  const target = useRef<{ entry: Entry; root: Workspace } | null>(null);
  const [treeMenuRoot, setTreeMenuRoot] = useState<Workspace | null>(null);
  const [tabs, setTabs] = useState<Tab[]>([]),
    [active, setActive] = useState(""),
    [panel, setPanel] = useState<Panel>("explorer"),
    [sidebar, showSidebar] = useState(true),
    [previewHidden, setPreviewHidden] = useState<Set<string>>(new Set()),
    [palette, setPalette] = useState(false),
    [menu, setMenu] = useState<{ name: string; anchor: HTMLButtonElement } | null>(null),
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
    return () =>
      window.removeEventListener("obscure-window-state", onWindowState);
  }, []);
  const history = useNavigation();
  const workspaceRef = useRef<Workspace | null>(null);
  workspaceRef.current = workspace;
  const rootLabel = useRef<HTMLDivElement>(null),
    tabList = useRef<HTMLDivElement>(null),
    shellBody = useRef<HTMLDivElement>(null),
    centerStage = useRef<HTMLElement>(null),
    inMutation = useRef(false);
  const [layoutBox, setLayoutBox] = useState({ width: 1000, height: 0 });
  useEffect(() => {
    const body = shellBody.current, stage = centerStage.current;
    if (!body || !stage) return;
    const measure = () => {
      const width = body.clientWidth, height = stage.clientHeight;
      setLayoutBox((before) => before.width === width && before.height === height
        ? before : { width, height });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(body);
    observer.observe(stage);
    measure();
    return () => observer.disconnect();
  }, []);
  const narrowLayout = layoutBox.width < 620;
  const primaryRatio = prefs.settings.secondarySidebar
    ? (narrowLayout ? .31 : .35)
    : (narrowLayout ? .42 : .48);
  const primaryCap = Math.max(64, Math.floor(layoutBox.width * primaryRatio));
  const primaryActual = Math.min(sidebarWidth, primaryCap);
  const secondaryActual = Math.min(220, Math.floor(layoutBox.width * (narrowLayout ? .24 : .28)));
  const centerPanelCap = layoutBox.height > 0
    ? Math.floor(layoutBox.height * .45)
    : undefined;
  const openBridge = useRef<(e: Entry) => Promise<void>>(async () => {});
  const focusSequence = useRef(0);
  const docs = useRef<Tab[]>([]);
  docs.current = tabs;
  const current = tabs.find((d) => d.uid === active);
  const sideDoc = tabs.find((d) => d.uid === sideUid && d.uid !== active);
  const focused = sideFocused && sideDoc ? sideDoc : current || sideDoc;
  const analyzed = useLocalDiagnostics(focused, ready);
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
  selected.current = focused?.uid || "";
  const count = useRef(0),
    opening = useRef(new Set<string>()),
    editor = useRef<EditAPI>(null),
    cache = useRef(new Map<string, EditorState>()),
    baseTheme = useRef<Record<string, string>>({}),
    lastDirty = useRef<boolean | null>(null);
  const dirty = tabs.some((d) => d.saved !== d.text);
  const showPalette = () => {
    setMenu(null);
    setTreeMenu(null);
    setTreeDialog(undefined);
    setPalette(true);
  };
  const message = (e: unknown) =>
    notify(e instanceof Error ? e.message : String(e));
  function run(fn: () => void | Promise<void>) {
    return () => {
      setMenu(null);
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
    returnToEditor();
    const visit = { entry, workspace: root };
    if (record) history.record(visit);
    setFolderLocation(visit);
    if (root) setWorkspace(root);
    setPanel("explorer");
    showPrimary(true);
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
    returnToEditor();
    if (sideUid === tab.uid) setSideUid("");
    setSideFocused(false);
    setComparison(null);
    setActive(tab.uid);
    setFolderLocation(null);
    const visit = visitFromTab(tab);
    if (record && visit) history.record(visit);
    if (reveal && visit?.workspace) {
      setWorkspace(visit.workspace);
      setPanel("explorer");
      showPrimary(true);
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
    placement: "main" | "side" = "main",
  ) {
    const hit = docs.current.find((d) => d.id === entry.id);
    if (hit) {
      if (placement === "side") placeSide(hit);
      else activateTab(hit, { record, reveal });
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
      if (placement === "side") placeSide(newTab);
      else activateTab(newTab, { record, reveal });
    } finally {
      opening.current.delete(entry.id);
    }
  }
  openBridge.current = async (e) => openEntry(e);
  function placeSide(tab: Tab) {
    returnToEditor();
    setComparison(null);
    if (active === tab.uid)
      setActive(docs.current.find((x) => x.uid !== tab.uid)?.uid || "");
    setSideUid(tab.uid);
    setSideFocused(true);
  }
  async function openFiles() {
    const files = await result(bridge().choose_files());
    for (const item of files || []) await openEntry(item);
  }
  async function openFolder() {
    if (!allowWorkspaceSwitch()) return;
    const folder = await result(bridge().choose_folder());
    if (folder) {
      resetWorkspaceViews();
      discardClosedRoots([folder]);
      project.replaceFolder(folder);
      revealFolder(asDirectory(folder), folder, { focus: false });
    }
  }
  function newFile() {
    returnToEditor();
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
    setSideFocused(false);
    setComparison(null);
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
    if (sideUid === uid) {
      setSideUid("");
      setSideFocused(false);
    }
    if (active === uid) {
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
  function showTreeMenu(
    entry: Entry,
    e: ReactMouseEvent<HTMLButtonElement>,
    root?: Workspace,
  ) {
    if (entry.kind === "link") return;
    const owner = root || workspace;
    if (owner) target.current = { entry, root: owner };
    setTreeMenuRoot(owner);
    e.preventDefault();
    e.currentTarget.focus({preventScroll:true});
    setMenu(null);
    setTreeDialog(undefined);
    const rect = e.currentTarget.getBoundingClientRect();
    const keyboard = e.button !== 2 && e.clientX === 0 && e.clientY === 0;
    setTreeMenu({ entry, x: keyboard ? rect.left : e.clientX, y: keyboard ? rect.bottom : e.clientY });
  }
  function requestMutation(kind: TreeAction, item?: Entry) {
    const entry = item || treeMenu?.entry;
    if (!entry || roots.some((r) => r.id === entry.id)) return;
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
        if (gone.some((x) => x.uid === sideUid)) {
          setSideUid("");
          setSideFocused(false);
        }
        if (gone.some((x) => x.uid === active))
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
  function allowWorkspaceSwitch() {
    if (docs.current.some((x) => x.workspace && x.saved !== x.text)) {
      notify(
        "Salve ou feche as alterações das pastas abertas antes de trocar o espaço de trabalho.",
      );
      return false;
    }
    return true;
  }
  function discardClosedRoots(retained: Workspace[]) {
    const ids = new Set(retained.map((r) => r.id));
    for (const root of roots)
      if (!ids.has(root.id)) history.forgetWorkspace(root.id);
    const survivors = docs.current.filter(
      (t) => !t.workspace || ids.has(t.workspace.id),
    );
    setTabs(survivors);
    if (!survivors.some((t) => t.uid === active))
      setActive(survivors.at(-1)?.uid || "");
    if (!survivors.some((t) => t.uid === sideUid)) {
      setSideUid("");
      setSideFocused(false);
    }
  }
  function resetWorkspaceViews() {
    setCollapsedRoots(new Set());
    setExpanded(new Set());
    setTreeFocus(undefined);
    target.current = null;
  }
  async function addFolder() {
    const added = await result(bridge().add_workspace_folder());
    if (added) {
      project.add(added);
      setPanel("explorer");
      showPrimary(true);
      enableSection("folders");
    }
  }
  async function removeFolder(folder: Workspace) {
    if (
      docs.current.some(
        (x) => x.workspace?.id === folder.id && x.saved !== x.text,
      )
    ) {
      notify(
        "Salve ou feche os arquivos alterados desta pasta antes de removê-la.",
      );
      return;
    }
    await result(bridge().remove_workspace_folder(folder.id));
    project.remove(folder.id);
    history.forgetWorkspace(folder.id);
    const survivors = docs.current.filter((x) => x.workspace?.id !== folder.id);
    setTabs(survivors);
    if (!survivors.some((x) => x.uid === active))
      setActive(survivors.at(-1)?.uid || "");
    if (!survivors.some((x) => x.uid === sideUid)) {
      setSideUid("");
      setSideFocused(false);
    }
    if (folderLocation?.workspace?.id === folder.id) setFolderLocation(null);
    if (target.current?.root.id === folder.id) target.current = null;
    notify(
      "Pasta removida do espaço de trabalho. Os arquivos não foram apagados.",
    );
  }
  async function openWorkspace() {
    if (!allowWorkspaceSwitch()) return;
    const doc = await result(bridge().open_workspace());
    if (doc) {
      resetWorkspaceViews();
      discardClosedRoots(doc.roots);
      project.fromDocument(doc);
      setPanel("explorer");
      showPrimary(true);
      enableSection("folders");
    }
  }
  async function listRecent() {
    setRecents(await result(bridge().recent_workspaces()));
    setWorkspaceDialog("recent");
  }
  async function openRecent(id: string) {
    if (!allowWorkspaceSwitch()) return;
    const doc = await result(bridge().open_recent_workspace(id));
    if (doc) {
      resetWorkspaceViews();
      discardClosedRoots(doc.roots);
      project.fromDocument(doc);
      setWorkspaceDialog(null);
      setPanel("explorer");
      showPrimary(true);
    }
  }
  async function saveWorkspace(duplicate: boolean) {
    const doc = duplicate
      ? await result(bridge().duplicate_workspace())
      : await result(
          bridge().save_workspace_as(
            project.name || workspace?.name || "Obscure",
          ),
        );
    if (doc) {
      project.fromDocument(doc);
      notify(
        duplicate
          ? "Cópia do espaço de trabalho salva."
          : "Espaço de trabalho salvo.",
      );
    }
  }
  function selectedParent() {
    if (target.current?.entry.kind === "dir") return target.current.entry;
    if (target.current?.entry.ancestors?.length)
      return target.current.entry.ancestors.at(-1);
    return target.current?.root
      ? asDirectory(target.current.root)
      : workspace
        ? asDirectory(workspace)
        : undefined;
  }
  function startCreate(kind: "file" | "dir", parent = selectedParent()) {
    if (parent) setNewEntry({ parent, kind });
  }
  async function createEntry(name: string) {
    if (!newEntry) return;
    const entry = await result(
      bridge().create_entry(newEntry.parent.id, name, newEntry.kind),
    );
    const root = target.current?.root || workspace;
    if (root)
      setCollapsedRoots(
        (prev) => new Set([...prev].filter((id) => id !== root.id)),
      );
    setExpanded(
      (prev) =>
        new Set([
          ...prev,
          newEntry.parent.id,
          ...(entry.ancestors || []).map((a) => a.id),
        ]),
    );
    advanceTree((x) => x + 1);
    if (entry.kind === "file") await openEntry(entry, root || null);
    else setTreeFocus({ id: entry.id, nonce: ++focusSequence.current });
    notify(entry.kind === "file" ? "Arquivo criado." : "Pasta criada.");
  }
  async function copyPath(entry: Entry, relative: boolean) {
    const paths = await result(bridge().entry_paths(entry.id));
    const value = relative ? paths.relative : paths.absolute;
    if (!value)
      throw Error(
        "Este arquivo não tem caminho relativo no espaço de trabalho.",
      );
    await copyWorkbenchText(value);
    notify(relative ? "Caminho relativo copiado." : "Caminho copiado.");
  }
  async function clipboardPut(entry: Entry, cut: boolean) {
    if (
      cut &&
      docs.current.some((x) => tabWithin(x, entry.id) && x.text !== x.saved)
    )
      throw Error("Salve ou feche os arquivos alterados antes de recortar.");
    const marked = await result(bridge().copy_entries([entry.id], cut));
    setClipboardEntry(marked);
    notify(
      cut
        ? "Recortado para colar em uma pasta do workspace."
        : "Copiado para colar em uma pasta do workspace.",
    );
  }
  async function clipboardPaste(parent = selectedParent()) {
    if (!parent || !clipboardEntry) return;
    const root = target.current?.root || workspace;
    const pasted = await result(bridge().paste_entries(parent.id));
    if (clipboardEntry.cut) {
      for (const item of pasted) {
        history.relocate(item, root || null);
        setTabs((prev) =>
          prev.map((tab) => {
            if (!tabWithin(tab, item.id)) return tab;
            if (tab.id === item.id)
              return {
                ...tab,
                name: item.name,
                ancestors: item.ancestors,
                workspace: root || null,
              };
            const previous = tab.ancestors || [],
              pos = previous.findIndex((x) => x.id === item.id);
            return {
              ...tab,
              workspace: root || null,
              ancestors: [
                ...(item.ancestors || []),
                asDirectory(item),
                ...previous.slice(pos + 1),
              ],
            };
          }),
        );
      }
      setFolderLocation(null);
      setClipboardEntry(null);
    }
    setExpanded((prev) => new Set([...prev, parent.id]));
    advanceTree((x) => x + 1);
    notify("Conteúdo colado.");
  }
  async function showGallery(folder: Entry, root: Workspace | null) {
    const png: Entry[] = [];
    let offset: number | null = 0;
    for (let p = 0; offset !== null && p < 12 && png.length < 60; p++) {
      const rows: Page = await result(bridge().list_folder(folder.id, offset));
      png.push(
        ...rows.items.filter(
          (x) => x.kind === "file" && /\.png$/i.test(x.name),
        ),
      );
      offset = rows.next_offset;
    }
    setGallery({
      folder,
      root,
      png: png.slice(0, 60),
      limited: offset !== null || png.length > 60,
    });
  }
  async function showTimeline(entry: Entry) {
    setEvents(await result(bridge().timeline(entry.id)));
    enableSection("timeline");
  }
  function editorScope(tab: Tab | undefined): ScopedEditorSettings {
    const folder = tab?.workspace ? scopeFolders[tab.workspace.id] || {} : {};
    const setting = (name: string) =>
      folder["editor." + name] ??
      folder[name] ??
      scopeWorkspace["editor." + name] ??
      scopeWorkspace[name];
    const flag = (value: unknown) =>
      value === true || value === false || value === "on" || value === "off"
        ? value
        : undefined;
    const number = (value: unknown) =>
      typeof value === "number" && Number.isFinite(value) ? value : undefined;
    return {
      wordWrap: flag(setting("wordWrap")),
      lineNumbers: flag(setting("lineNumbers")),
      tabSize: number(setting("tabSize")),
      fontSize: number(setting("fontSize")),
      fontFamily:
        typeof setting("fontFamily") === "string"
          ? (setting("fontFamily") as string)
          : undefined,
    };
  }
  async function editScope(entry: Entry | null) {
    const data = entry
      ? await result(bridge().folder_settings(entry.id))
      : await result(bridge().workspace_settings());
    setConfig({ entry, data });
  }
  async function saveScope(data: WorkspaceSettings) {
    if (config?.entry) {
      const id = config.entry.id,
        saved = await result(bridge().save_folder_settings(id, data));
      setScopeFolders((prev) => ({ ...prev, [id]: saved }));
    } else
      setScopeWorkspace(await result(bridge().save_workspace_settings(data)));
    notify("Configurações locais salvas.");
  }
  function enableSection(sec: ExplorerSection) {
    setSectionSet((prev) => new Set([...prev, sec]));
    setCollapsedSections((prev) => new Set([...prev].filter((x) => x !== sec)));
    setPanel("explorer");
    showPrimary(true);
  }
  function toggleSection(sec: ExplorerSection) {
    setCollapsedSections((prev) => {
      const n = new Set(prev);
      n.has(sec) ? n.delete(sec) : n.add(sec);
      return n;
    });
  }
  function requestSection(sec: ExplorerSection) {
    if (sectionSet.has(sec))
      setSectionSet((prev) => new Set([...prev].filter((x) => x !== sec)));
    else enableSection(sec);
  }
  function attachDraft(entry: Entry) {
    setChatDraft((prev) =>
      prev.some((x) => x.id === entry.id) ? prev : [...prev, entry],
    );
    enableSection("chat");
    notify("Adicionado ao rascunho local; nada enviado.");
  }
  async function compareEntry(entry: Entry) {
    returnToEditor();
    if (!compareFrom || compareFrom.id === entry.id) return;
    const get = async (id: string) =>
      docs.current.find((t) => t.id === id && !t.readonlyMode)?.text ??
      (await result(bridge().read_file(id))).text;
    const [a, b] = await Promise.all([get(compareFrom.id), get(entry.id)]);
    setComparison({ aName: compareFrom.name, bName: entry.name, a, b });
  }
  function menuFor(entry: Entry, root: Workspace | null): MenuAction[] {
    const isRoot = roots.some(x=>x.id===entry.id),file=entry.kind==="file",dir=entry.kind==="dir";
    const open=()=>openEntry(entry,root,true);
    const action=(group:string,label:string,fn:()=>unknown,opts:Pick<MenuAction,"disabled"|"key"|"danger"|"title">={}):MenuAction=>
      ({group,label,run:run(async()=>{await fn()}),...opts});
    const opening="Abrir", location="Localização", edit="Edição", tools="Ferramentas", change="Modificar";
    return [
      ...(file?[
        action(opening,"Abrir",open),
        action(opening,"Abrir ao lado",()=>openEntry(entry,root,false,false,"side")),
        ...(/\.png$/i.test(entry.name)?[action(opening,"Prévia PNG",open)]:[]),
        action(opening,"Abrir com…",()=>result(bridge().open_with(entry.id))),
      ]:dir?[action(opening,"Prévia de imagens…",()=>showGallery(entry,root))]:[]),
      {label:location,group:location,children:[
        action("","Revelar no Explorador",()=>result(bridge().reveal_entry(entry.id))),
        action("","Copiar caminho",()=>copyPath(entry,false)),
        action("","Copiar caminho relativo",()=>copyPath(entry,true)),
      ]},
      ...(!isRoot?[
        action(edit,"Recortar",()=>clipboardPut(entry,true),{key:"Ctrl+X"}),
        action(edit,"Copiar",()=>clipboardPut(entry,false),{key:"Ctrl+C"}),
      ]:[]),
      action(edit,"Colar",()=>clipboardPaste(dir?entry:undefined),{key:"Ctrl+V",disabled:!clipboardEntry}),
      {label:tools,group:tools,children:[
        ...(file?[
          action("Comparação","Marcar para comparar",()=>{setCompareFrom(entry);notify("Selecionado: "+entry.name)}),
          action("Comparação","Comparar",()=>compareEntry(entry),{disabled:!compareFrom||compareFrom.id===entry.id,title:"Comparar com o arquivo marcado"}),
        ]:[]),
        action("Outros","Rascunho de chat",()=>attachDraft(entry),{title:"Adicionar como referência local; nada é enviado"}),
        action("Outros","Linha do tempo",()=>showTimeline(entry)),
        ...(isRoot?[action("Outros","Configurar pasta…",()=>editScope(entry))]:
          dir&&root?[action("Outros","Configurar raiz…",()=>editScope(asDirectory(root)))]:[]),
      ]},
      ...(dir?[{label:"Criar",group:change,icon:FilePlus2,children:[
        action("","Novo arquivo…",()=>startCreate("file",entry)),
        action("","Nova pasta…",()=>startCreate("dir",entry)),
      ]}]:[]),
      ...(isRoot?[
        action(change,"Adicionar pasta…",addFolder),
        action(change,"Remover do workspace",()=>removeFolder(entry)),
      ]:[
        action(change,"Renomear…",()=>requestMutation("rename",entry),{key:"F2"}),
        action(change,"Excluir…",()=>requestMutation("trash",entry),{key:"Delete",danger:true,title:"Mover para recuperação do Obscure"}),
      ]),
    ];
  }
  async function revert() {
    if (!focused?.id || focused.readonlyMode || focused.hexView) return;
    const doc = await result(bridge().read_file(focused.id)),
      uid = focused.uid;
    for (const key of cache.current.keys())
      if (key.startsWith(uid + "|")) cache.current.delete(key);
    setTabs((old) =>
      old.map((x) => (x.uid === uid ? { ...x, ...doc, saved: doc.text } : x)),
    );
    bumpEditor((n) => n + 1);
    setWorkspaceDialog(null);
    notify("Recarregado do disco.");
  }
  function closeWholeWindow() {
    return run(async () => {
      await result(
        bridge().set_dirty(docs.current.some((d) => d.saved !== d.text)),
      );
      await result(bridge().close_window());
    })();
  }
  function returnToEditor() {
    setTerminalEditorActive(false);
    setDockMaximized(false);
  }
  function setLowerOpen(open: boolean) {
    if (!open) {
      setStartupPanelOpen(false);
      returnToEditor();
    }
    if (prefs.settings.panel !== open && prefs.ready) {
      try { void prefs.update({ panel: open }); } catch (error) { message(error); }
    }
  }
  function toggleLower() {
    if (panelOpen && terminalInEditor && !terminalEditorActive) {
      setTerminalEditorActive(true);
      return;
    }
    if (!panelOpen && terminalInEditor) setTerminalEditorActive(true);
    setLowerOpen(!panelOpen);
  }
  function chooseBottom(tab: BottomPanelTab) {
    setBottomTab(tab);
    if (tab !== "terminal") {
      setTerminalInEditor(false);
      setTerminalEditorActive(false);
    } else if (terminalInEditor) {
      setTerminalEditorActive(true);
    }
    if (!panelOpen) setLowerOpen(true);
  }
  function toggleTerminalPlacement() {
    const inEditor = !terminalInEditor;
    setTerminalInEditor(inEditor);
    setTerminalEditorActive(inEditor);
    setDockMaximized(false);
    setBottomTab("terminal");
  }
  function jumpTo(line: number, column: number) {
    (sideFocused ? sideEditor.current : editor.current)?.jumpTo?.(line, column);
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
      showPrimary(true);
      notify("Extensão importada: " + p.name);
    }
  }
  function theme(id: string, n: string, items = plugins) {
    const c = items.find((x) => x.id === id)?.themes[n];
    if (c) {
      applyTheme({ ...baseTheme.current, ...c });
      setThemeNames({ [id]: n });
      try {
        if (prefs.ready) prefs.update({ theme: JSON.stringify([id, n]) });
      } catch {}
    }
  }
  function resetTheme() {
    applyTheme(builtinThemeColors("builtin") ?? baseTheme.current);
    setThemeNames({});
    try {
      if (prefs.ready) prefs.update({ theme: "builtin" });
    } catch {}
  }
  const importedThemeChoices = plugins.flatMap((p) =>
    Object.keys(p.themes).map((n) => ({ id: JSON.stringify([p.id, n]), label: n + " · " + p.name })),
  );
  const builtinThemeMenu: MenuAction[] = ([
    ["dark", "Escuros"], ["light", "Claros"], ["contrast", "Alto contraste"],
  ] as const).flatMap(([mode, label]): MenuAction[] => {
    const list = builtinThemes.filter((theme) => theme.mode === mode);
    if (!list.length) return [];
    return [{
      label, group: "Temas integrados", icon: Boxes,
      children: list.map(t => ({
        label: t.label, checked: prefs.settings.theme === t.id,
        run: run(async () => { await prefs.update({ theme: t.id }); }),
      })),
    }];
  });
  function showPrimary(on: boolean) {
    showSidebar(on);
    if (prefs.ready && prefs.settings.primarySidebar !== on)
      prefs.update({ primarySidebar: on });
  }
  function changePanel(p: Panel) {
    if (sidebar && panel === p) showPrimary(false);
    else {
      setPanel(p);
      showPrimary(true);
    }
  }
  function search() {
    if (focused && !focused.readonlyMode && !focused.hexView)
      (sideFocused ? sideEditor.current : editor.current)?.find();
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
      run: () => showPrimary(!sidebar),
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
  const fileMenu = fileCommands({
    newText: newFile,
    newFile: () => startCreate("file"),
    newWindow: run(async () => {
      const api = bridge();
      await result(
        api.new_editor_window ? api.new_editor_window() : api.new_window!(),
      );
    }),
    profile: () => setPreferenceSection("profiles"),
    openFiles: run(openFiles),
    openFolder: run(openFolder),
    openWorkspace: run(openWorkspace),
    openRecent: run(listRecent),
    addFolder: run(addFolder),
    save: run(async () => {
      await save();
    }),
    saveAs: run(async () => {
      await save(undefined, true);
    }),
    saveWorkspaceAs: run(() => saveWorkspace(false)),
    duplicateWorkspace: run(() => saveWorkspace(true)),
    copyPath: run(async () => {
      if (focused?.id)
        await copyPath(
          { id: focused.id, name: focused.name, kind: "file" },
          false,
        );
    }),
    autoSave: run(async () => {
      await prefs.update({ autoSave: !prefs.settings.autoSave });
    }),
    revert: () => setWorkspaceDialog("revert"),
    closeEditor: () => {
      if (focused) requestClose(focused.uid);
    },
    closeFolder: run(async () => {
      if (workspace) await removeFolder(workspace);
    }),
    closeWindow: closeWholeWindow,
    hasEditor: !!focused,
    editable: !!focused && !focused.readonlyMode && !focused.hexView,
    hasPath: !!focused?.id,
    hasFolders: roots.length > 0,
    autoSaving: prefs.settings.autoSave,
    shortcuts: prefs.bindings,
    canNewWindow: !!(
      window.pywebview?.api.new_editor_window ||
      window.pywebview?.api.new_window
    ),
  });
  const menuCommand = (command: Cmd, group?: string, icon?: MenuAction["icon"]): MenuAction =>
    ({ label: command.label, key: command.key, disabled: command.disabled, title: command.why,
      run: run(command.run), group, icon });
  const menus: Record<string, MenuAction[]> = {
    Arquivo: fileMenu,
    Editar: [menuCommand(commands[6], "Edição", Search), menuCommand(commands[10], "Inserção", Code2)],
    Visualizar: [
      { label: "Layout", run: () => setPreferenceSection("layout"), group: "Layout", icon: LayoutPanelLeft },
      menuCommand({ ...commands[8], label: "Barra lateral principal", key: prefs.bindings.primarySidebar }, "Layout", PanelLeftOpen),
      { label: "Painel inferior", key: prefs.bindings.panel, group: "Layout", icon: PanelBottom,
        run: toggleLower },
      menuCommand(commands[7], "Prévia", File),
      menuCommand(commands[11], "Prévia", Hash),
      { label: "Paleta de comandos", key: prefs.bindings.palette, run: showPalette, group: "Comandos", icon: Command },
      { label: "Configurações", key: prefs.bindings.settings, run: () => setPreferenceSection("settings"), group: "Preferências", icon: Settings2 },
      { label: "Atalhos", run: () => setPreferenceSection("shortcuts"), group: "Preferências", icon: Keyboard },
      { label: "Temas", group: "Preferências", icon: Boxes, children: [
        ...builtinThemeMenu,
        { label: "Todos os temas…", group: "Preferências", icon: Settings2, run: () => setPreferenceSection("themes") },
      ] },
      { label: "Configurar workspace…", run: run(() => editScope(null)), disabled: !roots.length, group: "Preferências", icon: Settings2 },
    ],
    Painel: [
      { label: "Terminal", run: () => chooseBottom("terminal"), group: "Sessões", icon: SquareTerminal },
      { label: "Console de depuração", run: () => chooseBottom("debug"), group: "Sessões", icon: Code2 },
      { label: "Problemas", run: () => chooseBottom("problems"), group: "Informações", icon: List },
      { label: "Saída", run: () => chooseBottom("output"), group: "Informações", icon: ArrowRight },
      { label: "Portas", run: () => chooseBottom("ports"), group: "Informações", icon: Hash },
    ],
    Extensões: [
      menuCommand(commands[9], "Extensões", Download),
      { label: "Gerenciar extensões", icon: Puzzle, group: "Extensões", run: () => {
        setPanel("extensions");
        showPrimary(true);
      } },
    ],
  };
  function flattenMenu(items: readonly MenuAction[]): Cmd[] {
    return items.flatMap((item): Cmd[] => item.children
      ? flattenMenu(item.children)
      : [{ label: item.label, key: item.key, disabled: item.disabled, run: item.run }]);
  }
  const paletteCommands = Object.values(menus).flatMap(flattenMenu);
  useEffect(() => {
    let mounted = true;
    const stop = watchDesktopApi(["builtin_theme", "list_plugins", "set_dirty"], (api) => {
      void (async () => {
        try {
          baseTheme.current = (await result(api.builtin_theme())) || {};
        } catch (error) {
          if (mounted) message(error);
        }
        if (!mounted) return;
        setReady(true);
        document.body.dataset.obscureReady = "true";
        window.obscureReady = true;
        await project.sync().catch(message);
        if (mounted) await loadPlugins().catch(message);
      })();
    }, () => notify("Aguardando a conexão com a janela do Obscure."));
    return () => {
      mounted = false;
      stop();
      delete document.body.dataset.obscureReady;
      delete window.obscureReady;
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
    if (
      !ready ||
      !roots.length ||
      !window.pywebview?.api.workspace_settings ||
      !window.pywebview.api.folder_settings
    )
      return;
    let active = true;
    void result(bridge().workspace_settings())
      .then((v) => {
        if (active) setScopeWorkspace(v || {});
      })
      .catch(() => {});
    void Promise.all(
      roots.map(
        async (root) =>
          [
            root.id,
            await result(bridge().folder_settings(root.id)).catch(() => ({})),
          ] as const,
      ),
    ).then((pairs) => {
      if (active) setScopeFolders(Object.fromEntries(pairs));
    });
    return () => {
      active = false;
    };
  }, [ready, roots.map((r) => r.id).join("|")]);
  useEffect(() => {
    if (prefs.ready) showSidebar(prefs.settings.primarySidebar);
  }, [prefs.ready, prefs.settings.primarySidebar]);
  useEffect(() => {
    if (!prefs.ready) return;
    const themeId = prefs.settings.theme;
    const colors = builtinThemeColors(themeId);
    if (colors) {
      applyTheme(colors);
      setThemeNames({});
      return;
    }
    try {
      const [plugin, name] = JSON.parse(themeId);
      const c = plugins.find((x) => x.id === plugin)?.themes?.[name];
      if (c) {
        applyTheme({ ...baseTheme.current, ...c });
        setThemeNames({ [plugin]: name });
      }
    } catch {}
  }, [prefs.ready, prefs.settings.theme, plugins]);
  useEffect(() => {
    if (
      !prefs.settings.autoSave ||
      saving ||
      confirm ||
      mutation ||
      workspaceDialog
    )
      return;
    const pending = tabs.find(
      (t) => t.id && !t.readonlyMode && !t.hexView && t.text !== t.saved,
    );
    if (!pending) return;
    const timer = window.setTimeout(
      () => void save(pending.uid).catch(message),
      1050,
    );
    return () => window.clearTimeout(timer);
  }, [
    prefs.settings.autoSave,
    tabs,
    saving,
    confirm,
    mutation,
    workspaceDialog,
  ]);
  useEffect(() => {
    let live = true;
    if (!sectionSet.has("npm") || !workspace) {
      setNpmScripts([]);
      setNpmError("");
      return;
    }
    void readNpmScripts(workspace)
      .then((rows) => {
        if (live) {
          setNpmScripts(rows);
          setNpmError("");
        }
      })
      .catch((err) => {
        if (live) setNpmError(String(err.message || err));
      });
    return () => {
      live = false;
    };
  }, [workspace?.id, sectionSet.has("npm"), treeEpoch]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const element = e.target instanceof Element ? e.target : null;
      if (element?.closest(".obs-preferences,.obscure-command-dialog")) return;
      if (element?.closest("[data-context-menu]") &&
          !e.altKey && !e.ctrlKey && !e.metaKey &&
          ["Escape", "Tab", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "Enter", " "].includes(e.key))
        return;
      if (
        e.key === "Escape" &&
        (workspaceDialog || newEntry || config || treeDialog || gallery)
      ) {
        setWorkspaceDialog(null);
        setNewEntry(null);
        setConfig(null);
        setTreeDialog(undefined);
        setGallery(null);
        return;
      }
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
        setMenu(null);
        setPalette(false);
        setSnippetDialog(false);
        if (!saving) setConfirm(null);
        return;
      }
      if (
        confirm ||
        snippetDialog ||
        mutation ||
        workspaceDialog ||
        newEntry ||
        config ||
        preferenceSection ||
        gallery
      )
        return;
      if (element?.closest(".workbench-bottom,[data-menu-kind=terminal]")) {
        if (matchCommand(e, prefs.bindings) === "panel") {
          e.preventDefault();
          e.stopPropagation();
          toggleLower();
        }
        return;
      }
      if (
        element?.closest(".tree,.workspace-roots,[data-menu-kind=tree]") &&
        target.current
      ) {
        const item = target.current.entry,
          root = roots.some((x) => x.id === item.id);
        const ctrl = (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey;
        let action: undefined | (() => void);
        if (!root && !ctrl && e.key === "F2")
          action = () => requestMutation("rename", item);
        if (!root && !ctrl && e.key === "Delete")
          action = () => requestMutation("trash", item);
        if (!root && ctrl && e.key.toLowerCase() === "x")
          action = run(() => clipboardPut(item, true));
        if (!root && ctrl && e.key.toLowerCase() === "c")
          action = run(() => clipboardPut(item, false));
        if (ctrl && e.key.toLowerCase() === "v" && clipboardEntry)
          action = run(() => clipboardPaste());
        if (action) {
          e.preventDefault();
          e.stopPropagation();
          action();
          return;
        }
      }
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
      const configurable = matchCommand(e, prefs.bindings);
      const k = e.key.toLowerCase();
      const tasks: Record<string, () => void> = {
        palette: showPalette,
        openFolder: run(openFolder),
        openFile: run(openFiles),
        newFile,
        save: run(async () => {
          await save();
        }),
        saveAs: run(async () => {
          await save(undefined, true);
        }),
        closeEditor: () => {
          if (focused) requestClose(focused.uid);
        },
        primarySidebar: () => showPrimary(!sidebar),
        panel: toggleLower,
        settings: () => setPreferenceSection("settings"),
      };
      let action = configurable ? tasks[configurable] : undefined;
      if (!action && (e.ctrlKey || e.metaKey) && !e.altKey) {
        if (
          k === "f" &&
          focused &&
          !focused.readonlyMode &&
          !focused.hexView &&
          !element?.closest(".cm-editor")
        )
          action = () => {
            (sideFocused ? sideEditor.current : editor.current)?.find();
          };
        else if (k === "m" && e.shiftKey) action = previewMd;
        else if (
          k === "n" &&
          e.shiftKey &&
          (window.pywebview?.api.new_editor_window || window.pywebview?.api.new_window)
        )
          action = run(async () => {
            const api = bridge();
            await result(api.new_editor_window ? api.new_editor_window() : api.new_window!());
          });
        else if (k === "tab" && orderedTabs.length > 1)
          action = () => {
            const i = orderedTabs.findIndex((t) => t.uid === selected.current);
            activateTab(
              orderedTabs[
                (i + (e.shiftKey ? -1 : 1) + orderedTabs.length) %
                  orderedTabs.length
              ],
            );
          };
      }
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
  }, [active, terminalEditorVisible, orderedTabs.map((t) => t.uid).join("|")]);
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
          {Object.keys(menus).map((name) => (
            <div className="menu-slot" key={name}>
              <button
                className={menu?.name === name ? "menu-on" : ""}
                aria-haspopup="menu"
                aria-expanded={menu?.name === name}
                onClick={(e) => {
                  setTreeMenu(null);
                  setTreeDialog(undefined);
                  setMenu(menu?.name === name ? null : { name, anchor: e.currentTarget });
                }}
                onKeyDown={(e) => {
                  if (e.key !== "ArrowDown") return;
                  e.preventDefault();
                  setTreeMenu(null);
                  setTreeDialog(undefined);
                  setMenu({ name, anchor: e.currentTarget });
                }}
              >
                {name}
              </button>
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
        <PaletteTrigger shortcut={prefs.bindings.palette} expanded={palette} open={showPalette} />
        <div
          className="window-drag-region"
          aria-hidden="true"
          onMouseDown={(event) => {
            if (
              event.button !== 0 ||
              event.target !== event.currentTarget ||
              !ready
            )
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
      <div className={"body"+(prefs.settings.secondarySidebar?" has-secondary":"")} ref={shellBody}>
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
            onClick={() => showPrimary(!sidebar)}
          >
            {sidebar ? <PanelLeftClose /> : <PanelLeftOpen />}
          </button>
          <button type="button" className="rail-settings" aria-label="Configurações"
            title={"Configurações (" + prefs.bindings.settings + ")"}
            onClick={() => setPreferenceSection("settings")}>
            <Settings size={16} aria-hidden="true" />
          </button>
        </nav>
        {sidebar && (
          <aside className="side primary-side" style={{ width: primaryActual }} aria-label="Barra lateral principal">
            <div className="side-title">
              {panel === "explorer" ? "EXPLORADOR" : "EXTENSÕES"}
              {panel === "explorer" ? (
                <ExplorerToolbar
                  create={(kind) => startCreate(kind)}
                  refresh={() => advanceTree((n) => n + 1)}
                  collapse={() => {
                    setExpanded(new Set());
                    setCollapsedRoots(new Set(roots.map((r) => r.id)));
                  }}
                  sectionsMenu={(anchor) => {
                    setMenu(null);
                    setTreeMenu(null);
                    setTreeDialog(treeDialog === anchor ? undefined : anchor);
                  }}
                  sectionsOpen={!!treeDialog}
                  canCreate={roots.length > 0}
                />
              ) : (
                <Puzzle size={13} />
              )}
            </div>
            {panel === "explorer" ? (
              <div className="explorer-content">
                {sectionSet.has("editors") && (
                  <ExplorerSectionBox
                    section="editors"
                    open={!collapsedSections.has("editors")}
                    toggle={() => toggleSection("editors")}
                    extra={
                      <button
                        title="Novo arquivo de texto"
                        aria-label="Novo arquivo"
                        onClick={newFile}
                      >
                        <FilePlus2 size={14} />
                      </button>
                    }
                  >
                    <OpenEditors
                      tabs={orderedTabs}
                      selected={focused?.uid || ""}
                      open={activateTab}
                      close={requestClose}
                    />
                  </ExplorerSectionBox>
                )}
                {sectionSet.has("folders") && (
                  <ExplorerSectionBox
                    section="folders"
                    open={!collapsedSections.has("folders")}
                    toggle={() => toggleSection("folders")}
                    extra={
                      <button
                        title="Adicionar pasta ao workspace"
                        aria-label="Adicionar pasta ao espaço de trabalho"
                        onClick={run(addFolder)}
                      >
                        <FolderPlus size={14} />
                      </button>
                    }
                  >
                    {project.name && (
                      <p className="explorer-hint" title={project.name}>
                        {project.name}
                      </p>
                    )}
                    {roots.length ? (
                      <div className="workspace-roots">
                        {roots.map((root) => {
                          const folder = asDirectory(root),
                            open = !collapsedRoots.has(root.id);
                          return (
                            <div className="workspace-root-row" key={root.id}>
                              <button
                                className="tree-item"
                                aria-expanded={open}
                                title={root.name + " · Pasta do workspace"}
                                onFocus={() => {
                                  target.current = { entry: folder, root };
                                }}
                                onContextMenu={(e) =>
                                  showTreeMenu(folder, e, root)
                                }
                                onClick={() => {
                                  setCollapsedRoots((prev) => {
                                    const next = new Set(prev);
                                    next.has(root.id)
                                      ? next.delete(root.id)
                                      : next.add(root.id);
                                    return next;
                                  });
                                  setWorkspace(root);
                                  target.current = { entry: folder, root };
                                  if (!open)
                                    revealFolder(folder, root, {
                                      focus: false,
                                    });
                                }}
                              >
                                {open ? (
                                  <ChevronDown size={13} />
                                ) : (
                                  <ChevronRight size={13} />
                                )}
                                <FileGlyph
                                  name={root.name}
                                  kind="dir"
                                  expanded={open}
                                />
                                <span>{root.name}</span>
                              </button>
                              {open && (
                                <div
                                  className="tree"
                                  ref={
                                    workspace?.id === root.id
                                      ? rootLabel
                                      : undefined
                                  }
                                  tabIndex={-1}
                                >
                                  <Branch
                                    folder={root}
                                    active={
                                      folderLocation?.entry.id ||
                                      current?.id ||
                                      null
                                    }
                                    open={(entry) =>
                                      void openEntry(entry, root, true).catch(
                                        message,
                                      )
                                    }
                                    select={(entry) => {
                                      target.current = { entry, root };
                                    }}
                                    visit={(dir) =>
                                      revealFolder(dir, root, { focus: false })
                                    }
                                    context={(entry, e) =>
                                      showTreeMenu(entry, e, root)
                                    }
                                    error={notify}
                                    expanded={expanded}
                                    toggle={toggleTree}
                                    focus={treeFocus}
                                    epoch={treeEpoch}
                                  />
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <div className="side-empty">
                        <Folder size={22} />
                        <strong>Nenhuma pasta aberta</strong>
                        <p>
                          Use o explorador para adicionar pastas de trabalho.
                        </p>
                        <button onClick={run(openFolder)}>
                          Abrir pasta <ChevronRight size={13} />
                        </button>
                      </div>
                    )}
                  </ExplorerSectionBox>
                )}
                {sectionSet.has("outline") && (
                  <ExplorerSectionBox
                    section="outline"
                    open={!collapsedSections.has("outline")}
                    toggle={() => toggleSection("outline")}
                  >
                    <div className="explorer-results">
                      {focused ? (
                        outlineFor(focused.name, focused.text).map((item) => (
                          <button
                            key={item.line}
                            title={"Ir à linha " + item.line}
                            onClick={() => jumpTo(item.line, 1)}
                          >
                            <Code2 size={13} />
                            <span>{item.label}</span>
                          </button>
                        ))
                      ) : (
                        <p className="explorer-hint">Abra um editor.</p>
                      )}
                    </div>
                  </ExplorerSectionBox>
                )}
                {sectionSet.has("timeline") && (
                  <ExplorerSectionBox
                    section="timeline"
                    open={!collapsedSections.has("timeline")}
                    toggle={() => toggleSection("timeline")}
                    extra={
                      focused?.id && (
                        <button
                          title="Ver histórico do arquivo ativo"
                          aria-label="Ver histórico do arquivo ativo"
                          onClick={run(() =>
                            showTimeline({
                              id: focused.id!,
                              name: focused.name,
                              kind: "file",
                            }),
                          )}
                        >
                          <List size={13} />
                        </button>
                      )
                    }
                  >
                    <TimelineList events={events} />
                  </ExplorerSectionBox>
                )}
                {sectionSet.has("npm") && (
                  <ExplorerSectionBox
                    section="npm"
                    open={!collapsedSections.has("npm")}
                    toggle={() => toggleSection("npm")}
                  >
                    <div className="explorer-results">
                      {npmError ? (
                        <p className="explorer-hint">{npmError}</p>
                      ) : npmScripts.length ? (
                        npmScripts.map((item) => (
                          <button
                            className="explorer-script"
                            key={item.name}
                            title={"Copiar comando: " + item.command}
                            onClick={run(async () => {
                              await copyWorkbenchText(item.command);
                              notify("Comando copiado; não executado.");
                            })}
                          >
                            <span>{item.name}</span>
                            <small>{item.command}</small>
                          </button>
                        ))
                      ) : (
                        <p className="explorer-hint">
                          Nenhum script NPM na pasta ativa.
                        </p>
                      )}
                    </div>
                  </ExplorerSectionBox>
                )}
                {sectionSet.has("chat") && (
                  <ExplorerSectionBox
                    section="chat"
                    open={!collapsedSections.has("chat")}
                    toggle={() => toggleSection("chat")}
                  >
                    <p className="explorer-hint">
                      Rascunho local · sem conexão. Nenhum arquivo é enviado.
                    </p>
                    <div className="explorer-results">
                      {chatDraft.map((item) => (
                        <button
                          key={item.id}
                          title={"Retirar " + item.name}
                          onClick={() =>
                            setChatDraft((prev) =>
                              prev.filter((x) => x.id !== item.id),
                            )
                          }
                        >
                          <FileGlyph name={item.name} kind={item.kind} />
                          <span>{item.name}</span>
                          <X size={12} />
                        </button>
                      ))}
                    </div>
                  </ExplorerSectionBox>
                )}
              </div>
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
            width={primaryActual}
            setWidth={setSidebarWidth}
            min={Math.min(145, primaryCap)}
            max={primaryCap}
          />
        )}
        <section className="stage" ref={centerStage} aria-label="Coluna central"
          data-terminal-full={terminalExpanded || undefined}
          data-terminal-editor={terminalEditorVisible || undefined}>
          {(tabs.length > 0 || terminalInEditor) && (
            <div className="tab-strip">
              <div
                className="tabs"
                ref={tabList}
                role="tablist"
                aria-label={terminalInEditor ? "Editores abertos" : "Arquivos abertos"}
              >
                {orderedTabs.map((t) => (
                  <div
                    className={
                      "tab " +
                      (t.uid === active && !terminalEditorVisible ? "selected " : "") +
                      (t.text !== t.saved ? "tab-dirty" : "")
                    }
                    key={t.uid}
                  >
                    <button
                      role="tab"
                      aria-selected={t.uid === active && !terminalEditorVisible}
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
                {terminalInEditor && <div className={"tab terminal-filetab" + (terminalEditorVisible ? " selected" : "")}>
                  <button type="button" role="tab" aria-label="Terminal no editor" title="Terminal no editor"
                    aria-selected={terminalEditorVisible} onClick={() => chooseBottom("terminal")}>
                    <SquareTerminal size={15} aria-hidden="true" /><span>Terminal</span>
                  </button>
                  <button type="button" className="tab-x" aria-label="Fechar aba Terminal"
                    title="Fechar aba sem encerrar a sessão"
                    onClick={() => { setTerminalInEditor(false); setLowerOpen(false); }}><X size={13} /></button>
                </div>}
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
                        await save(current.uid);
                      })}
                    >
                      <Save size={14} />
                    </button>
                  )}
                </>
              )}
            </div>
          )}
          {comparison ? (
            <ComparePanel diff={comparison} close={() => setComparison(null)} />
          ) : (
            <div className="editor-split">
              {current ? (
                <div
                  className="edit-area"
                  onFocusCapture={() => setSideFocused(false)}
                >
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
                        key={current.uid + "|" + renderEpoch}
                        ref={editor}
                        tab={current}
                        settings={editorScope(current)}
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
              {sideDoc && (
                <section
                  className="split-side"
                  aria-label="Editor lateral"
                  onFocusCapture={() => setSideFocused(true)}
                >
                  <header>
                    <Columns2 size={15} />
                    <FileGlyph name={sideDoc.name} />
                    <span>
                      {sideDoc.name}
                      {sideDoc.text !== sideDoc.saved ? " •" : ""}
                    </span>
                    {!sideDoc.readonlyMode && !sideDoc.hexView && (
                      <button
                        title="Salvar editor lateral"
                        aria-label="Salvar editor lateral"
                        onClick={run(async () => {
                          await save(sideDoc.uid);
                        })}
                      >
                        <Save size={14} />
                      </button>
                    )}
                    <button
                      title="Fechar divisão"
                      aria-label="Fechar divisão"
                      onClick={() => {
                        setSideUid("");
                        setSideFocused(false);
                      }}
                    >
                      <X size={15} />
                    </button>
                  </header>
                  {sideDoc.id && (sideDoc.readonlyMode || sideDoc.hexView) ? (
                    <PreviewViewer
                      id={sideDoc.id}
                      name={sideDoc.name}
                      mode={sideDoc.hexView ? "hex" : sideDoc.readonlyMode!}
                      showHex={() =>
                        setTabs((rows) =>
                          rows.map((t) =>
                            t.uid === sideDoc.uid ? { ...t, hexView: true } : t,
                          ),
                        )
                      }
                    />
                  ) : (
                    <Editor
                      key={sideDoc.uid + "|" + renderEpoch}
                      ref={sideEditor}
                      tab={sideDoc}
                      settings={editorScope(sideDoc)}
                      cache={cache.current}
                      onCursor={(l, c) => setCursor([l, c])}
                      onEdit={(uid, text) =>
                        setTabs((rows) =>
                          rows.map((t) => (t.uid === uid ? { ...t, text } : t)),
                        )
                      }
                    />
                  )}
                </section>
              )}
            </div>
          )}
          <div className="terminal-slot" data-terminal-slot="editor" ref={terminalSlots.editor} hidden={!terminalEditorVisible} />
          <div className="terminal-slot" data-terminal-slot="dock" ref={terminalSlots.dock} hidden={terminalInEditor} />
          <TerminalDock dock={terminalSlots.dock} editor={terminalSlots.editor} inEditor={terminalInEditor}>
            <BottomPanel
              maxHeight={terminalExpanded ? layoutBox.height : centerPanelCap}
              active={bottomTab}
              onTab={chooseBottom}
              open={terminalInEditor ? terminalEditorVisible : panelOpen}
              onToggle={() => setLowerOpen(false)}
              maximized={terminalExpanded}
              onToggleMaximized={terminalInEditor ? undefined : () => setDockMaximized(value => !value)}
              dockedInEditor={terminalInEditor}
              onOpenInEditor={toggleTerminalPlacement}
              launchRequest={launchRequest}
              defaultProfile={prefs.settings.terminalDefaultProfile}
              onSetDefaultProfile={(profile: string) => {
                if (isTerminalProfile(profile)) run(() => prefs.update({ terminalDefaultProfile: profile }))();
              }}
              onOpenTerminalSettings={() => setPreferenceSection("terminal")}
              onOpenNewWindow={window.pywebview?.api.new_terminal_window
                ? (profile: string, folderId: string | null) => run(async () => { await result(bridge().new_terminal_window!(profile, folderId)); })()
                : undefined}
              activeFile={focused?.id && focused.saved === focused.text &&
                /\.(?:[cm]?js|py|ps1|cmd|bat)$/i.test(focused.name)
                ? {id: focused.id, name: focused.name} : null}
              getSelectedText={() => focused && !focused.hexView && !focused.readonlyMode
                ? (sideFocused ? sideEditor.current : editor.current)?.selectedText() || ""
                : ""}
              workingFolders={roots}
              folderId={focused?.workspace?.id ?? workspace?.id}
              ready={ready}
              diagnostics={analyzed.diagnostics}
              diagnosticsBusy={analyzed.busy}
              fileLabel={focused?.name}
              onJump={jumpTo}
              debugFile={
                focused?.id &&
                /\.(js|cjs|mjs)$/i.test(focused.name) &&
                focused.saved === focused.text
                  ? { id: focused.id, name: focused.name }
                  : null
              }
            />
          </TerminalDock>
        </section>
        {prefs.settings.secondarySidebar && (
          <aside
            className="side secondary-side"
            style={{ width: secondaryActual }}
            aria-label="Barra lateral secundária"
          >
            <ExplorerSectionBox
              section="outline"
              open={true}
              toggle={() => void prefs.update({ secondarySidebar: false })}
            >
              {focused ? (
                outlineFor(focused.name, focused.text).map((item) => (
                  <button
                    className="tree-item"
                    key={item.line}
                    onClick={() => jumpTo(item.line, 1)}
                  >
                    {item.label}
                  </button>
                ))
              ) : (
                <p className="explorer-hint">Abra um editor.</p>
              )}
            </ExplorerSectionBox>
            <ExplorerSectionBox
              section="timeline"
              open={true}
              toggle={() => void prefs.update({ secondarySidebar: false })}
            >
              <TimelineList events={events} />
            </ExplorerSectionBox>
          </aside>
        )}
      </div>
      <footer className="statusbar">
        <span className="status-logo">
          <SquareTerminal size={13} />
        </span>
        <span className="status-ready">
          <i /> {ready ? "Local" : "Conectando"}
        </span>
        <button
          aria-label="Alternar painel inferior"
          aria-pressed={terminalInEditor ? terminalEditorVisible : panelOpen}
          title={"Painel (" + prefs.bindings.panel + ")"}
          onClick={toggleLower}
        >
          <PanelBottom size={13} />
        </button>
        <button
          aria-label="Configurações"
          title={"Configurações (" + prefs.bindings.settings + ")"}
          onClick={() => setPreferenceSection("settings")}
        >
          <Settings size={15} aria-hidden="true" />
        </button>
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
      {menu && (
        <ContextMenu key={menu.name} title={menu.name} kind="top"
          position={{ anchor: menu.anchor }} actions={menus[menu.name]}
          dismiss={() => setMenu(null)} />
      )}
      {treeMenu && (
        <ContextMenu key={treeMenu.entry.id + ":" + treeMenu.x + ":" + treeMenu.y}
          title={"Ações de " + treeMenu.entry.name} kind="tree"
          position={treeMenu} actions={menuFor(treeMenu.entry, treeMenuRoot)}
          dismiss={() => setTreeMenu(null)} />
      )}
      {treeDialog && (
        <ContextMenu title="Painéis do explorador" kind="overflow"
          position={{ anchor: treeDialog }}
          actions={(Object.keys(sections) as ExplorerSection[]).map((section) => ({
            label: sections[section],
            checked: sectionSet.has(section),
            run: () => requestSection(section),
          }))}
          dismiss={() => setTreeDialog(undefined)} />
      )}
      {newEntry && (
        <CreateEntryDialog
          kind={newEntry.kind}
          parent={newEntry.parent}
          create={createEntry}
          close={() => setNewEntry(null)}
        />
      )}
      {gallery && (
        <WorkspaceDialog
          title={"Prévia PNG · " + gallery.folder.name}
          close={() => setGallery(null)}
        >
          <p>
            Selecione uma imagem PNG desta pasta. A prévia só lê a imagem
            escolhida.
          </p>
          {gallery.png.length ? (
            <div className="recent-list">
              {gallery.png.map((entry) => (
                <button
                  key={entry.id}
                  onClick={run(async () => {
                    setGallery(null);
                    await openEntry(entry, gallery.root);
                  })}
                >
                  <FileGlyph name={entry.name} />
                  {entry.name}
                </button>
              ))}
            </div>
          ) : (
            <p>Nenhum PNG nesta pasta.</p>
          )}
          {gallery.limited && (
            <p>
              Lista limitada a até 60 arquivos PNG e 12 páginas da pasta
              selecionada.
            </p>
          )}
        </WorkspaceDialog>
      )}
      {config && (
        <JsonSettingsDialog
          title={
            config.entry
              ? "Configurações de " + config.entry.name
              : "Configuração do espaço de trabalho"
          }
          initial={config.data}
          save={saveScope}
          close={() => setConfig(null)}
        />
      )}
      {workspaceDialog === "recent" && (
        <RecentDialog
          items={recents}
          open={(id) => void openRecent(id).catch(message)}
          close={() => setWorkspaceDialog(null)}
        />
      )}
      {workspaceDialog === "revert" && (
        <WorkspaceDialog
          title="Reverter arquivo"
          close={() => setWorkspaceDialog(null)}
        >
          <p>
            Recarregar <strong>{focused?.name}</strong> do disco? Alterações não
            salvas neste arquivo serão descartadas.
          </p>
          <div className="dialog-actions">
            <button onClick={() => setWorkspaceDialog(null)}>Cancelar</button>
            <button className="primary" onClick={run(revert)}>
              Reverter
            </button>
          </div>
        </WorkspaceDialog>
      )}
      {preferenceSection && (
        <PreferencesPanel
          prefs={prefs}
          section={preferenceSection}
          onClose={() => setPreferenceSection(null)}
          onOpenSnippets={() => {
            setPreferenceSection(null);
            if (focused) setSnippetDialog(true);
            else notify("Abra um arquivo de texto primeiro.");
          }}
          tasks={npmScripts.map((item) => ({ label: item.name, type: "npm" }))}
          onOpenTasks={() => {
            setPreferenceSection(null);
            enableSection("npm");
          }}
          themes={[...builtinThemes, ...importedThemeChoices]}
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
        <CommandPicker commands={paletteCommands} close={() => setPalette(false)}
          run={(command) => run(command.run)()} />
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

import { I18nProvider, translate } from "./i18n";
import { deliverCompletionNotification, type NotificationOptions } from "./notifications";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from "react";
import { AnimatePresence, LayoutGroup, m, useReducedMotion } from "motion/react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Bell,
  Boxes,
  CheckCircle2,
  Settings,
  Settings2,
  Info,
  Code2,
  Columns2,
  MoreHorizontal,
  GripVertical,
  Rows2,
  ArrowLeftRight,
  PanelBottom,
  Check,
  Clipboard,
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
  Map as MapIcon,
  MessageSquare,
  Paperclip,
  Pencil,
  Scissors,
  Copy,
  Braces,
  LocateFixed,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Plus,
  Puzzle,
  RotateCcw,
  Save,
  Search,
  Square,
  SquareTerminal,
  Upload,
  X,
} from "lucide-react";
import { ChangeSet, Text, type EditorState } from "@codemirror/state";
import {
  Editor,
  type EditAPI,
  type ScopedEditorSettings,
} from "./components/Editor";
import { Branch } from "./components/Explorer";
import { useExplorerDrop } from "./components/explorer-drop";
import { ExplorerMoveFeedback, ExplorerMoveTargetBadge } from "./components/ExplorerMoveFeedback";
import { Breadcrumb } from "./components/Breadcrumb";
import {
  MutationDialog,
  type Mutation,
  type TreeAction,
  type TreeMenu,
} from "./components/TreeActions";
import { LayoutDivider, type LayoutResize } from "./components/LayoutDivider";
import { fitWorkbenchShell, previewWorkbenchPanel, type LayoutDimension } from "./components/workbench-fit";
import { panelAdjacentEditor, projectedMinimapLane, useEditorMinimapLane, type HorizontalPanelPosition } from "./components/editor-minimap-lane";
import { PanelDockDrop, usePanelDockDrop } from "./components/PanelDockDrop";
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
import { FileGlyph } from "./components/FileIcon";
import { EditorGroupTabStrip } from "./components/EditorGroupTabStrip";
import { EditorDragCue, type EditorDragIntent } from "./components/EditorDragCue";
import { useEditorTabPointerDrag, type EditorDragSource, type EditorDrop } from "./components/useEditorTabPointerDrag";
import { EditorGrid } from "./components/EditorGrid";
import { addGroupTab, closeGroup as closeGridGroup, createEditorGrid, focusGroup, joinGroups,
  groupContainingTab, layoutGeometry, listGroups, MAX_EDITOR_GROUPS, moveGroup, moveTab, removeGroupTab,
  resizeSplit, restoreEditorGrid, selectGroupTab, splitGroup,
  type DropEdge, type EditorGrid as EditorTree, type GroupId } from "./editor-layout-tree";
import "./components/editor-groups.css";
import { PreviewViewer } from "./components/PreviewViewer";
import { MarkdownPreview as Preview } from "./components/MarkdownPreview";
import { Welcome } from "./components/Welcome";
import { fileCommands } from "./components/FileMenu";
import { ContextMenu, type MenuAction } from "./components/ContextMenu";
import { useWorkspaceState } from "./workspace-state";
import { useExplorerOrder } from "./components/ExplorerOrder";
import { AgentChatPane } from "./components/AgentChatPane";
import { AgentChatConnections } from "./components/AgentChatConnections";
import { useAgentChat } from "./agent-chat-state";
import { isTerminalProfile, matchCommand, usePreferences } from "./prefs";
import { PreferencesPanel, type PreferenceSection } from "./PreferencesPanel";
import { BottomPanel, type FileRunHandle, type PlayStatus } from "./components/BottomPanel";
import { defaultFileAction, fileActions, runCapability, useRunCapabilities } from "./run-active-file";
import { EditorRunControl } from "./components/EditorRunControl";
import { PlayGlyph } from "./components/PlayGlyph";
import { ProjectRunFlow, ProjectToolbar, useProjectOptions, type ProjectRunIntent } from "./components/ProjectRunFlow";
import { HiddenToolTargets, TerminalBelowPreview, TerminalBelowTarget, ToolDestinationMenu, ToolDragPreview, ToolSurface, ToolTitleGrip, ToolTree, toolGroups, useToolWorkspace } from "./components/ToolWorkspace";
import { locateToolView, moveToolView, type ToolRegion, type ToolViewId } from "./tool-layout";
import { CommandPicker, PaletteTrigger } from "./components/CommandPicker";
import { TerminalDock } from "./components/TerminalDock";
import { layoutMenu } from "./layout-menu";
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
  type RunAction,
  type GameConfiguration,
  type ProjectRunChoice,
  type TimelineEvent,
  type WorkspaceSettings,
  type Folder as Workspace,
  type Plugin,
  type Tab,
} from "./bridge";
import { applyTheme, builtinThemes, builtinThemeColors } from "./theme";
import { watchDesktopApi } from "./desktop-ready";
import { WindowResize } from "./components/WindowResize";
import { EditorActionDialog, type EditorDialogModel } from "./components/EditorActionDialog";
import { isEditable, formatJson, isJson, occurrences, virtualPath, wordAt, type CodeEdit, type EditorActionTarget } from "./editor-local-actions";
import { semantic, setSemanticLocale, type SemanticDoc, type SemanticEdits, type SemanticLocation } from "./semantic";

type Panel = "explorer" | "extensions";
const isExecutableName = (name: string) => /\.exe$/i.test(name);
const isVisualStudioProject = (name: string) => /\.(?:vcxproj|slnx?)$/i.test(name);
const executableActionLabel = (kind: "file" | "picker") => kind === "file"
  ? "Executar este .exe" : "Escolher e executar .exe…";
type CodeMenu = {target:EditorActionTarget; x:number; y:number};
type CodeNavigation = "definition"|"references"|"typeDefinition"|"implementations";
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
      width="22"
      height="22"
      fill="none"
      aria-hidden="true"
    >
      <path d="m16 2.5 11.7 6.75v13.5L16 29.5 4.3 22.75V9.25Z" fill="var(--accent)" />
      <path d="m16 7.1 7.6 4.4v9L16 24.9l-7.6-4.4v-9Z" fill="var(--brand-core)" fillOpacity="0.88" />
      <path d="m16 10.6 4.6 2.65v5.5L16 21.4l-4.6-2.65v-5.5Z" fill="var(--accent)" fillOpacity="0.85" />
      <path d="m16 10.6 4.6 2.65-4.6 2.75-4.6-2.75Z" fill="#ffffff" fillOpacity="0.34" />
    </svg>
  );
}
function lang(name: string) {
  const ext = name.split(".").pop()?.toLowerCase() || "";
  return isMd(name)
    ? "Markdown"
    : {
        ts: "TypeScript",
        cts: "TypeScript",
        mts: "TypeScript",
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
const DISPLAY_VERSION = "0.6.8";
export function App() {
  const reducedMotion = useReducedMotion();
  const project = useWorkspaceState();
  const { workspace, setWorkspace, roots } = project;
  const prefs = usePreferences();
  const t = useCallback((source: string, args?: Readonly<Record<string, string | number>>) =>
    translate(prefs.settings.locale, source, args), [prefs.settings.locale]);
  useEffect(() => { setSemanticLocale(prefs.settings.locale); }, [prefs.settings.locale]);
  const [preferenceSection, setPreferenceSection] = useState<PreferenceSection | null>(null);
  const [outlineCollapsed,setOutlineCollapsed] = useState(false);
  const [timelineCollapsed,setTimelineCollapsed] = useState(false);
  const [dockMaximized, setDockMaximized] = useState(false);
  const [terminalSolo,setTerminalSolo] = useState(false);
  const [terminalInEditor, setTerminalInEditor] = useState(false);
  const [terminalEditorActive, setTerminalEditorActive] = useState(false);
  const [startupPanelOpen, setStartupPanelOpen] = useState(false);
  const [terminalBusy, setTerminalBusy] = useState(false);
  const fileRunRef = useRef<FileRunHandle>(null);
  const [playStatus,setPlayStatus]=useState<PlayStatus|null>(null);
  const [stopRequested,setStopRequested]=useState<string|null>(null);
  const stoppingPlay = !!playStatus && (playStatus.state==="draining" || stopRequested===playStatus.id);
  const [projectRun, setProjectRun] = useState<ProjectRunIntent | null>(null);
  const projectPlayButton = useRef<HTMLButtonElement>(null);
  const revealRunOutput = useRef<(view: "terminal" | "debug", useEditorIfHidden?: boolean) => void>(() => {});
  const [launchRequest, setLaunchRequest] = useState<{profile:string;folderId:string|null;seq:number}|null>(null);
  const terminalSlots = {
    dock: useRef<HTMLDivElement>(null), wide: useRef<HTMLDivElement>(null), editor: useRef<HTMLDivElement>(null),
  };
  const panelOpen = startupPanelOpen || prefs.settings.panel;
  const terminalEditorVisible = terminalInEditor && terminalEditorActive;
  const layout = prefs.settings.layout;
  const horizontalPreferred = layout.panelPosition === "bottom" || layout.panelPosition === "top";
  const panelCanMaximize = !horizontalPreferred || layout.panelAlignment === "center";
  const terminalExpanded = terminalInEditor ? terminalEditorVisible : panelOpen && panelCanMaximize && dockMaximized;
  useEffect(()=>{ if (!panelCanMaximize) setDockMaximized(false); },[panelCanMaximize]);
  useEffect(()=>setTerminalSolo(false),[prefs.activeProfile]);
  useEffect(() => {
    if (!panelOpen) setDockMaximized(false);
  }, [panelOpen]);
  useEffect(() => {
    window.obscureOpenTerminal = (request) => {
      if (!isTerminalProfile(request?.profile) || !(request.folderId === null ||
          (typeof request.folderId === "string" && request.folderId.length > 0 && request.folderId.length < 256))) return;
      setStartupPanelOpen(true);
      setTerminalInEditor(false);
      setTerminalEditorActive(false);
      setDockMaximized(true);
      setLaunchRequest((before) => ({ ...request, seq: (before?.seq ?? 0) + 1 }));
    };
    return () => { delete window.obscureOpenTerminal; };
  }, []);
  const [groups,setGroups] = useState(()=>createEditorGrid());
  const gridNow = useRef(groups);
  const gridProfile = useRef<string|null>(null);
  function persistEditorGrid(grid=gridNow.current) {
    if(!prefs.ready || gridProfile.current!==prefs.activeProfile)return;
    const next=layoutGeometry(grid);
    if(JSON.stringify(next.root)===JSON.stringify(prefs.settings.editorLayout?.root))return;
    try {void prefs.update({editorLayout:next});} catch(error) {message(error);}
  }
  function changeGrid(update:(state:EditorTree)=>EditorTree,save=false) {
    const before=gridNow.current, next=update(before);
    if(next!==before) {gridNow.current=next;setGroups(next);}
    if(save && next.root!==before.root)persistEditorGrid(next);
  }
  const codeEditors = useRef(new Map<string,EditAPI>());
  const [renderEpoch, bumpEditor] = useState(0);
  const [sectionSet, setSectionSet] = useState(new Set(defaultSections)),
    [collapsedSections, setCollapsedSections] = useState(
      new Set<ExplorerSection>(),
    );
  const [collapsedRoots, setCollapsedRoots] = useState(new Set<string>());
  const explorerOrder = useExplorerOrder(prefs, roots, sectionSet, (text) => notify(text));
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
  const [chatView, setChatView] = useState<"initial" | "open" | "closed">("initial");
  const chatOpen = chatView === "open";
  const [chatWidthPreference, setChatWidthPreference] = useState<number | null>(null);
  const [chatWidthPreview, setChatWidthPreview] = useState<number | null>(null);
  const chatToggle = useRef<HTMLButtonElement>(null);
  const chatHeading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    if (chatOpen) chatHeading.current?.focus({ preventScroll: true });
  }, [chatOpen]);
  const [gallery, setGallery] = useState<{
    folder: Entry;
    root: Workspace | null;
    png: Entry[];
    limited: boolean;
  } | null>(null);
  const [treeDialog, setTreeDialog] = useState<HTMLButtonElement>();
  const [codeMenu, setCodeMenu] = useState<CodeMenu | null>(null);
  const [codeDialog, setCodeDialog] = useState<EditorDialogModel | null>(null);
  const [codeBusy, setCodeBusy] = useState(false);
  const manualSaveOnly = useRef(new Set<string>());
  const [clipboardEntry, setClipboardEntry] = useState<{
    count: number;
    cut: boolean;
  } | null>(null);
  const target = useRef<{ entry: Entry; root: Workspace } | null>(null);
  const [movedSelection, setMovedSelection] = useState<string | null>(null);
  const [treeMenuRoot, setTreeMenuRoot] = useState<Workspace | null>(null);
  const [tabs, setTabs] = useState<Tab[]>([]),
    [sidebar, showSidebar] = useState(true),
    [previewHidden, setPreviewHidden] = useState<Set<string>>(new Set()),
    [palette, setPalette] = useState(false),
    [menu, setMenu] = useState<{ name: string; anchor: HTMLButtonElement } | null>(null),
    [editorGroupMenu,setEditorGroupMenu]=useState<HTMLButtonElement|null>(null),
    [plugins, setPlugins] = useState<Plugin[]>([]),
    [ready, setReady] = useState(false),
    [toastNotice, setToastNotice] = useState<(NotificationOptions & { text: string }) | null>(null),
    [cursors, setCursors] = useState<Record<string,[number,number]>>({}),
    [confirm, setConfirm] = useState<string | null>(null),
    [saving, setSaving] = useState(false);
  const [snippetDialog, setSnippetDialog] = useState(false),
    [themeNames, setThemeNames] = useState<Record<string, string>>({});
  const toolLayout = prefs.settings.toolLayout;
  const tools = useToolWorkspace(toolLayout, value => {
    if (locateToolView(value,"terminal")?.region !== "panel") setTerminalSolo(false);
    run(() => prefs.update({ toolLayout: value }))();
  }, showToolRegion, prefs.activeProfile, prefs.ready, dockTerminalBelowEditor);
  const primaryTools = toolLayout.regions.primary;
  const compactNavigation = primaryTools?.kind === "group" && primaryTools.views.length === 2 &&
    primaryTools.views[0] === "explorer" && primaryTools.views[1] === "extensions" &&
    prefs.settings.layout.activityPosition !== "hidden";
  const regionVisible = (region: ToolRegion) => region === "primary" ? sidebar :
    region === "secondary" ? prefs.settings.secondarySidebar : panelOpen && !terminalInEditor;
  const toolVisible = (view: ToolViewId) => {
    const at = locateToolView(toolLayout,view);
    return !!at && regionVisible(at.region) && tools.activeIn(at.group) === view;
  };
  const [layoutPreview, setLayoutPreview] = useState<{field: LayoutDimension;value: number} | null>(null);
  const [maximized, setMaximized] = useState(false),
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
    shellBody = useRef<HTMLDivElement>(null),
    centerStage = useRef<HTMLElement>(null),
    editorCommandBar = useRef<HTMLDivElement>(null),
    editorWorkspace = useRef<HTMLDivElement>(null),
    activityRail = useRef<HTMLElement>(null),
    inMutation = useRef(false);
  const [layoutBox, setLayoutBox] = useState(() => ({
    width: window.innerWidth, height: window.innerHeight, commandHeight: 0,
  }));
  useLayoutEffect(() => {
    const body = shellBody.current, rail = activityRail.current, commands=editorCommandBar.current;
    if (!body) return;
    const measure = () => {
      const horizontal = layout.activityPosition === "top" || layout.activityPosition === "bottom";
      const width = body.clientWidth;
      const height = Math.max(0, body.clientHeight - (horizontal ? rail?.offsetHeight || 0 : 0));
      const commandHeight=commands?.offsetHeight ?? 0;
      setLayoutBox(before => before.width === width && before.height === height && before.commandHeight===commandHeight
        ? before : { width, height, commandHeight });
    };
    let raf = 0;
    const observer = new ResizeObserver(() => {
      if (raf) cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => { raf = 0; measure(); });
    });
    observer.observe(body);
    if (rail) observer.observe(rail);
    if (commands) observer.observe(commands);
    measure();
    return () => {
      if (raf) cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, [layout.activityPosition]);
  const activePreview = layoutPreview ? { [layoutPreview.field]: layoutPreview.value } : {};
  const defaultChatWidth = Math.min(380, Math.max(252, layoutBox.width * .28));
  const chatWidth = chatOpen ? chatWidthPreview ?? chatWidthPreference ?? defaultChatWidth : undefined;
  const shellBounds = {
    ...layoutBox, chatWidth,
    primary: sidebar,
    secondary: prefs.settings.secondarySidebar,
    panel: panelOpen && !terminalInEditor,
    rail: layout.activityPosition === "side"
      ? (prefs.settings.density === "compact" ? 41 : 48) * prefs.settings.uiZoom / 100 : 0,
  };
  const dimensions={...layout,...activePreview};
  const fitted = fitWorkbenchShell(layout, dimensions, shellBounds);
  const resizeChat: LayoutResize = {
    ...fitted.chatSize,
    preview: setChatWidthPreview,
    finish: (width) => {
      if (width !== undefined) setChatWidthPreference(width);
      setChatWidthPreview(null);
    },
  };
  // Center lives in the editor grid. Wide horizontal alignments use the body
  // tracks so covered sidebars end at the panel edge instead of being overlaid.
  const widePanel = panelOpen && !terminalInEditor && horizontalPreferred && layout.panelAlignment !== "center";
  function resizeLayout(field: LayoutDimension, bounds: Pick<LayoutResize, "value" | "min" | "max">): LayoutResize {
    return {
      ...bounds,
      preview: (value) => setLayoutPreview({ field, value }),
      finish: (value) => {
        if (value !== undefined && prefs.ready)
          run(() => prefs.setLayout({ [field]: value }))();
        setLayoutPreview(null);
      },
    };
  }
  const {drop,carried,trace,dragTab,dragGroup}=useEditorTabPointerDrag(!comparison && !terminalExpanded,applyEditorDrop);
  const panelDrag = usePanelDockDrop(panelOpen && !terminalInEditor && prefs.ready, (position) => {
    if (!prefs.ready) return;
    if (position !== layout.panelPosition)
      run(() => prefs.setLayout({ panelPosition: position }))();
    setTerminalSolo(false);
    setDockMaximized(false);
  }, () => setPreferenceSection("layout"));
  const railHeight=layout.activityPosition==="top"||layout.activityPosition==="bottom"
    ? activityRail.current?.offsetHeight || 0 : 0;
  const openBridge = useRef<(e: Entry) => Promise<void>>(async () => {});
  const focusSequence = useRef(0);
  const docs = useRef<Tab[]>([]);
  docs.current = tabs;
  const groupIds = listGroups(groups.root);
  const primarySeat = groups.groups.main ? "main" : groupIds[0];
  const documents = new Map(tabs.map(tab=>[tab.uid,tab]));
  const pendingProject = projectRun && documents.get(projectRun.uid);
  const validProjectRun = projectRun && pendingProject?.id === projectRun.id && pendingProject.name === projectRun.name;
  useEffect(() => { if (projectRun && !validProjectRun) setProjectRun(null); }, [projectRun, validProjectRun]);
  const currentIn = (seat:GroupId) => documents.get(groups.groups[seat]?.selected || "");
  const focused = currentIn(groups.focus);
  const activeProject = focused?.id && isVisualStudioProject(focused.name) && projectRunAvailable() ? focused : undefined;
  const projectOptions = useProjectOptions(activeProject?.id ?? undefined, activeProject?.name);
  const projectBusy = terminalBusy || !!projectRun;
  const canPlayProject = !!activeProject && !projectBusy && !playStatus && !!projectOptions.eligible.length;
  const canBuildProject = !!activeProject && !projectBusy && !saving && activeProject.saved===activeProject.text
    && projectOptions.buildable && typeof window.pywebview?.api.session_project_build==="function";
  // Docking can reveal the code from behind a Terminal editor tab, or widen
  // it from a side dock. Predict the effective lane without moving the editor
  // or session during a drag; a settled dock uses the actual rendered edge.
  function minimapIdentity(group: GroupId, treePath = "") {
    const doc = currentIn(group);
    if (prefs.settings.minimap && !comparison && doc && !doc.hexView && !doc.readonlyMode &&
        (!isMd(doc.name) || previewHidden.has(doc.uid))) return doc.uid + "|" + renderEpoch + treePath;
  }
  const adjacentBottom = panelAdjacentEditor(groups.root, "bottom", 0);
  const topPanel = fitted.panelPosition === "top";
  const adjacentTop = topPanel ? panelAdjacentEditor(groups.root, "top", 0) : adjacentBottom;
  const codeVisible = !terminalExpanded;
  const liveBottomLane = useEditorMinimapLane(editorWorkspace, adjacentBottom.group,
    codeVisible ? minimapIdentity(adjacentBottom.group, adjacentBottom.treePath) : undefined);
  const liveTopLane = useEditorMinimapLane(editorWorkspace, adjacentTop.group,
    codeVisible && topPanel ? minimapIdentity(adjacentTop.group, adjacentTop.treePath) : undefined);
  const dockInset = !widePanel && codeVisible && layout.panelAlignment==="center" &&
    (fitted.panelPosition==="bottom" || topPanel) ? (topPanel ? liveTopLane : liveBottomLane) : 0;
  function projectedLane(width: number, position: HorizontalPanelPosition) {
    const edge = panelAdjacentEditor(groups.root, position, width);
    return minimapIdentity(edge.group) ? projectedMinimapLane(edge.width) : 0;
  }
  const belowBounds = tools.source?.view==="terminal"
    ? previewWorkbenchPanel({...layout,panelPosition:"bottom",panelAlignment:"center"},dimensions,shellBounds,railHeight) : null;
  const futureBelowLane = belowBounds ? projectedLane(belowBounds.width,"bottom") : 0;
  const belowPreview = belowBounds && {...belowBounds,width:belowBounds.width-futureBelowLane};
  const regionPreview = panelDrag.hovered
    ? previewWorkbenchPanel({...layout,panelPosition:panelDrag.hovered},dimensions,shellBounds,railHeight,projectedLane) : null;
  const cursor = (focused && cursors[focused.uid]) || [1,1];
  const viewMode = focused?.hexView ? "hex" : focused?.readonlyMode;
  const agentWorkspaceRoot=focused?.workspace ?? (roots.length===1?roots[0]:workspace);
  const refreshAfterAgentMutation = async (changedPaths: string[]) => {
    advanceTree((n) => n + 1);
    const rootId = agentWorkspaceRoot?.id;
    if (!rootId || !changedPaths.length) return;
    const targets = new Set(changedPaths.map((p) => p.replace(/\\/g, "/").replace(/^\.\//, "")));
    const names = new Set(Array.from(targets, (p) => p.split("/").pop() || p));
    const candidates = docs.current.filter(
      (doc) => Boolean(doc.id) && !doc.readonlyMode && !doc.hexView && doc.saved === doc.text
        && doc.workspace?.id === rootId && (targets.has(doc.name) || names.has(doc.name)),
    );
    for (const doc of candidates) {
      if (!doc.id) continue;
      try {
        const loaded = await result(bridge().read_file(doc.id));
        if (docs.current.some((d) => d.uid === doc.uid && d.saved === d.text)) {
          for (const key of cache.current.keys()) if (key.startsWith(doc.uid + "|")) cache.current.delete(key);
          setTabs((old) => old.map((d) => d.uid === doc.uid && d.saved === d.text ? { ...d, ...loaded, saved: loaded.text } : d));
        }
      } catch {
        // File might have been deleted or moved; tree refresh already reflects the disk state.
      }
    }
    if (candidates.length) bumpEditor((n) => n + 1);
  };
  const notify = useCallback((text: string, opts?: NotificationOptions) => {
    setToastNotice(text ? { text, ...opts } : null);
  }, []);
  const agentChat = useAgentChat(
    chatOpen,
    ready,
    agentWorkspaceRoot?.id,
    agentWorkspaceRoot?.name ?? undefined,
    (paths) => void refreshAfterAgentMutation(paths),
    () => fileRunRef.current?.getContextSnapshot?.() ?? { problems: analyzed.diagnostics ?? [], terminals: [] },
    (event) => deliverCompletionNotification({
      title: event.title || "Obscure",
      body: event.body,
      kind: event.kind,
    }),
  );
  useEffect(() => {
    const guardExternalDrop = (event: DragEvent) => {
      const types = event.dataTransfer?.types;
      if (!types || (!Array.from(types).includes("Files") && !Array.from(types).includes("text/uri-list"))) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest("[data-agent-chat-drop-zone]")) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
    };
    window.addEventListener("dragover", guardExternalDrop);
    window.addEventListener("drop", guardExternalDrop);
    return () => {
      window.removeEventListener("dragover", guardExternalDrop);
      window.removeEventListener("drop", guardExternalDrop);
    };
  }, []);
  useEffect(() => {
    if (!ready || !roots.length) return;
    const onFocus = () => advanceTree((n) => n + 1);
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [ready, roots.length]);
  useEffect(() => {
    if (!ready || tabs.length > 0 || typeof window.pywebview?.api?.recent_workspaces !== "function") return;
    let alive = true;
    void result(bridge().recent_workspaces())
      .then((rows) => {
        if (alive) setRecents(rows);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [ready, tabs.length]);
  const analyzed = useLocalDiagnostics(focused, ready);
  const runCaps = useRunCapabilities(ready, groupIds.map(currentIn));
  const orderedTabs = [
    ...tabs.filter((d) => d.text !== d.saved),
    ...tabs.filter((d) => d.text === d.saved),
  ];
  const listedIn = (seat:GroupId) => {
    const rows=(groups.groups[seat]?.tabs || []).map(uid=>documents.get(uid)).filter((tab):tab is Tab=>!!tab);
    return rows;
  };
  function editGroupDocument(uid:string,text:string) {
    const tab=docs.current.find(item=>item.uid===uid);
    if(tab && tab.text===tab.saved && text!==tab.saved){
      changeGrid(state=>{
        const owner=groupContainingTab(state,uid);
        if(!owner || state.groups[owner].tabs[0]===uid)return state;
        const members=state.groups[owner].tabs, at=members.indexOf(uid);
        const slot=members.findIndex((id,index)=>{
          if(index>=at)return false;
          const doc=docs.current.find(row=>row.uid===id);
          return doc?.text===doc?.saved;
        });
        if(slot<0)return state;
        const selected=state.groups[owner].selected;
        return focusGroup(selectGroupTab(moveTab(state,uid,owner,slot),owner,selected),state.focus);
      });
    }
    setTabs(rows=>rows.map(doc=>doc.uid===uid ? {...doc,text} : doc));
  }
  function setMarkdownPreview(uid: string, show: boolean) {
    setPreviewHidden((prev) => {
      const next = new Set(prev);
      show ? next.delete(uid) : next.add(uid);
      return next;
    });
  }
  useEffect(()=>{
    if(!prefs.ready || gridProfile.current===prefs.activeProfile)return;
    gridProfile.current=prefs.activeProfile;
    const old=gridNow.current;
    changeGrid(()=>restoreEditorGrid(prefs.settings.editorLayout,
      docs.current.map(tab=>tab.uid),old.groups[old.focus]?.selected || ""));
  },[prefs.ready,prefs.activeProfile,prefs.settings.editorLayout]);
  function activateGroupFile(state:EditorTree,uid:string,seat?:GroupId) {
    const owner=groupContainingTab(state,uid), dest=seat && state.groups[seat] ? seat : owner || state.focus;
    if(!owner)return focusGroup(addGroupTab(state,dest,uid),dest);
    if(owner!==dest)return focusGroup(moveTab(state,uid,dest),dest);
    return focusGroup(selectGroupTab(state,dest,uid),dest);
  }
  function retainGroupTabs(rows: readonly Tab[]) {
    const ids=new Set(rows.map(row=>row.uid));
    changeGrid(state=>{
      let next=state;
      for(const group of Object.values(state.groups))
        for(const uid of group.tabs) if(!ids.has(uid)) next=removeGroupTab(next,uid);
      return next;
    });
    setCursors(old=>Object.fromEntries(Object.entries(old).filter(([uid])=>ids.has(uid))));
  }

  const selected = useRef("");
  selected.current = focused?.uid || "";
  const count = useRef(0),
    opening = useRef(new Set<string>()),
    cache = useRef(new Map<string, EditorState>()),
    baseTheme = useRef<Record<string, string>>({}),
    lastDirty = useRef<boolean | null>(null);
  const dirty = tabs.some((d) => d.saved !== d.text);
  const showPalette = () => {
    setMenu(null);
    setEditorGroupMenu(null);
    setTreeMenu(null);
    setTreeDialog(undefined);
    setCodeMenu(null);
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
    setMovedSelection(null);
    returnToEditor();
    const visit = { entry, workspace: root };
    if (record) history.record(visit);
    setFolderLocation(visit);
    if (root) setWorkspace(root);
    showNavigation("explorer");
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
      seat,
    }: { record?: boolean; reveal?: boolean; seat?: GroupId } = {},
  ) {
    setMovedSelection(null);
    returnToEditor();
    setComparison(null);
    changeGrid(state=>activateGroupFile(state,tab.uid,seat));
    setFolderLocation(null);
    const visit = visitFromTab(tab);
    if (record && visit) history.record(visit);
    if (reveal && visit?.workspace) {
      setWorkspace(visit.workspace);
      showNavigation("explorer");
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
    placement?: GroupId,
  ) {
    const hit = docs.current.find((d) => d.id === entry.id);
    if (hit) {
      activateTab(hit, { record, reveal, seat:placement });
      return;
    }
    if (entry.kind !== "file" || opening.current.has(entry.id)) return;
    opening.current.add(entry.id);
    const seat = placement ?? groups.focus;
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
      const api = bridge();
      if (/\.png$/i.test(entry.name))
        newTab = { ...stub, language: "PNG", readonlyMode: "image" };
      else if (api.read_document) {
        const opened = await result(api.read_document(entry.id));
        newTab = opened.mode === "hex"
          ? { ...stub, language: "Binário", readonlyMode: "hex" }
          : { ...stub, ...opened.document, saved: opened.document.text };
      } else {
        // Compatibility for an older host or a mock without display-mode lookup.
        try {
          const obj = await result(api.read_file(entry.id));
          newTab = { ...stub, ...obj, saved: obj.text };
        } catch (error) {
          try {
            await result(api.read_hex(entry.id, 0));
          } catch {
            throw error;
          }
          newTab = { ...stub, language: "Binário", readonlyMode: "hex" };
        }
      }
      setTabs((ts) => [...ts, newTab]);
      activateTab(newTab, { record, reveal, seat });
    } finally {
      opening.current.delete(entry.id);
    }
  }
  async function openWorkspaceChanged(entry: Entry) {
    const current = docs.current.find(doc => doc.id === entry.id);
    if (current && !current.readonlyMode && !current.hexView && current.saved===current.text) {
      const loaded = await result(bridge().read_file(entry.id));
      if (docs.current.some(d=>d.uid===current.uid && d.saved===d.text)) {
        for (const key of cache.current.keys()) if (key.startsWith(current.uid+"|")) cache.current.delete(key);
        setTabs(old=>old.map(d=>d.uid===current.uid && d.saved===d.text ? {...d,...loaded,saved:loaded.text} : d));
        bumpEditor(n=>n+1);
      }
    }
    return openEntry(entry,agentWorkspaceRoot??null,true,true);
  }
  openBridge.current = async (e) => openEntry(e);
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
  function newFile() { addGroupFile(); }
  function addGroupFile(seat?:GroupId) {
    returnToEditor();
    const uid = rid(),
      name = t("Sem título {number}", {number:++count.current});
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
    changeGrid(state=>activateGroupFile(state,uid,seat));
    setComparison(null);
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
      manualSaveOnly.current.delete(which);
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
      notify(t("Arquivo salvo."));
      return true;
    } finally {
      setSaving(false);
    }
  }
  function remove(uid: string) {
    manualSaveOnly.current.delete(uid);
    const next=docs.current.filter((x) => x.uid !== uid);
    setTabs(rows=>rows.filter(x=>x.uid!==uid));
    retainGroupTabs(next);
    if (!next.length) setFolderLocation(null);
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
    setCodeMenu(null);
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
      notify(t("Salve ou feche as alterações neste item antes de continuar."));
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
        t("Salve ou feche as alterações neste item antes de continuar."),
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
        notify(t("Renomeado: {name}", {name:updated.name}));
      } else {
        const response = await result(bridge().trash_entry(entry.id));
        if (!response?.trashed)
          throw Error(t("Não foi possível mover esse item para a recuperação."));
        const gone = docs.current.filter((tab) => tabWithin(tab, entry.id));
        const survivors = docs.current.filter(
          (tab) => !tabWithin(tab, entry.id),
        );
        setTabs(survivors);
        retainGroupTabs(survivors);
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
        notify(t("Movido para a recuperação do Obscure."));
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
        t("Salve ou feche as alterações das pastas abertas antes de trocar o espaço de trabalho."),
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
    retainGroupTabs(survivors);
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
      showNavigation("explorer");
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
        t("Salve ou feche os arquivos alterados desta pasta antes de removê-la."),
      );
      return;
    }
    await result(bridge().remove_workspace_folder(folder.id));
    project.remove(folder.id);
    history.forgetWorkspace(folder.id);
    const survivors = docs.current.filter((x) => x.workspace?.id !== folder.id);
    setTabs(survivors);
    retainGroupTabs(survivors);
    if (folderLocation?.workspace?.id === folder.id) setFolderLocation(null);
    if (target.current?.root.id === folder.id) target.current = null;
    notify(
      t("Pasta removida do espaço de trabalho. Os arquivos não foram apagados."),
    );
  }
  async function openWorkspace() {
    if (!allowWorkspaceSwitch()) return;
    const doc = await result(bridge().open_workspace());
    if (doc) {
      resetWorkspaceViews();
      discardClosedRoots(doc.roots);
      project.fromDocument(doc);
      showNavigation("explorer");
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
      showNavigation("explorer");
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
          ? t("Cópia do espaço de trabalho salva.")
          : t("Espaço de trabalho salvo."),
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
    notify(entry.kind === "file" ? t("Arquivo criado.") : t("Pasta criada."));
  }
  async function copyPath(entry: Entry, relative: boolean) {
    const paths = await result(bridge().entry_paths(entry.id));
    const value = relative ? paths.relative : paths.absolute;
    if (!value)
      throw Error(
        t("Este arquivo não tem caminho relativo no espaço de trabalho."),
      );
    await copyWorkbenchText(value);
    notify(relative ? t("Caminho relativo copiado.") : t("Caminho copiado."));
  }
  async function clipboardPut(entry: Entry, cut: boolean) {
    if (
      cut &&
      docs.current.some((x) => tabWithin(x, entry.id) && x.text !== x.saved)
    )
      throw Error(t("Salve ou feche os arquivos alterados antes de recortar."));
    const marked = await result(bridge().copy_entries([entry.id], cut));
    setClipboardEntry(marked);
    notify(
      cut
        ? t("Recortado para colar em uma pasta do workspace.")
        : t("Copiado para colar em uma pasta do workspace."),
    );
  }
  function patchMovedEntry(item: Entry, root: Workspace | null) {
    history.relocate(item, root);
    setTabs((prev) =>
      prev.map((tab) => {
        if (!tabWithin(tab, item.id)) return tab;
        if (tab.id === item.id)
          return { ...tab, name: item.name, ancestors: item.ancestors, workspace: root };
        const previous = tab.ancestors || [],
          pos = previous.findIndex((x) => x.id === item.id);
        return {
          ...tab,
          workspace: root,
          ancestors: [...(item.ancestors || []), asDirectory(item), ...previous.slice(pos + 1)],
        };
      }),
    );
  }

  async function clipboardPaste(parent = selectedParent()) {
    if (!parent || !clipboardEntry) return;
    const root = target.current?.root || workspace;
    const pasted = await result(bridge().paste_entries(parent.id));
    if (clipboardEntry.cut) {
      for (const item of pasted) patchMovedEntry(item, root || null);
      setFolderLocation(null);
      setClipboardEntry(null);
    }
    setExpanded((prev) => new Set([...prev, parent.id]));
    advanceTree((x) => x + 1);
    notify(t("Conteúdo colado."));
  }

  function expandDropDestination(folder: Entry, root: Workspace) {
    setExpanded((previous) => {
      const chain = [...(folder.ancestors || []).map((dir) => dir.id), folder.id];
      return chain.every((id) => previous.has(id)) ? previous : new Set([...previous, ...chain]);
    });
    setCollapsedRoots((previous) => {
      if (!previous.has(root.id)) return previous;
      const next = new Set(previous);
      next.delete(root.id);
      return next;
    });
  }

  function canMoveFromExplorer(entry: Entry) {
    if (inMutation.current || docs.current.some((tab) => tabWithin(tab, entry.id) && tab.text !== tab.saved)) {
      notify(t("Salve ou feche as alterações neste item antes de continuar."));
      return false;
    }
    return true;
  }

  async function moveFromExplorer(entry: Entry, folder: Entry, root: Workspace) {
    if (!canMoveFromExplorer(entry)) return;
    inMutation.current = true;
    try {
      const relocated = await result(bridge().move_entry(entry.id, folder.id));
      patchMovedEntry(relocated, root);
      expandDropDestination(folder, root);
      target.current = { entry: relocated, root };
      setMovedSelection(relocated.id);
      setTreeFocus({ id: relocated.id, nonce: ++focusSequence.current });
      advanceTree((current) => current + 1);
      notify(t("Movido para {folder}: {name}", { folder: folder.name, name: relocated.name }));
    } catch (error) {
      message(error);
    } finally {
      inMutation.current = false;
    }
  }

  const explorerDrop = useExplorerDrop({
    enabled: ready && toolVisible("explorer") && typeof window.pywebview?.api?.move_entry === "function",
    canStart: canMoveFromExplorer,
    expand: expandDropDestination,
    move: moveFromExplorer,
    chatDropEnabled: chatOpen && agentChat.exposed && !agentChat.running && !agentChat.configuring,
    onDropToChat: (entry) => agentChat.attachWorkspaceEntries([entry.id]),
  });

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
      minimap: prefs.settings.minimap,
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
    notify(t("Configurações locais salvas."));
  }
  function enableSection(sec: ExplorerSection) {
    setSectionSet((prev) => new Set([...prev, sec]));
    setCollapsedSections((prev) => new Set([...prev].filter((x) => x !== sec)));
    showNavigation("explorer");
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
  function closeChat() {
    setChatWidthPreview(null);
    setChatView("closed");
    chatToggle.current?.focus({ preventScroll: true });
  }
  function attachDraft(entry: Entry) {
    setChatDraft((prev) =>
      prev.some((x) => x.id === entry.id) ? prev : [...prev, entry],
    );
    setChatView("open");
    notify(t("Adicionado ao rascunho local; nada enviado."));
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
  function codeEditor(uid:string) { return codeEditors.current.get(uid) ?? null; }
  function captureCodeTarget(tab?: Tab): EditorActionTarget | null {
    if (!isEditable(tab)) return null;
    const snapshot = codeEditor(tab.uid)?.snapshot();
    return snapshot ? { ...snapshot, uid:tab.uid, source:tab.text, name:tab.name } : null;
  }
  function openCodeMenu(target: EditorActionTarget, x: number, y: number) {
    setMenu(null);
    setTreeDialog(undefined);
    setTreeMenu(null);
    changeGrid(state=>focusGroup(state,groupContainingTab(state,target.uid) || state.focus));
    setCodeMenu({ target, x, y });
  }
  function showCodeContext(event: ReactMouseEvent<HTMLDivElement>, tab: Tab) {
    const handle = codeEditor(tab.uid);
    if (!handle) return;
    event.preventDefault();
    event.stopPropagation();
    handle.focus();
    const {from,to} = handle.snapshot();
    const keyboard = event.clientX === 0 && event.clientY === 0;
    const offset = !keyboard ? handle.positionAtCoords(event.clientX,event.clientY) : null;
    if (offset !== null && (from === to || offset < from || offset > to)) handle.setRange(offset,offset);
    const target = captureCodeTarget(tab);
    if (target) {
      const bounds = event.currentTarget.getBoundingClientRect();
      openCodeMenu(target, keyboard ? bounds.left + 30 : event.clientX, keyboard ? bounds.top + 32 : event.clientY);
    }
  }
  function confirmCodeTarget(target: EditorActionTarget) {
    const tab = docs.current.find(t => t.uid === target.uid);
    if (!isEditable(tab) || tab.text !== target.source || tab.name !== target.name)
      throw Error(t("O editor mudou desde a abertura do menu. Tente novamente."));
    return tab;
  }
  function editCodeAtTarget(target: EditorActionTarget, insert: string) {
    confirmCodeTarget(target);
    const handle=codeEditor(target.uid);
    if (!handle?.applyEdits([{from:target.from,to:target.to,insert}]))
      throw Error(t("O editor não está mais visível. Abra a aba e tente novamente."));
    handle.focus();
  }
  async function copyCode(target: EditorActionTarget, cut = false) {
    confirmCodeTarget(target);
    if (!target.text) return;
    await copyWorkbenchText(target.text);
    if (cut) editCodeAtTarget(target, "");
  }
  async function pasteCode(target: EditorActionTarget) {
    confirmCodeTarget(target);
    const read = navigator.clipboard?.readText?.bind(navigator.clipboard);
    const native = window.pywebview?.api?.clipboard_text;
    let plain: string | undefined;
    if (read) {
      const grant = !native || await navigator.permissions?.query({name:"clipboard-read" as PermissionName})
        .then(value => value.state === "granted").catch(() => false);
      if (grant) {
        try { plain = await read(); } catch { /* Use the native text-only method. */ }
      }
    }
    if (plain === undefined && native) plain = await result(bridge().clipboard_text!());
    if (plain === undefined) throw Error(t("Não foi possível ler a área de transferência. Use Ctrl+V no editor."));
    if (!plain.length) throw Error(t("A área de transferência não contém texto."));
    if (plain.length > 2 * 1024 * 1024 || plain.includes("\0"))
      throw Error(t("O texto para colar é inválido ou excede o limite."));
    editCodeAtTarget(target, plain.replace(/\r\n?/g,"\n"));
  }
  function changeOccurrences(target: EditorActionTarget) {
    confirmCodeTarget(target);
    const match = occurrences(target.source,target);
    const handle=codeEditor(target.uid);
    if (!match.ranges.length || !handle?.setRanges(match.ranges,match.primary))
      throw Error(t("Nenhuma ocorrência selecionável neste editor."));
    handle.focus();
    notify(t("Ocorrências selecionadas neste arquivo: {count}.", {count:match.ranges.length}));
  }
  const analysisLock = useRef(false);
  async function withCodeAnalysis<T>(analyze: () => Promise<T>) {
    if (analysisLock.current) throw Error(t("Aguarde a análise local em andamento."));
    analysisLock.current = true;
    setCodeBusy(true);
    try {return await analyze();}
    finally {analysisLock.current = false;setCodeBusy(false);}
  }
  function semanticSources(target: EditorActionTarget, onlyTarget = false): SemanticDoc[] {
    confirmCodeTarget(target);
    return docs.current.filter(isEditable).filter(t => semantic.supports(t.name) && (!onlyTarget || t.uid===target.uid))
      .map(t => ({ id:t.uid, name:t.name, path:virtualPath(t), text:t.text }));
  }
  function verifySemanticSource(source: SemanticDoc) {
    const tab = docs.current.find(t=>t.uid===source.id);
    if (!isEditable(tab) || source.text!==tab.text || source.name!==tab.name || source.path!==virtualPath(tab))
      throw Error(t("Um dos arquivos abertos mudou. Abra o menu de novo para recalcular."));
    return tab;
  }
  function codeOffset(target: EditorActionTarget) {
    const word = wordAt(target.source, target.cursor);
    return word ? Math.min(word.from+1, word.to-1) : target.cursor;
  }
  function jumpCodeLocation(row: SemanticLocation, sources: SemanticDoc[]) {
    const source = sources.find(doc=>doc.id===row.id);
    if (!source) throw Error(t("O destino não está em um arquivo aberto."));
    const tab = verifySemanticSource(source);
    setCodeDialog(null);
    const immediately=codeEditor(tab.uid);
    activateTab(tab);
    const jump=()=>{
      const visible=docs.current.find(item=>item.uid===tab.uid);
      if(visible?.text!==source.text)return;
      const editor=codeEditor(tab.uid);
      editor?.jumpTo(row.line,row.column);
      editor?.setRange(row.start,row.end);
    };
    if(immediately)jump();
    else requestAnimationFrame(()=>requestAnimationFrame(jump));
  }
  async function navigateCode(target: EditorActionTarget, action: CodeNavigation) {
    const sources = semanticSources(target);
    const results = await withCodeAnalysis(() => semantic[action](sources, target.uid, codeOffset(target)));
    confirmCodeTarget(target);
    if (!results.length) {
      notify(t("Nenhum destino encontrado nos arquivos JS/TS abertos."));
      return;
    }
    if (results.length === 1 && action !== "references") {
      jumpCodeLocation(results[0],sources);
      return;
    }
    const titles = {
      definition:"Definições", references:"Referências", typeDefinition:"Definições de tipo", implementations:"Implementações",
    };
    setCodeDialog({type:"locations",title:t(titles[action]),locations:results,choose:(row)=>jumpCodeLocation(row,sources)});
  }
  async function callHierarchy(target: EditorActionTarget) {
    const sources=semanticSources(target);
    const nodes=await withCodeAnalysis(()=>semantic.calls(sources,target.uid,codeOffset(target)));
    confirmCodeTarget(target);
    if (!nodes.length) {notify(t("Não foi possível identificar uma função para a hierarquia."));return;}
    const groups=nodes.flatMap(node=>[
      {label:t("Chamadas recebidas · {name}", {name: node.symbol}),items:node.incoming.flatMap(call=>
        (call.sites.length?call.sites:[call.item]).map(location=>({...location,label:call.symbol})))},
      {label:t("Chamadas realizadas · {name}", {name: node.symbol}),items:node.outgoing.flatMap(call=>
        (call.sites.length?call.sites:[call.item]).map(location=>({...location,label:call.symbol})))},
    ]);
    setCodeDialog({type:"locations",title:t("Hierarquia de chamadas"),locations:[],groups,choose:row=>jumpCodeLocation(row,sources)});
  }
  async function quickFixCode(target: EditorActionTarget) {
    const tab=confirmCodeTarget(target),sources=semanticSources(target);
    const fixes=await withCodeAnalysis(()=>semantic.codeFixes(sources,target.uid,
      {start:target.from,end:target.to},{tabSize:editorScope(tab).tabSize??2,insertSpaces:true}));
    confirmCodeTarget(target);
    if (!fixes.length) {notify(t("Nenhuma correção local disponível nesta seleção."));return;}
    setCodeDialog({type:"refactors",title:t("Correção rápida"),choices:fixes.map((fix,i)=>({
      refactor:"local",action:String(i),label:fix.title,detail:fix.diagnostic.message,
    })),choose:async(choice)=>{
      const fix=fixes[Number(choice.action)];
      if(fix)reviewSemanticEdits(t("Revisar correção"),fix.edits,sources);
    }});
  }
  function prepareSemanticEdits(changes: readonly SemanticEdits[], sources: readonly SemanticDoc[]) {
    const seen = new Set<string>();
    return changes.flatMap(group => {
      const source = sources.find(t=>t.id===group.id);
      if (!source || seen.has(group.id)) throw Error(t("A ação retornou um arquivo fora dos editores abertos."));
      seen.add(group.id);
      const tab = verifySemanticSource(source);
      const edits:CodeEdit[] = group.changes.map(e => ({from:e.start,to:e.end,insert:e.text}))
        .filter(e=>source.text.slice(e.from,e.to)!==e.insert).sort((a,b)=>a.from-b.from||a.to-b.to);
      let end = 0;
      for (const edit of edits) {
        if (!Number.isInteger(edit.from)||!Number.isInteger(edit.to)||edit.from<end||edit.to<edit.from||edit.to>source.text.length)
          throw Error(t("A análise retornou alterações conflitantes."));
        end=edit.to;
      }
      if (!edits.length) return [];
      if (edits.length>4000) throw Error(t("A ação faria alterações demais em um único arquivo."));
      const tx = ChangeSet.of(edits, source.text.length);
      const text = tx.apply(Text.of(source.text.split("\n"))).toString();
      return [{tab,tx,edits,text}];
    });
  }
  function applySemanticEdits(changes: readonly SemanticEdits[], sources: readonly SemanticDoc[]) {
    if (saving) throw Error(t("Aguarde até que o salvamento atual termine."));
    for (const original of sources) verifySemanticSource(original);
    const plan = prepareSemanticEdits(changes,sources);
    const updated = new Map(plan.map(item=>[item.tab.uid,item.text]));
    for (const {tab,tx,edits} of plan) {
      manualSaveOnly.current.add(tab.uid);
      const editorHandle = codeEditor(tab.uid);
      if (editorHandle) {
        if (!editorHandle.applyEdits(edits)) throw Error(t("Não foi possível aplicar uma das alterações no editor."));
      } else {
        const key=tab.uid+"|"+tab.name, state=cache.current.get(key);
        if (state?.doc.toString()===tab.text)
          cache.current.set(key,state.update({changes:tx,userEvent:"input"}).state);
        else cache.current.delete(key);
      }
    }
    setTabs(tabs=>tabs.map(tab=>updated.has(tab.uid)?{...tab,text:updated.get(tab.uid)!}:tab));
    setCodeDialog(null);
    if (plan.length) notify(plan.length===1?t("Alterações aplicadas. Salve quando quiser gravar."):t("Alterações aplicadas aos editores. Nenhum arquivo salvo."));
    else notify(t("O documento já está formatado."));
  }
  function reviewSemanticEdits(title: string, changes: readonly SemanticEdits[], sources: readonly SemanticDoc[]) {
    const plan = prepareSemanticEdits(changes,sources);
    if (!plan.length) throw Error(t("A análise não encontrou mudanças a aplicar."));
    const compact = (value:string) => value.length>100 ? value.slice(0,100)+"…" : value;
    setCodeDialog({type:"review",title,files:plan.map(({tab,edits})=>({
      id:tab.uid,name:tab.name,count:edits.length,
      samples:edits.slice(0,3).map(e=>({before:compact(tab.text.slice(e.from,e.to)),after:compact(e.insert)})),
    })),apply:()=>applySemanticEdits(changes,sources)});
  }
  function renameCode(target: EditorActionTarget) {
    const word=wordAt(target.source,target.cursor);
    if (!word) throw Error(t("Coloque o cursor sobre um símbolo para renomear."));
    const sources=semanticSources(target);
    setCodeDialog({type:"rename",title:t("Renomear símbolo"),name:word.text,submit:async(newName)=>{
      const changes=await withCodeAnalysis(()=>semantic.rename(sources,target.uid,codeOffset(target),newName));
      reviewSemanticEdits(t("Revisar renomeação"),changes,sources);
    }});
  }
  async function refactorCode(target: EditorActionTarget) {
    const sources=semanticSources(target);
    const range={start:target.from,end:target.to};
    const choices=await withCodeAnalysis(()=>semantic.refactors(sources,target.uid,range));
    confirmCodeTarget(target);
    if (!choices.length) {
      notify(t("Nenhuma refatoração local disponível para esta seleção."));
      return;
    }
    setCodeDialog({type:"refactors",title:"Refatorar",choices,choose:async(choice)=>{
      const changes=await withCodeAnalysis(()=>semantic.refactor(sources,target.uid,range,choice.refactor,choice.action));
      reviewSemanticEdits(t("Revisar refatoração"),changes,sources);
    }});
  }
  const canFormat = (name:string) => isJson(name)||semantic.supports(name);
  async function formatCode(target: EditorActionTarget) {
    const tab=confirmCodeTarget(target), tabSize=editorScope(tab).tabSize??2;
    if (isJson(tab.name)) {
      const text=formatJson(tab.text,tabSize);
      if(text===tab.text){notify(t("O documento já está formatado."));return;}
      applySemanticEdits([{id:tab.uid,changes:[{start:0,end:tab.text.length,text}]}],
        [{id:tab.uid,name:tab.name,path:virtualPath(tab),text:tab.text}]);
    } else {
      const sources=semanticSources(target,true);
      const changes=await withCodeAnalysis(()=>semantic.format(sources,target.uid,{tabSize,insertSpaces:true}));
      applySemanticEdits(changes,sources);
    }
  }
  function editorCodeMenu(target: EditorActionTarget, extras = true): MenuAction[] {
    const src=semantic.supports(target.name), word=!!wordAt(target.source,target.cursor);
    const allowed=(key:string) => Object.values(prefs.bindings).includes(key)?undefined:key;
    const scope="Análise local dos arquivos JS/TS abertos.";
    return [
      {label:"Recortar",icon:Scissors,group:"Área de transferência",key:"Ctrl+X",disabled:!target.text,run:run(()=>copyCode(target,true))},
      {label:"Copiar",icon:Copy,group:"Área de transferência",key:"Ctrl+C",disabled:!target.text,run:run(()=>copyCode(target))},
      {label:"Colar",icon:Clipboard,group:"Área de transferência",key:"Ctrl+V",run:run(()=>pasteCode(target))},
      ...(src ? [{label:"Ir para…",icon:LocateFixed,group:"Código",disabled:codeBusy,children:[
        {label:"Ir para definição",key:"F12",title:scope,run:run(()=>navigateCode(target,"definition"))},
        {label:"Ir para definição de tipo",title:scope,run:run(()=>navigateCode(target,"typeDefinition"))},
        {label:"Ir para implementações",title:scope,run:run(()=>navigateCode(target,"implementations"))},
        {label:"Buscar referências",key:"Shift+F12",title:scope,run:run(()=>navigateCode(target,"references"))},
        {label:"Hierarquia de chamadas",title:scope,run:run(()=>callHierarchy(target))},
      ]}] : []),
      ...(src ? [{label:"Renomear símbolo…",icon:Pencil,group:"Código",key:"F2",title:scope,disabled:!word||codeBusy,run:run(()=>renameCode(target))}] : []),
      {label:"Alterar todas as ocorrências",icon:Copy,group:"Código",key:allowed("Ctrl+F2"),
        title:"Seleciona ocorrências exatas neste arquivo. Digite para substituí-las.",
        disabled:(!word&&!target.text)||target.text.length>240||/[\r\n]/.test(target.text),run:run(()=>changeOccurrences(target))},
      ...(canFormat(target.name)?[{label:"Formatar documento",icon:Braces,group:"Formatação",key:allowed("Alt+Shift+F"),
        disabled:codeBusy,run:run(()=>formatCode(target))}]:[]),
      ...(src ? [
        {label:"Correção rápida…",icon:Braces,group:"Formatação",title:scope,disabled:codeBusy,run:run(()=>quickFixCode(target))},
        {label:"Refatorar…",icon:Code2,group:"Formatação",title:scope,disabled:codeBusy,run:run(()=>refactorCode(target))},
      ] : []),
      ...(extras ? [
        ...(agentChat.exposed ? [{label:"Anexar ao chat",icon:Paperclip,group:"Outros",
          disabled:!docs.current.find(t=>t.uid===target.uid)?.id || agentChat.running || agentChat.configuring,
          title:"Anexa o arquivo selecionado para envio na conversa atual.",
          run:run(()=>{const tab=confirmCodeTarget(target);if(tab.id){setChatView("open");void agentChat.attachWorkspaceEntries([tab.id]);}})}] : []),
        {label:"Adicionar ao chat local",icon:MessageSquare,group:"Outros",disabled:!docs.current.find(t=>t.uid===target.uid)?.id,
          title:"Adiciona uma referência ao rascunho local, sem enviar nada.",
          run:run(()=>{const tab=confirmCodeTarget(target);if(tab.id)attachDraft({id:tab.id,name:tab.name,kind:"file"});})},
        {label:"Paleta de comandos",icon:Command,group:"Outros",key:prefs.bindings.palette,run:showPalette},
      ]:[]),
    ];
  }
  function toolbarCodeMenu() {
    const target=captureCodeTarget(focused);
    return target?editorCodeMenu(target,false):[];
  }
  function menuFor(entry: Entry, root: Workspace | null): MenuAction[] {
    const isRoot = roots.some(x=>x.id===entry.id),file=entry.kind==="file",dir=entry.kind==="dir";
    const open=()=>openEntry(entry,root,true);
    const action=(group:string,label:string,fn:()=>unknown,opts:Pick<MenuAction,"disabled"|"key"|"danger"|"title">={}):MenuAction=>
      ({group,label,run:run(async()=>{await fn()}),...opts});
    const opening="Abrir", location="Localização", edit="Edição", tools="Ferramentas", change="Modificar";
    const launchExe = file && executableLaunchAvailable()
      ? isExecutableName(entry.name) ? "file" : isVisualStudioProject(entry.name) ? "picker" : undefined
      : undefined;
    return [
      ...(file?[
        action(opening,"Abrir",open),
        action(opening,"Abrir ao lado",()=>openEntryBeside(entry,root)),
        ...(launchExe ? [{
          icon:PlayGlyph, ...action(opening,executableActionLabel(launchExe),
            ()=>launchExistingExecutable(launchExe==="file"?entry.id:null),{
              disabled:terminalBusy||!!playStatus,
              title:playStatus ? "Pare a execução atual antes de iniciar outra."
                : terminalBusy ? "Aguarde a operação atual do terminal." : "Executa um .exe existente, sem compilar.",
            }),
        }] : []),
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
          action("Comparação","Marcar para comparar",()=>{setCompareFrom(entry);notify(t("Selecionado: {name}", {name:entry.name}))}),
          action("Comparação","Comparar",()=>compareEntry(entry),{disabled:!compareFrom||compareFrom.id===entry.id,title:"Comparar com o arquivo marcado"}),
        ]:[]),
        ...(file && agentChat.exposed ? [
          action("Outros","Anexar ao chat",()=>{setChatView("open");return agentChat.attachWorkspaceEntries([entry.id]);},{
            disabled:agentChat.running||agentChat.configuring,
            title:"Anexa este arquivo para envio na conversa atual.",
          }),
        ] : []),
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
    notify(t("Recarregado do disco."));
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
    if (terminalInEditor) {
      setTerminalEditorActive(active=>!active);
      return;
    }
    setLowerOpen(!panelOpen);
  }
  function chooseBottom(tab: ToolViewId) {
    if (tab !== "terminal") setTerminalSolo(false);
    if (tab === "terminal" && terminalInEditor && locateToolView(toolLayout,"terminal")?.region === "panel") {
      setTerminalEditorActive(true);
      return;
    }
    if (terminalInEditor) {
      setTerminalInEditor(false);
      setTerminalEditorActive(false);
    }
    tools.activate(tab, { revealRegion:true });
  }
  revealRunOutput.current = (view, useEditorIfHidden) => {
    if (view === "debug") {
      setTerminalSolo(false);
      tools.activate(view, { revealRegion: true });
      return;
    }
    const location=locateToolView(toolLayout,"terminal");
    // A code Play uses the existing Terminal. A hidden lower default may be
    // shown as the real editor Terminal tab, but never opens the lower panel
    // or persists either placement or visibility as a side effect.
    if (useEditorIfHidden && !terminalInEditor && !panelOpen && location?.region==="panel") {
      setTerminalInEditor(true);
      setTerminalEditorActive(true);
      setDockMaximized(false);
      return;
    }
    chooseBottom("terminal");
  };
  const focusedAction = defaultFileAction(focused ? runCapability(runCaps, focused) : undefined);
  async function runEditorFile(uid: string, actionId?: RunAction, fromTerminal = false) {
    const tab = docs.current.find(item => item.uid === uid);
    if (!ready || saving || terminalBusy || !tab?.id || tab.readonlyMode || tab.hexView || tab.saved !== tab.text) return;
    const capability = runCapability(runCaps, tab);
    const action = actionId ? fileActions(capability).find(value => value.id === actionId) : defaultFileAction(capability);
    if (!action?.available || (action.id==="run" && playStatus)) return;
    // This host resolves the exact mode, revalidates the opaque file and confirms it.
    // A legacy host only receives its original implicit single action, never another mode.
    if (!capability?.actions && action.id !== defaultFileAction(capability)?.id) return;
    const view = await fileRunRef.current?.run(tab.id, notify, capability?.actions ? action.id : undefined);
    if (view) revealRunOutput.current(view, action.id==="run" && !fromTerminal);
  }
  async function runGameProject(target: Tab, choice: GameConfiguration, error: (message: string) => void) {
    const tab = docs.current.find(item => item.uid === target.uid);
    const file = tab?.id;
    if (!ready || !file || file !== target.id || tab.name !== target.name || tab.readonlyMode || tab.hexView
      || !runCapability(runCaps, tab)?.gameBuildAndRunAvailable) {
      error(t("Compilar e executar não está disponível para este projeto."));
      return false;
    }
    if (tab.saved !== tab.text) {
      error(t("Salve o projeto antes de compilar."));
      return false;
    }
    if (playStatus) {
      error(t("Pare a execução atual antes de iniciar outra."));
      return false;
    }
    if (saving || terminalBusy) {
      error(t("Aguarde a operação atual do terminal."));
      return false;
    }
    // Pass the saved project handle and the selected pair only. The host confirms
    // and independently verifies the application/executable before launching.
    const launched = await fileRunRef.current?.runGame(file, choice, error);
    if (launched) revealRunOutput.current("terminal");
    return launched === true;
  }
  function executableLaunchAvailable() {
    return ready && typeof window.pywebview?.api.session_launch_executable === "function";
  }
  async function launchExistingExecutable(fileId: string | null) {
    if (!executableLaunchAvailable() || terminalBusy || playStatus) return;
    // null is the native file picker; never derive an exe or a path from a project.
    if (await fileRunRef.current?.launchExecutable(fileId, notify)) revealRunOutput.current("terminal");
  }
  async function stopPlay() {
    if (!playStatus || playStatus.state!=="running" || stoppingPlay) return;
    const id=playStatus.id;
    setStopRequested(id);
    if (!await fileRunRef.current?.stopPlay(id,notify))
      setStopRequested(current=>current===id ? null : current);
  }
  function projectRunAvailable() {
    const api = window.pywebview?.api;
    return ready && typeof api?.session_project_run_targets === "function" && typeof api.session_project_run === "function";
  }
  function prepareProjectRun(tab: Tab, anchor: HTMLButtonElement, choose=false) {
    const pair=projectOptions.selected;
    if (!tab.id || tab.uid!==activeProject?.uid || !canPlayProject || !pair) return;
    const id = tab.id;
    setProjectRun(current => current ?? { uid:tab.uid, id, name:tab.name, anchor, choose, pair, targets:projectOptions.eligible });
  }
  async function launchProject(intent: ProjectRunIntent, choice: ProjectRunChoice, error: (message: string) => void) {
    const current = docs.current.find(tab=>tab.uid === intent.uid);
    if (!projectRunAvailable() || current?.id !== intent.id || current.name !== intent.name) {
      error(t("A execução deste projeto não está disponível."));
      return false;
    }
    if (terminalBusy || playStatus) {
      error(t(playStatus ? "Pare a execução atual antes de iniciar outra." : "Aguarde a operação atual do terminal."));
      return false;
    }
    const launched = await fileRunRef.current?.launchProject(intent.id, choice, error);
    if (launched) {
      projectOptions.remember(choice);
      revealRunOutput.current("terminal");
    }
    return launched === true;
  }
  async function buildSelectedProject() {
    if (!canBuildProject || !activeProject?.id || !projectOptions.selected) return;
    const tab=docs.current.find(item=>item.uid===activeProject.uid);
    if (tab?.id!==activeProject.id || tab.saved!==tab.text) return;
    if (await fileRunRef.current?.buildProject(tab.id, projectOptions.selected, notify))
      revealRunOutput.current("terminal");
  }
  function dockTerminalBelowEditor() {
    if (!prefs.ready) return;
    const placement = locateToolView(toolLayout,"terminal");
    let next = toolLayout;
    if (placement?.region !== "panel") {
      const target = toolGroups(toolLayout.regions.panel)[0];
      next = moveToolView(toolLayout,"terminal",{region:"panel",group:target?.id,mode:"join"});
      if (locateToolView(next,"terminal")?.region !== "panel") return;
    }
    setTerminalInEditor(false);
    setTerminalEditorActive(false);
    setDockMaximized(false);
    const centerOnly = next.regions.panel?.kind === "split";
    setTerminalSolo(centerOnly);
    if (!prefs.settings.panel || layout.panelPosition !== "bottom" || layout.panelAlignment !== "center" || next !== toolLayout)
      run(() => prefs.update({panel:true,layout:{...layout,panelPosition:"bottom",panelAlignment:"center"},toolLayout:next}))();
    tools.activate("terminal",{sendFocus:true},next);
  }
  function toggleTerminalPlacement() {
    if (terminalInEditor) { dockTerminalBelowEditor(); return; }
    const inEditor = true;
    setTerminalInEditor(inEditor);
    setTerminalEditorActive(inEditor);
    setDockMaximized(false);
  }
  function jumpTo(line: number, column: number) {
    if (!focused) return;
    const uid=focused.uid;
    if (terminalEditorVisible) {
      returnToEditor();
      requestAnimationFrame(()=>codeEditor(uid)?.jumpTo(line,column));
    } else codeEditor(uid)?.jumpTo(line,column);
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
      showNavigation("extensions");
      notify(t("Extensão importada: {name}", {name:p.name}));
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
  function showToolRegion(region: ToolRegion) {
    if (region === "primary") showPrimary(true);
    else if (region === "secondary") {
      if (!prefs.settings.secondarySidebar && prefs.ready)
        run(() => prefs.update({ secondarySidebar: true }))();
    } else {
      if (terminalInEditor) {
        setTerminalInEditor(false);
        setTerminalEditorActive(false);
      }
      if (!panelOpen) setLowerOpen(true);
    }
  }
  function showNavigation(view: Panel) {
    tools.activate(view, { revealRegion:true });
  }
  function changePanel(view: Panel) {
    const at = locateToolView(toolLayout,view);
    if (!at || !toolVisible(view)) { showNavigation(view); return; }
    if (at.region === "primary") showPrimary(false);
    else if (at.region === "secondary") run(() => prefs.update({secondarySidebar:false}))();
    else setLowerOpen(false);
  }
  function search() {
    if (focused && !focused.readonlyMode && !focused.hexView)
      codeEditor(focused.uid)?.find();
  }
  function toggleHex(document = focused) {
    if (!document?.id || document.readonlyMode === "hex") return;
    setTabs(ts => ts.map(tab=>tab.uid===document.uid ? {...tab,hexView:!tab.hexView} : tab));
  }
  function previewMd() {
    if (focused && !viewMode && isMd(focused.name))
      setMarkdownPreview(focused.uid,previewHidden.has(focused.uid));
    else notify(t("Abra um README ou Markdown para visualizar a prévia."));
  }

  function splitGroups(edge:DropEdge,seat=groups.focus):GroupId {
    returnToEditor();
    setComparison(null);
    const groupId="g-"+rid(), splitId="s-"+rid();
    changeGrid(state=>splitGroup(state,seat,edge,groupId,splitId),true);
    return groupId;
  }
  function neighbor(seat:GroupId) {
    const at=groupIds.indexOf(seat);
    return groupIds[at+1] || groupIds[at-1];
  }
  function closeEditorGroup(seat:GroupId, restoreFocus=false) {
    returnToEditor();
    const next=neighbor(seat);
    if(!next)return;
    changeGrid(state=>closeGridGroup(state,seat,next),true);
    if (restoreFocus) requestAnimationFrame(() => {
      const grid=gridNow.current;
      const editor=codeEditor(grid.groups[grid.focus]?.selected || "");
      if (editor) editor.focus();
      else {
        const group=editorWorkspace.current?.querySelector<HTMLElement>(
          '[data-editor-group="'+CSS.escape(grid.focus)+'"]');
        (group?.querySelector<HTMLElement>("[data-editor-group-grip]") || centerStage.current)
          ?.focus({preventScroll:true});
      }
    });
  }
  function editorMoveDestination(seat:GroupId) {return neighbor(seat) || splitGroups("right",seat);}
  function openEntryBeside(entry:Entry,root:Workspace|null) {
    return openEntry(entry,root,false,false,editorMoveDestination(groups.focus));
  }
  function moveGroupTab(uid:string,destination:GroupId) {
    const tab=docs.current.find(item=>item.uid===uid);
    if(tab) activateTab(tab,{record:false,seat:destination});
  }
  function applyEditorDrop(source:EditorDragSource,{target,zone,insert}:EditorDrop) {
    returnToEditor();
    const splitId="s-"+rid(), groupId="g-"+rid();
    changeGrid(state=>{
      if(!state.groups[target])return state;
      if(source.kind==="group") return zone==="center" ? joinGroups(state,source.id,target) :
        moveGroup(state,source.id,target,zone,splitId);
      if(!groupContainingTab(state,source.id))return state;
      if(zone==="center")return moveTab(state,source.id,target,insert?.index);
      const split=splitGroup(state,target,zone,groupId,splitId);
      return split.groups[groupId] ? moveTab(split,source.id,groupId) : state;
    },true);
    setFolderLocation(null);
  }
  function resizeEditorGroups(id:string,sizes:readonly number[]) {
    changeGrid(state=>resizeSplit(state,id,sizes));
  }
  // Preserve every customized shortcut and the existing Ctrl+B sidebar route.
  const solutionBuildKey = Object.values(prefs.bindings).includes("Ctrl+Shift+B") ? undefined : "Ctrl+Shift+B";
  const projectPlayKey = Object.values(prefs.bindings).includes("Ctrl+F5") ? undefined : "Ctrl+F5";
  const solutionBuildCommand: Cmd | undefined = focused?.id && isVisualStudioProject(focused.name) ? {
    label:/\.slnx?$/i.test(focused.name) ? "Compilar solução" : "Compilar projeto ativo",
    key:solutionBuildKey,
    disabled:activeProject ? !canBuildProject : saving || terminalBusy || focused.saved!==focused.text ||
      !fileActions(runCapability(runCaps,focused)).some(action=>action.id==="build" && action.available),
    run:activeProject ? ()=>void buildSelectedProject() : ()=>void runEditorFile(focused.uid,"build"),
  } : undefined;
  const commands: Cmd[] = [
    { label:"Dividir à direita",run:()=>splitGroups("right"),disabled:groupIds.length>=MAX_EDITOR_GROUPS },
    { label:"Dividir abaixo",run:()=>splitGroups("bottom"),disabled:groupIds.length>=MAX_EDITOR_GROUPS },
    { label:"Dividir à esquerda",run:()=>splitGroups("left"),disabled:groupIds.length>=MAX_EDITOR_GROUPS },
    { label:"Dividir acima",run:()=>splitGroups("top"),disabled:groupIds.length>=MAX_EDITOR_GROUPS },
    { label:"Mover aba para outro grupo",run:()=>{if(focused)moveGroupTab(focused.uid,editorMoveDestination(groups.focus));},disabled:!focused },
    { label: "Novo arquivo", key: "Ctrl+N", run: newFile },
    { label: "Abrir arquivo…", key: "Ctrl+O", run: run(openFiles) },
    { label: "Abrir pasta…", key: "Ctrl+Shift+O", run: run(openFolder) },
    {
      label: "Salvar",
      key: "Ctrl+S",
      run: run(async () => {
        await save();
      }),
      disabled: !focused || !!viewMode,
    },
    {
      label: "Salvar como…",
      key: "Ctrl+Shift+S",
      run: run(async () => {
        await save(undefined, true);
      }),
      disabled: !focused || !!viewMode,
    },
    {
      label: "Fechar aba",
      key: "Ctrl+W",
      run: () => focused && requestClose(focused.uid),
      disabled: !focused,
    },
    {
      label: "Localizar no arquivo",
      key: "Ctrl+F",
      run: search,
      disabled: !focused || !!viewMode,
    },
    {
      label: "Prévia Markdown",
      key: "Ctrl+Shift+M",
      run: previewMd,
      disabled: !focused || !!viewMode || !isMd(focused.name),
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
      disabled: !focused || !!viewMode,
    },
    {
      label: focused?.hexView
        ? "Voltar à visualização normal"
        : "Visualizar bytes em hexadecimal",
      run: toggleHex,
      disabled: !focused?.id || focused.readonlyMode === "hex",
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
    Editar: [
      ...toolbarCodeMenu(),
      menuCommand(commands[6], "Edição", Search),
      menuCommand(commands[10], "Inserção", Code2),
    ],
    Visualizar: [
      { label: "Layout", run: () => setPreferenceSection("layout"), group: "Layout", icon: LayoutPanelLeft },
      layoutMenu(prefs, run),
      menuCommand({ ...commands[8], label: "Barra lateral principal", key: prefs.bindings.primarySidebar }, "Layout", PanelLeftOpen),
      { label: fitted.panelPosition === "bottom" ? "Painel inferior" : "Alternar painel", key: prefs.bindings.panel, group: "Layout", icon: PanelBottom,
        run: toggleLower },
      { label: "Minimapa", icon: MapIcon, group: "Layout", checked: prefs.settings.minimap, disabled: !prefs.ready,
        run: run(() => prefs.update({ minimap: !prefs.settings.minimap })) },
      { label: chatOpen ? "Ocultar Chat" : "Abrir Chat", icon: MessageSquare, group: "Layout", checked: chatOpen,
        run: chatOpen ? closeChat : () => setChatView("open") },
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
      { label: "Acoplar abaixo do editor", run: dockTerminalBelowEditor, disabled: !prefs.ready, group: "Layout", icon: PanelBottom },
      { label: "Terminal", run: () => chooseBottom("terminal"), group: "Sessões", icon: SquareTerminal },
      { label: "Console de depuração", run: () => chooseBottom("debug"), group: "Sessões", icon: Code2 },
      { label: "Problemas", run: () => chooseBottom("problems"), group: "Informações", icon: List },
      { label: "Saída", run: () => chooseBottom("output"), group: "Informações", icon: ArrowRight },
      { label: "Portas", run: () => chooseBottom("ports"), group: "Informações", icon: Hash },
    ],
    Extensões: [
      menuCommand(commands[9], "Extensões", Download),
      { label: "Gerenciar extensões", icon: Puzzle, group: "Extensões", run: () => {
        showNavigation("extensions");
      } },
    ],
  };
  function flattenMenu(items: readonly MenuAction[]): Cmd[] {
    return items.flatMap((item): Cmd[] => item.children
      ? flattenMenu(item.children)
      : [{ label: t(item.label), key: item.key, disabled: item.disabled, run: item.run }]);
  }
  const paletteCommands = [...Object.values(menus).flatMap(flattenMenu),
    ...(solutionBuildCommand ? [solutionBuildCommand] : []),
    ...(activeProject ? [{label:"Iniciar sem depurar",key:projectPlayKey,disabled:!canPlayProject,run:()=>{
      if(projectPlayButton.current)prepareProjectRun(activeProject,projectPlayButton.current);
    }}] : [])];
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
    }, () => notify(t("Aguardando a conexão com a janela do Obscure.")));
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
    if (!toastNotice) return;
    const t = window.setTimeout(() => setToastNotice(null), toastNotice.kind && toastNotice.kind !== "info" ? 6500 : 4800);
    return () => window.clearTimeout(t);
  }, [toastNotice]);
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
        return;
      }
    } catch {}
    applyTheme(builtinThemeColors("builtin") ?? baseTheme.current);
    setThemeNames({});
  }, [prefs.ready, prefs.settings.theme, plugins]);
  useEffect(() => {
    if (
      !prefs.settings.autoSave ||
      saving ||
      confirm ||
      mutation ||
      workspaceDialog ||
      codeDialog
    )
      return;
    const pending = tabs.find(
      (t) => t.id && !t.readonlyMode && !t.hexView && t.text !== t.saved && !manualSaveOnly.current.has(t.uid),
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
    codeDialog,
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
      if (element?.closest(".obs-preferences,.obscure-command-dialog,.editor-action-sheet,.chat-dock")) return;
      // A real terminal owns its key stream, including Escape and clipboard
      // chords. Do not take its input just because it was docked outside Panel.
      if (element?.closest(".xterm")) {
        if (matchCommand(e, prefs.bindings)==="panel") {
          e.preventDefault();
          e.stopPropagation();
          toggleLower();
        }
        return;
      }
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
        if (treeMenu || codeMenu) {
          setTreeMenu(null);
          setCodeMenu(null);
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
        setEditorGroupMenu(null);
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
      if (element?.closest(".workbench-bottom,[data-tool-content=terminal],[data-menu-kind=terminal]")) {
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
        !e.shiftKey &&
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
      if (!action && projectPlayKey && canPlayProject && activeProject && projectPlayButton.current
          && !e.isComposing && !e.repeat && e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey && k==="f5")
        action = () => { if(projectPlayButton.current)prepareProjectRun(activeProject,projectPlayButton.current); };
      if (!action && solutionBuildKey && solutionBuildCommand && !solutionBuildCommand.disabled
          && !e.isComposing && !e.repeat && e.ctrlKey && e.shiftKey && !e.altKey && !e.metaKey && k==="b")
        action = solutionBuildCommand.run;
      if (!action && element?.closest(".cm-editor") && !e.isComposing) {
        const group = element.closest<HTMLElement>("[data-editor-group]")?.dataset.editorGroup;
        const code = captureCodeTarget(group ? currentIn(group) : undefined);
        if (code && !e.metaKey) {
          if (e.code === "F10" && e.shiftKey && !e.ctrlKey && !e.altKey) {
            e.preventDefault(); e.stopPropagation();
            const rect = element.closest(".cm-editor")!.getBoundingClientRect();
            openCodeMenu(code, rect.left + 32, rect.top + 38);
            return;
          }
          if (!e.ctrlKey && !e.altKey && k === "f12" && semantic.supports(code.name))
            action = run(() => navigateCode(code, e.shiftKey ? "references" : "definition"));
          else if (!e.ctrlKey && !e.altKey && !e.shiftKey && k === "f2" && semantic.supports(code.name))
            action = run(() => renameCode(code));
          else if (e.ctrlKey && !e.shiftKey && !e.altKey && k === "f2")
            action = run(() => changeOccurrences(code));
          else if (!e.ctrlKey && e.altKey && e.shiftKey && k === "f" && canFormat(code.name))
            action = run(() => formatCode(code));
        }
      }
      if (!action && (e.ctrlKey || e.metaKey) && !e.altKey) {
        if (
          k === "f" &&
          focused &&
          !focused.readonlyMode &&
          !focused.hexView &&
          !element?.closest(".cm-editor")
        )
          action = () => {
            if(focused)codeEditor(focused.uid)?.find();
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
        else if (k === "tab") {
          const group=listedIn(groups.focus);
          if(group.length>1) action=()=>{
            const index=group.findIndex(tab=>tab.uid===selected.current);
            activateTab(group[(index+(e.shiftKey?-1:1)+group.length)%group.length]);
          };
        }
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
  const tabHandlers = useRef({ activateTab, requestClose });
  tabHandlers.current = { activateTab, requestClose };
  const activateFileTab = useCallback((uid: string) => {
    const tab = docs.current.find(item => item.uid === uid);
    if (tab) tabHandlers.current.activateTab(tab);
  }, []);
  const closeFileTab = useCallback((uid: string) => tabHandlers.current.requestClose(uid), []);
  function terminalTab() {
    if(!terminalInEditor) return undefined;
    return <div className={"tab terminal-filetab" + (terminalEditorVisible ? " selected" : "")}>
      <button type="button" role="tab" aria-label={t("Terminal no editor")} title={t("Terminal no editor")}
        aria-selected={terminalEditorVisible} data-tool-drag="terminal"
        {...tools.grip({view:"terminal"},()=>chooseBottom("terminal"))}>
        <SquareTerminal size={14} aria-hidden="true"/><span className="tab-label">{t("Terminal")}</span>
      </button>
      <button type="button" className="tab-x" aria-label={t("Fechar aba Terminal")}
        title={t("Fechar aba sem encerrar a sessão")} onClick={() => { setTerminalInEditor(false); setLowerOpen(false); }}>
        <X size={14} strokeWidth={2.4} aria-hidden="true"/>
      </button>
    </div>;
  }
  function groupDragName(seat:GroupId) {
    return t("Grupo de editores {number}",{number:groupIds.indexOf(seat)+1});
  }
  const splitChoices=[
    ["Dividir à esquerda","left",Columns2],["Dividir à direita","right",Columns2],
    ["Dividir acima","top",Rows2],["Dividir abaixo","bottom",Rows2],
  ] as const;
  const otherGroups=groupIds.filter(seat=>seat!==groups.focus);
  const editorGroupActions:MenuAction[]=editorGroupMenu?[
    {label:"Nova aba",icon:Plus,group:"Arquivos",key:prefs.bindings.newFile,run:()=>addGroupFile(groups.focus)},
    ...splitChoices.map(([label,edge,icon]):MenuAction=>({label,icon,group:"Layout",
      disabled:groupIds.length>=MAX_EDITOR_GROUPS,run:()=>splitGroups(edge,groups.focus)})),
    {label:"Mover aba para…",icon:ArrowLeftRight,group:"Organização",disabled:!focused,
      children:otherGroups.length ? otherGroups.map(seat=>({label:groupDragName(seat),
        run:()=>{if(focused)moveGroupTab(focused.uid,seat);}})) : [{
          label:"Novo grupo à direita",run:()=>{if(focused)moveGroupTab(focused.uid,editorMoveDestination(groups.focus));},
        }]},
    {label:"Mover grupo para…",icon:GripVertical,group:"Organização",disabled:!otherGroups.length,
      children:otherGroups.map(target=>({label:groupDragName(target),
        children:splitChoices.map(([label,edge,icon])=>({label,icon,run:()=>{
          const splitId="s-"+rid();
          changeGrid(state=>moveGroup(state,groups.focus,target,edge,splitId),true);
        }}))}))},
    {label:"Fechar grupo",icon:X,group:"Organização",disabled:!otherGroups.length,
      title:t("As abas são mantidas no grupo vizinho."),run:()=>closeEditorGroup(groups.focus)},
  ]:[];
  function openEditorGroupMenu(anchor:HTMLButtonElement) {
    setMenu(null);setTreeMenu(null);setTreeDialog(undefined);setCodeMenu(null);setPalette(false);
    setEditorGroupMenu(before=>before===anchor?null:anchor);
  }
  const carriedDocument=carried?.kind==="tab" ? documents.get(carried.id) : undefined;
  const carriedEditorLabel=carriedDocument?.name ?? (carried?.kind==="group" ? groupDragName(carried.id) : "");
  const carriedEditorSubtitle=carried?.kind==="group" ? currentIn(carried.id)?.name : undefined;
  const groupDropDirection=drop?.zone==="left"?"Dividir à esquerda":drop?.zone==="right"?"Dividir à direita":
    drop?.zone==="top"?"Dividir acima":"Dividir abaixo";
  const dropDestination=drop ? groupDragName(drop.target) : "";
  const insertionName=drop?.insert?.markerUid ? documents.get(drop.insert.markerUid)?.name : undefined;
  const dropIntent:EditorDragIntent=!drop ? "idle" : drop.insert?.unchanged ? "unchanged" :
    drop.insert && insertionName ? (drop.insert.after ? "after" : "before") : drop.zone;
  const dropCaption=!drop ? t("Solte em uma aba ou grupo") : drop.insert?.unchanged ? t("Sem mudar a ordem") :
    drop.insert && insertionName ? t(drop.insert.after?"Depois de {name}":"Antes de {name}",{name:insertionName}) :
    drop.zone==="center" ? t(carried?.kind==="group"?"Mesclar com {group}":"Mover para {group}",{group:dropDestination}) :
    t(groupDropDirection)+" · "+dropDestination;
  const editorGroupControls=<div className="editor-group-controls" role="group" aria-label={t("Controles dos editores")}>
          <button type="button" className="editor-group-action-menu" data-editor-group-new-file
            aria-label={t("Novo arquivo")} title={t("Novo arquivo")+" · "+groupDragName(groups.focus)+" ("+prefs.bindings.newFile+")"}
            onClick={()=>addGroupFile(gridNow.current.focus)}>
            <Plus size={16} aria-hidden="true"/>
          </button>
          <button type="button" className="editor-group-action-menu" data-editor-group-new
            aria-label={t("Novo grupo de editores")} title={t("Novo grupo de editores")}
            disabled={groupIds.length>=MAX_EDITOR_GROUPS} onClick={()=>splitGroups("right",gridNow.current.focus)}>
            <Columns2 size={15} aria-hidden="true"/>
          </button>
          <button type="button" className="editor-group-action-menu" data-editor-layout
            aria-label={t("Layout")} title={t("Layout")} onClick={()=>setPreferenceSection("layout")}>
            <LayoutPanelLeft size={15} aria-hidden="true"/>
          </button>
          <button type="button" className="editor-group-action-menu" data-editor-group-actions aria-haspopup="menu"
          aria-label={t("Ações do grupo ativo")} aria-expanded={!!editorGroupMenu}
          title={t("Ações do grupo ativo")+" · "+groupDragName(groups.focus)}
          onClick={event=>openEditorGroupMenu(event.currentTarget)}
          onKeyDown={event=>{if(event.key==="ArrowDown"){event.preventDefault();openEditorGroupMenu(event.currentTarget);}}}>
            <MoreHorizontal size={17} aria-hidden="true"/>
          </button>
        </div>;
  const stopCaption=t(stoppingPlay ? "Encerrando execução…" : "Parar execução");
  const stopControl=<button type="button" className="play-stop-button" data-stop-play
    aria-label={stopCaption} aria-disabled={!playStatus||stoppingPlay}
    aria-description={playStatus?.label}
    title={playStatus ? stopCaption+" · "+playStatus.label : stopCaption}
    onClick={()=>void stopPlay()}>
    <Square size={13} fill="currentColor" aria-hidden="true"/>
  </button>;
  function renderEditorCommands() {
    const doc=focused;
    const mode=doc?.hexView ? "hex" : doc?.readonlyMode;
    const capability=doc && !mode ? runCapability(runCaps,doc) : undefined;
    const fileRunner=!!defaultFileAction(capability);
    const vsProject=!!doc?.id && isVisualStudioProject(doc.name);
    const launchExe=doc?.id && executableLaunchAvailable() && isExecutableName(doc.name);
    const exeHint=t(playStatus ? "Pare a execução atual antes de iniciar outra."
      : terminalBusy ? "Aguarde a operação atual do terminal." : "Executa um .exe existente, sem compilar.");
    const canPreview=!!doc && isMd(doc.name) && !mode;
    const previewEnabled=canPreview && !previewHidden.has(doc.uid);
    const saveLabel=groups.focus===primarySeat ? "Salvar arquivo" : "Salvar editor lateral";
    const hexLabel=doc?.hexView ? "Voltar à visualização normal" : "Visualizar bytes em hexadecimal";
    return <div ref={editorCommandBar} className="editor-command-bar" role="toolbar" data-editor-command-bar data-active-editor-actions aria-label={t("Barra de comandos do editor")}>
      {activeProject ? <ProjectToolbar options={projectOptions} busy={projectBusy}
        canPlay={canPlayProject} canBuild={canBuildProject} solution={/\.slnx?$/i.test(activeProject.name)}
        playKey={projectPlayKey} buildKey={solutionBuildKey} playRef={projectPlayButton}
        stopControl={stopControl} playOccupied={!!playStatus}
        play={anchor=>prepareProjectRun(activeProject,anchor)} build={()=>void buildSelectedProject()}>
        {(() => {
          const capability = runCapability(runCaps,activeProject);
          return capability?.supported && <EditorRunControl
            key={activeProject.uid} capability={capability} dirty={activeProject.text!==activeProject.saved}
            busy={projectBusy||saving} playOccupied={!!playStatus} hidePrimary buildKey={solutionBuildKey} buildEnabled={canBuildProject}
            run={action=>action==="build" ? void buildSelectedProject() : void runEditorFile(activeProject.uid,action)}
            chooseExecutable={executableLaunchAvailable() ? ()=>void launchExistingExecutable(null) : undefined}
            chooseStartup={canPlayProject ? anchor=>prepareProjectRun(activeProject,anchor,true) : undefined}
            game={activeProject.id && /\.vcxproj$/i.test(activeProject.name) && capability.gameBuildAndRun
              ? {id:activeProject.id,name:activeProject.name,run:(choice,error)=>runGameProject(activeProject,choice,error)}
              : undefined}/>;
        })()}
      </ProjectToolbar> : <>
        {doc && launchExe && <button type="button" className="editor-launch-exe" data-launch-executable="file"
          aria-label={t(executableActionLabel("file"))} aria-description={exeHint} aria-disabled={terminalBusy||!!playStatus}
          title={terminalBusy||playStatus ? exeHint : t(executableActionLabel("file"))}
          onClick={run(()=>launchExistingExecutable(doc.id))}>
          <PlayGlyph size={14}/>
        </button>}
        {doc && capability && fileRunner && <EditorRunControl key={JSON.stringify([doc.uid,doc.id,doc.name])}
          capability={capability} busy={saving || terminalBusy} dirty={doc.text !== doc.saved}
          playOccupied={!!playStatus} runStop={playStatus ? stopControl : undefined}
          run={action=>void runEditorFile(doc.uid, action)}
          chooseExecutable={vsProject && executableLaunchAvailable() ? ()=>void launchExistingExecutable(null) : undefined}
          buildKey={vsProject ? solutionBuildKey : undefined}
          game={doc.id && /\.vcxproj$/i.test(doc.name) && capability.gameBuildAndRun
            ? {id:doc.id,name:doc.name,run:(choice,error)=>runGameProject(doc,choice,error)} : undefined}/>}
        {!!playStatus && !fileRunner && stopControl}
      </>}
      {doc && <div className="editor-document-commands" role="group" aria-label={t("Arquivo ativo")}>
        {!mode && <button type="button" title={t(saveLabel)+" ("+prefs.bindings.save+")"}
          aria-label={t(saveLabel)} disabled={saving}
          onClick={run(async()=>{await save(doc.uid);})}><Save size={14} aria-hidden="true"/></button>}
        {doc.id && doc.readonlyMode!=="hex" && <button type="button" title={t(hexLabel)}
          aria-label={t(hexLabel)} aria-pressed={!!doc.hexView}
          onClick={()=>{returnToEditor();toggleHex(doc);}}><Hash size={15} aria-hidden="true"/></button>}
        {canPreview && <button type="button" title={t("Prévia Markdown")} aria-label={t("Prévia Markdown")}
          aria-pressed={previewEnabled} onClick={()=>{returnToEditor();setMarkdownPreview(doc.uid,!previewEnabled);}}>
          <PanelRightOpen size={15} aria-hidden="true"/>
        </button>}
      </div>}
      {editorGroupControls}
    </div>;
  }
  function renderEditorGroup(seat:GroupId) {
    const side=seat!==primarySeat, doc=currentIn(seat), index=groupIds.indexOf(seat);
    const split=groupIds.length>1, active=groups.focus===seat;
    const gripTitle=t("Arrastar grupo de editores")+" · "+groupDragName(seat)+(active?" · "+t("Grupo ativo"):"");
    const folder=groups.focus===seat ? folderLocation : null;
    const mode=doc?.hexView ? "hex" : doc?.readonlyMode;
    const showing=!!doc && isMd(doc.name) && !mode && !previewHidden.has(doc.uid);
    const trail=folder ? trailFor(folder.entry,folder.workspace) : doc?.id
      ? trailFor({id:doc.id,name:doc.name,kind:"file",ancestors:doc.ancestors}, doc.workspace || null)
      : trailFor(null,null);
    const closeLabel=t("Fechar grupo de editores {number}",{number:index+1});
    const groupGrip=split && <><button type="button" data-editor-group-grip
      aria-label={t("Arrastar grupo de editores")} aria-description={groupDragName(seat)+(active?" · "+t("Grupo ativo"):"")}
      title={gripTitle} {...dragGroup(seat)}>
      <GripVertical size={10} aria-hidden="true"/>
      <span className="editor-group-number" aria-hidden="true">{index+1}
        <span className="editor-group-state">{active && <Check className="editor-group-check" size={9} strokeWidth={3}/>}</span>
      </span>
    </button>
    <button type="button" data-editor-group-close aria-label={closeLabel}
      title={closeLabel+" · "+t("As abas são mantidas no grupo vizinho.")}
      onClick={()=>closeEditorGroup(seat,true)}>
      <X size={14} aria-hidden="true"/>
    </button></>;
    return <section className={"editor-group " + (side ? "split-side" : "editor-primary")}
      aria-label={side && groupIds.length>2 ? t("Grupo de editores {number}", {number:index+1}) : t(side ? "Editor lateral" : "Grupo principal de editores")}
      data-editor-group={seat} data-active-group={active || undefined}
      aria-current={split && active ? "true" : undefined}
      data-group-drop={drop?.target===seat || undefined}
      data-group-drop-zone={drop?.target===seat ? (drop.insert ? "insert" : drop.zone) : undefined}
      data-group-carrying={carried?.kind==="group" && carried.id===seat || undefined}
      data-tab-insert-empty={drop?.target===seat && !!drop.insert && !drop.insert.markerUid && !drop.insert.unchanged || undefined}
      tabIndex={!doc && split ? -1 : undefined}
      onFocusCapture={()=>changeGrid(state=>focusGroup(state,seat))}>
      {(tabs.length>0 || groupIds.length>1 || terminalInEditor) &&
        <EditorGroupTabStrip tabs={listedIn(seat)} active={doc?.uid || ""}
          label={t(side ? "Abas do grupo lateral" : terminalInEditor ? "Editores abertos" : "Arquivos abertos")}
          activate={activateFileTab} close={closeFileTab} trailing={side ? undefined : terminalTab()}
          tools={groupGrip} drag={dragTab} carrying={carried?.kind==="tab" ? carried.id : undefined}
          insertion={drop?.target===seat && drop.insert?.markerUid && !drop.insert.unchanged
            ? {uid:drop.insert.markerUid,side:drop.insert.after?"after":"before"} : undefined}/>}
      {(doc || folder) && <div className="crumb">
        <Breadcrumb trail={trail} reveal={entry=>revealFolder(entry,folder?.workspace || doc?.workspace || null)}/>
        {doc && !doc.id && !folder && <strong>{doc.name}</strong>}
        <span className="flex-1"/>
        {doc && mode && doc.saved!==doc.text && <small title={t("Os bytes exibidos correspondem à versão salva no disco.")}>{t("Rascunho preservado")}</small>}
      </div>}
      {doc ? <div className={side ? "side-edit-area" : "edit-area"}>
        {mode && doc.id ? <PreviewViewer key={doc.uid+"|"+mode} id={doc.id} name={doc.name}
          mode={mode} showHex={()=>toggleHex(doc)}/> : <>
          <Editor key={doc.uid+"|"+renderEpoch} ref={value=>{if(value)codeEditors.current.set(doc.uid,value);else codeEditors.current.delete(doc.uid);}} tab={doc}
            focusOnMount={groups.focus===seat} onCodeContextMenu={event=>showCodeContext(event,doc)}
            settings={editorScope(doc)} cache={cache.current}
            onCursor={(line,col)=>setCursors(old=>old[doc.uid]?.[0]===line && old[doc.uid]?.[1]===col ? old : {...old,[doc.uid]:[line,col]})}
            onEdit={editGroupDocument}/>
          {showing && <Preview key={doc.uid} text={doc.text} close={()=>setMarkdownPreview(doc.uid,false)}/>}
        </>}
      </div> : groupIds.length>1 ? <div className="editor-group-empty" onPointerDown={event=>{
        if (event.button !== 0) return;
        event.currentTarget.closest<HTMLElement>(".editor-group")?.focus({preventScroll:true});
      }}><span>{t("Grupo vazio")}</span></div> : (
        <Welcome
          folder={run(openFolder)}
          file={run(openFiles)}
          newFile={newFile}
          commands={showPalette}
          recents={recents}
          openRecent={(id) => void openRecent(id).catch(message)}
          showRecent={run(listRecent)}
        />
      )}
      {drop?.target===seat && !drop.insert && <div className="editor-dock-cue" key={drop.zone}
        data-editor-dock-cue={drop.zone} aria-hidden="true">
        <span>{drop.zone==="center" ? <ArrowLeftRight size={14}/> : drop.zone==="top" || drop.zone==="bottom"
          ? <Rows2 size={14}/> : <Columns2 size={14}/>}
          {t(drop.zone==="center" ? (carried?.kind==="group" ? "Mesclar grupos" : "Mover aba") : groupDropDirection)}</span>
      </div>}
    </section>;
  }
  function closeSidebarButton(region: "primary" | "secondary") {
    const title = t(region === "primary" ? "Fechar barra lateral principal" : "Fechar barra lateral secundária");
    return <button type="button" className="wb-icon-button sidebar-close" aria-label={title} title={title}
      onClick={() => {
        centerStage.current?.focus({preventScroll:true});
        if (region === "primary") showPrimary(false);
        else run(() => prefs.update({secondarySidebar:false}))();
      }}><X size={14} aria-hidden="true"/></button>;
  }
  const confirmTab = tabs.find((t) => t.uid === confirm),
    snippets = plugins.flatMap((p) =>
      p.snippets.map((s) => ({ ...s, plugin: p.name })),
    );
  return (
    <I18nProvider locale={prefs.settings.locale}>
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
        <nav className="menus" aria-label={t("Menu principal")}>
          <LayoutGroup id="obs-topbar-menus">
            {Object.keys(menus).map((name) => (
              <div className="menu-slot" key={name}>
                <button
                  className={menu?.name === name ? "menu-on" : ""}
                  aria-haspopup="menu"
                  aria-expanded={menu?.name === name}
                  onClick={(e) => {
                    setTreeMenu(null);
                    setTreeDialog(undefined);
                    setCodeMenu(null);
                    setMenu(menu?.name === name ? null : { name, anchor: e.currentTarget });
                  }}
                  onKeyDown={(e) => {
                    if (e.key !== "ArrowDown") return;
                    e.preventDefault();
                    setTreeMenu(null);
                    setTreeDialog(undefined);
                    setCodeMenu(null);
                    setMenu({ name, anchor: e.currentTarget });
                  }}
                >
                  {menu?.name === name && (
                    <m.span
                      layoutId="obs-topbar-menu-pill"
                      className="obs-topbar-menu-pill"
                      aria-hidden="true"
                      transition={reducedMotion ? { duration: 0 } : { type: "spring", stiffness: 460, damping: 24, mass: 0.68 }}
                    />
                  )}
                  <span className="menu-slot-label">{t(name)}</span>
                </button>
              </div>
            ))}
          </LayoutGroup>
        </nav>
        <div className="history-nav" aria-label={t("Histórico de navegação")}>
          <button
            title={t("Voltar (Alt+←)")}
            aria-label={t("Voltar na navegação")}
            disabled={!history.canBack}
            onClick={() => navigate(-1)}
          >
            <ArrowLeft size={15} />
          </button>
          <button
            title={t("Avançar (Alt+→)")}
            aria-label={t("Avançar na navegação")}
            disabled={!history.canForward}
            onClick={() => navigate(1)}
          >
            <ArrowRight size={15} />
          </button>
        </div>
        <PaletteTrigger
          shortcut={prefs.bindings.palette}
          expanded={palette}
          open={showPalette}
          workspaceName={workspace?.name || project.name || undefined}
          busy={terminalBusy || !!playStatus || agentChat.running}
        />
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
        <button ref={chatToggle} type="button" className="chat-dock-toggle"
          aria-label={t(chatOpen ? "Ocultar Chat" : "Abrir Chat")} aria-expanded={chatOpen}
          aria-controls="obscure-chat-dock" title={t(chatOpen ? "Ocultar Chat" : "Abrir Chat")}
          onClick={() => chatOpen ? closeChat() : setChatView("open")}>
          <MessageSquare size={14} aria-hidden="true" />
          <span>{t("Chat")}</span>
          {agentChat.running && <i className="chat-dock-live-dot" aria-hidden="true" />}
        </button>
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
      <div className="body" ref={shellBody}
        data-primary-side={layout.primarySide} data-activity-position={layout.activityPosition}
        data-panel-span={widePanel ? layout.panelAlignment : undefined}
        data-wide-position={widePanel ? fitted.panelPosition : undefined}>
        <nav className="rail" ref={activityRail} aria-label={t("Atividades")} hidden={layout.activityPosition === "hidden"}>
          <LayoutGroup id="obs-activity-rail">
            <button
              aria-label={t("Explorador")}
              title={t("Explorador")}
              className={toolVisible("explorer") ? "active" : ""}
              onClick={() => changePanel("explorer")}
            >
              {toolVisible("explorer") && (
                <m.span
                  layoutId="obs-rail-pill"
                  className="obs-rail-pill"
                  aria-hidden="true"
                  transition={reducedMotion ? { duration: 0 } : { type: "spring", stiffness: 440, damping: 24, mass: 0.68 }}
                />
              )}
              <Files size={18} strokeWidth={1.65} aria-hidden="true" />
            </button>
            <button
              aria-label={t("Buscar no arquivo")}
              title={t("Buscar no arquivo (Ctrl+F)")}
              disabled={!focused || !!viewMode}
              onClick={search}
            >
              <Search size={18} strokeWidth={1.65} aria-hidden="true" />
            </button>
            <button
              aria-label={t("Extensões")}
              title={t("Extensões")}
              className={toolVisible("extensions") ? "active" : ""}
              onClick={() => changePanel("extensions")}
            >
              {toolVisible("extensions") && (
                <m.span
                  layoutId="obs-rail-pill"
                  className="obs-rail-pill"
                  aria-hidden="true"
                  transition={reducedMotion ? { duration: 0 } : { type: "spring", stiffness: 440, damping: 24, mass: 0.68 }}
                />
              )}
              <Puzzle size={18} strokeWidth={1.65} aria-hidden="true" />
            </button>
          </LayoutGroup>
          <div className="rail-spacer" />
          <span className="rail-sep" aria-hidden="true" />
          <button
            aria-label={t("Alternar barra lateral")}
            title={t("Alternar barra lateral")}
            onClick={() => showPrimary(!sidebar)}
          >
            {sidebar ? <PanelLeftClose size={18} strokeWidth={1.65} aria-hidden="true" /> : <PanelLeftOpen size={18} strokeWidth={1.65} aria-hidden="true" />}
          </button>
          <button type="button" className="rail-settings" aria-label={t("Configurações")}
            title={t("Configurações ({shortcut})", {shortcut:prefs.bindings.settings})}
            onClick={() => setPreferenceSection("settings")}>
            <Settings size={16} aria-hidden="true" />
          </button>
        </nav>
        {sidebar && (
          <aside className="side primary-side" style={{ width: fitted.primarySize.value }} aria-label={t("Barra lateral principal")}>
            <ToolTree tools={tools} region="primary" node={primaryTools} hideRootTabs={compactNavigation}
              end={compactNavigation ? undefined : closeSidebarButton("primary")}/>
          </aside>
        )}
        {sidebar && (
          <LayoutDivider className="explorer-divider primary-divider"
            direction="vertical" sign={layout.primarySide === "left" ? 1 : -1}
            label={t("Largura da barra lateral")} title={t("Arraste para redimensionar a barra lateral")}
            {...resizeLayout("primaryWidth", fitted.primarySize)} />
        )}
        <div className="workbench-center" style={chatOpen ? {
          gridTemplateColumns:`minmax(0, 1fr) ${fitted.chatGap}px ${fitted.chatSize.value}px`,
        } : undefined}>
        <section className="stage" ref={centerStage} aria-label={t("Coluna central")} tabIndex={-1}
          data-terminal-full={terminalExpanded || undefined}
          data-terminal-editor={terminalEditorVisible || undefined}
          data-panel-position={fitted.panelPosition}
          data-panel-visible={(panelOpen && !terminalInEditor && !widePanel) || undefined}>
          {renderEditorCommands()}
          <div className="editor-workspace" ref={editorWorkspace}>
          {(comparison || terminalExpanded) && (tabs.length > 0 || terminalInEditor) && (
            <EditorGroupTabStrip tabs={orderedTabs} active={terminalEditorVisible ? "" : focused?.uid || ""}
              label={terminalInEditor ? t("Editores abertos") : t("Arquivos abertos")}
              activate={activateFileTab} close={closeFileTab} trailing={terminalTab()}/>
          )}
          {comparison ? (
            <ComparePanel diff={comparison} close={() => setComparison(null)} />
          ) : (
            <div className="editor-split editor-group-layout" data-split={groups.root.kind==="split" ? groups.root.axis : undefined}>
              <EditorGrid node={groups.root} renderGroup={renderEditorGroup} resize={resizeEditorGroups} persist={()=>persistEditorGrid()}/>
            </div>
          )}
          <div className="terminal-slot" data-terminal-slot="editor" ref={terminalSlots.editor} hidden={!terminalEditorVisible} />
          {(!terminalExpanded || terminalInEditor) &&
            <TerminalBelowTarget tools={tools} inset={codeVisible ? liveBottomLane : futureBelowLane}/>}
          </div>
          <div className="terminal-slot" data-terminal-slot="dock" ref={terminalSlots.dock}
            style={{marginInlineEnd:dockInset || undefined}} hidden={terminalInEditor || !panelOpen || widePanel} />
          <TerminalDock dock={widePanel ? terminalSlots.wide : terminalSlots.dock} editor={terminalSlots.editor} inEditor={terminalInEditor}>
            <BottomPanel
              position={fitted.panelPosition}
              resize={resizeLayout(fitted.panelPosition === "left" || fitted.panelPosition === "right" ? "panelWidth" : "panelHeight", fitted.panelSize)}
              drag={panelDrag}
              tools={tools}
              terminalSolo={terminalSolo}
              onShowPanelGroups={() => setTerminalSolo(false)}
              onDockBelowEditor={dockTerminalBelowEditor}
              sideToolVisible={toolVisible("terminal") || toolVisible("debug") || toolVisible("output") || toolVisible("ports")}
              fileRunRef={fileRunRef}
              onSessionBusy={setTerminalBusy}
              onPlayStatus={setPlayStatus}
              onTaskFinished={(event) => deliverCompletionNotification({
                title: "Obscure",
                body: event.kind === "error"
                  ? `Task failed: ${event.label} (code ${event.exitCode ?? 1})`
                  : `Task finished: ${event.label}`,
                kind: event.kind,
              })}
              onTab={chooseBottom}
              open={terminalInEditor ? terminalEditorVisible : panelOpen}
              onToggle={terminalInEditor ? returnToEditor : () => setLowerOpen(false)}
              maximized={terminalExpanded}
              onToggleMaximized={terminalInEditor || !panelCanMaximize ? undefined : () => setDockMaximized(value => !value)}
              dockedInEditor={terminalInEditor}
              onOpenInEditor={locateToolView(toolLayout,"terminal")?.region === "panel" ? toggleTerminalPlacement : undefined}
              launchRequest={launchRequest}
              defaultProfile={prefs.settings.terminalDefaultProfile}
              onSetDefaultProfile={(profile: string) => {
                if (isTerminalProfile(profile)) run(() => prefs.update({ terminalDefaultProfile: profile }))();
              }}
              onOpenTerminalSettings={() => setPreferenceSection("terminal")}
              onOpenNewWindow={window.pywebview?.api.new_terminal_window
                ? (profile: string, folderId: string | null) => run(async () => { await result(bridge().new_terminal_window!(profile, folderId)); })()
                : undefined}
              onRunActiveFile={activeProject ? (canBuildProject ? ()=>void buildSelectedProject() : undefined) :
                focused && !saving && !focused.hexView && !focused.readonlyMode && focused.saved===focused.text
                && focusedAction?.available && !(focusedAction.id==="run" && playStatus) ? ()=>void runEditorFile(focused.uid,undefined,true) : undefined}
              activeFileAction={focusedAction?.id}
              getSelectedText={() => focused && !focused.hexView && !focused.readonlyMode
                ? codeEditor(focused.uid)?.selectedText() || ""
                : ""}
              workingFolders={roots}
              folderId={focused?.workspace?.id ?? workspace?.id}
              ready={ready}
              diagnostics={analyzed.diagnostics}
              diagnosticsBusy={analyzed.busy}
              fileLabel={focused?.name}
              fileId={focused?.id ?? undefined}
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
          <PanelDockDrop drag={panelDrag} />
          {terminalExpanded && !terminalInEditor && <TerminalBelowTarget tools={tools} inset={futureBelowLane}/>}
        </section>
        {chatOpen && <LayoutDivider className="explorer-divider chat-dock-divider"
          direction="vertical" sign={-1}
          label={t("Largura do Chat")} title={t("Arraste para redimensionar o Chat")}
          {...resizeChat}/>}
        <aside id="obscure-chat-dock" className="chat-dock" aria-labelledby="obscure-chat-title" hidden={!chatOpen}>
          <header className="chat-dock-header">
            <MessageSquare size={16} aria-hidden="true" />
            <h2 id="obscure-chat-title" ref={chatHeading} tabIndex={-1}>{t("Chat")}</h2>
            <button type="button" aria-label={t("Configurar conexões")} title={t("Configurar conexões")}
              onClick={() => setPreferenceSection("chat")}>
              <Settings2 size={15} aria-hidden="true" />
            </button>
            <button type="button" aria-label={t("Fechar Chat")} title={t("Fechar Chat")} onClick={closeChat}>
              <X size={16} aria-hidden="true" />
            </button>
          </header>
          <div className="chat-dock-body">
            {chatView !== "initial" && <AgentChatPane chat={agentChat} references={chatDraft} openSettings={()=>setPreferenceSection("chat")}
              externalDropActive={explorerDrop.chatTarget}
              hasDirty={()=>docs.current.some(d=>d.workspace?.id===agentWorkspaceRoot?.id && d.saved!==d.text)}
              openCompareFile={(change)=>setComparison({
                aName:`${change.path} · ${t("Antes")}`,
                bName:`${change.path} · ${t("Depois")}`,
                a:change.before ?? "",
                b:change.after ?? "",
              })}
              openWorkspaceFile={entry=>void openWorkspaceChanged(entry).catch(message)}
              removeReference={id=>setChatDraft(rows=>rows.filter(row=>row.id!==id))}/>}
          </div>
        </aside>
        </div>
        <div className="terminal-slot wide-panel-slot" data-terminal-slot="wide"
          ref={terminalSlots.wide} hidden={!widePanel}/>
        {belowPreview && <TerminalBelowPreview tools={tools} rect={belowPreview}/>}
        {regionPreview && <div className="terminal-below-preview" data-panel-dock-footprint=""
          style={regionPreview} aria-hidden="true"/>}
        {prefs.settings.secondarySidebar && (
          <aside className="side secondary-side" style={{ width: fitted.secondarySize.value }}
            aria-label={t("Barra lateral secundária")}>
            <ToolTree tools={tools} region="secondary" node={toolLayout.regions.secondary} end={closeSidebarButton("secondary")}/>
          </aside>
        )}
        {prefs.settings.secondarySidebar && (
          <LayoutDivider className="explorer-divider secondary-divider"
            direction="vertical" sign={layout.primarySide === "left" ? -1 : 1}
            label={t("Largura da barra lateral secundária")} title={t("Arraste para redimensionar a barra lateral")}
            {...resizeLayout("secondaryWidth", fitted.secondarySize)} />
        )}
      </div>
      <ExplorerMoveFeedback store={explorerDrop.feedback} />
      <ToolSurface view="explorer" tools={tools}>
        <div className="tool-navigation-content"
          onDragOverCapture={explorerDrop.preventExternalFiles} onDropCapture={explorerDrop.preventExternalFiles}>
          <div className="side-title" data-sidebar-compact={compactNavigation || undefined}>
            <ToolTitleGrip view="explorer" tools={tools}>{t("EXPLORADOR")}</ToolTitleGrip>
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
                    setCodeMenu(null);
                    setTreeDialog(treeDialog === anchor ? undefined : anchor);
                  }}
                  sectionsOpen={!!treeDialog}
                  canCreate={roots.length > 0}
                />
            {compactNavigation && closeSidebarButton("primary")}
          </div>
              <div className="explorer-content">
                {explorerOrder.visibleSections.map((section) => {
                  const order = {attrs: explorerOrder.attrs("section", section),
                                 grip: explorerOrder.grip("section", section, sections[section])};
                  switch (section) {
                    case "editors": return (
                  <ExplorerSectionBox
                    key={section}
                    order={order}
                    section="editors"
                    open={!collapsedSections.has("editors")}
                    toggle={() => toggleSection("editors")}
                    extra={
                      <button
                        title={t("Novo arquivo de texto")}
                        aria-label={t("Novo arquivo")}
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
                    );
                    case "folders": return (
                  <ExplorerSectionBox
                    key={section}
                    order={order}
                    section="folders"
                    open={!collapsedSections.has("folders")}
                    toggle={() => toggleSection("folders")}
                    extra={
                      <button
                        title={t("Adicionar pasta ao workspace")}
                        aria-label={t("Adicionar pasta ao espaço de trabalho")}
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
                    {explorerOrder.rootsPending && roots.length > 1 ? (
                      <p className="explorer-hint" role="status">{t("Carregando ordem das pastas…")}</p>
                    ) : roots.length ? (
                      <div className="workspace-roots">
                        {explorerOrder.roots.map((root) => {
                          const folder = asDirectory(root),
                            open = !collapsedRoots.has(root.id);
                          return (
                            <div className="workspace-root-row" key={root.id}>
                              <div className="explorer-root-header" {...explorerOrder.attrs("root", root.id)}>
                              <button
                                className="tree-item"
                                aria-expanded={open}
                                {...explorerDrop.destinationProps(folder, root)}
                                title={t("{name} · Pasta do workspace", {name:root.name})}
                                onFocus={() => {
                                  setMovedSelection(null);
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
                                {explorerDrop.targetId === root.id && <ExplorerMoveTargetBadge />}
                              </button>
                              {explorerOrder.grip("root", root.id, root.name)}
                              </div>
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
                                    root={root}
                                    drag={explorerDrop}
                                    active={
                                      movedSelection ||
                                      folderLocation?.entry.id ||
                                      focused?.id ||
                                      null
                                    }
                                    open={(entry) =>
                                      void openEntry(entry, root, true).catch(
                                        message,
                                      )
                                    }
                                    select={(entry) => {
                                      setMovedSelection((selectedId) => selectedId === entry.id ? selectedId : null);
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
                        <span className="side-empty-badge" aria-hidden="true"><Folder size={20} /></span>
                        <strong>{t("Nenhuma pasta aberta")}</strong>
                        <p>{t("Use o explorador para adicionar pastas de trabalho.")} </p>
                        <button onClick={run(openFolder)}>{t("Abrir pasta")} <ChevronRight size={13} />
                        </button>
                      </div>
                    )}
                  </ExplorerSectionBox>
                    );
                    case "outline": return (
                  <ExplorerSectionBox
                    key={section}
                    order={order}
                    section="outline"
                    open={!collapsedSections.has("outline")}
                    toggle={() => toggleSection("outline")}
                  >
                    <div className="explorer-results">
                      {focused ? (
                        outlineFor(focused.name, focused.text).map((item) => (
                          <button
                            key={item.line}
                            title={t("Ir à linha {line}", {line:item.line})}
                            onClick={() => jumpTo(item.line, 1)}
                          >
                            <Code2 size={13} />
                            <span>{item.label}</span>
                          </button>
                        ))
                      ) : (
                        <p className="explorer-hint">{t("Abra um editor.")}</p>
                      )}
                    </div>
                  </ExplorerSectionBox>
                    );
                    case "timeline": return (
                  <ExplorerSectionBox
                    key={section}
                    order={order}
                    section="timeline"
                    open={!collapsedSections.has("timeline")}
                    toggle={() => toggleSection("timeline")}
                    extra={
                      focused?.id && (
                        <button
                          title={t("Ver histórico do arquivo ativo")}
                          aria-label={t("Ver histórico do arquivo ativo")}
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
                    );
                    case "npm": return (
                  <ExplorerSectionBox
                    key={section}
                    order={order}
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
                            title={t("Copiar comando: {command}", {command:item.command})}
                            onClick={run(async () => {
                              await copyWorkbenchText(item.command);
                              notify(t("Comando copiado; não executado."));
                            })}
                          >
                            <span>{item.name}</span>
                            <small>{item.command}</small>
                          </button>
                        ))
                      ) : (
                        <p className="explorer-hint">{t("Nenhum script NPM na pasta ativa.")} </p>
                      )}
                    </div>
                  </ExplorerSectionBox>
                    );
                  }
                })}
              </div>
        </div>
      </ToolSurface>
      <ToolSurface view="extensions" tools={tools}>
        <div className="side-title">
          <ToolTitleGrip view="extensions" tools={tools}>{t("EXTENSÕES")}</ToolTitleGrip>
          {compactNavigation ? closeSidebarButton("primary") : <Puzzle size={13}/>}
        </div>
              <div className="extensions">
                <div className="extensions-banner">
                  <p>{t("Temas e snippets locais.")}</p>
                  <button className="primary sm" onClick={run(importPlugin)}>
                    <Download size={14} aria-hidden="true" /> {t("Importar pacote")}</button>
                </div>
                {plugins.length === 0 ? (
                  <div className="extensions-empty">
                    <span className="extensions-empty-badge" aria-hidden="true"><Puzzle size={19} /></span>
                    <p className="muted">{t("Nenhuma extensão instalada.")}</p>
                  </div>
                ) : (
                  plugins.map((p) => (
                    <div className="plugin plugin-card" key={p.id}>
                      <div className="plugin-card-head">
                        <span className="plugin-card-icon" aria-hidden="true"><Boxes size={15} /></span>
                        <div className="plugin-card-title">
                          <strong><bdi>{p.name}</bdi></strong>
                          <small className="tabular-nums">
                            {p.snippets.length} {t("snippets ·")}{" "}
                            {Object.keys(p.themes).length} {t("temas")}
                          </small>
                        </div>
                      </div>
                      {Object.keys(p.themes).length > 0 && (
                        <select
                          aria-label={t("Selecionar tema de {name}", {name:p.name})}
                          value={themeNames[p.id] || ""}
                          onChange={(e) => theme(p.id, e.target.value)}
                        >
                          <option value="">{t("Escolher tema…")}</option>
                          {Object.keys(p.themes).map((n) => (
                            <option key={n}>{n}</option>
                          ))}
                        </select>
                      )}
                      <div className="plugin-card-actions">
                        <button
                          onClick={run(async () => {
                            if (await result(bridge().export_plugin(p.id)))
                              notify(t("Extensão exportada."));
                          })}
                        >
                          <Upload size={13} aria-hidden="true" /> {t("Exportar")}
                        </button>
                      </div>
                    </div>
                  ))
                )}
                <button className="secondary sm extensions-reset" onClick={resetTheme}>
                  <RotateCcw size={13} aria-hidden="true" /> {t("Restaurar tema padrão")}
                </button>
              </div>
      </ToolSurface>
      <ToolSurface view="outline" tools={tools}>
            <ExplorerSectionBox
              section="outline"
              open={!outlineCollapsed}
              toggle={() => setOutlineCollapsed(value => !value)}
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
                <p className="explorer-hint">{t("Abra um editor.")}</p>
              )}
            </ExplorerSectionBox>
      </ToolSurface>
      <ToolSurface view="timeline" tools={tools}>
            <ExplorerSectionBox
              section="timeline"
              open={!timelineCollapsed}
              toggle={() => setTimelineCollapsed(value => !value)}
            >
              <TimelineList events={events} />
            </ExplorerSectionBox>
      </ToolSurface>
      <HiddenToolTargets tools={tools} hidden={[
        ...(!sidebar ? ["primary" as const] : []),
        ...(!prefs.settings.secondarySidebar ? ["secondary" as const] : []),
        ...(!panelOpen || terminalInEditor ? ["panel" as const] : []),
      ]}/>
      <ToolDestinationMenu tools={tools}/>
      <EditorDragCue trace={trace} label={carriedEditorLabel} detail={dropCaption} subtitle={carriedEditorSubtitle}
        icon={carriedDocument ? <FileGlyph name={carriedDocument.name} size={16}/> : <Columns2 size={16}/>}
        dirty={!!carriedDocument && carriedDocument.text!==carriedDocument.saved} intent={dropIntent}/>
      <ToolDragPreview tools={tools}/>
      {validProjectRun && projectRun && <ProjectRunFlow intent={projectRun} busy={terminalBusy}
        launch={(choice,error)=>launchProject(projectRun,choice,error)} notify={notify}
        close={(restoreFocus)=>{
          setProjectRun(current=>current===projectRun?null:current);
          if (restoreFocus) requestAnimationFrame(()=>projectRun.anchor.focus({preventScroll:true}));
        }}/>}
      <footer className="statusbar" hidden={!layout.statusBarVisible}>
        <span className="status-logo">
          <SquareTerminal size={13} />
        </span>
        <span className="status-ready">
          <i /> {ready ? t("Local") : t("Conectando")}
        </span>
        <button
          aria-label={t(fitted.panelPosition === "bottom" ? "Alternar painel inferior" : "Alternar painel")}
          aria-pressed={terminalInEditor ? terminalEditorVisible : panelOpen}
          title={t("Painel ({shortcut})", {shortcut:prefs.bindings.panel})}
          onClick={toggleLower}
        >
          <PanelBottom size={13} />
        </button>
        <button className="status-settings"
          aria-label={t("Configurações")}
          title={t("Configurações ({shortcut})", {shortcut:prefs.bindings.settings})}
          onClick={() => setPreferenceSection("settings")}
        >
          <Settings size={15} aria-hidden="true" />
        </button>
        <div className="flex-1" />
        {!!viewMode && (
          <span className="status-chip">{t("Somente leitura ·")} {viewMode === "hex" ? t("Hexadecimal") : "PNG"}
          </span>
        )}
        {focused && !viewMode && (
          <div className="status-telemetry" role="group" aria-label={t("Informações do editor")}>
            <span className="status-chip tabular-nums">{t("Ln {line}, Col {column}", {line:cursor[0],column:cursor[1]})}</span>
            {focused.encoding && <span className="status-chip">{focused.encoding.toUpperCase()}</span>}
            {focused.newline && (
              <span className="status-chip">
                {focused.newline
                  .replace("\r\n", "CRLF")
                  .replace("\n", "LF")
                  .replace("\r", "CR")}
              </span>
            )}
            <span className="status-chip status-lang">{t(focused.language || lang(focused.name))}</span>
          </div>
        )}
        <button className="status-commands" aria-label={t("Comandos")} title={t("Comandos")} onClick={showPalette}>
          <Command size={12} aria-hidden="true" />
        </button>
      </footer>
      {menu && (
        <ContextMenu key={menu.name} title={t(menu.name)} translateLabels={t} kind="top"
          position={{ anchor: menu.anchor }} actions={menus[menu.name]}
          dismiss={() => setMenu(null)} />
      )}
      {editorGroupMenu && <ContextMenu title={t("Ações do grupo ativo")+" · "+groupDragName(groups.focus)}
        translateLabels={t} kind="editor-group" position={{anchor:editorGroupMenu}} actions={editorGroupActions}
        dismiss={()=>setEditorGroupMenu(null)}/>}
      {treeMenu && (
        <ContextMenu key={treeMenu.entry.id + ":" + treeMenu.x + ":" + treeMenu.y}
          title={t("Ações de {name}", {name: treeMenu.entry.name})} translateLabels={t} kind="tree"
          position={treeMenu} actions={menuFor(treeMenu.entry, treeMenuRoot)}
          dismiss={() => setTreeMenu(null)} />
      )}
      {treeDialog && (
        <ContextMenu title={t("Painéis do explorador")} translateLabels={t} kind="overflow"
          position={{ anchor: treeDialog }}
          actions={(Object.keys(sections) as ExplorerSection[]).map((section) => ({
            label: sections[section],
            checked: sectionSet.has(section),
            run: () => requestSection(section),
          }))}
          dismiss={() => setTreeDialog(undefined)} />
      )}
      {codeMenu && (
        <ContextMenu title={t("Ações do editor")} translateLabels={t} kind="editor" position={codeMenu}
          actions={editorCodeMenu(codeMenu.target)} dismiss={() => setCodeMenu(null)} />
      )}
      {codeDialog && (
        <EditorActionDialog key={codeDialog.type} model={codeDialog} close={() => setCodeDialog(null)} />
      )}
      <WindowResize enabled={ready && !maximized && typeof window.pywebview?.api?.begin_window_resize === "function"}
        begin={() => { void result(bridge().begin_window_resize!()).catch(message); }} />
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
          title={t("Prévia PNG · {name}", {name:gallery.folder.name})}
          close={() => setGallery(null)}
        >
          <p>{t("Selecione uma imagem PNG desta pasta. A prévia só lê a imagem escolhida.")} </p>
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
            <p>{t("Nenhum PNG nesta pasta.")}</p>
          )}
          {gallery.limited && (
            <p>{t("Lista limitada a até 60 arquivos PNG e 12 páginas da pasta selecionada.")} </p>
          )}
        </WorkspaceDialog>
      )}
      {config && (
        <JsonSettingsDialog
          title={
            config.entry
              ? t("Configurações de {name}", {name: config.entry.name})
              : t("Configuração do espaço de trabalho")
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
          title={t("Reverter arquivo")}
          close={() => setWorkspaceDialog(null)}
        >
          <p>{t("Recarregar {name} do disco? Alterações não salvas neste arquivo serão descartadas.", {name:focused?.name ?? ""})} </p>
          <div className="dialog-actions">
            <button onClick={() => setWorkspaceDialog(null)}>{t("Cancelar")}</button>
            <button className="primary" onClick={run(revert)}>{t("Reverter")} </button>
          </div>
        </WorkspaceDialog>
      )}
      {preferenceSection && (
        <PreferencesPanel
          prefs={prefs}
          section={preferenceSection}
          chatConnections={<AgentChatConnections chat={agentChat}/>}
          onClose={() => setPreferenceSection(null)}
          onOpenSnippets={() => {
            setPreferenceSection(null);
            if (focused) setSnippetDialog(true);
            else notify(t("Abra um arquivo de texto primeiro."));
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
      <AnimatePresence mode="popLayout" initial={false}>
        {toastNotice && (
          <m.div
            key={toastNotice.text + "|" + (toastNotice.kind ?? "info")}
            role="status"
            className="toast"
            data-toast-kind={toastNotice.kind ?? "info"}
            initial={reducedMotion ? { opacity: 1 } : { opacity: 0, x: 18, y: -4, scale: 0.97 }}
            animate={{ opacity: 1, x: 0, y: 0, scale: 1 }}
            exit={reducedMotion ? { opacity: 0, pointerEvents: "none" } : { opacity: 0, x: 14, scale: 0.96, pointerEvents: "none" }}
            transition={reducedMotion ? { duration: 0 } : { type: "spring", stiffness: 460, damping: 34 }}
          >
            <span className="toast-icon" aria-hidden="true">
              {toastNotice.kind === "error"
                ? <AlertCircle size={16} />
                : toastNotice.kind === "attention"
                  ? <Bell size={16} />
                  : toastNotice.kind === "done"
                    ? <CheckCircle2 size={16} />
                    : <Info size={16} />}
            </span>
            <div className="toast-copy">
              {toastNotice.title && <strong className="toast-title">{toastNotice.title}</strong>}
              <span className="toast-body">{toastNotice.text}</span>
            </div>
            {toastNotice.actionLabel && toastNotice.onAction && (
              <button type="button" className="toast-action" onClick={() => { toastNotice.onAction?.(); notify(""); }}>
                {toastNotice.actionLabel}
              </button>
            )}
            <button type="button" className="toast-close" onClick={() => notify("")} aria-label={t("Fechar aviso")}>
              <X size={14} />
            </button>
          </m.div>
        )}
      </AnimatePresence>
      {palette && (
        <CommandPicker commands={paletteCommands} close={() => setPalette(false)}
          run={(command) => run(command.run)()} />
      )}
      {confirmTab && (
        <div className="backdrop">
          <section
            className="dialog"
            role="alertdialog"
            aria-label={t("Alterações não salvas")}
          >
            <div className="dialog-icon">
              <File size={20} />
            </div>
            <h2>{t("Salvar alterações?")}</h2>
            <p>{t("O arquivo {name} foi alterado. Fechar sem salvar descarta essas alterações.", {name:confirmTab.name})} </p>
            <div className="dialog-actions">
              <button autoFocus onClick={() => setConfirm(null)}>{t("Cancelar")} </button>
              <button disabled={saving} onClick={() => remove(confirmTab.uid)}>{t("Descartar")} </button>
              <button
                className="primary"
                disabled={saving}
                onClick={run(async () => {
                  if (await save(confirmTab.uid)) remove(confirmTab.uid);
                })}
              >{t("Salvar")} </button>
            </div>
          </section>
        </div>
      )}
      {snippetDialog && (
        <div className="backdrop" onMouseDown={() => setSnippetDialog(false)}>
          <section
            className="palette"
            role="dialog"
            aria-label={t("Inserir snippet")}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="list-title">{t("INSERIR SNIPPET")}</div>
            {snippets.length === 0 ? (
              <p className="p-4 muted">{t("Importe um pacote com snippets para começar.")} </p>
            ) : (
              snippets.map((s, i) => (
                <button
                  className="command-item"
                  key={i}
                  onClick={() => {
                    if(focused)codeEditor(focused.uid)?.insert(s.body);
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
            >{t("Fechar")} <kbd>Esc</kbd>
            </button>
          </section>
        </div>
      )}
    </main>
    </I18nProvider>
  );
}

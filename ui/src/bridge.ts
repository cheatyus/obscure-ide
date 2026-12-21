import type {
  LocalProfile,
  LocalSession,
  LocalSnapshot,
  LocalDebugState,
  LocalDebugAction,
} from "./workbenchSessions";
import type { WorkbenchDiagnostic } from "./components/BottomPanel";
import type {
  AgentChatSnapshot, AgentEffort, AgentHistory, AgentModel, AgentProvider,
  AgentSkill, AgentAttachment, SavedChatSession, SavedChatSummary, WorkspaceMode,
} from "./agent-chat-state";
export type ChatPlanStatus = {
  supported:boolean; active:string|null; accounts:{id:string;label:string;connected:boolean;signedIn?:boolean;sharingEnabled?:boolean}[];
  connecting:boolean; revoked?:boolean;
};
export type AntigravityStatus = {
  installed:boolean; connected:boolean; connecting:boolean;
};
export type CodexStatus = {
  installed:boolean; connected:boolean; connecting:boolean;
};
export type AgentVoiceSettings = {
  engine:"antigravity"|"codex";
  mode:"conversation"|"dictation";
  speak:boolean;
  bargeIn:boolean;
};
export type AgentVoiceStatus = {
  supported:boolean;
  hasMic:boolean;
  recording:boolean;
  live?:boolean;
  speakingDetected?:boolean;
  utteranceReady?:boolean;
  bargeInDetected?:boolean;
  outputPaused?:boolean;
  level:number;
  durationMs:number;
  error?:string;
  settings:AgentVoiceSettings;
  engines:{antigravity:boolean; codex:boolean};
  realtimeCodexAvailable:boolean;
  ptVoiceAvailable?:boolean;
  ptVoiceInstalled?:boolean;
  ptVoiceInstalling?:boolean;
  ptVoiceError?:string;
};
export type AgentVoiceTranscript = {
  text:string;
  silent:boolean;
  engine:"antigravity"|"codex";
  sttProvider?:string;
  replyText?:string;
  replyAudioBase64?:string;
  replyMimeType?:string;
};
export type AgentVoiceSpeech = {
  audioBase64:string;
  mimeType:string;
  text:string;
  voice?:string;
  lang?:string;
};
export type AgentVoiceLiveTurn = {
  heard:string;
  speak:string;
  intent:"reply"|"task"|"cancel"|"silence";
  taskPrompt:string;
  silent:boolean;
  engine:"antigravity"|"codex";
  sttProvider?:string;
  speech?:AgentVoiceSpeech;
};
export type AgentUsageWindow = {
  id:string; window:string; group?:string; label:string;
  usedPercent:number; remainingPercent:number;
  resetAt?:string|null; description?:string;
};
export type AgentUsageGroup = {
  name:string; description?:string; models?:string[];
  buckets:AgentUsageWindow[];
};
export type AgentProviderUsage = {
  supported:boolean; provider:string; planType?:string|null;
  groups:AgentUsageGroup[]; windows:AgentUsageWindow[];
  updatedAt?:number; reason?:string; note?:string;
};
export interface Directory {
  id: string;
  name: string;
  kind: "dir";
}
export interface Entry {
  id: string;
  name: string;
  kind: "dir" | "file" | "link";
  ancestors?: Directory[];
}
export interface Folder {
  id: string;
  name: string;
}
export interface Page {
  items: Entry[];
  next_offset: number | null;
}
export interface Read {
  text: string;
  encoding: string;
  newline: string;
  language: string;
}
export interface Snippet {
  name: string;
  prefix: string;
  body: string;
  language: string;
}
export interface Plugin {
  id: string;
  name: string;
  themes: Record<string, Record<string, string>>;
  snippets: Snippet[];
}
export interface HexPage {
  size: number;
  offset: number;
  hex: string;
  next_offset: number | null;
}
export interface HexSearch {
  offset: number | null;
  length: number;
  next_offset: number | null;
  scanned: number;
}
export interface ImageRead {
  mime: "image/png";
  base64: string;
  width: number;
  height: number;
}
export interface Tab extends Read {
  uid: string;
  id: string | null;
  name: string;
  saved: string;
  readonlyMode?: "hex" | "image";
  hexView?: boolean;
  ancestors?: Directory[];
  workspace?: Folder | null;
}
export type WorkspaceSettings = Record<string, unknown>;
export interface WorkspaceDocument {
  name: string;
  roots: Entry[];
  settings: WorkspaceSettings;
}
export interface RecentWorkspace {
  id: string;
  name: string;
  kind: string;
}
export interface TimelineEvent {
  action: string;
  detail?: string;
  at: string;
}
export type RunAction = "run" | "build" | "release" | "debug";
export type FileActionCapability = { id: RunAction; available: boolean; reason?: string; tool?: string; target?: string };
export type GameConfiguration = { configuration: string; platform: string };
export type ProjectRunTarget = {
  id: string; name: string; configurations: GameConfiguration[];
  preferred?: boolean; preferredConfiguration?: GameConfiguration;
};
export type ProjectRunChoice = GameConfiguration & { targetId: string };
export type RunCapability = {
  supported: boolean; available: boolean; reason?: string; action?: RunAction;
  tool?: string; target?: string; actions?: readonly FileActionCapability[];
  gameBuildAndRun?: boolean; gameBuildAndRunAvailable?: boolean; gameBuildAndRunReason?: string;
};
export type Reply<T> = { ok: boolean; data?: T; error?: string };
export interface Api {
  agent_chat_providers?(): Promise<Reply<AgentProvider[]>>;
  agent_chat_models?(provider: string, expectedScope?: string|null): Promise<Reply<AgentModel[]>>;
  agent_chat_usage?(provider: string, force?: boolean, expectedScope?: string|null): Promise<Reply<AgentProviderUsage>>;
  agent_chat_start?(provider: string, model: string | null, history: AgentHistory[], skillIds?: string[], agentId?: string|null, attachmentIds?: string[], expectedScope?: string|null, reasoningEffort?: AgentEffort | null, serviceTier?: "fast" | null, workspaceGrant?: string, uiContext?: { problems?: unknown[]; terminals?: unknown[]; includeInPrompt?: boolean; flow?: "plan"|"apply-plan"|"research"|"advisor"; approvedPlanId?: string; planWorkspaceId?: string; advisorJobs?: {provider:string;model:string;effort:AgentEffort|null;task:string}[] }): Promise<Reply<{id:string} | null>>;
  agent_chat_workspace_enable?(root:string|null,provider:string,scope:string|null,mode:WorkspaceMode,confirmed?:boolean): Promise<Reply<{token:string;mode:WorkspaceMode;root:string}|null>>;
  agent_chat_workspace_disable?(): Promise<Reply<null>>;
  agent_chat_workspace_decide?(id:string,approval:string,allow:boolean): Promise<Reply<{decided:boolean}>>;
  agent_chat_workspace_open_change?(token:string|null,change:string,root_id?:string,rel_path?:string): Promise<Reply<Entry>>;
  agent_chat_undo_turn?(root_id:string|null, changes:{turnId?:string;id?:string;path:string;action?:"create"|"update"|"delete";before?:string|null;after?:string|null;binary?:boolean;truncated?:boolean}[]): Promise<Reply<{reverted:{path:string;action:string}[];conflicts:{path:string;reason:string}[];skipped:{path:string;reason:string}[]}>>;
  agent_chat_poll?(id: string, after: number): Promise<Reply<AgentChatSnapshot>>;
  agent_chat_cancel?(id: string): Promise<Reply<{cancelled:boolean}>>;
  agent_chat_sessions_list?(): Promise<Reply<{sessions:SavedChatSummary[]}>>;
  agent_chat_sessions_get?(id:string): Promise<Reply<{session:SavedChatSession}>>;
  agent_chat_sessions_save?(session:SavedChatSession): Promise<Reply<{session:SavedChatSummary}>>;
  agent_chat_sessions_delete?(id:string): Promise<Reply<{deleted:boolean}>>;
  agent_chat_local_catalog?(): Promise<Reply<{skills: AgentSkill[]; agents: AgentSkill[]}>>;
  agent_chat_attach_files?(): Promise<Reply<AgentAttachment[]>>;
  agent_chat_attach_workspace_entries?(entryIds: string[]): Promise<Reply<AgentAttachment[]>>;
  agent_chat_attach_dropped?(files: {name: string; text: string}[]): Promise<Reply<AgentAttachment[]>>;
  agent_chat_remove_attachment?(id:string): Promise<Reply<boolean>>;
  agent_chat_plan_status?(): Promise<Reply<ChatPlanStatus>>;
  agent_chat_plan_connect?(accountId?:string|null): Promise<Reply<ChatPlanStatus|null>>;
  agent_chat_plan_cancel?(): Promise<Reply<boolean>>;
  agent_chat_plan_disconnect?(accountId?:string|null): Promise<Reply<ChatPlanStatus|null>>;
  agent_chat_antigravity_status?(): Promise<Reply<AntigravityStatus>>;
  agent_chat_antigravity_connect?(): Promise<Reply<AntigravityStatus|null>>;
  agent_chat_antigravity_cancel?(): Promise<Reply<boolean>>;
  agent_chat_antigravity_disconnect?(): Promise<Reply<AntigravityStatus|null>>;
  agent_chat_antigravity_install?(): Promise<Reply<AntigravityStatus|null>>;
  agent_chat_codex_status?(): Promise<Reply<CodexStatus>>;
  agent_chat_codex_connect?(): Promise<Reply<CodexStatus|null>>;
  agent_chat_codex_cancel?(): Promise<Reply<boolean>>;
  agent_chat_codex_disconnect?(): Promise<Reply<CodexStatus|null>>;
  agent_chat_codex_install?(): Promise<Reply<CodexStatus|null>>;
  agent_chat_voice_status?(): Promise<Reply<AgentVoiceStatus>>;
  agent_chat_voice_settings?(engine?:string|null, mode?:string|null, speak?:boolean|null, bargeIn?:boolean|null): Promise<Reply<AgentVoiceStatus>>;
  agent_chat_voice_start?(live?:boolean, autoPreparePtBr?:boolean): Promise<Reply<AgentVoiceStatus>>;
  agent_chat_voice_stop?(engine?:string|null): Promise<Reply<AgentVoiceTranscript>>;
  agent_chat_voice_live_turn?(context?:{activeProvider?:string;activeModel?:string;agentRunning?:boolean;accessMode?:string;recent?:{role:string;text:string}[]}|null, flush?:boolean, engine?:string|null): Promise<Reply<AgentVoiceLiveTurn>>;
  agent_chat_voice_output_paused?(paused?:boolean): Promise<Reply<AgentVoiceStatus>>;
  agent_chat_voice_install_ptbr?(): Promise<Reply<AgentVoiceStatus>>;
  agent_chat_voice_cancel?(): Promise<Reply<boolean>>;
  agent_chat_voice_speak?(text:string, summarize?:boolean): Promise<Reply<AgentVoiceSpeech>>;
  agent_chat_open_external_url?(url:string): Promise<Reply<boolean>>;
  agent_chat_copy_text?(text:string): Promise<Reply<boolean>>;
  desktop_notify?(title:string, body:string, kind?:"info"|"error"|"attention", showBanner?:boolean, playSound?:boolean): Promise<Reply<boolean>>;
  agent_chat_skills?(): Promise<Reply<AgentSkill[]>>;
  agent_chat_builtin_skills?(): Promise<Reply<AgentSkill[]>>;
  agent_chat_add_skill?(): Promise<Reply<AgentSkill | null>>;
  agent_chat_remove_skill?(id: string): Promise<Reply<boolean>>;
  agent_chat_add_provider?(label: string, base_url: string, model: string | null, needs_key: boolean): Promise<Reply<AgentProvider | null>>;
  agent_chat_remove_provider?(id: string): Promise<Reply<boolean>>;
  agent_chat_docs?(query: string): Promise<Reply<string | null>>;
  choose_folder(): Promise<Reply<Folder | null>>;
  new_editor_window(profile_name?: string | null): Promise<Reply<boolean>>;
  new_window?(): Promise<Reply<boolean>>;
  clipboard_text?(): Promise<Reply<string>>;
  new_terminal_window?(profile: string, folder_id: string | null): Promise<Reply<boolean>>;
  diagnose_text(
    language: string,
    text: string,
  ): Promise<Reply<WorkbenchDiagnostic[]>>;
  session_profiles(): Promise<Reply<LocalProfile[]>>;
  session_start(
    profile: string,
    folder_id: string | null,
  ): Promise<Reply<LocalSession>>;
  session_run_capability?(file_id: string): Promise<Reply<RunCapability>>;
  session_launch_executable?(file_id: string | null): Promise<Reply<LocalSession | null>>;
  session_project_run_targets?(file_id: string): Promise<Reply<ProjectRunTarget[]>>;
  session_project_build_configurations?(file_id: string): Promise<Reply<GameConfiguration[]>>;
  session_project_build?(file_id: string, configuration: string, platform: string): Promise<Reply<LocalSession | null>>;
  session_project_run?(file_id: string, target_id: string, configuration: string, platform: string): Promise<Reply<LocalSession | null>>;
  session_game_configurations?(file_id: string): Promise<Reply<GameConfiguration[]>>;
  session_game_build_and_run?(file_id: string, configuration: string, platform: string): Promise<Reply<LocalSession | null>>;
  session_file_action?(action: RunAction, file_id: string): Promise<Reply<LocalSession | null>>;
  session_run_file?(profile: string | null, file_id: string): Promise<Reply<LocalSession | null>>;
  session_run_selected?(id: string, text: string): Promise<Reply<{ written: number } | null>>;
  session_list_tasks?(folder_id: string): Promise<Reply<Array<{ id: string; label: string }>>>;
  session_run_task?(folder_id: string, script_name: string): Promise<Reply<LocalSession | null>>;
  session_input(id: string, text: string): Promise<Reply<{ written: number }>>;
  session_terminal_write?(id: string, data: string): Promise<Reply<{ written: number }>>;
  session_poll(id: string, after: number): Promise<Reply<LocalSnapshot>>;
  session_stop(id: string): Promise<Reply<{ stopped: boolean }>>;
  session_resize?(
    id: string,
    cols: number,
    rows: number,
  ): Promise<Reply<{ resized: boolean }>>;
  session_debug_state?(id: string): Promise<Reply<LocalDebugState | null>>;
  session_debug_action?(
    id: string,
    action: LocalDebugAction,
  ): Promise<Reply<boolean>>;
  session_debug_start?(file_id: string): Promise<Reply<LocalSession | null>>;
  create_entry(
    parentId: string,
    name: string,
    kind: "file" | "dir",
  ): Promise<Reply<Entry>>;
  move_entry(sourceId: string, parentId: string): Promise<Reply<Entry>>;
  reveal_entry(id: string): Promise<Reply<boolean>>;
  open_with(id: string): Promise<Reply<boolean>>;
  entry_paths(
    id: string,
  ): Promise<Reply<{ absolute: string; relative: string | null }>>;
  copy_entries(
    ids: string[],
    cut: boolean,
  ): Promise<Reply<{ count: number; cut: boolean }>>;
  paste_entries(parentId: string): Promise<Reply<Entry[]>>;
  timeline(id: string): Promise<Reply<TimelineEvent[]>>;
  add_workspace_folder(): Promise<Reply<Entry | null>>;
  remove_workspace_folder(id: string): Promise<Reply<boolean>>;
  workspace_roots(): Promise<Reply<Entry[]>>;
  open_workspace(): Promise<Reply<WorkspaceDocument | null>>;
  save_workspace_as(name: string): Promise<Reply<WorkspaceDocument | null>>;
  duplicate_workspace(): Promise<Reply<WorkspaceDocument | null>>;
  recent_workspaces(): Promise<Reply<RecentWorkspace[]>>;
  open_recent_workspace(id: string): Promise<Reply<WorkspaceDocument | null>>;
  workspace_settings(): Promise<Reply<WorkspaceSettings>>;
  save_workspace_settings(
    settings: WorkspaceSettings,
  ): Promise<Reply<WorkspaceSettings>>;
  folder_settings(id: string): Promise<Reply<WorkspaceSettings>>;
  save_folder_settings(
    id: string,
    settings: WorkspaceSettings,
  ): Promise<Reply<WorkspaceSettings>>;
  list_folder(id: string, offset: number): Promise<Reply<Page>>;
  choose_files(): Promise<Reply<Entry[]>>;
  read_file(id: string): Promise<Reply<Read>>;
  read_document?(id: string): Promise<Reply<{mode: "text"; document: Read} | {mode: "hex"}>>;
  read_hex(id: string, offset: number): Promise<Reply<HexPage>>;
  find_bytes(
    id: string,
    query: string,
    mode: "text" | "hex",
    offset: number,
    direction: "next" | "prev",
  ): Promise<Reply<HexSearch>>;
  read_image(id: string): Promise<Reply<ImageRead>>;
  rename_entry(id: string, name: string): Promise<Reply<Entry>>;
  trash_entry(id: string): Promise<Reply<{ trashed: true }>>;
  minimize_window(): Promise<Reply<boolean>>;
  toggle_maximize(): Promise<Reply<{ maximized: boolean }>>;
  begin_title_drag(): Promise<Reply<boolean>>;
  begin_window_resize?(): Promise<Reply<boolean>>;
  close_window(): Promise<Reply<boolean>>;
  save_file(id: string, text: string): Promise<Reply<Folder>>;
  save_as(name: string, text: string): Promise<Reply<Folder | null>>;
  list_plugins(): Promise<Reply<Plugin[]>>;
  import_plugin(): Promise<Reply<Plugin | null>>;
  export_plugin(id: string): Promise<Reply<boolean>>;
  builtin_theme(): Promise<Reply<Record<string, string>>>;
  set_dirty(value: boolean): Promise<Reply<unknown>>;
}
declare global {
  interface Window {
    pywebview?: { api: Api };
    obscureNeedsSave?: () => boolean;
    obscureReady?: boolean;
    obscureOpenTerminal?: (request: { profile: string; folderId: string | null }) => void;
    obscureOpenEntries?: (entries: Entry[]) => Promise<void>;
  }
}
export function bridge(): Api {
  if (!window.pywebview?.api)
    throw Error("A conexão com o desktop ainda não está disponível.");
  return window.pywebview.api;
}
export async function result<T>(promise: Promise<Reply<T>>): Promise<T> {
  const r = await promise;
  if (!r?.ok) throw Error(r?.error || "Não foi possível concluir a operação.");
  return r.data as T;
}
export const isMd = (name: string) =>
  /^(readme)$/i.test(name) || /\.(md|markdown|mdown)$/i.test(name);

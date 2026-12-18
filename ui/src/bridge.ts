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
export type Reply<T> = { ok: boolean; data?: T; error?: string };
interface Api {
  choose_folder(): Promise<Reply<Folder | null>>;
  list_folder(id: string, offset: number): Promise<Reply<Page>>;
  choose_files(): Promise<Reply<Entry[]>>;
  read_file(id: string): Promise<Reply<Read>>;
  read_hex(id: string, offset: number): Promise<Reply<HexPage>>;
  find_bytes(id: string, query: string, mode: "text" | "hex", offset: number, direction: "next" | "prev"): Promise<Reply<HexSearch>>;
  read_image(id: string): Promise<Reply<ImageRead>>;
  rename_entry(id: string, name: string): Promise<Reply<Entry>>;
  trash_entry(id: string): Promise<Reply<{ trashed: true }>>;
  minimize_window(): Promise<Reply<boolean>>;
  toggle_maximize(): Promise<Reply<{ maximized: boolean }>>;
  begin_title_drag(): Promise<Reply<boolean>>;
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

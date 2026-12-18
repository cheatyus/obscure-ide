import { useRef, useState } from "react";
import {
  bridge,
  result,
  type Entry,
  type Folder,
  type WorkspaceDocument,
} from "./bridge";

export function useWorkspaceState() {
  const [roots, setRoots] = useState<Folder[]>([]),
    [workspace, setWorkspace] = useState<Folder | null>(null),
    [name, setName] = useState("");
  const rootRef = useRef(roots);
  rootRef.current = roots;
  const update = (next: Folder[], selected?: Folder | null) => {
    rootRef.current = next;
    setRoots(next);
    setWorkspace((previous) =>
      selected !== undefined
        ? selected
        : next.find((x) => x.id === previous?.id) || next[0] || null,
    );
  };
  const fromDocument = (doc: WorkspaceDocument) => {
    update(doc.roots, doc.roots[0] || null);
    setName(doc.name || "");
  };
  const replaceFolder = (folder: Folder) => {
    update([folder], folder);
    setName("");
  };
  const add = (folder: Entry) => {
    const listed = rootRef.current;
    if (!listed.some((x) => x.id === folder.id))
      update([...listed, folder], folder);
    else setWorkspace(folder);
  };
  const remove = (id: string) =>
    update(rootRef.current.filter((f) => f.id !== id));
  const sync = async () => {
    if (!window.pywebview?.api.workspace_roots) return;
    const rows = await result(bridge().workspace_roots());
    update(rows || []);
  };
  return {
    roots,
    workspace,
    name,
    setWorkspace,
    fromDocument,
    replaceFolder,
    add,
    remove,
    sync,
  };
}

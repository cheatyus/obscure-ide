import { useRef, useState } from "react";
import type { Directory, Entry, Folder, Tab } from "./bridge";

export type Visit = { entry: Entry; workspace: Folder | null };
export type Trail = {
  root: Directory | null;
  parents: Directory[];
  current: Entry | null;
};
export const asDirectory = (folder: Folder): Directory => ({
  ...folder,
  kind: "dir",
});
export const uniqueParents = (
  xs: readonly Directory[],
  exclude: string[] = [],
): Directory[] => {
  const seen = new Set(exclude);
  return xs.filter((x) => {
    if (seen.has(x.id)) return false;
    seen.add(x.id);
    return true;
  });
};
export function trailFor(entry: Entry | null, workspace: Folder | null): Trail {
  return {
    root:
      workspace && workspace.id !== entry?.id ? asDirectory(workspace) : null,
    parents: uniqueParents(entry?.ancestors || [], [
      workspace?.id || "",
      entry?.id || "",
    ]),
    current: entry,
  };
}
export function below(entry: Entry, id: string) {
  return entry.id === id || !!entry.ancestors?.some((dir) => dir.id === id);
}
export function tabWithin(tab: Tab, id: string) {
  return tab.id === id || !!tab.ancestors?.some((dir) => dir.id === id);
}
export function moved<T extends Entry>(entry: T, update: Entry): T {
  if (entry.id === update.id)
    return {
      ...entry,
      name: update.name,
      ancestors: update.ancestors || entry.ancestors,
    };
  return {
    ...entry,
    ancestors: entry.ancestors?.map((x) =>
      x.id === update.id ? { ...x, name: update.name } : x,
    ),
  };
}
export function visitFromTab(tab: Tab): Visit | null {
  return tab.id
    ? {
        entry: {
          id: tab.id,
          name: tab.name,
          kind: "file",
          ancestors: tab.ancestors,
        },
        workspace: tab.workspace || null,
      }
    : null;
}

const LIMIT = 80;
type Timeline = { entries: Visit[]; index: number };
export function useNavigation() {
  const state = useRef<Timeline>({ entries: [], index: -1 });
  const [, render] = useState(0);
  const redraw = () => render((v) => v + 1);
  function record(visit: Visit) {
    const { entries, index } = state.current;
    if (entries[index]?.entry.id === visit.entry.id) {
      state.current = {
        entries: entries.map((x, i) => (i === index ? visit : x)),
        index,
      };
    } else {
      const next = [...entries.slice(0, index + 1), visit].slice(-LIMIT);
      state.current = { entries: next, index: next.length - 1 };
    }
    redraw();
  }
  function step(dir: -1 | 1) {
    const { entries, index } = state.current,
      next = index + dir;
    if (next < 0 || next >= entries.length) return null;
    state.current = { entries, index: next };
    redraw();
    return entries[next];
  }
  function rename(update: Entry) {
    state.current = {
      ...state.current,
      entries: state.current.entries.map((v) => ({
        ...v,
        entry: moved(v.entry, update),
      })),
    };
    redraw();
  }
  function relocate(entry: Entry, workspace: Folder | null) {
    state.current = {
      ...state.current,
      entries: state.current.entries.map((visit) => {
        if (!below(visit.entry, entry.id)) return visit;
        if (visit.entry.id === entry.id) return { entry, workspace };
        const previous = visit.entry.ancestors || [],
          pos = previous.findIndex((x) => x.id === entry.id);
        return {
          workspace,
          entry: {
            ...visit.entry,
            ancestors: [
              ...(entry.ancestors || []),
              asDirectory(entry),
              ...previous.slice(pos + 1),
            ],
          },
        };
      }),
    };
    redraw();
  }
  function forgetWorkspace(id: string) {
    const { entries, index } = state.current;
    let next = -1;
    const kept = entries.filter((v, i) => {
      if (v.workspace?.id === id) return false;
      if (i <= index) next++;
      return true;
    });
    state.current = { entries: kept, index: next };
    redraw();
  }
  function forget(id: string) {
    const { entries, index } = state.current;
    let next = -1;
    const kept = entries.filter((v, i) => {
      if (below(v.entry, id)) return false;
      if (i <= index) next++;
      return true;
    });
    state.current = { entries: kept, index: next };
    redraw();
  }
  return {
    canBack: state.current.index > 0,
    canForward: state.current.index < state.current.entries.length - 1,
    record,
    step,
    rename,
    forget,
    forgetWorkspace,
    relocate,
  };
}

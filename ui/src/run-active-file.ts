import { useEffect, useState } from "react";
import { result, type FileActionCapability, type RunAction, type RunCapability, type Tab } from "./bridge";

type Targets = Array<[id: string, name: string, workspace: string | null]>;
type Capabilities = Map<string, RunCapability>;
type FileTarget = Pick<Tab, "id" | "name" | "workspace">;

const fileKey = (id: string, name: string, workspace: string | null) =>
  JSON.stringify([id, name, workspace]);

// C++ build/launch belongs to Visual Studio projects and solutions. A loose
// source remains editable but never inherits an older host's run capability.
const isStandaloneCpp = (name: string) => /\.(?:cc|cpp|cxx|c\+\+|cp)$/i.test(name);

export function runCapability(caps: Capabilities, file: FileTarget) {
  return file.id && !isStandaloneCpp(file.name)
    ? caps.get(fileKey(file.id, file.name, file.workspace?.id ?? null)) : undefined;
}

const actionsInOrder: readonly RunAction[] = ["run", "build", "release", "debug"];

export function fileActions(capability?: RunCapability): readonly FileActionCapability[] {
  if (!capability?.supported) return [];
  const explicit = capability.actions;
  if (explicit) return actionsInOrder.flatMap(id => {
    const action = explicit.find(item => item.id === id);
    return action ? [action] : [];
  });
  const { available, reason, tool, target } = capability;
  return [{ id: capability.action ?? "run", available, reason, tool, target }];
}

export function defaultFileAction(capability?: RunCapability) {
  const actions = fileActions(capability);
  return actions.find(action => action.id === (capability?.action ?? "run")) ?? actions[0];
}

/** Only request capabilities for the visible text documents. Never send editor text, paths, or settings. */
export function useRunCapabilities(ready: boolean, files: readonly (Tab | undefined)[]) {
  const targets: Targets = files.flatMap(doc => doc?.id && !doc.readonlyMode && !doc.hexView && !isStandaloneCpp(doc.name)
    ? [[doc.id, doc.name, doc.workspace?.id ?? null]] : []);
  const key = JSON.stringify(targets);
  const [caps, setCaps] = useState<Capabilities>(() => new Map());
  const [session, wake] = useState(0);
  useEffect(() => {
    const refresh = () => wake(value => value + 1);
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);
  useEffect(() => {
    const api = window.pywebview?.api;
    const query = api?.session_run_capability;
    if (!ready || (!api?.session_run_file && !api?.session_file_action)) return;
    let live = true;
    const requested: Targets = JSON.parse(key);
    if (!requested.length) {
      setCaps(old => old.size ? new Map() : old);
      return;
    }
    // Keep actions stable while changing editors or rechecking installed tools.
    // Evict results for documents no longer rendered or with different handles.
    const used = new Set(requested.map(([id,name,ws]) => fileKey(id,name,ws)));
    setCaps(old => new Map([...old].filter(([id]) => used.has(id))));
    for (const [id, name, ws] of requested) {
      const row = fileKey(id, name, ws);
      const apply = (cap: RunCapability) => {
        if (live) setCaps(old => new Map(old).set(row, cap));
      };
      if (query) {
        void result(query(id)).then(apply, () => apply({ supported: false, available: false }));
      } else {
        // Older hosts only know the original script extensions.
        const supported = /\.(?:[cm]?js|py|ps1|cmd|bat)$/i.test(name);
        apply({ supported, available: supported });
      }
    }
    return () => { live = false; };
  }, [ready, key, session]);
  return caps;
}

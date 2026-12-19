import { useI18n } from "../i18n";
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { GripVertical } from "lucide-react";
import { bridge, result, type Folder } from "../bridge";
import { moveBeforeAfter, orderVisible, type ExplorerSectionId } from "../explorer-layout";
import type { Prefs } from "../prefs";
import "./explorer-order.css";

type Group = "section" | "root";
type Drop = { group: Group; id: string; after: boolean };
type Scope = { signature: string; key?: string; identities?: Record<string, string> };

async function fingerprint(value: string) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes).subarray(0, 12), b => b.toString(16).padStart(2, "0")).join("");
}

export function useExplorerOrder(
  prefs: Prefs, roots: readonly Folder[], visible: ReadonlySet<ExplorerSectionId>, report: (text: string) => void,
) {
  const { t: tr } = useI18n();
  const signature = JSON.stringify(roots.map(root => root.id));
  const [scope, setScope] = useState<Scope>();
  const [draft, setDraft] = useState<{ signature: string; profile: string; order: string[] }>();
  const [drop, setDrop] = useState<Drop>();
  const drag = useRef<{ from: string; group: Group; pointer: number; x: number; y: number; moved: boolean } | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    let timer = 0, settled = false;
    const done = (value: Scope) => {
      if (cancelled || settled) return;
      settled = true;
      setScope(value);
      window.clearTimeout(timer);
    };
    if (roots.length < 2) done({signature});
    else {
      // Do not display a default root order briefly while the saved scope loads.
      // If identity is unavailable, use a session-only presentation order.
      timer = window.setTimeout(() => done({signature}), 1200);
      void (async () => {
        if (!window.pywebview?.api?.entry_paths || !globalThis.crypto?.subtle) return {signature};
        const pairs = await Promise.all(roots.map(async ({id}) => {
          const {absolute} = await result(bridge().entry_paths(id));
          if (typeof absolute !== "string" || !absolute.length) throw Error("Identidade de pasta indisponível.");
          return [id, await fingerprint(absolute)] as const;
        }));
        return {signature, key: await fingerprint(JSON.stringify(pairs.map(([, key]) => key).sort())),
                identities: Object.fromEntries(pairs)};
      })().then(done, () => done({signature}));
    }
    return () => { cancelled = true; window.clearTimeout(timer); };
    // New descriptor objects do not change workspace identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  const profileOrder = prefs.settings.explorerSections;
  const activeScope = scope?.signature === signature ? scope : undefined;
  const rootsPending = roots.length >= 2 && !activeScope;
  const byId = new Map(roots.map(root => [root.id, root]));
  const ids = roots.map(root => root.id);
  const reverse = new Map(Object.entries(activeScope?.identities ?? {}).map(([id, key]) => [key, id]));
  const saved = activeScope?.key ? prefs.settings.explorerRoots[activeScope.key] : undefined;
  const orders = draft?.signature === signature && draft.profile === prefs.activeProfile ? draft.order : (saved ?? []).flatMap(key => reverse.get(key) ?? []);
  const orderedRootIds = orderVisible(orders, ids);
  const visibleSections = profileOrder.filter(section => visible.has(section));

  function reorder(group: Group, from: string, target: string, after: boolean) {
    if (!prefs.ready || from === target) return;
    try {
      if (group === "section") {
        const next = moveBeforeAfter(visibleSections, from as ExplorerSectionId, target as ExplorerSectionId, after);
        if (next.every((id, i) => id === visibleSections[i])) return;
        let i = 0;
        prefs.update({explorerSections: profileOrder.map(x => visible.has(x) ? next[i++] : x)});
      } else {
        if (rootsPending) return;
        const next = moveBeforeAfter(orderedRootIds, from, target, after);
        if (next.every((id, i) => id === orderedRootIds[i])) return;
        const {key, identities} = activeScope ?? {};
        if (key && identities && next.every(id => identities[id])) {
          setDraft(undefined);
          // Recent workspaces first, with a fixed footprint in existing preferences.
          const history = Object.entries(prefs.settings.explorerRoots).filter(([id]) => id !== key).slice(0, 3);
          prefs.update({explorerRoots: Object.fromEntries([[key, next.map(id => identities[id])], ...history])});
        } else {
          setDraft({signature, profile: prefs.activeProfile, order: next});
          report(tr("Ordem alterada só nesta janela."));
        }
      }
    } catch (error) {
      report(error instanceof Error ? error.message : String(error));
    }
  }

  function targetAt(e: PointerEvent<HTMLButtonElement>, group: Group): Drop | undefined {
    const row = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>("[data-explorer-order-group]");
    if (!row || row.dataset.explorerOrderGroup !== group || !row.dataset.explorerOrderId) return;
    const box = row.getBoundingClientRect();
    return {group, id: row.dataset.explorerOrderId, after: e.clientY > box.top + box.height / 2};
  }

  function grip(group: Group, id: string, label: string): ReactNode {
    const order: readonly string[] = group === "section" ? visibleSections : orderedRootIds;
    if (!prefs.ready || order.length < 2 || (group === "root" && rootsPending)) return null;
    const end = (event: PointerEvent<HTMLButtonElement>, commit: boolean) => {
      const active = drag.current;
      if (active?.pointer !== event.pointerId) return;
      drag.current = undefined;
      setDrop(undefined);
      if (commit && active.moved) {
        const target = targetAt(event, active.group);
        if (target) reorder(active.group, active.from, target.id, target.after);
      }
    };
    return <button type="button" className="explorer-order-grip"
      aria-label={tr("Reordenar {name}", {name: group === "section" ? tr(label) : label})} title={tr("Arraste para reordenar ou use as setas ↑ ↓ com este botão focado")}
      onKeyDown={event => {
        const delta = event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
        if (!delta || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault(); event.stopPropagation();
        const target = order[order.indexOf(id) + delta];
        if (target) reorder(group, id, target, delta > 0);
      }}
      onPointerDown={event => {
        if (event.button !== 0 || !event.isPrimary) return;
        event.preventDefault(); event.stopPropagation();
        event.currentTarget.focus({preventScroll: true});
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = {group, from: id, pointer: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
      }}
      onPointerMove={event => {
        const active = drag.current;
        if (active?.pointer !== event.pointerId) return;
        if (!active.moved && Math.hypot(event.clientX - active.x, event.clientY - active.y) < 4) return;
        active.moved = true;
        const target = targetAt(event, active.group);
        setDrop(target?.id !== active.from ? target : undefined);
      }}
      onPointerUp={event => end(event, true)}
      onPointerCancel={event => end(event, false)}
      onLostPointerCapture={event => end(event, false)}
      onClick={event => {event.preventDefault(); event.stopPropagation();}}>
      <GripVertical size={14} aria-hidden="true" />
    </button>;
  }

  function attrs(group: Group, id: string) {
    return {"data-explorer-order-group": group, "data-explorer-order-id": id,
            "data-explorer-order-drop": drop?.group === group && drop.id === id
              ? (drop.after ? "after" : "before") : undefined};
  }

  return {visibleSections, rootsPending, roots: orderedRootIds.map(id => byId.get(id)!), grip, attrs};
}

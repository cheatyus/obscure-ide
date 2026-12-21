import { useI18n } from "../i18n";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { ChevronDown, ChevronRight, MoreHorizontal } from "lucide-react";
import {
  bridge,
  result,
  type Entry,
  type Folder,
  type Directory,
} from "../bridge";
import { FileGlyph, fileStyle } from "./FileIcon";
import type { ExplorerDrop } from "./explorer-drop";
import { ExplorerMoveTargetBadge } from "./ExplorerMoveFeedback";

type TreeProps = {
  folder: Folder;
  root: Folder;
  drag?: ExplorerDrop;
  active: string | null;
  select?: (entry: Entry) => void;
  open: (e: Entry) => void;
  visit: (dir: Entry) => void;
  context: (entry: Entry, e: MouseEvent<HTMLButtonElement>) => void;
  error: (s: string) => void;
  expanded: ReadonlySet<string>;
  toggle: (id: string) => void;
  focus?: { id: string; nonce: number };
  epoch: number;
};

export function Branch({
  folder,
  root,
  drag,
  active,
  open,
  select,
  visit,
  context,
  error,
  expanded,
  toggle,
  focus,
  epoch,
  depth = 0,
  chain = [],
}: { depth?: number; chain?: Directory[] } & TreeProps) {
  const { t: tr } = useI18n();
  const [rows, setRows] = useState<Entry[]>([]),
    [more, setMore] = useState<number | null>(null),
    [pending, loading] = useState(true),
    [retry, setRetry] = useState(0);
  const marker = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let alive = true;
    loading(true);
    result(bridge().list_folder(folder.id, 0))
      .then((p) => {
        if (alive) {
          setRows(p.items);
          setMore(p.next_offset);
        }
      })
      .catch((e) => {
        if (alive) error(String(e.message || e));
      })
      .finally(() => {
        if (alive) loading(false);
      });
    return () => {
      alive = false;
    };
  }, [folder.id, retry, epoch]);
  useEffect(() => {
    if (marker.current) {
      marker.current.focus({ preventScroll: true });
      marker.current.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }, [focus, rows]);

  async function loadMore() {
    if (more === null || pending) return;
    loading(true);
    try {
      const p = await result(bridge().list_folder(folder.id, more));
      setRows((r) => [...r, ...p.items]);
      setMore(p.next_offset);
    } catch (e) {
      error(String(e));
    } finally {
      loading(false);
    }
  }
  return (
    <div role="group">
      {rows.map((raw) => {
        const x = { ...raw, ancestors: raw.ancestors || chain };
        const isDir = x.kind === "dir";
        const openBranch = isDir && expanded.has(x.id);
        const destination = drag?.destinationProps(x, root);
        return (
          <div key={x.id}>
            <button
              className={"tree-item " + (active === x.id ? "selected" : "")}
              style={{
                paddingLeft: 12 + depth * 14,
                ["--tree-depth" as string]: depth,
              }}
              data-tree-dir={isDir || undefined}
              title={x.name + " · " + tr(fileStyle(x.name, x.kind).type)}
              aria-description={tr(fileStyle(x.name, x.kind).type)}
              disabled={x.kind === "link"}
              {...drag?.sourceProps(x, root)}
              {...destination}
              ref={(node) => {
                destination?.ref?.(node);
                if (focus?.id === x.id) marker.current = node;
              }}
              aria-expanded={isDir ? openBranch : undefined}
              onContextMenu={(e) => {
                if (x.kind !== "link") context(x, e);
              }}
              onFocus={() => select?.(x)}
              onClick={() => {
                select?.(x);
                if (isDir) {
                  toggle(x.id);
                  if (!openBranch) visit(x);
                } else open(x);
              }}
            >
              {isDir ? (
                openBranch ? (
                  <ChevronDown size={12} />
                ) : (
                  <ChevronRight size={12} />
                )
              ) : (
                <i className="tree-spacer" />
              )}
              <FileGlyph name={x.name} kind={x.kind} expanded={openBranch} />
              <span>{x.name}</span>
              {drag?.targetId === x.id && <ExplorerMoveTargetBadge />}
            </button>
            {openBranch && (
              <Branch
                folder={x}
                root={root}
                drag={drag}
                active={active}
                open={open}
                select={select}
                visit={visit}
                error={error}
                context={context}
                expanded={expanded}
                toggle={toggle}
                focus={focus}
                epoch={epoch}
                chain={[
                  ...(x.ancestors || []),
                  { id: x.id, name: x.name, kind: "dir" },
                ]}
                depth={depth + 1}
              />
            )}
          </div>
        );
      })}
      {pending && <p className="tree-note">{tr("Carregando…")}</p>}
      {!pending && !rows.length && (
        <button
          className="tree-note"
          title={tr("Atualizar lista")}
          onClick={() => setRetry((i) => i + 1)}
        >
          {tr("Nenhum item")}
        </button>
      )}
      {more !== null && (
        <button className="tree-item muted" onClick={loadMore}>
          <MoreHorizontal size={14} />
          {tr("Mais arquivos")}
        </button>
      )}
    </div>
  );
}

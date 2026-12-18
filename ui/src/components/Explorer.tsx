import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, MoreHorizontal } from "lucide-react";
import { bridge, result, type Entry, type Folder } from "../bridge";
import { FileGlyph, fileStyle } from "./FileIcon";
type TreeProps = {
  folder: Folder;
  active: string | null;
  open: (e: Entry) => void;
  error: (s: string) => void;
};
export function Branch({
  folder,
  active,
  open,
  error,
  depth = 0,
}: { depth?: number } & TreeProps) {
  const [rows, setRows] = useState<Entry[]>([]),
    [more, setMore] = useState<number | null>(null),
    [expanded, setExpanded] = useState<Set<string>>(new Set()),
    [pending, loading] = useState(true),
    [retry, setRetry] = useState(0);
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
  }, [folder.id, retry]);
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
      {rows.map((x) => (
        <div key={x.id}>
          <button
            className={"tree-item " + (active === x.id ? "selected" : "")}
            style={{ paddingLeft: 12 + depth * 14 }}
            title={x.name + " · " + fileStyle(x.name, x.kind).type}
            aria-description={fileStyle(x.name, x.kind).type}
            disabled={x.kind === "link"}
            aria-expanded={x.kind === "dir" ? expanded.has(x.id) : undefined}
            onClick={() => {
              if (x.kind === "dir") {
                setExpanded((s) => {
                  const n = new Set(s);
                  if (n.has(x.id)) n.delete(x.id);
                  else n.add(x.id);
                  return n;
                });
              } else open(x);
            }}
          >
            {x.kind === "dir" ? (
              expanded.has(x.id) ? (
                <ChevronDown size={12} />
              ) : (
                <ChevronRight size={12} />
              )
            ) : (
              <i className="tree-spacer" />
            )}
            <FileGlyph
              name={x.name}
              kind={x.kind}
              expanded={expanded.has(x.id)}
            />
            <span>{x.name}</span>
          </button>
          {x.kind === "dir" && expanded.has(x.id) && (
            <Branch
              folder={x}
              active={active}
              open={open}
              error={error}
              depth={depth + 1}
            />
          )}
        </div>
      ))}
      {pending && <p className="tree-note">Carregando…</p>}
      {!pending && !rows.length && (
        <button
          className="tree-note"
          title="Atualizar lista"
          onClick={() => setRetry((i) => i + 1)}
        >
          Nenhum item
        </button>
      )}
      {more !== null && (
        <button className="tree-item muted" onClick={loadMore}>
          <MoreHorizontal size={14} />
          Mais arquivos
        </button>
      )}
    </div>
  );
}

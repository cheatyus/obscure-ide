import { useI18n } from "../i18n";
import { ChevronRight, Folder } from "lucide-react";
import type { Entry } from "../bridge";
import type { Trail } from "../navigation";
import { FileGlyph } from "./FileIcon";

export function Breadcrumb({
  trail,
  reveal,
}: {
  trail: Trail;
  reveal: (dir: Entry) => void;
}) {
  const { t: tr } = useI18n();
  const { root, parents, current } = trail;
  const dirs = [...(root ? [root] : []), ...parents];
  return (
    <nav className="breadcrumb-trail" aria-label={tr("Caminho do arquivo")}>
      {dirs.map((dir, i) => (
        <span key={dir.id} className="crumb-segment">
          {i > 0 && <ChevronRight size={11} className="crumb-sep" aria-hidden="true" />}
          <button
            type="button"
            title={tr("Revelar pasta {name}", {name:dir.name})}
            onClick={() =>
              reveal({ ...dir, ancestors: dirs.slice(root ? 1 : 0, i) })
            }
          >
            {i === 0 && <Folder size={12} aria-hidden="true" />}
            <span><bdi>{dir.name}</bdi></span>
          </button>
        </span>
      ))}
      {current && (
        <span className="crumb-segment crumb-current">
          {dirs.length > 0 && <ChevronRight size={11} className="crumb-sep" aria-hidden="true" />}
          <FileGlyph name={current.name} kind={current.kind} size={13} />
          <strong aria-current="location"><bdi>{current.name}</bdi></strong>
        </span>
      )}
    </nav>
  );
}

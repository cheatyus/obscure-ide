import { useSyncExternalStore } from "react";
import { Ban, FolderInput, FolderSearch, Paperclip } from "lucide-react";
import { useI18n } from "../i18n";
import { DragPreview } from "./DragPreview";
import type { ExplorerDrop } from "./explorer-drop";
import { FileGlyph } from "./FileIcon";
import "./explorer-drag-feedback.css";

const invalidLabels = {
  "choose-folder": "Escolha uma pasta",
  "choose-file": "Arraste um arquivo",
  "same-folder": "Já está nesta pasta",
  "inside-itself": "Dentro da própria pasta",
} as const;

/** Only this component tracks the pointer each frame; the tree updates when
 * the destination changes, not while the pointer moves within one row. */
export function ExplorerMoveFeedback({store}: {store: ExplorerDrop["feedback"]}) {
  const {t} = useI18n();
  const feedback = useSyncExternalStore(store.subscribe, store.getSnapshot);
  if (!feedback) return null;
  const {point, entry, inspection} = feedback;
  const hint = inspection.chatTarget
    ? t("Anexar ao chat")
    : inspection.destination
      ? t("Mover para {folder}", {folder: inspection.destination.entry.name})
      : t(invalidLabels[inspection.reason]);
  const state = (inspection.destination || inspection.chatTarget) ? "move" : inspection.reason === "choose-folder" ? "waiting" : "blocked";
  const allowed = state === "waiting" ? undefined : state === "move";
  const Cue = inspection.chatTarget ? Paperclip : state === "move" ? FolderInput : state === "blocked" ? Ban : FolderSearch;
  // Keep the suffix pinned, but do not split dotted folders or simple dotfiles.
  const suffix = entry.kind === "file" ? entry.name.match(/[^./]([.][a-z0-9+_-]{1,16})$/i)?.[1] : undefined;
  const stem = suffix ? entry.name.slice(0,-suffix.length) : entry.name;
  return <DragPreview kind="explorer" point={point} label={entry.name} allowed={allowed}
    content={<div className="explorer-drag-card" data-explorer-feedback={state}>
      <div className="explorer-drag-source">
        <span className="explorer-drag-glyph"><FileGlyph name={entry.name} kind={entry.kind} /></span>
        <strong className="obscure-drag-preview-label">
          <span dir="auto">{stem}</span>
          {suffix && <span dir="ltr" className="obscure-drag-preview-ext">{suffix}</span>}
        </strong>
      </div>
      <div className="explorer-drag-destination obscure-drag-preview-detail">
        <Cue aria-hidden="true" size={13} />
        <span dir="auto">{hint}</span>
      </div>
    </div>} />;
}

export function ExplorerMoveTargetBadge() {
  return <span className="explorer-move-target-badge" aria-hidden="true"><FolderInput size={13} /></span>;
}

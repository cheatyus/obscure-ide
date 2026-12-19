import { useSyncExternalStore } from "react";
import { FolderInput } from "lucide-react";
import { useI18n } from "../i18n";
import { DragPreview } from "./DragPreview";
import type { ExplorerDrop } from "./explorer-drop";
import { FileGlyph } from "./FileIcon";

const invalidLabels = {
  "choose-folder": "Escolha uma pasta",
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
  const hint = inspection.destination
    ? t("Mover para {folder}", {folder: inspection.destination.entry.name})
    : t(invalidLabels[inspection.reason]);
  const allowed = inspection.destination ? true : inspection.reason === "choose-folder" ? undefined : false;
  return <DragPreview kind="explorer" point={point} label={entry.name}
    allowed={allowed}
    icon={<FileGlyph name={entry.name} kind={entry.kind}/>}
    detail={hint}/>;
}

export function ExplorerMoveTargetBadge() {
  return <span className="explorer-move-target-badge" aria-hidden="true"><FolderInput size={13} /></span>;
}

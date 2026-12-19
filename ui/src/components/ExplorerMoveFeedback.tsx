import { useSyncExternalStore } from "react";
import { FolderInput } from "lucide-react";
import { useI18n } from "../i18n";
import { DragPreview } from "./DragPreview";
import type { ExplorerDrop } from "./explorer-drop";
import { FileGlyph, fileStyle } from "./FileIcon";

const invalidLabels = {
  "choose-folder": "Solte sobre uma pasta",
  "same-folder": "Já está nesta pasta",
  "inside-itself": "Não pode mover uma pasta para dentro dela mesma",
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
  return <DragPreview kind="explorer" point={point} label={entry.name}
    allowed={Boolean(inspection.destination)}
    icon={<FileGlyph name={entry.name} kind={entry.kind}/>}
    detail={t(fileStyle(entry.name, entry.kind).type) + " · " + hint}/>;
}

export function ExplorerMoveTargetBadge() {
  const {t} = useI18n();
  return <span className="explorer-move-target-badge" aria-hidden="true">
    <FolderInput size={13} /><span>{t("Destino")}</span>
  </span>;
}

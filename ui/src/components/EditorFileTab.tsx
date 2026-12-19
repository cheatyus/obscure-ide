import { useI18n } from "../i18n";
import { memo } from "react";
import { X } from "lucide-react";
import { FileGlyph, fileStyle } from "./FileIcon";
import "./editor-tabs.css";

type Props = {
  id: string;
  name: string;
  selected: boolean;
  dirty: boolean;
  activate: (id: string) => void;
  close: (id: string) => void;
};

/** Keep tab repainting independent of cursor, terminal output and sibling tabs. */
export const EditorFileTab = memo(function EditorFileTab({ id, name, selected, dirty, activate, close }: Props) {
  const { t: tr } = useI18n();
  const type = tr(fileStyle(name).type);
  return <div className={"tab" + (selected ? " selected" : "") + (dirty ? " tab-dirty" : "")}>
    <button type="button" role="tab" aria-selected={selected}
      aria-description={dirty ? type + " · " + tr("Alterações não salvas") : type}
      title={name + " · " + type} onClick={() => activate(id)}>
      <FileGlyph name={name} size={16} />
      <span className="tab-label">{name}</span>
      <i className="tab-dirty-indicator" aria-hidden="true" />
    </button>
    <button type="button" className="tab-x" aria-label={tr("Fechar {name}", {name})}
      title={tr(dirty ? "Fechar (alterações não salvas)" : "Fechar aba")} onClick={() => close(id)}>
      <X size={14} strokeWidth={2.4} aria-hidden="true" />
    </button>
  </div>;
});

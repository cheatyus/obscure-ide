import {
  ArrowDownToLine, Clipboard, Copy, FilePlus2, FileText, FolderOpen, FolderPlus,
  History, LayoutGrid, LogOut, PanelTop, RotateCcw, Save, UserRoundPlus, X,
} from "lucide-react";
import type { MenuAction } from "./ContextMenu";

type Action = () => void;
type FileActions = {
  newText: Action;
  newFile: Action;
  newWindow: Action;
  profile: Action;
  openFiles: Action;
  openFolder: Action;
  openWorkspace: Action;
  openRecent: Action;
  addFolder: Action;
  save: Action;
  saveAs: Action;
  saveWorkspaceAs: Action;
  duplicateWorkspace: Action;
  copyPath: Action;
  autoSave: Action;
  revert: Action;
  closeEditor: Action;
  closeFolder: Action;
  closeWindow: Action;
  hasEditor: boolean;
  editable: boolean;
  hasPath: boolean;
  hasFolders: boolean;
  autoSaving: boolean;
  canNewWindow: boolean;
  shortcuts: Readonly<Record<"newFile" | "openFile" | "openFolder" | "save" | "saveAs" | "closeEditor", string>>;
};

export function fileCommands(a: FileActions): MenuAction[] {
  return [
    { label: "Novo", icon: FilePlus2, group: "Abrir e criar", children: [
      { label: "Novo arquivo…", icon: FilePlus2, run: a.newFile, disabled: !a.hasFolders,
        title: "Abra uma pasta para criar um arquivo nela." },
      { label: "Novo arquivo de texto", icon: FileText, key: a.shortcuts.newFile, run: a.newText },
      { label: "Nova janela", icon: PanelTop, key: "Ctrl+Shift+N", run: a.newWindow, disabled: !a.canNewWindow,
        title: "Abrir outra janela do Obscure." },
      { label: "Novo perfil…", icon: UserRoundPlus, run: a.profile },
    ] },
    { label: "Abrir", icon: FolderOpen, group: "Abrir e criar", children: [
      { label: "Abrir arquivo…", icon: FileText, key: a.shortcuts.openFile, run: a.openFiles },
      { label: "Abrir pasta…", icon: FolderOpen, key: a.shortcuts.openFolder, run: a.openFolder },
      { label: "Abrir workspace…", icon: LayoutGrid, run: a.openWorkspace },
      { label: "Abrir recente…", icon: History, run: a.openRecent },
    ] },
    { label: "Workspace", icon: LayoutGrid, group: "Abrir e criar", children: [
      { label: "Adicionar pasta…", icon: FolderPlus, run: a.addFolder },
      { label: "Salvar workspace como…", icon: Save, run: a.saveWorkspaceAs, disabled: !a.hasFolders },
      { label: "Duplicar workspace…", icon: Copy, run: a.duplicateWorkspace, disabled: !a.hasFolders },
    ] },
    { label: "Salvar", icon: Save, group: "Salvar", key: a.shortcuts.save, run: a.save, disabled: !a.editable },
    { label: "Salvar como…", icon: ArrowDownToLine, group: "Salvar", key: a.shortcuts.saveAs, run: a.saveAs, disabled: !a.editable },
    { label: "Salvamento automático", group: "Salvar", checked: a.autoSaving, run: a.autoSave },
    { label: "Reverter arquivo…", icon: RotateCcw, group: "Salvar", run: a.revert, disabled: !a.hasPath || !a.editable },
    { label: "Copiar caminho", icon: Clipboard, group: "Ações do arquivo", run: a.copyPath, disabled: !a.hasPath,
      title: "Compartilhamento local: copia o caminho, sem enviar o arquivo." },
    { label: "Fechar", icon: X, group: "Encerrar", children: [
      { label: "Fechar editor", icon: FileText, key: a.shortcuts.closeEditor, run: a.closeEditor, disabled: !a.hasEditor },
      { label: "Fechar pasta", icon: FolderOpen, run: a.closeFolder, disabled: !a.hasFolders },
      { label: "Fechar janela", icon: PanelTop, run: a.closeWindow },
      { label: "Sair", icon: LogOut, run: a.closeWindow },
    ] },
  ];
}

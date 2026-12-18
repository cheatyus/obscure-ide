export type Command = {
  label: string;
  key?: string;
  run: () => void;
  disabled?: boolean;
  why?: string;
};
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
};

export function fileCommands(a: FileActions): Command[] {
  return [
    {
      label: "Novo arquivo…",
      run: a.newFile,
      disabled: !a.hasFolders,
      why: "Abra uma pasta para criar um arquivo nela.",
    },
    { label: "Novo arquivo de texto", key: "Ctrl+N", run: a.newText },
    {
      label: "Nova janela",
      key: "Ctrl+Shift+N",
      run: a.newWindow,
      disabled: !a.canNewWindow,
      why: "O host não oferece uma nova instância.",
    },
    { label: "Novo perfil…", run: a.profile },
    { label: "Abrir arquivo…", key: "Ctrl+O", run: a.openFiles },
    { label: "Abrir pasta…", key: "Ctrl+Shift+O", run: a.openFolder },
    { label: "Abrir espaço de trabalho…", run: a.openWorkspace },
    { label: "Abrir recente…", run: a.openRecent },
    { label: "Adicionar pasta ao espaço de trabalho…", run: a.addFolder },
    { label: "Salvar", key: "Ctrl+S", run: a.save, disabled: !a.editable },
    {
      label: "Salvar como…",
      key: "Ctrl+Shift+S",
      run: a.saveAs,
      disabled: !a.editable,
    },
    {
      label: "Salvar espaço de trabalho como…",
      run: a.saveWorkspaceAs,
      disabled: !a.hasFolders,
    },
    {
      label: "Duplicar espaço de trabalho…",
      run: a.duplicateWorkspace,
      disabled: !a.hasFolders,
    },
    {
      label: "Compartilhar localmente: copiar caminho",
      run: a.copyPath,
      disabled: !a.hasPath,
      why: "Não envia nem publica o arquivo.",
    },
    {
      label: (a.autoSaving ? "☑ " : "☐ ") + "Salvamento automático",
      run: a.autoSave,
    },
    {
      label: "Reverter arquivo…",
      run: a.revert,
      disabled: !a.hasPath || !a.editable,
    },
    {
      label: "Fechar editor",
      key: "Ctrl+W",
      run: a.closeEditor,
      disabled: !a.hasEditor,
    },
    { label: "Fechar pasta", run: a.closeFolder, disabled: !a.hasFolders },
    { label: "Fechar janela", run: a.closeWindow },
    { label: "Sair", run: a.closeWindow },
  ];
}

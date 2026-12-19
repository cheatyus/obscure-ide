import { Columns2, LayoutPanelLeft, PanelBottom, PanelLeft, PanelRight, PanelTop } from "lucide-react";
import type { MenuAction } from "./components/ContextMenu";
import type { usePreferences } from "./prefs";
import { choosePanelAlignment, layoutPreset, resetWorkbenchLayout, type PanelAlignment, type WorkbenchLayout } from "./workbench-layout";
import { resetToolLayout } from "./tool-layout";

type LayoutPreferences = Pick<ReturnType<typeof usePreferences>, "ready" | "settings" | "setLayout" | "update">;
type LayoutCommand = Extract<MenuAction, {run: () => void}>;
type RunLayout = (action: () => void | Promise<void>) => () => void;

/** One tree supplies both the menu and its searchable commands. No editor or workspace state is changed here. */
export function layoutMenu(prefs: LayoutPreferences, run: RunLayout): MenuAction {
  const { layout: current } = prefs.settings;
  function position<K extends keyof WorkbenchLayout>(label: string, key: K, value: WorkbenchLayout[K],
    icon?: MenuAction["icon"]): LayoutCommand {
    const patch: Partial<WorkbenchLayout> = { [key]: value };
    return { label, icon, checked: current[key] === value, disabled: !prefs.ready,
      run: run(async () => { await prefs.setLayout(patch); }) };
  }
  function alignment(label: string, value: PanelAlignment): LayoutCommand {
    return {label, checked: current.panelAlignment === value && !["left","right"].includes(current.panelPosition),
      disabled:!prefs.ready, run:run(async()=>{await prefs.setLayout(choosePanelAlignment(current,value));})};
  }
  function preset(label: string, id: Parameters<typeof layoutPreset>[0]): MenuAction {
    return { label, disabled: !prefs.ready, group: "Modelos de disposição",
      run: run(async () => { await prefs.update(id === "default" ? resetWorkbenchLayout() : layoutPreset(id, current)); }) };
  }
  return { label: "Organizar áreas", icon: LayoutPanelLeft, group: "Layout", children: [
    { label: "Posição da barra principal", group: "Posições", icon: PanelLeft, children: [
      position("Barra principal à esquerda", "primarySide", "left", PanelLeft),
      position("Barra principal à direita", "primarySide", "right", PanelRight),
    ] },
    { label: "Posição do painel", group: "Posições", icon: PanelBottom, children: [
      position("Painel embaixo", "panelPosition", "bottom", PanelBottom),
      position("Painel no topo", "panelPosition", "top", PanelTop),
      position("Painel à esquerda", "panelPosition", "left", PanelLeft),
      position("Painel à direita", "panelPosition", "right", PanelRight),
    ] },
    { label: "Alinhamento do painel", group: "Posições", icon: Columns2, children: [
      alignment("Painel centralizado", "center"),
      alignment("Painel justificado", "justify"),
      alignment("Painel alinhado à esquerda", "left"),
      alignment("Painel alinhado à direita", "right"),
    ] },
    { label: "Posição da barra de atividades", group: "Posições", icon: Columns2, children: [
      position("Atividades na lateral", "activityPosition", "side", PanelLeft),
      position("Atividades no topo", "activityPosition", "top", PanelTop),
      position("Atividades embaixo", "activityPosition", "bottom", PanelBottom),
      position("Ocultar atividades", "activityPosition", "hidden"),
    ] },
    { label: "Barra lateral secundária", group: "Visibilidade", icon: PanelRight,
      checked: prefs.settings.secondarySidebar, disabled: !prefs.ready,
      run: run(async () => { await prefs.update({ secondarySidebar: !prefs.settings.secondarySidebar }); }) },
    { ...position("Mostrar barra de status", "statusBarVisible", !current.statusBarVisible),
      checked: current.statusBarVisible, group: "Visibilidade" },
    preset("Aplicar layout de foco", "focus"),
    preset("Aplicar layout com painel", "terminal"),
    preset("Restaurar layout padrão", "default"),
    { label: "Restaurar encaixe das ferramentas", group: "Modelos de disposição", disabled: !prefs.ready,
      run: run(async () => { await prefs.update({ toolLayout: resetToolLayout() }); }) },
  ] };
}

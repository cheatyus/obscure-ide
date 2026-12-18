const keys: Record<string, string> = {
  "editor.background": "--editor",
  "editor.foreground": "--text",
  "editor.selectionBackground": "--select",
  "sideBar.background": "--sidebar",
  "activityBar.background": "--rail",
  "tab.activeBackground": "--active-tab",
  "tab.inactiveBackground": "--tab",
  "editorLineNumber.foreground": "--gutter",
};
export function applyTheme(colors: Record<string, string> | null) {
  const s = document.documentElement.style;
  for (const [k, v] of Object.entries(keys)) {
    const c = colors?.[k];
    if (c && /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(c)) s.setProperty(v, c);
    else s.removeProperty(v);
  }
}

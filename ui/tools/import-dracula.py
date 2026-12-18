"""Import only theme colors from pinned Dracula VS Code YAML (dev-only: PyYAML)."""
from pathlib import Path
import json
import re
import sys
import yaml

class ThemeLoader(yaml.SafeLoader):
    pass

# Alpha declarations are not needed by the local adapter. No custom code or
# other theme assets are imported from the upstream project.
ThemeLoader.add_constructor("!alpha", lambda _loader, _node: None)
def color(x):
    return isinstance(x, str) and re.fullmatch(r"#[\da-f]{6}(?:[\da-f]{2})?", x, re.I)
kinds = {
    "keyword": ("keyword.control", "keyword", "storage"),
    "string": ("string",), "number": ("constant.numeric", "constant.language"),
    "comment": ("comment",), "property": ("variable.other.property", "entity.other.attribute-name"),
    "type": ("entity.name.type", "support.class", "entity.name.tag"),
    "heading": ("markup.heading", "markup.bold"), "link": ("markup.underline.link",),
    "function": ("entity.name.function", "support.function"),
}
prefix = re.compile(r"^(editor\.|editorLineNumber\.|sideBar\.|activityBar\.|tab\.|titleBar\.|statusBar\.|menu\.|list\.|panel\.|foreground$|focusBorder$|contrastBorder$|input\.|button\.|descriptionForeground$|editorWidget\.|textLink\.|errorForeground$)")
upstream = yaml.load(Path(sys.argv[1]).read_text(encoding="utf8"), Loader=ThemeLoader)
colors = {k: v for k, v in upstream["colors"].items() if prefix.match(k) and color(v)}
def token(prefs):
    for choice in prefs:
        for item in reversed(upstream["tokenColors"]):
            scope = item.get("scope", [])
            scopes = scope if isinstance(scope, list) else [scope]
            value = item["settings"].get("foreground")
            if color(value) and any(choice in [x.strip() for x in name.split(",")] for name in scopes):
                return value
for key, names in kinds.items():
    if value := token(names):
        colors["syntax." + key] = value
# The official palette designates purple as the main themed accent. The VS Code
# port does not specify a general text-link foreground, so base chrome derives it here.
colors.setdefault("textLink.foreground", "#BD93F9")
file = Path(__file__).resolve().parents[1] / "src/assets/themes/dracula.json"
file.write_text(json.dumps(dict(id="builtin:dracula", label="Dracula", mode="dark", colors=colors),
                           indent=2) + "\n", encoding="utf8")

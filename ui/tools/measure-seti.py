"""Regenerate optical bounds from the checked-in Seti font (dev only: fonttools)."""
import json
from pathlib import Path
from fontTools.ttLib import TTFont

root = Path(__file__).resolve().parents[1] / "src/assets/seti"
theme = json.loads((root / "seti-dark.json").read_text(encoding="utf-8"))
glyphs = {value[0] for value in theme["icons"].values()}
font = TTFont(root / "seti.woff")
cmap, outlines, em = font.getBestCmap(), font["glyf"], font["head"].unitsPerEm
metrics = {}
for character in sorted(glyphs):
    outline = outlines[cmap[ord(character)]]
    outline.recalcBounds(outlines)
    width, height = outline.xMax - outline.xMin, outline.yMax - outline.yMin
    metrics[character] = [
        round(value / em, 4) for value in (
            (outline.xMax + outline.xMin) / 2,
            (outline.yMax + outline.yMin) / 2,
            max(width, height),
        )
    ]
(root / "ink.json").write_text(
    json.dumps(metrics, ensure_ascii=False, separators=(",", ":")) + "\n",
    encoding="utf-8",
)

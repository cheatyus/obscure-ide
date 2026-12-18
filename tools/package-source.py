"""Generate and validate the source/bundled-frontend ZIP; excludes build caches."""
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", "node_modules", "__pycache__", ".build-venv", ".vite", ".pytest_cache", "build"}
REQUIRED = ("app/main.py", "app/requirements.txt", "ui/package-lock.json", "ui/dist/index.html", "README.md")


def main() -> int:
    for file in REQUIRED:
        if not (ROOT / file).is_file():
            raise SystemExit(f"Faltando {file}")
    version = re.search(r'^VERSION = "([0-9.]+)"$', (ROOT / "app/main.py").read_text(), re.M)[1]
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / f"Obscure Project {version}.zip"
    with ZipFile(output, "x", ZIP_DEFLATED) as archive:
        for source in sorted(ROOT.rglob("*")):
            rel = source.relative_to(ROOT)
            if (not source.is_file() or source.is_symlink() or SKIP.intersection(rel.parts)
                    or rel.parts[0] == "dist" or source.suffix in {".pyc", ".spec"}):
                continue
            archive.write(source, Path("Obscure Project") / rel)

    with ZipFile(output) as archive:
        assert archive.testzip() is None
        print(f"{output.name}: {len(archive.namelist())} arquivos, {output.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# Packaged color themes
Derived from the Microsoft Code - OSS theme extensions shipped with the local
reference checkout at `0ca9a840038e2bf4805f87f38b7dcf47fe2f4147`. See `public/notices/CODE-OSS-MIT.txt` for the upstream
license. The palettes keep supported workbench colors and syntax scope colors;
the editor does not load theme scripts, remote assets, or the VS Code runtime.
Regenerate with `node tools/import-builtin-themes.mjs /path/to/code-oss`.

## Dracula
The bundled adapter uses the [official Dracula VS Code theme](https://github.com/dracula/visual-studio-code/tree/b50e62e320906d5f57a8bf05fd6ddf23b890d6dd)
and its [published palette](https://draculatheme.com/contribute). The MIT
notice is bundled in `public/notices/DRACULA-MIT.txt`. Regenerate from the
pinned `src/dracula.yml` with `python tools/import-dracula.py /path/to/dracula.yml`
(dev-only dependency: PyYAML). The adapter never loads anything over the network in the app.

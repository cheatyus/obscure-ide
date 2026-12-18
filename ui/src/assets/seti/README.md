# Seti file icons

Local dark Seti glyphs from Code - OSS (microsoft/vscode, commit
0ca9a840038e2bf4805f87f38b7dcf47fe2f4147, extensions/theme-seti).
`seti.woff` is the original font; `seti-dark.json` is a compact derived lookup for
exact filenames, compound extensions, and language IDs. Rebuild with
`node tools/import-seti.mjs <Code - OSS checkout>`.

See `public/notices/SETI-NOTICES.txt` and `public/notices/CODE-OSS-MIT.txt`.

After importing an updated Seti font, run `python tools/measure-seti.py`
(development-only dependency: fonttools) to regenerate `ink.json`. Each tuple
stores the outline's optical center and largest dimension, in em units.

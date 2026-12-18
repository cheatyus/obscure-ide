/** Import the pinned Code - OSS dark Seti file glyphs. Run against a local checkout. */
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
const checkout = process.argv[2];
if (!checkout)
  throw Error("Usage: node tools/import-seti.mjs <Code - OSS checkout>");
const here = fileURLToPath(new URL("../", import.meta.url));
const ext = join(checkout, "extensions", "theme-seti"),
  out = join(here, "src", "assets", "seti");
const notices = join(here, "public", "notices");
const theme = JSON.parse(
  await readFile(join(ext, "icons", "vs-seti-icon-theme.json"), "utf8"),
);
const entries = {};
for (const [id, icon] of Object.entries(theme.iconDefinitions)) {
  if (id.endsWith("_light")) continue;
  const code = /^\\([a-f0-9]+)$/i.exec(icon.fontCharacter);
  const color = /^#[a-f0-9]{6}$/i.test(icon.fontColor)
    ? icon.fontColor
    : "#a2a0ad";
  if (code) entries[id] = [String.fromCodePoint(parseInt(code[1], 16)), color];
}
await mkdir(out, { recursive: true });
await mkdir(notices, { recursive: true });
await writeFile(
  join(out, "seti-dark.json"),
  JSON.stringify({
    source: theme.version,
    icons: entries,
    names: theme.fileNames,
    exts: theme.fileExtensions,
    languages: theme.languageIds,
    fallback: theme.file,
  }) + "\n",
);
await copyFile(join(ext, "icons", "seti.woff"), join(out, "seti.woff"));
await copyFile(
  join(ext, "ThirdPartyNotices.txt"),
  join(notices, "SETI-NOTICES.txt"),
);
await copyFile(
  join(checkout, "LICENSE.txt"),
  join(notices, "CODE-OSS-MIT.txt"),
);

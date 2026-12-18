import {
  Braces,
  CodeXml,
  Database,
  File,
  FileImage,
  FileText,
  FolderClosed,
  FolderCog,
  FolderGit2,
  FolderOpen,
  GitBranch,
  KeyRound,
  Link,
  Lock,
  Terminal,
} from "lucide-react";
type Style = { type: string; kind: string; color: string; mark?: string };
const byExt: Record<string, Style> = {
  json: { type: "JSON", kind: "braces", color: "gold" },
  jsonc: { type: "JSON com comentários", kind: "braces", color: "gold" },
  js: { type: "JavaScript", kind: "mark", color: "gold", mark: "JS" },
  mjs: { type: "JavaScript", kind: "mark", color: "gold", mark: "JS" },
  cjs: { type: "JavaScript", kind: "mark", color: "gold", mark: "JS" },
  jsx: { type: "React JavaScript", kind: "mark", color: "sky", mark: "⚛" },
  ts: { type: "TypeScript", kind: "mark", color: "sky", mark: "TS" },
  tsx: { type: "React TypeScript", kind: "mark", color: "sky", mark: "⚛" },
  cs: { type: "C#", kind: "mark", color: "orchid", mark: "C#" },
  c: { type: "C", kind: "mark", color: "sky", mark: "C" },
  h: { type: "Cabeçalho C", kind: "mark", color: "sky", mark: "H" },
  cpp: { type: "C++", kind: "mark", color: "indigo", mark: "C+" },
  cxx: { type: "C++", kind: "mark", color: "indigo", mark: "C+" },
  cc: { type: "C++", kind: "mark", color: "indigo", mark: "C+" },
  hpp: { type: "Cabeçalho C++", kind: "mark", color: "indigo", mark: "H+" },
  py: { type: "Python", kind: "mark", color: "gold", mark: "Py" },
  pyw: { type: "Python", kind: "mark", color: "gold", mark: "Py" },
  rs: { type: "Rust", kind: "mark", color: "copper", mark: "Rs" },
  java: { type: "Java", kind: "mark", color: "rose", mark: "Jv" },
  sql: { type: "SQL", kind: "database", color: "rose" },
  ps1: { type: "PowerShell", kind: "terminal", color: "sky" },
  psm1: { type: "PowerShell", kind: "terminal", color: "sky" },
  psd1: { type: "PowerShell", kind: "terminal", color: "sky" },
  cmd: { type: "CMD", kind: "terminal", color: "teal" },
  bat: { type: "Batch", kind: "terminal", color: "teal" },
  md: { type: "Markdown", kind: "text", color: "orchid" },
  markdown: { type: "Markdown", kind: "text", color: "orchid" },
  mdown: { type: "Markdown", kind: "text", color: "orchid" },
  txt: { type: "Texto", kind: "text", color: "neutral" },
  png: { type: "Imagem PNG", kind: "image", color: "teal" },
  jpg: { type: "Imagem JPEG", kind: "image", color: "teal" },
  jpeg: { type: "Imagem JPEG", kind: "image", color: "teal" },
  webp: { type: "Imagem WebP", kind: "image", color: "teal" },
  gif: { type: "Imagem GIF", kind: "image", color: "teal" },
  xml: { type: "XML", kind: "code", color: "copper" },
  html: { type: "HTML", kind: "code", color: "copper" },
  svg: { type: "SVG (código)", kind: "code", color: "copper" },
  css: { type: "CSS", kind: "mark", color: "indigo", mark: "#" },
  yml: { type: "YAML", kind: "mark", color: "rose", mark: "Y" },
  yaml: { type: "YAML", kind: "mark", color: "rose", mark: "Y" },
  toml: { type: "TOML", kind: "mark", color: "teal", mark: "T" },
};
export function fileStyle(name: string, kind = "file"): Style {
  const lower = name.toLowerCase();
  if (kind === "link")
    return { type: "Link não seguido", kind: "link", color: "neutral" };
  if (kind === "dir") {
    if (lower === ".git")
      return { type: "Pasta Git", kind: "git-folder", color: "copper" };
    if (lower === ".firebase")
      return { type: "Pasta Firebase", kind: "config-folder", color: "gold" };
    if (lower.startsWith("."))
      return {
        type: "Pasta de configuração",
        kind: "config-folder",
        color: "orchid",
      };
    return { type: "Pasta", kind: "folder", color: "neutral" };
  }
  if (lower === ".env" || lower.startsWith(".env."))
    return { type: "Variáveis de ambiente", kind: "key", color: "gold" };
  if ([".gitignore", ".gitattributes", ".gitmodules"].includes(lower))
    return { type: "Configuração Git", kind: "git", color: "copper" };
  if (lower === "readme") return byExt.md;
  if (lower.endsWith(".lock") || lower.endsWith("-lock.json"))
    return {
      type: "Arquivo de versões travadas",
      kind: "lock",
      color: "neutral",
    };
  return (
    byExt[lower.split(".").pop() || ""] || {
      type: "Arquivo",
      kind: "file",
      color: "neutral",
    }
  );
}
const glyphs = {
  braces: Braces,
  code: CodeXml,
  database: Database,
  terminal: Terminal,
  text: FileText,
  image: FileImage,
  key: KeyRound,
  git: GitBranch,
  lock: Lock,
  link: Link,
  "git-folder": FolderGit2,
  "config-folder": FolderCog,
  file: File,
} as const;
export function FileGlyph({
  name,
  size = 15,
  kind = "file",
  expanded = false,
}: {
  name: string;
  size?: number;
  kind?: string;
  expanded?: boolean;
}) {
  const style = fileStyle(name, kind),
    Icon =
      style.kind === "folder"
        ? expanded
          ? FolderOpen
          : FolderClosed
        : glyphs[style.kind as keyof typeof glyphs] || File;
  return (
    <span
      className={"file-icon ic-" + style.color}
      style={{ width: size, height: size }}
      aria-hidden="true"
      title={style.type}
      data-file-type={style.type}
    >
      {style.mark ? (
        <span className="file-mark">{style.mark}</span>
      ) : (
        <Icon size={size} />
      )}
    </span>
  );
}

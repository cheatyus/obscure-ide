import type { CSSProperties } from "react";
import {
  AppWindow,
  Box,
  Boxes,
  FolderClosed,
  FolderCog,
  FolderGit2,
  FolderOpen,
  Link,
  ListFilter,
  SquareCode,
  type LucideIcon,
} from "lucide-react";
import seti from "../assets/seti/seti-dark.json";
import ink from "../assets/seti/ink.json";
import "./file-icons.css";

type Glyph = readonly [character: string, color: string];
type Kind = "seti" | "file-vector" | "file-badge" | "folder" | "config-folder" | "git-folder" | "link";
type Style = {
  type: string;
  kind: Kind;
  glyph?: Glyph;
  icon?: LucideIcon;
  initials?: { text: string; frame?: boolean };
  color?: string;
};

const { names, exts, languages, icons } = seti as {
  names: Record<string, string>;
  exts: Record<string, string>;
  languages: Record<string, string>;
  icons: Record<string, readonly string[]>;
};

const known: Record<string, [type: string, language: string]> = {
  json: ["JSON", "json"],
  jsonc: ["JSON com comentários", "jsonc"],
  js: ["JavaScript", "javascript"],
  mjs: ["JavaScript", "javascript"],
  cjs: ["JavaScript", "javascript"],
  jsx: ["React JavaScript", "javascriptreact"],
  ts: ["TypeScript", "typescript"],
  mts: ["TypeScript", "typescript"],
  cts: ["TypeScript", "typescript"],
  tsx: ["React TypeScript", "typescriptreact"],
  cs: ["C#", "csharp"],
  c: ["C", "c"],
  h: ["Cabeçalho C", "c"],
  cpp: ["C++", "cpp"],
  "c++": ["C++", "cpp"],
  cp: ["C++", "cpp"],
  cxx: ["C++", "cpp"],
  cc: ["C++", "cpp"],
  ixx: ["C++", "cpp"],
  cppm: ["C++", "cpp"],
  hh: ["Cabeçalho C++", "cpp"],
  hpp: ["Cabeçalho C++", "cpp"],
  hxx: ["Cabeçalho C++", "cpp"],
  "h++": ["Cabeçalho C++", "cpp"],
  inl: ["Cabeçalho C++", "cpp"],
  ipp: ["Cabeçalho C++", "cpp"],
  tpp: ["Cabeçalho C++", "cpp"],
  py: ["Python", "python"],
  pyw: ["Python", "python"],
  rs: ["Rust", "rust"],
  java: ["Java", "java"],
  sql: ["SQL", "sql"],
  ps1: ["PowerShell", "powershell"],
  psm1: ["PowerShell", "powershell"],
  psd1: ["PowerShell", "powershell"],
  cmd: ["CMD", "bat"],
  bat: ["Batch", "bat"],
  md: ["Markdown", "markdown"],
  markdown: ["Markdown", "markdown"],
  mdown: ["Markdown", "markdown"],
  txt: ["Texto", ""],
  png: ["Imagem PNG", ""],
  jpg: ["Imagem JPEG", ""],
  jpeg: ["Imagem JPEG", ""],
  webp: ["Imagem WebP", ""],
  gif: ["Imagem GIF", ""],
  xml: ["XML", "xml"],
  html: ["HTML", "html"],
  svg: ["SVG (código)", "xml"],
  css: ["CSS", "css"],
  yml: ["YAML", "yaml"],
  yaml: ["YAML", "yaml"],
  toml: ["TOML", ""],
  go: ["Go", "go"],
  php: ["PHP", "php"],
  rb: ["Ruby", "ruby"],
};

const exactLocal: Record<string, [label: string, id: string]> = {
  ".gitignore": ["Configuração Git", "_git"],
  ".gitattributes": ["Configuração Git", "_git"],
  ".gitmodules": ["Configuração Git", "_git"],
  ".firebaserc": ["Configuração Firebase", "_firebase"],
  "firebase.json": ["Configuração Firebase", "_firebase"],
  "tsconfig.json": ["Configuração TypeScript", "_tsconfig"],
  "package.json": ["Pacote npm", "_npm"],
  dockerfile: ["Dockerfile", "_docker"],
  readme: ["Markdown", "_info"],
  "readme.md": ["Markdown", "_info"],
};

const own = <T,>(object: Record<string, T>, key: string): T | undefined =>
  Object.prototype.hasOwnProperty.call(object, key) ? object[key] : undefined;

function glyph(id: string): Glyph {
  const pair = own(icons, id) || icons[seti.fallback];
  return [pair[0], pair[1]];
}

const solution = { type: "Solução do Visual Studio", kind: "file-vector", icon: Boxes, color: "#ab94ed" } as const;
const specialFileStyles: Record<string, Style> = {
  sln: solution,
  slnx: solution,
  vcxproj: { type: "Projeto C++", kind: "file-vector", icon: SquareCode, color: "#75bae9" },
  "vcxproj.filters": { type: "Filtros do projeto C++", kind: "file-vector", icon: ListFilter, color: "#7bbdcb" },
  csproj: { type: "Projeto C#", kind: "seti", glyph: glyph("_c-sharp") },
  fsproj: { type: "Projeto F#", kind: "seti", glyph: glyph("_f-sharp") },
  vbproj: { type: "Projeto Visual Basic", kind: "file-badge", initials: { text: "VB", frame: true }, color: "#98b7f5" },
  vb: { type: "Visual Basic", kind: "file-badge", initials: { text: "VB" }, color: "#98b7f5" },
  exe: { type: "Executável do Windows", kind: "file-vector", icon: AppWindow, color: "#8cbcea" },
  // The extension also belongs to Wavefront meshes; no COFF or text claim.
  obj: { type: "Arquivo .obj", kind: "file-vector", icon: Box, color: "#a6acbe" },
};

export function fileStyle(name: string, kind = "file"): Style {
  const lower = name.toLowerCase();
  if (kind === "link")
    return { type: "Link não seguido", kind: "link", color: "#a2a0ad" };
  if (kind === "dir") {
    if (lower === ".git")
      return { type: "Pasta Git", kind: "git-folder", color: "#e5a781" };
    if (lower === ".firebase")
      return {
        type: "Pasta Firebase",
        kind: "config-folder",
        color: "#dbbd80",
      };
    if (lower.startsWith("."))
      return {
        type: "Pasta de configuração",
        kind: "config-folder",
        color: "#c4aae7",
      };
    return { type: "Pasta", kind: "folder", color: "#a6a9b8" };
  }
  if (lower === ".env" || lower.startsWith(".env."))
    return {
      type: "Variáveis de ambiente",
      kind: "seti",
      glyph: glyph("_config"),
    };

  const parts = lower.split(".");
  const ext = parts.at(-1) || "";
  const special = own(specialFileStyles, parts.slice(-2).join(".")) || own(specialFileStyles, ext);
  if (special) return special;
  const [type, lang] = own(known, ext) || ["Arquivo", ""];
  const exact = own(exactLocal, lower);
  if (exact) return { type: exact[0], kind: "seti", glyph: glyph(exact[1]) };

  let resolved = own(names, lower);
  // Seti mixes filenames, compound suffixes (example.test.tsx), and language IDs.
  if (!resolved) {
    for (let i = 1; i < parts.length; i++) {
      resolved = own(exts, parts.slice(i).join("."));
      if (resolved) break;
    }
  }
  if (!resolved && (lower.endsWith(".lock") || lower.endsWith("-lock.json")))
    return {
      type: "Arquivo de versões travadas",
      kind: "seti",
      glyph: glyph("_lock"),
    };

  return {
    type,
    kind: "seti",
    glyph: glyph(resolved || own(languages, lang) || seti.fallback),
  };
}

export function FileGlyph({
  name,
  size = 20,
  kind = "file",
  expanded = false,
}: {
  name: string;
  size?: number;
  kind?: string;
  expanded?: boolean;
}) {
  const style = fileStyle(name, kind);
  const Vector = style.icon || (
    style.kind === "link"
      ? Link
      : style.kind === "git-folder"
        ? FolderGit2
        : style.kind === "config-folder"
          ? FolderCog
          : expanded
            ? FolderOpen
            : FolderClosed);

  const mark = style.glyph?.[0];
  const [centerX, centerY, box] =
    (mark && own(ink, mark)) || [0.5, 0.5, 0.7];
  const fontSize = Math.min(26, 15 / box);
  const vectorSize = Math.round(size * 0.75);

  return (
    <span
      className="file-icon"
      style={{
        width: size,
        height: size,
        color: style.glyph?.[1] || style.color,
        "--file-pigment": style.glyph?.[1] || style.color,
      } as CSSProperties}
      aria-hidden="true"
      data-icon-kind={style.kind}
      data-file-type={style.type}
    >
      {style.glyph ? (
        <svg className="file-icon-viewport" viewBox="0 0 20 20" aria-hidden="true">
          <text
            className="seti-glyph"
            fontSize={fontSize}
            x={10 - centerX * fontSize}
            y={10 + centerY * fontSize}
            style={{
              color: "var(--file-ink, color-mix(in srgb, var(--file-pigment) 78%, #e7e7ec))",
            }}
          >
            {mark}
          </text>
        </svg>
      ) : style.initials ? (
        <svg className="file-icon-viewport file-icon-initials" viewBox="0 0 20 20" aria-hidden="true">
          {style.initials.frame && <rect x="2.5" y="3.5" width="15" height="13" rx="2" fill="none" stroke="currentColor"/>}
          <text x="10" y="10.25" textAnchor="middle" dominantBaseline="central"
            fontSize={style.initials.frame ? 8 : 10}>{style.initials.text}</text>
        </svg>
      ) : (
        <Vector size={vectorSize} />
      )}
    </span>
  );
}

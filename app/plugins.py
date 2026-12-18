"""Import/export data-only editor extensions. Nothing is extracted or executed."""
from __future__ import annotations

import json
import os
import posixpath
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED

FORMAT = "obscure-plugin/1"
RESOURCE = 2 * 1024 * 1024
BUDGET = 6 * 1024 * 1024
ZIP_LIMIT = 16 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z", re.ASCII)
COLOR = re.compile(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?\Z", re.ASCII)
KEY = re.compile(r"[a-zA-Z][a-zA-Z0-9._-]{0,127}\Z", re.ASCII)
JSONC = re.compile(r'("(?:\\.|[^"\\])*")|(/\*[\s\S]*?\*/|//[^\n\r]*)')
COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')


def obj(value):
    if not isinstance(value, dict):
        raise ValueError("Era esperado um objeto JSON.")
    return value


def array(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("Lista inválida ou grande demais.")
    return value


def string(value, limit, multiline=False):
    if not isinstance(value, str) or not value or len(value) > limit:
        raise ValueError("Campo de texto inválido ou grande demais.")
    if any(ord(c) < 32 and (not multiline or c not in '\n\r\t') for c in value) or re.search(r'[\ud800-\udfff]', value):
        raise ValueError("Caracteres de controle inválidos.")
    return value


def parse(data, comments=False):
    try:
        text = data.decode("utf-8-sig")
        if comments:
            text = JSONC.sub(lambda m: m[1] if m[1] is not None else " ", text)
            text = COMMA.sub(lambda m: m[1] or "", text)
        return obj(json.loads(text))
    except (UnicodeError, RecursionError, json.JSONDecodeError) as e:
        raise ValueError("JSON inválido na extensão.") from e


def normalize(plugin):
    p = obj(plugin)
    ident = string(p.get("id"), 128)
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10))}
    if not ID.fullmatch(ident) or ident.endswith(".") or ident.split(".")[0].upper() in reserved:
        raise ValueError("Identificador inválido.")
    out = {"id": ident, "name": string(p.get("name"), 160), "themes": {}, "snippets": []}
    themes = obj(p.get("themes", {}))
    if len(themes) > 48:
        raise ValueError("Temas demais.")
    for label, colors in themes.items():
        colors = obj(colors)
        if len(colors) > 4096:
            raise ValueError("Paleta grande demais.")
        allowed = {k: v[:7] for k, v in colors.items()
                   if isinstance(k, str) and KEY.fullmatch(k) and isinstance(v, str) and COLOR.fullmatch(v)}
        if allowed:
            out["themes"][string(label, 160)] = allowed
    char_count = 0
    for s in array(p.get("snippets", []), 2048):
        s = obj(s)
        body = s.get("body")
        char_count += len(body) if isinstance(body, str) else 0
        if char_count > BUDGET:
            raise ValueError("Conteúdo convertido grande demais.")
        out["snippets"].append({"name": string(s.get("name"), 160), "prefix": string(s.get("prefix"), 160),
                                "body": string(s.get("body"), 65536, True),
                                "language": string(s.get("language", "*"), 160)})
    if not out["themes"] and not out["snippets"]:
        raise ValueError("Nenhum tema ou snippet declarativo compatível.")
    # Bound the canonical payload as well, e.g. repeated contributions to one file.
    if len(json.dumps(out, ensure_ascii=False).encode("utf8")) > BUDGET:
        raise ValueError("Conteúdo convertido grande demais.")
    return out


def resolve(base, ref):
    ref = string(ref, 512)
    if ref.startswith("/") or "\\" in ref or ":" in ref:
        raise ValueError("Caminho de recurso inválido.")
    name = posixpath.normpath(posixpath.join(base, ref))
    if not name.startswith("extension/") or not name.lower().endswith((".json", ".jsonc", ".code-snippets")):
        raise ValueError("Recurso não permitido.")
    return name


def from_vsix(z):
    infos = z.infolist()
    if len(infos) > 2048 or sum(i.file_size for i in infos) > 96 * 1024 * 1024:
        raise ValueError("Pacote VSIX grande demais.")
    seen = set()
    for i in infos:
        name = i.filename.rstrip("/")
        if (not name or i.filename in seen or "\\" in name or ":" in name or
                any(s in ("", ".", "..") for s in name.split("/"))):
            raise ValueError("Caminho inválido ou duplicado no pacote.")
        seen.add(i.filename)
    remaining = BUDGET

    def read(name):
        nonlocal remaining
        if name not in seen:
            raise ValueError("Recurso declarado ausente no pacote.")
        info = z.getinfo(name)
        if info.flag_bits & 1 or info.compress_type not in (ZIP_DEFLATED, ZIP_STORED):
            raise ValueError("Compactação ou criptografia não suportada.")
        if info.file_size > min(RESOURCE, remaining) or (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError("Recurso excessivo ou link simbólico.")
        with z.open(info) as fp:
            data = fp.read(min(RESOURCE, remaining) + 1)
        if len(data) > min(RESOURCE, remaining) or len(data) != info.file_size:
            raise ValueError("Recurso inválido.")
        remaining -= len(data)
        return parse(data, True)

    manifest = read("extension/package.json")
    name = string(manifest.get("name"), 100)
    publisher = string(manifest.get("publisher", "local"), 100)
    result = {"id": publisher + "." + name, "name": manifest.get("displayName", name),
              "themes": {}, "snippets": []}
    con = obj(manifest.get("contributes", {}))

    def palette(path, parents=()):
        if path in parents or len(parents) >= 6:
            raise ValueError("Inclusão de temas circular ou profunda demais.")
        theme = read(path)
        out = {}
        if "include" in theme:
            out.update(palette(resolve(posixpath.dirname(path), theme["include"]), (*parents, path)))
        out.update(obj(theme.get("colors", {})))
        return out

    for t in array(con.get("themes", []), 48):
        t = obj(t)
        path = resolve("extension", t.get("path"))
        label = string(t.get("label", posixpath.basename(path)), 160)
        result["themes"][label] = palette(path)
    for contribution in array(con.get("snippets", []), 128):
        contribution = obj(contribution)
        data = read(resolve("extension", contribution.get("path")))
        for label, row in data.items():
            if not isinstance(row, dict) or "body" not in row or "prefix" not in row:
                continue
            body = row["body"]
            if isinstance(body, list):
                if len(body) > 4096 or not all(isinstance(line, str) for line in body):
                    raise ValueError("Linhas inválidas no snippet.")
                body = "\n".join(body)
            body = string(body, 65536, True)
            prefixes = row["prefix"]
            if not isinstance(prefixes, list):
                prefixes = [prefixes]
            for prefix in array(prefixes, 16):
                result["snippets"].append({"name": label, "prefix": prefix, "body": body,
                                           "language": contribution.get("language", row.get("scope", "*"))})
                if len(result["snippets"]) > 2048:
                    raise ValueError("Snippets demais.")
    return normalize(result)


def load_plugin(path):
    """Read an official-format data-only VSIX subset, or an Obscure JSON package."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("Selecione um arquivo de extensão.")
    if path.suffix.lower() == ".vsix":
        if path.stat().st_size > ZIP_LIMIT:
            raise ValueError("VSIX acima do limite de 16 MiB.")
        try:
            with ZipFile(path) as z:
                return from_vsix(z)
        except (BadZipFile, EOFError, RuntimeError) as e:
            raise ValueError("VSIX inválido ou não compatível.") from e
    if path.suffix.lower() not in (".json", ".obscure-plugin"):
        raise ValueError("Selecione um .vsix, .obscure-plugin ou .json.")
    with path.open("rb") as fp:
        data = fp.read(BUDGET + 1)
    if len(data) > BUDGET:
        raise ValueError("Extensão acima do limite.")
    p = parse(data)
    if p.get("format") != FORMAT:
        raise ValueError("Formato de extensão Obscure desconhecido.")
    return normalize(p)


def export_plugin(plugin, path):
    """Export only the normalized declarative data as JSON, atomically."""
    target = Path(path)
    if target.suffix.lower() not in (".obscure-plugin", ".json"):
        raise ValueError("A extensão de saída deve ser .obscure-plugin ou .json.")
    out = {"format": FORMAT, **normalize(plugin)}
    data = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > BUDGET:
        raise ValueError("Conteúdo convertido grande demais.")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(data)
        os.replace(tmp, target)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

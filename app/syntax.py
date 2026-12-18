"""Pure, lightweight syntax detection for source and markup files."""
from __future__ import annotations

from io import StringIO
import keyword
import re
import token
import tokenize


SYNTAX = {"comment": "#6a9955", "string": "#ce9178", "keyword": "#569cd6", "number": "#b5cea8"}

def python_tokens(text: str):
    try:
        for entry in tokenize.generate_tokens(StringIO(text).readline):
            tag = {tokenize.COMMENT: "comment", token.STRING: "string", token.NUMBER: "number"}.get(entry.type)
            if entry.type == token.NAME and keyword.iskeyword(entry.string):
                tag = "keyword"
            if tag:
                yield tag, entry.start, entry.end
    except (tokenize.TokenError, SyntaxError):
        pass


GENERIC = re.compile(
    r'(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)|'
    r'(?P<string>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`)|'
    r'(?P<keyword>\b(?:async|await|break|case|class|const|continue|default|else|enum|export|false|fn|for|function|if|impl|import|let|match|mod|mut|null|pub|return|struct|switch|trait|true|type|use|var|while)\b)|'
    r'(?P<number>\b(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)\b)'
)
GENERIC_TYPES = {".js", ".jsx", ".ts", ".tsx", ".json", ".jsonc", ".rs", ".java", ".cs", ".c", ".cpp", ".h", ".go", ".rt"}


MARKDOWN = re.compile(r"(?P<keyword>^ {0,3}#{1,6}(?=[ \t])[^\n]*)|(?P<string>`[^`\n]*`)|(?P<number>^\s*[-*+]\s+)", re.M)
XML = re.compile(r'(?P<comment><!--[\s\S]*?-->)|(?P<string>"[^"]*"|\'[^\']*\')|(?P<keyword></?[\w:.-]+|<\?[\w:.-]+|/?>)')
def source_kind(path):
    if path is None:
        return "Texto"
    ext = path.suffix.lower()
    if ext in (".md", ".markdown", ".mdown") or path.name.lower() == "readme":
        return "Markdown"
    return {".xml":"XML", ".xsd":"XML", ".svg":"XML", ".html":"HTML", ".htm":"HTML",
            ".json":"JSON", ".jsonc":"JSONC", ".js":"JavaScript", ".jsx":"JSX", ".mjs":"JavaScript",
            ".cjs":"JavaScript", ".ts":"TypeScript", ".py":"Python", ".pyw":"Python",
            ".rt":"Rattle", ".rs":"Rust"}.get(ext, ext[1:].upper() or "Texto")


def syntax_pattern(path):
    language = source_kind(path)
    if language == "Markdown":
        return MARKDOWN
    if language in ("XML", "HTML"):
        return XML
    if path is not None and (path.suffix.lower() in GENERIC_TYPES or language == "JavaScript"):
        return GENERIC
    return None

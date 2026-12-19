"""Pure, lightweight syntax detection for source and markup files."""
from __future__ import annotations

from io import StringIO
import keyword
import re
import token
import tokenize


SYNTAX = {"comment": "#6a9955", "string": "#ce9178", "keyword": "#569cd6", "number": "#b5cea8", "variable": "#9cdcfe"}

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
CPP_SOURCE_SUFFIXES = frozenset({".cpp", ".cc", ".cxx", ".c++", ".cp", ".ixx", ".cppm"})
CPP_HEADER_SUFFIXES = frozenset({".hh", ".hpp", ".hxx", ".h++", ".inl", ".ipp", ".tpp"})
C_FAMILY_SUFFIXES = CPP_SOURCE_SUFFIXES | CPP_HEADER_SUFFIXES | {".c", ".h"}
GENERIC_TYPES = {".js", ".jsx", ".ts", ".tsx", ".json", ".jsonc", ".rs", ".java", ".cs", ".go", ".rt"} | C_FAMILY_SUFFIXES


MARKDOWN = re.compile(r"(?P<keyword>^ {0,3}#{1,6}(?=[ \t])[^\n]*)|(?P<string>`[^`\n]*`)|(?P<number>^\s*[-*+]\s+)", re.M)
XML = re.compile(r'(?P<comment><!--[\s\S]*?-->)|(?P<string>"[^"]*"|\'[^\']*\')|(?P<keyword></?[\w:.-]+|<\?[\w:.-]+|/?>)')

BATCH = re.compile(
    r'(?P<comment>^[ \t]*@?(?:rem(?:[ \t]|$)|::)[^\n]*)|'
    r'(?P<string>"[^"\n]*")|'
    r'(?P<variable>%~[a-z]*\d|%\d|%[\w()]+%|![\w()]+!)|'
    r'(?P<keyword>\b(?:call|cd|cls|copy|echo|endlocal|exit|for|goto|if|pause|set|setlocal|start)\b)|'
    r'(?P<number>\b\d+\b)',
    re.I | re.M,
)
POWERSHELL = re.compile(
    r'(?P<comment><#[\s\S]*?#>|\#[^\n]*)|'
    r"""(?P<string>"(?:`[^\n]|[^"`\n])*"|'(?:''|[^'\n])*')|"""
    r'(?P<variable>\$\{[^}\n]+\}|\$[\w:]+)|'
    r'(?P<keyword>\b(?:begin|break|catch|class|continue|data|do|else|elseif|end|filter|finally|'
    r'for|foreach|function|if|in|param|process|return|switch|throw|trap|try|using|while|'
    r'(?:add|clear|compare|copy|convertto|export|format|get|import|invoke|join|move|new|'
    r'read|remove|rename|select|set|sort|split|start|stop|test|write)-[\w]+)\b)|'
    r'(?P<number>\b(?:0x[\da-f]+|\d+(?:\.\d+)?)\b)',
    re.I,
)
POSTSCRIPT = re.compile(
    r'(?P<comment>%[^\n]*)|(?P<string>\((?:\\.|[^()\\])*\))|'
    r'(?P<keyword>/[^\s()<>{}\[\]/%]+|\b(?:def|moveto|lineto|show|stroke|fill|showpage)\b)|'
    r'(?P<number>\b\d+(?:\.\d+)?\b)'
)


def source_kind(path):
    if path is None:
        return "Texto"
    ext = path.suffix.lower()
    name = path.name.lower()
    if ext in (".md", ".markdown", ".mdown") or name == "readme":
        return "Markdown"
    if ext in C_FAMILY_SUFFIXES:
        return "C" if ext == ".c" else "C/C++" if ext == ".h" else "C++"
    exact = {"dockerfile":"Dockerfile", "containerfile":"Dockerfile", "cmakelists.txt":"CMake",
             "cargo.lock":"TOML", "gemfile":"Ruby", "rakefile":"Ruby",
             ".bashrc":"Shell", ".bash_profile":"Shell", ".zshrc":"Shell", ".profile":"Shell"}
    if name in exact:
        return exact[name]
    if name.endswith(".vcxproj.filters"):
        return "XML"
    return {".xml":"XML", ".xsd":"XML", ".xhtml":"XML", ".svg":"XML", ".xaml":"XML",
            ".slnx":"XML", ".vcxproj":"XML", ".csproj":"XML", ".vbproj":"XML", ".props":"XML", ".targets":"XML",
            ".html":"HTML", ".htm":"HTML", ".css":"CSS", ".scss":"SCSS", ".less":"Less",
            ".json":"JSON", ".jsonc":"JSONC", ".js":"JavaScript", ".jsx":"JSX", ".mjs":"JavaScript",
            ".cjs":"JavaScript", ".ts":"TypeScript", ".mts":"TypeScript", ".cts":"TypeScript", ".tsx":"TSX",
            ".py":"Python", ".pyw":"Python", ".cs":"C#", ".csx":"C#", ".vb":"Visual Basic",
            ".rt":"Rattle", ".rs":"Rust", ".java":"Java", ".lua":"Lua", ".go":"Go",
            ".rb":"Ruby", ".rake":"Ruby", ".gemspec":"Ruby", ".php":"PHP", ".phtml":"PHP",
            ".sql":"SQL", ".psql":"PostgreSQL", ".sh":"Shell", ".bash":"Shell", ".zsh":"Shell",
            ".yaml":"YAML", ".yml":"YAML", ".toml":"TOML", ".properties":"Properties", ".ini":"Properties",
            ".cmake":"CMake", ".cmd":"CMD", ".bat":"CMD",
            ".ps1":"PowerShell", ".psm1":"PowerShell", ".psd1":"PowerShell",
            ".ps":"PostScript", ".psi":"Texto"}.get(ext, ext[1:].upper() or "Texto")


def syntax_pattern(path):
    language = source_kind(path)
    if language == "CMD":
        return BATCH
    if language == "PowerShell":
        return POWERSHELL
    if language == "PostScript":
        return POSTSCRIPT
    if language == "Markdown":
        return MARKDOWN
    if language in ("XML", "HTML"):
        return XML
    if path is not None and (path.suffix.lower() in GENERIC_TYPES or language == "JavaScript"):
        return GENERIC
    return None

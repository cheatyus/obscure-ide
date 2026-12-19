"""Conservative startup choices for shared Visual Studio C++ solution files.

This reader never evaluates MSBuild, follows .suo/.user/.slnLaunch files,
guesses an executable, or returns a filesystem grant for the web UI.
"""
from __future__ import annotations

import codecs
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
import unicodedata
import xml.etree.ElementTree as ET

from msbuild_game import GameConfiguration, _MATCH_PAIR, _part_ok, _within, game_configurations
from preview import open_regular_readonly


_VC = "8bc9ceb8-8b4a-11d0-8d11-00a0c91bc942"
_GUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_PROJECT = re.compile(r'Project\("\{(' + _GUID + r')\}"\)\s*=\s*"[^"]*",\s*"([^"]+)",\s*"\{(' + _GUID + r')\}"')
_SECTION = re.compile(r"GlobalSection\(([^()]+)\)\s*=\s*(preSolution|postSolution)")
_MAPPING = re.compile(r"\{(" + _GUID + r")\}\.(.+)\.(ActiveCfg|Build\.0)", re.I)
_HEADER = re.compile(r"Microsoft Visual Studio Solution File, Format Version [0-9]{1,2}\.[0-9]{2}")
_MAX_SOLUTION = 1024 * 1024
_MAX_PROJECT = 512 * 1024
_MAX_CPP_PROJECTS = 64
_MAX_CPP_BYTES = 8 * 1024 * 1024
_MAX_PAIRS = 128


@dataclass(frozen=True)
class StartupConfiguration:
    configuration: str
    platform: str
    project_configuration: GameConfiguration


@dataclass(frozen=True)
class StartupProject:
    project: Path
    name: str
    configurations: tuple[StartupConfiguration, ...]
    preferred: bool = False


@dataclass(frozen=True)
class _Member:
    path: Path
    mappings: tuple[tuple[tuple[str, str], tuple[str, str]], ...]
    preferred: bool = False


def _read_text(path, limit):
    with open_regular_readonly(path) as (file, size):
        if not 0 < size <= limit:
            raise ValueError
        raw = file.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError
    encoding = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    text = raw.decode(encoding)
    if "\0" in text or "<!doctype" in text.casefold() or "<!entity" in text.casefold():
        raise ValueError
    return text


def _clean(value, limit=128):
    return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value))


def _pair(value):
    parts = tuple(item.strip() for item in value.split("|"))
    if len(parts) != 2 or not all(_clean(item) for item in parts):
        raise ValueError
    return parts


def _key(pair):
    return tuple(item.casefold() for item in pair)


def _relative_project(base, raw, root):
    if not _clean(raw, 4096) or raw.startswith(("/", "\\")):
        return None
    path = PureWindowsPath(raw)
    if path.drive or path.root or not path.parts or path.suffix.casefold() != ".vcxproj":
        return None
    parent = base
    rest = path.parts
    # A nested solution may reference ../Game/Game.vcxproj; only walk its
    # existing, granted ancestry and never collapse a child dir or link.
    while rest and rest[0] == "..":
        if parent == root or not parent.is_relative_to(root):
            return None
        parent, rest = parent.parent, rest[1:]
    if not rest or not all(_part_ok(part) for part in rest):
        return None
    candidate = parent.joinpath(*rest)
    return candidate if _within(candidate, root) and candidate.is_file() else None


def _classic(solution, root, source, *, configurations_only=False):
    lines = (line.strip() for line in source.splitlines())
    header = next((line for line in lines if line), "")
    if not _HEADER.fullmatch(header):
        raise ValueError
    projects, sections = {}, {}
    global_started = global_ended = project_open = False
    section = None
    names = {"SolutionConfigurationPlatforms", "ProjectConfigurationPlatforms"}
    for line in lines:
        if not line or line.startswith("#"):
            continue
        if not global_started:
            if project_open:
                if line == "EndProject":
                    project_open = False
                elif line == "Global" or line.startswith("Project("):
                    raise ValueError
                continue
            if line.startswith("Project("):
                match = _PROJECT.fullmatch(line)
                if match is None:
                    raise ValueError
                type_id, file, project_id = match.groups()
                project_id = project_id.casefold()
                if project_id in projects:
                    raise ValueError
                projects[project_id] = file if type_id.casefold() == _VC else None
                project_open = True
            elif line == "Global":
                global_started = True
            continue
        if global_ended:
            raise ValueError
        if section is not None:
            if line == "EndGlobalSection":
                section = None
            elif line.startswith("GlobalSection(") or line == "EndGlobal":
                raise ValueError
            elif section in names:
                sections[section].append(line)
        elif line == "EndGlobal":
            global_ended = True
        elif (match := _SECTION.fullmatch(line)) is not None:
            section = match[1]
            if section in names:
                if section in sections:
                    raise ValueError
                sections[section] = []
        else:
            raise ValueError
    if not global_ended or "SolutionConfigurationPlatforms" not in sections:
        raise ValueError

    pairs = {}
    for line in sections["SolutionConfigurationPlatforms"]:
        if line.count("=") != 1:
            raise ValueError
        apparent, rhs = (_pair(part) for part in line.split("="))
        key = _key(apparent)
        if key in pairs or key != _key(rhs) or len(pairs) >= _MAX_PAIRS:
            raise ValueError
        pairs[key] = apparent
    if configurations_only:
        return tuple(pairs.values())
    if ("ProjectConfigurationPlatforms" not in sections
            or sum(file is not None for file in projects.values()) > _MAX_CPP_PROJECTS):
        raise ValueError

    mapping = {}
    for line in sections["ProjectConfigurationPlatforms"]:
        if line.count("=") != 1:
            raise ValueError
        lhs, rhs = (part.strip() for part in line.split("="))
        match = _MAPPING.fullmatch(lhs)
        if match is None:
            continue  # Deploy.* never identifies a candidate to build or launch.
        identifier, sol_pair, action = match.groups()
        identifier = identifier.casefold()
        if not projects.get(identifier):
            continue
        field = (identifier, _key(_pair(sol_pair)), action.casefold())
        if field in mapping:
            raise ValueError
        mapping[field] = _pair(rhs)

    return [
        _Member(path, tuple((label, active) for key, label in pairs.items()
                          if (active := mapping.get((identifier, key, "activecfg"))) is not None
                          and _key(active) == _key(mapping.get((identifier, key, "build.0"), ("", "")))))
        for identifier, file in projects.items() if file is not None
        if (path := _relative_project(solution.parent, file, root)) is not None
    ]


def _rule_value(rules, pair, default, *, boolean=False):
    found = []
    pair = _key(pair)
    for rule in rules:
        selection = _key(_pair(rule.get("Solution", "*|*")))
        value = rule.get("Project", "true" if boolean else "")
        if (not _clean(value) or "|" in value or (boolean and value.casefold() not in ("true", "false"))):
            raise ValueError
        if all(option in ("*", actual) for option, actual in zip(selection, pair)):
            found.append(value)
    # Do not guess precedence when intersecting selectors disagree. Ordinary
    # exact, wildcard and solution-wide rules are supported on their own.
    if len({value.casefold() for value in found}) > 1:
        return None
    return found[0] if found else default


def _slnx(solution, root, source, *, configurations_only=False):
    document = ET.fromstring(source)
    if document.tag != "Solution":
        raise ValueError
    configurations = document.findall("Configurations")
    if len(configurations) > 1:
        raise ValueError
    declared = configurations[0] if configurations else ET.Element("Configurations")
    def dimension(tag, default):
        values = [child.get("Name") for child in declared.findall(tag)]
        if (not all(_clean(value) and "|" not in value and value != "*" for value in values)
                or len(values) != len({value.casefold() for value in values})):
            raise ValueError
        return values or default

    configs = dimension("BuildType", ["Debug", "Release"])
    platforms = dimension("Platform", ["Any CPU"])
    if len(configs) * len(platforms) > _MAX_PAIRS:
        raise ValueError
    pairs = [(config, platform) for config in configs for platform in platforms]
    if configurations_only:
        return tuple(pairs)
    types = declared.findall("ProjectType")
    vc_ids = {".vcxproj", ".vcxitems", "vc", _VC}
    for item in types:
        fields = [item.get(name, "").strip("{}").casefold() for name in ("Name", "Extension", "TypeId")]
        if not any(fields) or any(field in vc_ids for field in fields):
            # Inherited overrides can alter every pair; never guess the base mapping.
            raise ValueError

    projects = document.findall("Project") + document.findall("Folder/Project")
    if sum(PureWindowsPath(item.get("Path", "")).suffix.casefold() == ".vcxproj"
           for item in projects) > _MAX_CPP_PROJECTS:
        raise ValueError
    preferred = [item for item in projects if item.get("DefaultStartup", "false").casefold() == "true"]
    if len(preferred) > 1 or any(item.get("DefaultStartup", "false").casefold() not in ("true", "false")
                                for item in projects):
        raise ValueError

    members = []
    for project in projects:
        explicit_type = project.get("Type", "").strip("{}").casefold()
        path = _relative_project(solution.parent, project.get("Path", ""), root)
        if path is None or explicit_type and explicit_type not in vc_ids:
            continue
        rows = []
        for pair in pairs:
            build = _rule_value(project.findall("Build"), pair, "true", boolean=True)
            if build is None or build.casefold() != "true":
                continue
            configuration = _rule_value(project.findall("BuildType"), pair, pair[0])
            default = {"any cpu": "x64", "anycpu": "x64", "x86": "Win32"}.get(pair[1].casefold(), pair[1])
            platform = _rule_value(project.findall("Platform"), pair, default)
            if configuration is None or platform is None:
                continue
            target = (pair[0] if configuration == "*" else configuration,
                      pair[1] if platform == "*" else platform)
            rows.append((pair, target))
        members.append(_Member(path, tuple(rows), project in preferred))
    if preferred and not any(item.preferred for item in members):
        raise ValueError  # A different project was explicitly selected by the solution author.
    return members


def _application_pairs(project, root):
    """Require local positive Application evidence, not merely a non-library suffix."""
    eligible = game_configurations(project, root)
    if not eligible:
        return ()
    document = ET.fromstring(_read_text(project, _MAX_PROJECT))
    def name(element):
        return element.tag.rsplit("}", 1)[-1]
    kinds = {}
    for group in document:
        if name(group) != "PropertyGroup":
            continue
        condition = group.get("Condition")
        match = _MATCH_PAIR.fullmatch(condition) if condition else None
        for prop in group:
            if name(prop) != "ConfigurationType":
                continue
            for pair in eligible:
                if match and _key(_pair(match[3])) != _key((pair.configuration, pair.platform)):
                    continue
                # Unknown conditions affecting ConfigurationType are not evidence.
                if prop.get("Condition") or condition and match is None:
                    kinds[pair] = None
                else:
                    kinds[pair] = (prop.text or "").strip().casefold()
    return tuple(pair for pair in eligible if kinds.get(pair) == "application")


def startup_projects(solution: Path, workspace: Path) -> tuple[StartupProject, ...]:
    """Get eligible shared choices or an empty tuple for a format we cannot resolve."""
    try:
        extension = solution.suffix.casefold()
        if extension not in (".sln", ".slnx") or not _within(solution, workspace) or not solution.is_file():
            return ()
        source = _read_text(solution, _MAX_SOLUTION)
        members = (_classic if extension == ".sln" else _slnx)(solution, workspace, source)
        if len(members) > _MAX_CPP_PROJECTS:
            return ()
        seen, choices, total = set(), [], 0
        for member in members:
            ident = str(member.path).casefold()
            total += member.path.stat().st_size
            if ident in seen or total > _MAX_CPP_BYTES:
                return ()
            seen.add(ident)
            eligible = {_key((pair.configuration, pair.platform)):pair
                        for pair in _application_pairs(member.path, workspace)}
            rows = tuple(StartupConfiguration(*sol_pair, eligible[_key(project_pair)])
                         for sol_pair, project_pair in member.mappings if _key(project_pair) in eligible)
            if rows:
                choices.append(StartupProject(member.path, member.path.stem, rows, member.preferred))
            elif member.preferred:
                return ()  # Don't replace a declared but unsupported startup project.
        return tuple(choices)
    except (ET.ParseError, OSError, UnicodeError, ValueError, RuntimeError, TypeError, AttributeError):
        return ()


def solution_cxx_projects(solution: Path, workspace: Path) -> tuple[Path, ...]:
    return tuple(item.project for item in startup_projects(solution, workspace))


def solution_build_configurations(solution: Path, workspace: Path) -> tuple[tuple[str, str], ...]:
    """Return the solution-declared pairs without resolving any project's path.

    Project eligibility, startup settings, and per-project mappings are
    intentionally irrelevant to the separate Build Solution command.
    These strings are labels/config data, not pre-escaped command-line flags.
    """
    try:
        extension = solution.suffix.casefold()
        if extension not in (".sln", ".slnx") or not _within(solution, workspace) or not solution.is_file():
            return ()
        source = _read_text(solution, _MAX_SOLUTION)
        return (_classic if extension == ".sln" else _slnx)(solution, workspace, source,
                                                           configurations_only=True)
    except (ET.ParseError, OSError, UnicodeError, ValueError, RuntimeError, TypeError, AttributeError):
        return ()

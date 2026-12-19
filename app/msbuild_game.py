"""Strict, offline planning for explicitly authorized C++ project Build and Run.

This module does not spawn tools, allocate output paths or start executables.
The native caller owns consent, installed MSBuild discovery, a fresh private
scratch directory, cancellable child jobs, and the final create-process check.
"""
from __future__ import annotations

import codecs
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from struct import unpack
import xml.etree.ElementTree as ET

from host_locale import LocalizedValueError
from msbuild_run import _plain, escape_property
from preview import open_regular_readonly
from workspace import linklike

_CONFIGURATIONS = ("Debug", "Release")
# COFF machine and optional-header signature pairs. The OS loader still
# decides whether the current host can actually execute the machine type.
_MACHINES = {"Win32": (0x014C, 0x010B), "x64": (0x8664, 0x020B), "ARM64": (0xAA64, 0x020B)}
_PROPERTIES = ("Configuration", "Platform", "ConfigurationType", "TargetPath", "TargetDir", "TargetFileName")
_MAX_DATA = 512 * 1024
_MAX_EXE = 1024 ** 3
_MATCH_PAIR = re.compile(r"""\s*(['"])\$\(Configuration\)\|\$\(Platform\)\1\s*==\s*(['"])([^'"\r\n]+)\2\s*""", re.I)
_NON_APPLICATION = frozenset(("staticlibrary", "dynamiclibrary", "utility", "makefile"))
_WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])(?:\.|$)", re.I)
PROBE_MANIFEST = b"""<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
  <PropertyGroup><ObscureProbe>ObscureTargetProperties</ObscureProbe></PropertyGroup>
</Project>
"""


@dataclass(frozen=True)
class GameConfiguration:
    configuration: str
    platform: str


@dataclass(frozen=True)
class PropertyProbe:
    engine: Path
    identity: tuple[int, ...]
    cwd: Path
    report: Path
    argv: tuple[str, ...]


@dataclass(frozen=True)
class PropertyCapability:
    engine: Path
    identity: tuple[int, ...]


@dataclass(frozen=True)
class GameBuildPlan:
    project: Path
    workspace: Path
    scratch: Path
    selection: GameConfiguration
    evaluate: tuple[str, ...]
    build: tuple[str, ...]
    before_report: Path
    after_report: Path


@dataclass(frozen=True)
class Artifact:
    path: Path
    device: int
    inode: int
    size: int
    mtime: int
    ctime: int
    digest: str


@dataclass(frozen=True)
class BuildBaseline:
    plan: GameBuildPlan
    target: Path
    artifact: Artifact | None


@dataclass(frozen=True)
class VerifiedGame:
    path: Path
    artifact: Artifact
    newly_built: bool


def plan_property_probe(engine: Path, *, scratch: Path, private_root: Path) -> PropertyProbe:
    """Prepare a bounded, caller-owned probe in fresh scratch, never a user's project.

    Callers must pass a trusted, independently discovered VS install and use
    capped output/time. The generated manifest has no targets, SDK or imports.
    """
    if (not _plain(engine) or engine.name.casefold() != "msbuild.exe"
            or not _within(scratch, private_root) or not scratch.is_dir()):
        raise LocalizedValueError("Recurso inválido.")
    project, report = scratch / "ObscureProbe.proj", scratch / "probe.json"
    if not _within(project, scratch) or not project.is_file() or os.path.lexists(report):
        raise LocalizedValueError("Recurso inválido.")
    try:
        if _read(project) != PROBE_MANIFEST:
            raise ValueError
        identity = _stat_tuple(engine.stat())
    except (OSError, ValueError) as error:
        raise LocalizedValueError("Recurso inválido.") from error
    return PropertyProbe(engine, identity, scratch, report, (
        str(engine), str(project), "-nologo", "-noAutoResponse", "-nodeReuse:false",
        "-getProperty:ObscureProbe,MSBuildProjectName", "-getResultOutputFile:" + str(report)))


def verify_property_probe(probe: PropertyProbe, *, exit_code: int) -> PropertyCapability | None:
    if type(exit_code) is not int or exit_code != 0:
        return None
    try:
        if (not _plain(probe.engine) or probe.identity != _stat_tuple(probe.engine.stat())
                or not _within(probe.report, probe.cwd) or not probe.report.is_file()):
            return None
        data = json.loads(_read(probe.report), object_pairs_hook=_parse_unique)
        if not isinstance(data, dict) or data.get("Properties") != {
                "ObscureProbe": "ObscureTargetProperties", "MSBuildProjectName": "ObscureProbe"}:
            return None
        return PropertyCapability(probe.engine, probe.identity)
    except (OSError, ValueError, RuntimeError):
        return None


def _read(path: Path) -> bytes:
    with open_regular_readonly(path) as (handle, size):
        if not 0 < size <= _MAX_DATA:
            raise ValueError
        data = handle.read(_MAX_DATA + 1)
    if not 0 < len(data) <= _MAX_DATA:
        raise ValueError
    return data


def _part_ok(part: str) -> bool:
    return (part not in (".", "..") and not part.endswith((".", " "))
            and not _WINDOWS_DEVICE.match(part)
            and not any(ord(c) < 32 or c in ':<>|"*?/\\' for c in part))


def _within(path: Path, root: Path, *, missing: bool = False) -> bool:
    """Check both the grant and every traversed child; a new output may not yet exist."""
    if not path.is_absolute() or not _plain(root, directory=True):
        return False
    try:
        trail = path.relative_to(root).parts
        if not trail or not all(_part_ok(part) for part in trail):
            return False
        current = root
        for i, part in enumerate(trail):
            current /= part
            try:
                if linklike(current) or (i < len(trail) - 1 and not current.is_dir()):
                    return False
            except FileNotFoundError:
                return missing  # Remaining suffix was validated lexically above.
        return path.resolve(strict=True).is_relative_to(root.resolve(strict=True))
    except (OSError, ValueError, RuntimeError):
        return False


def game_configurations(project: Path, workspace: Path) -> tuple[GameConfiguration, ...]:
    """Read declared Debug/Release app pairs, never evaluate a project."""
    return _project_configurations(project, workspace, applications_only=True)


def project_build_configurations(project: Path, workspace: Path) -> tuple[GameConfiguration, ...]:
    """Build includes declared library pairs that Play deliberately omits."""
    return _project_configurations(project, workspace, applications_only=False)


def _project_configurations(project: Path, workspace: Path, *, applications_only: bool) -> tuple[GameConfiguration, ...]:
    """Read declared configurations only; do not expand imports or evaluate conditions."""
    if (not isinstance(project, Path) or project.suffix.casefold() != ".vcxproj"
            or not _within(project, workspace) or not project.is_file()):
        return ()
    try:
        raw = _read(project)
        encoding = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
        source = raw.decode(encoding)
        if "\0" in source or "<!doctype" in source.casefold() or "<!entity" in source.casefold():
            return ()
        document = ET.fromstring(source)
        name = lambda element: element.tag.rsplit("}", 1)[-1]
        if name(document) != "Project":
            return ()
        declared = set()
        for group in document:
            if name(group) != "ItemGroup" or group.get("Label") != "ProjectConfigurations" or group.get("Condition"):
                continue
            for item in group:
                if name(item) != "ProjectConfiguration" or item.get("Condition"):
                    continue
                pair = item.get("Include", "").split("|")
                if len(pair) == 2 and pair[0] in _CONFIGURATIONS and pair[1] in _MACHINES:
                    declared.add(GameConfiguration(*pair))
        if not applications_only:
            return tuple(GameConfiguration(c, p) for c in _CONFIGURATIONS for p in _MACHINES
                         if GameConfiguration(c, p) in declared)
        # An explicitly declared non-application shouldn't expose the game
        # action. Imports and richer conditions aren't executed here; the
        # successful MSBuild result must still prove ConfigurationType.
        kinds = {}
        for group in document:
            if name(group) != "PropertyGroup":
                continue
            condition = group.get("Condition")
            match = _MATCH_PAIR.fullmatch(condition) if condition else None
            if condition and match is None:
                continue
            scoped = tuple(pair for pair in declared if not match or
                           "|".join((pair.configuration, pair.platform)).casefold() == match[3].casefold())
            for prop in group:
                if name(prop) == "ConfigurationType" and not prop.get("Condition"):
                    for pair in scoped:
                        kinds[pair] = (prop.text or "").strip().casefold()
        return tuple(GameConfiguration(c, p) for c in _CONFIGURATIONS for p in _MACHINES
                     if (choice := GameConfiguration(c, p)) in declared and kinds.get(choice) not in _NON_APPLICATION)
    except (ET.ParseError, OSError, UnicodeError, ValueError):
        return ()


def _solution_properties(path: Path | None, workspace: Path) -> tuple[str, ...]:
    if path is None:
        return ()
    if not _within(path, workspace) or path.suffix.casefold() not in (".sln", ".slnx") or not _plain(path):
        raise LocalizedValueError("Recurso inválido.")
    values = {"BuildingSolutionFile": "true", "SolutionDir": str(path.parent) + os.sep,
              "SolutionExt": path.suffix, "SolutionFileName": path.name,
              "SolutionName": path.stem, "SolutionPath": str(path)}
    return tuple(f"-property:{key}={escape_property(value)}" for key, value in values.items())


def plan_game_build(project: Path, workspace: Path, selection: GameConfiguration, *,
                    capability: PropertyCapability, scratch: Path, private_root: Path,
                    solution: Path | None = None, evaluation_only: bool = False) -> GameBuildPlan:
    """Plan property evaluation; only explicitly build-capable callers get Build argv."""
    if type(capability) is not PropertyCapability:
        raise LocalizedValueError("Valor inválido para {key}.", key="MSBuild")
    engine = capability.engine
    try:
        usable = (_plain(engine) and engine.name.casefold() == "msbuild.exe"
                  and _stat_tuple(engine.stat()) == capability.identity)
    except OSError:
        usable = False
    if not usable or type(selection) is not GameConfiguration or selection not in game_configurations(project, workspace):
        raise LocalizedValueError("Valor inválido para {key}.", key="MSBuild")
    if (not _within(scratch, private_root) or not scratch.is_dir()
            or scratch.is_relative_to(workspace) or workspace.is_relative_to(scratch)):
        raise LocalizedValueError("Recurso inválido.")
    before, after = scratch / "before.json", scratch / "after.json"
    if any(os.path.lexists(path) for path in (before, after)):
        raise LocalizedValueError("Recurso inválido.")
    common = (str(engine), str(project), "-nologo", "-noAutoResponse", "-nodeReuse:false",
              "-property:Configuration=" + selection.configuration, "-property:Platform=" + selection.platform,
              *_solution_properties(solution, workspace),
              "-getProperty:" + ",".join(_PROPERTIES))
    return GameBuildPlan(project, workspace, scratch, selection,
                         (*common, "-getResultOutputFile:" + str(before)),
                         () if evaluation_only else (*common, "-target:Build", "-getResultOutputFile:" + str(after)),
                         before, after)


def _parse_unique(entries):
    result = {}
    for key, val in entries:
        if key in result:
            raise ValueError
        result[key] = val
    return result


def _path_value(value: str) -> Path:
    # JSON paths must not contain control chars, UNC/device roots, ADS/other
    # colon spellings, or ambiguous Win32 path components.
    if not value or len(value) > 4096 or value.startswith(("\\\\", "//")):
        raise ValueError
    path = Path(value)
    if not path.is_absolute() or not all(_part_ok(segment) for segment in path.parts[1:]):
        raise ValueError
    return path


def _reported_target(plan: GameBuildPlan, report: Path) -> Path:
    if not _within(report, plan.scratch) or not report.is_file():
        raise ValueError
    payload = json.loads(_read(report), object_pairs_hook=_parse_unique)
    props = payload.get("Properties") if isinstance(payload, dict) else None
    if (not isinstance(props, dict) or any(type(props.get(key)) is not str for key in _PROPERTIES)
            or props["Configuration"] != plan.selection.configuration
            or props["Platform"] != plan.selection.platform
            or props["ConfigurationType"] != "Application"):
        raise ValueError
    target = _path_value(props["TargetPath"])
    directory = _path_value(props["TargetDir"])
    filename = props["TargetFileName"]
    if (not _part_ok(filename) or not filename or "\\" in filename or
            target != directory / filename or target.suffix.casefold() != ".exe"
            or not _within(target, plan.workspace, missing=True)):
        raise ValueError
    return target


def _stat_tuple(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _check_pe(file, size: int, platform: str | None):
    header = file.read(64)
    if len(header) != 64 or header[:2] != b"MZ":
        raise ValueError
    offset, = unpack("<I", header[60:64])
    if not 64 <= offset <= min(size - 26, 1024 ** 2):
        raise ValueError
    file.seek(offset)
    header = file.read(26)
    if len(header) != 26 or header[:4] != b"PE\0\0":
        raise ValueError
    machine, = unpack("<H", header[4:6])
    optsize, flags, magic = unpack("<HHH", header[20:26])
    allowed = _MACHINES.values() if platform is None else (_MACHINES[platform],)
    if ((machine, magic) not in allowed or not flags & 0x0002 or flags & 0x2000
            or optsize < 2 or offset + 24 + optsize > size):
        raise ValueError
    if platform is None:
        # Direct Open EXE accepts Windows user-mode console or GUI images only.
        if flags & 0x1000 or optsize < 70:
            raise ValueError
        file.seek(offset + 24 + 68)
        subsystem = file.read(2)
        if subsystem not in (b"\x02\x00", b"\x03\x00"):
            raise ValueError


def _snapshot(path: Path, platform: str | None) -> Artifact:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or linklike(path):
        raise ValueError
    path_identity = _stat_tuple(before)
    with open_regular_readonly(path) as (file, size):
        handle_identity = _stat_tuple(os.fstat(file.fileno()))
        # On Windows these interfaces can report different ctime for the
        # same image. Compare ctime within each interface, never across them.
        if not 0 < size <= _MAX_EXE or handle_identity[:4] != path_identity[:4]:
            raise ValueError
        _check_pe(file, size, platform)
        file.seek(0)
        checksum = sha256()
        remaining = size
        while remaining:
            data = file.read(min(1024 ** 2, remaining))
            if not data:
                raise ValueError
            remaining -= len(data)
            checksum.update(data)
        if _stat_tuple(os.fstat(file.fileno())) != handle_identity:
            raise ValueError
    if _stat_tuple(path.lstat()) != path_identity or linklike(path):
        raise ValueError
    return Artifact(path, *path_identity, checksum.hexdigest())


def snapshot_game_target(plan: GameBuildPlan) -> BuildBaseline | None:
    """Read the just-emitted pre-build properties before the build starts."""
    try:
        target = _reported_target(plan, plan.before_report)
        artifact = _snapshot(target, plan.selection.platform) if os.path.lexists(target) else None
        return BuildBaseline(plan, target, artifact)
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def verify_game_build(plan: GameBuildPlan, baseline: BuildBaseline, *,
                      exit_code: int, approved_existing: Artifact | None = None) -> VerifiedGame | None:
    """A no-op incremental Build needs exact prior selection/approval of that image."""
    if type(exit_code) is not int or exit_code != 0 or baseline.plan != plan:
        return None
    try:
        target = _reported_target(plan, plan.after_report)
        if target != baseline.target:
            return None
        artifact = _snapshot(target, plan.selection.platform)
        if not _within(target, plan.workspace):
            return None
        fresh = baseline.artifact is None or artifact.digest != baseline.artifact.digest
        if fresh or artifact == baseline.artifact == approved_existing:
            return VerifiedGame(target, artifact, fresh)
    except (OSError, ValueError, TypeError, RuntimeError):
        pass
    return None


def same_verified_game(plan: GameBuildPlan, game: VerifiedGame) -> bool:
    """Revalidate immediately before native launch; caller also owns TOCTOU-safe opening."""
    try:
        return (_within(game.path, plan.workspace)
                and _snapshot(game.path, plan.selection.platform) == game.artifact
                and _within(game.path, plan.workspace))
    except (OSError, ValueError, TypeError, RuntimeError):
        return False

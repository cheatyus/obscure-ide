"""Plan explicit MSBuild builds. No project is evaluated during discovery."""
from __future__ import annotations

import codecs
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import threading
import time
from typing import Literal
import xml.etree.ElementTree as ET

from host_locale import LocalizedValueError
from preview import open_regular_readonly
from workspace import linklike

MANAGED = frozenset({".csproj", ".fsproj", ".vbproj"})
MSBUILD_SUFFIXES = MANAGED | {".sln", ".slnx", ".vcxproj"}
MSBUILD_COMPONENT = "Microsoft.Component.MSBuild"
VC_COMPONENT = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"
_MSBUILD_BIN = ("MSBuild/Current/Bin/amd64/MSBuild.exe", "MSBuild/Current/Bin/MSBuild.exe",
                "MSBuild/15.0/Bin/amd64/MSBuild.exe", "MSBuild/15.0/Bin/MSBuild.exe")
_DISCOVERY_TTL = 30
_cache = {}
_lock = threading.Lock()
_MAX_MANIFEST = 256 * 1024


def _plain(path, *, directory=False):
    """Only absolute, local, non-reparse paths (including ancestors)."""
    if (not isinstance(path, Path) or not path.is_absolute() or path == path.parent
            or str(path).startswith(("//", "\\\\")) or ".." in path.parts):
        return False
    try:
        if os.name == "nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
                return False
        # Check from the drive down so we never traverse an intermediate junction.
        return (not any(linklike(p) for p in (*reversed(path.parents), path))
                and (path.is_dir() if directory else path.is_file()))
    except (OSError, ValueError, RuntimeError):
        return False


def _program_roots():
    if os.name != "nt":
        return ()
    import winreg
    roots = []
    # Read OS installation locations, not an ambient PATH or a workspace setting.
    for view in (winreg.KEY_WOW64_64KEY, 0):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Windows\CurrentVersion", 0,
                                winreg.KEY_READ | view) as key:
                for value in ("ProgramFilesDir (x86)", "ProgramFilesDir"):
                    try:
                        directory = Path(winreg.QueryValueEx(key, value)[0])
                        if _plain(directory, directory=True) and directory not in roots:
                            roots.append(directory)
                    except (OSError, TypeError):
                        continue
        except OSError:
            continue
    return tuple(roots)


def _vswhere(executable, component):
    # One absolute, installed locator only. Fixed arguments, cwd, bounded result and timeout.
    argv = [str(executable), "-latest", "-products", "*", "-requires", component,
            "-property", "installationPath", "-utf8"]
    env = {k: v for k, v in os.environ.items() if k.casefold() in {
        "systemroot", "windir", "programdata", "programfiles", "programfiles(x86)",
        "programw6432", "localappdata", "temp", "tmp"}}
    try:
        with subprocess.Popen(argv, cwd=executable.parent, env=env, shell=False,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, creationflags=getattr(
                                  subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            try:
                # Expected output is one short path. A noisy producer filling the pipe
                # is killed on timeout, never drained into an unbounded bytes object.
                if proc.wait(timeout=1.5):
                    return None
                raw = proc.stdout.read(4097)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                return None
        if len(raw) > 4096:
            return None
        lines = raw.decode("utf-8-sig").splitlines()
        if len(lines) != 1 or not lines[0] or any(ord(c) < 32 for c in lines[0]):
            return None
        path = Path(lines[0])
        return path if _plain(path, directory=True) else None
    except (OSError, UnicodeError, ValueError):
        return None


def _has_component(root, component):
    if not _plain(root, directory=True):
        return False
    if component == MSBUILD_COMPONENT:
        return any(_plain(root / rel) for rel in _MSBUILD_BIN)
    return component == VC_COMPONENT and all(_plain(root / rel) for rel in (
        "Common7/Tools/VsDevCmd.bat", "VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt"))


def _find_installation(component, roots, query):
    for directory in roots:
        locator = directory / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if _plain(locator):
            found = query(locator, component)
            if _has_component(found, component):
                return found
    # Older installations or an absent locator: test deterministic machine locations,
    # never recurse through the project or every directory on PATH.
    for version in ("18", "2026", "2022", "2019", "2017"):
        for directory in roots:
            for edition in ("Enterprise", "Professional", "Community", "BuildTools", "Preview"):
                path = directory / "Microsoft Visual Studio" / version / edition
                if _has_component(path, component):
                    return path
    return None


def find_visual_studio_installation(require: str = MSBUILD_COMPONENT) -> Path | None:
    if require not in (MSBUILD_COMPONENT, VC_COMPONENT) or os.name != "nt":
        return None
    with _lock:
        now = time.monotonic()
        found = _cache.get(require)
        if found and now - found[0] < _DISCOVERY_TTL and (
                found[1] is None or _has_component(found[1], require)):
            return found[1]
        value = _find_installation(require, _program_roots(), _vswhere)
        _cache[require] = (now, value)
        return value


def find_visual_studio_msbuild() -> Path | None:
    root = find_visual_studio_installation()
    return next((root / rel for rel in _MSBUILD_BIN if _plain(root / rel)), None) if root else None


def _managed_input(project):
    """Classify only this granted manifest. Do not follow imports or parse/evaluate targets."""
    try:
        with open_regular_readonly(project) as (handle, size):
            if not 0 < size <= _MAX_MANIFEST:
                return False
            raw = handle.read(_MAX_MANIFEST + 1)
        if len(raw) > _MAX_MANIFEST:
            return False
        encoding = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
        data = raw.decode(encoding)
        if "\x00" in data or "<!doctype" in data.casefold() or "<!entity" in data.casefold():
            return False
        suffix = project.suffix.casefold()
        if suffix == ".sln":
            projects = [line.lstrip() for line in data.splitlines() if line.lstrip().startswith("Project(")]
            if not projects:
                return False
            managed = False
            for line in projects:
                match = re.fullmatch(r'Project\("\{([a-fA-F0-9-]+)\}"\)\s*=\s*"[^"]*",\s*"([^"]+)",\s*"[^"]+"\s*', line)
                if not match:
                    return False
                if match[1].upper() in ("66A26720-8FB5-11D2-AA7E-00C04F688DDE",
                                        "2150E333-8FDC-42A3-9474-1A3956D46DE8"):
                    continue  # Solution folder, not a build target.
                if PureWindowsPath(match[2]).suffix.casefold() not in MANAGED:
                    return False
                managed = True
            return managed
        root = ET.fromstring(data)
        name = lambda element: element.tag.rsplit("}", 1)[-1]
        if suffix == ".slnx" and name(root) == "Solution":
            members = [element.get("Path", "") for element in root.iter() if name(element) == "Project"]
            return bool(members) and all(PureWindowsPath(path).suffix.casefold() in MANAGED for path in members)
        if suffix not in MANAGED or name(root) != "Project":
            return False
        return bool(root.get("Sdk") or any((name(child) == "Sdk" and child.get("Name")) or
                                           (name(child) == "Import" and child.get("Sdk")) for child in root))
    except (ET.ParseError, OSError, UnicodeError, ValueError):
        return False


def escape_property(value: str) -> str:
    # MSBuild splits command-line property lists on semicolon or comma.
    # Feed one escaped arg at a time, never through a shell.
    return "".join(f"%{ord(c):02X}" if c in "%*?@$();',=" else c for c in value)


def valid_build_pair(configuration, platform) -> bool:
    # Standard VS labels (including Any CPU, x86, Win32, and custom labels)
    # are data, not free-form MSBuild property strings.
    return all(isinstance(value, str) and value == value.strip()
               and re.fullmatch(r"[\w .+()\-]{1,128}", value) is not None
               for value in (configuration, platform))


def configured_msbuild_command(project: Path, engine: Path, configuration: str, platform: str) -> tuple[str, ...]:
    """Build one natively validated configuration/platform without running its output."""
    if (not _plain(project) or project.suffix.casefold() not in (".sln", ".slnx", ".vcxproj")
            or not _plain(engine) or engine.name.casefold() != "msbuild.exe"
            or not valid_build_pair(configuration, platform)):
        raise LocalizedValueError("Projeto de inicialização ou configuração inválida.")
    return (str(engine), str(project), "-target:Build", "-nologo", "-noAutoResponse", "-nodeReuse:false",
            "-property:Configuration=" + escape_property(configuration),
            "-property:Platform=" + escape_property(platform))


def msbuild_command(project: Path, *, dotnet: Path | None = None,
                    configuration: Literal["Debug", "Release"] | None = None) -> tuple[str, ...] | None:
    """Return a build-only argv. Caller supplies only an already validated installed SDK host.

    The Build target can run project-defined tasks; the caller must confirm before spawning.
    Building a solution never guesses an executable to run. Dependencies must be restored
    separately. Workload/version-specific availability is reported by MSBuild in the terminal.
    Omit configuration to leave the project's existing defaults in effect.
    """
    if configuration is not None and (
            type(configuration) is not str or configuration not in ("Debug", "Release")):
        raise LocalizedValueError("Valor inválido para {key}.", key="Configuration")
    if not _plain(project) or project.suffix.casefold() not in MSBUILD_SUFFIXES:
        return None
    args = (str(project), "-target:Build", "-nologo", "-noAutoResponse", "-nodeReuse:false")
    if configuration is not None:
        args += ("-property:Configuration=" + configuration,)
    engine = find_visual_studio_msbuild()
    if engine:
        return (str(engine), *args)
    if _plain(dotnet) and dotnet.name.casefold() in ("dotnet", "dotnet.exe") and _managed_input(project):
        return (str(dotnet), "msbuild", *args)
    return None

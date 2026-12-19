"""Explicit local run/build plans. Capability lookup never runs project code."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import re

from host_locale import LocalizedValueError
from workspace import in_workspace, linklike


LEGACY_PROFILES = {".py": "python", ".js": "node", ".mjs": "node", ".cjs": "node",
                   ".ps1": "powershell", ".cmd": "cmd", ".bat": "cmd"}
CPP_SUFFIXES = frozenset((".cc", ".cpp", ".cxx", ".c++", ".cp"))
# Keep capability recognition even when an applicable SDK/tool is absent.
MSBUILD_SUFFIXES = frozenset((".sln", ".slnx", ".csproj", ".fsproj", ".vbproj", ".vcxproj"))
NEW_PROFILES = {".rs": "rust", ".cs": "dotnet", ".java": "java", ".lua": "lua"} | {
    ext: "cpp" for ext in CPP_SUFFIXES
} | {ext: "msbuild" for ext in MSBUILD_SUFFIXES}
RUN_PROFILES = LEGACY_PROFILES | NEW_PROFILES
RUN_LABELS = {"python": "Python", "node": "Node.js", "powershell": "PowerShell", "cmd": "Prompt de Comando",
              "rust": "Rust", "dotnet": ".NET", "cpp": "C++", "java": "Java", "lua": "Lua", "msbuild": "MSBuild"}
FILE_ACTIONS = ("run", "build", "release", "debug")
MISSING = "Ferramenta não encontrada nas instalações locais compatíveis: {tool}."
ERROR_SCOPE = "Escolha um arquivo local disponível que pertença à pasta autorizada."


@dataclass(frozen=True)
class Tool:
    path: Path
    flavor: str = ""
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RunPlan:
    profile: str
    source: Path
    cwd: Path
    tool: Tool
    flags: tuple[str, ...] = ()
    action: str = "run"
    manifest: Path | None = None
    compiler: str = ""

    @property
    def tool_label(self):
        if self.action == "debug" and self.profile == "python":
            return "Python · pdb"
        if self.compiler == "javac":
            return "javac"
        if self.profile == "cpp":
            return {"msvc":"MSVC", "clang":"clang++", "gnu":"g++"}.get(self.tool.flavor, "C++")
        if self.profile == "rust":
            return "Cargo" if self.manifest else "rustc"
        if self.profile == "dotnet":
            return ".NET SDK"
        return RUN_LABELS[self.profile]


def file_profile(path):
    return RUN_PROFILES.get(path.suffix.casefold()) if isinstance(path, Path) else None


def supported_actions(path):
    profile = file_profile(path)
    if profile == "msbuild":
        return ("build", "release")
    if profile in ("rust", "cpp", "dotnet"):
        return ("run", "build", "release")
    if profile == "java":
        return ("run", "build")
    if profile in ("node", "python"):
        return ("run", "debug")
    return ("run",) if profile else ()


def _known(path, *, directory=False):
    if path is None:
        return False
    try:
        return (path.is_absolute() and not str(path).startswith(("\\\\", "//"))
                and (path.is_dir() if directory else path.is_file()) and not linklike(path))
    except (OSError, ValueError):
        return False


def _env_dirs(*names):
    for name in names:
        value = os.environ.get(name)
        path = Path(value) if value else None
        if _known(path, directory=True):
            yield path


def _safe_subdirs(root, pattern):
    if not _known(root, directory=True):
        return []
    try:
        return sorted((child for child in root.glob(pattern) if _known(child, directory=True)),
                      key=lambda child: tuple(int(n) for n in re.findall(r"\d+", child.name)), reverse=True)[:64]
    except OSError:
        return []


def _existing(paths):
    return next((path for path in paths if _known(path)), None)


def _dotnet(min_major):
    for root in _env_dirs("ProgramW6432", "ProgramFiles", "LocalAppData"):
        candidate = root / ("Microsoft/dotnet" if root == Path(os.environ.get("LocalAppData", ".")) else "dotnet")
        exe = candidate / "dotnet.exe"
        if _known(exe) and any(
                re.match(r"^(\d+)\.", sdk.name) and int(sdk.name.split(".")[0]) >= min_major
                for sdk in _safe_subdirs(candidate / "sdk", "*")):
            return exe
    return None


def _direct_rust(key, stable_only=False):
    # Use an installed toolchain binary, never the rustup proxy that could fetch
    # a toolchain picked by the project's configuration.
    for home in _env_dirs("USERPROFILE"):
        installed = _safe_subdirs(home / ".rustup" / "toolchains", "*-pc-windows-*")
        ordered = sorted(installed, key=lambda path: not path.name.startswith("stable-"))
        for toolchain in ordered:
            if stable_only and toolchain.name.startswith(("beta-", "nightly-")):
                continue
            exe = toolchain / "bin" / (key + ".exe")
            rustc = toolchain / "bin" / "rustc.exe"
            if _known(exe) and _known(rustc):
                return Tool(exe, env=(("RUSTC", str(rustc)),) if key == "cargo" else ())
    return None


def _find_java(roots):
    for base in roots:
        for family in ("Java", "Eclipse Adoptium", "Microsoft", "Amazon Corretto", "Zulu", "BellSoft"):
            for sdk in _safe_subdirs(base / family, "*"):
                version = re.search(r"(?:jdk|corretto|zulu|liberica)[-_ ]?(\d+)", sdk.name, re.I)
                if version and int(version.group(1)) >= 11:
                    java = sdk / "bin" / "java.exe"
                    if _known(java) and _known(sdk / "bin" / "javac.exe"):
                        return Tool(java)
    return None


def detect_tool(key):
    """Known installed Windows locations, with no workspace/PATH or auto-install."""
    if os.name != "nt":
        return None
    roots = list(_env_dirs("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"))
    locals_ = list(_env_dirs("LocalAppData"))
    if key in ("cargo", "rustc"):
        return _direct_rust(key)
    if key == "dotnet":
        path = _dotnet(6)
        return Tool(path) if path else None
    if key == "java":
        return _find_java(roots + [local / "Programs" for local in locals_])
    if key == "lua":
        candidates = ("Lua/lua.exe", "Lua/bin/lua.exe", "Lua/lua54.exe", "Lua/bin/lua54.exe",
                      "Lua/5.4/lua.exe", "Lua/5.1/lua.exe", "LuaForWindows/lua.exe")
        path = _existing(root / name for root in roots + [local / "Programs" for local in locals_]
                         for name in candidates)
        return Tool(path) if path else None
    if key == "cpp":
        # Fixed installation paths; '/usr' equivalents don't participate on Windows.
        path = _existing(root / "LLVM/bin/clang++.exe" for root in roots)
        if path:
            return Tool(path, "clang")
        system = os.environ.get("SystemDrive", "")
        distributions = [root / "mingw64" / "bin" for root in roots]
        if re.fullmatch(r"[A-Za-z]:", system):
            msys = Path(system + "\\") / "msys64"
            distributions += [msys / flavor / "bin" for flavor in ("ucrt64", "mingw64")]
        path = _existing(bin_dir / "g++.exe" for bin_dir in distributions)
        if path:
            return Tool(path, "gnu")
        from msvc_run import visual_cpp
        return visual_cpp()
    return None


def bounded_parents(source, root):
    if (not source.is_absolute() or str(source).startswith(("\\\\", "//"))
            or not source.is_file() or not in_workspace(source, root)):
        raise LocalizedValueError(ERROR_SCOPE)
    parent = source.parent
    while True:
        yield parent
        if parent == root:
            return
        parent = parent.parent


def find_project(source, root, profile):
    for parent in bounded_parents(source, root):
        if profile == "rust":
            candidate = parent / "Cargo.toml"
            if _known(candidate) and in_workspace(candidate, root):
                return candidate
        else:
            try:
                # Inspect only this directory, not subprojects elsewhere.
                candidates = [p for p in parent.glob("*.csproj") if _known(p) and in_workspace(p, root)]
            except OSError:
                continue
            if len(candidates) > 1:
                raise LocalizedValueError("Há vários projetos C# nesta pasta. Abra um arquivo na pasta do projeto que deseja executar.")
            if candidates:
                return candidates[0]
    return None


def prepare_run(path, root, legacy_tool, resolve=detect_tool, *, action=None):
    profile = file_profile(path)
    choices = supported_actions(path)
    if not choices:
        raise LocalizedValueError("Este tipo de arquivo não pode ser executado no Obscure.")
    if action is not None and action not in choices:
        raise LocalizedValueError("Esta ação não está disponível para este tipo de arquivo.")
    requested = action or choices[0]
    # Validate selected source even when no project lookup is needed.
    next(bounded_parents(path, root))
    if profile in LEGACY_PROFILES.values():
        exe = legacy_tool(profile)
        if exe is not None and exe.is_absolute():
            args = ()
            if requested == "debug" and profile == "python":
                from python_debugger import debug_arguments
                args = debug_arguments(path)
            return RunPlan(profile, path, path.parent, Tool(exe), args, requested)
        raise LocalizedValueError(MISSING, tool=RUN_LABELS[profile])

    project = find_project(path, root, profile) if profile in ("dotnet", "rust") else None
    flags = ()
    compiler = ""
    if profile == "rust":
        key = "cargo" if project else "rustc"
        name = "Cargo" if project else "rustc"
        if project:
            flags = ("run" if requested == "run" else "build", "--offline", "--manifest-path", str(project))
            if requested == "release":
                flags += ("--release",)
            local = path.relative_to(project.parent).parts
            if local[:2] == ("src", "bin"):
                if len(local) == 3:
                    flags += ("--bin=" + path.stem,)
                elif len(local) == 4 and local[-1] == "main.rs":
                    flags += ("--bin=" + local[-2],)
        else:
            compiler = "rustc"
    elif profile == "dotnet":
        if not project:
            raise LocalizedValueError("Abra este arquivo dentro de um projeto C# com .csproj.")
        key, name = "dotnet", ".NET SDK"
        if requested == "run":
            flags = ("run", "--project", str(project), "--no-restore", "--no-launch-profile")
        else:
            flags = ("build", str(project), "--configuration", "Release" if requested == "release" else "Debug",
                     "--no-restore", "--nologo")
    elif profile == "cpp":
        key, name, compiler = "cpp", "MSVC / clang++ / g++", "cpp"
    elif profile in ("java", "lua"):
        key = profile
        name = "JDK 11+" if profile == "java" else "Lua"
        flags = (str(path),)
    else:
        from msbuild_run import msbuild_command
        dotnet = resolve("dotnet")
        configuration = None if action is None else "Release" if requested == "release" else "Debug"
        options = {"configuration": configuration} if configuration is not None else {}
        command = msbuild_command(path, dotnet=dotnet.path if dotnet else None, **options)
        if not command:
            raise LocalizedValueError(MISSING, tool="MSBuild")
        return RunPlan(profile, path, path.parent, Tool(Path(command[0])),
                       tuple(command[1:]), requested)
    tool = resolve(key)
    if not tool:
        raise LocalizedValueError(MISSING, tool=name)
    if profile == "java" and requested == "build":
        compiler = "javac"
        path_to_javac = tool.path.with_name("javac.exe" if tool.path.suffix.casefold() == ".exe" else "javac")
        if not _known(path_to_javac):
            raise LocalizedValueError(MISSING, tool="javac")
        tool = Tool(path_to_javac, tool.flavor, tool.env)
    return RunPlan(profile, path, project.parent if project else path.parent, tool, flags,
                   requested, project, compiler)


def compiler_argv(plan, output):
    exe, source = str(plan.tool.path), str(plan.source)
    if plan.compiler == "javac":
        return (exe, "-encoding", "UTF-8", "-proc:none", "-g", "-d", str(output), source)
    if plan.compiler == "rustc":
        mode = ("-g",) if plan.action == "build" else ("-C", "opt-level=3") if plan.action == "release" else ()
        return (exe, "--edition=2021", *mode, source, "-o", str(output))
    if plan.tool.flavor == "msvc":
        mode = ("/Od", "/Z7") if plan.action == "build" else ("/O2", "/DNDEBUG") if plan.action == "release" else ()
        linker = ("/link", "/DEBUG", "/PDB:" + str(output.with_suffix(".pdb"))) if plan.action == "build" else ()
        return (exe, "/nologo", "/EHsc", "/std:c++17", "/utf-8", *mode,
                "/Fo" + str(output.with_suffix(".obj")), "/Fe" + str(output), source, *linker)
    mode = ("-O0", "-g") if plan.action == "build" else ("-O2", "-DNDEBUG") if plan.action == "release" else ()
    return (exe, "-std=c++17", *mode, source, "-o", str(output))

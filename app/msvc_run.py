"""Standalone x64 MSVC plans with installed headers/libs, no developer shell."""
from __future__ import annotations

from pathlib import Path
import os

from run_plans import Tool, _env_dirs, _known, _safe_subdirs
from msbuild_run import find_visual_studio_installation


def visual_cpp():
    root = find_visual_studio_installation("Microsoft.VisualStudio.Component.VC.Tools.x86.x64")
    if root is None:
        return None
    kits_roots = list(dict.fromkeys(directory / "Windows Kits" / "10"
                                    for directory in _env_dirs("ProgramFiles(x86)", "ProgramFiles")))
    for version in _safe_subdirs(root / "VC" / "Tools" / "MSVC", "*"):
        bin_dir = version / "bin" / "Hostx64" / "x64"
        cl, link = bin_dir / "cl.exe", bin_dir / "link.exe"
        headers, libs = version / "include", version / "lib" / "x64"
        if not (_known(cl) and _known(link) and _known(headers, directory=True) and _known(libs, directory=True)):
            continue
        for kits in kits_roots:
            for family in _safe_subdirs(kits / "Include", "10.*"):
                sdk = kits / "Lib" / family.name
                include = [headers, *(family / name for name in ("ucrt", "shared", "um", "winrt", "cppwinrt")
                                       if _known(family / name, directory=True))]
                lib = [libs, sdk / "ucrt" / "x64", sdk / "um" / "x64"]
                if not all(_known(family / name, directory=True) for name in ("ucrt", "shared", "um")):
                    continue
                if not all(_known(item, directory=True) for item in lib):
                    continue
                sdk_bin = kits / "bin" / family.name / "x64"
                paths = [bin_dir, *([sdk_bin] if _known(sdk_bin, directory=True) else [])]
                paths += [directory / "System32" for directory in _env_dirs("SystemRoot")]
                env = (("INCLUDE", os.pathsep.join(map(str,include))),
                       ("LIB", os.pathsep.join(map(str,lib))),
                       ("PATH", os.pathsep.join(map(str,paths))), ("VSLANG","1033"))
                return Tool(cl, "msvc", env)
    return None

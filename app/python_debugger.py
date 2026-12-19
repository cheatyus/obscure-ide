"""Start the installed interpreter's stdlib Pdb on one saved local script."""
from __future__ import annotations

from pathlib import Path


# All code is fixed. The granted source path stays a separate argv token, never
# part of this program or a command line interpreted by a shell.
#
# Pdb.run accepts a code object and stops on its first executable source line.
# Using it directly (instead of `python -m pdb`) avoids automatic restart and
# lets us disable both .pdbrc files unconditionally. Import debugger dependencies
# first, then restore script-local imports after isolated interpreter startup.
_DRIVER = """
import builtins
import os
import pdb
import sys
import types
from importlib.machinery import SourceFileLoader

path = sys.argv[1]
with open(path, "rb") as source:
    code = compile(source.read(), path, "exec", dont_inherit=True)

debugger = pdb.Pdb(readrc=False)
script = types.ModuleType("__main__")
script.__file__ = path
script.__cached__ = None
script.__loader__ = SourceFileLoader("__main__", path)
script.__builtins__ = builtins
sys.modules["__main__"] = script
sys.argv[:] = [path]
sys.path.insert(0, os.path.dirname(path))
debugger.run(code, script.__dict__, script.__dict__)
"""


def debug_arguments(path: Path) -> tuple[str, ...]:
    """Build argv for a native-granted absolute .py/.pyw script, not the exe itself."""
    if not isinstance(path, Path) or not path.is_absolute() or path.suffix.casefold() not in {".py", ".pyw"}:
        raise ValueError("Escolha um arquivo local disponível, não um link.")
    # No PYTHON* preload, user site, automatic .pyc writes, or buffered prompt.
    return ("-I", "-B", "-X", "utf8", "-u", "-c", _DRIVER, str(path))

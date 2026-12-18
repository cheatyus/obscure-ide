"""Read one directory page at a time, without traversing links."""
from __future__ import annotations

from itertools import islice
import os
from pathlib import Path
import stat


PAGE = 250


def linklike(path):
    # Do not traverse Windows junctions, mounted volumes, or other reparse points.
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) &
                                              getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def in_workspace(path, root):
    try:
        path.relative_to(root)
        current = path
        while current != root:
            if linklike(current):
                return False
            current = current.parent
        return not linklike(root) and path.resolve().is_relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return False


def folder_page(path, root, offset=0, limit=PAGE):
    """Read only one page of a single directory; never recursively scan a project."""
    if not in_workspace(path, root):
        raise ValueError("O caminho não pertence à pasta aberta, ou é um link.")
    # Keep dotfiles and Windows hidden attributes visible; listing never opens file contents.
    with os.scandir(path) as directory:
        entries = list(islice(directory, offset, offset + limit + 1))
    rows = []
    for entry in entries[:limit]:
        try:
            child = Path(entry.path)
            if linklike(child):
                kind = "link"
            elif entry.is_dir(follow_symlinks=False):
                kind = "dir"
            elif entry.is_file(follow_symlinks=False):
                kind = "file"
            else:
                continue
            rows.append((kind, child))
        except OSError:
            continue
    rows.sort(key=lambda row: (row[0] != "dir", row[1].name.casefold()))
    return rows, len(entries) > limit

"""Scoped menu file primitives; no shell interpretation or arbitrary commands."""
from __future__ import annotations

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import stat
import subprocess
import sys

from file_actions import validate_filename
from preview import open_regular_readonly
from workspace import in_workspace, linklike
from workspaces import read_json, write_json

MAX_COPY_BYTES = 256 * 1024 * 1024
MAX_COPY_NODES = 4096


def create_child(parent, name, kind):
    path = parent / validate_filename(name)
    if kind == "file":
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        os.close(fd)
    elif kind == "dir":
        path.mkdir()
    else:
        raise ValueError("O item deve ser um arquivo ou uma pasta.")
    return path


def snapshot(path):
    if linklike(path):
        raise ValueError("O explorador não acessa conteúdo através de links.")
    s = path.stat()
    return s.st_dev, s.st_ino, stat.S_IFMT(s.st_mode), s.st_size, s.st_mtime_ns


def copy_tree(source, dest, source_root, budget):
    budget["items"] -= 1
    if budget["items"] < 0:
        raise ValueError("O lote excede o limite de 4096 arquivos e pastas.")
    if not in_workspace(source, source_root):
        raise ValueError("A cópia contém um link ou um item que saiu da pasta aberta.")
    frozen = snapshot(source)
    if frozen[2] == stat.S_IFDIR:
        dest.mkdir()
        for child in source.iterdir():
            copy_tree(child,dest / validate_filename(child.name),source_root,budget)
    elif frozen[2] == stat.S_IFREG:
        with open_regular_readonly(source) as (file, length), dest.open("xb") as target:
            if length > budget["bytes"]:
                raise ValueError("O lote excede o limite de 256 MiB por cópia.")
            left = length
            while left:
                block = file.read(min(left, 256 * 1024))
                if not block:
                    raise ValueError("Um arquivo mudou durante a cópia; tente novamente.")
                target.write(block)
                left -= len(block)
            budget["bytes"] -= length
    else:
        raise ValueError("Não é possível colar um item especial ou um link.")
    if snapshot(source) != frozen:
        raise ValueError("Um item mudou durante a cópia; tente novamente.")


class Timeline:
    def __init__(self, home):
        self.path = home / "timeline.json"
        try:
            rows = read_json(self.path)
        except (OSError, ValueError):
            rows = []
        self.rows = [v for v in rows[:256] if isinstance(v,dict) and
                     all(isinstance(v.get(k),str) for k in ("path","action","detail","at"))] if isinstance(rows,list) else []

    def record(self, action, path, detail=""):
        self.rows = [{"path":str(path),"action":action,"detail":detail,
                      "at":datetime.now(timezone.utc).isoformat()}] + self.rows[:255]
        with suppress(OSError, ValueError):
            write_json(self.path,self.rows,private=True)

    def history(self, path, include_children=False):
        return [{k:row[k] for k in ("action","detail","at")} for row in self.rows
                if Path(row["path"]) == path or (include_children and Path(row["path"]).is_relative_to(path))][:100]

    def rebase(self, source, target):
        for row in self.rows:
            path = Path(row["path"])
            if path.is_relative_to(source):
                row["path"] = str(target / path.relative_to(source))


def _func(dll,name,result,*types):
    f=getattr(dll,name)
    f.argtypes, f.restype=types,result
    return f


@contextmanager
def _shell():
    if os.name != "nt":
        raise ValueError("Esta ação usa o Explorer nativo do Windows.")
    ole=c.WinDLL("ole32")
    start=_func(ole,"CoInitializeEx",w.LONG,c.c_void_p,w.DWORD)(None,2)
    if start < 0 and start & 0xFFFFFFFF != 0x80010106:
        raise OSError("O seletor do Windows não pôde ser iniciado.")
    try:
        yield c.WinDLL("shell32"),ole
    finally:
        if start >= 0:
            _func(ole,"CoUninitialize",None)()


def _pidl(shell, path, ole):
    pointer=c.c_void_p()
    parse=_func(shell,"SHParseDisplayName",w.LONG,w.LPCWSTR,c.c_void_p,c.POINTER(c.c_void_p),w.DWORD,c.c_void_p)
    if parse(str(path),None,c.byref(pointer),0,None) < 0 or not pointer:
        raise OSError("O Explorer não encontrou o item.")
    return pointer, _func(ole,"CoTaskMemFree",None,c.c_void_p)


def reveal_windows(path):
    with _shell() as (shell,ole):
        absolute,free=_pidl(shell,path,ole)
        try:
            reveal=_func(shell,"SHOpenFolderAndSelectItems",w.LONG,c.c_void_p,w.UINT,c.c_void_p,w.DWORD)
            # cidl == 0 selects the absolute item itself inside its enclosing folder.
            if reveal(absolute,0,None,0) < 0:
                raise OSError("Não foi possível revelar este item no Explorer.")
        finally:
            free(absolute)
    return True


def open_with_windows(path, owner=None):
    class OpenAsInfo(c.Structure):
        _fields_=[("file",w.LPCWSTR),("class_name",w.LPCWSTR),("flags",w.DWORD)]
    with _shell() as (shell,_):
        show=_func(shell,"SHOpenWithDialog",w.LONG,w.HWND,c.POINTER(OpenAsInfo))
        # OAIF_EXEC: opens with an application ONLY after the user chooses it in the OS picker.
        info=OpenAsInfo(str(path),None,4)
        result=show(owner,c.byref(info))
        if result & 0xFFFFFFFF in {0x800704C7,0x80004004}:  # cancelled
            return False
        if result < 0:
            raise OSError("O Windows não conseguiu abrir o seletor de aplicativos.")
    return True


def new_application_window():
    executable = Path(sys.executable)
    command = [str(executable)]
    if getattr(sys,"frozen",False):
        directory = executable.parent
    else:
        source = Path(__file__).resolve().with_name("main.py")
        directory = source.parent.parent
        command.append(str(source))
    subprocess.Popen(command, cwd=directory, shell=False, close_fds=True)
    return True

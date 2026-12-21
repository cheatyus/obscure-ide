"""Explicit local terminal sessions: bounded pipes, no HTTP API or automatic jobs."""
from __future__ import annotations

from collections import deque
import codecs
import json
from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath
from queue import Empty, Full, Queue
import re
import secrets
import subprocess
import tempfile
import threading
import time

from host_locale import LocalizedValueError, translate
from preview import open_regular_readonly
from run_plans import LEGACY_PROFILES as _RUN_PROFILES, compiler_argv, prepare_run
from workspace import linklike

READ_SIZE = 4096
MAX_INPUT = 4096
MAX_RUNNING = 4
MAX_RETAINED = 8
MAX_CHUNKS = 72
POLL_CHUNKS = 20
MAX_CURSOR = (1 << 53) - 1
SCRIPT_SUFFIXES = frozenset((".js", ".cjs", ".mjs"))
_TASK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
MAX_TASK_MANIFEST = 256 * 1024
_DISCONNECT = "Waiting for the debugger to disconnect..."
_INSPECTOR = re.compile(r"Debugger listening on ws://127\.0\.0\.1:([0-9]{1,5})/[0-9a-f-]{36}\r?\n")
_BASE_ENV = frozenset("""
    systemroot windir systemdrive programdata programfiles programfiles(x86)
    programw6432 commonprogramfiles appdata localappdata userprofile
    homedrive homepath home username user logname temp tmp tmpdir path pathext
    os comspec lang lc_all lc_ctype processor_architecture number_of_processors
""".split())
_CONTROL = dict.fromkeys(i for i in range(32) if i not in (9, 10, 13))
_CONTROL.update(dict.fromkeys(range(127, 160)))


@dataclass(frozen=True)
class Profile:
    label: str
    flags: tuple[str, ...]
    legacy_encoding: bool = False


_PROFILES = {
    "powershell": Profile("PowerShell", ("-NoLogo", "-NoProfile", "-Command", "-")),
    "cmd": Profile("Prompt de Comando", ("/D", "/Q"), True),
    "python": Profile("Python REPL", ("-I", "-X", "utf8", "-u", "-i")),
    "node": Profile("Node.js REPL", ("-i",)),
}


def _env_root(name):
    value = os.environ.get(name)
    path = Path(value) if value else None
    return path if path and path.is_absolute() else None


def _under(root, *parts):
    return root.joinpath(*parts) if root is not None else None


def _usual_executable(profile):
    """Do not discover interpreters in the workspace, working directory, or PATH."""
    if os.name != "nt":
        return None
    system = _env_root("SystemRoot")
    program = _env_root("ProgramW6432") or _env_root("ProgramFiles")
    local = _env_root("LocalAppData")
    if profile == "powershell":
        choices = [_under(program, "PowerShell", "7", "pwsh.exe"),
                   _under(system, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")]
    elif profile == "cmd":
        choices = [_under(system, "System32", "cmd.exe")]
    elif profile == "python":
        choices = []
        for minor in range(16, 8, -1):
            for root in (_under(local, "Programs", "Python"), program):
                for suffix in ("", "-32"):
                    choices.append(_under(root, f"Python3{minor}{suffix}", "python.exe"))
            choices.append(_under(local, "Python", f"pythoncore-3.{minor}-64", "python.exe"))
    elif profile == "node":
        choices = [_under(program, "nodejs", "node.exe"),
                   _under(_env_root("ProgramFiles(x86)"), "nodejs", "node.exe"),
                   _under(local, "Programs", "nodejs", "node.exe")]
    else:
        return None
    for item in choices:
        if item is not None and item.is_file() and str(item).startswith("\\\\") is False:
            return item
    return None


def _child_environment():
    env = {key: value for key, value in os.environ.items() if key.casefold() in _BASE_ENV}
    env.update(TERM="dumb", NO_COLOR="1", FORCE_COLOR="0",
               NODE_NO_READLINE="1", NODE_REPL_HISTORY="")
    # In particular, no inherited Python/Node preload configuration or credentials.
    return env


def _interactive_environment(env):
    # VT is rendered only for explicit, manual ConPTY sessions. Plain fallback,
    # language debug actions, and task/compile output keep their old defaults.
    result = dict(env)
    for key in ("NO_COLOR", "FORCE_COLOR", "NODE_NO_READLINE"):
        result.pop(key, None)
    result.update(TERM="xterm-256color", COLORTERM="truecolor")
    return result


def _oem_encoding():
    import ctypes
    return f"cp{ctypes.windll.kernel32.GetOEMCP()}"


def _encoding(key, executable):
    if os.name == "nt" and ((key in _PROFILES and _PROFILES[key].legacy_encoding)
                            or (key == "powershell" and executable.name.casefold() == "powershell.exe")):
        return _oem_encoding()
    return "utf-8"


def _local_directory(path):
    if not isinstance(path, Path) or not path.is_absolute() or str(path).startswith("\\\\"):
        raise ValueError("Escolha uma pasta local antes de abrir a sessão.")
    if linklike(path) or not path.is_dir():
        raise ValueError("A pasta da sessão não está disponível.")
    resolved = path.resolve(strict=True)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        drive_type = ctypes.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        drive_type.argtypes = (wintypes.LPCWSTR,)
        drive_type.restype = wintypes.UINT
        if str(resolved).startswith("\\\\") or drive_type(resolved.anchor) == 4:
            raise ValueError("A sessão só aceita uma pasta local.")
    return resolved


def _command_for_batch(executable, script):
    """Generate one fixed cmd /C invocation. No user argv or shell expansion."""
    path = str(script)
    win = PureWindowsPath(path)
    if (not win.is_absolute() or not re.fullmatch(r"[A-Za-z]:", win.drive)
            or any(ord(ch) < 32 or ord(ch) == 127 or ch in '&|<>^()%!"*?:' for ch in path[2:])):
        raise ValueError("CMD só executa arquivos com caminho local sem caracteres especiais.")
    # /S removes precisely the outer pair, leaving the quoted filename as the
    # only command token. Disable registry AutoRun and delayed expansion.
    return f'{subprocess.list2cmdline([str(executable)])} /D /Q /V:OFF /S /C ""{path}""'


def _task_names(workspace):
    manifest = workspace / "package.json"
    try:
        is_link = linklike(manifest)
    except FileNotFoundError:
        return ()
    if is_link:
        raise ValueError("Escolha uma pasta com um package.json local, não um link.")
    with open_regular_readonly(manifest) as (file, size):
        if size > MAX_TASK_MANIFEST:
            raise ValueError("O package.json ultrapassa o limite de 256 KiB.")
        data = file.read(MAX_TASK_MANIFEST + 1)
    if len(data) > MAX_TASK_MANIFEST:
        raise ValueError("O package.json ultrapassa o limite de 256 KiB.")
    try:
        root = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("O package.json precisa conter JSON UTF-8 válido.") from None
    scripts = root.get("scripts") if isinstance(root, dict) else None
    if not isinstance(scripts, dict):
        return ()
    return tuple(sorted(name for name, body in scripts.items() if _TASK_NAME.fullmatch(name)
                        and isinstance(body, str) and body.strip()))


class _PlainOutput:
    """Incrementally discard terminal control sequences; output is plain text."""
    def __init__(self):
        self.state = ""
        self.spent = 0

    def feed(self, text):
        if not self.state and "\x1b" not in text:
            return text.translate(_CONTROL)
        out = []
        for ch in text:
            if not self.state:
                if ch == "\x1b":
                    self.state = "escape"
                    self.spent = 0
                elif ord(ch) not in _CONTROL:
                    out.append(ch)
            else:
                self.spent += 1
                if self.spent > 4096 or (ch in "\r\n" and self.state in ("escape", "csi")):
                    self.state = ""
                    if ch in "\r\n":
                        out.append(ch)
                elif self.state == "escape":
                    self.state = "csi" if ch == "[" else "string" if ch in "]PX^_" else ""
                elif self.state == "csi" and "@" <= ch <= "~":
                    self.state = ""
                elif self.state == "string":
                    if ch == "\x07":
                        self.state = ""
                    elif ch == "\x1b":
                        self.state = "string-end"
                elif self.state == "string-end":
                    self.state = "" if ch in "\\\x07" else "string"
        return "".join(out)


class _WindowsJob:
    """Close exactly this process's job and its descendants, never another PID."""
    def __init__(self, process):
        import ctypes
        from ctypes import wintypes as win

        class Limits(ctypes.Structure):
            _fields_ = [
                ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", win.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
                ("active_limit", win.DWORD), ("affinity", ctypes.c_size_t),
                ("priority", win.DWORD), ("schedule", win.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [("limits", Limits), ("io", ctypes.c_uint64 * 6),
                        ("memory", ctypes.c_size_t * 4)]

        class BasicAccounting(ctypes.Structure):
            _fields_ = [("times", ctypes.c_int64 * 4), ("page_faults", win.DWORD),
                        ("total", win.DWORD), ("active", win.DWORD), ("terminated", win.DWORD)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        specs = {
            "CreateJobObjectW": (win.HANDLE, win.LPVOID, win.LPCWSTR),
            "SetInformationJobObject": (win.BOOL, win.HANDLE, win.INT, win.LPVOID, win.DWORD),
            "AssignProcessToJobObject": (win.BOOL, win.HANDLE, win.HANDLE),
            "QueryInformationJobObject": (win.BOOL, win.HANDLE, win.INT, win.LPVOID, win.DWORD, win.LPVOID),
            "CloseHandle": (win.BOOL, win.HANDLE),
        }
        for name, (ret, *args) in specs.items():
            func = getattr(kernel, name)
            func.restype, func.argtypes = ret, tuple(args)
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        self.handle, self.close_handle = job, kernel.CloseHandle
        self._handle_lock = threading.Lock()
        self._query, self._accounting = kernel.QueryInformationJobObject, BasicAccounting
        try:
            config = Extended()
            config.limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(job, 9, ctypes.byref(config), ctypes.sizeof(config)):
                raise ctypes.WinError(ctypes.get_last_error())
            # CPython's existing Win32 HANDLE binds to this exact launched process.
            # Reopening a numeric PID after exit risks touching a reused PID.
            if not kernel.AssignProcessToJobObject(job, int(process._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
        except OSError:
            self.close()
            raise

    def active_processes(self):
        import ctypes

        # The query and CloseHandle cannot race with Windows handle reuse.
        with self._handle_lock:
            if not self.handle:
                return 0
            counters = self._accounting()
            if not self._query(self.handle, 1, ctypes.byref(counters), ctypes.sizeof(counters), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return counters.active

    def close(self):
        with self._handle_lock:
            if self.handle:
                self.close_handle(self.handle)
                self.handle = None


class _WinConPty:
    """Direct pywinpty binding; no intermediary TCP socket or arbitrary command."""
    def __init__(self, argv, cwd, env):
        import ctypes
        from ctypes import wintypes as win
        from winpty import Backend, PTY, WinptyError

        self.failure = WinptyError
        self.pty = PTY(96, 28, backend=Backend.ConPTY)
        block = "\0".join(f"{k}={v}" for k, v in sorted(env.items(), key=lambda row: row[0].casefold())) + "\0"
        if not self.pty.spawn(argv[0], cwd=str(cwd), env=block, cmdline=subprocess.list2cmdline(argv[1:])):
            raise OSError("Não foi possível iniciar a sessão ConPTY.")
        self._status = None
        self._handle = self.pty.fd
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetProcessId.argtypes, kernel.GetProcessId.restype = (win.HANDLE,), win.DWORD
        self._terminate = kernel.TerminateProcess
        self._terminate.argtypes, self._terminate.restype = (win.HANDLE, win.UINT), win.BOOL
        if not self._handle or kernel.GetProcessId(self._handle) != self.pty.pid:
            # The handle belongs to the provider. Never reopen or signal an unchecked PID.
            raise OSError("O runtime ConPTY não expôs o processo esperado.")

    def poll(self):
        if self._status is None:
            try:
                if not self.pty.isalive():
                    code = self.pty.get_exitstatus()
                    self._status = -1 if code is None else code
            except self.failure:
                self._status = -1
        return self._status

    def wait(self):
        while self.poll() is None:
            time.sleep(0.05)
        return self._status

    def terminate(self):
        if self.poll() is None and not self._terminate(self._handle, 1) and self.poll() is None:
            raise OSError("Não foi possível encerrar o processo do terminal.")

    def read(self):
        return self.pty.read(blocking=False)

    def resize(self, cols, rows):
        try:
            self.pty.set_size(cols, rows)
        except self.failure as exc:
            raise OSError("Não foi possível redimensionar o terminal.") from exc

    def write(self, data):
        self.pty.write(data.decode("utf-8"))


def _spawn_conpty(argv, cwd, env):
    if os.name != "nt":
        return None
    try:
        from winpty import WinptyError
    except (ImportError, OSError):
        return None
    try:
        return _WinConPty(argv, cwd, env)
    except (WinptyError, OSError):
        return None

class _InspectorBanner:
    """Use only Node's initial stderr announcement, never probe/open a port."""
    def __init__(self):
        self.initial = ""
        self.done = False
        self.port = None
        self.endpoint = None
        self.ending = False
        self.tail = ""

    def _observe_exit(self, text):
        if self.endpoint is not None and not self.ending:
            combined = self.tail + text
            self.ending = f"\n{_DISCONNECT}\n" in combined.replace("\r\n", "\n")
            self.tail = combined[-len(_DISCONNECT)-4:]
        return text

    def feed(self, text):
        if self.done:
            return self._observe_exit(text)
        self.initial += text
        index = self.initial.find("\n")
        if index < 0 and len(self.initial) <= 160:
            return ""
        text, self.initial, self.done = self.initial, "", True
        first, tail = (text[:index+1], text[index+1:]) if index >= 0 else (text, "")
        match = _INSPECTOR.fullmatch(first)
        if match and 0 < int(match[1]) <= 65535:
            self.port = int(match[1])
            self.endpoint = first.strip().removeprefix("Debugger listening on ")
            return f"Node Inspector local em 127.0.0.1:{self.port}\n" + self._observe_exit("\n" + tail).removeprefix("\n")
        return text


class _Session:
    def __init__(self, proc, job, profile, label, cwd, kind, encoding, conpty=False):
        self.id = secrets.token_urlsafe(18)
        self.process = proc
        self.job = job
        self.profile, self.label, self.cwd, self.kind = profile, label, cwd, kind
        self.encoding = encoding
        self.conpty = conpty
        self.interactive = bool(conpty and kind == "terminal" and profile in _PROFILES)
        self.lock = threading.Lock()
        self.chunks = deque(maxlen=MAX_CHUNKS)
        self.seq = 0
        self.ended_readers = 0
        self.exit_code = None
        self.stop_event = threading.Event()
        self.pending = Queue(maxsize=16)
        self.inspector = _InspectorBanner() if kind == "debug" else None
        self.port = None
        self.inspector_ending = False

    def begin(self):
        if self.conpty:
            threading.Thread(target=self._read_conpty, daemon=True).start()
        else:
            for name in ("stdout", "stderr"):
                threading.Thread(target=self._read, args=(name,), daemon=True).start()
        if self.kind == "terminal":
            threading.Thread(target=self._write_conpty if self.conpty else self._write, daemon=True).start()
        threading.Thread(target=self._reap, daemon=True).start()

    def describe(self):
        return {"id": self.id, "profile": self.profile, "label": self.label,
                "kind": self.kind, "folder": self.cwd.name or str(self.cwd),
                "transport": "conpty" if self.conpty else "pipes", "interactive": self.interactive}

    def _read(self, stream):
        pipe = getattr(self.process, stream)
        decoder = codecs.getincrementaldecoder(self.encoding)("replace")
        formatter = _PlainOutput()
        inspector = self.inspector if stream == "stderr" else None
        try:
            while True:
                raw = pipe.read(READ_SIZE)
                text = decoder.decode(raw, final=not raw)
                if inspector:
                    text = inspector.feed(text)
                    if not raw and not inspector.done:
                        text += inspector.initial
                text = formatter.feed(text)
                with self.lock:
                    if inspector:
                        self.port = inspector.port
                        self.inspector_ending = inspector.ending
                    if text:
                        self.seq += 1
                        self.chunks.append({"seq": self.seq, "text": text, "stream": stream})
                if not raw:
                    break
        except (OSError, ValueError):
            pass
        finally:
            pipe.close()
            with self.lock:
                self.ended_readers += 1

    def _read_conpty(self):
        formatter = _PlainOutput()
        quiet = 0
        try:
            while True:
                text = self.process.read()
                if text:
                    quiet = 0
                    with self.lock:
                        for start in range(0, len(text), READ_SIZE):
                            raw = text[start:start+READ_SIZE]
                            plain = formatter.feed(raw)
                            if not plain and not self.interactive:
                                continue
                            self.seq += 1
                            row = {"seq": self.seq, "text": plain, "stream": "stdout"}
                            # Keep search/log text compatible and don't store two
                            # identical copies of an ordinary terminal chunk.
                            if self.interactive and raw != plain:
                                row["raw"] = raw
                            self.chunks.append(row)
                else:
                    if self.stop_event.is_set():
                        quiet += 1
                        if quiet >= 4:
                            break
                    time.sleep(0.025)
        except (OSError, EOFError, self.process.failure):
            pass
        finally:
            with self.lock:
                self.ended_readers = 2  # ConPTY combines stdout and stderr.

    def _write_conpty(self):
        try:
            while not self.stop_event.is_set():
                try:
                    data = self.pending.get(timeout=0.1)
                except Empty:
                    continue
                if not self.stop_event.is_set():
                    self.process.write(data)
        except (OSError, EOFError, self.process.failure):
            pass

    def _write(self):
        pipe = self.process.stdin
        try:
            while not self.stop_event.is_set():
                try:
                    data = self.pending.get(timeout=0.1)
                except Empty:
                    continue
                view = memoryview(data)
                while view and not self.stop_event.is_set():
                    written = pipe.write(view)
                    if not written:
                        return
                    view = view[written:]
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            pipe.close()

    def _reap(self):
        status = self.process.wait()
        self.stop_event.set()
        with self.lock:
            if self.job:
                self.job.close()
            self.exit_code = status

    def input(self, text):
        if self.kind != "terminal" or self.stop_event.is_set() or self.process.poll() is not None:
            raise ValueError("A sessão não está aceitando comandos.")
        if not isinstance(text, str) or len(text) > MAX_INPUT or any(ord(c) < 32 or ord(c) == 127 for c in text):
            raise ValueError("Envie uma única linha, de até 4096 bytes.")
        try:
            raw = text.encode(self.encoding)
        except UnicodeEncodeError:
            raise ValueError("O terminal não aceita um dos caracteres da linha.") from None
        if len(raw) > MAX_INPUT:
            raise ValueError("O limite é de 4096 bytes por linha.")
        try:
            self.pending.put_nowait(raw + (b"\r" if self.conpty else b"\n"))
        except Full:
            raise RuntimeError("O terminal ainda está processando entradas. Tente de novo.") from None
        return {"written": len(raw) + 1}

    def terminal_write(self, data):
        """Queue a raw UTF-8 event. Never append Return or replay prior input."""
        if not self.interactive:
            raise LocalizedValueError("Esta sessão não aceita entrada de pseudoterminal.")
        if self.stop_event.is_set() or self.process.poll() is not None:
            raise ValueError("A sessão não está aceitando comandos.")
        message = "A entrada do terminal deve ter de 1 a 4096 bytes UTF-8, sem NUL."
        if not isinstance(data, str) or not 0 < len(data) <= MAX_INPUT or "\0" in data:
            raise LocalizedValueError(message)
        try:
            raw = data.encode("utf-8")
        except UnicodeEncodeError:
            raise LocalizedValueError(message) from None
        if len(raw) > MAX_INPUT:
            raise LocalizedValueError(message)
        try:
            self.pending.put_nowait(raw)
        except Full:
            raise RuntimeError("O terminal ainda está processando entradas. Tente de novo.") from None
        return {"written": len(raw)}

    def finished(self):
        with self.lock:
            return self.exit_code is not None and self.ended_readers == 2

    def poll(self, after):
        if type(after) is not int or not 0 <= after <= MAX_CURSOR:
            raise ValueError("Cursor de saída inválido.")
        with self.lock:
            first = self.chunks[0]["seq"] if self.chunks else self.seq + 1
            rows = [row for row in self.chunks if row["seq"] > after][:POLL_CHUNKS]
            exit_code = self.exit_code if self.ended_readers == 2 else None
            ports = ([{"host": "127.0.0.1", "port": self.port, "kind": "node-inspector"}]
                     if self.port and self.exit_code is None and not self.stop_event.is_set() else [])
            cursor = rows[-1]["seq"] if rows else min(after, self.seq)
            return {"chunks": rows, "next_cursor": cursor, "has_more": cursor < self.seq,
                    "running": exit_code is None, "exit_code": exit_code,
                    "dropped": after < first - 1, "ports": ports}

    def tail_text(self, max_chars=8000):
        with self.lock:
            exit_code = self.exit_code if self.ended_readers == 2 else None
            raw = "".join(row.get("text", "") for row in self.chunks)
            if len(raw) > max_chars:
                raw = raw[-max_chars:]
            return {
                "id": self.id,
                "label": self.label,
                "profile": self.profile,
                "kind": self.kind,
                "cwd": str(self.cwd),
                "running": exit_code is None,
                "exit_code": exit_code,
                "output": raw,
            }

    def interrupt(self):
        if not self.conpty or self.process.poll() is not None or self.stop_event.is_set():
            return {"interrupted": False}
        try:
            self.pending.put_nowait(b"\x03")
        except Full:
            raise RuntimeError("O terminal ainda está processando entradas. Tente de novo.") from None
        return {"interrupted": True}

    def resize(self, cols, rows):
        if type(cols) is not int or type(rows) is not int or not 20 <= cols <= 300 or not 4 <= rows <= 100:
            raise ValueError("Dimensões da sessão inválidas.")
        if not self.conpty or self.process.poll() is not None or self.stop_event.is_set():
            return {"resized": False}
        self.process.resize(cols, rows)
        return {"resized": True}

    def inspector_endpoint(self):
        with self.lock:
            if (self.inspector and self.port and not self.inspector_ending and not self.stop_event.is_set()
                    and self.process.poll() is None):
                return self.inspector.endpoint
        return None

    def stop(self):
        self.stop_event.set()
        with self.lock:
            if self.job is not None:
                self.job.close()
            # Kill-on-close may signal the job before the ConPTY provider
            # observes process exit. Its direct handle is the fallback only.
            if (self.job is None or not self.conpty) and self.process.poll() is None:
                self.process.terminate()
        return {"stopped": True}


class LocalSessions:
    """Keep child handles private. Caller supplies only native-granted local paths."""
    def __init__(self, resolve_executable=_usual_executable, spawn=subprocess.Popen, spawn_conpty=_spawn_conpty):
        self._resolve_executable = resolve_executable
        self._spawn = spawn
        self._spawn_conpty = spawn_conpty
        self._sessions = {}
        self._action_ids = {}
        self._retired_actions = {}
        self._game_artifacts = {}
        self._lock = threading.RLock()
        self._closed = False

    def profiles(self):
        return [{"id": key, "label": profile.label, "kind": "terminal",
                 "available": self._resolve_executable(key) is not None}
                for key, profile in _PROFILES.items()]

    def start(self, profile, cwd=None):
        if not isinstance(profile, str) or profile not in _PROFILES:
            raise ValueError("Perfil de terminal inválido.")
        return self._start(profile, _local_directory(Path.home() if cwd is None else cwd))

    @staticmethod
    def file_profile(path):
        if not isinstance(path, Path) or (profile := _RUN_PROFILES.get(path.suffix.casefold())) is None:
            raise ValueError("A execução aceita .js, .mjs, .cjs, .py, .ps1, .cmd e .bat.")
        return profile

    @staticmethod
    def _local_file(path):
        if (not isinstance(path, Path) or not path.is_absolute() or not path.is_file()
                or linklike(path)):
            raise ValueError("Escolha um arquivo local disponível, não um link.")
        return _local_directory(path.parent) / path.name

    def start_file(self, profile, path, cwd=None):
        """Start only the explicitly authorized saved file; no source/text/args accepted."""
        supported = self.file_profile(path)
        if profile is None:
            profile = supported
        if not isinstance(profile, str) or profile != supported:
            raise ValueError("O perfil escolhido não é compatível com esse tipo de arquivo.")
        script = self._local_file(path)
        folder = script.parent if cwd is None else _local_directory(cwd)
        return self._start_script(profile, script, folder, self._executable(profile))

    def _start_script(self, profile, script, folder, exe):
        if profile == "cmd":
            return self._start(profile, folder, kind="run", label=script.name, exe=exe,
                               commandline=_command_for_batch(exe, script))
        flags = {
            "node": ("--",),
            "python": ("-E", "-s", "-X", "utf8", "-u"),
            "powershell": ("-NoLogo", "-NoProfile", "-NonInteractive", "-File"),
        }[profile]
        return self._start(profile, folder, kind="run", label=script.name, exe=exe,
                           flags=(*flags, str(script)))

    def prepare_file(self, path, root, *, action=None):
        return prepare_run(path, root, self._resolve_executable, action=action)

    def start_prepared_file(self, plan, *, output_root=None, locale=None):
        source = self._local_file(plan.source)
        cwd = _local_directory(plan.cwd)
        if plan.action == "debug" and plan.profile == "python":
            # A real interactive stdlib debugger in the Terminal, not a new
            # default shell profile or a JavaScript inspector endpoint.
            return self._start("python-debug", cwd, label="pdb · " + source.name,
                               exe=plan.tool.path, flags=plan.flags)
        if plan.profile in _RUN_PROFILES.values():
            if plan.action != "run":
                raise LocalizedValueError("Esta ação não está disponível para este tipo de arquivo.")
            return self._start_script(plan.profile, source, cwd, plan.tool.path)
        return self._start(plan.profile, cwd, kind="run", label=source.name, exe=plan.tool.path,
                           flags=plan.flags, tool_env=plan.tool.env,
                           compiled=plan if plan.compiler else None,
                           output_root=output_root, locale=locale,
                           slot="build" if plan.action in ("build", "release") else "run")

    def start_game_build(self, project, workspace, selection, engine, *, private_root,
                         source_checksum, source_is_current, locale=None):
        from game_sequence import GameSequence

        private_root = _local_directory(private_root)
        project = self._local_file(project)
        workspace = _local_directory(workspace)
        if private_root.is_relative_to(workspace):
            raise LocalizedValueError("A área temporária de compilação precisa ficar fora do projeto.")
        with self._lock:
            previous = self._reserve_session("run")
            remembered = (project, workspace, selection, source_checksum)
            scratch = tempfile.TemporaryDirectory(prefix="obscure-game-", dir=private_root)
            def remember(artifact):
                with self._lock:
                    if self._closed:
                        return
                    self._game_artifacts.pop(remembered, None)
                    self._game_artifacts[remembered] = artifact
                    if len(self._game_artifacts) > MAX_RETAINED:
                        self._game_artifacts.pop(next(iter(self._game_artifacts)))
            try:
                process = GameSequence(
                    project=project, workspace=workspace, selection=selection, engine=engine,
                    scratch=Path(scratch.name), private_root=private_root, source_is_current=source_is_current,
                    approved_existing=self._game_artifacts.get(remembered), record_launch=remember,
                    cleanup=scratch.cleanup, env=_child_environment(),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), spawn=self._spawn,
                    job_factory=_WindowsJob if os.name == "nt" else None, locale=locale)
                session = _Session(process, None, "msbuild", project.name, project.parent, "run", "utf-8")
                return self._register_session(session, "run", previous)
            except BaseException:
                scratch.cleanup()
                raise

    def start_project_run(self, project, workspace, selection, engine, *, private_root,
                          source_is_current, record_startup, solution=None, locale=None):
        from game_sequence import GameSequence

        project = self._local_file(project)
        workspace = _local_directory(workspace)
        if private_root.is_relative_to(workspace):
            raise LocalizedValueError("A área temporária de compilação precisa ficar fora do projeto.")
        private_root.mkdir(parents=True, exist_ok=True)
        private_root = _local_directory(private_root)
        with self._lock:
            previous = self._reserve_session("run")
            scratch = tempfile.TemporaryDirectory(prefix="obscure-project-run-", dir=private_root)
            try:
                process = GameSequence(project=project, workspace=workspace, selection=selection, engine=engine,
                    scratch=Path(scratch.name), private_root=private_root, source_is_current=source_is_current,
                    approved_existing=None, record_launch=lambda _artifact: record_startup(), cleanup=scratch.cleanup,
                    env=_child_environment(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    spawn=self._spawn, job_factory=_WindowsJob if os.name == "nt" else None, locale=locale,
                    evaluation_only=True, solution=solution)
                session = _Session(process, None, "msbuild", project.name, project.parent, "run", "utf-8")
                return self._register_session(session, "run", previous)
            except BaseException:
                scratch.cleanup()
                raise

    def start_existing_executable(self, approved, *, still_granted):
        """Start a verified image under a private Windows Job before it can run."""
        from executable_run import start_verified_executable

        with self._lock:
            previous = self._reserve_session("run")
            process = start_verified_executable(approved, still_granted=still_granted,
                env=_child_environment(), job_factory=_WindowsJob,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            path = approved.artifact.path
            session = _Session(process, None, "executable", path.name, path.parent, "run", "utf-8")
            try:
                return self._register_session(session, "run", previous)
            except BaseException:
                process.terminate()
                process.wait()
                process.stdout.close()
                process.stderr.close()
                raise

    def list_tasks(self, workspace):
        return [{"id": name, "label": name} for name in _task_names(_local_directory(workspace))]

    def start_task(self, workspace, script_name):
        """Execute one declared package task; callers must confirm user intent first."""
        cwd = _local_directory(workspace)
        if (not isinstance(script_name, str) or not _TASK_NAME.fullmatch(script_name)
                or script_name not in _task_names(cwd)):
            raise ValueError("Escolha um script declarado no package.json dessa pasta.")
        node = self._executable("node")
        npm = node.parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if not npm.is_file() or linklike(npm):
            raise ValueError("O npm não foi encontrado junto à instalação padrão do Node.js.")
        shell = self._executable("cmd")
        flags = (str(npm), "--prefix", str(cwd), "--workspaces=false", "--global=false",
                 "--ignore-scripts", "--offline", "--script-shell", str(shell),
                 "--userconfig", os.devnull,
                 "run", script_name)
        return self._start("node", cwd, kind="task", label=f"npm: {script_name}", exe=node, flags=flags)

    def start_debug(self, path):
        if not isinstance(path, Path) or path.suffix.casefold() not in SCRIPT_SUFFIXES:
            raise ValueError("Escolha um arquivo local .js, .mjs ou .cjs para inspecionar.")
        script = self._local_file(path)
        return self._start("node", script.parent, kind="debug", label=f"Node Inspector • {script.name}",
                           flags=("--inspect-brk=127.0.0.1:0", "--", str(script)))

    def _executable(self, profile):
        exe = self._resolve_executable(profile)
        if exe is None or not exe.is_absolute():
            raise ValueError("Esse executável não foi encontrado nos locais de instalação padrão.")
        return exe

    def _previous_action(self, slot):
        previous = self._sessions.get(self._action_ids.get(slot)) if slot is not None else None
        if previous is not None and not previous.finished():
            raise LocalizedValueError("Há uma ação em andamento: {name}. Use Parar antes de iniciar outra.",
                                      name=previous.label)
        return previous

    def ensure_action_available(self, slot):
        # Check before showing a second native consent dialog. The actual
        # start checks again under the registry lock before any new spawn.
        with self._lock:
            if self._closed:
                raise RuntimeError("O editor está fechando.")
            self._previous_action(slot)

    def _reserve_session(self, slot=None):
        # One console per automatic purpose, but each invocation owns a fresh
        # opaque id and process tree. Never displace a still-running action.
        if self._closed:
            raise RuntimeError("O editor está fechando.")
        previous = self._previous_action(slot)
        if sum(s.process.poll() is None for s in self._sessions.values()) >= MAX_RUNNING:
            raise LocalizedValueError("Há {count} sessões ativas. Encerre uma antes de continuar.", count=MAX_RUNNING)
        while len(self._sessions) - int(previous is not None) >= MAX_RETAINED:
            protected = set(self._action_ids.values())
            expired = next((key for key, s in self._sessions.items() if key not in protected and s.finished()), None)
            if expired is None:
                raise RuntimeError("Limite de sessões atingido.")
            self._sessions.pop(expired)
        return previous

    def _register_session(self, session, slot, previous):
        # Start before retiring history. If starting fails the prior console
        # remains available and the caller handles disposal of the newcomer.
        self._sessions[session.id] = session
        try:
            session.begin()
        except BaseException:
            self._sessions.pop(session.id, None)
            raise
        result = session.describe()
        if slot is not None:
            result["slot"] = slot
            self._action_ids[slot] = session.id
            if previous is not None:
                self._sessions.pop(previous.id, None)
                # At most one finished predecessor per slot can finish a slow
                # poll. Retired IDs no longer accept any process-control call.
                self._retired_actions[slot] = previous
                result["replacesId"] = previous.id
        return result

    def _start(self, profile, cwd, *, kind="terminal", label=None, exe=None, flags=None,
               commandline=None, tool_env=(), compiled=None, output_root=None, locale=None, slot=None):
        slot = slot or {"run": "run", "task": "task"}.get(kind)
        with self._lock:
            previous = self._reserve_session(slot)
            exe = exe or self._executable(profile)
            flags = _PROFILES[profile].flags if flags is None else flags
            label = label or _PROFILES[profile].label
            env = _child_environment()
            for key, value in tool_env:
                for existing in tuple(env):
                    if existing.casefold() == key.casefold():
                        del env[existing]
                env[key] = value
            encoding, conpty = "utf-8", False
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = None
            if compiled:
                from compiled_run import spawn_build, spawn_sequence
                job_factory = _WindowsJob if os.name == "nt" else None
                # Redirected cl.exe diagnostics use the Windows OEM page,
                # unlike UTF-8 output from the newly compiled program.
                compiler_encoding = _oem_encoding() if os.name == "nt" and compiled.tool.flavor == "msvc" else None
                if compiled.action == "run":
                    scratch = tempfile.TemporaryDirectory(prefix="obscure-run-")
                    output = Path(scratch.name) / "program.exe"
                    try:
                        proc = spawn_sequence(compiler_argv(compiled, output), (str(output),),
                                              artifact=output, build_cwd=output.parent, cwd=cwd, env=env,
                                              creationflags=creationflags, spawn=self._spawn,
                                              job_factory=job_factory, cleanup=scratch.cleanup,
                                              compiler_encoding=compiler_encoding)
                    except BaseException:
                        scratch.cleanup()
                        raise
                else:
                    from build_artifacts import remove_failed_build, reserve_build_directory
                    output_dir = reserve_build_directory(output_root)
                    classes = compiled.compiler == "javac"
                    output = output_dir / ("classes" if classes else "program.exe")
                    cleanup = lambda: remove_failed_build(output_dir)
                    try:
                        proc = spawn_build(compiler_argv(compiled, output), artifact=output,
                                           cwd=output_dir, env=env, creationflags=creationflags, spawn=self._spawn,
                                           job_factory=job_factory, cleanup=cleanup, directory_artifact=classes,
                                           success=translate(locale, "Resultado da compilação: {path}", path=output),
                                           compiler_encoding=compiler_encoding)
                    except BaseException:
                        cleanup()
                        raise
            elif kind == "terminal":
                tty_flags = ("-NoLogo", "-NoProfile") if profile == "powershell" else flags
                pty_env = _interactive_environment(env) if profile in _PROFILES else env
                proc = self._spawn_conpty([str(exe), *tty_flags], cwd, pty_env)
                conpty = proc is not None
            if proc is None:
                encoding = _encoding(profile, exe)
                direct = {"executable": str(exe)} if commandline is not None else {}
                proc = self._spawn(commandline if commandline is not None else [str(exe), *flags],
                                   cwd=str(cwd), env=env, shell=False,
                                   stdin=subprocess.PIPE if kind == "terminal" else subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                                   creationflags=creationflags, **direct)
            try:
                job = _WindowsJob(proc) if not compiled and os.name == "nt" and proc.poll() is None else None
            except OSError:
                # A host job can forbid nesting. Still control the exact direct child handle.
                job = None
            session = _Session(proc, job, profile, label, cwd, kind, encoding, conpty)
            return self._register_session(session, slot, previous)

    def _get(self, key, *, allow_retired=False):
        with self._lock:
            session = self._sessions.get(key) if isinstance(key, str) else None
            if session is None and allow_retired and isinstance(key, str):
                session = next((row for row in self._retired_actions.values() if row.id == key), None)
            if session is None:
                raise ValueError("Sessão de terminal inválida ou encerrada.")
            return session

    def input(self, key, text):
        return self._get(key).input(text)

    def terminal_write(self, key, data):
        return self._get(key).terminal_write(data)

    def poll(self, key, after=0):
        return self._get(key, allow_retired=True).poll(after)

    def list_terminal_snapshots(self, max_chars=8000):
        with self._lock:
            sessions = list(self._sessions.values())[-8:]
        return [session.tail_text(max_chars=max_chars) for session in reversed(sessions)]

    def stop(self, key):
        return self._get(key).stop()

    def resize(self, key, cols, rows):
        return self._get(key).resize(cols, rows)

    def interrupt(self, key):
        return self._get(key).interrupt()

    def inspector_endpoint(self, key):
        """Internal only: its capability URL must never be returned to web UI."""
        return self._get(key).inspector_endpoint()

    def inspector_ending(self, key):
        session = self._get(key, allow_retired=True)
        with session.lock:
            return session.inspector_ending

    def close_all(self):
        with self._lock:
            self._closed = True
            self._game_artifacts.clear()
            self._action_ids.clear()
            self._retired_actions.clear()
            sessions, self._sessions = tuple(self._sessions.values()), {}
        for session in sessions:
            try:
                session.stop()
            except OSError:
                # A process may already have exited between poll and terminate.
                continue

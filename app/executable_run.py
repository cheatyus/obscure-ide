"""Verify and run one natively chosen Windows image, independently of build tools."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import threading
import unicodedata

from compiled_run import _quiet, _start_suspended_windows, wait_for_owned_tree
from game_sequence import _identity, _process_image, pin_image
from host_locale import LocalizedValueError
from msbuild_game import Artifact, _part_ok, _snapshot
from msbuild_run import _plain


@dataclass(frozen=True)
class ExecutableApproval:
    artifact: Artifact
    root: Path


def require_windows():
    if os.name != "nt":
        raise LocalizedValueError("A execução de executáveis requer Windows.")


def _valid_path(path, root):
    if (not isinstance(path, Path) or not isinstance(root, Path) or not root.is_absolute()
            or path.suffix.casefold() != ".exe" or not path.is_relative_to(root) or path == root
            or not all(_part_ok(part) for part in path.parts[1:])
            or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in str(path))
            or not _plain(path)):
        return False
    return path.resolve(strict=True) == path


def _has_download_origin(path):
    # Do not remove the Windows attachment mark or bypass its normal review.
    # Treat any such marker (including an empty stream) conservatively.
    if os.name != "nt":
        return False
    try:
        with open(str(path) + ":Zone.Identifier", "rb"):
            return True
    except FileNotFoundError:
        return False


def inspect_executable(path, root):
    try:
        valid = _valid_path(path, root)
        artifact = _snapshot(path, None) if valid else None
        if artifact is None or not _valid_path(path, root):
            raise ValueError
    except (OSError, ValueError, RuntimeError):
        raise LocalizedValueError("Selecione um .exe local válido do Windows.") from None
    if _has_download_origin(path):
        raise LocalizedValueError("O Windows marcou este arquivo como baixado. O Obscure não vai iniciá-lo.")
    return ExecutableApproval(artifact, root)


class _OwnedExecutable:
    """No command input; exact process and descendants close with the Terminal."""
    def __init__(self, child, job, stdout, stderr):
        self.child, self.job, self.stdout, self.stderr = child, job, stdout, stderr
        self._lock = threading.Lock()
        self._ended = threading.Event()
        self._stopped = threading.Event()
        self._waiting = False
        self._status = None

    def poll(self):
        with self._lock:
            return self._status

    def wait(self):
        with self._lock:
            already_waiting = self._waiting
            self._waiting = True
        if already_waiting:
            self._ended.wait()
            return self._status
        status = 1
        try:
            status = self.child.wait()
            # Job accounting can retain an exited process while a handle
            # still references it. Release our primary handle before waiting
            # for the exact Job's remaining members.
            with self._lock:
                primary, self.child = self.child, None
                primary.close()
            wait_for_owned_tree(self.job, self._stopped)
        except OSError:
            status = 1
        finally:
            with self._lock:
                _quiet(self.job.close)
                if self.child is not None:
                    _quiet(self.child.close)
                self._status = 130 if self._stopped.is_set() else status
                self._ended.set()
        return self._status

    def terminate(self):
        with self._lock:
            if self._status is None and not self._stopped.is_set():
                self._stopped.set()
                self.job.close()


def start_verified_executable(approved, *, still_granted, env, creationflags, job_factory):
    """Revalidate consent with a non-write/non-delete-shared hold through resume."""
    require_windows()
    image, root = approved.artifact, approved.root
    path = image.path
    verified = (image.device, image.inode, image.size, image.mtime, image.ctime)
    opened = []
    child = job = None

    def pipe():
        reader, writer = os.pipe()
        ends = os.fdopen(reader, "rb", buffering=0), os.fdopen(writer, "wb", buffering=0)
        opened.extend(ends)
        return ends

    def changed():
        return LocalizedValueError("O executável mudou após a confirmação. Nada foi iniciado.")

    def check_grant():
        if not still_granted() or not _valid_path(path, root):
            raise changed()
        if _has_download_origin(path):
            raise LocalizedValueError("O Windows marcou este arquivo como baixado. O Obscure não vai iniciá-lo.")

    try:
        check_grant()
        with pin_image(path) as held:
            pinned_identity = _identity(os.fstat(held.fileno()))
            try:
                current = _snapshot(path, None)
            except (OSError, ValueError, RuntimeError):
                raise changed() from None
            if current != image or pinned_identity[:4] != verified[:4]:
                raise changed()

            def before_resume(child):
                check_grant()
                if (_identity(os.fstat(held.fileno())) != pinned_identity
                        or _identity(path.lstat()) != verified or _process_image(child) != path):
                    raise changed()

            stdout, output = pipe()
            stderr, errors = pipe()
            child, job = _start_suspended_windows((str(path),), path.parent, env, creationflags,
                                                  output, errors, job_factory, before_resume)
        # Only the exact child inherits the write pipes. Readers see EOF on exit/Stop.
        output.close()
        errors.close()
        return _OwnedExecutable(child, job, stdout, stderr)
    except BaseException:
        if job is not None:
            _quiet(job.close)
        if child is not None:
            _quiet(child.wait)
            _quiet(child.close)
        for stream in opened:
            _quiet(stream.close)
        raise

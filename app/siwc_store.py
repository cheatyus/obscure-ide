"""Atomically persisted local ChatGPT registrations, encrypted by native DPAPI."""
import contextlib
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

try:
    from .siwc_oidc import SignInError
except ImportError:
    from siwc_oidc import SignInError


_LIMIT = 2 * 1024 * 1024


class ProtectedPlanStore:
    def __init__(self, directory, *, dpapi):
        if not callable(dpapi):
            raise SignInError("storage_encryption_unavailable")
        self._directory = Path(directory)
        self._path = self._directory / "chatgpt-plan.dpapi"
        self._lock_path = self._directory / "chatgpt-plan.lock"
        self._encrypt = dpapi

    def _check(self, path):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise SignInError("plan_store_unsafe")

    @contextlib.contextmanager
    def transaction(self):
        self._check(self._directory)
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check(self._lock_path)
        self._check(self._path)
        with self._lock_path.open("a+b") as lock:
            self._acquire(lock)
            try:
                if self._path.exists():
                    with self._path.open("rb") as saved:
                        ciphertext = saved.read(_LIMIT + 1)
                    if len(ciphertext) > _LIMIT:
                        raise SignInError("plan_store_invalid")
                    original = self._encrypt(ciphertext, True)
                    data = json.loads(original)
                    if not isinstance(data, dict) or not isinstance(data.get("accounts"), dict):
                        raise SignInError("plan_store_invalid")
                else:
                    original = None
                    data = {"host_id": "urn:uuid:" + str(uuid.uuid4()), "accounts": {}, "active": None}
                yield data
                updated = self._encode(data)
                if original != updated:
                    self._write(self._encrypt(updated, False))
            finally:
                self._release(lock)

    @staticmethod
    def _encode(data):
        result = json.dumps(data, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")
        if len(result) > _LIMIT:
            raise SignInError("plan_store_size")
        return result

    def _write(self, ciphertext):
        if not isinstance(ciphertext, bytes) or not ciphertext or len(ciphertext) > _LIMIT:
            raise SignInError("plan_store_invalid")
        fd, name = tempfile.mkstemp(prefix=".chatgpt-plan-", dir=self._directory)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(ciphertext)
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, self._path)
        finally:
            Path(name).unlink(missing_ok=True)

    @staticmethod
    def _acquire(lock):
        if os.name == "nt":
            import msvcrt
            if os.fstat(lock.fileno()).st_size == 0:
                lock.write(b"0")
                lock.flush()
            def acquire():
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            def acquire():
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + 2
        while True:
            try:
                acquire()
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise SignInError("plan_store_busy") from None
                time.sleep(0.05)

    @staticmethod
    def _release(lock):
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

"""One stoppable terminal job for a trusted compiler then its private artifact."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import stat
import subprocess
import threading

from workspace import linklike


def _quiet(action):
    try:
        action()
    except (OSError, ValueError, RuntimeError):
        pass


class _WinStage:
    """Own a process handle, not a numeric PID that may be reused."""
    def __init__(self, handle, api):
        self._handle, self.api = handle, api

    def wait(self):
        self.api.WaitForSingleObject(self._handle, self.api.INFINITE)
        return self.api.GetExitCodeProcess(self._handle)

    def terminate(self):
        if self.api.WaitForSingleObject(self._handle, 0) == self.api.WAIT_TIMEOUT:
            try:
                self.api.TerminateProcess(self._handle, 1)
            except OSError:
                if self.api.WaitForSingleObject(self._handle, 0) == self.api.WAIT_TIMEOUT:
                    raise

    def close(self):
        self.api.CloseHandle(self._handle)


def _start_suspended_windows(argv, cwd, env, flags, stdout, stderr, make_job):
    """Attach the suspended compiler/program before it can start descendants."""
    import _winapi
    import ctypes
    from ctypes import wintypes
    import msvcrt

    parent = _winapi.GetCurrentProcess()
    inherits = []
    try:
        with open(os.devnull, "rb") as stdin:
            for stream in (stdin, stdout, stderr):
                fd = msvcrt.get_osfhandle(stream.fileno())
                inherits.append(_winapi.DuplicateHandle(parent, fd, parent, 0, True,
                                                        _winapi.DUPLICATE_SAME_ACCESS))
            startup = subprocess.STARTUPINFO(
                dwFlags=subprocess.STARTF_USESTDHANDLES,
                hStdInput=inherits[0], hStdOutput=inherits[1], hStdError=inherits[2],
                lpAttributeList={"handle_list": inherits},
            )
            process, thread, _, _ = _winapi.CreateProcess(
                argv[0], subprocess.list2cmdline(argv), None, None, True,
                flags | 0x00000004, env, str(cwd), startup,  # CREATE_SUSPENDED
            )
    finally:
        for handle in inherits:
            _quiet(lambda h=handle: _winapi.CloseHandle(h))
    child = _WinStage(process, _winapi)
    job = None
    try:
        job = make_job(child)
        if job is None:
            raise OSError(errno.ENOSYS, os.strerror(errno.ENOSYS))
        resume = ctypes.WinDLL("kernel32", use_last_error=True).ResumeThread
        resume.argtypes, resume.restype = (wintypes.HANDLE,), wintypes.DWORD
        if resume(thread) == 0xffffffff:
            raise ctypes.WinError(ctypes.get_last_error())
        return child, job
    except BaseException:
        # No child instruction has run on failed assignment/resume.
        if job is not None:
            _quiet(job.close)
        _quiet(child.terminate)
        _quiet(child.wait)
        _quiet(child.close)
        raise
    finally:
        _quiet(lambda: _winapi.CloseHandle(thread))


class _Sequence:
    """Popen subset used by the terminal reader/reaper, spanning both stages."""
    def __init__(self, build, run, artifact, cwd, build_cwd, env, flags, spawn, job_factory, cleanup,
                 *, keep_success=False, success=None, directory_artifact=False):
        self.run, self.artifact, self.cwd = run, artifact, cwd
        self.env, self.flags, self.spawn, self.job_factory = env, flags, spawn, job_factory
        self.cleanup = cleanup
        self.keep_success, self.success, self.directory_artifact = keep_success, success, directory_artifact
        self.lock = threading.RLock()
        self.exited = threading.Event()
        self.status = None
        self.waiting = self.stopped = False
        opened = []
        try:
            if (not self.artifact.is_absolute() or os.path.lexists(self.artifact)
                    or (run is not None and (not run or Path(run[0]) != self.artifact))):
                raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))
            if directory_artifact:
                self.artifact.mkdir()
            for _ in range(2):
                read_fd, write_fd = os.pipe()
                opened.extend((os.fdopen(read_fd, "rb", buffering=0), os.fdopen(write_fd, "wb", buffering=0)))
            self.stdout, self.output, self.stderr, self.errors = opened
            self.child, self.job = self._launch(build, build_cwd)
        except BaseException:
            for file in opened:
                _quiet(file.close)
            if cleanup is not None:
                _quiet(cleanup)
            raise

    def _launch(self, argv, cwd):
        if os.name == "nt" and self.spawn is subprocess.Popen:
            if self.job_factory is None:
                raise OSError(errno.ENOSYS, os.strerror(errno.ENOSYS))
            return _start_suspended_windows(argv, cwd, self.env, self.flags, self.output, self.errors, self.job_factory)
        child = self.spawn(argv, cwd=str(cwd), env=self.env, shell=False, stdin=subprocess.DEVNULL,
                           stdout=self.output, stderr=self.errors, creationflags=self.flags)
        try:
            job = self.job_factory(child) if self.job_factory is not None else None
        except BaseException:
            _quiet(child.terminate)
            _quiet(child.wait)
            raise
        return child, job

    def poll(self):
        with self.lock:
            return self.status

    def _end_stage(self):
        if self.job is not None:
            _quiet(self.job.close)
            self.job = None
        if isinstance(self.child, _WinStage):
            _quiet(self.child.close)
        self.child = None

    def wait(self):
        with self.lock:
            already_waiting = self.waiting
            self.waiting = True
        if already_waiting:
            self.exited.wait()
            return self.status
        status = 1
        try:
            status = self.child.wait()
            with self.lock:
                self._end_stage()
                if status == 0 and not self.stopped:
                    info = self.artifact.lstat()
                    regular = stat.S_ISDIR(info.st_mode) if self.directory_artifact else stat.S_ISREG(info.st_mode)
                    if not regular or linklike(self.artifact):
                        raise OSError(errno.EINVAL, os.strerror(errno.EINVAL), str(self.artifact))
                    if self.directory_artifact and not any(
                            entry.is_file() and not linklike(entry) for entry in self.artifact.rglob("*.class")):
                        raise OSError(errno.ENOENT, os.strerror(errno.ENOENT), str(self.artifact))
                    if self.run is not None:
                        self.child, self.job = self._launch(self.run, self.cwd)
                    elif self.success is not None:
                        _quiet(lambda: self.output.write(("\n" + self.success + "\n").encode("utf-8", "replace")))
                running = self.child
            if running is not None:
                status = running.wait()
                with self.lock:
                    self._end_stage()
        except (OSError, ValueError) as exc:
            _quiet(lambda: self.errors.write((str(exc) + "\n").encode("utf-8", "replace")))
            status = 1
        finally:
            with self.lock:
                try:
                    if self.child is not None:
                        if self.job is None:
                            _quiet(self.child.terminate)
                        self._end_stage()
                    _quiet(self.output.close)
                    _quiet(self.errors.close)
                    if self.cleanup is not None and (not self.keep_success or status != 0 or self.stopped):
                        _quiet(self.cleanup)
                finally:
                    self.status = status if not self.stopped or status else 1
                    self.exited.set()
        return self.status

    def terminate(self):
        with self.lock:
            if self.status is not None or self.stopped:
                return
            self.stopped = True
            if self.job is not None:
                self.job.close()
                self.job = None
            elif self.child is not None:
                self.child.terminate()


def spawn_sequence(build_argv, run_argv, *, artifact, cwd, env, creationflags, spawn,
                   job_factory=None, cleanup=None, build_cwd=None):
    """Start compilation; terminal calls wait() to run the second stage, only on success.

    The caller gives an absolute path in an app-created temporary directory,
    not a predicted output path inside the user's workspace. The sequence
    owns that directory's cleanup once this function is called.
    """
    return _Sequence(list(build_argv), list(run_argv), Path(artifact), cwd, build_cwd or cwd,
                     env, creationflags, spawn, job_factory, cleanup)


def spawn_build(build_argv, *, artifact, cwd, env, creationflags, spawn,
                job_factory=None, cleanup=None, success=None, directory_artifact=False):
    """Build only. Keep the private output on success; never launch the artifact."""
    return _Sequence(list(build_argv), None, Path(artifact), cwd, cwd, env, creationflags, spawn,
                     job_factory, cleanup, keep_success=True, success=success,
                     directory_artifact=directory_artifact)

"""One owned, cancellable evaluate/build/launch sequence for an approved C++ project."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
import os
from pathlib import Path
import subprocess
import threading

from compiled_run import _quiet, _start_suspended_windows, wait_for_owned_tree
from host_locale import LocalizedValueError, error_text, translate
from msbuild_game import (PROBE_MANIFEST, VerifiedGame, _within, plan_game_build, plan_property_probe,
                          same_verified_game, snapshot_game_target, verify_game_build, verify_property_probe)


class _Cancelled(Exception):
    """The Terminal's Stop button owns cancellation even between process stages."""


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _image_identity(game):
    image = game.artifact
    return (image.device, image.inode, image.size, image.mtime, image.ctime)


def _pin_image(game):
    return pin_image(game.path)


@contextmanager
def pin_image(path):
    """Keep the verified image readable but not replaceable through Windows launch."""
    if os.name != "nt":
        with path.open("rb") as file:  # isolated POSIX fixture only; no native PE spawn
            yield file
        return

    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file, close_handle = kernel.CreateFileW, kernel.CloseHandle
    open_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_file.restype = wintypes.HANDLE
    raw = open_file(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT.
    if raw == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(raw, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close_handle(raw)
        raise
    try:
        file = os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise
    with file:
        yield file


def _process_image(stage):
    import ctypes
    from ctypes import wintypes

    query = ctypes.WinDLL("kernel32", use_last_error=True).QueryFullProcessImageNameW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL
    capacity = wintypes.DWORD(32768)
    result = ctypes.create_unicode_buffer(capacity.value)
    if not query(stage._handle, 0, result, ctypes.byref(capacity)):
        raise ctypes.WinError(ctypes.get_last_error())
    value = result.value
    if value.startswith("\\\\?\\") and not value.startswith("\\\\?\\UNC\\"):
        value = value[4:]
    return Path(value)


class GameSequence:
    """Popen subset consumed by the existing Terminal reader/reaper.

    The only workspace subprocesses are the approved installed MSBuild and
    its verified primary PE. App-owned scratch alone is cleaned on exit.
    """
    def __init__(self, *, project, workspace, selection, engine, scratch, private_root,
                 source_is_current, approved_existing, record_launch, cleanup,
                 env, creationflags, spawn, job_factory, locale=None, evaluation_only=False, solution=None):
        self.project, self.workspace, self.selection, self.engine = project, workspace, selection, engine
        self.scratch, self.private_root = scratch, private_root
        self.source_is_current = source_is_current
        self.approved_existing, self.record_launch = approved_existing, record_launch
        self.cleanup, self.env, self.flags = cleanup, env, creationflags
        self.spawn, self.job_factory, self.locale = spawn, job_factory, locale
        self.evaluation_only, self.solution = evaluation_only, solution
        self.native = os.name == "nt" and spawn is subprocess.Popen
        self.lock = threading.RLock()
        self.cancel, self.exited = threading.Event(), threading.Event()
        self._waiting, self.status, self.child, self.job = False, None, None, None

        opened = []
        try:
            if spawn is subprocess.Popen and not self.native:
                raise LocalizedValueError("A execução de jogos C++ requer Windows.")
            for _ in range(2):
                r, w = os.pipe()
                opened.extend((os.fdopen(r, "rb", buffering=0), os.fdopen(w, "wb", buffering=0)))
            self.stdout, self._output, self.stderr, self._errors = opened
        except BaseException:
            for file in opened:
                _quiet(file.close)
            _quiet(cleanup)
            raise

    def _say(self, stream, message, **values):
        text = translate(self.locale, message, **values)
        _quiet(lambda: stream.write((text + "\n").encode("utf-8", "replace")))

    def _check(self):
        if self.cancel.is_set():
            raise _Cancelled()

    def _source(self):
        self._check()
        if not self.source_is_current():
            raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")

    def _check_image(self, child, game, held, pinned_identity):
        self._check()
        verified_identity = _image_identity(game)
        if (not _within(game.path, self.plan.workspace)
                or _identity(os.fstat(held.fileno())) != pinned_identity
                or pinned_identity[:4] != verified_identity[:4]
                or _identity(game.path.lstat()) != verified_identity
                or (child is not None and _process_image(child) != game.path)):
            raise LocalizedValueError("O executável mudou após a confirmação. Nada foi iniciado."
                if getattr(self, "evaluation_only", False) else "O executável mudou depois da compilação. Nada foi iniciado.")
        self._check()

    def _end_stage(self, child):
        if self.job is not None:
            _quiet(self.job.close)
            self.job = None
        if self.native and self.child is child:
            _quiet(child.close)
        self.child = None

    def _stage(self, argv, cwd, *, launch_image=None, started=None, timeout=None,
               timeout_error="O MSBuild não respondeu à verificação de compatibilidade."):
        if launch_image is not None:
            argv = (str(launch_image.path),)
        # Pin and validate outside the lifecycle lock. Stop can cancel while a
        # large executable is still being hashed.
        held = _pin_image(launch_image) if launch_image is not None else nullcontext()
        with held as file:
            pinned_identity = _identity(os.fstat(file.fileno())) if file is not None else None
            if launch_image is not None and not same_verified_game(self.plan, launch_image):
                raise LocalizedValueError("O executável mudou após a confirmação. Nada foi iniciado."
                    if self.evaluation_only else "O executável mudou depois da compilação. Nada foi iniciado.")

            def before_resume(child):
                if launch_image is None:
                    self._check()
                else:
                    if self.evaluation_only:
                        from executable_run import _has_download_origin
                        if _has_download_origin(launch_image.path):
                            raise LocalizedValueError("O Windows marcou este arquivo como baixado. O Obscure não vai iniciá-lo.")
                    self._check_image(child, launch_image, file, pinned_identity)

            with self.lock:
                self._check()
                if self.native:
                    if self.job_factory is None:
                        raise LocalizedValueError("Não foi possível controlar o processo do jogo.")
                    child, job = _start_suspended_windows(argv, cwd, self.env, self.flags, self._output, self._errors,
                                                         self.job_factory, before_resume)
                else:
                    before_resume(None)
                    child = self.spawn(list(argv), cwd=str(cwd), env=self.env, shell=False, stdin=subprocess.DEVNULL,
                                       stdout=self._output, stderr=self._errors, creationflags=self.flags)
                    try:
                        job = self.job_factory(child) if self.job_factory is not None else None
                    except BaseException:
                        _quiet(child.terminate)
                        _quiet(child.wait)
                        raise
                self.child, self.job = child, job

        try:
            if started is not None:
                started()
            if timeout is None:
                code = child.wait()
                if self.native and launch_image is not None and job is not None:
                    # Only the verified final image may intentionally hand off
                    # to a child. MSBuild probe/build stages still close their
                    # jobs immediately on exit, so build workers never linger.
                    with self.lock:
                        self.child = None
                        child.close()
                    wait_for_owned_tree(job, self.cancel)
                return code
            try:
                return child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                with self.lock:
                    if self.job is not None:
                        _quiet(self.job.close)
                        self.job = None
                    else:
                        _quiet(child.terminate)
                _quiet(child.wait)
                raise LocalizedValueError(timeout_error) from None
        finally:
            with self.lock:
                self._end_stage(child)

    def _evaluate(self):
        self._source()
        probe_root = self.scratch / "probe"
        probe_root.mkdir()
        (probe_root / "ObscureProbe.proj").write_bytes(PROBE_MANIFEST)
        probe = plan_property_probe(self.engine, scratch=probe_root, private_root=self.private_root)
        probe_exit = self._stage(probe.argv, probe.cwd, timeout=8) if self.native else self._stage(probe.argv, probe.cwd)
        self._check()
        capability = verify_property_probe(probe, exit_code=probe_exit)
        if capability is None:
            raise LocalizedValueError("Este MSBuild não consegue verificar o executável produzido.")
        self.plan = plan_game_build(self.project, self.workspace, self.selection, capability=capability,
                                    scratch=self.scratch, private_root=self.private_root, solution=self.solution,
                                    evaluation_only=self.evaluation_only)
        self._source()
        if self.native and self.evaluation_only:
            evaluation = self._stage(self.plan.evaluate, self.project.parent, timeout=20,
                                     timeout_error="O MSBuild não respondeu ao ler a configuração do projeto.")
        else:
            evaluation = self._stage(self.plan.evaluate, self.project.parent)
        self._check()
        baseline = snapshot_game_target(self.plan) if evaluation == 0 else None
        if baseline is None:
            raise LocalizedValueError("O projeto não informou um executável válido na configuração escolhida.")
        self._source()
        return baseline

    def _already_built(self, baseline):
        if baseline.artifact is None:
            raise LocalizedValueError("Não há executável compilado para {configuration}|{platform}. Compile o projeto primeiro.",
                                      configuration=self.selection.configuration, platform=self.selection.platform)
        from executable_run import inspect_executable
        # Same local, user-mode PE and download-origin restrictions as Open EXE,
        # in addition to the project-mode architecture and reported target above.
        approved = inspect_executable(baseline.target, self.workspace)
        if approved.artifact != baseline.artifact:
            raise LocalizedValueError("O executável mudou após a confirmação. Nada foi iniciado.")
        return VerifiedGame(baseline.target, baseline.artifact, False)

    def _run(self):
        baseline = self._evaluate()
        if self.evaluation_only:
            # This mode has no Build command, even for a
            # missing artifact or when newer source exists in the project.
            game = self._already_built(baseline)
        else:
            self._say(self._output, "Compilando {configuration}|{platform}.",
                      configuration=self.selection.configuration, platform=self.selection.platform)
            code = self._stage(self.plan.build, self.project.parent)
            self._check()
            if code != 0:
                self._say(self._errors, "A compilação falhou. O jogo não foi iniciado.")
                return code
            self._source()
            game = verify_game_build(self.plan, baseline, exit_code=code, approved_existing=self.approved_existing)
            if game is None:
                raise LocalizedValueError("O executável produzido não pôde ser confirmado. Nada foi iniciado.")
        self._source()

        def on_start():
            self._say(self._output, "Jogo iniciado: {name}.", name=game.path.name)
            self.record_launch(game.artifact)

        return self._stage((str(game.path),), game.path.parent, launch_image=game, started=on_start)

    def wait(self):
        with self.lock:
            already_waiting = self._waiting
            self._waiting = True
        if already_waiting:
            self.exited.wait()
            return self.status
        code = 1
        try:
            code = self._run()
        except _Cancelled:
            code = 130
        except Exception as error:
            self._say(self._errors, error_text(self.locale, error))
            code = 1
        finally:
            _quiet(self._output.close)
            _quiet(self._errors.close)
            _quiet(self.cleanup)
            with self.lock:
                if self.cancel.is_set():
                    code = 130
                self.status = code
                self.exited.set()
        return code

    def poll(self):
        with self.lock:
            return self.status

    def terminate(self):
        # Set the flag before acquiring the lifecycle lock; the suspended
        # launch checks it before the user executable can run.
        self.cancel.set()
        with self.lock:
            if self.job is not None:
                _quiet(self.job.close)
                self.job = None
            elif self.child is not None:
                _quiet(self.child.terminate)

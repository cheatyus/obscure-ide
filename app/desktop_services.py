"""Local, bundled-UI services for configuration, diagnostics and owned sessions."""
from __future__ import annotations

from functools import partial
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
import threading
import time

from diagnostics import diagnose_text as inspect_text
from local_clipboard import clipboard_text as read_clipboard_text
from host_locale import confirm, for_dialog, profile_locale
from preferences import Preferences, valid_name
from node_inspector import Controller
from sessions import LocalSessions


SHELL_PROFILES = {"cmd", "powershell", "python", "node"}


def _desktop(args):
    cmd = [sys.executable]
    if not getattr(sys, "frozen", False):
        cmd.append(str(Path(__file__).resolve().with_name("main.py")))
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    workdir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    subprocess.Popen([*cmd, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags, cwd=workdir, shell=False)
    return True


class WorkbenchServices:
    """Mixin for the existing same-origin bridge. All actions use its reply gate."""

    def _configure_services(self, native, profile_name=None):
        self._settings = Preferences(native.settings_dir, profile_name)
        self._sessions = LocalSessions()
        self._debuggers = {}
        self._debug_errors = {}
        self._debug_lock = threading.RLock()
        self._ending = threading.Event()
        try:
            self._apply_host_locale(self._settings.load())
        except (OSError, ValueError):
            # A broken settings file must not prevent the editor from opening.
            self._apply_host_locale({})

    def _apply_host_locale(self, state):
        update_dialogs = getattr(self._native.dialogs, "set_locale", None)
        if callable(update_dialogs):
            update_dialogs(profile_locale(state))
        return state

    def _close_services(self):
        self._ending.set()
        with self._debug_lock:
            controllers = list(self._debuggers.values())
            self._debuggers.clear()
        for controller in controllers:
            controller.close()
        self._sessions.close_all()

    def load_preferences(self):
        return self._reply(lambda: self._apply_host_locale(self._settings.load()))

    def save_preferences(self, data, expected_revision=None):
        return self._reply(lambda: self._apply_host_locale(self._settings.save(data, expected_revision)))

    def clipboard_text(self):
        return self._reply(read_clipboard_text)

    def diagnose_text(self, language, text):
        return self._reply(lambda: inspect_text(language, text, getattr(self._native.dialogs, "locale", None)))

    def new_editor_window(self, profile_name=None):
        def launch():
            args = []
            if profile_name is not None:
                if not valid_name(profile_name) or profile_name not in self._settings.load()["profiles"]:
                    raise ValueError("Perfil não encontrado.")
                args += ["--profile", profile_name]
            return _desktop(args)
        return self._reply(launch)

    def new_terminal_window(self, profile, folder_id=None):
        def launch():
            if not isinstance(profile, str) or profile not in SHELL_PROFILES:
                raise ValueError("Perfil de terminal desconhecido.")
            if not any(p["id"] == profile and p["available"] for p in self._sessions.profiles()):
                raise ValueError("Esse perfil não está disponível neste computador.")
            args = ["--terminal", profile]
            if folder_id is not None:
                path = self._native.entry(folder_id, "dir").path
                args += ["--terminal-folder", str(path)]
            return _desktop(args)
        return self._reply(launch)

    def session_run_file(self, profile, file_id):
        def launch():
            entry = self._native.entry(file_id, "file")
            path = entry.path
            effective = self._sessions.file_profile(path)
            if profile is not None and profile != effective:
                raise ValueError("O perfil escolhido não corresponde à extensão do arquivo.")
            if entry.original_hash is not None:
                current = self._native.bytes_of(path)
                if sha256(current).digest() != entry.original_hash:
                    raise ValueError("O arquivo mudou no disco. Reabra antes de executar.")
            if not confirm(self._native.dialogs, "Executar arquivo",
                    "Executar a versão salva de {name} com {profile}?", name=path.name,
                    profile=for_dialog(self._native.dialogs, {"cmd": "Prompt de Comando", "powershell": "PowerShell", "python": "Python", "node": "Node.js"}[effective])):
                return None
            return self._sessions.start_file(effective, path, path.parent)
        return self._reply(launch)

    def session_run_selected(self, id, text):
        def run():
            if (not isinstance(text, str) or not text.strip() or len(text) > 4096
                    or any(ord(c) < 32 or ord(c) == 127 for c in text)):
                raise ValueError("Selecione uma única linha de comando, sem quebras de linha.")
            snippet = text.strip()[:180] + ("…" if len(text.strip()) > 180 else "")
            self._sessions.poll(id, 0)
            if not confirm(self._native.dialogs, "Executar seleção",
                    "Enviar esta seleção ao terminal ativo?", suffix="\n\n" + snippet):
                return None
            return self._sessions.input(id, text)
        return self._reply(run)

    def session_list_tasks(self, folder_id):
        return self._reply(lambda: self._sessions.list_tasks(self._native.entry(folder_id, "dir").path))

    def session_run_task(self, folder_id, script_name):
        def launch():
            path = self._native.entry(folder_id, "dir").path
            if not isinstance(script_name, str) or not any(
                    item["id"] == script_name for item in self._sessions.list_tasks(path)):
                raise ValueError("O script não consta no package.json dessa pasta.")
            if not confirm(self._native.dialogs, "Executar tarefa NPM",
                    "Executar npm run {script} em {folder}?", script=script_name, folder=path.name):
                return None
            return self._sessions.start_task(path, script_name)
        return self._reply(launch)

    def session_profiles(self):
        return self._reply(self._sessions.profiles)

    def session_start(self, profile, folder_id=None):
        def start():
            cwd = None if folder_id is None else self._native.entry(folder_id, "dir").path
            return self._sessions.start(profile, cwd)
        return self._reply(start)

    def session_input(self, id, text):
        return self._reply(partial(self._sessions.input, id, text))

    def session_poll(self, id, after=0):
        def poll():
            result = self._sessions.poll(id, after)
            ending = getattr(self._sessions, "inspector_ending", None)
            if callable(ending) and ending(id):
                self._disconnect_debug(id)
            return result
        return self._reply(poll)

    def session_resize(self, id, cols, rows):
        return self._reply(partial(self._sessions.resize, id, cols, rows))

    def session_interrupt(self, id):
        return self._reply(partial(self._sessions.interrupt, id))

    def session_stop(self, id):
        def stop():
            self._disconnect_debug(id)
            return self._sessions.stop(id)
        return self._reply(stop)

    def _disconnect_debug(self, key):
        with self._debug_lock:
            controller = self._debuggers.pop(key, None)
        if controller:
            controller.close()

    def _connect_inspector(self, key):
        deadline = time.monotonic() + 6
        try:
            while time.monotonic() < deadline and not self._ending.wait(.06):
                endpoint = self._sessions.inspector_endpoint(key)
                if endpoint:
                    controller = Controller(endpoint)
                    with self._debug_lock:
                        if self._ending.is_set():
                            controller.close()
                        else:
                            self._debuggers[key] = controller
                    return
            if not self._ending.is_set():
                raise RuntimeError("O inspetor local não ficou pronto.")
        except Exception:
            with self._debug_lock:
                self._debug_errors[key] = "Não foi possível conectar ao inspetor local."
            try:
                self._sessions.stop(key)
            except (OSError, ValueError, RuntimeError):
                pass

    def session_debug_state(self, id):
        def get_state():
            self._sessions.poll(id, 0)  # verify this is an owned, known session ID
            with self._debug_lock:
                item = self._debuggers.get(id)
                if item:
                    return item.state()
                reason = self._debug_errors.get(id, "")
            return {"connected": False, "paused": False, "reason": for_dialog(self._native.dialogs, reason), "file": "", "line": 0}
        return self._reply(get_state)

    def session_debug_action(self, id, action):
        def act():
            with self._debug_lock:
                item = self._debuggers.get(id)
            if item is None:
                raise ValueError("Inspetor não conectado.")
            return item.act(action)
        return self._reply(act)

    def session_debug_start(self, file_id):
        def start():
            path = self._native.entry(file_id, "file").path
            if path.suffix.lower() not in {".js", ".mjs", ".cjs"}:
                raise ValueError("Selecione um arquivo JavaScript salvo (.js, .mjs ou .cjs).")
            if not confirm(self._native.dialogs, "Iniciar JavaScript Debug",
                    "Executar {name} com Node e habilitar o inspetor somente neste computador?", name=path.name):
                return None
            return self._start_own_debug(path)
        return self._reply(start)

    def _start_own_debug(self, path):
        session = self._sessions.start_debug(path)
        threading.Thread(target=self._connect_inspector, args=(session["id"],),
                         name="ObscureInspectorConnect", daemon=True).start()
        return session

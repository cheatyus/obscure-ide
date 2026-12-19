"""Local, bundled-UI services for configuration, diagnostics and owned sessions."""
from __future__ import annotations

from collections import Counter
from functools import partial
from hashlib import sha256
import hmac
from pathlib import Path
import os
import secrets
import subprocess
import sys
import threading
import time

from diagnostics import diagnose_text as inspect_text
from local_clipboard import clipboard_text as read_clipboard_text
from host_locale import LocalizedValueError, confirm, error_text, for_dialog, profile_locale
from preferences import Preferences, valid_name
from project_startup_memory import ProjectStartupMemory
from node_inspector import Controller
from sessions import LocalSessions
from msbuild_game import GameConfiguration, game_configurations, project_build_configurations
from msbuild_run import configured_msbuild_command, find_visual_studio_msbuild, valid_build_pair
from run_plans import CPP_SUFFIXES, FILE_ACTIONS, RUN_LABELS, RunPlan, Tool, file_profile, supported_actions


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
        self._project_startups = ProjectStartupMemory(self._settings)
        self._startup_key = secrets.token_bytes(32)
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

    @staticmethod
    def _run_root(entry):
        return entry.workspace if getattr(entry, "workspace", None) is not None else entry.root

    def session_run_capability(self, file_id):
        def capability():
            entry = self._native.entry(file_id, "file")
            choices = () if entry.path.suffix.casefold() in CPP_SUFFIXES else supported_actions(entry.path)
            if not choices:
                return {"supported": False, "available": False}
            locale = getattr(self._native.dialogs, "locale", None)
            actions = []
            for action in choices:
                state = {"id": action, "available": False}
                try:
                    plan = self._sessions.prepare_file(entry.path, self._run_root(entry), action=action)
                except (ValueError, OSError) as error:
                    state["reason"] = error_text(locale, error)
                else:
                    state.update(available=True, tool=plan.tool_label)
                    if plan.manifest:
                        state["target"] = plan.manifest.name
                actions.append(state)
            primary = {key:value for key,value in actions[0].items() if key != "id"}
            output = {"supported": True, "action": choices[0], "actions": actions, **primary}
            if entry.path.suffix.casefold() == ".vcxproj" and game_configurations(entry.path, self._run_root(entry)):
                available = find_visual_studio_msbuild() is not None
                output.update(gameBuildAndRun=True, gameBuildAndRunAvailable=available)
                if not available:
                    output["gameBuildAndRunReason"] = for_dialog(self._native.dialogs,
                                                            "O MSBuild do Visual Studio não está disponível.")
            return output
        return self._reply(capability)

    def session_run_file(self, profile, file_id):
        # Preserve old Terminal integrations: project manifests default to Build.
        return self._reply(lambda: self._launch_file(file_id, requested_profile=profile))

    def session_file_action(self, action, file_id):
        def launch():
            if not isinstance(action, str) or action not in FILE_ACTIONS:
                raise LocalizedValueError("Ação de arquivo inválida.")
            return self._launch_file(file_id, action=action)
        return self._reply(launch)

    def _launch_file(self, file_id, *, action=None, requested_profile=None):
        entry = self._native.entry(file_id, "file")
        path = entry.path
        if path.suffix.casefold() in CPP_SUFFIXES:
            raise LocalizedValueError("Abra o projeto ou a solução para compilar C++.")
        effective = file_profile(path)
        if requested_profile is not None and requested_profile != effective:
            raise ValueError("O perfil escolhido não corresponde à extensão do arquivo.")
        current_hash = sha256(self._native.bytes_of(path)).digest()
        if entry.original_hash is not None and current_hash != entry.original_hash:
            raise ValueError("O arquivo mudou no disco. Reabra antes de executar.")
        plan = self._sessions.prepare_file(path, self._run_root(entry), action=action)
        dialogs = self._native.dialogs
        locale = getattr(dialogs, "locale", None)
        tool = for_dialog(dialogs, RUN_LABELS[plan.profile])
        project_build = bool(plan.manifest or plan.profile == "msbuild")
        if plan.action == "release":
            title = "Compilar para produção"
            question = ("Compilar para produção: {name} com {profile}? O Obscure não vai iniciar nem publicar o resultado. O projeto pode executar etapas próprias de compilação."
                        if project_build else "Compilar para produção: {name} com {profile}? O Obscure não vai iniciar nem publicar o resultado.")
        elif plan.action == "build":
            title = "Compilar projeto" if project_build else "Compilar arquivo"
            question = ("Compilar {name} com {profile}? O Obscure não vai iniciar o resultado. O projeto pode executar etapas próprias de compilação."
                        if project_build else "Compilar {name} com {profile}? O executável não será iniciado.")
        elif plan.action == "debug":
            if plan.profile == "node":
                title = "Iniciar JavaScript Debug"
                question = "Executar {name} com Node e habilitar o inspetor somente neste computador?"
            else:
                title = "Depurar Python"
                question = "Abrir {name} no depurador Python (pdb) do terminal?"
        elif plan.manifest:
            title, question = "Executar projeto", "Executar o projeto {name} com {profile}? Isso pode executar etapas de compilação do projeto."
        else:
            title, question = "Executar arquivo", "Executar a versão salva de {name} com {profile}?"
        confirmed_artifact = plan.manifest or path
        manifest_hash = (sha256(self._native.bytes_of(confirmed_artifact)).digest()
                         if plan.manifest else current_hash)
        if plan.action != "debug":
            self._sessions.ensure_action_available("build" if plan.action in ("build", "release") else "run")
        if not confirm(dialogs, title, question, name=confirmed_artifact.name, profile=tool):
            return None
        latest = self._native.entry(file_id, "file")
        if (latest.path != path or sha256(self._native.bytes_of(path)).digest() != current_hash
                or (plan.manifest and sha256(self._native.bytes_of(confirmed_artifact)).digest() != manifest_hash)):
            raise ValueError("O arquivo mudou no disco. Reabra antes de executar.")
        if self._sessions.prepare_file(path, self._run_root(latest), action=action) != plan:
            raise LocalizedValueError("O projeto ou a ferramenta mudou. Abra a ação novamente.")
        if plan.action == "debug" and plan.profile == "node":
            session = self._start_own_debug(path)
        elif plan.compiler and plan.action in ("build", "release"):
            session = self._sessions.start_prepared_file(plan, output_root=self._native.settings_dir, locale=locale)
        else:
            session = self._sessions.start_prepared_file(plan)
        return ({**session, "action": plan.action, "sourceId": file_id} if isinstance(session, dict) else session)

    def session_launch_executable(self, file_id=None):
        """Open one explicitly chosen local executable without compiling a project."""
        from executable_run import inspect_executable, require_windows

        def launch():
            require_windows()
            self._sessions.ensure_action_available("run")
            dialogs = self._native.dialogs
            if file_id is None:
                selected = dialogs.pick_executable()
                if not selected:
                    return None
                if len(selected) != 1:
                    raise LocalizedValueError("Selecione um .exe local válido do Windows.")
                path = Path(selected[0])
                root = path.parent
            else:
                entry = self._native.entry(file_id, "file")
                path, root = entry.path, self._run_root(entry)

            approved = inspect_executable(path, root)
            if not confirm(dialogs, "Abrir executável",
                           "Abrir sem compilar? O programa será iniciado com as suas permissões. Prossiga só se confiar neste arquivo.",
                           suffix="\n\n" + str(path)):
                return None

            def still_granted():
                if file_id is None:
                    return True  # The picker authorized this exact item for this invocation only.
                try:
                    latest = self._native.entry(file_id, "file")
                    return latest.path == path and self._run_root(latest) == root
                except (OSError, ValueError):
                    return False

            session = self._sessions.start_existing_executable(approved, still_granted=still_granted)
            return {**session, "action": "run", **({"sourceId": file_id} if file_id is not None else {})}
        return self._reply(launch)

    def _project_run_options(self, entry):
        from solution_startup import StartupConfiguration, StartupProject, startup_projects

        path, root = entry.path, self._run_root(entry)
        if path.suffix.casefold() == ".vcxproj":
            configs = tuple(StartupConfiguration(pair.configuration, pair.platform, pair)
                            for pair in game_configurations(path, root))
            return (StartupProject(path, path.stem, configs),) if configs else ()
        if path.suffix.casefold() in (".sln", ".slnx"):
            return startup_projects(path, root)
        return ()

    def _startup_id(self, file_id, project):
        return hmac.digest(self._startup_key, file_id.encode("utf-8") + b"\0" + os.fsencode(project), "sha256").hex()

    def session_project_run_targets(self, file_id):
        """List only bounded runnable project configurations; no MSBuild runs here."""
        def targets():
            entry = self._native.entry(file_id, "file")
            rows = []
            saved = set()
            candidates = self._project_run_options(entry)
            names = Counter(candidate.name.casefold() for candidate in candidates)
            root = self._run_root(entry)
            for candidate in candidates:
                configs = [(item.configuration, item.platform) for item in candidate.configurations]
                choices = [{"configuration": configuration, "platform": platform}
                           for configuration, platform in configs]
                previous = self._project_startups.for_target(entry.path, candidate.project)
                name = candidate.name if names[candidate.name.casefold()] == 1 else candidate.project.relative_to(root).as_posix()
                row = {"id": self._startup_id(file_id, candidate.project), "name": name,
                       "configurations": choices}
                if candidate.preferred:
                    row["preferred"] = True
                if previous in configs:
                    row["preferredConfiguration"] = choices[configs.index(previous)]
                    saved.add(row["id"])
                rows.append(row)
            if saved:
                for row in rows:
                    row.pop("preferred", None)
                    if row["id"] in saved:
                        row["preferred"] = True
            return rows
        return self._reply(targets)

    def session_project_run(self, file_id, target_id, configuration, platform):
        """Run the startup project's existing exact TargetPath, never build."""
        from msbuild_game import _within

        def begin():
            if (not isinstance(target_id, str) or len(target_id) != 64 or not target_id.isascii()
                    or not all(isinstance(value, str) and 0 < len(value) <= 128
                               for value in (configuration, platform))):
                raise LocalizedValueError("Projeto de inicialização ou configuração inválida.")
            entry = self._native.entry(file_id, "file")
            origin, root = entry.path, self._run_root(entry)
            startup = next((candidate for candidate in self._project_run_options(entry)
                            if hmac.compare_digest(target_id, self._startup_id(file_id, candidate.project))), None)
            pair = next((choice for choice in startup.configurations
                         if (choice.configuration, choice.platform) == (configuration, platform)), None) if startup else None
            if pair is None:
                raise LocalizedValueError("Projeto de inicialização ou configuração inválida.")
            engine = find_visual_studio_msbuild()
            if engine is None:
                raise LocalizedValueError("O MSBuild do Visual Studio não está disponível.")
            project, actual = startup.project, pair.project_configuration

            def fingerprint(path):
                if not _within(path, root):
                    raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
                return sha256(self._native.bytes_of(path)).digest()

            original = fingerprint(origin)
            project_checksum = original if project == origin else fingerprint(project)
            if entry.original_hash is not None and original != entry.original_hash:
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
            dialogs = self._native.dialogs
            self._sessions.ensure_action_available("run")
            if not confirm(dialogs, "Executar projeto C++",
                           "Executar o resultado existente de {name} em {configuration}|{platform}, sem compilar? O MSBuild vai ler a configuração. Prossiga só se confiar neste projeto.",
                           name=project.name, configuration=actual.configuration, platform=actual.platform,
                           suffix="\n\n" + str(project)):
                return None

            def current():
                try:
                    latest = self._native.entry(file_id, "file")
                    return (latest.path == origin and self._run_root(latest) == root
                            and fingerprint(origin) == original
                            and (project == origin or fingerprint(project) == project_checksum))
                except (OSError, ValueError, RuntimeError):
                    return False

            # Re-read the pair after confirmation. A still-valid project ID is
            # insufficient if the solution remapped this configuration meanwhile.
            if not current() or startup not in self._project_run_options(self._native.entry(file_id, "file")):
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")

            session = self._sessions.start_project_run(project, root, actual, engine,
                private_root=self._native.settings_dir, source_is_current=current,
                record_startup=lambda: self._project_startups.remember(origin, project, configuration, platform),
                solution=None if origin == project else origin, locale=getattr(dialogs, "locale", None))
            return {**session, "sourceId": file_id, "action": "run",
                    "configuration": configuration, "platform": platform}
        return self._reply(begin)

    def _project_build_pairs(self, entry):
        path, root = entry.path, self._run_root(entry)
        if path.suffix.casefold() == ".vcxproj":
            return tuple((config.configuration, config.platform) for config in project_build_configurations(path, root))
        if path.suffix.casefold() in (".sln", ".slnx"):
            from solution_startup import solution_build_configurations
            return tuple(pair for pair in solution_build_configurations(path, root) if valid_build_pair(*pair))
        return ()

    def session_project_build_configurations(self, file_id):
        """List actual Build pairs, even when nothing in the solution can be run."""
        def choices():
            pairs = self._project_build_pairs(self._native.entry(file_id, "file"))
            return [{"configuration": configuration, "platform": platform} for configuration, platform in pairs]
        return self._reply(choices)

    def session_project_build(self, file_id, configuration, platform):
        """Build the selected project or whole solution in an advertised pair. No launch."""
        def build():
            entry = self._native.entry(file_id, "file")
            path, root = entry.path, self._run_root(entry)
            if (not isinstance(configuration, str) or not isinstance(platform, str)
                    or (configuration, platform) not in self._project_build_pairs(entry)):
                raise LocalizedValueError("Projeto de inicialização ou configuração inválida.")
            engine = find_visual_studio_msbuild()
            if engine is None:
                raise LocalizedValueError("O MSBuild do Visual Studio não está disponível.")
            argv = configured_msbuild_command(path, engine, configuration, platform)
            checksum = sha256(self._native.bytes_of(path)).digest()
            if entry.original_hash is not None and entry.original_hash != checksum:
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
            solution = path.suffix.casefold() in (".sln", ".slnx")
            self._sessions.ensure_action_available("build")
            if not confirm(self._native.dialogs, "Compilar solução" if solution else "Compilar projeto",
                           "Compilar {name} em {configuration}|{platform}? O Obscure não vai iniciar o resultado. O projeto pode executar etapas próprias de compilação.",
                           name=path.name, configuration=configuration, platform=platform,
                           suffix="\n\n" + str(path)):
                return None
            latest = self._native.entry(file_id, "file")
            if (latest.path != path or self._run_root(latest) != root
                    or sha256(self._native.bytes_of(path)).digest() != checksum
                    or (configuration, platform) not in self._project_build_pairs(latest)
                    or configured_msbuild_command(path, engine, configuration, platform) != argv):
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
            plan = RunPlan("msbuild", path, path.parent, Tool(engine), argv[1:], action="build")
            session = self._sessions.start_prepared_file(plan)
            return {**session, "sourceId": file_id, "action": "build", "configuration": configuration, "platform": platform}
        return self._reply(build)

    def session_game_configurations(self, file_id):
        def choices():
            entry = self._native.entry(file_id, "file")
            return [{"configuration": choice.configuration, "platform": choice.platform}
                    for choice in game_configurations(entry.path, self._run_root(entry))]
        return self._reply(choices)

    def session_game_build_and_run(self, file_id, configuration, platform):
        def begin():
            if not isinstance(configuration, str) or not isinstance(platform, str):
                raise LocalizedValueError("Configuração de jogo inválida.")
            entry = self._native.entry(file_id, "file")
            path, root = entry.path, self._run_root(entry)
            selection = GameConfiguration(configuration, platform)
            if selection not in game_configurations(path, root):
                raise LocalizedValueError("Configuração de jogo inválida.")
            engine = find_visual_studio_msbuild()
            if engine is None:
                raise LocalizedValueError("O MSBuild do Visual Studio não está disponível.")
            try:
                checksum = sha256(self._native.bytes_of(path)).digest()
            except OSError:
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.") from None
            if entry.original_hash is not None and checksum != entry.original_hash:
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
            dialogs = self._native.dialogs
            self._sessions.ensure_action_available("run")
            if not confirm(dialogs, "Compilar e abrir jogo",
                           "Compilar {name} em {configuration}|{platform} e abrir somente o executável confirmado? O projeto pode executar etapas próprias de compilação.",
                           name=path.name, configuration=configuration, platform=platform):
                return None

            def current():
                try:
                    fresh = self._native.entry(file_id, "file")
                    return (fresh.path == path and self._run_root(fresh) == root
                            and sha256(self._native.bytes_of(path)).digest() == checksum)
                except (OSError, ValueError):
                    return False
            if not current():
                raise LocalizedValueError("O projeto mudou no disco. Reabra antes de executar.")
            session = self._sessions.start_game_build(path, root, selection, engine,
                                                       private_root=self._native.settings_dir,
                                                       source_checksum=checksum, source_is_current=current,
                                                       locale=getattr(dialogs, "locale", None))
            return {**session,"sourceId":file_id,"action":"run","configuration":configuration,"platform":platform}
        return self._reply(begin)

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
            self._sessions.ensure_action_available("task")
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

    def session_terminal_write(self, id, data):
        return self._reply(partial(self._sessions.terminal_write, id, data))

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
            if file_profile(path) != "node":
                raise ValueError("Selecione um arquivo JavaScript salvo (.js, .mjs ou .cjs).")
            return self._launch_file(file_id, action="debug")
        return self._reply(start)

    def _start_own_debug(self, path):
        session = self._sessions.start_debug(path)
        threading.Thread(target=self._connect_inspector, args=(session["id"],),
                         name="ObscureInspectorConnect", daemon=True).start()
        return session

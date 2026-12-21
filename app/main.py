"""Windows desktop host, with a local web UI and explicit, native file grants."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from base64 import b64decode
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

from assets import BundledUI, LocalFrontend, permitted_page
from bridge import Api, NativeFiles
from desktop_services import WorkbenchServices
from agent_chat_services import AgentChatServices
from host_locale import DEFAULT_LOCALE, QUIT_CONFIRMATION, error_text, for_dialog, normalize_locale, profile_locale, translate
from preferences import Preferences
from win_chrome import WinChrome
from win_notifications import ensure_windows_identity, notify_completion

VERSION = "0.6.9"
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


class Dialogs:
    def __init__(self, webview):
        self.webview = webview
        self.window = None
        self.chrome = None
        self.locale = DEFAULT_LOCALE

    def localization(self):
        return {"global.quitConfirmation": for_dialog(self, QUIT_CONFIRMATION)}

    def set_locale(self, locale):
        self.locale = normalize_locale(locale)
        # pywebview 6.2.1's WinForms form shares the Window localization dict.
        current = getattr(self.window, "localization", None)
        if isinstance(current, dict):
            current.update(self.localization())

    def pick_folder(self):
        return self.window.create_file_dialog(self.webview.FileDialog.FOLDER) or ()

    def pick_files(self):
        return self.window.create_file_dialog(self.webview.FileDialog.OPEN, allow_multiple=True) or ()

    def pick_executable(self):
        return self.window.create_file_dialog(self.webview.FileDialog.OPEN, allow_multiple=False,
            file_types=(for_dialog(self, "Executáveis do Windows") + " (*.exe)",)) or ()

    def pick_plugins(self):
        return self.window.create_file_dialog(self.webview.FileDialog.OPEN, file_types=(
            for_dialog(self, "Extensões") + " (*.vsix;*.obscure-plugin;*.json)",
            for_dialog(self, "Todos os arquivos") + " (*.*)")) or ()

    def pick_ai_api_key(self):
        """Ask for a secret in native Windows UI, never in the renderer."""
        from System import Action
        from System.Drawing import Point, Size
        from System.Windows.Forms import (Button, DialogResult, Form, FormBorderStyle,
            FormStartPosition, Label, TextBox)
        answer = []
        owner = self.window.native

        def show():
            dialog = Form()
            dialog.Text = for_dialog(self, "Chave de API")
            dialog.ClientSize = Size(420, 115)
            dialog.FormBorderStyle = FormBorderStyle.FixedDialog
            dialog.StartPosition = FormStartPosition.CenterParent
            dialog.ShowInTaskbar = False
            dialog.MinimizeBox = False
            dialog.MaximizeBox = False
            label = Label()
            label.Text = for_dialog(self, "Digite a chave do provedor selecionado.")
            label.Location = Point(12, 12)
            label.AutoSize = True
            secret = TextBox()
            secret.UseSystemPasswordChar = True
            secret.MaxLength = 2048
            secret.Location = Point(12, 34)
            secret.Width = 394
            save = Button()
            save.Text = for_dialog(self, "Salvar")
            save.Location = Point(251, 71)
            save.DialogResult = DialogResult.OK
            cancel = Button()
            cancel.Text = for_dialog(self, "Cancelar")
            cancel.Location = Point(332, 71)
            cancel.DialogResult = DialogResult.Cancel
            try:
                for item in (label,secret,save,cancel):
                    dialog.Controls.Add(item)
                dialog.AcceptButton = save
                dialog.CancelButton = cancel
                dialog.ActiveControl = secret
                if dialog.ShowDialog(owner) == DialogResult.OK:
                    answer.append(str(secret.Text))
            finally:
                secret.Clear()
                dialog.Dispose()

        if owner.InvokeRequired:
            owner.Invoke(Action(show))
        else:
            show()
        return answer[0] if answer else None

    def pick_save(self, name):
        return self.window.create_file_dialog(self.webview.FileDialog.SAVE, save_filename=name) or ()

    def confirm(self, title, body):
        return self.window.create_confirmation_dialog(title, body)

    def dirty(self, changed):
        # WinForms implements the native X with its own confirmation dialog; do not
        # call into JS on the UI thread or block it waiting for a bridge promise.
        self.window.confirm_close = changed

    def minimize(self):
        self.window.minimize()
        return True

    def toggle_maximize(self):
        hwnd = wintypes.HWND(int(self.window.native.Handle.ToInt64()))
        is_zoomed = ctypes.WinDLL("user32").IsZoomed
        is_zoomed.argtypes = [wintypes.HWND]
        is_zoomed.restype = wintypes.BOOL
        if is_zoomed(hwnd):
            self.window.restore()
        else:
            self.window.maximize()
        return {"maximized": bool(is_zoomed(hwnd))}

    def close(self):
        threading.Thread(target=self.window.destroy, daemon=True).start()
        return True

    def notify_os(self, title, body, kind="info", *, show_banner=True, play_sound=True):
        if os.name != "nt" or self.window is None or not hasattr(self.window, "native"):
            return False
        clean_title = " ".join(str(title or "Obscure").split())[:80] or "Obscure"
        clean_body = " ".join(str(body or "").split())[:240]
        if not clean_body:
            return False
        hwnd = None
        try:
            hwnd = int(self.window.native.Handle.ToInt64())
        except Exception:
            hwnd = None
        return notify_completion(
            hwnd=hwnd,
            title=clean_title,
            body=clean_body,
            kind=kind,
            show_banner=bool(show_banner),
            play_sound=bool(play_sound),
        )


class ChromeApi(AgentChatServices, WorkbenchServices, Api):
    def __init__(self, native, gate, profile_name=None):
        super().__init__(native, gate)
        self._configure_services(native, profile_name)
        self._init_agent_chat()

    def _close_services(self):
        self._close_agent_chat()
        super()._close_services()

    def desktop_notify(self, title="Obscure", body="", kind="info", show_banner=True, play_sound=True):
        def send():
            clean_title = " ".join(str(title or "Obscure").split())[:80] or "Obscure"
            clean_body = " ".join(str(body or "").split())[:240]
            clean_kind = kind if kind in ("error", "attention") else "info"
            if bool(show_banner) and bool(play_sound):
                return self._native.dialogs.notify_os(clean_title, clean_body, clean_kind)
            return self._native.dialogs.notify_os(
                clean_title,
                clean_body,
                clean_kind,
                show_banner=bool(show_banner),
                play_sound=bool(play_sound),
            )
        return self._reply(send)

    def begin_title_drag(self):
        def start():
            chrome = self._native.dialogs.chrome
            if chrome is None:
                raise RuntimeError("A área de arraste da janela não está disponível.")
            return chrome.request_title_drag()
        return self._reply(start)


    def begin_window_resize(self):
        def start():
            chrome = self._native.dialogs.chrome
            return bool(chrome and not chrome.failed and chrome.request_frame_resize())
        return self._reply(start)


def inspect_work_area(window, chrome):
    """Smoke test the real area of this isolated instance, without touching OS settings."""
    if chrome is None:
        return {"chrome": False, "resize": False, "workarea": False,
                "normal_client": False, "restore_bounds": False}
    normal = chrome.inspect()
    window.maximize()
    deadline = time.monotonic() + 2
    maximum = chrome.inspect()
    while time.monotonic() < deadline and (not maximum["maximized"] or maximum["client"] != maximum["work"]):
        time.sleep(.05)
        maximum = chrome.inspect()
    window.restore()
    deadline = time.monotonic() + 2
    restored = chrome.inspect()
    while time.monotonic() < deadline and restored["maximized"]:
        time.sleep(.05)
        restored = chrome.inspect()
    return {"chrome": bool(window.frameless and not normal["caption"]),
            "resize": bool(normal["resize"] and not normal["failed"]),
            "workarea": bool(maximum["maximized"] and maximum["client"] == maximum["work"]
                             and maximum["outer"] == maximum["work"]),
            "normal_client": normal["client"] == normal["outer"],
            "restore_bounds": not restored["maximized"] and restored["outer"] == normal["outer"],
            "window_geometry": {"normal": normal, "maximized": maximum, "restored": restored}}


def wire_guard(window, ready, dialogs):
    """Only the one local editor document may navigate in the bridge-enabled view."""
    def before_show():
        view = window.native.webview

        def on_navigate(sender, args):
            if not permitted_page(args.Uri, window.real_url):
                args.Cancel = True

        view.NavigationStarting += on_navigate
        try:
            view.AllowExternalDrop = True
        except Exception:
            # The external-drop setting may be unavailable before initialization;
            # NavigationStarting above still blocks any non-app destination.
            pass
        chrome = WinChrome(int(window.native.Handle.ToInt64()))
        dialogs.chrome = chrome  # Hold callback lifetime until WM_NCDESTROY.
        try:
            chrome.install()
        except OSError:
            chrome.failed = True
            # Keep the editor usable if Windows refuses the optional native resize hints.
        ready.set()

    def report_max_state(maximized):
        value = "true" if maximized else "false"
        try:
            window.run_js("window.dispatchEvent(new CustomEvent('obscure-window-state',"
                          "{detail:{maximized:" + value + "}}))")
        except Exception:
            pass

    window.events.before_show += before_show
    window.events.maximized += lambda: report_max_state(True)
    window.events.restored += lambda: report_max_state(False)


def preferences_dir():
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ObscureProject"


def startup_locale(profile=None):
    try:
        return profile_locale(Preferences(preferences_dir(), profile).load())
    except (OSError, ValueError):
        return DEFAULT_LOCALE


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # A version request or synthetic self-check never reads personal preferences.
    synthetic = any(arg == "--version" or arg == "--self-check" or arg.startswith("--self-check=") for arg in argv)
    cli_locale = DEFAULT_LOCALE if synthetic else startup_locale()
    def t(source):
        return translate(cli_locale, source)

    args = argparse.ArgumentParser(description="Obscure Project - WebView2")
    args.add_argument("--version", action="version", version="Obscure Project " + VERSION)
    args.add_argument("--terminal", choices=("cmd","powershell","python","node"), help=t("Iniciar um perfil de terminal em nova janela"))
    args.add_argument("--terminal-folder", type=Path, help=t("Pasta de trabalho da nova janela"))
    args.add_argument("--profile", metavar=t("PERFIL"), help=t("Abre uma janela com um perfil local existente"))
    args.add_argument("--self-check", type=Path, metavar=t("RELATÓRIO"), help=t("Verificar o DOM e o bridge em uma janela de teste"))
    args.add_argument("files", type=Path, nargs="*", help=t("Arquivos para abrir, escolhidos na linha de comando"))
    opt = args.parse_args(argv)
    if opt.self_check and opt.self_check.exists():
        args.error(t("O relatório já existe. Escolha um novo nome."))
    if os.name != "nt":
        args.error(t("Este host usa Microsoft Edge WebView2 no Windows."))
    try:
        return launch(opt)
    except Exception as exc:
        locale = DEFAULT_LOCALE if opt.self_check else startup_locale(opt.profile)
        message = translate(locale, "Falha ao iniciar o Obscure/WebView2: {detail}",
                            detail=error_text(locale, exc))
        if opt.self_check:
            if not opt.self_check.exists():
                with opt.self_check.open("x", encoding="utf-8") as report:
                    json.dump({"ok": False, "version": VERSION, "error": message}, report, ensure_ascii=False)
        elif sys.stderr:
            print(message, file=sys.stderr)
        else:
            ctypes.WinDLL("user32").MessageBoxW(None, message, "Obscure Project", 0x10)
        return 1


def launch(opt):
    import webview
    if os.name == "nt" and not opt.self_check:
        ensure_windows_identity()
    webview.settings["ALLOW_DOWNLOADS"] = False
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
    ready = threading.Event()
    dialogs = Dialogs(webview)
    scratch = tempfile.TemporaryDirectory(prefix="obscure-smoke-") if opt.self_check else None
    testdir = Path(scratch.name) if scratch else None
    preferences = testdir or preferences_dir()
    native = NativeFiles(dialogs, preferences)
    bridge = ChromeApi(native, ready.is_set, opt.profile)
    if testdir:
        from agent_chat import ChatHub
        from chat_config import ChatConfig
        bridge._agent_hub = ChatHub(config=ChatConfig(testdir / "chat"), adapters={})
    engine = LocalFrontend(BundledUI(ROOT / "ui" / "dist"))
    win = webview.create_window("Obscure Project", url=engine.url, js_api=bridge,
                                width=1180, height=760, min_size=(580, 360),
                                frameless=True, easy_drag=False, resizable=True,
                                background_color="#111117", text_select=True,
                                localization=dialogs.localization())
    dialogs.window = win
    wire_guard(win, ready, dialogs)
    result = {"ok":False, "version":VERSION, "renderer":"edgechromium"}
    choices = []
    launch_terminal = None
    if opt.terminal and not scratch:
        launch_terminal = {"profile": opt.terminal, "folderId": None}
        if opt.terminal_folder:
            folder = native.grant(opt.terminal_folder.absolute())
            if folder["kind"] != "dir":
                raise ValueError("A pasta do terminal não existe.")
            launch_terminal["folderId"] = folder["id"]
    for path in opt.files if not scratch else ():
        try:
            choices.append(native.grant(path.absolute()))
        except (ValueError, OSError):
            continue
    if scratch:
        startup_preferences = bridge._settings.load()
        startup_profile = startup_preferences["profiles"][startup_preferences["activeProfile"]]
        startup_profile["settings"]["fontSize"] = 19
        bridge._settings.save(startup_preferences, startup_preferences["revision"])
        fixture = testdir / "sample.md"
        fixture.write_text("# Obscure smoke\n", encoding="utf-8")
        sample = native.grant(fixture)
        dot = testdir / ".env"
        dot.write_text("OBSCURE_FIXTURE=yes\n", encoding="utf-8")
        image = testdir / "fixture.png"
        image.write_bytes(b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z9AAAAOBAYCirZaBAAAAAElFTkSuQmCC"
        ))
        sample_image = native.grant(image)
        subdir = testdir / "nested"
        subdir.mkdir()
        (subdir / "change.txt").write_text("safe synthetic fixture", encoding="utf-8")
        sample_folder = native.grant_workspace(testdir)
        debug_fixture = testdir / "debug-fixture.js"
        debug_fixture.write_text("const sample = 31;\ndebugger;\nconsole.log(sample + 11);\n", encoding="utf-8")
        jscheck = """(async()=>{
          try {
            const api=window.pywebview.api;
            const theme=await api.builtin_theme();
            const doc=await api.read_file(%s);
            const bytes=await api.read_hex(%s);
            const find=await api.find_bytes(%s,'23 20 4f 62','hex',0,'next');
            const image=await api.read_image(%s);
            const files=await api.list_folder(%s);
            const nested=files.ok && files.data.items.find(item=>item.name==='nested');
            let ancestry=false, rename=false, recovery=false, file_actions=false, explorer_move=false;
            const frontend_preferences=document.documentElement.dataset.obscurePreferences==='true'
                && getComputedStyle(document.documentElement).getPropertyValue('--obs-code-font')==='19px';
            const state=await api.load_preferences();
            let preferences=false;
            if (state.ok) {
                const profile=state.data.profiles[state.data.activeProfile];
                profile.settings.fontSize=15;
                const saved=await api.save_preferences(state.data,state.data.revision);
                preferences=saved.ok && saved.data.revision===state.data.revision+1
                  && saved.data.profiles[saved.data.activeProfile].settings.fontSize===15;
            }
            const syntax=await api.diagnose_text('JSON','{"missing": }');
            const problems=syntax.ok && syntax.data[0]?.severity==='error';
            const roots=await api.workspace_roots();
            const rootId=roots.ok && roots.data[0]?.id;
            if (nested && rootId) {
                const blank=await api.create_entry(rootId,'new-fixture.txt','file');
                if (blank.ok) {
                    const copied=await api.copy_entries([blank.data.id],false);
                    const pasted=await api.paste_entries(nested.id);
                    const names=pasted.ok && await api.entry_paths(pasted.data[0]?.id);
                    const timeline=pasted.ok && await api.timeline(pasted.data[0]?.id);
                    file_actions=!!(copied.ok && names.ok && names.data.relative.endsWith('new-fixture.txt')
                        && timeline.ok && timeline.data.length>0);
                }
                const moving=await api.create_entry(rootId,'move-fixture.txt','file');
                if (moving.ok) {
                    const movingId=moving.data.id;
                    const inward=await api.move_entry(movingId,nested.id);
                    const there=await api.list_folder(nested.id);
                    const outward=await api.move_entry(movingId,rootId);
                    const stillReadable=await api.read_file(movingId);
                    const away=await api.list_folder(nested.id);
                    explorer_move=Boolean(inward.ok && inward.data.id===movingId
                      && inward.data.ancestors?.at(-1)?.id===nested.id
                      && there.ok && there.data.items.some(item=>item.id===movingId)
                      && outward.ok && outward.data.id===movingId && !outward.data.ancestors?.length
                      && away.ok && !away.data.items.some(item=>item.id===movingId)
                      && stillReadable.ok && stillReadable.data.text==='');
                }
            }
            const profiles=await api.session_profiles();
            let terminal=false;
            if (profiles.ok && profiles.data.some(p=>p.id==='cmd'&&p.available)) {
                const cmd=await api.session_start('cmd',rootId||null);
                if (cmd.ok) {
                    try {
                        await api.session_input(cmd.data.id,'set /a 31415+9');
                        let cursor=0, text='';
                        for (let i=0;i<60&&!terminal;i++){
                            const result=await api.session_poll(cmd.data.id,cursor);
                            if (!result.ok) break;
                            text+=result.data.chunks.map(chunk=>chunk.text).join('');
                            cursor=result.data.next_cursor;
                            terminal=text.includes('31424');
                            if (!terminal) await new Promise(resolve=>setTimeout(resolve,50));
                        }
                    } finally {
                        await api.session_stop(cmd.data.id);
                    }
                }
            }
            if (nested) {
                const entries=await api.list_folder(nested.id);
                const item=entries.ok && entries.data.items.find(file=>file.name==='change.txt');
                ancestry=!!item && item.ancestors?.length===1 && item.ancestors[0].id===nested.id;
                if (item) {
                    const changed=await api.rename_entry(item.id,'changed.txt');
                    const current=await api.read_file(item.id);
                    rename=changed.ok && changed.data.id===item.id && changed.data.name==='changed.txt'
                        && current.ok && current.data.text==='safe synthetic fixture';
                    if (rename) {
                        const moved=await api.trash_entry(item.id);
                        const gone=await api.read_file(item.id);
                        recovery=moved.ok && moved.data.trashed && !gone.ok;
                    }
                }
            }
            let debug=false;
            const debugId=window.obscureDebugSelfCheck;
            if (debugId) {
                try {
                    const waitPause=async minimum=>{
                        for(let i=0;i<120;i++){
                            const state=await api.session_debug_state(debugId);
                            if(state.ok&&state.data.paused&&state.data.line>=minimum) return true;
                            if(state.ok&&!state.data.connected&&state.data.reason) break;
                            await new Promise(resolve=>setTimeout(resolve,40));
                        }
                        return false;
                    };
                    if (await waitPause(1)){
                        const step=await api.session_debug_action(debugId,'continue');
                        if(step.ok&&await waitPause(2)){
                            const go=await api.session_debug_action(debugId,'continue');
                            let cursor=0, text='';
                            for(let i=0;go.ok&&i<120;i++){
                                const log=await api.session_poll(debugId,cursor);
                                if(!log.ok) break;
                                text+=log.data.chunks.map(c=>c.text).join('');
                                cursor=log.data.next_cursor;
                                if (text.split(/\\r?\\n/).includes('42')) {debug=true;break;}
                                await new Promise(resolve=>setTimeout(resolve,40));
                            }
                        }
                    }
                } finally {
                    await api.session_stop(debugId);
                }
            }
            let decoded=false;
            if (image.ok && image.data.mime==='image/png'){
                const raster=new Image();
                raster.src='data:image/png;base64,'+image.data.base64;
                await raster.decode();
                decoded=raster.naturalWidth===1 && raster.naturalHeight===1;
            }
            if (typeof window.obscureOpenEntries === 'function') {
                await window.obscureOpenEntries([%s]);
            }
            for (let i=0; i<30 && !Array.from(document.querySelectorAll('h1')).some(h=>h.textContent==='Obscure smoke'); i++) {
                await new Promise(resolve=>setTimeout(resolve,50));
            }
            const families=['inter','jetbrains','seti'];
            const fonts=await Promise.all(families.map(async name=>{
                const face=Array.from(document.fonts).find(font=>font.family.toLowerCase().includes(name));
                if (!face) return false;
                try { await face.load(); return face.status==='loaded'; } catch (_error) { return false; }
            }));
            const launchChat=document.querySelector('[aria-controls="obscure-chat-dock"]');
            launchChat?.click();
            for (let i=0; i<40 && !document.querySelector('#obscure-chat-dock:not([hidden]) [data-agent-chat] textarea'); i++) {
                await new Promise(resolve=>setTimeout(resolve,50));
            }
            const dock=document.querySelector('#obscure-chat-dock');
            const explorer=document.querySelector('.primary-side');
            const plan=await api.agent_chat_plan_status();
            const catalog=await api.agent_chat_local_catalog();
            dock?.querySelector('button[aria-label="Configurar conexões"]')?.click();
            function settingsButtons() {
                return [...document.querySelectorAll('button')].filter(b=>b.getClientRects().length).map(b=>b.textContent.trim());
            }
            for (let i=0; i<32 && !settingsButtons().includes('Entrar com ChatGPT'); i++) {
                await new Promise(resolve=>setTimeout(resolve,50));
            }
            const enabledPlanInSettings=settingsButtons().includes('Entrar com ChatGPT');
            const customApiInSettings=settingsButtons().includes('API personalizada');
            const integrated_chat=!!(launchChat?.getClientRects().length && dock?.getClientRects().length
              && dock.querySelector('[data-agent-chat] textarea') && (!explorer || !explorer.contains(dock))
              && catalog.ok && Array.isArray(catalog.data.skills) && plan.ok && plan.data.supported
              && !plan.data.accounts.length && enabledPlanInSettings && customApiInSettings);
            window.obscureSmoke={bridge:!!theme.ok && !!theme.data['editor.background'],
              input:doc.ok && doc.data.text.startsWith('# Obscure smoke'),
              hex:bytes.ok && bytes.data.hex.startsWith('23204f62'),
              hex_search:find.ok && find.data.offset===0 && find.data.length===4,
              image:decoded && image.data.width===1 && image.data.height===1,
              dotfiles:files.ok && files.data.items.some(file=>file.name==='.env'),
              markdown:Array.from(document.querySelectorAll('h1')).some(h=>h.textContent==='Obscure smoke'),
              fonts:fonts.every(Boolean), integrated_chat, ancestry, rename, recovery, preferences, frontend_preferences, problems, file_actions, explorer_move, terminal, debug,
              dom:document.querySelector('#root')?.childElementCount||0};
          } catch (err) {window.obscureSmoke={bridge:false,input:false,dom:0,error:String(err)}}
        })();""" % (*[json.dumps(e["id"]) for e in (sample, sample, sample, sample_image, sample_folder)], json.dumps(sample))

    def await_ui():
        try:
            deadline = time.monotonic()+45
            while time.monotonic() < deadline:
                prefs_guard = " && document.documentElement.dataset.obscurePreferences === 'true'" if scratch else ""
                if win.run_js("Boolean(window.obscureReady && typeof window.pywebview?.api?.read_file === 'function' && document.querySelector('#root')?.childElementCount" + prefs_guard + ")"):
                    break
                time.sleep(.12)
            else:
                raise RuntimeError("A interface React ou o bridge não ficou pronto.")
            if launch_terminal:
                win.run_js("window.obscureOpenTerminal?.(" + json.dumps(launch_terminal, ensure_ascii=True) + ")")
            if choices:
                win.run_js("window.obscureOpenEntries?.(" + json.dumps(choices,ensure_ascii=True) + ")")
            if scratch:
                if any(p["id"] == "node" and p["available"] for p in bridge._sessions.profiles()):
                    owned = bridge._start_own_debug(debug_fixture)
                    win.run_js("window.obscureDebugSelfCheck=" + json.dumps(owned["id"]))
                    result["debug_applicable"] = True
                else:
                    result["debug_applicable"] = False
                win.run_js(jscheck)
                while time.monotonic() < deadline:
                    details = win.run_js("window.obscureSmoke || null")
                    if isinstance(details, dict):
                        result.update(details)
                        result.update(inspect_work_area(win, dialogs.chrome))
                        restored = list((testdir / "Recovery").glob("*/files/changed.txt"))
                        result["recovery"] = bool(details.get("recovery") and len(restored) == 1
                                                   and restored[0].read_text("utf-8") == "safe synthetic fixture")
                        result["explorer_move"] = bool(details.get("explorer_move") and (testdir / "move-fixture.txt").is_file()
                                                     and not (testdir / "nested" / "move-fixture.txt").exists())
                        result["ok"] = all(result.get(x) for x in ("dom", "bridge", "input", "hex", "hex_search", "image", "dotfiles",
                                                                  "markdown", "fonts", "integrated_chat", "ancestry", "rename", "recovery", "chrome", "resize",
                                                                  "workarea", "normal_client", "restore_bounds", "preferences", "frontend_preferences", "problems", "file_actions", "explorer_move", "terminal"))
                        if result.get("debug_applicable"):
                            result["ok"] = result["ok"] and result.get("debug") is True
                        if not result["ok"] and "error" not in result:
                            result["error"] = "Uma ou mais verificações da janela WebView2 falharam."
                        break
                    time.sleep(.08)
                else:
                    raise RuntimeError("Não houve resposta aos testes da interface WebView2.")
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            if scratch:
                win.confirm_close = False
                win.destroy()
    engine.start()
    try:
        webview.start(await_ui if (choices or scratch or launch_terminal) else None, gui="edgechromium", debug=False,
                      private_mode=True)
    finally:
        bridge._close_services()
        engine.stop()
        if scratch:
            with opt.self_check.open("x", encoding="utf-8") as report:
                json.dump(result, report, ensure_ascii=False)
            scratch.cleanup()
    return 0 if not opt.self_check or result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Windows desktop host, with a local web UI and explicit, native file grants."""
from __future__ import annotations

import argparse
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

VERSION = "0.4.2"
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


class Dialogs:
    def __init__(self, webview):
        self.webview = webview
        self.window = None

    def pick_folder(self):
        return self.window.create_file_dialog(self.webview.FileDialog.FOLDER) or ()

    def pick_files(self):
        return self.window.create_file_dialog(self.webview.FileDialog.OPEN, allow_multiple=True) or ()

    def pick_plugins(self):
        return self.window.create_file_dialog(self.webview.FileDialog.OPEN, file_types=(
            "Extensões (*.vsix;*.obscure-plugin;*.json)", "Todos os arquivos (*.*)")) or ()

    def pick_save(self, name):
        return self.window.create_file_dialog(self.webview.FileDialog.SAVE, save_filename=name) or ()

    def confirm(self, title, body):
        return self.window.create_confirmation_dialog(title, body)

    def dirty(self, changed):
        # WinForms implements the native X with its own confirmation dialog; do not
        # call into JS on the UI thread or block it waiting for a bridge promise.
        self.window.confirm_close = changed

    def close(self):
        threading.Thread(target=self.window.destroy, daemon=True).start()
        return True


def wire_guard(window, ready):
    """Only the one local editor document may navigate in the bridge-enabled view."""
    def before_show():
        view = window.native.webview

        def on_navigate(sender, args):
            if not permitted_page(args.Uri, window.real_url):
                args.Cancel = True

        view.NavigationStarting += on_navigate
        try:
            view.AllowExternalDrop = False
        except Exception:
            # The external-drop setting may be unavailable before initialization;
            # NavigationStarting above still blocks any non-app destination.
            pass
        ready.set()
    window.events.before_show += before_show


def main(argv=None):
    args = argparse.ArgumentParser(description="Obscure Project - WebView2")
    args.add_argument("--version", action="version", version="Obscure Project " + VERSION)
    args.add_argument("--self-check", type=Path, metavar="REPORT", help="Verificar o DOM e o bridge em uma janela de teste")
    args.add_argument("files", type=Path, nargs="*", help="Arquivos para abrir, escolhidos na linha de comando")
    opt = args.parse_args(argv)
    if opt.self_check and opt.self_check.exists():
        args.error("O relatório já existe. Escolha um novo nome.")
    if os.name != "nt":
        args.error("Este host usa Microsoft Edge WebView2 no Windows.")
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = False
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
    ready = threading.Event()
    dialogs = Dialogs(webview)
    scratch = tempfile.TemporaryDirectory(prefix="obscure-smoke-") if opt.self_check else None
    testdir = Path(scratch.name) if scratch else None
    preferences = testdir or Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ObscureProject"
    native = NativeFiles(dialogs, preferences)
    bridge = Api(native, ready.is_set)
    engine = LocalFrontend(BundledUI(ROOT / "ui" / "dist"))
    win = webview.create_window("Obscure Project", url=engine.url, js_api=bridge,
                                width=1180, height=760, min_size=(580, 360),
                                background_color="#111117", text_select=True,
                                localization={"global.quitConfirmation":
                                  "Existem alterações não salvas. Deseja sair sem salvá-las?"})
    dialogs.window = win
    wire_guard(win, ready)
    result = {"ok":False, "version":VERSION, "renderer":"edgechromium"}
    choices = []
    for path in opt.files if not scratch else ():
        try:
            choices.append(native.grant(path.absolute()))
        except (ValueError, OSError):
            continue
    if scratch:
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
        sample_folder = native.grant(testdir)
        jscheck = """(async()=>{
          try {
            const api=window.pywebview.api;
            const theme=await api.builtin_theme();
            const doc=await api.read_file(%s);
            const bytes=await api.read_hex(%s);
            const image=await api.read_image(%s);
            const files=await api.list_folder(%s);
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
            window.obscureSmoke={bridge:!!theme.ok && !!theme.data['editor.background'],
              input:doc.ok && doc.data.text.startsWith('# Obscure smoke'),
              hex:bytes.ok && bytes.data.hex.startsWith('23204f62'),
              image:decoded && image.data.width===1 && image.data.height===1,
              dotfiles:files.ok && files.data.items.some(file=>file.name==='.env'),
              markdown:Array.from(document.querySelectorAll('h1')).some(h=>h.textContent==='Obscure smoke'),
              fonts:fonts.every(Boolean),
              dom:document.querySelector('#root')?.childElementCount||0};
          } catch (_e) {window.obscureSmoke={bridge:false,input:false,dom:0}}
        })();""" % (*[json.dumps(e["id"]) for e in (sample, sample, sample_image, sample_folder)], json.dumps(sample))

    def await_ui():
        try:
            deadline = time.monotonic()+45
            while time.monotonic() < deadline:
                if win.run_js("Boolean(window.obscureReady && window.pywebview?.api?.read_file && document.querySelector('#root')?.childElementCount)"):
                    break
                time.sleep(.12)
            else:
                raise RuntimeError("A interface React ou o bridge não ficou pronto.")
            if choices:
                win.run_js("window.obscureOpenEntries?.(" + json.dumps(choices,ensure_ascii=True) + ")")
            if scratch:
                win.run_js(jscheck)
                while time.monotonic() < deadline:
                    details = win.run_js("window.obscureSmoke || null")
                    if isinstance(details, dict):
                        result.update(details)
                        result["ok"] = all(details.get(x) for x in ("dom", "bridge", "input", "hex", "image", "dotfiles", "markdown", "fonts"))
                        break
                    time.sleep(.08)
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            if scratch:
                win.confirm_close = False
                win.destroy()
    engine.start()
    try:
        webview.start(await_ui if (choices or scratch) else None, gui="edgechromium", debug=False,
                      private_mode=True)
    finally:
        engine.stop()
        if scratch:
            with opt.self_check.open("x", encoding="utf-8") as report:
                json.dump(result, report, ensure_ascii=False)
            scratch.cleanup()
    return 0 if not opt.self_check or result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

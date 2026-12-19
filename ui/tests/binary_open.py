"""Open real synthetic granted files through the compiled workbench."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

PROJECT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PROJECT / "app"), str(PROJECT / "app" / "tests")]
from assets import BundledUI, LocalFrontend
from bridge import Api, MAX_FILE, NativeFiles
from test_preview import Pickers, coff_object


@contextmanager
def served():
    dist = Path(os.environ.get("OBSCURE_DIST", PROJECT / "ui" / "dist"))
    engine = LocalFrontend(BundledUI(dist))
    engine.start()
    try:
        yield engine.url
    finally:
        engine.stop()


FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
window.pywebview={api:{
  builtin_theme:()=>ok({}), list_plugins:()=>ok([]), set_dirty:()=>ok(null),
  choose_folder:()=>nativeBinaryFixture('choose_folder'),
  list_folder:(...args)=>nativeBinaryFixture('list_folder',...args),
  read_document:(...args)=>nativeBinaryFixture('read_document',...args),
  read_file:(...args)=>nativeBinaryFixture('read_file',...args),
  read_hex:(...args)=>nativeBinaryFixture('read_hex',...args),
  save_file:(...args)=>nativeBinaryFixture('save_file',...args),
  session_run_file:()=>{throw Error('Opening a binary must never launch it')},
}};
"""
HANDLERS = {"choose_folder","list_folder","read_document","read_file","read_hex","save_file"}


def test():
    with tempfile.TemporaryDirectory() as tmp, served() as url, sync_playwright() as p:
        root = Path(tmp) / "synthetic-project"
        root.mkdir()
        obj = root / "fixture.obj"
        raw = coff_object()
        with obj.open("wb") as handle:
            handle.write(raw)
            handle.seek(MAX_FILE+1)
            handle.write(b"tail")
        model = root / "scene.obj"
        model.write_text("# Wavefront\nv 0 0 0\n", encoding="utf-8")
        dialogs = Pickers()
        dialogs.folders = (root,)
        api = Api(NativeFiles(dialogs,Path(tmp)/"settings"))
        calls = []

        def native(method, *args):
            assert method in HANDLERS, method
            calls.append((method,*args))
            return getattr(api,method)(*args)

        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                    headless=True,args=["--disable-dev-shm-usage","--no-sandbox"])
        page = browser.new_page(viewport={"width":1180,"height":760})
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror",lambda exc: errors.append(str(exc)))
        page.expose_function("nativeBinaryFixture",native)
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator('body[data-obscure-ready="true"]').wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        tree = page.locator(".tree")
        tree.get_by_role("button",name="fixture.obj",exact=True).click()
        grid = page.locator(".hex-grid")
        expect(grid.locator("tbody").get_by_text("0x00000000",exact=True)).to_be_visible()
        expect(grid.locator("tbody").get_by_text("64",exact=True).first).to_be_visible()
        assert sum(call[0]=="read_document" for call in calls) == 1, calls
        assert sum(call[0]=="read_hex" for call in calls) == 1, calls
        assert not any(call[0]=="read_file" for call in calls), calls
        expect(page.locator(".cm-content")).to_have_count(0)
        expect(page.get_by_role("button",name="Salvar arquivo",exact=True)).to_have_count(0)
        page.keyboard.press("Control+s")
        assert not any(call[0]=="save_file" for call in calls), calls
        assert obj.stat().st_size==MAX_FILE+5
        with obj.open("rb") as handle:
            assert handle.read(len(raw))==raw

        page.get_by_role("button",name="Próxima página de bytes",exact=True).click()
        expect(grid.locator("tbody").get_by_text("0x00001000",exact=True)).to_be_visible()
        tree.get_by_role("button",name="scene.obj",exact=True).click()
        expect(page.locator(".cm-content")).to_contain_text("Wavefront")
        expect(grid).to_have_count(0)
        assert not errors, errors
        browser.close()
    print("PASS: oversized valid COFF .obj opens read-only in one Hex page read, paginates, cannot save or execute; Wavefront .obj remains text")


if __name__=="__main__":
    test()

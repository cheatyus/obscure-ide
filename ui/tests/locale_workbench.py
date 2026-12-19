"""Exercise the bundled workbench in all five locales; never translate file or search data."""
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from workspace import FIXTURE

# The fixture intentionally names a file after an actual menu label.
CASES = [
    ("pt-BR", "Espaço de trabalho.", "Localizar", "Próximo", "Novo arquivo", "Editar um documento"),
    ("en", "Workspace.", "Find", "Next", "New file", "Edit a document"),
    ("fr", "Espace de travail.", "Rechercher", "Suivant", "Nouveau fichier", "Modifier un document"),
    ("it", "Area di lavoro.", "Trova", "Successivo", "Nuovo file", "Modifica un documento"),
    ("ru", "Рабочая область.", "Найти", "Далее", "Новый файл", "Редактирование документа"),
]

@contextmanager
def serve_bundle():
    base = os.environ.get("OBSCURE_TEST_DIST") or str(Path(__file__).resolve().parents[1] / "dist")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=base))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown(); server.server_close()

def run():
    with serve_bundle() as endpoint, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        for locale, heading, find, next_, new_file, edit_doc in CASES:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.add_init_script(FIXTURE + "\nprefs.profiles['Padrão'].settings.locale=" + json.dumps(locale)
                + ";entries.a[0].name='Abrir pasta';text.a1='Novo arquivo';rootA.name='Salvar';")
            page.goto(endpoint)
            page.locator('body[data-obscure-ready=true]').wait_for()
            expect(page.locator(".welcome h1")).to_have_text(heading)
            expect(page.locator(".welcome")).to_contain_text(edit_doc)
            expect(page.locator(".welcome .shortcut").first).to_contain_text(new_file)
            page.locator(".main-launch").click()
            tree = page.locator(".workspace-roots")
            expect(tree).to_contain_text("Salvar")
            tree.get_by_role("button", name="Abrir pasta", exact=True).click()
            expect(page.get_by_role("tab", name="Abrir pasta", exact=True)).to_be_visible()
            editor = page.locator(".cm-content").first
            expect(editor).to_have_text("Novo arquivo")
            editor.click(); page.keyboard.press("Control+f")
            search = page.locator(".cm-search input[name=search]")
            expect(search).to_have_attribute("placeholder", find)
            expect(page.locator(".cm-search button[name=next]")).to_have_text(next_)
            search.fill("Abrir pasta")
            expect(search).to_have_value("Abrir pasta")
            page.keyboard.press("Escape")
            expect(editor).to_have_text("Novo arquivo")
            assert not errors, (locale, errors)
            page.close()
            print(f"PASS {locale}: welcome, Explorer, file tab and find panel; source, filename, folder and query intact")
        browser.close()

if __name__ == "__main__":
    run()

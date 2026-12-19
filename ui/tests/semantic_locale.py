"""Real Vite entry and native CSP: bundled TypeScript produces localized quick fixes."""
import os
from playwright.sync_api import sync_playwright, expect
from editor_code_menu import FIXTURE, served

CASES = [
    ("pt-BR", "Correção rápida…", "Correção rápida", "Não é possível localizar", "Alterar"),
    ("en", "Quick Fix…", "Quick Fix", "Cannot find name", "Change"),
    ("fr", "Correction rapide…", "Correction rapide", "est introuvable", "Changer"),
    ("it", "Correzione rapida…", "Correzione rapida", "non è stato trovato", "Modificare"),
    ("ru", "Быстрое исправление…", "Быстрое исправление", "Не удается найти", "Измените"),
]

def run():
    with served() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('CHROME_PATH','/usr/bin/chromium'),
                                      args=['--no-sandbox','--disable-dev-shm-usage'])
        for locale, action, title, explanation, fix in CASES:
            page = browser.new_page(viewport={'width':1250,'height':820},reduced_motion='reduce')
            page.set_default_timeout(9000)
            requests = []
            page.on('request',lambda req: requests.append(req.url))
            page.add_init_script(FIXTURE + f"\nprefs.profiles['Padrão'].settings.locale='{locale}';")
            response=page.goto(url)
            assert "object-src 'none'" in response.headers['content-security-policy']
            page.locator('body[data-obscure-ready=true]').wait_for()
            page.locator('.main-launch').click()
            page.locator('.workspace-roots').get_by_role('button',name='fix.cts',exact=True).click()
            editor=page.locator('.stage .editor-split .cm-content').first
            editor.click(); page.keyboard.press('Control+Home'); page.keyboard.press('End'); page.keyboard.press('ArrowLeft')
            for _ in "knownValu": page.keyboard.press('Shift+ArrowLeft')
            assert not any("diagnosticMessages.generated" in u for u in requests)
            page.keyboard.press('Shift+F10')
            page.get_by_role('menuitem',name=action,exact=True).click()
            dialog=page.get_by_role('dialog',name=title,exact=True)
            expect(dialog).to_contain_text(explanation,timeout=12000)
            choice=dialog.locator('.editor-action-list button').first
            expect(choice).to_contain_text(fix)
            expect(choice).to_contain_text('knownValue')
            expect(editor).to_contain_text('knownValu;')
            assert not any(not u.startswith(url) for u in requests)
            chunks=[u for u in requests if "diagnosticMessages.generated" in u]
            assert len(chunks)==(0 if locale=='en' else 1), chunks
            page.close()
            print(f"PASS {locale}: real TS quick fix title and diagnostic in selected language; original symbols; local-on-demand bundle")
        browser.close()

if __name__=="__main__":
    run()

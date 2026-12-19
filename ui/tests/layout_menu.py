"""Dock and reset through the unified menus and keyboard-searchable palette."""
import os

from playwright.sync_api import expect, sync_playwright

from smoke import served
from workspace import FIXTURE


BRIDGE = FIXTURE + r"""
const before = JSON.parse(localStorage.getItem('layout-menu-state') || 'null');
prefs = before || {version:1, revision:0, activeProfile:'Padrão',
  profiles:{'Padrão':{settings:{fontSize:17, theme:'dark-modern'},bindings:{}},
            'Outro':{settings:{locale:'fr',layout:{panelPosition:'right'}},bindings:{}}}};
window.pywebview.api.save_preferences = (value, revision) => {
  if (revision !== prefs.revision) return Promise.resolve({ok:false,error:'wrong revision'});
  prefs = {...value, revision:revision + 1};
  localStorage.setItem('layout-menu-state', JSON.stringify(prefs));
  return ok(prefs);
};
"""


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                          args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1280, "height": 840}, reduced_motion="reduce")
        page.set_default_timeout(6500)
        page.add_init_script(BRIDGE)
        page.goto(url)
        page.locator("html[data-obscure-preferences=true]").wait_for()

        def open_branch(name):
            page.get_by_role("menuitem", name=name, exact=True).hover()

        def await_saved(position):
            page.wait_for_function("""pos => {
              const p = JSON.parse(localStorage.getItem('layout-menu-state')||'{}');
              return p.profiles?.['Padrão']?.settings.layout?.panelPosition === pos;
            }""", arg=position)

        page.get_by_role("button", name="Visualizar", exact=True).click()
        open_branch("Organizar áreas")
        open_branch("Posição do painel")
        top = page.get_by_role("menuitemcheckbox", name="Painel no topo", exact=True)
        expect(top).to_have_attribute("aria-checked", "false")
        top.click()
        await_saved("top")

        def command(label):
            page.keyboard.press("Control+Shift+p")
            palette = page.get_by_role("dialog", name="Paleta de comandos")
            palette.get_by_role("textbox", name="Buscar um comando").fill(label)
            palette.get_by_role("button", name=label, exact=True).click()
            expect(palette).not_to_be_visible()

        command("Painel à direita")
        await_saved("right")
        page.reload()
        page.locator("html[data-obscure-preferences=true]").wait_for()
        page.get_by_role("button", name="Visualizar", exact=True).click()
        open_branch("Organizar áreas")
        open_branch("Posição do painel")
        expect(page.get_by_role("menuitemcheckbox", name="Painel à direita", exact=True)).to_have_attribute("aria-checked", "true")
        page.mouse.click(1200, 550)
        command("Restaurar layout padrão")
        await_saved("bottom")
        saved = page.evaluate("JSON.parse(localStorage.getItem('layout-menu-state'))")
        assert saved["profiles"]["Padrão"]["settings"]["fontSize"] == 17
        assert saved["profiles"]["Padrão"]["settings"]["theme"] == "dark-modern"
        assert saved["profiles"]["Outro"]["settings"]["layout"]["panelPosition"] == "right"
        browser.close()
        print("PASS: docking actions exposed by nested menus and palette, persisted checkmark, scoped reset")


if __name__ == "__main__":
    test()

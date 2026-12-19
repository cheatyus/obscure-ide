"""Production UI: command picker, persistent PTY across placements, startup hook."""
import os
import re
from playwright.sync_api import expect, sync_playwright
from smoke import served
from bottom_panel import FIXTURE

MOCK = FIXTURE + r"""
window.panelFixture.windows=[];
window.pywebview.api.new_terminal_window=(profile,folder)=>{
  window.panelFixture.windows.push({profile,folder}); return ok(true);
};
"""

def test():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":760})
        page.set_default_timeout(6500)
        errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(MOCK);page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        gear=page.locator(".rail").get_by_role("button",name="Configurações",exact=True)
        assert gear.locator("svg.lucide-settings").bounding_box()["width"]>=15
        gear.click()
        settings=page.get_by_role("dialog",name="Preferências")
        settings.get_by_role("heading",name="Configurações").wait_for()
        settings.get_by_role("button",name="Fechar preferências").click()

        trigger=page.locator(".command-button")
        expect(trigger.locator("svg.lucide-search")).to_be_visible()
        expect(trigger.locator("kbd svg.lucide-chevron-up")).to_be_visible()
        assert trigger.get_attribute("title")=="Paleta de comandos (Ctrl+Shift+P)"
        trigger.click()
        palette=page.get_by_role("dialog",name="Paleta de comandos")
        search=palette.get_by_role("textbox",name="Buscar um comando")
        expect(search).to_be_focused()
        search.fill("Configuracoes")
        page.keyboard.press("ArrowDown");page.keyboard.press("Enter")
        expect(palette).to_have_count(0)
        settings.get_by_role("heading",name="Configurações").wait_for()
        settings.get_by_role("button",name="Terminal",exact=True).click()
        select=settings.get_by_label("Perfil padrão do terminal")
        select.select_option("node")
        expect(select).to_have_value("node")
        settings.get_by_role("button",name="Fechar preferências").click()
        page.keyboard.press("Control+Shift+p");expect(search).to_be_focused()
        page.keyboard.press("Escape");expect(palette).to_have_count(0)

        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        toggle=page.get_by_role("button",name="Alternar painel inferior",exact=True)
        panel=page.get_by_role("region",name="Painel inferior")
        if not panel.is_visible(): toggle.click()
        expect(panel).to_be_visible()
        launch=panel.get_by_role("button",name="Nova sessão",exact=True)
        expect(launch).to_have_attribute("title","Nova sessão · Node.js")
        launch.click()
        panel.get_by_text("Sessão aberta",exact=False).first.wait_for()
        assert page.evaluate("panelFixture.started.length")==1
        panel.evaluate("(node)=>window.initialPanel=node")
        original=panel.bounding_box()["height"]
        panel.get_by_role("button",name=re.compile("^Maximizar painel")).click()
        assert page.locator(".editor-split").bounding_box() is None
        assert panel.bounding_box()["height"]>original+120
        panel.get_by_role("button",name=re.compile("^Restaurar painel")).click()
        assert abs(panel.bounding_box()["height"]-original)<3

        panel.get_by_role("button",name="Ações do terminal",exact=True).click()
        page.get_by_role("menuitem",name=re.compile("Mover.*editor|Abrir.*editor",re.I)).click()
        expect(page.locator("[data-terminal-slot=editor] .workbench-bottom")).to_be_visible()
        assert panel.evaluate("(node)=>window.initialPanel===node")
        assert page.evaluate("panelFixture.started.length")==1
        page.get_by_role("tab",name="app.js",exact=True).click()
        expect(panel).to_be_hidden()
        page.get_by_role("tab",name="Terminal no editor",exact=True).click()
        expect(panel).to_be_visible()
        panel.get_by_text("Sessão aberta",exact=False).first.wait_for()
        panel.get_by_role("button",name="Mover para o painel",exact=True).click()
        expect(page.locator("[data-terminal-slot=dock] .workbench-bottom")).to_be_visible()
        assert panel.evaluate("(node)=>window.initialPanel===node")
        assert page.evaluate("panelFixture.started.length")==1
        panel.get_by_role("button",name="Opções de nova sessão",exact=True).click()
        page.get_by_role("menuitem",name="Nova janela de terminal",exact=True).click()
        page.locator("[data-context-menu][data-menu-depth='1']").get_by_role("menuitem",name="Node.js",exact=True).click()
        page.wait_for_function("()=>panelFixture.windows.length===1")
        assert page.evaluate("panelFixture.windows")==[{"profile":"node","folder":"workspace"}]
        assert page.evaluate("panelFixture.started.length")==1
        panel.get_by_role("button",name="Ocultar painel inferior",exact=True).click()
        expect(panel).to_be_hidden()
        assert page.evaluate("panelFixture.stopped.length")==0

        second=browser.new_page()
        second.add_init_script(MOCK);second.goto(url)
        second.locator("body[data-obscure-ready=true]").wait_for()
        second.evaluate("()=>window.obscureOpenTerminal({profile:'cmd',folderId:null})")
        second.get_by_text("Sessão aberta",exact=False).first.wait_for()
        assert second.evaluate("panelFixture.started")==[{"profile":"cmd","folder":None}]
        assert second.evaluate("async()=>Boolean((await pywebview.api.load_preferences()).data.profiles['Padrão'].settings.panel)") is False

        page.set_viewport_size({"width":580,"height":520})
        page.locator("html").evaluate("(el)=>el.style.setProperty('--obs-ui-scale','1.5')")
        bounds=page.evaluate("""()=>{
          const rect=s=>document.querySelector(s).getBoundingClientRect();
          return {menus:rect('.menus').right,picker:rect('.command-button').left,
                  pickerRight:rect('.command-button').right,controls:rect('.app-window-controls').left,
                  controlsRight:rect('.app-window-controls').right,viewport:innerWidth};
        }""")
        assert bounds["menus"]<=bounds["picker"] and bounds["pickerRight"]<=bounds["controls"],bounds
        assert bounds["controlsRight"]<=bounds["viewport"]+1,bounds
        assert not errors,errors
        print("PASS: settings gear; SVG command picker; profile persistence; maximize/restore; moving single live panel and hiding; startup intent once, no persisted panel change")
        browser.close()

if __name__=="__main__": test()

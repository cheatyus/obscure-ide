"""Each docked sidebar can hide/reopen independently without detaching its state."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from terminal_below_editor import aim, rect, start_drag
from terminal_dock import MOCK


def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1260,"height":820},device_scale_factor=1.25,reduced_motion="reduce")
        page.set_default_timeout(7000)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(MOCK+'''
          prefs.profiles['Padrão'].settings={panel:true,secondarySidebar:true,uiZoom:125,
            layout:{primaryWidth:265,secondaryWidth:242}};
          window.readSettings=()=>prefs.profiles['Padrão'].settings;
        ''')
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        primary=page.locator(".primary-side")
        secondary=page.locator(".secondary-side")
        panel=page.locator(".workbench-bottom")
        stage=page.locator(".stage")
        primary_close=primary.get_by_role("button",name="Fechar barra lateral principal",exact=True)
        secondary_close=secondary.get_by_role("button",name="Fechar barra lateral secundária",exact=True)
        rail=page.locator(".rail")
        reopen_primary=rail.get_by_role("button",name="Alternar barra lateral",exact=True)

        def options():
            page.locator(".menus").get_by_role("button",name="Visualizar",exact=True).click()
            page.get_by_role("menuitem",name="Organizar áreas",exact=True).hover()

        def reopen_secondary():
            options()
            action=page.get_by_role("menuitemcheckbox",name="Barra lateral secundária",exact=True)
            expect(action).to_have_attribute("aria-checked","false")
            action.click()
            expect(secondary_close).to_be_visible()

        # Start a local fixture session, dock it into the secondary, and ensure
        # hiding the region does not stop it or discard unsent command text.
        term=page.locator("[data-tool-content=terminal]")
        term.get_by_role("button",name="Nova sessão",exact=True).click()
        term.get_by_text("Sessão aberta",exact=False).first.wait_for()
        term.evaluate("node=>window.originalTerminal=node")
        command=term.get_by_role("textbox",name="Comando da sessão")
        command.fill("rascunho fica aqui")
        start_drag(page,panel.locator("[data-tool-tab=terminal]"))
        aim(page,secondary.locator(".tool-drop-zones [data-tool-drop=join]"))
        page.mouse.up()
        expect(secondary.locator("[data-tool-content=terminal]")).to_be_visible()
        saved_layout=page.evaluate("readSettings().toolLayout")
        bw=[rect(primary)["width"],rect(secondary)["width"]]

        secondary_close.click()
        expect(secondary).to_have_count(0)
        expect(stage).to_be_focused()
        expect(primary_close).to_be_visible()
        assert page.evaluate("readSettings().secondarySidebar") is False
        reopen_secondary()
        expect(command).to_have_value("rascunho fica aqui")
        assert term.evaluate("node=>node===window.originalTerminal")
        assert page.evaluate("panelFixture.started.length===1 && !panelFixture.stopped.length && !panelFixture.input.length")

        # Keyboard and pointer routes depend on semantic region, not which
        # physical side the user placed it on. Use real menu, never preferences.
        options()
        page.get_by_role("menuitem",name="Posição da barra principal",exact=True).hover()
        page.get_by_role("menuitemcheckbox",name="Barra principal à direita",exact=True).click()
        expect(page.locator(".body")).to_have_attribute("data-primary-side","right")
        assert rect(secondary)["x"] < rect(primary)["x"]
        primary_close.focus()
        page.keyboard.press("Enter")
        expect(primary).to_have_count(0)
        expect(stage).to_be_focused()
        expect(secondary_close).to_be_visible()
        assert page.evaluate("readSettings().primarySidebar") is False
        reopen_primary.click()
        expect(primary_close).to_be_visible()
        assert primary.locator(".tree").get_by_role("button",name="app.js",exact=True).is_visible()
        assert [rect(primary)["width"],rect(secondary)["width"]]==bw
        assert page.evaluate("readSettings().toolLayout")==saved_layout

        # Compact Extensions shares the same close action; in a narrow window
        # the Explorer X still fits without covering its five toolbar buttons.
        rail.get_by_role("button",name="Extensões",exact=True).click()
        expect(primary_close).to_be_visible()
        primary_close.click()
        expect(primary).to_have_count(0)
        rail.get_by_role("button",name="Explorador",exact=True).click()
        page.set_viewport_size({"width":580,"height":360})
        # The shell fits the regions from a ResizeObserver, so let it finish
        # before requiring the compact Explorer toolbar's two-track header.
        page.wait_for_function("""()=>document.querySelector(".primary-side").getBoundingClientRect().width<=240""")
        for bar,close in ((primary,primary_close),(secondary,secondary_close)):
            expect(close).to_be_visible()
            outer=rect(bar);x=rect(close)
            assert x["width"]>=24 and x["height"]>=24
            assert x["x"]>=outer["x"]-.5 and x["x"]+x["width"]<=outer["x"]+outer["width"]+.5
        actions=rect(primary.locator(".explorer-tools"))
        close=rect(primary_close)
        assert actions["y"]>=close["y"]+close["height"]-.5
        assert not errors,errors
        browser.close()
        print("PASS: independent sidebar X via mouse and Enter, menu/rail reopen, state/PTY and widths preserved, flipped and narrow 125%")


if __name__=="__main__":
    run()

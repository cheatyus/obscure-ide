"""Run the installed UI bundle with an inert bridge and drag the same Terminal host."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from panel_docking import close_layout, open_layout
from terminal_dock import MOCK


def rect(locator):
    box = locator.bounding_box()
    assert box, locator
    return box


def near(a, b):
    return abs(a-b)<1.5


def point(locator):
    box=rect(locator)
    return box["x"]+box["width"]/2,box["y"]+box["height"]/2


def start_drag(page, source):
    # Playwright waits for stable geometry before scrolling. The shell first
    # measures the real sidebar width after a viewport / zoom change.
    source.scroll_into_view_if_needed()
    x,y=point(source)
    assert source.evaluate("(el,[x,y])=>el.contains(document.elementFromPoint(x,y))",[x,y])
    page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+16,y+5,steps=6)


def aim(page, target):
    expect(target).to_be_visible()
    x,y=point(target)
    page.mouse.move(x,y,steps=9);page.mouse.move(x+1,y)
    expect(target).to_have_attribute("data-tool-preview","true")


def centered(page, preview=None):
    editor=rect(page.locator(".editor-workspace"))
    panel=rect(page.locator(".workbench-bottom"))
    left=rect(page.locator(".primary-side"))
    right=rect(page.locator(".secondary-side"))
    minimap=page.locator(".obscure-minimap-shell:visible")
    expected_right=rect(minimap)["x"] if minimap.count() else editor["x"]+editor["width"]
    assert near(editor["x"],panel["x"]) and near(expected_right,panel["x"]+panel["width"]), (editor,panel,expected_right)
    assert near(editor["y"]+editor["height"],panel["y"]), (editor,panel)
    assert left["x"]+left["width"] <= editor["x"] and right["x"] >= editor["x"]+editor["width"]
    row=rect(page.locator("[data-editor-command-bar]"))
    assert near(left["height"],right["height"]) and near(left["y"],row["y"]) and near(right["y"],row["y"]), (row,left,right)
    assert near(row["y"]+row["height"],editor["y"]), (row,editor)
    assert near(left["height"],row["height"]+editor["height"]+panel["height"]), (row,left,editor,panel)
    assert page.locator('.stage').get_attribute('data-terminal-full') is None
    if preview:
        assert all(near(preview[field],panel[field]) for field in ("x","y","width","height")), (preview,panel)


def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1240,"height":780},device_scale_factor=1.25)
        page.set_default_timeout(7000)
        errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(MOCK+'''
          prefs.profiles['Padrão'].settings = {panel:true,secondarySidebar:true,
            layout:{panelPosition:"right",panelAlignment:"justify"}};
          window.writes=[];
          window.pywebview.api.save_preferences=value=>{prefs=value;writes.push(value);return ok(value)};
        ''')
        page.goto(url)
        page.locator('[data-obscure-ready=true]').wait_for()
        page.locator(".side-empty button").click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        panel=page.locator(".workbench-bottom")
        expect(panel).to_have_attribute("data-dock","right")
        terminal=page.locator("[data-tool-content=terminal]")
        terminal.get_by_role("button",name="Nova sessão",exact=True).click()
        terminal.get_by_text("Sessão aberta",exact=False).first.wait_for()
        terminal.evaluate("(node)=>window.liveHost=node")
        command=terminal.get_by_role("textbox",name="Comando da sessão")
        command.fill("rascunho que não deve executar")

        def live():
            expect(command).to_have_value("rascunho que não deve executar")
            assert terminal.evaluate("(node)=>node===window.liveHost")
            assert page.evaluate("panelFixture.started.length===1&&panelFixture.stopped.length===0&&panelFixture.input.length===0")

        def drop_below(source):
            start_drag(page,source)
            aim(page,page.locator("[data-tool-dock-below-editor]"))
            expect(page.locator("[data-drag-preview=tool]")).to_have_attribute("data-drag-allowed","true")
            preview=rect(page.locator("[data-tool-dock-footprint]"))
            page.mouse.up()
            expect(panel).to_have_attribute("data-dock","bottom")
            expect(page.locator("[data-tool-dock-below-editor]")).to_have_count(0)
            expect(page.locator("[data-drag-preview=tool]")).to_have_count(0)
            centered(page,preview)
            live()

        # From the Terminal-as-document slot, not the panel grip.
        terminal.get_by_role("button",name="Ações do terminal",exact=True).click()
        page.get_by_role("menuitem",name="Mover para a área do editor",exact=True).click()
        expect(page.locator("[data-terminal-slot=editor] .workbench-bottom")).to_be_visible()
        drop_below(page.locator(".terminal-filetab [data-tool-drag=terminal]:visible"))
        assert page.evaluate("writes.at(-1).profiles['Padrão'].settings.layout.panelAlignment")=="center"

        # Move to an auxiliary group and dock that same terminal back directly
        # below the editor at the real narrow zoom with both sidebars present.
        start_drag(page,panel.locator("[data-tool-tab=terminal]"))
        aim(page,page.locator(".tool-drop-zones [data-tool-region=secondary][data-tool-drop=join]"))
        page.mouse.up()
        auxiliary=page.locator(".secondary-side")
        expect(auxiliary.locator("[data-tool-content=terminal]")).to_be_visible()
        live()
        prefs=open_layout(page)
        prefs.get_by_role("button",name="Configurações",exact=True).click()
        prefs.get_by_role("combobox",name="Escala da interface").select_option("125")
        close_layout(prefs)
        page.set_viewport_size({"width":580,"height":360})
        page.wait_for_function("""()=>{
          const tab=document.querySelector('.secondary-side [data-tool-tab=terminal]');
          const a=tab.getBoundingClientRect(),b=tab.closest('.tool-tabs').getBoundingClientRect();
          return a.left>=b.left-1&&a.right<=b.right+1;
        }""")
        drop_below(auxiliary.locator("[data-tool-tab=terminal]"))
        page.set_viewport_size({"width":1240,"height":780})

        # Direct keyboard-routed action restores Center while preserving the
        # custom Split tree and the stable Terminal host.
        start_drag(page,panel.locator("[data-tool-tab=output]"))
        aim(page,panel.locator(".tool-drop-zones [data-tool-region=panel][data-tool-drop=left]"))
        page.mouse.up()
        expect(panel.locator("[data-tool-split]")).to_have_count(1)
        prefs=open_layout(page)
        prefs.get_by_role("combobox",name="Posição do painel").select_option("left")
        close_layout(prefs)
        term=panel.locator("[data-tool-tab=terminal]")
        term.focus();page.keyboard.press("Shift+F10")
        page.get_by_role("menuitem",name="Acoplar abaixo do editor",exact=True).click()
        expect(panel).to_have_attribute("data-dock","bottom")
        centered(page)
        live()
        expect(panel.locator("[data-tool-split]")).to_have_count(0)
        assert page.evaluate("writes.at(-1).profiles['Padrão'].settings.toolLayout.regions.panel.kind")=="split"
        panel.get_by_role("button",name="Restaurar grupos do painel",exact=True).click()
        expect(panel.locator("[data-tool-split]")).to_have_count(1)
        assert not errors,errors
        browser.close()
        print("PASS: terminal dock directly below editor from editor tab/sidebar/keyboard; exact future footprint and 125%, stable PTY and untouched custom groups")


if __name__=="__main__":
    run()

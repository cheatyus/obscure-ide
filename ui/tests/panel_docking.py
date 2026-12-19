"""Verify dock geometry, pointer/keyboard sizes, persistence, and PTY identity."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from terminal_dock import MOCK


def box(locator):
    result = locator.bounding_box()
    assert result
    return result


def near(a, b):
    return abs(a - b) <= 2


def open_layout(page):
    page.locator(".menus").get_by_role("button",name="Visualizar",exact=True).click()
    page.get_by_role("menuitem",name="Layout",exact=True).click()
    prefs = page.get_by_role("dialog",name="Preferências")
    expect(prefs).to_be_visible()
    return prefs


def close_layout(prefs):
    prefs.get_by_role("button",name="Fechar preferências",exact=True).click()


def drag_panel_to(page, panel, position):
    button = panel.get_by_role("button",name="Mover painel",exact=True)
    a = box(button)
    x, y = a["x"]+a["width"]/2, a["y"]+a["height"]/2
    page.mouse.move(x,y); page.mouse.down();page.mouse.move(x+18,y+8,steps=6)
    zone = page.locator(f"[data-dock-target={position}]")
    expect(zone).to_be_visible()
    z = box(zone)
    zx, zy = z["x"]+z["width"]/2,z["y"]+z["height"]/2
    page.mouse.move(zx,zy,steps=7)
    page.mouse.move(zx+1,zy,steps=2)
    expect(zone).to_have_attribute("data-hovered","true")
    page.mouse.up()
    expect(panel).to_have_attribute("data-dock",position)
    expect(zone).not_to_be_visible()


def assert_parts(page, position, rail_position, primary_position):
    stage, work, pnl = (box(page.locator(sel)) for sel in (".stage", ".editor-workspace", ".workbench-bottom"))
    primary, secondary, rail, top, status = (box(page.locator(sel)) for sel in
        (".primary-side", ".secondary-side", ".rail", ".topbar", ".statusbar"))
    if primary_position == "left":
        assert primary["x"]+primary["width"]<stage["x"]+1
        assert secondary["x"]>=stage["x"]+stage["width"]-1
    else:
        assert secondary["x"]+secondary["width"]<stage["x"]+1
        assert primary["x"]>=stage["x"]+stage["width"]-1
    if position in ("left","right"):
        assert near(pnl["height"],stage["height"]) and near(work["height"],stage["height"])
        a,b = (pnl,work) if position=="left" else (work,pnl)
        assert near(a["x"]+a["width"],b["x"])
    else:
        minimap=page.locator(".obscure-minimap-shell:visible")
        expected_end = box(minimap)["x"] if minimap.count() else stage["x"]+stage["width"]
        assert near(pnl["x"]+pnl["width"],expected_end) and near(work["width"],stage["width"])
        a,b = (pnl,work) if position=="top" else (work,pnl)
        assert near(a["y"]+a["height"],b["y"])
    if rail_position == "top":
        assert near(top["y"]+top["height"],rail["y"])
        assert near(rail["y"]+rail["height"],stage["y"])
    elif rail_position == "bottom":
        assert near(stage["y"]+stage["height"],rail["y"])
        assert near(rail["y"]+rail["height"],status["y"])
    else:
        assert near(rail["height"],stage["height"]) and near(rail["y"],stage["y"])
    assert work["width"] >= 140 and work["height"] >= 90, work


def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1240,"height":780})
        page.set_default_timeout(6500)
        errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
        # Keep mock prefs across reloads and count writes, not preview frames.
        page.add_init_script(MOCK+'''
            const prior = localStorage.getItem("docking-fixture");
            if (prior) prefs=JSON.parse(prior);
            window.layoutWrites=[];
            window.pywebview.api.save_preferences = value => {
              prefs=value; layoutWrites.push(value); localStorage.setItem("docking-fixture",JSON.stringify(value));
              return ok(value);
            };
        ''')
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        prefs = open_layout(page)
        prefs.get_by_role("checkbox",name="Barra lateral secundária",exact=True).check()
        prefs.get_by_role("combobox",name="Posição da barra principal",exact=True).select_option("right")
        close_layout(prefs)
        page.get_by_role("button",name="Alternar painel inferior",exact=True).click()
        panel = page.locator(".workbench-bottom")
        expect(panel).to_have_attribute("data-dock","bottom")
        panel.get_by_role("button",name="Nova sessão",exact=True).click()
        panel.get_by_text("Sessão aberta",exact=False).first.wait_for()
        panel.evaluate("(node)=>window.dockIdentity=node")
        assert_parts(page,"bottom","side","right")
        grip=panel.get_by_role("button",name="Mover painel",exact=True)
        grip.press("Enter")
        close_layout(page.get_by_role("dialog",name="Preferências"))
        grab=box(grip)
        x,y=grab["x"]+grab["width"]/2,grab["y"]+grab["height"]/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+20,y+8,steps=5)
        expect(page.locator(".panel-dock-targets")).to_be_visible()
        page.keyboard.press("Escape");page.mouse.up()
        expect(page.locator(".panel-dock-targets")).not_to_be_visible()
        expect(page.get_by_role("dialog",name="Preferências")).not_to_be_visible()
        expect(panel).to_have_attribute("data-dock","bottom")
        assert page.evaluate("panelFixture.started.length")==1
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+20,y+8,steps=5)
        expect(page.locator(".panel-dock-targets")).to_be_visible()
        page.keyboard.press("Control+j")
        expect(panel).not_to_be_visible()
        expect(page.locator(".panel-dock-targets")).not_to_be_visible()
        page.mouse.up()
        page.keyboard.press("Control+j")
        expect(panel).to_be_visible()
        assert page.evaluate("panelFixture.started.length")==1
        for position in ("left","top","right","bottom"):
            drag_panel_to(page,panel,position)
            assert_parts(page,position,"side","right")
            assert panel.evaluate("(node)=>node===window.dockIdentity")
            assert page.evaluate("panelFixture.started.length")==1
            assert page.evaluate("panelFixture.stopped.length")==0
        prefs=open_layout(page)
        position=prefs.get_by_role("combobox",name="Posição do painel",exact=True)
        position.select_option("left")
        activity=prefs.get_by_role("combobox",name="Posição da barra de atividades",exact=True)
        activity.select_option("top")
        close_layout(prefs)
        assert_parts(page,"left","top","right")
        width=panel.get_by_role("separator",name="Largura do painel",exact=True)
        before=int(width.get_attribute("aria-valuenow"))
        # Left dock grows to the right and the right-hand Explorer grows left.
        width.press("ArrowLeft")
        expect(width).to_have_attribute("aria-valuenow", str(before-12))
        primary=page.get_by_role("separator",name="Largura da barra lateral",exact=True)
        before=int(primary.get_attribute("aria-valuenow"))
        primary.press("ArrowLeft")
        expect(primary).to_have_attribute("aria-valuenow",str(before+12))
        secondary=page.get_by_role("separator",name="Largura da barra lateral secundária",exact=True)
        before=int(secondary.get_attribute("aria-valuenow"))
        expect(secondary).to_have_attribute("aria-orientation","vertical")
        page.wait_for_function("layoutWrites.at(-1)?.profiles['Padrão'].settings.layout.primaryWidth===272")
        writes_before=page.evaluate("layoutWrites.length")
        b=box(secondary);x=b["x"]+b["width"]/2;y=b["y"]+b["height"]/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+25,y,steps=7)
        expect(secondary).to_have_attribute("aria-valuenow",str(before+25))
        assert page.evaluate("layoutWrites.length")==writes_before
        page.mouse.up()
        page.wait_for_function("(n)=>layoutWrites.length===n+1",arg=writes_before)

        prefs=open_layout(page)
        prefs.get_by_role("combobox",name="Posição da barra de atividades").select_option("bottom")
        close_layout(prefs)
        assert_parts(page,"left","bottom","right")
        # The short viewport gets a temporary bottom dock, without persisting it.
        prefs=open_layout(page)
        prefs.get_by_role("button",name="Configurações",exact=True).click()
        prefs.get_by_role("combobox",name="Escala da interface").select_option("125")
        close_layout(prefs)
        page.set_viewport_size({"width":580,"height":360})
        expect(panel).to_have_attribute("data-dock","bottom")
        assert_parts(page,"bottom","bottom","right")
        assert page.evaluate("JSON.parse(localStorage.getItem('docking-fixture')).profiles['Padrão'].settings.layout.panelPosition")== "left"
        page.set_viewport_size({"width":1240,"height":780})
        expect(panel).to_have_attribute("data-dock","left")
        assert_parts(page,"left","bottom","right")
        prefs=open_layout(page)
        prefs.get_by_role("checkbox",name="Mostrar barra de status").uncheck()
        prefs.get_by_role("combobox",name="Posição da barra de atividades").select_option("hidden")
        close_layout(prefs)
        expect(page.locator(".statusbar")).to_be_hidden()
        expect(page.locator(".rail")).to_be_hidden()
        page.reload()
        page.locator("[data-obscure-ready=true]").wait_for()
        expect(panel).to_have_attribute("data-dock","left")
        expect(page.locator(".rail")).to_be_hidden()
        expect(page.locator(".statusbar")).to_be_hidden()
        assert not errors,errors
        browser.close()
        print("PASS: four real drag docks; both primary/secondary dividers, live PTY identity, activity+status placement, 580×360/125%, temporary fitting and profile persistence")


if __name__=="__main__":
    run()

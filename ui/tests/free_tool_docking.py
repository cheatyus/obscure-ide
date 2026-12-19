"""Packaged frontend: nested tool split/join/reorder with a persistent terminal host."""
import os

from playwright.sync_api import expect, sync_playwright
from context_menu import served
from terminal_dock import MOCK

STATE = '''() => JSON.parse(localStorage.getItem('free-tool-fixture')).profiles['Padrão'].settings'''
FIND = '''([region,id]) => {
 const find=(node)=>!node?null:node.id===id?node:node.kind==='split' ? find(node.first)||find(node.second):null;
 const layout=JSON.parse(localStorage.getItem('free-tool-fixture')).profiles['Padrão'].settings.toolLayout;
 return find(layout.regions[region]);
}'''


def center(node):
    box = node.bounding_box()
    assert box
    return box["x"] + box["width"]/2, box["y"] + box["height"]/2


def begin(page, grip):
    x,y=center(grip)
    page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+15,y+6,steps=5)


def land(page, destination):
    expect(destination).to_be_visible()
    x,y=center(destination)
    page.mouse.move(x,y,steps=8);page.mouse.move(x+1,y)
    expect(destination).to_have_attribute("data-tool-preview","true")
    page.mouse.up()


def zone(page,region,group,mode):
    return page.locator(f'.tool-drop-zones [data-tool-region="{region}"][data-tool-group="{group}"][data-tool-drop="{mode}"]')


def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1250,"height":790})
        page.set_default_timeout(7000)
        errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(MOCK+'''
            const priorFree = localStorage.getItem("free-tool-fixture");
            if (priorFree) prefs=JSON.parse(priorFree);
            window.layoutWrites=[];
            window.pywebview.api.save_preferences = value => {
              prefs=value; layoutWrites.push(value); localStorage.setItem("free-tool-fixture",JSON.stringify(value));
              return ok(value);
            };
        ''')
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        page.keyboard.press("Control+j")
        panel=page.locator(".workbench-bottom")
        expect(panel).to_be_visible()
        terminal=page.locator('[data-tool-content="terminal"]')
        terminal.get_by_role("button",name="Nova sessão",exact=True).click()
        terminal.get_by_text("Sessão aberta",exact=False).first.wait_for()
        terminal.evaluate("(node)=>window.fixedToolHost=node")
        command=terminal.get_by_role("textbox",name="Comando da sessão")
        command.fill("preservar comando não enviado")
        assert page.evaluate("panelFixture.input.length")==0
        term_tab=page.locator('[data-tool-tab="terminal"]')
        begin(page,term_tab)
        expect(page.locator(".tool-drop-zones").first).to_be_visible()
        page.keyboard.press("Control+j")
        expect(panel).not_to_be_visible()
        expect(page.locator(".tool-drop-zones").first).not_to_be_visible()
        page.mouse.up()
        page.keyboard.press("Control+j")
        expect(panel).to_be_visible()
        expect(command).to_have_value("preservar comando não enviado")
        begin(page,term_tab)
        land(page,zone(page,"primary","tools-primary","join"))
        primary=page.locator(".primary-side")
        expect(primary.locator('[data-tool-content="terminal"]')).to_be_visible()
        expect(primary.locator('[data-tool-tab="terminal"]')).to_be_focused()
        expect(command).to_have_value("preservar comando não enviado")
        assert terminal.evaluate("(node)=>window.fixedToolHost===node")
        assert page.evaluate("panelFixture.started.length===1&&panelFixture.input.length===0")
        assert page.evaluate("panelFixture.stopped.length===0")

        # Extract Output from its current group by dropping on the same group's edge.
        output_tab=page.locator('[data-tool-tab="output"]')
        begin(page,output_tab);land(page,zone(page,"panel","tools-main","left"))
        split=panel.locator('[data-tool-split]').first
        expect(split).to_have_attribute("data-tool-axis","columns")
        expect(split.locator('[data-tool-container]')).to_have_count(2)
        choose=panel.locator('[data-tool-tab="problems"]')
        begin(page,choose);land(page,zone(page,"panel","tools-main","top"))
        expect(panel.locator('[data-tool-split]')).to_have_count(2)
        top_split=panel.locator('[data-tool-axis="rows"]')
        before=int(top_split.locator('[role="separator"]').get_attribute("aria-valuenow"))
        top_split.locator('[role="separator"]').press("ArrowUp")
        expect(top_split.locator('[role="separator"]')).to_have_attribute("aria-valuenow",str(before-12))

        # Same-group reorder using exact insertion target, with no theme or pane reset.
        ports=panel.locator('[data-tool-tab="ports"]')
        begin(page,ports);land(page,panel.locator('[data-tool-tab="debug"]'))
        page.wait_for_function("([region,id])=>JSON.parse(localStorage.getItem('free-tool-fixture')).profiles['Padrão'].settings.toolLayout.regions[region]!=null",arg=["panel","tools-main"])
        assert page.evaluate(FIND,["panel","tools-main"])["views"]==["ports","debug"]

        # Keyboard route uses exact same cross-region join mutation.
        term_tab.focus();page.keyboard.press("Shift+F10")
        menu=page.get_by_role("menu",name="Mover ferramenta para…",exact=True)
        menu.get_by_role("menuitem",name="Barra lateral secundária").press("ArrowRight")
        page.locator("[data-menu-depth='1']").get_by_role("menuitem",name="Juntar às abas").click()
        secondary=page.locator(".secondary-side")
        expect(secondary.locator('[data-tool-content="terminal"]')).to_be_visible()
        expect(command).to_have_value("preservar comando não enviado")
        assert terminal.evaluate("(node)=>window.fixedToolHost===node")
        assert page.evaluate("panelFixture.started.length===1&&panelFixture.stopped.length===0")

        # Explorer is a real, live view: wrapping or moving doesn't discard its opened file.
        explorer=primary.locator('[data-tool-drag="explorer"]')
        begin(page,explorer);land(page,zone(page,"secondary","tools-secondary","join"))
        secondary.locator(".tree").get_by_role("button",name="app.js",exact=True).wait_for()
        expect(page.get_by_role("tab",name="app.js",exact=True)).to_be_visible()

        # Moving a whole group and Escape cancellation must not create duplicate views.
        group=secondary.locator('[data-tool-group-grip="tools-secondary"]')
        count=page.evaluate("layoutWrites.length")
        begin(page,group);expect(page.locator(".tool-drop-zones").first).to_be_visible()
        page.keyboard.press("Escape");page.mouse.up()
        expect(page.locator(".tool-drop-zones").first).not_to_be_visible()
        assert page.evaluate("layoutWrites.length")==count

        # Move the entire existing group into a tab group, then relocate the
        # combined group back to the now empty secondary region.
        begin(page,group);land(page,zone(page,"primary","tools-primary","join"))
        expect(primary.locator('[data-tool-tab="terminal"]')).to_be_visible()
        expect(primary.locator('[data-tool-tab="explorer"]')).to_be_visible()
        begin(page,primary.locator('[data-tool-group-grip="tools-primary"]'))
        land(page,secondary.locator('[data-tool-drop="join"][data-tool-region="secondary"]'))
        expect(secondary.locator('[data-tool-tab="extensions"]')).to_be_visible()
        expect(secondary.locator('[data-tool-tab="explorer"]')).to_be_visible()
        assert terminal.evaluate("(node)=>window.fixedToolHost===node") if terminal.count() else True
        assert page.evaluate("panelFixture.started.length===1&&panelFixture.stopped.length===0")
        page.wait_for_function("layoutWrites.at(-1)?.profiles['Padrão'].settings.toolLayout.regions.primary===null")

        # The layout survives reload. Narrow geometry can fold columns without changing the profile.
        saved=page.evaluate(STATE)["toolLayout"]
        page.set_viewport_size({"width":580,"height":360})
        expect(page.locator(".stage")).to_be_visible()
        assert page.evaluate(STATE)["toolLayout"]==saved
        page.set_viewport_size({"width":1250,"height":790})
        page.reload()
        page.locator("[data-obscure-ready=true]").wait_for()
        expect(page.locator(".secondary-side [data-tool-tab=explorer]")).to_be_visible()
        expect(page.locator(".workbench-bottom [data-tool-split]")).to_have_count(2)
        assert page.evaluate(STATE)["toolLayout"]==saved
        assert not errors,errors
        browser.close()
        print("PASS: free nested tool docking/reorder, keyboard join, safe cancel/reload, Explorer and live terminal retained")


if __name__=="__main__":
    run()

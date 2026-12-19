"""Check the visible carried item and target without changing the pointer hit map."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from smoke import served
from editor_group_menu import editor_group_action
from tab_reorder import FIXTURE

def run():
    capture=os.environ.get("OBSCURE_DRAG_CUE_SHOTS")
    if capture: Path(capture).mkdir(parents=True,exist_ok=True)

    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1320,"height":850},device_scale_factor=1.25)
        page.set_default_timeout(5500)
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        for name in ["PT.json","PT.config.js"]:
            page.get_by_role("button",name=name,exact=True).click()
        main=page.locator('[data-editor-group="main"]')
        strip=main.locator(".tabs")
        labels=strip.locator(".tab-label")
        config=strip.get_by_role("tab",name="PT.config.js",exact=True)
        json=strip.get_by_role("tab",name="PT.json",exact=True)
        ghost=page.locator('[data-drag-preview="editor"]')
        title=ghost.locator(".obscure-drag-preview-label")
        detail=ghost.locator(".obscure-drag-preview-detail")
        center=lambda box, x=.5, y=.5: (box["x"]+box["width"]*x,box["y"]+box["height"]*y)
        rectangles=lambda:main.locator(".tab, .tabs").evaluate_all(
            "nodes=>nodes.map(n=>{const{ x,y,width,height }=n.getBoundingClientRect();return [x,y,width,height]})")
        expect(labels).to_have_text(["PT.json","PT.config.js"])
        baseline=rectangles()
        if capture:page.screenshot(path=capture+"/editor-before.png")

        start=center(config.bounding_box())
        target=center(json.bounding_box(),.25)
        page.mouse.move(*start);page.mouse.down()
        page.mouse.move(start[0]+2,start[1])
        expect(ghost).to_have_count(0)
        page.mouse.move(*target,steps=9)
        expect(title).to_have_text("PT.config.js")
        expect(detail).to_have_text("Antes de PT.json")
        expect(ghost).to_have_attribute("data-drag-allowed","true")
        expect(ghost).to_have_css("pointer-events","none")
        expect(main.locator('[data-tab-carrying] .tab-label')).to_have_text("PT.config.js")
        expect(main.locator('[data-tab-insert="before"] .tab-label')).to_have_text("PT.json")
        expect(labels).to_have_text(["PT.json","PT.config.js"])
        assert rectangles()==baseline,(baseline,rectangles())
        assert page.evaluate("(point)=>document.elementFromPoint(...point)?.closest('[role=tab]')?.querySelector('.tab-label')?.textContent",target)=="PT.json"
        if capture:page.screenshot(path=capture+"/editor-drag-tab.png")
        # Disallowed target keeps the name visible, but drops the insertion cue.
        status=page.locator(".statusbar")
        page.mouse.move(*center(status.bounding_box()),steps=8)
        expect(ghost).to_have_attribute("data-drag-allowed","false")
        expect(detail).to_have_text("Solte em uma aba ou grupo")
        expect(main.locator("[data-tab-insert]")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(ghost).to_have_count(0)
        page.mouse.up()
        expect(labels).to_have_text(["PT.json","PT.config.js"])
        assert rectangles()==baseline

        page.mouse.move(*start);page.mouse.down();page.mouse.move(*target,steps=8)
        expect(detail).to_have_text("Antes de PT.json")
        page.mouse.up()
        expect(ghost).to_have_count(0)
        expect(labels).to_have_text(["PT.config.js","PT.json"])

        # Move one real tab to the secondary seat, then carry that whole group.
        editor_group_action(page,main,"Dividir à direita")
        side=page.locator('[data-editor-group]:not([data-editor-group="main"])')
        config=strip.get_by_role("tab",name="PT.config.js",exact=True)
        page.mouse.move(*center(config.bounding_box()));page.mouse.down()
        page.mouse.move(*center(side.bounding_box(),.15),steps=12)
        expect(side.locator('[data-editor-dock-cue="center"]')).to_be_visible()
        page.mouse.up()
        expect(side.get_by_role("tab",name="PT.config.js",exact=True)).to_be_visible()

        page.emulate_media(reduced_motion="reduce")
        grip=side.locator("[data-editor-group-grip]")
        source=center(grip.bounding_box())
        dest=center(main.bounding_box())
        panes=page.locator("[data-editor-group]").evaluate_all("nodes=>nodes.map(n=>n.getBoundingClientRect().toJSON())")
        page.mouse.move(*source);page.mouse.down()
        page.mouse.move(*center(main.bounding_box(),.25),steps=12)
        left=main.locator('[data-editor-dock-cue="left"]')
        expect(left).to_be_visible()
        assert abs(left.bounding_box()["width"] - main.bounding_box()["width"]/2)<1
        page.mouse.move(*dest,steps=8)
        expect(title).to_contain_text("Grupo de editores 2")
        expect(title).to_contain_text("PT.config.js")
        expect(detail).to_have_text("Mesclar com Grupo de editores 1")
        region=main.locator('[data-editor-dock-cue="center"]')
        expect(region).to_be_visible()
        expect(region.locator("span")).to_have_css("animation-name","none")
        expect(ghost.locator(".obscure-drag-preview-card")).to_have_css("animation-name","none")
        expect(region).to_have_css("pointer-events","none")
        assert page.locator("[data-editor-group]").evaluate_all("nodes=>nodes.map(n=>n.getBoundingClientRect().toJSON())")==panes
        box=ghost.bounding_box()
        assert 0<=box["x"] and 0<=box["y"] and box["x"]+box["width"]<=1320 and box["y"]+box["height"]<=850,box
        if capture:page.screenshot(path=capture+"/editor-drag-group.png")
        page.mouse.up()
        expect(ghost).to_have_count(0)
        expect(side).to_have_count(0)
        expect(main.get_by_role("tab",name="PT.config.js",exact=True)).to_have_count(1)
        expect(main.get_by_role("tab",name="PT.json",exact=True)).to_have_count(1)
        assert not page.evaluate("()=>window.diskCalls.length") and not errors,errors
        browser.close()
    print("PASS: 125% DPI visible carried tab/group, labeled target, unchanged geometry/hit-test, Escape, reduced motion, no file changes.")

if __name__=="__main__":run()

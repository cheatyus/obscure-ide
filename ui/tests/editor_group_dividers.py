"""Two-axis seam/grip, unchanged focus geometry, 125% DPI and reduced motion."""
import os
from pathlib import Path
from playwright.sync_api import expect,sync_playwright
from smoke import served
from editor_group_menu import editor_group_action
from tab_reorder import FIXTURE
from themes import ratio

def test():
    shots=os.environ.get("OBSCURE_GROUP_DIVIDER_SHOTS")
    if shots:Path(shots).mkdir(exist_ok=True,parents=True)
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1370,"height":850},device_scale_factor=1.25,
                              reduced_motion="reduce")
        page.set_default_timeout(5500)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        tree=page.locator(".workspace-roots")
        tree.get_by_role("button",name="PT.json",exact=True).click()
        tree.get_by_role("button",name="PT.config.js",exact=True).click()
        groups=page.locator("[data-editor-group]")
        main=groups.first
        expect(groups).to_have_count(1)
        expect(main.locator(".editor-group-number")).to_have_count(0)
        expect(page.locator(".editor-grid-sash")).to_have_count(0)
        editor_group_action(page,main,"Dividir à direita")
        secondary=groups.nth(1)
        editor_group_action(page,main,"Mover aba para…","Grupo de editores 2")
        expect(secondary.get_by_role("tab",name="PT.config.js")).to_be_visible()
        editor_group_action(page,secondary,"Dividir abaixo")
        expect(groups).to_have_count(3)
        tree.get_by_role("button",name="Extra-0.js",exact=True).click()
        vertical=page.locator('.editor-grid-sash[aria-orientation="vertical"]')
        horizontal=page.locator('.editor-grid-sash[aria-orientation="horizontal"]')
        expect(vertical).to_have_attribute("aria-description","Arraste ou use ← e → para ajustar os grupos")
        expect(horizontal).to_have_attribute("aria-description","Arraste ou use ↑ e ↓ para ajustar os grupos")
        expect(vertical).to_have_css("cursor","col-resize")
        expect(horizontal).to_have_css("cursor","row-resize")
        assert vertical.bounding_box()["width"]==11 and horizontal.bounding_box()["height"]==11
        for sash,dim in [(vertical,"width"),(horizontal,"height")]:
            assert sash.evaluate("(node,dim)=>getComputedStyle(node,'::before')[dim]",dim)=="2px"
            expect(sash.locator(".editor-grid-sash-grip")).to_be_visible()
        def layout():
            return groups.evaluate_all("nodes=>nodes.map(n=>n.getBoundingClientRect().toJSON())")
        dark=layout()
        def active(group):
            expect(group).to_have_attribute("aria-current","true")
            assert page.locator("[data-editor-group][aria-current=true]").count()==1
            check=group.locator(".editor-group-check")
            expect(check).to_be_visible()
            expect(check).to_have_css("animation-name","none")
            expect(check).to_have_css("transition-property","none")
        main.locator(".cm-content").click()
        active(main)
        assert layout()==dark
        secondary.locator(".cm-content").click()
        active(secondary)
        assert layout()==dark
        expect(main.locator(".editor-group-check")).to_have_count(0)
        if shots:
            page.screenshot(path=shots+"/pane-divider-dark-125.png")

        vb,hb=vertical.bounding_box(),horizontal.bounding_box()
        overlap=(vb["x"]+vb["width"]/2+3,hb["y"]+hb["height"]/2)
        assert page.evaluate("(xy)=>document.elementFromPoint(...xy)?.getAttribute('aria-orientation')",overlap)=="vertical"
        near=(hb["x"]+hb["width"]*.64,hb["y"]+hb["height"]/2+3)
        assert page.evaluate("(xy)=>document.elementFromPoint(...xy)?.getAttribute('aria-orientation')",near)=="horizontal"
        page.mouse.move(*overlap);page.mouse.down()
        expect(vertical).to_have_attribute("data-resizing","true")
        page.mouse.move(overlap[0]+40,overlap[1],steps=9);page.mouse.up()
        expect(vertical).not_to_have_attribute("data-resizing","true")
        page.wait_for_function("(w)=>document.querySelector('[data-editor-group=main]').getBoundingClientRect().width>=w+33",arg=dark[0]["width"])
        height=layout()[1]["height"]
        horizontal.press("ArrowDown")
        page.wait_for_function("(h)=>document.querySelectorAll('[data-editor-group]')[1].getBoundingClientRect().height>=h+10",arg=height)
        expect(horizontal).to_be_focused()
        assert horizontal.locator(".editor-grid-sash-grip").evaluate("el=>getComputedStyle(el).outlineStyle")=="solid"

        def contrast(sash):
            rgb=sash.evaluate("""node=>{
              const c=document.createElement('canvas');c.width=c.height=1;
              const g=c.getContext('2d'),sample=color=>{
                g.clearRect(0,0,1,1);g.fillStyle=color;g.fillRect(0,0,1,1);
                return '#'+Array.from(g.getImageData(0,0,1,1).data).slice(0,3).map(x=>x.toString(16).padStart(2,'0')).join('');
              };
              return [sample(getComputedStyle(node.querySelector('.editor-grid-sash-grip')).backgroundColor),
                sample(getComputedStyle(document.querySelector('.editor-group')).backgroundColor)];
            }""")
            return ratio(*rgb)
        secondary.locator(".cm-content").click()
        assert contrast(horizontal)>3 and contrast(vertical)>3
        page.get_by_role("button",name="Configurações",exact=True).last.click()
        dialog=page.locator("dialog.obs-preferences")
        dialog.get_by_role("button",name="Temas",exact=True).click()
        dialog.get_by_role("button",name="Light Modern",exact=True).click()
        dialog.get_by_role("button",name="Fechar preferências").click()
        expect(page.locator("html")).to_have_attribute("data-theme","light")
        main.locator(".cm-content").click()
        active(main)
        assert contrast(horizontal)>3 and contrast(vertical)>3
        if shots:
            page.screenshot(path=shots+"/pane-divider-light-125.png")
        # Keyboard opens the sole fixed trigger without switching editor groups.
        trigger=page.get_by_role("button",name="Ações do grupo ativo",exact=True)
        before_focus=main.get_attribute("data-editor-group")
        trigger.press("ArrowDown")
        expect(page.locator('[data-menu-kind="editor-group"][data-menu-depth="0"]')).to_be_visible()
        assert page.locator('[data-editor-group][aria-current="true"]').get_attribute("data-editor-group")==before_focus
        page.keyboard.press("Escape")
        # Explicit destinations work without dragging (and retain group identity).
        moved_id=secondary.get_attribute("data-editor-group")
        previous_x=secondary.bounding_box()["x"]
        editor_group_action(page,secondary,"Mover grupo para…","Grupo de editores 1","Dividir à esquerda")
        moved=page.locator(f'[data-editor-group="{moved_id}"]')
        expect(moved.get_by_role("tab",name="PT.config.js")).to_be_visible()
        assert moved.bounding_box()["x"]<previous_x
        assert not errors,errors
        browser.close()
    print("PASS: split tabs retain geometry, neutral divider/grip, non-color active cue, both axes resize, nested intersection and keyboard focus, 125% light/dark reduced motion.")

if __name__=="__main__":test()

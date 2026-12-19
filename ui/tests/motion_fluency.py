"""Compiled UI: cheap visual motion without moving hit targets."""
import os
from playwright.sync_api import expect, sync_playwright
from context_menu import served
from workspace import FIXTURE

DIFF_EPS = .6

def coordinates(locator):
    box=locator.bounding_box()
    assert box, "Expected a visible control"
    return tuple(box[k] for k in ("x","y","width","height"))

def same(before, after):
    assert all(abs(a-b)<=DIFF_EPS for a,b in zip(before,after)),(before,after)

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            args=["--no-sandbox","--disable-dev-shm-usage"],headless=True)
        page=browser.new_page(viewport={"width":1200,"height":720},reduced_motion="no-preference")
        page.set_default_timeout(6500)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        tree=page.locator(".tree")
        alpha=tree.get_by_role("button",name="alpha.txt",exact=True)
        beta=tree.get_by_role("button",name="beta.txt",exact=True)
        alpha.click()
        expect(page.get_by_role("tab",name="alpha.txt",exact=True)).to_be_visible()

        keyframes=page.evaluate("""()=>{
          const found={};
          const inspect=rules=>{
            for(const rule of rules){
              if(rule.type===CSSRule.KEYFRAMES_RULE&&rule.name.startsWith('obscure-')) {
                found[rule.name]=[...new Set([...rule.cssRules].flatMap(frame=>[...frame.style]))].sort();
              } else if(rule.cssRules) inspect(rule.cssRules);
            }
          };
          for(const sheet of document.styleSheets) inspect(sheet.cssRules);
          return found;
        }""")
        assert keyframes["obscure-entry-fade"]==["opacity"],keyframes
        assert keyframes["obscure-detail-entry"]==["opacity","transform"],keyframes

        close=page.get_by_role("button",name="Fechar alpha.txt",exact=True)
        for control in (beta,close,page.locator(".rail .rail-settings")):
            before=coordinates(control)
            control.hover()
            expect(control).to_have_css("transition-property","background-color, color")
            expect(control).to_have_css("transition-delay","0s, 0s")
            same(before,coordinates(control))
        page.mouse.move(640,550)
        expect(beta).to_have_css("transition-duration","0s")

        nav=page.locator("nav.menus")
        top=nav.get_by_role("button",name="Visualizar",exact=True)
        top.click()
        menu=page.locator("[data-menu-kind=top][data-menu-depth='0']")
        layout=menu.get_by_role("menuitem",name="Layout",exact=True)
        ink=layout.locator(".context-menu-icon")
        expect(menu).to_have_css("animation-name","obscure-entry-fade")
        expect(menu).to_have_css("filter","none")
        expect(menu).to_have_css("backdrop-filter","none")
        expect(menu).to_have_css("transform","none")
        expect(ink).to_have_css("animation-name","obscure-detail-entry")
        expect(ink).to_have_css("pointer-events","none")
        boxes=[coordinates(x) for x in (top,menu,layout)]
        layout.hover()
        same(boxes[2],coordinates(layout))
        page.wait_for_timeout(145)
        for node,box in zip((top,menu,layout),boxes,strict=True):same(box,coordinates(node))
        page.keyboard.press("ArrowDown");page.keyboard.press("Home")
        expect(layout).to_be_focused()
        expect(layout).to_have_css("transition-duration","0s")
        menu.get_by_role("menuitem",name="Temas",exact=True).hover()
        child=page.locator("[data-menu-kind=top][data-menu-depth='1']")
        expect(child).to_be_visible()
        expect(child).to_have_css("transform","none")
        expect(child).to_have_css("filter","none")
        expect(child).to_have_css("animation-name","obscure-entry-fade")
        parent_box=coordinates(menu);child_box=coordinates(child)
        assert child_box[0]>=parent_box[0]+parent_box[2]-DIFF_EPS, (parent_box,child_box)
        page.wait_for_timeout(120)
        same(parent_box,coordinates(menu));same(child_box,coordinates(child))
        page.keyboard.press("Escape");page.keyboard.press("Escape")
        expect(menu).not_to_be_visible()

        toggle=page.get_by_role("button",name="Alternar painel inferior",exact=True)
        toggle.click()
        panel=page.get_by_role("region",name="Painel inferior")
        expect(panel).to_be_visible()
        expect(panel).to_have_css("animation-name","none")
        expect(panel.locator(".wb-head")).to_have_css("animation-name","obscure-entry-fade")
        expect(page.locator(".stage")).to_have_css("animation-name","none")
        panel_box=coordinates(panel)
        page.wait_for_timeout(125);same(panel_box,coordinates(panel))
        page.emulate_media(reduced_motion="reduce")
        expect(panel.locator(".wb-head")).to_have_css("animation-name","none")
        top.click()
        expect(menu).to_be_visible()
        expect(menu).to_have_css("animation-name","none")
        expect(ink).to_have_css("animation-name","none")
        def effectively_instant(locator):
            durations=locator.evaluate("(el)=>getComputedStyle(el).transitionDuration.split(',').map(v=>parseFloat(v))")
            assert max(durations)<=0.0001,durations
        layout.hover();effectively_instant(layout)
        page.keyboard.press("Escape")
        beta.hover();effectively_instant(beta)
        assert not errors,errors
        browser.close()
        print("PASS: opacity-only surfaces, decorative-only translate, unchanged hover and flyout hitboxes, immediate keyboard focus, panel header and reduced motion")

if __name__=="__main__":
    run()

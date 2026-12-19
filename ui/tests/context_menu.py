"""Compiled native-surface flyout QA: mouse, keyboard, touch, geometry and theme."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright
from workspace import FIXTURE

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "app"))
from assets import BundledUI, LocalFrontend

@contextmanager
def served():
    dist = Path(os.environ.get("OBSCURE_DIST", PROJECT / "ui" / "dist"))
    engine = LocalFrontend(BundledUI(dist))
    engine.start()
    try: yield engine.url
    finally: engine.stop()

WINDOW_METRICS="""el=>{
 const b=el.getBoundingClientRect(),v=visualViewport,rows=[...el.querySelectorAll('[data-menu-row]')];
 return {x:b.x,y:b.y,w:b.width,h:b.height,right:b.right,bottom:b.bottom,
 left:v?.offsetLeft||0,top:v?.offsetTop||0,vw:v?.width||innerWidth,vh:v?.height||innerHeight,
 intrinsic:el.scrollHeight,client:el.clientHeight,
 heights:rows.map(r=>r.getBoundingClientRect().height),icon:rows[0]?.querySelector('.context-menu-icon svg')?.getBoundingClientRect().width,
 handlers:rows.length,dividers:el.querySelectorAll('[role=separator]').length,
 mountedOutside:el.parentElement===document.body};
}"""

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1200,"height":760}, device_scale_factor=1.25, reduced_motion="reduce")
        page.set_default_timeout(6500)
        errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        file=page.locator(".tree").get_by_role("button",name="alpha.txt",exact=True)
        file.click()
        expect(page.get_by_role("tab",name="alpha.txt",exact=True)).to_be_visible()
        assert page.locator(".tab.selected").evaluate("(e)=>getComputedStyle(e,'::before').content")=="none"

        menus=page.locator("[role=menu][data-context-menu]")
        panel=lambda n: page.locator(f"[role=menu][data-context-menu][data-menu-depth='{n}']")
        root=panel(0)
        child=panel(1)
        top=lambda name: page.locator("nav.menus").get_by_role("button",name=name,exact=True)
        item=lambda name,depth=0: panel(depth).get_by_role("menuitem",name=name,exact=True)
        checked=lambda name,depth=0: panel(depth).get_by_role("menuitemcheckbox",name=name,exact=True)
        focus=lambda: page.evaluate("()=>document.activeElement.getAttribute('aria-label')")

        def geometry(kind, depth=0, scroll=False):
            menu=panel(depth);expect(menu).to_be_visible()
            assert menu.get_attribute("data-menu-kind")==kind
            pin=menu.evaluate(WINDOW_METRICS)
            assert pin["mountedOutside"]
            assert pin["right"]<=pin["left"]+pin["vw"]-4 and pin["bottom"]<=pin["top"]+pin["vh"]-4,pin
            assert pin["x"]>=pin["left"]+4 and pin["y"]>=pin["top"]+4,pin
            assert abs(pin["w"]-min(252,pin["vw"]-12))<1.5 and 0<pin["h"]<=min(348,pin["vh"]-12)+1.5,pin
            assert all(abs(h-26)<1 for h in pin["heights"]),pin
            if pin.get("icon") is not None: assert abs(pin["icon"]-14)<1,pin
            assert (pin["intrinsic"]>pin["client"])==scroll,pin
            return pin

        def context_at(corner,scroll=False):
            file.evaluate("""(el,corner)=>{
             const v=visualViewport, x=v?.offsetLeft||0,y=v?.offsetTop||0;
             el.dispatchEvent(new MouseEvent('contextmenu',{button:2,bubbles:true,cancelable:true,
             clientX:corner==='end'?x+(v?.width||innerWidth)-1:x+1,
             clientY:corner==='end'?y+(v?.height||innerHeight)-1:y+1}));
            }""",corner)
            r=geometry("tree",scroll=scroll)
            assert r["dividers"]>=4 and r["handlers"]>=10,r
            return r

        # A right-edge menu flips the submenu to its left, without moving the parent.
        edge=context_at("end")
        assert item("Recortar").locator("kbd").text_content()=="Ctrl+X"
        assert focus()=="Abrir"
        page.keyboard.press("ArrowDown");assert focus()=="Abrir ao lado"
        page.keyboard.press("End");assert focus()=="Excluir…"
        item("Localização").focus();page.keyboard.press("ArrowRight")
        left=geometry("tree",1)
        assert left["right"]<edge["x"] and child.get_attribute("data-menu-side")=="left",(edge,left)
        assert geometry("tree")==edge
        expect(item("Revelar no Explorador",1)).to_be_focused()
        page.keyboard.press("Escape");expect(child).to_have_count(0)
        assert focus()=="Localização"
        page.keyboard.press("Escape");expect(menus).to_have_count(0);expect(file).to_be_focused()

        # Hover opens adjacent with no action and keeps parent focus and geometry.
        top("Arquivo").click();original=geometry("top")
        expect(item("Novo")).to_be_focused()
        item("Abrir").hover()
        right=geometry("top",1)
        assert right["x"]>original["right"] and child.get_attribute("data-menu-side")=="right",(right,original)
        assert geometry("top")==original
        expect(item("Abrir")).to_have_attribute("aria-expanded","true")
        expect(item("Novo")).to_be_focused()
        expect(page.get_by_role("tab")).to_have_count(1)
        opener=item("Abrir").bounding_box()
        # Skim the next row while crossing diagonally: the branch must survive the gap.
        below=item("Workspace").bounding_box()
        page.mouse.move(opener["x"]+opener["width"]-2,below["y"]+2)
        page.mouse.move(right["x"]+5,right["y"]+20)
        page.wait_for_timeout(350)
        expect(item("Abrir arquivo…",1)).to_be_visible()
        expect(item("Novo")).to_be_focused()
        item("Novo").hover()
        expect(item("Novo arquivo de texto",1)).to_be_visible()
        expect(item("Abrir arquivo…",1)).to_have_count(0)
        expect(menus).to_have_count(2)
        page.keyboard.press("Escape");expect(child).to_have_count(0)
        expect(item("Novo")).to_be_focused()
        page.keyboard.press("ArrowRight")
        expect(item("Novo arquivo de texto",1)).to_have_attribute("role","menuitem")
        assert item("Novo arquivo de texto",1).locator("kbd").text_content()=="Ctrl+N"
        page.keyboard.press("ArrowLeft");expect(item("Novo")).to_be_focused()
        expect(child).to_have_count(0)
        expect(checked("Salvamento automático")).to_have_attribute("aria-checked","false")
        checked("Salvamento automático").click();expect(menus).to_have_count(0)
        top("Arquivo").click()
        expect(checked("Salvamento automático")).to_have_attribute("aria-checked","true")
        assert checked("Salvamento automático").locator("svg.lucide-check").count()==1
        checked("Salvamento automático").click()

        for name in ("Arquivo","Editar","Visualizar","Painel","Extensões"):
            top(name).click()
            expect(root).to_have_attribute("aria-label",name)
            geometry("top")
        top("Extensões").click();expect(menus).to_have_count(0)
        top("Editar").focus();page.keyboard.press("ArrowDown")
        expect(root).to_have_attribute("aria-label","Editar")
        page.keyboard.press("ArrowRight")
        expect(root).to_have_attribute("aria-label","Visualizar")
        page.keyboard.press("Escape");expect(top("Visualizar")).to_be_focused()

        overflow=page.get_by_role("button",name="Painéis do explorador",exact=True)
        overflow.click();geometry("overflow")
        expect(checked("Pastas")).to_have_attribute("aria-checked","true")
        overflow.click();expect(menus).to_have_count(0)

        page.set_viewport_size({"width":308,"height":228})
        page.locator("html").evaluate("(el)=>el.style.setProperty('--obs-ui-scale','1.5')")
        context_at("end",True)
        page.keyboard.press("End")
        assert root.evaluate("(el)=>el.scrollTop>0")
        item("Localização").focus();page.keyboard.press("ArrowRight")
        geometry("tree",1)
        page.keyboard.press("Escape");page.keyboard.press("Escape")
        context_at("start",True)
        page.keyboard.press("Escape")
        page.set_viewport_size({"width":850,"height":550})
        top("Extensões").click();geometry("top");page.keyboard.press("Escape")
        device=page.context.new_cdp_session(page)
        device.send("Emulation.setPageScaleFactor",{"pageScaleFactor":1.45})
        page.wait_for_function("()=>visualViewport.scale>1.4")
        context_at("end");page.keyboard.press("Escape")
        top("Extensões").focus();page.keyboard.press("ArrowDown");geometry("top");page.keyboard.press("Escape")
        device.send("Emulation.setPageScaleFactor",{"pageScaleFactor":1})
        top("Arquivo").click();item("Abrir").click()
        assert item("Abrir arquivo…",1).locator("kbd").text_content()=="Ctrl+O"
        page.keyboard.press("ArrowLeft")
        item("Fechar").click()
        assert item("Fechar editor",1).locator("kbd").text_content()=="Ctrl+W"
        page.keyboard.press("Escape");page.keyboard.press("Escape")

        # Three levels are independently clickable. Escape peels a level at a time.
        def select_theme(group, name):
            top("Visualizar").click()
            item("Temas").hover();geometry("top",1)
            item(group,1).hover();geometry("top",2)
            expect(menus).to_have_count(3)
            expect(item("Temas")).to_be_visible()
            expect(item(group,1)).to_be_visible()
            checked(name,2).click();expect(menus).to_have_count(0)
        select_theme("Claros","Light Modern")
        page.locator('html[data-theme="light"]').wait_for(state="attached")
        select_theme("Alto contraste","Alto contraste escuro")
        page.locator('html[data-contrast="high"]').wait_for(state="attached")
        select_theme("Escuros","Dark+ (padrão)")
        page.locator('html[data-theme="dark"][data-contrast="normal"]').wait_for(state="attached")
        file.focus();page.keyboard.press("Control+c")
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='copy'&&x[1]==='a1')")
        assert not errors,errors

        touch=browser.new_page(viewport={"width":620,"height":500},has_touch=True)
        touch.add_init_script(FIXTURE);touch.goto(url)
        touch.locator(".workbench").wait_for()
        touch.locator("nav.menus").get_by_role("button",name="Arquivo",exact=True).tap()
        touch.locator("[data-menu-depth='0']").get_by_role("menuitem",name="Novo",exact=True).tap()
        touch.locator("[data-menu-depth='1']").get_by_role("menuitem",name="Novo arquivo de texto",exact=True).tap()
        expect(touch.get_by_role("tab",name="Sem título 1",exact=True)).to_be_visible()
        expect(touch.locator("[data-context-menu]")).to_have_count(0)
        print("PASS: adjacent pointer flyouts/left flip, safe travel, no click on hover, parent remains, 3 levels, keyboard/touch, edge+zoom")
        browser.close()

if __name__=="__main__": run()

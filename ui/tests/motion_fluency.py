"""Compiled UI: cheap visual motion without moving hit targets."""
import os
from playwright.sync_api import expect, sync_playwright
from context_menu import served
from workspace import FIXTURE
from bottom_panel import FIXTURE as PANEL_FIXTURE

DIFF_EPS = .6

def coordinates(locator):
    box=locator.bounding_box()
    assert box, "Expected a visible control"
    return tuple(box[k] for k in ("x","y","width","height"))

def same(before, after):
    assert all(abs(a-b)<=DIFF_EPS for a,b in zip(before,after)),(before,after)

def quick_drag(page,separator,dx,dy):
    """Several hardware samples arriving before paint queue just one update;
    releasing in that same frame still commits the exact final position."""
    box=coordinates(separator)
    x,y=round(box[0]+box[2]/2),round(box[1]+box[3]/2)
    start=int(separator.get_attribute("aria-valuenow"))
    page.mouse.move(x,y)
    separator.evaluate("el=>el.addEventListener('pointerdown',e=>el.dataset.testPointer=e.pointerId,{once:true})")
    page.mouse.down()
    pending=separator.evaluate("""(el,[x,y,dx,dy])=>{
      const pointerId=Number(el.dataset.testPointer);
      if(!el.hasPointerCapture(pointerId)) throw Error('missing pointer capture');
      let frames=0; const original=window.requestAnimationFrame;
      window.requestAnimationFrame=cb=>{frames++;return original.call(window,cb)};
      const fire=(type,fraction)=>el.dispatchEvent(new PointerEvent(type,{
        pointerType:'mouse',pointerId,isPrimary:true,bubbles:true,cancelable:true,
        clientX:x+dx*fraction,clientY:y+dy*fraction,buttons:type==='pointerup'?0:1
      }));
      try{
        for(let i=1;i<=20;i++) fire('pointermove',i/21);
        fire('pointerup',1);
      }finally{window.requestAnimationFrame=original}
      return frames;
    }""",[x,y,dx,dy])
    page.mouse.up()
    assert pending==1,("expected one queued size update",pending)
    expect(separator).to_have_attribute("aria-valuenow",str(start+dx-dy))


def session_list_does_not_jump(browser,url):
    """A row partly visible at a scroll edge must stay beneath the pointer."""
    page=browser.new_page(viewport={"width":1100,"height":730},reduced_motion="no-preference")
    page.set_default_timeout(6500)
    page.add_init_script(PANEL_FIXTURE);page.goto(url)
    page.locator("[data-obscure-ready=true]").wait_for()
    page.get_by_role("button",name="Alternar painel inferior",exact=True).click()
    panel=page.get_by_role("region",name="Painel inferior")
    panel.get_by_role("tab",name="Terminal",exact=True).click()
    spawn=panel.get_by_role("button",name="Nova sessão",exact=True)
    for _ in range(12): spawn.click()
    chooser=panel.get_by_role("button",name="Selecionar sessão",exact=True)
    chooser.click()
    popup=page.get_by_role("listbox",name="Selecionar sessão",exact=True)
    options=popup.get_by_role("option")
    expect(options).to_have_count(12)
    # Move a real mouse into the visible fragment, without locator.hover()
    # which would first scroll the whole target into view.
    clipped=popup.evaluate("""el=>{
      const first=el.querySelector('[role=option]');
      const row=first.getBoundingClientRect(), box=el.getBoundingClientRect();
      el.scrollTop+=row.top-box.top+row.height/2;
      const now=first.getBoundingClientRect();
      const x=now.left+12, y=box.top+4;
      if (!first.contains(document.elementFromPoint(x,y))) throw Error('fixture row not under pointer');
      return {x,y,top:el.scrollTop};
    }""")
    assert clipped["top"]>0
    page.mouse.move(clipped["x"],clipped["y"])
    expect(options.first).to_have_attribute("data-active","true")
    assert popup.evaluate("el=>el.scrollTop")==clipped["top"],"hover scrolled the row out from under the mouse"
    page.keyboard.press("End")
    expect(options.last).to_have_attribute("data-active","true")
    assert popup.evaluate("el=>el.scrollTop")>clipped["top"]
    page.keyboard.press("Escape")
    expect(chooser).to_be_focused()
    page.close()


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
            expect(control).to_have_css("transition-property","background-color")
            expect(control).to_have_css("transition-delay","0s")
            same(before,coordinates(control))
        page.mouse.move(640,550)
        expect(beta).to_have_css("transition-duration","0.1s")
        # A normal tab open/hover cannot move text or overlay the workbench.
        page.locator(".command-button").click()
        palette=page.get_by_role("dialog",name="Paleta de comandos")
        expect(palette).to_have_css("animation-name","none")
        expect(palette.locator(".palette-input")).to_have_css("animation-name","obscure-entry-fade")
        page.keyboard.press("Escape")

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
        quick_drag(page,page.get_by_role("separator",name="Largura da barra lateral"),35,0)
        quick_drag(page,panel.get_by_role("separator",name="Altura do painel inferior"),0,-32)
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
        session_list_does_not_jump(browser,url)
        browser.close()
        print("PASS: reversible hover, no whole-palette animation, stable hover and flyout hitboxes, pointer-stable clipped picker row and keyboard reveal, panel header and reduced motion")

if __name__=="__main__":
    run()

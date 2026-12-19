"""Fixed tab geometry, compact glyphs, real close buttons and opacity-only motion."""
from contextlib import contextmanager
from pathlib import Path
import os
import sys

from playwright.sync_api import expect, sync_playwright
from editor_group_menu import editor_group_menu
from workspace import FIXTURE as BASE

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "app"))
from assets import BundledUI, LocalFrontend

FIXTURE = BASE + r"""
const extFiles = [
  row("first","app-config.json"),
  row("long","really-long-javascript-file-with-a-long-file-name-used-for-ellipsis.js"),
  ...Array.from({length:56},(_,i)=>row("item-"+i,"item-"+i+"."+["js","ts","json"][i%3])),
];
entries.a.push(...extFiles);window.openedFiles=extFiles;
for (const file of extFiles) text[file.id]=file.name.endsWith(".json")?'{"fixture":true}':'const fixture = true;\n';
"""
CHECK = """el=>{
 const b=el.getBoundingClientRect(),scroll=el.closest('.tabs');
 const activate=el.querySelector('[role=tab]'), icon=activate.querySelector('.file-icon'),
       label=activate.querySelector('.tab-label'), x=el.querySelector('.tab-x'),
       tx=x.getBoundingClientRect(),tab=activate.getBoundingClientRect();
 return {tabWidth:b.width,tabHeight:b.height,actualX:tx.width,closeH:tx.height,
         overlap:tab.right-tx.left,inside:tx.top>=b.top-1&&tx.bottom<=b.bottom+1,
         closeIcon:x.querySelector('svg').getBoundingClientRect().width,
         icon:icon.getBoundingClientRect().width,labelRight:label.getBoundingClientRect().right,
         closeLeft:tx.left,fullLabel:label.title,clippedLabel:label.scrollWidth>label.clientWidth,
         filter:getComputedStyle(icon.querySelector('text')).filter,
         scrollerWidth:scroll.clientWidth,scrollerContent:scroll.scrollWidth,
         wrapped:getComputedStyle(scroll).flexWrap,
         hoverline:getComputedStyle(el,'::before').content,
         bounds:scroll.getBoundingClientRect().x,x:b.x,r:b.right};
}"""

@contextmanager
def served():
    dist=Path(os.environ.get("OBSCURE_DIST",PROJECT / "ui" / "dist"))
    server=LocalFrontend(BundledUI(dist)); server.start()
    try: yield server.url
    finally: server.stop()


def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":760},reduced_motion="no-preference")
        page.set_default_timeout(7000)
        errors=[];page.on("pageerror",lambda error: errors.append(str(error)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.evaluate("async()=>window.obscureOpenEntries(window.openedFiles)")
        tabs=page.locator(".tabs")
        rows=tabs.locator(".tab")
        expect(rows).to_have_count(58)
        nav=page.get_by_role("navigation",name="Menu principal")
        settings_trigger=page.locator(".rail .rail-settings")
        settings_trigger.click()
        prefs=page.get_by_role("dialog",name="Preferências")
        zoom=prefs.get_by_label("Escala da interface")
        expect(zoom).to_have_value("100")
        prefs.get_by_role("button",name="Fechar preferências").click()

        config=page.locator(".tree").get_by_role("button",name="app-config.json",exact=True)
        tree_icon=config.locator(".file-icon")
        assert tree_icon.bounding_box()["width"]==20
        assert tree_icon.locator(".file-icon-viewport").bounding_box()["width"]==16

        def activate(name):
            page.get_by_role("button",name="Ativar editor "+name,exact=True).click()
            btn=tabs.get_by_role("tab",name=name,exact=True)
            expect(btn).to_have_attribute("aria-selected","true")
            tab=btn.locator("..")
            scroller=tabs.bounding_box(); active=tab.bounding_box()
            assert active["x"]>=scroller["x"]-2 and active["x"]+active["width"]<=scroller["x"]+scroller["width"]+2,(scroller,active)
            return tab

        def measure(tab,control):
            data=tab.evaluate(CHECK)
            assert abs(data["tabWidth"]-148)<.2 and data["wrapped"]=="nowrap",data
            assert abs(data["actualX"]-control)<.6 and abs(data["closeH"]-control)<.6 and data["inside"],data
            assert data["overlap"]<=.5 and data["labelRight"]<data["closeLeft"],data
            assert data["icon"]==16 and data["closeIcon"]==14 and data["hoverline"]=="none",data
            assert data["scrollerContent"]>=148*57 and data["scrollerWidth"]<data["scrollerContent"],data
            assert len(set(rows.evaluate_all("(items)=>items.map(x=>x.getBoundingClientRect().width)")))==1
            return data

        long_name="really-long-javascript-file-with-a-long-file-name-used-for-ellipsis.js"
        long_tab=activate(long_name)
        assert measure(long_tab,26)["clippedLabel"]
        expect(long_tab.get_by_role("tab",name=long_name)).to_have_attribute("title",long_name+" · JavaScript")
        assert tabs.get_by_role("tab",name="app-config.json").locator(".file-icon").get_attribute("data-file-type")=="JSON"
        assert long_tab.locator(".file-icon").get_attribute("data-file-type")=="JavaScript"

        settings_trigger.click()
        zoom.select_option("150")
        prefs.get_by_role("button",name="Fechar preferências").click()
        last=activate("item-55.ts")
        measure(last,30)
        assert tabs.evaluate("(el)=>el.scrollLeft")>0
        group_menu=editor_group_menu(page)
        expect(group_menu.get_by_role("menuitem",name="Nova aba",exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        assert measure(activate(long_name),30)["clippedLabel"]

        first=activate("app-config.json")
        code=page.locator(".stage .editor-split .cm-content").first
        code.click();page.keyboard.press("Control+End");page.keyboard.type(" ")
        expect(rows.first).to_have_class("tab selected tab-dirty")
        expect(first.locator(".tab-dirty-indicator")).to_have_css("opacity","1")
        activate("item-55.ts")
        code.click();page.keyboard.press("Control+End");page.keyboard.type("// dirty")
        order=tabs.locator(".tab-label").all_text_contents()
        assert order[:2]==["app-config.json","item-55.ts"],order
        page.keyboard.type(" again")
        assert tabs.locator(".tab-label").all_text_contents()==order

        dirty=activate("item-55.ts")
        dirty.get_by_role("button",name="Fechar item-55.ts",exact=True).click()
        page.get_by_role("alertdialog",name="Alterações não salvas").get_by_role("button",name="Cancelar").click()
        expect(rows).to_have_count(58)
        clean=activate("item-54.js")
        clean.get_by_role("button",name="Fechar item-54.js",exact=True).click()
        expect(rows).to_have_count(57)

        nav.get_by_role("button",name="Visualizar",exact=True).click()
        menu=page.locator("[data-menu-kind=top]")
        expect(menu).to_be_visible()
        motion=menu.evaluate("""el=>({
          filter:getComputedStyle(el).filter,duration:getComputedStyle(el).animationDuration,
          keys:el.getAnimations().flatMap(a=>a.effect.getKeyframes().flatMap(f=>Object.keys(f)))
        })""")
        assert motion["filter"]=="none" and 0<float(motion["duration"].removesuffix("s"))<=0.1,motion
        assert set(motion["keys"]) <= {"opacity","offset","computedOffset","easing","composite"},motion
        page.keyboard.press("Escape")
        page.get_by_role("button",name="Alternar painel inferior",exact=True).click()
        panel=page.get_by_role("region",name="Painel inferior")
        expect(panel).to_be_visible()
        expect(panel).to_have_css("animation-name","none")
        expect(panel.locator(".wb-head")).to_have_css("animation-name","obscure-entry-fade")
        page.emulate_media(reduced_motion="reduce")
        expect(panel.locator(".wb-head")).to_have_css("animation-name","none")
        nav.get_by_role("button",name="Editar",exact=True).click()
        expect(menu).to_be_visible()
        expect(menu).to_have_css("animation-name","none")
        expect(menu).to_have_css("filter","none")
        assert not errors,errors
        print("PASS: 58 tabs at 100% and 150%, 148px fixed, scrolling/ordering, Seti 16px, close targets 26/30px, dirty confirmation, stable surface opacity and reduced motion")
        browser.close()

if __name__=="__main__":
    run()

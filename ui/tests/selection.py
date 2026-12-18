"""Select actual CodeMirror text and verify focus, inactive, accessibility and theme states."""
import os
import re
from playwright.sync_api import sync_playwright
from smoke import served
from themes import fixture, ratio

def hexc(css):
    return "#" + "".join(f"{int(x):02x}" for x in re.findall(r"\d+",css)[:3])

def test():
    with served() as url, sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
        page=b.new_page(viewport={"width":1400,"height":900},reduced_motion="no-preference")
        page.set_default_timeout(5000)
        page.add_init_script(fixture);page.goto(url)
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="sample.js",exact=True).click()
        editor=page.locator(".cm-content")
        editor.wait_for()
        highlighted=page.locator(".cm-selectionLayer .cm-selectionBackground")
        root=lambda name:page.evaluate("(k)=>getComputedStyle(document.documentElement).getPropertyValue(k).trim()",name)
        actual=lambda node,key:node.evaluate("(el,k)=>getComputedStyle(el).getPropertyValue(k)",key)
        for name in ["Dark Modern","Light Modern","Solarized Light","Abyss","Alto contraste escuro","Alto contraste claro"]:
            page.get_by_role("button",name="Configurações",exact=True).last.click()
            page.get_by_role("button",name="Temas",exact=True).click()
            row=page.get_by_role("button",name=name,exact=True);row.click()
            assert row.get_attribute("aria-pressed")=="true"
            assert hexc(actual(row,"background-color"))==root("--theme-choice-bg")
            contrast=7 if name.startswith("Alto contraste") else 4.5
            assert ratio(hexc(actual(row,"color")),hexc(actual(row,"background-color")))>=contrast-.004
            page.get_by_role("button",name="Fechar preferências").click()
            editor.click()
            page.keyboard.press("Control+a")
            page.wait_for_function("() => getSelection()?.toString().includes('const example')")
            highlighted.first.wait_for()
            background=hexc(actual(highlighted.first,"background-color"))
            assert background==root("--select"),(name,background,root("--select"))
            assert ratio(background,root("--editor"))>=1.40
            for fg in ["--code-text","--syntax-string","--syntax-number","--syntax-keyword","--syntax-comment","--syntax-property"]:
                assert ratio(root(fg),background)>=contrast-.004,(name,fg,background)
            page.get_by_role("button",name="Configurações",exact=True).last.focus()
            page.wait_for_function("() => !document.querySelector('.cm-editor.cm-focused')")
            assert hexc(actual(highlighted.first,"background-color"))==root("--code-select-inactive")
            if os.environ.get("OBSCURE_SELECTION_SHOT"):
                editor.focus()
                page.screenshot(path=os.environ["OBSCURE_SELECTION_SHOT"]+"-"+str(name.split()[0])+".png")
        # Pointer selection still updates the actual editor caret/range.
        editor.focus();page.keyboard.press("Control+Home")
        page.wait_for_function("() => getSelection()?.isCollapsed")
        loc=page.locator(".cm-line").first
        coords=loc.evaluate("""el=>{
          const range=document.createRange();range.selectNodeContents(el);
          const a=range.getBoundingClientRect();return [a.left+1,a.left+Math.min(110,a.width-3),a.top+a.height/2];
        }""")
        page.mouse.move(coords[0],coords[2]);page.mouse.down();page.mouse.move(coords[1],coords[2],steps=7);page.mouse.up()
        page.wait_for_function("() => (getSelection()?.toString().length || 0) > 2")
        page.get_by_role("button",name="Visualizar",exact=True).first.click()
        menu=page.locator(".obscure-context-menu")
        menu.wait_for()
        assert actual(menu,"animation-name")!="none"
        assert 0<float(actual(menu,"animation-duration").removesuffix("s"))<=0.1
        assert actual(menu,"transform")=="none"
        assert actual(menu,"filter")=="none"
        orig=menu.bounding_box();page.wait_for_timeout(160);assert menu.bounding_box()==orig
        page.wait_for_function("() => document.querySelector('.obscure-context-menu')?.contains(document.activeElement)")
        page.keyboard.press("Escape")
        menu.wait_for(state="hidden")
        reduced=b.new_page(viewport={"width":1400,"height":900},reduced_motion="reduce")
        reduced.add_init_script(fixture);reduced.goto(url)
        reduced.get_by_role("button",name="Visualizar",exact=True).first.click()
        no_motion_menu=reduced.locator(".obscure-context-menu")
        no_motion_menu.wait_for()
        assert actual(no_motion_menu,"animation-name")=="none"
        assert actual(no_motion_menu,"transform")=="none"
        assert actual(no_motion_menu,"filter")=="none"
        b.close()
        print("PASS: actual CodeMirror keyboard/pointer selection, focused/unfocused contrast, theme states, stable open animation and reduced-motion.")

if __name__=="__main__":
    test()

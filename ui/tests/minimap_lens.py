"""Compile first. Tests a readable, bounded minimap lens with no saved-user data."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const files=[{id:'js',name:'long.js',kind:'file'},{id:'md',name:'notes.md',kind:'file'}];
const docs={
 js:Array.from({length:9007},(_,i)=>'const example'+(i+1)+' = "Readable map snippet";').join('\n'),
 md:Array.from({length:901},(_,i)=>'## Heading '+(i+1)+'\n> **Reactive text** and [example](https://example.invalid)\n').join('\n')
};
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
 builtin_theme:()=>ok({}),set_dirty:()=>ok(null),list_plugins:()=>ok([]),
 choose_folder:()=>ok({id:'fixture',name:'Minimap lens fixture'}), list_folder:()=>ok({items:files,next_offset:null}),
 read_file:id=>ok({text:docs[id],encoding:'UTF-8',newline:'LF',language:id==='js'?'JavaScript':'Markdown'}),
 workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
 load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
}};
"""

def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1380,"height":850},device_scale_factor=1.5,has_touch=True,locale="pt-BR")
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="long.js",exact=True).click()
        rail=page.get_by_role("scrollbar",name="Minimapa do editor")
        lens=page.get_by_role("region",name="Prévia ampliada do minimapa")
        toggle=page.get_by_role("button",name="Lupa do minimapa",exact=True)
        # Native title bubbles cannot be positioned around the lens content.
        # Keep the instructions for assistive technologies, not on top of code.
        guide = page.locator(".obscure-minimap")
        assert guide.get_attribute("title") is None
        assert "use as setas" in (guide.get_attribute("aria-description") or "")

        expect(rail).to_have_attribute("data-map-lines","9007")
        expect(toggle).to_be_visible()
        expect(lens).to_have_count(0)
        box=rail.bounding_box()
        y=box["y"]+box["height"]*.62
        page.mouse.move(box["x"]+box["width"]/2,y)
        expect(lens).to_be_visible()
        rows=lens.locator(".obscure-minimap-lens-line")
        expect(rows).to_have_count(9)
        number=int(lens.get_attribute("data-current-line"))
        assert 5350<number<5800,number
        expect(lens.locator("[aria-current=true]")).to_contain_text("example"+str(number))
        assert rows.first.locator("code").evaluate("e=>parseFloat(getComputedStyle(e).fontSize)")>=11
        assert page.locator(".cm-scroller").evaluate("e=>e.scrollTop")==0
        toggle.tap()
        expect(toggle).to_have_attribute("aria-pressed","true")
        expect(lens).to_have_attribute("data-current-line",str(number))
        lens.get_by_role("button",name="Próximas linhas da prévia").click()
        expect(lens).to_have_attribute("data-current-line",str(number+9))
        page.keyboard.press("Escape")
        expect(lens).to_have_count(0)
        expect(toggle).to_be_focused()
        rail.press("End")
        expect(rail).to_have_attribute("aria-valuenow","100")
        expect(lens).to_be_visible()
        assert int(lens.get_attribute("data-current-line"))>8950
        rail.press("Home")
        expect(rail).to_have_attribute("aria-valuenow","0")
        rail.press("Escape")
        expect(lens).to_have_count(0)
        band=rail.locator(".obscure-minimap-viewport").bounding_box()
        page.mouse.move(box["x"]+box["width"]/2,band["y"]+band["height"]/2)
        page.mouse.down()
        page.mouse.move(box["x"]+box["width"]/2,y,steps=5)
        page.wait_for_timeout(250)
        expect(lens).to_have_count(0)
        page.mouse.up()
        assert int(rail.get_attribute("data-first-line"))>5000
        page.get_by_role("button",name="notes.md",exact=True).click()
        preview=page.get_by_role("button",name="Prévia Markdown",exact=True)
        if page.locator(".md-preview").is_visible():
            preview.click()
        expect(rail).to_have_attribute("data-map-lines","2703")
        toggle.click()
        expect(lens).to_be_visible()
        assert lens.locator("em, strong, a").count()==0
        markdown=lens.locator("code")
        assert any("Heading " in item for item in markdown.all_inner_texts())
        card=lens.bounding_box()
        assert 0<=card["x"] and card["x"]+card["width"]<=1380 and 0<=card["y"] and card["y"]+card["height"]<=850,card
        if screenshot:=os.environ.get("OBSCURE_LENS_SHOT"):
            page.screenshot(path=screenshot)
        assert not errors,errors
        print("PASS: 150% DPI JS/Markdown readable lens, 9 bounded lines, hover/no scroll, pin by touch, paging, Escape, keyboard viewport and no popups during drag")
        browser.close()

if __name__=="__main__":
    test()

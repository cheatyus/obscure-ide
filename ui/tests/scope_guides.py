"""Browser geometry for the real scope stem in the compiled Vite UI."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE=r"""
const ok=data=>Promise.resolve({ok:true,data});
const rows=[{id:'tall',name:'tall.ts',kind:'file'},{id:'wrap',name:'wrap.js',kind:'file'},
 {id:'text',name:'literal.txt',kind:'file'}];
const docs={
 tall:['function observe() {',...Array.from({length:280},(_,i)=>'let v'+i+' = '+i+';'),'}'].join('\n'),
 wrap:'const items = ['+Array.from({length:148},(_,i)=>String(i)).join(', ')+'];',
 text:'There are fake ({ brackets }) in this target.',
};
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
 builtin_theme:()=>ok({}),set_dirty:()=>ok(null),list_plugins:()=>ok([]),
 choose_folder:()=>ok({id:'scope',name:'Scope test'}),list_folder:()=>ok({items:rows,next_offset:null}),
 read_file:id=>ok({text:docs[id],encoding:'UTF-8',newline:'LF',language:id==='text'?'Texto':'TypeScript'}),
 workspace_settings:()=>ok({wordWrap:'on'}),folder_settings:()=>ok({}),
 load_preferences:()=>ok(prefs),save_preferences:v=>{prefs=v;return ok(v)},
}};
"""


def run():
    with served() as url,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                   args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":930,"height":700},device_scale_factor=1.5)
        page.set_default_timeout(6000)
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        editor=page.locator(".cm-editor")
        code=editor.get_by_role("textbox",name="Editor de código")
        stem=editor.locator(".obs-scope-stem")
        scroll=editor.locator(".cm-scroller")

        def open_file(name):
            page.get_by_role("button",name=name,exact=True).click()
            editor.wait_for()
            code.focus()

        open_file("tall.ts")
        code.press("Control+Home")
        code.press("End")
        expect(editor.locator(".obs-scope-start")).to_have_text("{")
        expect(stem.locator("xpath=self::*[@data-start and not(@data-end)]")).to_be_visible()
        scroll.evaluate("e=>e.scrollTop=(e.scrollHeight-e.clientHeight)*.45")
        expect(stem.locator("xpath=self::*[not(@data-start) and not(@data-end)]")).to_be_visible()
        scroll.evaluate("e=>e.scrollTop=e.scrollHeight")
        expect(stem.locator("xpath=self::*[@data-end and not(@data-start)]")).to_be_visible()
        open_file("wrap.js")
        page.add_style_tag(content=".obscure-editor-layout{zoom:1.25}")
        code.press("Control+End")
        code.press("ArrowLeft")
        expect(editor.locator(".obs-scope-start")).to_have_text("[")
        expect(editor.locator(".obs-scope-end")).to_have_text("]")
        expect(stem.locator("xpath=self::*[@data-start and @data-end]")).to_be_visible()
        points=editor.evaluate("""node=>{
          const a=node.querySelector('.obs-scope-start').getBoundingClientRect();
          const b=node.querySelector('.obs-scope-end').getBoundingClientRect();
          const rail=node.querySelector('.obs-scope-stem').getBoundingClientRect();
          return {a:(a.top+a.bottom)/2,b:(b.top+b.bottom)/2,top:rail.top,bottom:rail.bottom};
        }""")
        assert points["b"]-points["a"]>20 and abs(points["top"]-points["a"])<3 and abs(points["bottom"]-points["b"])<3,points

        open_file("literal.txt")
        code.press("Control+Home")
        for _ in range(15):
            code.press("ArrowRight")
        expect(editor.locator(".obs-scope-delimiter,.obs-scope-unmatched")).to_have_count(0)
        expect(stem).to_be_hidden()
        assert not errors,errors
        print("PASS: rendered scope caps clip while scrolling, follow wrap at 125% zoom, and do not invent plain-text matches")
        browser.close()


if __name__=="__main__":
    run()

"""Minimap and bracket/indent navigation through the compiled editor."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const row={id:'code',name:'navigation.js',kind:'file'};
const header=[
  'function roots() {',
  '  const sample = [',
  '    { value: [1, 2] },',
  '  ];',
  '  return sample;',
  '}',
  '',
];
const lines=[...header,...Array.from({length:9000},(_,i)=>'const n'+i+' = ('+i+' + 1);')];
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
  builtin_theme:()=>ok({}), set_dirty:()=>ok(null), list_plugins:()=>ok([]),
  choose_folder:()=>ok({id:'root',name:'Obscure navigation fixture'}),
  list_folder:()=>ok({items:[row],next_offset:null}),
  read_file:()=>ok({text:lines.join('\n'),encoding:'UTF-8',newline:'LF',language:'JavaScript'}),
  workspace_settings:()=>ok({tabSize:2}),folder_settings:()=>ok({}),
  load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
}};
"""

def test():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width":1180,"height":730},device_scale_factor=1.25)
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="navigation.js",exact=True).click()
        editor=page.locator(".cm-editor")
        code=editor.get_by_role("textbox",name="Editor de código")
        view=editor.locator(".cm-scroller")
        minimap=page.get_by_role("scrollbar",name="Minimapa do editor")
        viewport=minimap.locator(".obscure-minimap-viewport")
        expect(minimap).to_be_visible()
        expect(viewport).to_be_visible()
        expect(minimap).to_have_attribute("aria-disabled","false")
        assert editor.locator(".cm-lineNumbers").bounding_box()["width"]>=51
        expect(editor.locator(".obs-indent-guides").first).to_be_attached()
        code.focus()
        code.press("Control+Home")
        code.press("End")
        expect(editor.locator(".cm-matchingBracket")).to_have_count(2)
        assert editor.locator(".cm-matchingBracket").all_inner_texts()==["{","}"]
        pairs=editor.locator(".cm-matchingBracket").evaluate_all(
            "nodes=>nodes.map(n=>n.closest('.obs-bracket-pair')?.className||n.querySelector('.obs-bracket-pair')?.className||'')")
        assert pairs[0] and pairs[1] and next(x for x in pairs[0].split() if x.startswith("obs-bracket-") and x!="obs-bracket-pair") in pairs[1],pairs
        code.press("ArrowDown")
        code.press("ArrowDown")
        expect(editor.locator(".obs-active-indent").first).to_be_attached()
        page.wait_for_function("""()=> {
          const c=document.querySelector('.obscure-minimap canvas');
          return c && c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((x,i)=>i%4===3 && x>0);
        }""")
        painted=minimap.locator("canvas").evaluate("c=>c.toDataURL()")
        minimap.press("End")
        expect(minimap).to_have_attribute("aria-valuenow","100")
        assert view.evaluate("e=>e.scrollTop/e.scrollHeight")>.95
        minimap.press("Home")
        expect(minimap).to_have_attribute("aria-valuenow","0")
        minimap.press("PageDown")
        assert view.evaluate("e=>e.scrollTop")>0
        minimap.press("Home")
        thumb=viewport.bounding_box()
        rail=minimap.bounding_box()
        x=rail["x"]+rail["width"]/2
        page.mouse.move(x,thumb["y"]+thumb["height"]/2)
        page.mouse.down()
        page.mouse.move(x,rail["y"]+rail["height"]*.70,steps=7)
        page.mouse.up()
        page.wait_for_function("""()=>Number(document.querySelector('.obscure-minimap').getAttribute('aria-valuenow'))>=55""")
        assert view.evaluate("e=>e.scrollTop/e.scrollHeight")>.55
        assert minimap.locator("canvas").evaluate("c=>c.toDataURL()")==painted
        if shot:=os.environ.get("OBSCURE_MINIMAP_SHOT"):
            minimap.press("Home")
            page.screenshot(path=shot)
        page.add_style_tag(content=".stage{flex:0 0 305px;max-width:305px}")
        expect(minimap).to_be_hidden()
        assert not errors,errors
        print("PASS: 9,007-line editor; gutter and matched pair/indent scopes, sampled canvas, draggable viewport, keyboard and narrow layout")
        browser.close()

if __name__=="__main__":
    test()

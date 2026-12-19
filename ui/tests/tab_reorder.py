"""Same-strip WebView2-style pointer reorder on compiled UI; no real file writes."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const files=[
 {id:'json',name:'PT.json',kind:'file'},
 {id:'js',name:'PT.config.js',kind:'file'},
 ...Array.from({length:14},(_,i)=>({id:'extra'+i,name:'Extra-'+i+'.js',kind:'file'}))
];
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.openExtra=()=>window.obscureOpenEntries(files.slice(2));
window.diskCalls=[];
window.pywebview={api:{
 builtin_theme:()=>ok({}),set_dirty:()=>ok(null),list_plugins:()=>ok([]),
 choose_folder:()=>ok({id:'root',name:'Tab order fixture'}),
 list_folder:()=>ok({items:files,next_offset:null}),
 read_file:id=>ok({text:id==='json'?'{"original":1}':'const original = 1;',encoding:'UTF-8',newline:'LF',language:id==='json'?'JSON':'JavaScript'}),
 workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
 load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
 save_file:(...args)=>{window.diskCalls.push(['save_file',...args]);return ok(null)},
 create_entry:(...args)=>{window.diskCalls.push(['create_entry',...args]);return ok(null)},
 move_entries:(...args)=>{window.diskCalls.push(['move_entries',...args]);return ok(null)},
 rename_entry:(...args)=>{window.diskCalls.push(['rename_entry',...args]);return ok(null)},
 trash_entry:(...args)=>{window.diskCalls.push(['trash_entry',...args]);return ok(null)},
}};
"""

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":770},device_scale_factor=1.25,locale="pt-BR")
        page.set_default_timeout(5000)
        all_errors=[]
        page.on("pageerror",lambda error:all_errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="PT.json",exact=True).click()
        page.get_by_role("button",name="PT.config.js",exact=True).click()
        group=page.locator("[data-editor-group]")
        expect(group).to_have_count(1)
        strip=group.get_by_role("tablist")
        tabs=strip.get_by_role("tab")

        def drag_before(source,target, check_marker=True):
            a=strip.get_by_role("tab",name=source,exact=True).bounding_box()
            b=strip.get_by_role("tab",name=target,exact=True).bounding_box()
            assert a and b,(a,b)
            page.mouse.move(a["x"]+a["width"]/2,a["y"]+a["height"]/2)
            page.mouse.down()
            page.mouse.move(b["x"]+b["width"]*.24,b["y"]+b["height"]/2,steps=8)
            if check_marker:
                expect(strip.locator("[data-tab-insert='before']").get_by_role("tab",name=target,exact=True)).to_be_visible()
            page.mouse.up()
            expect(strip.locator("[data-tab-insert]")).to_have_count(0)
            expect(group).to_have_count(1)

        expect(strip.locator(".tab-label")).to_have_text(["PT.json","PT.config.js"])
        drag_before("PT.config.js","PT.json")
        expect(strip.locator(".tab-label")).to_have_text(["PT.config.js","PT.json"])
        config=strip.get_by_role("tab",name="PT.config.js",exact=True)
        config.press("Alt+Shift+ArrowRight")
        expect(strip.locator(".tab-label")).to_have_text(["PT.json","PT.config.js"])
        config.press("Alt+Shift+ArrowLeft")
        expect(strip.locator(".tab-label")).to_have_text(["PT.config.js","PT.json"])
        strip.get_by_role("tab",name="PT.json",exact=True).click()
        editor=page.locator(".cm-content")
        editor.press("Control+End")
        editor.press("End")
        page.keyboard.type(" edited")
        expect(editor).to_contain_text("edited")
        expect(strip.locator(".tab-label")).to_have_text(["PT.json","PT.config.js"])
        drag_before("PT.config.js","PT.json")
        expect(strip.locator(".tab-label")).to_have_text(["PT.config.js","PT.json"])
        dirty=strip.locator(".tab-dirty").get_by_role("tab",name="PT.json",exact=True)
        expect(dirty).to_be_visible()
        dirty.click()
        expect(editor).to_contain_text("edited")
        editor.press("Control+z")
        expect(editor).to_have_text('{"original":1}')
        assert not page.evaluate("window.diskCalls.length")
        page.evaluate("window.openExtra()")
        expect(tabs).to_have_count(16)
        page.set_viewport_size({"width":890,"height":650})
        assert strip.evaluate("strip=>strip.scrollWidth>strip.clientWidth")
        strip.evaluate("""strip=>{
          const first=[...strip.querySelectorAll('[role=tab]')].find(b=>b.querySelector('.tab-label')?.textContent==='Extra-11.js');
          const item=first.closest('.tab'), rect=strip.getBoundingClientRect();
          strip.scrollLeft+=item.getBoundingClientRect().left-rect.left-22;
        }""")
        drag_before("Extra-12.js","Extra-11.js")
        result=strip.locator(".tab-label").all_inner_texts()
        assert result.index("Extra-12.js")+1==result.index("Extra-11.js"),result
        assert not page.evaluate("window.diskCalls.length") and not all_errors,all_errors
        print("PASS: same-strip pointer and keyboard order, insertion marker, manual order crosses dirty state, native undo and an overflowing tab strip; no disk calls.")
        browser.close()

if __name__=="__main__":
    run()

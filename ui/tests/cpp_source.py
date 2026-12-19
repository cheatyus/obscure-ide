"""Open real C/C++ editor views from Explorer; fenced C++ is also tokenized."""
import json
import os
from playwright.sync_api import expect, sync_playwright
from markdown_source import CHECK
from smoke import served


SOURCE = """#include <iostream>
// café and comment
constexpr int value = 42;
const char letter = 'x';
const auto raw = R"tag(café texto)tag";
int answer() { return value; }
"""
NAMES = ("code.CPP", "code.cc", "code.cxx", "base.c", "header.h", "header.hpp",
         "header.HXX", "header.hh", "header.inl", "header.ipp", "header.tpp", "m.ixx", "m.cppm", "notes.md")
FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const files=NAMES.map(name=>({id:name,name,kind:'file'}));
const prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
function documentData(id) {
  const markdown=id.endsWith('.md');
  return {id,name:id,kind:'file',mode:'text',text:markdown?'## CPP\n\n```c++\n'+SOURCE+'```\n':SOURCE,
    encoding:'UTF-8',newline:'LF',language:markdown?'Markdown':(id.endsWith('.c')?'C':'C++')};
}
window.pywebview={api:{
  builtin_theme:()=>ok({}),load_preferences:()=>ok(prefs),save_preferences:value=>ok(value),
  list_plugins:()=>ok([]),set_dirty:()=>ok(null),choose_folder:()=>ok({id:'root',name:'C++ fixture'}),
  list_folder:()=>ok({items:files,next_offset:null}),workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
  read_file:id=>ok(documentData(id)),
  save_file:(id,text)=>{window.lastCppSaved=text;return ok({id,name:id,kind:'file'});}
}};
"""

def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1250,"height":850})
        page.set_default_timeout(6000)
        errors=[]
        page.on("pageerror", lambda error:errors.append(str(error)))
        page.add_init_script(f"const SOURCE={json.dumps(SOURCE)};const NAMES={json.dumps(NAMES)};"+FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        editor=page.locator(".cm-content")
        lines=SOURCE.splitlines()
        expected=[
            (lines[0],"#include","color","property"), (lines[0],"<iostream>","color","string"),
            (lines[1],"café","color","comment"), (lines[2],"constexpr","color","keyword"),
            (lines[2],"int","color","type"), (lines[2],"42","color","number"),
            (lines[3],"'x'","color","string"), (lines[4],"texto","color","string"),
            (lines[5],"return","color","keyword"),
        ]
        for name in NAMES:
            page.locator(".tree").get_by_role("button",name=name,exact=True).click()
            expect(page.get_by_role("tab",name=name,exact=True)).to_have_attribute("aria-selected","true")
            expect(editor.locator(".cm-line").filter(has_text="constexpr")).to_be_visible()
            expect(editor.get_by_text("#include",exact=True)).to_be_visible()
            mismatch=editor.evaluate(CHECK,[expected])
            assert not mismatch,(name,mismatch)
            if name!="notes.md":
                assert not page.locator(".md-preview").is_visible()
                assert editor.locator(".cm-line").all_text_contents()==lines+[""]
            else:
                expect(page.locator(".md-preview h2")).to_have_text("CPP")
        page.get_by_role("tab",name="code.CPP",exact=True).click()
        editor.focus()
        page.keyboard.press("Control+End")
        page.keyboard.type("// edited later")
        page.keyboard.press("Control+s")
        page.wait_for_function("expected=>window.lastCppSaved===expected",arg=SOURCE+"// edited later")
        assert not errors,errors
        print("PASS: editable C/C++ source, includes/comments, C-family extensions, C++ Markdown fences and exact save")
        browser.close()

if __name__=="__main__":
    test()

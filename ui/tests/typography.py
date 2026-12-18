"""Local font + file glyph smoke over the compiled frontend with synthetic files."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from smoke import served

NAMES = [
    ".env", ".gitignore", "README.md", "App.tsx", "api.ts", "api.test.ts",
    "index.js", "settings.json", "tsconfig.json", "launcher.cmd", "build.ps1",
    "Program.cs", "main.c", "Vector.cpp", "worker.py", "engine.rs",
    "Main.java", "schema.sql", "preview.png", "notes.unknown",
]
SOURCE = """import type { Project } from "./types";

interface WorkbenchProps {
  project: Project;
  loaded: boolean;
}

export function Workbench({ project, loaded }: WorkbenchProps) {
  const keys = ["O0", "l1I", "ABC", "01234"];
  return (
    <main data-ready={loaded}>
      <h1>{project.name}</h1>
      <p>Obscure Project — código limpo e legível.</p>
      <code>{keys.join(" · ")}</code>
    </main>
  );
}
"""
NODES = [
    {"id":"firebase","name":".firebase","kind":"dir"},
    *({"id":str(i),"name":name,"kind":"file"} for i,name in enumerate(NAMES)),
]
FIXTURE=f"const rows={json.dumps(NODES)}; const code={json.dumps(SOURCE)};" + """
const ok=data=>Promise.resolve({ok:true,data});
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
choose_folder:()=>ok({id:'ws',name:'Obscure UI Demo'}),list_folder:()=>ok({items:rows,next_offset:null}),
read_file:()=>ok({text:code,language:'TypeScript React',encoding:'UTF-8',newline:'LF'})}};
"""

def run():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
        page=browser.new_page(viewport={'width':1240,'height':800},device_scale_factor=1)
        errors=[]; requests=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda req:requests.append(req.url))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator('body[data-obscure-ready=true]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.get_by_role('button',name='App.tsx',exact=True).click()
        page.get_by_role('tab',name='App.tsx',exact=True).wait_for()
        page.locator('.cm-content').wait_for()
        loaded=page.evaluate("""async() => {
           await document.fonts.ready;
           return [...document.fonts].filter(x=>x.status==='loaded').map(x=>x.family.toLowerCase());
        }""")
        for font in ('inter','jetbrains','seti'):
            assert any(font in f for f in loaded),(font,loaded)
        assert 'Inter' in page.locator('.tree').evaluate('(el)=>getComputedStyle(el).fontFamily')
        assert 'JetBrains' in page.locator('.cm-scroller').evaluate('(el)=>getComputedStyle(el).fontFamily')
        assert 'Obscure Seti' in page.locator('.tree .seti-glyph').first.evaluate('(el)=>getComputedStyle(el).fontFamily')
        assert float(page.locator('.tree-item').first.evaluate('(el)=>getComputedStyle(el).fontSize').rstrip('px'))>=13
        assert all(r.startswith(url) for r in requests), requests
        assert len({r for r in requests if '.woff' in r})==3, requests
        def icon(name):
            return page.get_by_role('button',name=name,exact=True).locator('.seti-glyph').inner_text()
        shapes=[icon(name) for name in ['.env','.gitignore','README.md','App.tsx','api.ts','index.js','settings.json','Program.cs','worker.py','engine.rs','Main.java','schema.sql','preview.png','notes.unknown']]
        assert len(set(shapes))==len(shapes), shapes
        def icon_color(name):
            return page.get_by_role('button',name=name,exact=True).locator('.seti-glyph').evaluate('(el)=>getComputedStyle(el).color')
        assert (icon('api.test.ts'),icon_color('api.test.ts'))!=(icon('api.ts'),icon_color('api.ts')), "Compound suffix variant not distinct" 
        assert icon('tsconfig.json')!=icon('settings.json'), "Filename precedence lost"
        assert page.get_by_role('tab',name='App.tsx',exact=True).locator('.seti-glyph').inner_text()==icon('App.tsx')
        assert not errors,errors
        screenshot=os.environ.get('OBSCURE_SHOT')
        if screenshot:
            page.screenshot(path=str(Path(screenshot)))
        print(f"PASS: Inter, JetBrains and Seti faces loaded same-origin; {len(shapes)} unique glyphs, filename/compound priority, tab parity, 13px explorer")
        browser.close()
if __name__=='__main__':run()

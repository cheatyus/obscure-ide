"""Local font + file glyph smoke over the compiled frontend with synthetic files."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from smoke import served
from PIL import Image
from io import BytesIO

NAMES = [
    ".env", ".gitignore", "README.md", "App.tsx", "api.ts", "api.test.ts",
    "index.js", "settings.json", "tsconfig.json", "launcher.cmd", "build.ps1",
    "Program.cs", "main.c", "Vector.cpp", "worker.py", "engine.rs",
    "Main.java", "schema.sql", "preview.png", "notes.unknown",
    "module." + "long-filename-" * 12 + "js",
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
    {"id":"public","name":"public","kind":"dir"},
    {"id":"link","name":"symlink","kind":"link"},
    *({"id":str(i),"name":name,"kind":"file"} for i,name in enumerate(NAMES)),
]
FIXTURE=f"const rows={json.dumps(NODES)}; const code={json.dumps(SOURCE)};" + """
const ok=data=>Promise.resolve({ok:true,data});
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
load_preferences:()=>ok({revision:0}),choose_folder:()=>ok({id:'ws',name:'Obscure UI Demo'}),list_folder:()=>ok({items:rows,next_offset:null}),
read_file:()=>ok({text:code,language:'TypeScript React',encoding:'UTF-8',newline:'LF'})}};
"""

def run():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
        page=browser.new_page(viewport={'width':1240,'height':1020},device_scale_factor=1)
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
        assert float(page.locator('.tree-item').first.evaluate('(el)=>getComputedStyle(el).fontSize').rstrip('px'))==11.5
        assert all(r.startswith(url) for r in requests), requests
        assert len({r for r in requests if '.woff' in r})==3, requests
        def icon(name):
            return page.get_by_role('button',name=name,exact=True).locator('.seti-glyph').text_content()
        shapes=[icon(name) for name in ['.env','.gitignore','README.md','App.tsx','api.ts','index.js','settings.json','Program.cs','worker.py','engine.rs','Main.java','schema.sql','preview.png','notes.unknown']]
        assert len(set(shapes))==len(shapes), shapes
        def icon_color(name):
            return page.get_by_role('button',name=name,exact=True).locator('.seti-glyph').evaluate('(el)=>getComputedStyle(el).color')
        assert (icon('api.test.ts'),icon_color('api.test.ts'))!=(icon('api.ts'),icon_color('api.ts')), "Compound suffix variant not distinct" 
        assert icon('tsconfig.json')!=icon('settings.json'), "Filename precedence lost"
        assert page.get_by_role('tab',name='App.tsx',exact=True).locator('.seti-glyph').text_content()==icon('App.tsx')
        page.get_by_role('button',name=NAMES[-1],exact=True).click()
        assert NAMES[-1] in page.get_by_role('tab',name=NAMES[-1],exact=True).get_attribute('title')
        screenshot=os.environ.get('OBSCURE_SHOT')
        for scale in [100,150]:
            page.evaluate("(scale) => document.documentElement.style.setProperty('zoom',String(scale/100))", scale)
            page.wait_for_timeout(150)
            ratio = scale / 100
            boxes = page.evaluate("""() => [...document.querySelectorAll('.tree button.tree-item,.tab > button[role=tab]')]
              .filter(el=>el.querySelector(':scope > .file-icon'))
              .map(el => {
                const icon=el.querySelector(':scope > .file-icon'), text=el.querySelector(':scope > span:not(.file-icon)');
                const glyph=icon.querySelector('text'), mark=icon.querySelector('.file-icon-viewport')?.getBoundingClientRect();
                const a=icon.getBoundingClientRect(), b=text.getBoundingClientRect();
                const g=glyph?.getBBox();const parent=el.getBoundingClientRect();
                return {title:el.title, name:text.textContent, width:a.width,height:a.height,mark:mark?.width??null,gap:b.left-a.right,
                  font:parseFloat(getComputedStyle(el).fontSize),
                  center:Math.abs(a.top+a.height/2-b.top-b.height/2),
                  slot:a.left-parent.left, x:a.left,y:a.top,glyph:!!g, tab:el.role==='tab'};
              })""")
            assert len(boxes)>=len(NODES)+2,boxes
            assert len(set(round(row['slot'],2) for row in boxes if not row['tab']))==1,boxes
            shot = page.screenshot()
            image=Image.open(BytesIO(shot)).convert('RGB')
            pixels=[]
            for row in boxes:
                slot=16 if row['tab'] else 20
                gap=6 if row['tab'] else 8
                assert abs(row['width']-slot*ratio)<.2 and abs(row['height']-slot*ratio)<.2,row
                if row['mark'] is not None:
                    assert abs(row['mark']-16*ratio)<.2,row
                assert abs(row['gap']-gap*ratio)<.2 and abs(row['font']-(12 if row['tab'] else 11.5))<.11 and row['center']<.6,row
                assert row['name'] in row['title'],row
                # Verify rasterized Seti ink stays inside the square. The root's
                # explorer scrollport may clip the later sample rows at 150%.
                if not row['glyph'] or row['y']+row['height']>=image.height-30:
                    continue
                x,y=int(row['x']),int(row['y'])
                w,h=round(row['width']),round(row['height'])
                crop=image.crop((x,y,x+w,y+h))
                bg=crop.getpixel((0,0))
                hit=[[i,j] for i in range(w) for j in range(h)
                     if sum(abs(a-b) for a,b in zip(crop.getpixel((i,j)),bg))>95]
                if len(hit)<2: continue
                left=min(i for i,j in hit);right=max(i for i,j in hit)
                top=min(j for i,j in hit);bottom=max(j for i,j in hit)
                assert left>0 and top>0 and right<w-1 and bottom<h-1,(scale,row,(left,top,right,bottom))
                longest=max(right-left+1,bottom-top+1)
                assert longest <= 14*ratio+1,(scale,row,longest)
                assert abs((left+right+1)/2-w/2) <= 1.5*ratio and abs((top+bottom+1)/2-h/2) <= 1.5*ratio, (scale,row,(left,top,right,bottom))
                pixels.append(longest)
            assert len(pixels)>=14, (scale, pixels)
            assert page.locator('.tab.selected').first.evaluate("(e)=>getComputedStyle(e,'::before').content")=='none'
            if screenshot:
                path=Path(screenshot)
                path.with_stem(path.stem+'-'+str(scale)).write_bytes(shot)
        assert not errors,errors
        print(f"PASS: {len(shapes)} distinct Seti glyphs, 16px visible icons, stable Explorer and tab alignment, centered unclipped ink at 100/150%, same-origin fonts, full-name tooltip.")
        browser.close()
if __name__=='__main__':run()

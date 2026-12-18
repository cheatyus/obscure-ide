"""Optional Playwright integration test. Isolated fixture bridge; never bundled by Vite."""
import os
from contextlib import contextmanager
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright

@contextmanager
def served():
    root = Path(__file__).resolve().parents[1] / 'dist'
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(root)))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try: yield f'http://127.0.0.1:{server.server_address[1]}/'
    finally: server.shutdown();server.server_close()

fixture = """
const entries = [{id:'a',name:'README.md',kind:'file'},{id:'b',name:'settings.json',kind:'file'}];
const data={a:'# Obscure\\nA development fixture.\\n\\n| Key | Value |\\n| --- | --- |\\n| mode | local |\\n\\n- [x] Example\\n\\n![fictícia](https://example.invalid/x.png)\\n\\n<script>alert(1)</script>\\n',b:'{ "debug": true }'};
const ok=data=>Promise.resolve({ok:true,data});
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:x=>{window.dirty=x;return ok(null)},
choose_folder:()=>ok({id:'ws',name:'Sample Project'}),list_folder:()=>ok({items:entries,next_offset:null}),
choose_files:()=>ok([entries[0]]),read_file:id=>ok({text:data[id],language:id==='a'?'Markdown':'JSON',encoding:'UTF-8',newline:'LF'}),
save_file:(id,text)=>{data[id]=text;window.saved=text;return ok({id,name:entries.find(x=>x.id===id).name})},
save_as:(name,text)=>ok({id:'new',name})}};
"""
def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
        page=browser.new_page(viewport={'width':1180,'height':760})
        errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.add_init_script(fixture);page.goto(url)
        page.locator('body[data-obscure-ready="true"]').wait_for()
        page.get_by_role('heading',name='Espaço de trabalho.').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.get_by_role('button',name='README.md',exact=True).click()
        page.get_by_role('tab',name='README.md').wait_for()
        page.get_by_role('heading',name='Obscure',exact=True).wait_for()
        assert page.locator('.md-preview table').get_by_text('local').is_visible()
        assert page.locator('.md-preview input[type=checkbox]').is_checked()
        assert page.locator('.md-preview img, .md-preview script').count()==0
        splitter=page.get_by_role('separator',name='Largura da prévia Markdown')
        start=int(splitter.get_attribute('aria-valuenow'))
        splitter.focus()
        page.keyboard.press('ArrowLeft')
        assert int(splitter.get_attribute('aria-valuenow'))>start
        box=splitter.bounding_box()
        page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
        page.mouse.down();page.mouse.move(box['x']+135,box['y']+box['height']/2,steps=5);page.mouse.up()
        assert int(splitter.get_attribute('aria-valuenow'))<start
        page.get_by_role('button',name='Prévia Markdown',exact=True).click()
        page.get_by_role('heading',name='Obscure',exact=True).wait_for(state='hidden')
        page.get_by_role('button',name='settings.json',exact=True).click()
        page.get_by_role('tab',name='settings.json').wait_for()
        page.get_by_role('tab',name='README.md').click()
        assert page.get_by_role('heading',name='Obscure',exact=True).count()==0, "Preview reopened after manual close"
        page.get_by_role('button',name='Prévia Markdown',exact=True).click()
        page.get_by_role('heading',name='Obscure',exact=True).wait_for()
        page.locator('.cm-content').click();page.keyboard.press('Control+End');page.keyboard.type('edited')
        page.wait_for_function('window.dirty === true')
        page.get_by_role('button',name='Fechar README.md',exact=True).click()
        page.get_by_role('alertdialog').wait_for()
        page.get_by_role('button',name='Cancelar',exact=True).click()
        page.keyboard.press('Control+s')
        page.wait_for_function("window.saved?.includes('edited') && window.dirty===false")
        page.get_by_role('button',name='settings.json',exact=True).click()
        page.get_by_role('tab',name='settings.json').wait_for()
        page.keyboard.press('Control+f')
        page.locator('.cm-search').wait_for()
        page.keyboard.press('Escape')
        for file in ['settings.json','README.md']:
            page.get_by_role('button',name='Fechar '+file,exact=True).click()
        page.locator('[data-testid=welcome]').wait_for()
        page.get_by_role('button',name='Novo arquivo',exact=True).first.click()
        page.get_by_role('tab',name='Sem título 1').wait_for()
        assert not errors, errors
        print('PASS: welcome, bridge, explorer one click, tabs, editor, Markdown, dirty confirmation, save, search, close, new')
        browser.close()
if __name__=='__main__':test()

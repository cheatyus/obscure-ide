"""The same palette powers welcome, title, status, fields, explorer and binary views."""
import os
from playwright.sync_api import sync_playwright
from smoke import served
from themes import fixture,ratio
from selection import hexc

FIXTURE = fixture.replace("kind:'file'}];","kind:'file'},{id:'binary',name:'fixture.bin',kind:'file'}];").replace(
    "read_file:()=>ok(",'''read_hex:()=>ok({hex:'001122aabbcc',size:6,offset:0,next_offset:null}),
  read_file:(id)=>id==='binary'?Promise.resolve({ok:false,error:'Binário'}):ok(''')
def test():
    with served() as url,sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
        for name,expected_bg,expected_accent in [('Dark Modern','#1f1f1f','#4daafc'),('Dracula','#282a36','#bd93f9'),('Light Modern','#ffffff','#005fb8')]:
            page=b.new_page(viewport={'width':1260,'height':860},reduced_motion='reduce')
            page.add_init_script(FIXTURE);page.goto(url)
            theme_picker=page.get_by_role('button',name='Configurações',exact=True).last
            theme_picker.click()
            page.get_by_role('button',name='Temas',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
            page.get_by_role('button',name='Fechar preferências').click()
            def token(var):
                return page.evaluate('(n)=>getComputedStyle(document.documentElement).getPropertyValue(n).trim()',var).lower()
            def actual(sel,key):
                return hexc(page.locator(sel).first.evaluate('(el,k)=>getComputedStyle(el).getPropertyValue(k)',key))
            assert token('--editor')==expected_bg and token('--accent')==expected_accent,name
            for sel,p,role in [('.topbar','background-color','--top-surface'),('.statusbar','background-color','--status-surface'),('.welcome','background-color','--editor'),('.welcome-brand i','background-color','--accent'),('.brand-mark path','fill','--accent'),('.side','background-color','--sidebar')]:
                assert actual(sel,p)==token(role),(name,sel,actual(sel,p),token(role))
            page.locator('.launch.main-launch').hover()
            def wait_color(selector,prop,role):
                page.wait_for_function(r"""([selector,prop,role]) => {
                    const el=document.querySelector(selector);
                    if (!el) return false;
                    const actual=getComputedStyle(el).getPropertyValue(prop);
                    const rgb=actual.match(/\d+/g)?.slice(0,3).map(n=>(+n).toString(16).padStart(2,'0')).join('');
                    return '#'+rgb===getComputedStyle(document.documentElement).getPropertyValue(role).trim().toLowerCase();
                }""", arg=[selector,prop,role])
            wait_color('.launch.main-launch','background-color','--menu-focus')
            page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
            page.get_by_role('button',name='sample.js',exact=True).click()
            page.locator('.cm-content').click();page.keyboard.press('Control+f')
            page.locator('.obscure-floating-find').wait_for()
            wait_color('.obscure-floating-find','background-color','--menu-surface')
            wait_color('.obscure-floating-find .cm-textfield','background-color','--field')
            wait_color('.obscure-floating-find .cm-textfield','outline-color','--theme-focus')
            page.locator('.obscure-floating-find input[type=checkbox]').first.check()
            wait_color('.obscure-floating-find input[type=checkbox]','background-color','--theme-check')
            page.locator('.obscure-floating-find button[name=close]').click()
            page.get_by_role('button',name='fixture.bin',exact=True).click()
            page.locator('.hex-title-glyph').wait_for()
            assert actual('.hex-title-glyph','color')==token('--accent')
            assert actual('.hex-title','background-color')==token('--panel')
            fg=actual('.hex-grid .hex-byte','color'); bg=actual('.hex-scroll','background-color')
            assert ratio(fg,bg)>=4.5,(name,fg,bg)
            path=os.environ.get('OBSCURE_COHESION_SHOT')
            if path: page.screenshot(path=path+'-'+name.lower().replace(' ','-')+'.png')
            page.close()
        print('PASS: Dark Modern, official Dracula and Light Modern use matched theme tokens in welcome, brand, explorer, Find, status and Hex; readable hex bytes.')
        b.close()
if __name__=='__main__':test()

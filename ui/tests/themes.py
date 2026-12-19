"""Isolated preferences, builtins, imported theme and color contrast smoke."""
import os
from playwright.sync_api import sync_playwright
from smoke import served

fixture="""
let profile=JSON.parse(localStorage.getItem('prefs')||'null');
const ok=data=>Promise.resolve({ok:true,data});
const files=[{id:'file',name:'sample.js',kind:'file'}];
window.pywebview={api:{
load_preferences:()=>ok(profile||{revision:0}),save_preferences:(value,revision)=>{profile={...value,revision:revision+1};localStorage.setItem('prefs',JSON.stringify(profile));return ok(profile)},
builtin_theme:()=>ok({}),list_plugins:()=>ok([{id:'test',name:'Theme test',themes:{'Imported Light':{'editor.background':'#fafafa','editor.foreground':'#333333'}},snippets:[]}]),set_dirty:()=>ok(null),choose_folder:()=>ok({id:'ws',name:'Fixture Workspace'}),list_folder:()=>ok({items:files,next_offset:null}),read_file:()=>ok({text:'const example = { number: 12, message: "Hello" }; // test',encoding:'UTF-8',newline:'LF',language:'JavaScript'})}};
"""
def lum(hex):
    nums=[int(hex[i:i+2],16)/255 for i in (1,3,5)]
    return sum(c*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4) for c,v in zip([.2126,.7152,.0722],nums))
def ratio(a,b):
    x,y=sorted((lum(a),lum(b)));return (y+.05)/(x+.05)
def run():
    with served() as url,sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
        page=b.new_page(viewport={'width':1240,'height':780});page.set_default_timeout(6000)
        page.add_init_script(fixture);page.goto(url)
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.get_by_role('button',name='sample.js',exact=True).click()
        page.locator('.cm-content').wait_for()
        def prefs(): page.get_by_role('button',name='Configurações',exact=True).last.click();page.get_by_role('button',name='Temas',exact=True).click()
        prefs()
        names=['Dark+ (padrão)','Dark Modern','Abyss','Monokai','Solarized Dark','Light Modern','Solarized Light','Alto contraste escuro','Alto contraste claro','Dracula','Imported Light · Theme test']
        schemes=['dark']*5+['light']*2+['dark','light','dark','light']
        vars=['--editor','--text','--menu-surface','--menu-text','--panel','--panel-text','--syntax-string','--syntax-keyword','--syntax-comment','--syntax-property','--status-surface','--status-text']
        snapshots=[]
        for i,(name,scheme) in enumerate(zip(names,schemes)):
            btn=page.get_by_role('button',name=name,exact=True)
            btn.click()
            page.wait_for_function('(name)=>document.querySelector("button[aria-pressed=true].pref-option").textContent===name',arg=name)
            page.wait_for_function('(mode)=>document.documentElement.dataset.theme===mode',arg=scheme)
            page.wait_for_timeout(70)
            result=page.evaluate("""keys=>{const root=document.documentElement; const s=getComputedStyle(root); return {theme:root.dataset.theme,contrast:root.dataset.contrast,colors:Object.fromEntries(keys.map(k=>[k,s.getPropertyValue(k).trim()])),seti:getComputedStyle(document.querySelector('.tree .seti-glyph')).filter,editor:getComputedStyle(document.querySelector('.cm-content')).color}}""",vars)
            c=result['colors'];high=i in (7,8)
            assert result['theme']==scheme and result['contrast']==('high' if high else 'normal'),(name,result)
            minimum=7 if high else 4.5
            for fg,bg in [('--text','--editor'),('--menu-text','--menu-surface'),('--panel-text','--panel'),('--syntax-string','--editor'),('--syntax-keyword','--editor'),('--syntax-comment','--editor'),('--syntax-property','--editor'),('--status-text','--status-surface')]:
                assert ratio(c[fg],c[bg])>=minimum-.004,(name,fg,bg,ratio(c[fg],c[bg]))
            if scheme=='light': assert 'brightness' in result['seti'],(name,result)
            snapshots.append(c['--editor'])
            if name == 'Dracula':
                assert c['--editor'].lower()=='#282a36'
                assert c['--text'].lower()=='#f8f8f2'
            if i in (1,2,5,8,9):
                page.get_by_role('button',name='Fechar preferências').click()
                page.locator('.cm-content').wait_for()
                if os.environ.get('OBSCURE_THEME_SHOT'):
                    page.screenshot(path=f"{os.environ['OBSCURE_THEME_SHOT']}-{i}.png")
                prefs()
        assert len(set(snapshots[:10]))>=8,snapshots
        page.reload()
        page.wait_for_function("() => document.documentElement.style.getPropertyValue('--editor')==='#fafafa'")
        print('PASS: ten builtin palettes + imported light; contrast >=4.5/7 for menu, editor/syntax, panel and status; Seti light; persisted reload.')
        b.close()

if __name__=="__main__": run()

"""Chromium integration: directory breadcrumbs, navigation, tabs and confirmed actions."""
import os
from playwright.sync_api import expect,sync_playwright
from smoke import served
from editor_group_menu import editor_group_menu

fixture=r"""
const root={id:'ws',name:'Obscure Day',kind:'dir'};
const publicDir={id:'public',name:'public',kind:'dir',ancestors:[]};
const fixtureDocs=[
  {id:'manifest',name:'manifest.json',kind:'file',ancestors:[publicDir]},
  {id:'style',name:'style.css',kind:'file',ancestors:[publicDir]},
  {id:'notes',name:'notes.txt',kind:'file',ancestors:[]},
];
const extra = Array.from({length:55},(_,i)=>({id:'large'+i,name:'file'+i+'.js',kind:'file',ancestors:[]}));
let items = [...fixtureDocs,...extra]; const ok=data=>Promise.resolve({ok:true,data});
window.renames=0;window.trashed=[];window.windowCalls=[];
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:x=>{window.dirty=x;return ok(null)},
choose_folder:()=>ok(root),
list_folder:(id,off)=>ok({items:id==='ws'?[publicDir,...items.filter(x=>!x.ancestors.length)].slice(off,off+200):items.filter(e=>e.ancestors.some(d=>d.id===id)),next_offset:null}),
read_file:id=>ok({text:'{ "fixture": "'+id+'" }',encoding:'UTF-8',newline:'LF',language:'Texto'}),
save_file:(id,text)=>ok(items.find(x=>x.id===id)),
rename_entry:(id,name)=>{window.renames++;const row=id==='public'?publicDir:items.find(x=>x.id===id);row.name=name;return ok(row)},
trash_entry:id=>{window.trashed.push(id);items=items.filter(x=>x.id!==id&&!x.ancestors.some(d=>d.id===id));return ok({trashed:true})},
minimize_window:()=>{window.windowCalls.push('min');return ok(true)},
toggle_maximize:()=>{window.windowCalls.push('max');return ok({maximized:true})},
close_window:()=>{window.windowCalls.push('close');return ok(true)}}};
"""

def run():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1200,'height':780})
        page.set_default_timeout(8000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(fixture);page.goto(url)
        page.locator('body[data-obscure-ready=true]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.locator('.tree').get_by_role('button',name='public',exact=True).click()
        page.get_by_role('button',name='manifest.json',exact=True).click()
        page.get_by_role('tab',name='manifest.json').wait_for()
        crumb=page.get_by_role('navigation',name='Caminho do arquivo')
        assert crumb.get_by_role('button').all_text_contents() == ['Obscure Day','public']
        assert crumb.locator('[aria-current=location]').inner_text()=='manifest.json'
        crumb.get_by_role('button',name='public',exact=True).click()
        assert crumb.locator('[aria-current=location]').inner_text()=='public'
        assert page.locator('.tree').get_by_role('button',name='public',exact=True).evaluate('(el)=>document.activeElement===el')
        page.keyboard.press('Alt+ArrowLeft')
        assert crumb.locator('[aria-current=location]').inner_text()=='manifest.json'
        page.get_by_role('button',name='Avançar na navegação').click()
        assert crumb.locator('[aria-current=location]').inner_text()=='public'
        page.get_by_role('button',name='manifest.json',exact=True).click(button='right')
        page.get_by_role('menuitem',name='Renomear…',exact=True).click()
        page.get_by_role('textbox',name='Novo nome').fill('manifest-web.json')
        page.get_by_role('dialog',name='Renomear arquivo ou pasta').get_by_role('button',name='Renomear').click()
        page.get_by_role('tab',name='manifest-web.json').wait_for()
        page.get_by_role('button',name='manifest-web.json',exact=True).wait_for()

        page.get_by_role('button',name='notes.txt',exact=True).click(button='right')
        page.get_by_role('menuitem',name='Excluir…').click()
        confirm=page.get_by_role('alertdialog',name='Confirmar mover para recuperação')
        assert page.evaluate('window.trashed.length')==0
        confirm.get_by_role('button',name='Cancelar').click()
        assert page.get_by_role('button',name='notes.txt',exact=True).count()==1
        page.get_by_role('button',name='notes.txt',exact=True).click(button='right')
        page.get_by_role('menuitem',name='Excluir…').click()
        confirm.get_by_role('button',name='Mover para recuperação do Obscure').click()
        page.get_by_role('button',name='notes.txt',exact=True).wait_for(state='hidden')
        assert page.evaluate('window.trashed')==['notes']

        page.get_by_role('button',name='manifest-web.json',exact=True).click()
        page.locator('.cm-content').click();page.keyboard.press('Control+End');page.keyboard.type(' dirty')
        page.wait_for_function('window.dirty===true')
        page.locator('.tree').get_by_role('button',name='public',exact=True).click(button='right')
        page.get_by_role('menuitem',name='Excluir…').click()
        page.get_by_role('status').get_by_text('Salve ou feche as alterações',exact=False).wait_for()
        assert page.evaluate('window.trashed')==['notes']
        assert page.get_by_role('alertdialog').count()==0

        page.evaluate("""async()=>window.obscureOpenEntries(Array.from({length:55},(_,i)=>({id:'large'+i,name:'file'+i+'.js',kind:'file'})))""")
        page.get_by_role('tab',name='file54.js',exact=True).wait_for()
        tabs=page.get_by_role('tablist')
        assert tabs.get_by_role('tab').count()==56
        assert tabs.locator('button[role=tab] > span:nth-child(2)').all_text_contents()[0]=='manifest-web.json'
        menu=editor_group_menu(page)
        expect(menu.get_by_role("menuitem",name="Nova aba",exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        assert tabs.evaluate('(el)=>el.scrollLeft>0')
        assert page.get_by_role('tab',name='file54.js').evaluate("(el)=>{const r=el.getBoundingClientRect();const p=el.closest('.tabs').getBoundingClientRect();return r.left>=p.left-1&&r.right<=p.right+1}")
        first_order=tabs.locator('button[role=tab] > span:nth-child(2)').all_text_contents()
        page.locator('.cm-content').click();page.keyboard.press('Control+End');page.keyboard.type(' new')
        assert tabs.locator('button[role=tab] > span:nth-child(2)').all_text_contents()[:2]==['manifest-web.json','file54.js']
        clean_after=tabs.locator('button[role=tab] > span:nth-child(2)').all_text_contents()[2:]
        page.keyboard.type(' changes')
        assert tabs.locator('button[role=tab] > span:nth-child(2)').all_text_contents()[2:]==clean_after
        assert clean_after == first_order[1:-1]
        page.get_by_role('button',name='Minimizar janela',exact=True).click()
        page.wait_for_function("window.windowCalls.includes('min')")
        assert not errors,errors
        print("PASS: scoped breadcrumbs, alternate navigation, confirmed/guarded tree actions, 56 tabs with stable dirty group, native control binding")
        browser.close()

if __name__=='__main__': run()

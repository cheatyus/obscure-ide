"""Compiled UI smoke for scoped multi-root workflows with no real files or processes."""
import os
from playwright.sync_api import sync_playwright
from smoke import served
from editor_group_menu import editor_group_action

FIXTURE=r"""
const ok=data=>Promise.resolve({ok:true,data});
const row=(id,name,kind='file')=>({id,name,kind,ancestors:[]});
const rootA=row('a','Projeto A','dir'),rootB=row('b','Projeto B','dir');
const entries={a:[row('a1','alpha.txt'),row('a2','beta.txt'),row('apng','preview.png')],b:[row('b1','gamma.txt')]};
const text={a1:'alpha content\nshared',a2:'beta content\nshared',b1:'gamma content'};
let roots=[],buffer=null, sequence=0;
window.calls=[];
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
 builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
 load_preferences:()=>ok(prefs),save_preferences:x=>{prefs=x;return ok(x)},
 list_folder:id=>ok({items:entries[id]||[],next_offset:null}),
 choose_folder:()=>{roots=[rootA];return ok(rootA)},
 workspace_roots:()=>ok(roots),
 add_workspace_folder:()=>{roots=[rootA,rootB];return ok(rootB)},
 remove_workspace_folder:id=>{roots=roots.filter(r=>r.id!==id);return ok(true)},
 workspace_settings:()=>ok({tabSize:4}),save_workspace_settings:v=>ok(v),
 folder_settings:id=>ok(id==='a'?{wordWrap:'on',fontSize:16,tabSize:2}:{lineNumbers:false}),save_folder_settings:(id,v)=>ok(v),
 read_file:id=>ok({text:text[id]||'',encoding:'UTF-8',newline:'LF',language:'Texto'}),
 save_file:(id,val)=>{text[id]=val;window.calls.push(['save',id]);return ok(Object.values(entries).flat().find(x=>x.id===id))},
 create_entry:(id,name,kind)=>{const entry=row('new'+(++sequence),name,kind); entries[id].push(entry);window.calls.push(['create',id,name,kind]);return ok(entry)},
 rename_entry:(id,name)=>{const e=Object.values(entries).flat().find(x=>x.id===id);e.name=name;return ok(e)},
 trash_entry:id=>{window.calls.push(['delete',id]);return ok({trashed:true})},
 copy_entries:(ids,cut)=>{buffer={ids,cut};window.calls.push(['copy',ids[0],cut]);return ok({count:ids.length,cut})},
 paste_entries:id=>{const e=row('new'+(++sequence),'copied.txt');entries[id].push(e);window.calls.push(['paste',id]);return ok([e])},
 timeline:id=>ok([{action:'salvo',detail:id,at:'2026-12-18T21:00:00Z'}]),
 entry_paths:id=>ok({absolute:'C:\\Fixture\\'+id,relative:id}),
 reveal_entry:()=>ok(true),open_with:()=>ok(true), diagnose_text:()=>ok([]),
 session_profiles:()=>ok([]), new_editor_window:()=>ok(true),
 recent_workspaces:()=>ok([{id:'recent-1',name:'Fixture recente',kind:'workspace'}]),
 open_recent_workspace:()=>ok({name:'Fixture recente',roots:[rootB],settings:{}}),
 open_workspace:()=>ok({name:'Fixture',roots:[rootA,rootB],settings:{}}),
 save_workspace_as:()=>ok({name:'Workspace de exemplo',roots,settings:{}}),
 duplicate_workspace:()=>ok({name:'Cópia do exemplo',roots,settings:{}})
}};
"""
def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1280,'height':820})
        page.set_default_timeout(8000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator('[data-obscure-ready=true]').wait_for()
        explorer=page.locator('.workspace-roots')
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.get_by_role('button',name='Adicionar pasta ao espaço de trabalho',exact=True).click()
        folder_b=explorer.get_by_role('button',name='Projeto B',exact=True)
        folder_b.wait_for()
        explorer.get_by_role('button',name='alpha.txt',exact=True).click()
        menu=page.locator("[data-context-menu][data-menu-depth='0']")
        submenu=page.locator("[data-context-menu][data-menu-depth='1']")
        explorer.get_by_role('button',name='beta.txt',exact=True).click(button='right')
        menu.get_by_role('menuitem',name='Abrir ao lado',exact=True).click()
        side=page.get_by_role('region',name='Editor lateral')
        side.locator('.cm-content').get_by_text('beta content',exact=True).wait_for()
        page.locator('.edit-area .cm-content').get_by_text('alpha content',exact=True).wait_for()
        side.locator('.cm-content.cm-lineWrapping').wait_for()
        assert side.locator('.cm-editor').evaluate('(el)=>getComputedStyle(el).fontSize')=='16px'
        side.locator('.cm-content').click();page.keyboard.press('Control+End');page.keyboard.type(' right')
        assert 'right' not in page.locator('.edit-area .cm-content').inner_text()
        page.locator('[data-active-editor-actions]').get_by_role('button',name='Salvar editor lateral').click()
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='save'&&x[1]==='a2')")
        editor_group_action(page,side,"Fechar grupo")

        root_a=explorer.get_by_role('button',name='Projeto A',exact=True)
        root_a.click(button='right')
        menu.get_by_role('menuitem',name='Prévia de imagens…',exact=True).click()
        gallery=page.get_by_role('dialog',name='Prévia PNG · Projeto A')
        gallery.get_by_role('button',name='preview.png',exact=True).wait_for()
        assert page.locator('.image-stage').count()==0, "Gallery should not load image bytes ahead of selection"
        gallery.get_by_role('button',name='Fechar diálogo').click()
        root_a.focus()
        page.get_by_role('button',name='Criar arquivo na pasta').click()
        creation=page.get_by_role('dialog',name='Novo arquivo')
        creation.get_by_role('textbox',name='Nome').fill('manual.txt')
        creation.get_by_role('button',name='Criar',exact=True).click()
        manual=explorer.get_by_role('button',name='manual.txt',exact=True)
        manual.wait_for()
        manual.focus();page.keyboard.press('F2')
        rename=page.get_by_role('dialog',name='Renomear arquivo ou pasta')
        rename.get_by_role('textbox',name='Novo nome').fill('renomeado.txt')
        rename.get_by_role('button',name='Renomear').click()
        item=explorer.get_by_role('button',name='renomeado.txt',exact=True)
        item.wait_for()
        item.focus();page.keyboard.press('Delete')
        page.get_by_role('alertdialog').get_by_role('button',name='Cancelar').click()
        assert page.evaluate("!window.calls.some(x=>x[0]==='delete')")
        item.focus();page.keyboard.press('Control+c')
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='copy'&&x[2]===false)")
        folder_b.focus();page.keyboard.press('Control+v')
        explorer.get_by_role('button',name='copied.txt',exact=True).wait_for()
        assert page.evaluate("window.calls.some(x=>x[0]==='paste'&&x[1]==='b')")
        item.focus();page.keyboard.press('Control+x')
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='copy'&&x[2]===true)")
        page.locator('.edit-area .cm-content').focus();len_before=page.evaluate("window.calls.length")
        page.keyboard.press('Control+c')
        assert page.evaluate("window.calls.length")==len_before

        alpha=explorer.get_by_role('button',name='alpha.txt',exact=True)
        beta=explorer.get_by_role('button',name='beta.txt',exact=True)
        alpha.click(button='right');menu.get_by_role('menuitem',name='Ferramentas',exact=True).click();submenu.get_by_role('menuitem',name='Marcar para comparar').click()
        beta.click(button='right');menu.get_by_role('menuitem',name='Ferramentas',exact=True).click();submenu.get_by_role('menuitem',name='Comparar',exact=True).click()
        diff=page.get_by_role('region',name='Comparação local')
        assert diff.get_by_text('alpha content',exact=True).is_visible() and diff.get_by_text('beta content',exact=True).is_visible()
        diff.get_by_role('button',name='Fechar comparação').click()
        alpha.click(button='right');menu.get_by_role('menuitem',name='Ferramentas',exact=True).click();submenu.get_by_role('menuitem',name='Rascunho de chat').click()
        page.get_by_text('Rascunho local · sem conexão.',exact=False).wait_for()
        alpha.click(button='right');menu.get_by_role('menuitem',name='Ferramentas',exact=True).click();submenu.get_by_role('menuitem',name='Linha do tempo').click()
        page.locator('.timeline-list').get_by_text('salvo',exact=True).wait_for()
        assert not errors,errors
        print('PASS: multiroot, effective folder settings, split editable + save, PNG listing without reads, create/F2/delete cancel, Ctrl+X/C/V scoped, compare, draft, timeline')
        browser.close()
if __name__=='__main__':run()

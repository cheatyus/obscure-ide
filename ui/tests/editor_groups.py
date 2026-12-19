"""Exercise the recursive editor grid with real mouse Pointer Events."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served
from editor_group_menu import editor_group_action
from workspace import FIXTURE

PREFS = r"""
window.editorLayouts=[];
window.pywebview.api.load_preferences=()=>ok(JSON.parse(sessionStorage.getItem('group-prefs')||'null')||prefs);
window.pywebview.api.save_preferences=(value,revision)=>{
  const next={...value,revision:revision+1};
  window.editorLayouts.push(next.profiles[next.activeProfile].settings.editorLayout||null);
  sessionStorage.setItem('group-prefs',JSON.stringify(next));
  return ok(next);
};
"""
def run():
    with served() as url, sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),
            headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=b.new_page(viewport={'width':1530,'height':910})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(5500)
        page.add_init_script(FIXTURE+PREFS)
        page.goto(url)
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        tree=page.locator('.workspace-roots')
        all_groups=page.locator('[data-editor-group]')
        main=page.locator('[data-editor-group="main"]')
        doc=lambda group:group.locator('.cm-content')
        tab=lambda group,name:group.get_by_role('tab',name=name,exact=True)
        def group(id): return page.locator(f'[data-editor-group="{id}"]')
        def ids(): return all_groups.evaluate_all('nodes=>nodes.map(n=>n.dataset.editorGroup)')
        def xy(box,x=.5,y=.5):return box['x']+box['width']*x,box['y']+box['height']*y
        events=[]
        page.expose_function('recordHTML5Drag',lambda event:events.append(event))
        page.evaluate("()=>{for(const n of ['dragstart','drop'])document.addEventListener(n,e=>window.recordHTML5Drag(e.type),true)}")
        def start_drag(src,dst,x=.5,y=.5,zone='center'):
            src.scroll_into_view_if_needed()
            a,z=src.bounding_box(),dst.bounding_box()
            page.mouse.move(*xy(a));page.mouse.down()
            page.mouse.move(*xy(z,x,y),steps=12)
            expect(dst).to_have_attribute('data-group-drop-zone',zone)
        def drop(src,dst,x=.5,y=.5,zone='center'):
            start_drag(src,dst,x,y,zone)
            page.mouse.up()
        def shape():
            return page.evaluate("()=>JSON.parse(sessionStorage.getItem('group-prefs')).profiles['Padrão'].settings.editorLayout")

        tree.get_by_role('button',name='alpha.txt',exact=True).click()
        tree.get_by_role('button',name='beta.txt',exact=True).click()
        tab(main,'alpha.txt').click()
        editor_group_action(page,main,"Dividir à direita")
        expect(all_groups).to_have_count(2)
        side=group(ids()[1]); side_id=side.get_attribute('data-editor-group')
        a,z=main.bounding_box(),side.bounding_box()
        assert min(a['width'],z['width'])>200 and abs(a['x']+a['width']-z['x'])<2,(a,z)
        doc(main).press('Control+End');page.keyboard.type(' draft keeps history')
        start_drag(tab(main,'alpha.txt'),side)
        page.keyboard.press('Escape')
        expect(side).not_to_have_attribute('data-group-drop','true')
        page.mouse.up()
        expect(tab(main,'alpha.txt')).to_be_visible()
        writes=page.evaluate('()=>window.editorLayouts.length')
        drop(tab(main,'alpha.txt'),side)
        expect(tab(side,'alpha.txt')).to_have_attribute('aria-selected','true')
        expect(tab(main,'beta.txt')).to_have_attribute('aria-selected','true')
        expect(tab(main,'alpha.txt')).to_have_count(0)
        expect(doc(side)).to_contain_text('draft keeps history')
        assert page.evaluate('()=>window.editorLayouts.length')==writes
        doc(side).press('Control+z');expect(doc(side)).not_to_contain_text('draft keeps history')
        doc(side).press('Control+Shift+z');expect(doc(side)).to_contain_text('draft keeps history')
        editor_group_action(page,side,"Nova aba")
        expect(tab(side,'Sem título 1')).to_have_attribute('aria-selected','true')
        doc(side).press('Control+Tab')
        expect(tab(side,'alpha.txt')).to_have_attribute('aria-selected','true')
        doc(main).press('Control+f')
        expect(main.locator('input[name=search]')).to_be_visible()
        expect(side.locator('input[name=search]')).to_have_count(0)
        page.keyboard.press('Escape')

        # Split a second leaf independently; main remains full-height.
        editor_group_action(page,side,"Dividir abaixo")
        expect(all_groups).to_have_count(3)
        lower=group(ids()[2]); lower_id=lower.get_attribute('data-editor-group')
        a,z,l=main.bounding_box(),side.bounding_box(),lower.bounding_box()
        assert abs(z['x']-l['x'])<1 and abs(z['y']+z['height']-l['y'])<2
        assert abs(a['height']-z['height']-l['height'])<2
        root_branch=page.locator('.editor-group-layout > .editor-grid-branch')
        root_sash=root_branch.locator(':scope > .editor-grid-sash').first
        sash=root_sash.bounding_box()
        before=main.bounding_box()['width']
        page.mouse.move(*xy(sash));page.mouse.down();page.mouse.move(xy(sash)[0]+60,xy(sash)[1],steps=12);page.mouse.up()
        assert main.bounding_box()['width']>before+35
        current=main.bounding_box()['width'];root_sash.press('ArrowLeft')
        assert main.bounding_box()['width']<current-6

        # Drop a tab against the left edge of a third group, creating a fourth.
        drop(tab(side,'Sem título 1'),lower,.08,.5,'left')
        expect(all_groups).to_have_count(4)
        expect(page.get_by_role("button",name="Ações do grupo ativo",exact=True)).to_have_count(1)
        for caption in ["Dividir à direita","Dividir abaixo","Fechar grupo","Mover aba para…"]:
            expect(all_groups.get_by_role("button",name=caption,exact=True)).to_have_count(0)
        moved=all_groups.filter(has=page.get_by_role('tab',name='Sem título 1',exact=True))
        moved_id=moved.get_attribute('data-editor-group')
        assert moved_id not in {'main',side_id,lower_id}
        assert moved.bounding_box()['x']<lower.bounding_box()['x']
        # Whole-group edge relocation preserves identity and untitled tab.
        drop(moved.locator('[data-editor-group-grip]'),main,.5,.92,'bottom')
        expect(group(moved_id).get_by_role('tab',name='Sem título 1')).to_be_visible()
        assert group(moved_id).bounding_box()['y']>main.bounding_box()['y']
        # Whole-group center drop merges; open drafts and their undo remain.
        drop(side.locator('[data-editor-group-grip]'),main)
        expect(side).to_have_count(0)
        expect(tab(main,'alpha.txt')).to_be_visible()
        tab(main,'alpha.txt').click()
        expect(doc(main)).to_contain_text('draft keeps history')
        doc(main).press('Control+z');expect(doc(main)).not_to_contain_text('draft keeps history')
        doc(main).press('Control+Shift+z');expect(doc(main)).to_contain_text('draft keeps history')
        main.get_by_role('button',name='Fechar alpha.txt',exact=True).click()
        alert=page.get_by_role('alertdialog')
        expect(alert).to_be_visible()
        alert.get_by_role('button',name='Cancelar').click()
        expect(doc(main)).to_contain_text('draft keeps history')
        page.keyboard.press('Control+s')
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='save'&&x[1]==='a1')")

        expected=ids()
        def geometry_leaves(node): return [node['id']] if node['kind']=='group' else sum(map(geometry_leaves,node['children']),[])
        page.wait_for_function("()=>JSON.parse(sessionStorage.getItem('group-prefs')).profiles['Padrão'].settings.editorLayout?.root")
        value=shape()
        assert geometry_leaves(value['root'])==expected,(value,expected)
        assert 'alpha.txt' not in str(value) and 'draft keeps history' not in str(value) and 'tabs' not in str(value),value
        assert not errors and not events,(errors,events)
        page.reload()
        expect(all_groups).to_have_count(len(expected))
        assert ids()==expected and page.get_by_role('tab').count()==0
        b.close()
    print('PASS: 4 independent recursive groups, center/edge pointer docking, group moves and merge, sash mouse/key, dirty undo/redo/save, geometry-only restore, zero HTML5 drag.')

if __name__=='__main__': run()

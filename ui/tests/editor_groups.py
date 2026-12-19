"""Independent working editor groups, including same-buffer tab moves and merge."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served
from workspace import FIXTURE

def run():
    with served() as url, sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1350,"height":850})
        page.set_default_timeout(6000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        tree=page.locator('.workspace-roots')
        main=page.locator('[data-editor-group="main"]')
        side=page.locator('[data-editor-group="side"]')
        doc=lambda seat:seat.locator('.cm-content')
        tab=lambda seat,name:seat.get_by_role('tab',name=name,exact=True)
        tree.get_by_role('button',name='alpha.txt',exact=True).click()
        tree.get_by_role('button',name='beta.txt',exact=True).click()
        tab(main,'alpha.txt').click()
        main.get_by_role('button',name='Dividir à direita',exact=True).click()
        expect(side).to_be_visible()
        a,b=main.bounding_box(),side.bounding_box()
        assert min(a['width'],b['width'])>=200,(a,b)
        assert abs(a['x']+a['width']-b['x'])<=1 and abs(a['y']-b['y'])<=1,(a,b)
        # A dirty tab moves; the group on the left keeps its own selected file.
        doc(main).press('Control+End');page.keyboard.type(' local draft')
        main.get_by_role('button',name='Mover aba para outro grupo',exact=True).click()
        expect(tab(main,'alpha.txt')).to_have_count(0)
        expect(tab(main,'beta.txt')).to_have_attribute('aria-selected','true')
        expect(tab(side,'alpha.txt')).to_have_attribute('aria-selected','true')
        expect(doc(side)).to_contain_text('local draft')
        expect(side).to_have_attribute('data-active-group','true')
        # Undo after a move still acts on the same CodeMirror document and history.
        doc(side).press('Control+z');expect(doc(side)).not_to_contain_text('local draft')
        doc(side).press('Control+Shift+z');expect(doc(side)).to_contain_text('local draft')
        side.get_by_role('button',name='Nova aba no grupo lateral').click()
        expect(tab(side,'Sem título 1')).to_have_attribute('aria-selected','true')
        doc(side).press('Control+Tab')
        expect(tab(side,'alpha.txt')).to_have_attribute('aria-selected','true')
        expect(tab(main,'beta.txt')).to_have_attribute('aria-selected','true')
        expect(doc(side)).to_contain_text('local draft')
        doc(main).click()
        page.keyboard.press('Control+f')
        expect(main.locator('input[name=search]')).to_be_visible()
        expect(side.locator('input[name=search]')).to_have_count(0)
        page.keyboard.press('Escape')
        main.get_by_role('button',name='Dividir abaixo',exact=True).click()
        a,b=main.bounding_box(),side.bounding_box()
        assert abs(a['y']+a['height']-b['y'])<=1 and abs(a['x']-b['x'])<=1,(a,b)
        # Native tab drag from the horizontal strip to the other group.
        tab(side,'Sem título 1').drag_to(main.locator('.tabs'))
        expect(tab(main,'Sem título 1')).to_have_attribute('aria-selected','true')
        expect(tab(side,'Sem título 1')).to_have_count(0)
        # Group close merges editor tabs rather than discarding either group's work.
        side.get_by_role('button',name='Fechar divisão',exact=True).click()
        expect(side).to_have_count(0)
        assert main.get_by_role('tab').count()==3
        tab(main,'alpha.txt').click()
        expect(doc(main)).to_contain_text('local draft')
        main.get_by_role('button',name='Fechar alpha.txt',exact=True).click()
        dialog=page.get_by_role('alertdialog')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button',name='Cancelar').click()
        expect(doc(main)).to_contain_text('local draft')
        page.keyboard.press('Control+s')
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='save'&&x[1]==='a1')")
        assert not errors,errors
        browser.close()
    print('PASS: editor groups left/right/top/bottom, active group search, tab drag, move + undo/redo, merge and dirty close guard.')

if __name__=='__main__': run()

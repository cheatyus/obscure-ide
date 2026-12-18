"""Compiled portal menu QA: shared geometry, real shortcuts, checked state, levels."""
import os
from playwright.sync_api import sync_playwright
from smoke import served
from workspace import FIXTURE

WINDOW_METRICS="""el=>{
 const b=el.getBoundingClientRect(),v=visualViewport,rows=[...el.querySelectorAll('[data-menu-row]')];
 return {x:b.x,y:b.y,w:b.width,h:b.height,right:b.right,bottom:b.bottom,
 left:v?.offsetLeft||0,top:v?.offsetTop||0,vw:v?.width||innerWidth,vh:v?.height||innerHeight,
 intrinsic:el.scrollHeight,client:el.clientHeight,
 heights:rows.map(r=>r.getBoundingClientRect().height),icon:rows[0]?.querySelector('.context-menu-icon svg')?.getBoundingClientRect().width,
 handlers:rows.length,dividers:el.querySelectorAll('[role=separator]').length,
 mountedOutside:el.parentElement===document.body};
}"""

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1200,'height':760},device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator('[data-obscure-ready=true]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        file=page.locator('.tree').get_by_role('button',name='alpha.txt',exact=True)
        file.click()
        page.get_by_role('tab',name='alpha.txt',exact=True).wait_for()
        assert page.locator('.tab.selected').evaluate("(e)=>getComputedStyle(e,'::before').content")=='none'
        menu=page.locator('[role=menu][data-context-menu]')
        main=page.get_by_role('navigation',name='Menu principal')
        top=lambda name: main.get_by_role('button',name=name,exact=True)
        item=lambda name: menu.get_by_role('menuitem',name=name,exact=True)
        checked=lambda name: menu.get_by_role('menuitemcheckbox',name=name,exact=True)
        focus=lambda: page.evaluate("document.activeElement.getAttribute('aria-label')")
        def geometry(kind, scroll=False):
            menu.wait_for()
            assert menu.get_attribute('data-menu-kind')==kind
            pin=menu.evaluate(WINDOW_METRICS)
            assert pin['mountedOutside']
            assert pin['right'] <= pin['left']+pin['vw']-4 and pin['bottom'] <= pin['top']+pin['vh']-4,pin
            assert pin['x'] >= pin['left']+4 and pin['y'] >= pin['top']+4,pin
            assert abs(pin['w']-min(252,pin['vw']-12))<1.5 and 0<pin['h']<=min(348,pin['vh']-12)+1.5,pin
            assert all(abs(h-26)<1 for h in pin['heights']),pin
            if pin.get('icon') is not None:
                assert abs(pin['icon']-14)<1,pin
            assert (pin['intrinsic'] > pin['client'])==scroll,pin
            return pin
        def at(corner, scroll=False):
            file.evaluate("""(el,corner)=>{
             const v=visualViewport, x=v?.offsetLeft||0,y=v?.offsetTop||0;
             el.dispatchEvent(new MouseEvent('contextmenu',{button:2,bubbles:true,cancelable:true,
             clientX:corner==='end'?x+(v?.width||innerWidth)-1:x+1,
             clientY:corner==='end'?y+(v?.height||innerHeight)-1:y+1}));
            }""",corner)
            pin=geometry('tree',scroll)
            assert pin['dividers']>=4 and pin['handlers']>=10,pin
        at('end')
        assert item('Recortar').locator('kbd').text_content()=='Ctrl+X'
        assert focus()== 'Abrir'
        page.keyboard.press('ArrowDown')
        assert focus()== 'Abrir ao lado'
        page.keyboard.press('End')
        assert focus()== 'Excluir…'
        item('Localização').focus()
        page.keyboard.press('ArrowRight')
        geometry('tree')
        item('Copiar caminho relativo').wait_for()
        page.keyboard.press('Escape')
        assert focus()== 'Localização'
        page.keyboard.press('Escape');menu.wait_for(state='hidden')
        assert file.evaluate('(el)=>document.activeElement===el')

        for label in ('Arquivo','Editar','Visualizar','Painel','Extensões'):
            top(label).click()
            assert menu.get_attribute('aria-label')==label
            geometry('top')
        top('Extensões').click();menu.wait_for(state='hidden')
        top('Arquivo').focus();page.keyboard.press('ArrowDown')
        assert focus()=='Novo'
        page.keyboard.press('ArrowRight')
        geometry('top')
        assert item('Novo arquivo de texto').locator('kbd').text_content()=='Ctrl+N'
        page.keyboard.press('ArrowLeft');assert focus()=='Novo'
        assert checked('Salvamento automático').get_attribute('aria-checked')=='false'
        checked('Salvamento automático').click();menu.wait_for(state='hidden')
        top('Arquivo').click()
        assert checked('Salvamento automático').get_attribute('aria-checked')=='true'
        assert checked('Salvamento automático').locator('svg.lucide-check').count()==1
        checked('Salvamento automático').click()
        top('Arquivo').click()
        page.keyboard.press('Escape');menu.wait_for(state='hidden')
        assert top('Arquivo').evaluate('(el)=>document.activeElement===el')

        overflow=page.get_by_role('button',name='Painéis do explorador',exact=True)
        overflow.click();geometry('overflow')
        assert checked('Pastas').get_attribute('aria-checked')=='true'
        overflow.click();menu.wait_for(state='hidden')

        page.set_viewport_size({'width':308,'height':228})
        page.locator('html').evaluate("(el)=>el.style.setProperty('--obs-ui-scale','1.5')")
        at('end',True)
        page.keyboard.press('End')
        assert menu.evaluate('(el)=>el.scrollTop>0')
        page.keyboard.press('Escape')
        at('start',True)
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':850,'height':550})
        top('Extensões').click();geometry('top');page.keyboard.press('Escape')
        device=page.context.new_cdp_session(page)
        device.send('Emulation.setPageScaleFactor',{'pageScaleFactor':1.45})
        page.wait_for_function('()=>visualViewport.scale>1.4')
        at('end');page.keyboard.press('Escape')
        top('Extensões').focus();page.keyboard.press('ArrowDown');geometry('top');page.keyboard.press('Escape')
        device.send('Emulation.setPageScaleFactor',{'pageScaleFactor':1})
        top('Arquivo').click();item('Abrir').click()
        assert item('Abrir arquivo…').locator('kbd').text_content()=='Ctrl+O'
        item('Voltar').click();item('Fechar').click()
        assert item('Fechar editor').locator('kbd').text_content()=='Ctrl+W'
        page.keyboard.press('Escape');page.keyboard.press('Escape')
        background = lambda: menu.evaluate("(el)=>getComputedStyle(el).backgroundColor")
        def select_theme(group,name):
            top('Visualizar').click()
            item('Temas').click();geometry('top')
            item(group).click();geometry('top')
            checked(name).click();menu.wait_for(state='hidden')
        top('Arquivo').click();dark=background();top('Arquivo').click()
        select_theme('Claros','Light Modern')
        page.locator('html[data-theme="light"]').wait_for(state='attached')
        top('Arquivo').click()
        assert background()!=dark
        top('Arquivo').click()
        select_theme('Alto contraste','Alto contraste escuro')
        page.locator('html[data-contrast="high"]').wait_for(state='attached')
        select_theme('Escuros','Dark+ (padrão)')
        page.locator('html[data-theme="dark"][data-contrast="normal"]').wait_for(state='attached')
        file.focus();page.keyboard.press('Control+c')
        page.wait_for_function("()=>window.calls.some(x=>x[0]==='copy'&&x[1]==='a1')")
        assert not errors,errors
        print('PASS: menus top/tree/overflow share 252px portal and 26px rows; hierarchy with no normal scrollbar, zoom/edges, shortcuts, real checkbox, keyboard/focus, click toggle and switching')
        browser.close()
if __name__=='__main__':run()

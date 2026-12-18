"""Viewport and keyboard regression for the isolated menu portal."""
import os
from playwright.sync_api import sync_playwright
from smoke import served
from workspace import FIXTURE

WINDOW_METRICS="""el=>{
 const b=el.getBoundingClientRect(),v=visualViewport,rows=[...el.querySelectorAll('[role=menuitem]')];
 return {x:b.x,y:b.y,w:b.width,h:b.height,right:b.right,bottom:b.bottom,
 left:v?.offsetLeft||0,top:v?.offsetTop||0,vw:v?.width||innerWidth,vh:v?.height||innerHeight,
 intrinsic:el.scrollHeight,client:el.clientHeight,
 heights:rows.map(r=>r.getBoundingClientRect().height),icon:rows[0]?.querySelector('svg')?.getBoundingClientRect().width,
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
        def at(corner):
            file.evaluate("""(el,corner)=>{
             const v=visualViewport, x=v?.offsetLeft||0,y=v?.offsetTop||0;
             el.dispatchEvent(new MouseEvent('contextmenu',{button:2,bubbles:true,cancelable:true,
             clientX:corner==='end'?x+(v?.width||innerWidth)-1:x+1,
             clientY:corner==='end'?y+(v?.height||innerHeight)-1:y+1}));
            }""",corner)
            menu.wait_for()
            pin=menu.evaluate(WINDOW_METRICS)
            assert pin['mountedOutside']
            assert pin['right'] <= pin['left']+pin['vw']-4 and pin['bottom'] <= pin['top']+pin['vh']-4,pin
            assert pin['x'] >= pin['left']+4 and pin['y'] >= pin['top']+4,pin
            assert abs(pin['w']-min(252,pin['vw']-12))<1.5 and 0<pin['h']<=min(348,pin['vh']-12)+1.5,pin
            assert all(abs(h-26)<1 for h in pin['heights']) and abs(pin['icon']-14)<1,pin
            assert pin['dividers']>=4 and pin['handlers']>=12 and pin['intrinsic']>pin['client'],pin
        at('end')
        assert menu.get_by_role('menuitem',name='Recortar',exact=True).locator('kbd').text_content()=='Ctrl+X'
        assert page.evaluate("document.activeElement.getAttribute('aria-label')")== 'Abrir'
        page.keyboard.press('ArrowDown')
        assert page.evaluate("document.activeElement.getAttribute('aria-label')")== 'Abrir ao lado'
        page.keyboard.press('End')
        assert page.evaluate("document.activeElement.getAttribute('aria-label')")== 'Excluir…'
        assert menu.evaluate('(el)=>el.scrollTop>0')
        page.keyboard.press('Home')
        assert page.evaluate("document.activeElement.getAttribute('aria-label')")== 'Abrir'
        page.keyboard.press('Escape');menu.wait_for(state='hidden')
        assert file.evaluate('(el)=>document.activeElement===el')
        page.set_viewport_size({'width':308,'height':278})
        page.locator('html').evaluate("(el)=>el.style.setProperty('--obs-ui-scale','1.5')")
        at('end')
        page.keyboard.press('Escape')
        at('start')
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':850,'height':550})
        device=page.context.new_cdp_session(page)
        device.send('Emulation.setPageScaleFactor',{'pageScaleFactor':1.45})
        page.wait_for_function('visualViewport.scale>1.4')
        at('end')
        page.keyboard.press('Escape')
        device.send('Emulation.setPageScaleFactor',{'pageScaleFactor':1})
        page.get_by_role('button',name='Arquivo',exact=True).click()
        top=page.get_by_role('menu')
        bounds=top.bounding_box()
        assert abs(bounds['width']-252)<1 and bounds['height']<=348 and bounds['x']+bounds['width']<=850 and bounds['y']+bounds['height']<=550,bounds
        assert not errors,errors
        print('PASS: menu portal fixed 252×≤348, 26px rows, sections, unchanged actions, bottom/right/left and narrow zoom, keyboard, compact File, no active-tab purple line')
        browser.close()
if __name__=='__main__':run()

"""Responsive central panel geometry and resize smoke on production assets."""
import os
from playwright.sync_api import sync_playwright
from smoke import served
from workspace import FIXTURE as WORKSPACE

FIXTURE = WORKSPACE.replace('settings:{},bindings:{}', 'settings:{secondarySidebar:true},bindings:{}')
READ = """() => {
 const nodes={top:'.topbar',body:'.body',rail:'.rail',left:'.primary-side',center:'.stage',
              right:'.secondary-side',minimap:'.obscure-minimap-shell',editor:'.editor-split',panel:'.workbench-bottom',divider:'.wb-divider',status:'.statusbar'};
 return Object.fromEntries(Object.entries(nodes).map(([key,selector])=>{
  const node=document.querySelector(selector);
  if(!node)return [key,null];
  const r=node.getBoundingClientRect();
  return [key,{x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom}];
 }));
}"""
def near(a,b,t=2):
    return abs(a-b)<=t

def assert_regions(page,sidebars=True):
    r=page.evaluate(READ)
    assert near(r['top']['bottom'],r['body']['y']) and near(r['body']['bottom'],r['status']['y']),r
    edge=r['minimap']['x'] if r['minimap'] and r['minimap']['width'] else r['center']['right']
    assert near(r['center']['x'],r['panel']['x']) and near(edge,r['panel']['right']),r
    assert near(r['center']['bottom'],r['panel']['bottom']) and near(r['editor']['bottom'],r['panel']['y']),r
    assert near(r['body']['y'],r['center']['y']) and near(r['body']['bottom'],r['center']['bottom']),r
    assert r['panel']['height']<=r['center']['height']*.45+2 and r['editor']['height']>0,r
    assert near(r['divider']['x'],r['panel']['x']) and near(r['divider']['width'],r['panel']['width']),r
    if sidebars:
        assert r['left']['right']<r['center']['x']+1 and r['right']['x']>=r['center']['right']-1,r
        assert near(r['left']['bottom'],r['body']['bottom']) and near(r['right']['bottom'],r['body']['bottom']),r
        assert near(r['left']['y'],r['body']['y']) and near(r['right']['y'],r['body']['y']),r
    return r

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1200,'height':760})
        page.set_default_timeout(7000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator('[data-obscure-ready=true]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.locator('.tree').get_by_role('button',name='alpha.txt',exact=True).click()
        page.get_by_role('tab',name='alpha.txt',exact=True).wait_for()
        page.get_by_role('complementary',name='Barra lateral secundária').wait_for()
        panel=page.get_by_role('region',name='Painel inferior')
        panel.wait_for(state='hidden')
        page.get_by_role('button',name='Alternar painel inferior',exact=True).click()
        panel.wait_for()
        start=assert_regions(page)
        assert 175<=start['panel']['height']<=220,start
        divider=page.get_by_role('separator',name='Altura do painel inferior')
        box=divider.bounding_box()
        x=box['x']+box['width']-8;y=box['y']+box['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,y-260,steps=8);page.mouse.up()
        expanded=assert_regions(page)
        assert expanded['panel']['height']>start['panel']['height']+20,expanded
        divider.focus();page.keyboard.press('Home')
        low=assert_regions(page)
        assert low['panel']['height']<expanded['panel']['height']-30,low
        page.keyboard.press('End')
        assert_regions(page)
        page.set_viewport_size({'width':478,'height':311})
        page.wait_for_function("()=>document.querySelector('.workbench-bottom').getBoundingClientRect().height <= document.querySelector('.stage').getBoundingClientRect().height*.45+2")
        page.wait_for_function("()=>document.querySelector('.stage').getBoundingClientRect().width > 130")
        narrow=assert_regions(page)
        assert narrow['editor']['height']>=30 and narrow['center']['width']>130,narrow
        page.get_by_role('button',name='Alternar barra lateral',exact=True).click()
        page.get_by_role('complementary',name='Barra lateral principal').wait_for(state='hidden')
        wide=assert_regions(page,sidebars=False)
        assert wide['center']['width']>narrow['center']['width'],wide
        panel.get_by_role('button',name='Ocultar painel inferior',exact=True).click()
        panel.wait_for(state='hidden')
        closed=page.evaluate(READ)
        assert closed['editor']['height']>wide['editor']['height'],closed
        page.set_viewport_size({'width':1000,'height':600})
        page.get_by_role('button',name='Visualizar',exact=True).click()
        page.get_by_role('menuitem',name='Layout',exact=True).click()
        prefs=page.get_by_role('dialog',name='Preferências')
        primary=prefs.get_by_role('checkbox',name='Barra lateral principal')
        secondary=prefs.get_by_role('checkbox',name='Barra lateral secundária')
        lower=prefs.get_by_role('checkbox',name='Painel inferior')
        assert not primary.is_checked() and secondary.is_checked() and not lower.is_checked()
        prefs.get_by_role('button',name='Restaurar regiões padrão',exact=True).click()
        assert primary.is_checked() and not secondary.is_checked() and not lower.is_checked()
        prefs.get_by_role('button',name='Fechar preferências',exact=True).click()
        page.get_by_role('complementary',name='Barra lateral principal').wait_for()
        page.get_by_role('complementary',name='Barra lateral secundária').wait_for(state='hidden')
        panel.wait_for(state='hidden')
        assert not errors,errors
        print('PASS: workbench regions, both sidebars clear, central terminal height ≤45%, stable default, full-width pointer/keyboard resizing, narrow viewport, hide panel and sidebar')
        browser.close()

if __name__=='__main__':run()

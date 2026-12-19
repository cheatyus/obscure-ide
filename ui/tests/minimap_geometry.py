"""Compare painted minimap bounds with independently measured visible gutter rows."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const rows=[
 {id:'short',name:'short.js',kind:'file'}, {id:'medium',name:'hundred.js',kind:'file'},
 {id:'wrapped',name:'wrapped.js',kind:'file'}, {id:'long',name:'large.js',kind:'file'},
];
const counts={short:12,medium:100,wrapped:170,long:9007};
const docs=Object.fromEntries(rows.map(({id})=>[id,Array.from({length:counts[id]},(_,i)=>
 id==='wrapped'&&i%4!==0?"const item"+i+" = '"+("word ".repeat(65+(i%7)*18))+"';"
 :"const item"+i+" = "+(i+1)+";"
).join('\n')]));
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
 builtin_theme:()=>ok({}),set_dirty:()=>ok(null),list_plugins:()=>ok([]),
 choose_folder:()=>ok({id:'root',name:'Fixture de minimapa'}),list_folder:()=>ok({items:rows,next_offset:null}),
 read_file:id=>ok({text:docs[id],encoding:'UTF-8',newline:'LF',language:'JavaScript'}),
 workspace_settings:()=>ok({tabSize:2,wordWrap:'on'}),folder_settings:()=>ok({}),
 load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
}};
"""

DATA = r"""() => {
  const rail=document.querySelector('.obscure-minimap');
  const scroll=document.querySelector('.cm-editor .cm-scroller');
  const band=rail?.querySelector('.obscure-minimap-viewport');
  if(!rail || !scroll || !band || !rail.dataset.firstLine) return null;
  const scrollRect=scroll.getBoundingClientRect(), bandRect=band.getBoundingClientRect(), railRect=rail.getBoundingClientRect();
  const scrollScale=scrollRect.height / scroll.offsetHeight;
  // offsetHeight rounds to a whole CSS px; at 125% this can bias a marker
  // near the bottom by >0.25px. The rail has no block-axis borders.
  const cssRailHeight=Number.parseFloat(getComputedStyle(rail).height);
  const railScale=railRect.height / cssRailHeight;
  const clipTop=scrollRect.top+scroll.clientTop*scrollScale;
  const clipBottom=clipTop+scroll.clientHeight*scrollScale;
  const gutters=[...scroll.querySelectorAll('.cm-lineNumbers .cm-gutterElement')].map(element=>{
    const rect=element.getBoundingClientRect();
    return [Number(element.textContent), rect, getComputedStyle(element).visibility];
  }).filter(([line,rect,visibility])=>line>0&&rect.height>0&&visibility!=='hidden'&&rect.bottom>clipTop+.09&&rect.top<clipBottom-.09);
  if(!gutters.length)return null;
  const lines=gutters.map(row=>row[0]), count=Number(rail.dataset.mapLines);
  const first=Number(rail.dataset.firstLine),last=Number(rail.dataset.lastLine);
  const mapTop=Number(rail.dataset.mapTop), mapHeight=Number(rail.dataset.mapHeight);
  const y=(bandRect.top-railRect.top)/railScale, h=bandRect.height/railScale;
  return {first,last,visibleFirst:Math.min(...lines),visibleLast:Math.max(...lines),count,
    mapTop,mapHeight,y,h,scale:railScale, railHeight:rail.clientHeight,maxScroll:scroll.scrollHeight-scroll.clientHeight,
    scrollTop:scroll.scrollTop, pitch:mapHeight/count,
    expectedY:mapTop+(first-1)*mapHeight/count,
    expectedH:(last-first+1)*mapHeight/count};
}"""

def measure(page):
    page.wait_for_function(f"""()=>{{
      const geo=({DATA})();
      return geo&&geo.first===geo.visibleFirst&&geo.last===geo.visibleLast&&
        Math.abs(geo.y-geo.expectedY)<.25&&Math.abs(geo.h-geo.expectedH)<.25&&
        geo.y>=geo.mapTop-.25&&geo.y+geo.h<=geo.mapTop+geo.mapHeight+.25;
    }}""")
    return page.evaluate(DATA)

def test():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":920},device_scale_factor=1.5)
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        minimap=page.get_by_role("scrollbar",name="Minimapa do editor")
        def open_file(name):
            page.get_by_role("button",name=name,exact=True).click()
            expect(page.get_by_role("tab",name=name,exact=True)).to_have_attribute("aria-selected","true")
            expect(minimap).to_be_visible()
        open_file("short.js")
        short=measure(page)
        assert short["count"]==12 and short["first"]==1 and short["last"]==12 and abs(short["h"]-short["mapHeight"])<.25,short
        expect(minimap).to_have_attribute("aria-disabled","true")
        open_file("hundred.js")
        top=measure(page)
        assert top["count"]==100 and top["first"]==1 and 0<top["mapHeight"]<top["railHeight"],top
        minimap.press("PageDown")
        mid=measure(page)
        assert 15<mid["first"]<54 and mid["last"]<99 and 0<mid["h"]<mid["mapHeight"],mid
        if shot:=os.environ.get("OBSCURE_MINIMAP_GEOMETRY_SHOT"):
            page.screenshot(path=shot)
        minimap.press("Home")
        before_click=measure(page)
        assert before_click["last"]<76,before_click
        rect=minimap.bounding_box()
        minimap.click(position={"x":rect["width"]/2,"y":mid["mapTop"]+mid["pitch"]*75})
        click=measure(page)
        assert click["first"]<=76<=click["last"],click
        minimap.press("End")
        end=measure(page)
        assert end["last"]==100 and abs(end["y"]+end["h"]-end["mapTop"]-end["mapHeight"])<.25,end
        print("100-line map",[(result["first"],result["last"],round(result["y"],2),round(result["h"],2))
                              for result in (top,mid,end)])
        open_file("wrapped.js")
        expect(page.locator(".cm-content")).to_have_class(__import__("re").compile("cm-lineWrapping"))
        page.add_style_tag(content=".obscure-editor-layout{zoom:1.25}")
        page.locator(".cm-editor .cm-scroller").evaluate("x=>x.scrollTop=297")
        wrapped=measure(page)
        assert wrapped["scale"]>1.2 and wrapped["scale"]<1.3 and wrapped["last"]-wrapped["first"]<38,wrapped
        minimap.press("End")
        wrapped_end=measure(page)
        assert wrapped_end["last"]==170,wrapped_end
        open_file("large.js")
        minimap.press("Home")
        large=measure(page)
        assert large["first"]==1 and large["count"]==9007 and 0<large["h"]<10,large
        rail=minimap.bounding_box()
        x=rail["x"]+rail["width"]/2
        y=rail["y"]+(large["y"]+large["h"]+5)*large["scale"]
        page.mouse.move(x,y)
        page.mouse.down()
        assert page.locator(".cm-editor .cm-scroller").evaluate("x=>x.scrollTop")==0
        page.mouse.move(x,rail["y"]+rail["height"]*.6,steps=8)
        page.mouse.up()
        dragged=measure(page)
        assert 4000<dragged["first"]<6900,dragged
        assert not errors,errors
        print(f"PASS: short, 100-line top/mid/end, wrapped at 125% CSS zoom, and 9007-line tiny visual band with larger drag hit target; {wrapped['first']}–{wrapped['last']} wrapped, {dragged['first']}–{dragged['last']} dragged")
        browser.close()

if __name__=="__main__":
    test()

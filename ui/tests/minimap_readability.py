"""Compiled minimap check: glyphs, token pixels, accessibility, and bounded long-file work."""
import os
from playwright.sync_api import expect, sync_playwright

from minimap_geometry import measure
from smoke import served


FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const files=[
  {id:'markdown',name:'tokens.md',kind:'file'}, {id:'js',name:'tokens.js',kind:'file'},
  {id:'plain',name:'tokens.txt',kind:'file'}, {id:'large',name:'large-readability.js',kind:'file'},
];
const md=[
  '# Heading Fixture', '[Guia](https://example.invalid/fixture)', 'A plain line below the heading.',
  '```js', 'const color = "blue"; // sample', 'let count = 42; globalThis.MINIMAP_FIXTURE_MUST_NOT_RUN = 1;', '```',
];
const js=[
  'const color = "blue"; // sample',
  'let count = 42;',
  'function cube(x) { return x*x*x; }',
  'const obj = { label: "fixture 🧪" };',
];
const repeat=(lines,n)=>Array.from({length:n}, (_,i)=>lines[i%lines.length]).join('\n');
const docs={markdown:repeat(md,77),js:repeat(js,104),plain:repeat(js,96),
  large:Array.from({length:9007},(_,i)=>'const sample'+i+' = "'+(i%8)+'"; // fixture').join('\n')};
let prefs={version:1,revision:0,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
  builtin_theme:()=>ok({}),set_dirty:()=>ok(null),list_plugins:()=>ok([]),
  choose_folder:()=>ok({id:'mock-root',name:'Minimap readability fixture'}),
  list_folder:()=>ok({items:files,next_offset:null}),
  read_file:id=>ok({text:docs[id],encoding:'UTF-8',newline:'LF',
    language:id==='markdown'?'Markdown':id==='plain'?'Texto':'JavaScript'}),
  workspace_settings:()=>ok({wordWrap:'off',tabSize:2}),folder_settings:()=>ok({}),
  load_preferences:()=>ok(prefs),
  save_preferences:value=>{prefs={...value,revision:prefs.revision+1};return ok(prefs)},
}};

window.minimapPaints=new WeakMap();
const proto=CanvasRenderingContext2D.prototype;
for(const method of ['clearRect','fillText','fillRect']){
  const native=proto[method];
  proto[method]=function(...args){
    if(this.canvas.closest('.obscure-minimap')){
      const previous=window.minimapPaints.get(this.canvas)||{paints:0,text:0,rect:0,styles:{}};
      if(method==='clearRect') window.minimapPaints.set(this.canvas,{paints:previous.paints+1,text:0,rect:0,styles:{}});
      else {
        if(method==='fillText')previous.text++;else previous.rect++;
        const color=String(this.fillStyle);
        previous.styles[color]=(previous.styles[color]||0)+1;
        window.minimapPaints.set(this.canvas,previous);
      }
    }
    return native.apply(this,args);
  };
}
"""


METRICS = r"""rail => {
  const canvas=rail.querySelector('canvas'), ctx=canvas.getContext('2d');
  const stats=window.minimapPaints.get(canvas)||{paints:0,text:0,rect:0,styles:{}};
  const palette=getComputedStyle(document.documentElement);
  const cell=document.createElement('canvas');
  cell.width=cell.height=1;
  const cel=cell.getContext('2d');
  const rgba=value => {
    cel.clearRect(0,0,1,1); cel.fillStyle='#000'; cel.fillStyle=value;
    cel.fillRect(0,0,1,1); return [...cel.getImageData(0,0,1,1).data];
  };
  const bg=rgba(getComputedStyle(rail).backgroundColor);
  const opacity=Number(getComputedStyle(canvas).opacity);
  const luminance=color=>color.slice(0,3).reduce((sum,v,i)=>{
    const x=v/255; return sum+[.2126,.7152,.0722][i]*(x<.04045?x/12.92:((x+.055)/1.055)**2.4);
  },0);
  const contrast=(a,b)=>{const x=luminance(a), y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);};
  const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
  const inks=Object.keys(stats.styles).map(style=>({style,rgb:rgba(style),alpha:0,count:0,lines:{}}));
  const mapTop=Number(rail.dataset.mapTop), mapLines=Number(rail.dataset.mapLines);
  const pitch=Number(rail.dataset.mapHeight)/mapLines;
  for(let i=0;i<pixels.length;i+=4){
    const a=pixels[i+3];
    if(a<40) continue;
    let near, distance=600;
    for(const ink of inks){
      const delta=(ink.rgb[0]-pixels[i])**2+(ink.rgb[1]-pixels[i+1])**2+(ink.rgb[2]-pixels[i+2])**2;
      if(delta<distance){ near=ink; distance=delta; }
    }
    if(near){
      near.count++; near.alpha=Math.max(near.alpha,a);
      if(pitch && mapLines<=200){
        const row=Math.floor(i/4/canvas.width);
        const line=Math.floor(((row+.5)*rail.clientHeight/canvas.height-mapTop)/pitch)+1;
        if(line>0&&line<=mapLines)near.lines[line]=(near.lines[line]||0)+1;
      }
    }
  }
  function source(name){return palette.getPropertyValue(name).trim();}
  return {width:rail.clientWidth, rendering:rail.dataset.mapRendering,
    chromatic:Number(rail.dataset.mapChromatic||0),samples:Number(rail.dataset.mapSamples||0),
    stats, inks:inks.filter(i=>i.count>=3).map(ink=>({
      ...ink, opaqueContrast:contrast(ink.rgb,bg),
      actualContrast:contrast(ink.rgb.map((v,i)=>Math.round(v*ink.alpha/255*opacity + bg[i]*(1-ink.alpha/255*opacity))),bg)
    })),
    swatches:Object.fromEntries(['--syntax-heading','--syntax-link','--syntax-keyword','--syntax-string','--syntax-number']
      .map(key=>[key,rgba(source(key)).slice(0,3)])),
  };
}"""


def test():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox","--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width":1570,"height":920}, device_scale_factor=1.5)
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        rail = page.get_by_role("scrollbar",name="Minimapa do editor")

        def show(name, mode, lines):
            page.evaluate("""() => {
              const canvas=document.querySelector('.obscure-minimap canvas');
              window.beforeMinimap={canvas, paints:window.minimapPaints.get(canvas)?.paints||0};
            }""")
            page.get_by_role("button",name=name,exact=True).click()
            expect(page.get_by_role("tab",name=name,exact=True)).to_have_attribute("aria-selected","true")
            if name.endswith(".md"):
                page.locator(".md-preview").wait_for()
                page.locator(".cm-content").focus()
                page.keyboard.press("Control+Shift+m")
                page.locator(".md-preview").wait_for(state="hidden")
            expect(rail).to_be_visible()
            expect(rail).to_have_attribute("data-map-lines",str(lines))
            expect(rail).to_have_attribute("data-map-rendering",mode)
            page.wait_for_function("""() => {
              const c=document.querySelector('.obscure-minimap canvas'), old=window.beforeMinimap;
              return (window.minimapPaints.get(c)?.paints||0) > (c===old.canvas ? old.paints : 0);
            }""")
            return rail.evaluate(METRICS)

        md = show("tokens.md", "glyphs", 77)
        assert md["width"] > 108 and md["stats"]["text"] > 80, md
        assert md["chromatic"] >= 2, md
        assert len([ink for ink in md["inks"] if ink["count"] >= 12 and ink["opaqueContrast"] >= 4.5]) >= 3, md
        # Compare foreground pixels per group of Markdown syntax, not only the document histogram.
        heading = [ink for ink in md["inks"] if ink["lines"].get("1",0) > 2]
        link = [ink for ink in md["inks"] if ink["lines"].get("2",0) > 2]
        fence_body = [ink for ink in md["inks"] if ink["lines"].get("5",0) > 2]
        assert heading and link and fence_body, md
        assert max(heading,key=lambda ink:ink["lines"]["1"])["style"] != max(link,key=lambda ink:ink["lines"]["2"])["style"],md
        top = measure(page)
        page.locator(".cm-editor .cm-scroller").evaluate(
            "el => el.scrollTop=(el.scrollHeight-el.clientHeight)/2")
        mid = measure(page)
        rail.press("End")
        end = measure(page)
        assert top["first"] == 1 < mid["first"] < end["first"] and end["last"] == 77, (top,mid,end)
        assert all(geo["mapTop"] <= geo["y"]+.25 <= geo["mapTop"]+geo["mapHeight"]+.25 for geo in (top,mid,end))

        js = show("tokens.js", "glyphs", 104)
        assert js["stats"]["text"] > 80 and js["chromatic"] >= 3, js
        assert len([ink for ink in js["inks"] if ink["count"] >= 12 and ink["opaqueContrast"] >= 4.5]) >= 3, js
        paints_before_theme = js["stats"]["paints"]
        page.get_by_role("button",name="Configurações",exact=True).last.click()
        page.get_by_role("button",name="Temas",exact=True).click()
        page.get_by_role("button",name="Light Modern",exact=True).click()
        page.locator("html[data-theme=light]").wait_for()
        page.get_by_role("button",name="Fechar preferências").click()
        page.wait_for_function("""n => {
          const canvas=document.querySelector('.obscure-minimap canvas');
          return (window.minimapPaints.get(canvas)?.paints || 0)>n;
        }""",arg=paints_before_theme)
        light = rail.evaluate(METRICS)
        assert light["chromatic"] >= 3, light
        assert len([ink for ink in light["inks"] if ink["count"] >= 12 and ink["opaqueContrast"] >= 4.496]) >= 3, light

        plain = show("tokens.txt", "glyphs", 96)
        assert plain["chromatic"] == 0 and len(plain["inks"]) == 1, plain

        large = show("large-readability.js", "marks", 9007)
        assert 0 < large["stats"]["rect"] < 7500 and large["stats"]["text"] == 0, large
        if large["samples"]:
            assert large["samples"] <= 680, large
        rail.press("Home")
        first = measure(page)
        assert first["first"] == 1 and first["count"] == 9007, first
        paints = rail.locator("canvas").evaluate("el => window.minimapPaints.get(el).paints")
        bitmap = rail.locator("canvas").evaluate("el => el.toDataURL()")
        rail.press("End")
        last = measure(page)
        assert last["last"] == 9007 and last["first"] > 8800, last
        # Scroll moves the logical thumb only, not the painted large document.
        assert rail.locator("canvas").evaluate("el => el.toDataURL()") == bitmap
        assert rail.locator("canvas").evaluate("el => window.minimapPaints.get(el).paints") == paints
        assert page.evaluate("() => typeof globalThis.MINIMAP_FIXTURE_MUST_NOT_RUN") == "undefined"
        assert not errors, errors
        print("PASS: wider minimap, actual Markdown and JS token glyph pixels in dark/light, plaintext fallback, top/mid/end, bounded 9,007-line marks")
        print("CSS width",md["width"],"Markdown/JS category counts",md["chromatic"],js["chromatic"],
              "large draw calls",large["stats"]["rect"],"large rows",large["samples"])
        browser.close()


if __name__=="__main__":
    test()

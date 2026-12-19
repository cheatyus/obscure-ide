"""Exercise the real editor selection, independent shapes, Ctrl+F, and focus."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served
from themes import fixture

FIXTURE = fixture + r"""
window.pywebview.api.workspace_settings=()=>ok({wordWrap:'on'});
window.pywebview.api.folder_settings=()=>ok({});
window.pywebview.api.read_file=()=>ok({text:[
  'const a = 1;', '', '  a = 2;', '// xyz '.repeat(40)+'end', 'tail',
].join('\n'),encoding:'UTF-8',newline:'LF',language:'JavaScript'});
"""

# Use the DOM's *text node* rectangles as an independent oracle. Check paint
# at row centers, including the empty row and wrap edges, not implementation classes alone.
GEOMETRY = """() => {
 const rows=[...document.querySelectorAll('.cm-content .cm-line')];
 const marks=[...document.querySelectorAll('.cm-selectionBackground')].map(n=>n.getBoundingClientRect());
 const one=rows[0], firstNode=one.firstChild; const probe=document.createRange();
 const text=firstNode.nodeType===3?firstNode:firstNode.firstChild;
 probe.setStart(text,0);probe.setEnd(text,1);const ch=probe.getBoundingClientRect().width;
 const data=rows.map((row,index)=>{
   const expected=new Map();
   const add=(key,l,r)=>{let seg=expected.get(key);if(seg){seg[0]=Math.min(l,seg[0]);seg[1]=Math.max(r,seg[1]);}else expected.set(key,[l,r]);};
   const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT);
   for(let n;n=walker.nextNode();){
     probe.selectNodeContents(n);
     for(const rect of probe.getClientRects()) if(rect.width>0) add(Math.round((rect.top+rect.bottom)/2),rect.left,rect.right);
   }
   if(!expected.size) {const box=row.getBoundingClientRect(); const rr=document.createRange();rr.setStart(text,0);rr.collapse(true);const left=rr.getBoundingClientRect().left;add(Math.round((box.top+box.bottom)/2),left,left);}
   return [...expected].map(([y,[l,r]],j)=>{
     const selected=marks.filter(m=>m.top<=y && m.bottom>=y);
     const lo=Math.min(...selected.map(m=>m.left)),hi=Math.max(...selected.map(m=>m.right));
     const atBreak=(index<rows.length-1 && j===expected.size-1);
     return {index,j,l,r,lo,hi,atBreak,ch,excess:hi-r,uncovered:r-hi,noMark:!selected.length};
   });
 });return data.flat();
}"""
SEAMS = """() => {
 const nodes=[...document.querySelectorAll('.cm-selectionBackground')];
 const rows=nodes.map(node=>node.getBoundingClientRect()).sort((a,b)=>a.top-b.top||a.left-b.left);
 const joins=[];
 for(let i=1;i<rows.length;i++){
   const before=rows[i-1], after=rows[i];
   if(after.top-before.top<2 || Math.min(after.right,before.right)-Math.max(after.left,before.left)<2)continue;
   joins.push(after.top-before.bottom);
 }
 return {joins,rounded:nodes.some(node=>getComputedStyle(node).borderRadius!=='0px')};
}"""

def run():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1024,"height":760},device_scale_factor=1.5)
        page.set_default_timeout(6000);page.add_init_script(FIXTURE);page.goto(url)
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="sample.js",exact=True).click()
        cm=page.locator(".cm-content"); cm.wait_for();cm.focus()
        page.wait_for_function("() => document.fonts.status==='loaded'")
        page.keyboard.press("Control+a")
        page.wait_for_function("() => getSelection().toString().includes('tail') && document.querySelector('.cm-selectionBackground')")
        def check():
            g=page.evaluate(GEOMETRY)
            assert len([x for x in g if x['index']==3])>1,g
            for x in g:
                assert not x['noMark'] and x['uncovered']<=1.3, x
                assert x['excess']<=(1.6*x['ch'] if x['atBreak'] else 1.5),x
                if x['index']==1: assert .55*x['ch'] < x['hi']-x['lo'] < 1.6*x['ch'],x
                if x['index']<3 and x['index']!=1: assert abs(x['lo']-x['l']) < 1.4,x
            seams=page.evaluate(SEAMS)
            assert len(seams["joins"])>=4 and max(map(abs,seams["joins"]))<=.12 and not seams["rounded"],seams
            return len(g)
        initial=check()
        for z in [1.25, 1.5, 1]:
            cm.evaluate("(x,z)=>x.closest('.obscure-editor-layout').style.zoom=z",z)
            try: page.wait_for_function(f"""()=>{{
                const shape=({GEOMETRY})(), seams=({SEAMS})();
                return shape.every(x=>!x.noMark && x.uncovered<=1.3 && x.excess<=(x.atBreak ? 1.6*x.ch : 1.5))
                  && seams.joins.length>=4 && seams.joins.every(x=>Math.abs(x)<=.12);
            }}""")
            except Exception as err: raise AssertionError((z,page.evaluate(GEOMETRY))) from err
            check()
            if z==1.25 and (shot:=os.environ.get("OBSCURE_SELECTION_SHOT")):
                box=cm.locator(".cm-line").first.bounding_box()
                page.screenshot(path=shot,clip={"x":box["x"],"y":box["y"]-5,
                                                "width":min(470,box["width"]),"height":206})
        # Refocus lost to a native-like toolbar button: same range, inactive color.
        mark=page.locator('.cm-selectionBackground').first
        color=lambda node:node.evaluate('x=>getComputedStyle(x).backgroundColor')
        current=color(mark)
        page.get_by_role('button',name='Configurações',exact=True).last.focus()
        page.wait_for_function("() => !document.querySelector('.cm-focused')")
        assert color(mark)!=current
        cm.focus();page.keyboard.press('Control+Home');page.keyboard.press('Shift+ArrowRight')
        page.wait_for_function("() => getSelection().toString()==='c'")
        page.wait_for_function("() => document.querySelectorAll('.cm-selectionBackground').length===1")
        cm.press('Control+f');field=page.locator('input[name=search]');field.fill('a')
        field.press('Enter')
        yes=page.locator('.cm-searchMatch-selected').first
        other=page.locator('.cm-searchMatch:not(.cm-searchMatch-selected)').first
        expect(yes).to_be_visible();expect(other).to_be_visible()
        assert color(yes)!=color(other) and color(yes)!=current and color(other)!=current
        page.locator('.cm-search button[name=select]').click()
        page.keyboard.press('Escape');expect(field).to_be_hidden()
        cm.focus()
        page.wait_for_function("() => document.querySelectorAll('.cm-selectionBackground').length===3")
        page.keyboard.type('Z')
        expect(page.locator('.cm-line').first).to_contain_text('const Z')
        expect(page.locator('.cm-line').last).to_contain_text('tZil')
        expect(page.locator('.cm-selectionLayer .cm-cursor-secondary')).to_have_count(2)
        # A real Chromium IME composition follows the native primary caret.
        cm.press('Control+End')
        cdp=page.context.new_cdp_session(page)
        cdp.send('Input.imeSetComposition',{'text':'界','selectionStart':1,'selectionEnd':1})
        cdp.send('Input.insertText',{'text':'世界'})
        expect(page.locator('.cm-line').last).to_contain_text('tZil世界')
        # A contiguous logical selection can leave an unselected *visual* gap
        # at a bidi boundary. Compare actual browser glyph ranges, independently
        # of the custom layer; the gap must stay unpainted.
        bidi=browser.new_page(viewport={"width":1050,"height":680},device_scale_factor=1.5)
        bidi.add_init_script(FIXTURE+"""window.pywebview.api.read_file=()=>ok({
          text:'// ab אבגד cd',encoding:'UTF-8',newline:'LF',language:'JavaScript'});""")
        bidi.goto(url)
        bidi.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        bidi.get_by_role("button",name="sample.js",exact=True).click()
        content=bidi.locator(".cm-content")
        content.focus()
        source_selection="""element=>{
          const tree=document.createTreeWalker(element.querySelector('.cm-line'),NodeFilter.SHOW_TEXT);
          let offset=0,from,to;
          for(let node;node=tree.nextNode();offset+=node.length){
            if(!from&&offset+node.length>4)from=[node,4-offset];
            if(!to&&offset+node.length>=8)to=[node,8-offset];
          }
          const range=document.createRange();range.setStart(...from);range.setEnd(...to);
          const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
        }"""
        for zoom in [1,1.25,1.5]:
            content.evaluate("(x,z)=>x.closest('.obscure-editor-layout').style.zoom=z",zoom)
            content.evaluate(source_selection)
            bidi.wait_for_function("()=>getSelection().toString()==='b אב' && document.querySelectorAll('.cm-selectionBackground').length>=2")
            assert bidi.evaluate("""()=>{
              const sorted=[...getSelection().getRangeAt(0).getClientRects()].sort((a,b)=>a.left-b.left);
              const overlay=[...document.querySelectorAll('.cm-selectionBackground')].map(x=>x.getBoundingClientRect());
              const gaps=sorted.slice(1).flatMap((current,index)=>current.left-sorted[index].right>3
                ? [(current.left+sorted[index].right)/2]:[]);
              return gaps.length>0&&gaps.every(x=>!overlay.some(mark=>mark.left<=x&&x<mark.right));
            }"""), zoom
        bidi.close()
        # Fresh fixture, real virtualized viewport moved into a 9000-line file.
        virtual=browser.new_page(viewport={"width":960,"height":700})
        virtual.add_init_script(FIXTURE+r'''window.pywebview.api.read_file=()=>ok({text:Array.from({length:9000},(_,i)=>'// row '+i).join('\n'),encoding:'UTF-8',newline:'LF',language:'JavaScript'});''')
        virtual.goto(url)
        virtual.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        virtual.get_by_role("button",name="sample.js",exact=True).click()
        virtual.locator(".cm-content").press("Control+a")
        virtual.locator(".cm-scroller").evaluate("x=>x.scrollTop=x.scrollHeight/2")
        virtual.wait_for_function("""() => {
          const scroller=document.querySelector('.cm-scroller').getBoundingClientRect();
          return [...document.querySelectorAll('.cm-line')].some(line=>{
            const r=line.getBoundingClientRect(), n=Number(line.textContent.split(' ').pop());
            return n>4000 && n<5000 && r.top>=scroller.top && r.bottom<=scroller.bottom;
          }) && !!document.querySelector('.cm-selectionBackground');
        }""")
        count=virtual.locator(".cm-selectionBackground").count()
        assert 0<count<250, count
        for box in virtual.locator('.cm-selectionBackground').evaluate_all('els=>els.map(x=>x.getBoundingClientRect().width)'):
            assert 0<box<220,box
        virtual.close()
        print(f'PASS: {initial} visual rows without seams at 100/125/150%; bidi gap unpainted; newline cells, Find, multicaret, IME and 9000-line viewport retained.')
        browser.close()
if __name__=='__main__':run()

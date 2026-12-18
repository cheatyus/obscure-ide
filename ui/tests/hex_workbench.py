"""Pure fixture exercise of the minified HexViewer; the host backend has its own tests."""
import os
from playwright.sync_api import sync_playwright
from smoke import served

FIXTURE=r"""
const rows=[{id:'d',name:'test.bin',kind:'file'},{id:'e',name:'empty.bin',kind:'file'}];
const ok=data=>Promise.resolve({ok:true,data}), err=error=>Promise.resolve({ok:false,error});
const sample = new Uint8Array(5150).fill(46);
sample[0]=0;
sample.set(new TextEncoder().encode('ABé'),4094);
sample.set(new TextEncoder().encode('AB'),4900);
const data={d:sample,e:new Uint8Array(0)};
const hex=u=>[...u].map(b=>b.toString(16).padStart(2,'0')).join('');
window.calls=[];
window.copied='';
Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>{window.copied=value}}});
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
choose_folder:()=>ok({id:'ws',name:'Hex Fixture'}),list_folder:()=>ok({items:rows,next_offset:null}),
read_file:()=>err('Binário'),
read_hex:(id,offset)=>ok({size:data[id].length,offset,hex:hex(data[id].slice(offset,offset+4096)),next_offset:offset+4096<data[id].length?offset+4096:null}),
find_bytes:(id,query,mode,offset,direction)=>{
 window.calls.push([query,mode,offset,direction]);
 const hay=hex(data[id]), needle=mode==='hex'?query.toLowerCase():hex(new TextEncoder().encode(query));
 if(direction==='next'&&offset===0&&needle.startsWith('4142'))
  return ok({offset:null,length:needle.length/2,next_offset:3000,scanned:3000});
 for(let i=offset; i>=0&&i<data[id].length; i+=direction==='next'?1:-1)
  if(hay.startsWith(needle,i*2))return ok({offset:i,length:needle.length/2,next_offset:null,scanned:1});
 return ok({offset:null,length:needle.length/2,next_offset:null,scanned:hay.length/2});
}}};
"""
def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
        page=browser.new_page(viewport={'width':1180,'height':760})
        page.set_default_timeout(8000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator('body[data-obscure-ready=true]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        page.get_by_role('button',name='test.bin',exact=True).click()
        viewer=page.get_by_role('region',name='Visualizador hexadecimal')
        query=viewer.get_by_role('textbox',name='Buscar bytes')
        jump=viewer.get_by_role('textbox',name='Offset',exact=True)
        jump_button=viewer.get_by_role('button',name='Ir ao offset')
        next_match=viewer.get_by_role('button',name='Próxima ocorrência',exact=True)
        prev_match=viewer.get_by_role('button',name='Ocorrência anterior',exact=True)
        def selected(offset, representation):
            return viewer.locator(f'[data-byte-offset="{offset}"][data-representation="{representation}"].selected')
        def caret(label):
            viewer.get_by_label('Seleção hexadecimal').get_by_text(label,exact=True).wait_for()
        viewer.locator('tbody').get_by_text('0x00000000',exact=True).wait_for()
        viewer.locator('[data-byte-offset="0"][data-representation="ascii"]').click()
        selected(0,'hex').wait_for();selected(0,'ascii').wait_for();caret('0x00000000')
        assert viewer.get_by_label('Seleção hexadecimal').get_by_text('0x00',exact=True).is_visible()
        jump.fill('0x2000');jump_button.click()
        viewer.get_by_role('alert').get_by_text('Offset fora do arquivo.',exact=False).wait_for()
        viewer.get_by_label('Base do offset').select_option('10')
        jump.fill('4096');jump_button.click();caret('0x00001000')
        selected(4096,'hex').wait_for();selected(4096,'ascii').wait_for()
        viewer.get_by_role('button',name='Página anterior de bytes').click();caret('0x00000000')
        query.fill('ABé');next_match.click();caret('0x00000FFE')
        selected(4094,'hex').wait_for();selected(4094,'ascii').wait_for()
        assert page.evaluate("window.calls.slice(-2).map(i=>i[2])")==[0,3000]
        viewer.get_by_role('button',name='Copiar hex',exact=True).click()
        page.wait_for_function("window.copied==='41 42 C3 A9'")
        viewer.get_by_role('button',name='Copiar texto',exact=True).click()
        page.wait_for_function("window.copied==='ABé'")
        viewer.get_by_label('Modo de busca').select_option('hex')
        query.fill('4');next_match.click()
        viewer.get_by_role('alert').get_by_text('pares hexadecimais completos',exact=False).wait_for()
        query.fill('41 42');next_match.click();caret('0x00000FFE')
        next_match.click();caret('0x00001324')
        selected(4900,'hex').wait_for()
        selected(4900,'ascii').wait_for()
        prev_match.click();caret('0x00000FFE')
        assert not errors,errors
        wanted=os.environ.get('OBSCURE_HEX_SHOT')
        if wanted: page.screenshot(path=wanted)
        page.get_by_role('button',name='empty.bin',exact=True).click()
        viewer.get_by_text('Arquivo vazio.',exact=True).wait_for()
        assert viewer.get_by_role('button',name='Próxima ocorrência',exact=True).is_disabled()
        print('PASS: empty file and zero bytes, dual selection, hex/decimal validation, UTF-8 match across page, continuation, clipboard, next/prev')
        browser.close()

if __name__=='__main__': test()

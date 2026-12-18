"""Smoke views with synthetic file names and no real filesystem bridge."""
import base64
import os
import struct
import zlib
from playwright.sync_api import sync_playwright
from smoke import served

def png_fixture():
    pack=lambda format,*values:struct.pack('>'+format,*values)
    def chunk(label,data):
        return pack('I',len(data))+label+data+pack('I',zlib.crc32(label+data))
    raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',pack('IIBBBBB',3,2,8,2,0,0,0))
    raw+=chunk(b'IDAT',zlib.compress((b'\0'+b'\x1e\x78\xb0'*3)*2))+chunk(b'IEND',b'')
    return base64.b64encode(raw).decode()

fixture=r"""
const rows = [
{id:'a',name:'.env',kind:'file'},{id:'b',name:'.gitignore',kind:'file'},
{id:'c',name:'.firebase',kind:'dir'},{id:'d',name:'App.tsx',kind:'file'},
{id:'e',name:'Game.cs',kind:'file'},{id:'f',name:'image.png',kind:'file'},
{id:'g',name:'data.bin',kind:'file'},{id:'h',name:'code.rs',kind:'file'}
];
const ok=data=>Promise.resolve({ok:true,data}), err=error=>Promise.resolve({ok:false,error});
const bytes = '4F425343555245'+'000000000000000000'.repeat(450)+'41'.repeat(70);
window.pywebview={api:{builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:x=>{window.dirty=x;return ok(null)},
choose_folder:()=>ok({id:'ws',name:'Sample Project'}),list_folder:()=>ok({items:rows,next_offset:null}),
read_file:id=>id==='g'?err('Somente arquivos de texto.'):ok({text:'DEMO=true',language:'Texto',encoding:'UTF-8',newline:'LF'}),
read_image:id=>id==='f'?ok({mime:'image/png',base64:'FIXTURE_PNG',width:3,height:2}):err('PNG inválido'),
read_hex:(id,offset)=>ok({size:bytes.length/2,offset,hex:bytes.slice(offset*2,(offset+4096)*2),next_offset:offset+4096<bytes.length/2?offset+4096:null})}};
""".replace('FIXTURE_PNG',png_fixture())

def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
        page=browser.new_page(viewport={'width':1180,'height':760})
        errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.add_init_script(fixture);page.goto(url)
        page.locator('body[data-obscure-ready="true"]').wait_for()
        page.get_by_role('button',name='Abrir pasta',exact=True).first.click()
        types={'.env':'Variáveis de ambiente','.gitignore':'Configuração Git','.firebase':'Pasta Firebase','App.tsx':'React TypeScript','Game.cs':'C#','image.png':'Imagem PNG','data.bin':'Arquivo','code.rs':'Rust'}
        for name,kind in types.items():
            row=page.get_by_role('button',name=name,exact=True)
            assert row.locator('[data-file-type]').get_attribute('data-file-type')==kind
        page.get_by_role('button',name='image.png',exact=True).click()
        page.wait_for_function("document.querySelector('.image-stage img')?.naturalWidth===3")
        assert page.get_by_role('button',name='Salvar arquivo',exact=True).count()==0
        page.get_by_role('button',name='Visualizar bytes em hexadecimal',exact=True).click()
        page.locator('.hex-grid tbody').get_by_text('0x00000000',exact=True).wait_for()
        page.get_by_role('button',name='Voltar à visualização normal',exact=True).click()
        page.wait_for_function("document.querySelector('.image-stage img')?.naturalHeight===2")
        page.get_by_role('button',name='data.bin',exact=True).click()
        page.locator('.hex-grid tbody').get_by_text('0x00000000',exact=True).wait_for()
        page.get_by_role('button',name='Próxima página de bytes',exact=True).click()
        page.locator('.hex-grid tbody').get_by_text('0x00001000',exact=True).wait_for()
        page.get_by_role('button',name='Página anterior de bytes',exact=True).click()
        page.locator('.hex-grid tbody').get_by_text('0x00000000',exact=True).wait_for()
        page.get_by_role('button',name='.env',exact=True).click()
        page.locator('.cm-content').click();page.keyboard.press('Control+End');page.keyboard.type(' NEW')
        page.wait_for_function('window.dirty===true')
        page.get_by_role('button',name='Visualizar bytes em hexadecimal',exact=True).click()
        page.locator('.hex-grid').wait_for()
        page.get_by_role('button',name='Voltar à visualização normal',exact=True).click()
        assert 'NEW' in page.locator('.cm-content').inner_text()
        assert not errors, errors
        print('PASS: visible dotfiles and typed icons, PNG-only preview, binary hex fallback and page navigation, draft preservation')
        browser.close()
if __name__=='__main__':test()

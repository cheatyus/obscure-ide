"""Compiled panel/viewer locale smoke. Every bridge method is synthetic; no process is launched."""
import json
import os

from playwright.sync_api import expect, sync_playwright
from smoke import served
from viewers import png_fixture


FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const fail=error=>Promise.resolve({ok:false,error});
const files=[{id:'md',name:'caderno-Ж.md',kind:'file'},
             {id:'png',name:'source-Ж.png',kind:'file'},
             {id:'bin',name:'blob-Ж.bin',kind:'file'}];
const docs=`## My original Markdown

[Original link](https://example.invalid/fixture)

Una nota[^a].

[^a]: Original footnote.`;
const bytes='DEAD00F1';
const settings=__LOCALE__ ? {locale:__LOCALE__} : {};
let prefs={version:1,revision:0,activeProfile:'Padrão',profiles:{'Padrão':{settings,bindings:{}}}};
window.actionCalls=[];
window.pywebview={api:{
  builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
  choose_folder:()=>ok({id:'root',name:'ROOT-Ж'}),list_folder:()=>ok({items:files,next_offset:null}),
  workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
  read_file:id=>id==='md'?ok({text:docs,language:'Markdown',encoding:'UTF-8',newline:'LF'}):fail('Fixture binary'),
  read_image:()=>ok({mime:'image/png',base64:'__PNG__',width:3,height:2}),
  read_hex:(id,offset)=>ok({size:4,offset,hex:bytes.slice(offset*2),next_offset:null}),
  find_bytes:()=>{window.actionCalls.push(['find']);return ok({offset:null,length:1,next_offset:null,scanned:4})},
  session_profiles:()=>ok([{id:'cmd',label:'Prompt de Comando',available:true,kind:'terminal'}]),
  session_start:(profile,folder)=>{window.actionCalls.push(['start',profile,folder]);return ok({
    id:'fake-session',profile,label:'Prompt de Comando',kind:'terminal',folder:'ROOT-Ж',transport:'pipes',
  })},
  session_poll:(id,after)=>ok({chunks:after?[]:[{seq:1,stream:'stdout',text:'Unchanged fixture output Ж — echo'}],
    next_cursor:1,running:true,has_more:false,exit_code:null,dropped:false,ports:[]}),
  session_input:(id,text)=>{window.actionCalls.push(['input',id,text]);return ok({written:text.length})},
  load_preferences:()=>ok(prefs),save_preferences:(x,rev)=>{prefs={...x,revision:rev+1};return ok(prefs)},
}};
"""


EXPECTED = {
    None: ("pt-BR", "Terminal", "Nova sessão", "Comando da sessão", "Prévia Markdown",
           "Visualizador de imagem", "Visualizador hexadecimal", "Modo de busca", "Buscar bytes",
           "Digite pares hexadecimais completos", "Notas de rodapé"),
    "en": ("en", "Terminal", "New session", "Session command", "Markdown preview",
           "Image viewer", "Hex viewer", "Search mode", "Search bytes",
           "Enter complete hexadecimal pairs", "Footnotes"),
    "fr": ("fr", "Terminal", "Nouvelle session", "Commande de la session", "Aperçu Markdown",
           "Visionneuse d’images", "Visionneuse hexadécimale", "Mode de recherche", "Rechercher des octets",
           "Saisissez des paires hexadécimales complètes", "Notes de bas de page"),
    "it": ("it", "Terminale", "Nuova sessione", "Comando della sessione", "Anteprima Markdown",
           "Visualizzatore di immagini", "Visualizzatore esadecimale", "Modalità di ricerca", "Cerca byte",
           "Inserisci coppie esadecimali complete", "Note a piè di pagina"),
    "ru": ("ru", "Терминал", "Новый сеанс", "Команда сеанса", "Предпросмотр Markdown",
           "Просмотр изображений", "Просмотр в шестнадцатеричном виде", "Режим поиска", "Искать байты",
           "Введите полные пары шестнадцатеричных цифр", "Сноски"),
    "xx-invalid": ("pt-BR", "Terminal", "Nova sessão", "Comando da sessão", "Prévia Markdown",
                   "Visualizador de imagem", "Visualizador hexadecimal", "Modo de busca", "Buscar bytes",
                   "Digite pares hexadecimais completos", "Notas de rodapé"),
}


def test():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        for requested, labels in EXPECTED.items():
            (lang, terminal, new_session, console, preview, image, hex_view,
             mode, search, invalid, footnotes) = labels
            page = browser.new_page(viewport={"width":1460,"height":840})
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(FIXTURE.replace("__LOCALE__",json.dumps(requested)).replace("__PNG__",png_fixture()))
            page.goto(url)
            page.locator("html[data-obscure-preferences=true]").wait_for()
            expect(page.locator("html")).to_have_attribute("lang", lang)
            assert page.evaluate("window.actionCalls.length") == 0
            page.keyboard.press("Control+Shift+o")
            page.get_by_role("button",name="caderno-Ж.md",exact=True).click()
            markdown = page.locator(".md-preview")
            expect(markdown).to_have_attribute("aria-label",preview)
            expect(markdown.get_by_role("heading",name="My original Markdown",exact=True)).to_be_visible()
            expect(markdown.locator("h2#footnote-label")).to_have_text(footnotes)
            assert markdown.get_by_role("link").count() == 0

            page.get_by_role("button",name="source-Ж.png",exact=True).click()
            pic = page.get_by_role("region",name=image)
            page.wait_for_function("() => document.querySelector('.image-stage img')?.naturalWidth === 3")
            expect(pic.get_by_role("img")).to_have_attribute("alt","source-Ж.png")

            page.get_by_role("button",name="blob-Ж.bin",exact=True).click()
            binary = page.get_by_role("region",name=hex_view)
            binary.locator(".hex-grid tbody").get_by_text("0x00000000",exact=True).wait_for()
            binary.get_by_role("combobox",name=mode).select_option("hex")
            needle = binary.get_by_role("textbox",name=search)
            needle.fill("GG")
            needle.press("Enter")
            expect(binary.get_by_role("alert")).to_contain_text(invalid)
            assert page.evaluate("window.actionCalls.length") == 0

            page.keyboard.press("Control+j")
            panel = page.locator(".workbench-bottom")
            panel.get_by_role("tab",name=terminal,exact=True).click()
            panel.get_by_role("button",name=new_session,exact=True).click()
            command = panel.get_by_role("textbox",name=console)
            expect(panel.locator(".wb-log")).to_contain_text("Unchanged fixture output Ж — echo")
            original = "echo %TEMP% && REM fixture-Ж"
            command.fill(original)
            command.press("Enter")
            page.wait_for_function("() => window.actionCalls.length===2")
            assert page.evaluate("window.actionCalls") == [["start","cmd","root"],["input","fake-session",original]]
            assert not errors, errors
            page.close()
        browser.close()
        print("PASS: PT default and invalid fallback; EN/RU/IT/FR terminal, Markdown, PNG, hex; unchanged file names/output/commands")


if __name__ == "__main__":
    test()

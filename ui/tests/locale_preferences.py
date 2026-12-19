"""Live language selector, profile switching, true reload and intact user content."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const doc={id:'doc',name:'Salvar',kind:'file'};
const source='Configurações\nArquivo\nconteúdo escrito pelo usuário';
const defaultStore={version:1,revision:0,activeProfile:'Padrão',profiles:{'Padrão':{settings:{}},'Arquivo':{settings:{locale:'fr'}}}};
let prefs=JSON.parse(localStorage.getItem('test-preferences')||'null')||defaultStore;
window.pywebview={api:{
  load_preferences:()=>ok(prefs),
  save_preferences:(data,revision)=>{
    if(revision!==prefs.revision)return Promise.resolve({ok:false,error:'Revisão incompatível.'});
    prefs={...data,revision:prefs.revision+1};
    localStorage.setItem('test-preferences',JSON.stringify(prefs));
    return ok(prefs);
  },
  builtin_theme:()=>ok({}),list_plugins:()=>ok([]),
  set_dirty:value=>{window.fixtureDirty=value;return ok(true)},
  choose_folder:()=>ok({id:'workspace',name:'Arquivo'}),
  list_folder:()=>ok({items:[doc],next_offset:null}),
  read_file:()=>ok({text:source,language:'Texto',encoding:'UTF-8',newline:'LF'}),
}};
"""
LOCALES = {
    "pt-BR": ("Arquivo", "Configurações", "Preferências", "Idioma da interface", "Perfis"),
    "en": ("File", "Settings", "Preferences", "Interface language", "Profiles"),
    "fr": ("Fichier", "Paramètres", "Préférences", "Langue de l’interface", "Profils"),
    "it": ("File", "Impostazioni", "Preferenze", "Lingua dell’interfaccia", "Profili"),
    "ru": ("Файл", "Настройки", "Параметры", "Язык интерфейса", "Профили"),
}

def test():
    with served() as url, sync_playwright() as runner:
        browser=runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                       args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1280,"height":850},reduced_motion="reduce")
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator("[data-obscure-preferences=true]").wait_for()
        expect(page.locator("html")).to_have_attribute("lang","pt-BR")
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="Salvar",exact=True).first.click()
        editor=page.locator(".cm-content")
        editor.click();page.keyboard.press("Control+End");page.keyboard.type(" ++")
        page.wait_for_function("() => window.fixtureDirty===true")
        page.get_by_role("button",name="Configurações",exact=True).last.click()
        dialog=page.locator("dialog.obs-preferences")
        selector=dialog.locator("#pref-language")
        nav=dialog.locator("nav")
        expect(selector).to_be_enabled()
        assert [selected.inner_text() for selected in selector.locator("option").all()]==["Português (Brasil)","English","Русский","Italiano","Français"]
        initial_editor=editor.element_handle()
        for locale,(menu,settings,header,label,_profiles) in LOCALES.items():
            selector.select_option(locale)
            expect(page.locator("html")).to_have_attribute("lang",locale)
            expect(selector).to_have_attribute("aria-label",label)
            expect(dialog.locator("#pref-title")).to_have_text(header)
            expect(dialog.locator("h2")).to_have_text(settings)
            expect(page.locator(".topbar .menus button").first).to_have_text(menu)
            # User-entered document contents and file names are not localization keys.
            expect(page.locator(".tree-item").filter(has_text="Salvar")).to_be_visible()
            assert "Configurações\nArquivo\nconteúdo escrito pelo usuário ++" in editor.inner_text()
            assert initial_editor.evaluate("(el)=>el.isConnected")
            assert page.evaluate("() => window.fixtureDirty===true")
        nav.get_by_role("button",name="Профили",exact=True).click()
        dialog.get_by_role("button",name="Arquivo",exact=True).click()
        expect(page.locator("html")).to_have_attribute("lang","fr")
        expect(nav.get_by_role("button",name="Profils",exact=True)).to_be_visible()
        nav.get_by_role("button",name="Paramètres",exact=True).click()
        expect(selector).to_have_value("fr")
        selector.select_option("it")
        page.wait_for_function("() => JSON.parse(localStorage.getItem('test-preferences')).profiles.Arquivo.settings.locale==='it'")
        page.reload()
        expect(page.locator("html")).to_have_attribute("lang","it")
        page.get_by_role("button",name="Impostazioni",exact=True).last.click()
        expect(page.locator("#pref-language")).to_have_value("it")
        print("PASS: five live languages, preference labels and menus, untouched filename/code/dirty state, per-profile language and reload.")
        browser.close()

if __name__=="__main__":
    test()

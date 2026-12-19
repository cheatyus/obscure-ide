"""Compiled layout controls: legacy migration, presets, reset and per-profile reload."""
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const result=data=>Promise.resolve({ok:true,data});
const storageKey='layout-fixture';
let model=JSON.parse(localStorage.getItem(storageKey)||'null')||{
  version:1,revision:0,activeProfile:'Padrão',profiles:{
    'Padrão':{settings:{primarySidebar:false,secondarySidebar:true,panel:false,
                        theme:'dracula',minimap:false,fontSize:17},bindings:{}},
    'Dev':{settings:{layout:{primarySide:'left',panelPosition:'right',activityPosition:'side',
                             primaryWidth:377,panelWidth:411,panelHeight:282}},bindings:{}},
  },
};
window.pywebview={api:{
  load_preferences:()=>result(model),
  save_preferences:(payload,revision)=>{
    if(revision!==model.revision)return Promise.resolve({ok:false,error:'Revisão incompatível.'});
    model={...payload,revision:model.revision+1};
    localStorage.setItem(storageKey,JSON.stringify(model));
    return result(model);
  },
  builtin_theme:()=>result({}),list_plugins:()=>result([]),set_dirty:()=>result(true),
}};
"""

def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1280,"height":850})
        page.set_default_timeout(6000)
        errors=[]
        page.on("pageerror", lambda err:errors.append(str(err)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("html[data-obscure-preferences=true]").wait_for()
        dialog=page.get_by_role("dialog",name="Preferências")
        def settings():
            page.get_by_role("button",name="Configurações",exact=True).last.click()
            dialog.get_by_role("button",name="Layout",exact=True).click()
        def stored(profile, expression):
            page.wait_for_function("([name])=>JSON.parse(localStorage.getItem('layout-fixture')||'null')?.profiles[name]"
                                   f" && ({expression})(JSON.parse(localStorage.getItem('layout-fixture')).profiles[name].settings)", arg=[profile])
        settings()
        primary=dialog.get_by_role("checkbox",name="Barra lateral principal")
        secondary=dialog.get_by_role("checkbox",name="Barra lateral secundária")
        expect(primary).not_to_be_checked()
        expect(secondary).to_be_checked()
        side=dialog.get_by_label("Posição da barra principal",exact=True)
        panel=dialog.get_by_label("Posição do painel",exact=True)
        activity=dialog.get_by_label("Posição da barra de atividades",exact=True)
        status=dialog.get_by_role("checkbox",name="Mostrar barra de status")
        presets=dialog.get_by_label("Modelos de disposição",exact=True)
        expect(side).to_have_value("left")
        expect(panel).to_have_value("bottom")
        expect(activity).to_have_value("side")
        side.select_option("right")
        panel.select_option("top")
        activity.select_option("bottom")
        status.uncheck()
        stored("Padrão", "s=>s.layout.primarySide==='right' && s.layout.panelPosition==='top' "
                        "&& s.layout.activityPosition==='bottom' && !s.layout.statusBarVisible")
        dialog.get_by_role("button",name="Perfis",exact=True).click()
        dialog.get_by_role("button",name="Dev",exact=True).click()
        dialog.get_by_role("button",name="Layout",exact=True).click()
        expect(panel).to_have_value("right")
        presets.select_option("focus")
        expect(activity).to_have_value("hidden")
        expect(status).not_to_be_checked()
        expect(primary).not_to_be_checked()
        expect(secondary).not_to_be_checked()
        stored("Dev", "s=>s.layout.panelPosition==='right' && s.layout.activityPosition==='hidden' && !s.panel")
        presets.select_option("terminal")
        expect(panel).to_have_value("bottom")
        expect(status).to_be_checked()
        expect(dialog.get_by_role("checkbox",name="Painel inferior")).to_be_checked()
        stored("Dev", "s=>s.panel && s.layout.panelPosition==='bottom' && s.layout.panelHeight===282 "
                      "&& s.layout.primaryWidth===377 && s.layout.panelWidth===411")
        page.reload()
        page.locator("html[data-obscure-preferences=true]").wait_for()
        settings()
        expect(presets).to_have_value("terminal")
        dialog.get_by_role("button",name="Restaurar regiões padrão",exact=True).click()
        expect(presets).to_have_value("default")
        stored("Dev", "s=>!s.panel && s.layout.panelHeight===195 && s.layout.primaryWidth===260")
        stored("Padrão", "s=>s.layout.primarySide==='right' && s.layout.panelPosition==='top' "
                        "&& s.secondarySidebar && s.theme==='dracula' && s.fontSize===17 && !s.minimap")
        assert not errors,errors
        print("PASS: layout selects and four docks, legacy settings preserved, focus/panel presets, reset/reload, per-profile storage")
        browser.close()

if __name__=="__main__":
    test()

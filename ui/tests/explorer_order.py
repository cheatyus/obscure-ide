"""Isolated Explorer layout test: visuals only, stable across regenerated handles."""
import os
from playwright.sync_api import expect, sync_playwright

from smoke import served


FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const generation=Number(sessionStorage.getItem('generation')||0)+1;
sessionStorage.setItem('generation',String(generation));
const rootA={id:generation+'-a',name:'Projeto A',kind:'dir'};
const rootB={id:generation+'-b',name:'Projeto B',kind:'dir'};
const initial={version:1,revision:0,activeProfile:'Padrão',
  profiles:{'Padrão':{settings:{fontSize:17,uiZoom:110},bindings:{}}}};
window.layoutWrites=[];
window.fsCalls=[];
const unexpected=(...args)=>{window.fsCalls.push(args);return Promise.resolve({ok:false,error:'unexpected'});};
window.pywebview={api:{
  builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
  load_preferences:()=>ok(JSON.parse(sessionStorage.getItem('explorer-test-native-prefs')||'null')||initial),
  save_preferences:(prefs,revision)=>{
    const value={...prefs,revision:revision+1};
    window.layoutWrites.push(value);
    sessionStorage.setItem('explorer-test-native-prefs',JSON.stringify(value));
    return ok(value);
  },
  choose_folder:()=>ok(rootA), add_workspace_folder:()=>ok(rootB),
  list_folder:()=>ok({items:[],next_offset:null}),
  folder_settings:()=>ok({}),workspace_settings:()=>ok({}),
  entry_paths:id=>ok({absolute:id===rootA.id?'C:\fixture\A':'C:\fixture\B',relative:'.'}),
  rename_entry:unexpected,trash_entry:unexpected,create_entry:unexpected,copy_entries:unexpected,
  paste_entries:unexpected,save_workspace_settings:unexpected,save_workspace_as:unexpected,
  remove_workspace_folder:unexpected,
}};
"""


def test():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width":1260,"height":800})
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)

        def open_roots():
            page.locator('html[data-obscure-preferences=true]').wait_for()
            page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
            page.get_by_role("button",name="Adicionar pasta ao espaço de trabalho").click()
            page.get_by_role("button",name="Reordenar Projeto B",exact=True).wait_for()

        def headings(group):
            return page.locator(f'[data-explorer-order-group={group}]').evaluate_all(
                "rows=>rows.map(row=>row.querySelector('button > span:last-of-type').textContent)")

        open_roots()
        assert headings("section") == ["Editores abertos", "Pastas"]
        assert headings("root") == ["Projeto A", "Projeto B"]
        editor_grip = page.get_by_role("button",name="Reordenar Editores abertos",exact=True)
        editor_grip.focus()
        editor_grip.press("ArrowDown")
        page.wait_for_function("() => window.layoutWrites.length>=1")
        assert headings("section") == ["Pastas", "Editores abertos"]
        expect(editor_grip).to_be_focused()

        a = page.locator('[data-explorer-order-group=root][data-explorer-order-id$="-a"]')
        b_grip = page.get_by_role("button",name="Reordenar Projeto B",exact=True)
        start, dest = b_grip.bounding_box(), a.bounding_box()
        page.mouse.move(start["x"]+start["width"]*.5,start["y"]+start["height"]*.5)
        page.mouse.down()
        page.mouse.move(dest["x"]+dest["width"]*.5,dest["y"]+dest["height"]*.2,steps=8)
        expect(a).to_have_attribute("data-explorer-order-drop","before")
        page.mouse.up()
        page.wait_for_function("() => window.layoutWrites.length>=2")
        assert headings("root") == ["Projeto B", "Projeto A"]
        assert page.evaluate("() => window.fsCalls.length") == 0
        saved = page.evaluate("() => window.layoutWrites.at(-1).profiles['Padrão'].settings")
        assert saved["fontSize"] == 17 and saved["uiZoom"] == 110
        assert saved["explorerSections"][:2] == ["folders","editors"]
        scope, order = next(iter(saved["explorerRoots"].items()))
        assert len(scope) == 24 and all(len(key) == 24 for key in order)
        assert "fixture" not in str(saved["explorerRoots"])
        page.reload()
        open_roots()
        assert page.locator('[data-explorer-order-id="2-b"]').count() == 1
        assert headings("section") == ["Pastas", "Editores abertos"]
        assert headings("root") == ["Projeto B", "Projeto A"]
        assert page.evaluate("() => window.layoutWrites.length + window.fsCalls.length") == 0
        assert not errors, errors
        browser.close()
        print("PASS: arraste e teclado no Explorador, ordem persistida após reload e handles novos; nenhum arquivo movido")


if __name__ == "__main__":
    test()

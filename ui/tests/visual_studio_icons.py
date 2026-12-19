"""Distinct compact icons and localized type labels in the Explorer and editor tabs."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from smoke import served


FILES = {
    "Desktop Game.SLN": ("Solução do Visual Studio", "Visual Studio solution"),
    "Desktop Game.slnx": ("Solução do Visual Studio", "Visual Studio solution"),
    "Game.VCXPROJ": ("Projeto C++", "C++ project"),
    "Game.Vcxproj.Filters": ("Filtros do projeto C++", "C++ project filters"),
    "Tools.csproj": ("Projeto C#", "C# project"),
    "Math.fsproj": ("Projeto F#", "F# project"),
    "Tools.vbproj": ("Projeto Visual Basic", "Visual Basic project"),
    "Module.vb": ("Visual Basic", "Visual Basic"),
    "Game.exe": ("Executável do Windows", "Windows executable"),
    "Game.obj": ("Arquivo .obj", ".obj file"),
    "Cube.obj": ("Arquivo .obj", ".obj file"),
    "Code.cpp": ("C++", "C++"),
    "Unlisted.unknown": ("Arquivo", "File"),
}

MOCK = "const files=" + json.dumps(tuple(FILES)) + ";" + r"""
const rows=[{id:'fake-solution-folder',name:'Tools.sln',kind:'dir'},
  ...files.map((name,index)=>({id:'file-'+index,name,kind:'file'}))];
let prefs={version:1,revision:0,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
const ok=data=>Promise.resolve({ok:true,data});
window.pywebview={api:{
  load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
  list_plugins:()=>ok([]),builtin_theme:()=>ok({}),set_dirty:()=>ok(null),
  choose_folder:()=>ok({id:'workspace',name:'Visual Studio fixture'}),
  list_folder:id=>ok({items:id==='workspace'?rows:[],next_offset:null}),
  read_file:id=>{
    const name=rows.find(row=>row.id===id).name;
    if(name==='Game.exe'||name==='Game.obj')return Promise.resolve({ok:false,error:'Somente arquivos de texto.'});
    return ok({text:name==='Cube.obj'?'v 0 0 0\nf 1 2 3\n':'fixture\n',language:'Texto',encoding:'UTF-8',newline:'LF'});
  },
  read_hex:(id,offset)=>ok({size:16,offset,hex:'4d5a0000000000000000000000000000',next_offset:null}),
}};
"""


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1240, "height": 950}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda cause: errors.append(str(cause)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")

        def row(name):
            return tree.get_by_role("button", name=name, exact=True)

        def signature(node):
            return node.locator(".file-icon").evaluate("""element=>{
              const svg=element.querySelector("svg");
              return [element.dataset.iconKind, svg.getAttribute("class"), svg.textContent, !!svg.querySelector("rect")];
            }""")

        seen = {}
        for name, (label, _) in FILES.items():
            expect(row(name)).to_have_attribute("title", name + " · " + label)
            glyph = row(name).locator(".file-icon")
            expect(glyph).to_have_attribute("data-file-type", label)
            row(name).click()
            tab = page.get_by_role("tab", name=name, exact=True)
            expect(tab).to_have_attribute("aria-description", label)
            expect(tab.locator(".file-icon")).to_have_attribute("aria-hidden", "true")
            assert signature(tab) == signature(row(name))
            seen[name] = tuple(signature(tab))
        assert seen["Desktop Game.SLN"] == seen["Desktop Game.slnx"]
        assert seen["Game.obj"] == seen["Cube.obj"]
        assert len(set(seen.values())) == len(seen) - 2, seen
        expect(row("Tools.sln")).to_have_attribute("aria-description", "Pasta")
        expect(row("Tools.sln").locator(".file-icon")).to_have_attribute("data-icon-kind", "folder")

        def geometry(name, element, width):
            icon, ink, text = element.evaluate("""element=>{
              const slot=element.querySelector(".file-icon");
              const text=element.querySelector(":scope > span:not(.file-icon)");
              const b=el=>el.getBoundingClientRect().toJSON();
              return [b(slot),b(slot.querySelector("svg")),b(text)];
            }""")
            assert abs(icon["width"]-width)<.2 and abs(icon["height"]-width)<.2, (name, icon)
            assert 0 < ink["width"] <= width and 0 < ink["height"] <= width, (name, ink)
            assert abs(icon["y"]+icon["height"]/2-ink["y"]-ink["height"]/2)<.6, (name, icon, ink)
            assert abs(icon["y"]+icon["height"]/2-text["y"]-text["height"]/2)<.6, (name, icon, text)

        row("Desktop Game.SLN").click()
        for name in ("Desktop Game.SLN", "Game.Vcxproj.Filters", "Tools.csproj", "Tools.vbproj", "Module.vb", "Game.obj"):
            geometry(name, row(name), 20)
        geometry("solution tab", page.get_by_role("tab", name="Desktop Game.SLN", exact=True), 16)

        output = os.environ.get("OBSCURE_VS_ICONS_SHOTS")
        if output:
            Path(output).mkdir(exist_ok=True, parents=True)
            page.screenshot(path=Path(output)/"solution-icons-dark-125.png")
        page.locator(".rail").get_by_role("button", name="Configurações", exact=True).click()
        page.locator("#pref-language").select_option("en")
        for name, (_, label) in FILES.items():
            expect(row(name)).to_have_attribute("aria-description", label)
        expect(page.get_by_role("tab", name="Desktop Game.SLN", exact=True)).to_have_attribute(
            "aria-description", "Visual Studio solution")
        settings = page.locator("dialog.obs-preferences")
        settings.get_by_role("button", name="Themes", exact=True).click()
        settings.get_by_role("button", name="Light Modern", exact=True).click()
        settings.get_by_role("button", name="Close preferences", exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        expect(row("Game.VCXPROJ").locator("svg.lucide-square-code")).to_be_visible()
        if output:
            page.screenshot(path=Path(output)/"solution-icons-light-125.png")
        assert not errors, errors
        browser.close()
    print("PASS: Visual Studio/C++/.NET/Visual Basic file icons, compound filters, .exe/ambiguous .obj, Portuguese/English labels, 125% dark/light, aligned Explorer and tab slots.")


if __name__ == "__main__":
    test()

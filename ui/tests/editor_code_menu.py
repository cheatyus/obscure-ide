"""Production editor context menu integration: local clipboard and lazy JS/TS analysis."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright
from workspace import FIXTURE as WORKSPACE

project = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project / "app"))
from assets import BundledUI, LocalFrontend

FIXTURE = WORKSPACE.replace("settings:{},bindings:{}", "settings:{autoSave:true},bindings:{}") + r"""
entries.a.push(row("data","data.json"),row("ts1","math.ts"),row("ts2","app.ts"),row("simple","plain.txt"),row("flow1","flow-start.ts"),row("flow2","flow-core.ts"),row("fix","fix.cts"));
text.data='{"duplicada":9007199254740993,"duplicada":-0,"literal":"\\u0061","levels":[1,2]}';
text.ts1='export function compute(x: number) { return x + 1; }\n';
text.ts2='import { compute } from "./math";\nconst result = compute(1);\n';
text.simple='cat cat category\n';
text.flow1='import { center } from "./flow-core";\nexport function start() { return center(); }\n';
text.flow2='export function center() { return leaf(); }\nfunction leaf() { return 1; }\n';
text.fix='const knownValue = 1; export const result = knownValu;\n';
window.copyValue='';
Object.defineProperty(navigator,'clipboard',{configurable:true,value:{
    writeText:value=>{window.copyValue=value;return Promise.resolve();}
}});
window.pywebview.api.clipboard_text=()=>{window.calls.push(["clipboard"]);return ok("clipboard fixture")};
window.pywebview.api.begin_window_resize=()=>{window.calls.push(["resize"]);return ok(true)};
"""

@contextmanager
def served():
    dist = Path(os.environ.get("OBSCURE_DIST", project / "ui" / "dist"))
    engine = LocalFrontend(BundledUI(dist))
    engine.start()
    try: yield engine.url
    finally: engine.stop()

def run():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":760},reduced_motion="reduce")
        page.set_default_timeout(7500)
        errors=[]
        requests=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("request",lambda req:requests.append(req.url))
        page.add_init_script(FIXTURE);page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        tree=page.locator(".tree")
        area=page.locator(".stage .editor-split .cm-content").first
        menu=page.locator("[data-menu-kind=editor][data-menu-depth='0'][role=menu]")
        submenu=page.locator("[data-menu-kind=editor][data-menu-depth='1'][role=menu]")
        def doc(name):
            tree.get_by_role("button",name=name,exact=True).click()
            page.get_by_role("tab",name=name,exact=True).wait_for()
            area.wait_for()
        def context():
            area.evaluate("""el=>{
              const rect=el.getBoundingClientRect();
              el.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,button:2,
                clientX:rect.left+5,clientY:rect.top+7}));
            }""")
            expect(menu).to_be_visible()
        def menu_action(name):
            menu.get_by_role("menuitem",name=name,exact=True).click()

        doc("data.json")
        area.click();page.keyboard.press("Control+a")
        context();menu_action("Copiar")
        assert page.evaluate("copyValue").startswith('{"duplicada":9007199254740993')
        context();menu_action("Recortar")
        expect(area).not_to_contain_text("9007199254740993")
        page.keyboard.press("Control+z")
        expect(area).to_contain_text("9007199254740993")
        context();menu_action("Formatar documento")
        assert area.locator(".cm-line").count()>4
        assert area.text_content().count('"duplicada"')==2
        expect(area).to_contain_text("9007199254740993")
        expect(area).to_contain_text("-0")
        expect(area).to_contain_text(r"\u0061")
        assert not any("semantic.worker" in url for url in requests)
        page.wait_for_timeout(1150)
        assert not page.evaluate("calls.some(x=>x[0]==='save')")

        doc("plain.txt")
        for _ in range(12):
            area.click(button="right", position={"x":5,"y":9})
            expect(menu.get_by_role("menuitem",name="Colar",exact=True)).to_be_focused(timeout=1500)
            page.keyboard.press("Escape")
            expect(menu).to_have_count(0)
            expect(area).to_be_focused()
        area.click()
        page.keyboard.press("Control+Home");page.keyboard.press("ArrowRight")
        page.keyboard.press("Control+F2")
        page.keyboard.type("dog")
        expect(area).to_contain_text("dog dog category")
        page.keyboard.press("Control+z")
        page.keyboard.press("Control+a")
        context();menu_action("Colar")
        expect(area).to_contain_text("clipboard fixture")
        assert page.evaluate("calls.filter(x=>x[0]==='clipboard').length")==1

        doc("math.ts");doc("app.ts")
        area.get_by_text("compute",exact=True).last.dblclick()
        page.keyboard.press("Shift+F12")
        refs=page.get_by_role("dialog",name="Referências",exact=True)
        expect(refs).to_be_visible()
        expect(refs.get_by_role("button",name="math.ts",exact=False).first).to_be_visible()
        expect(refs.get_by_role("button",name="app.ts",exact=False).first).to_be_visible()
        page.keyboard.press("Escape")
        area.get_by_text("compute",exact=True).last.dblclick()
        page.keyboard.press("F12")
        expect(page.get_by_role("tab",name="math.ts",exact=True)).to_have_attribute("aria-selected","true")
        page.keyboard.press("F2")
        rename=page.get_by_role("dialog",name="Renomear símbolo",exact=True)
        rename.get_by_label("Novo nome").fill("calculate")
        rename.get_by_role("button",name="Revisar alterações").click()
        review=page.get_by_role("dialog",name="Revisar renomeação",exact=True)
        expect(review.get_by_text("math.ts",exact=True)).to_be_visible()
        expect(review.get_by_text("app.ts",exact=True)).to_be_visible()
        assert page.evaluate("calls.filter(x=>x[0]==='save'&&x[1].startsWith('ts')).length")==0
        review.get_by_role("button",name="Aplicar aos editores").click()
        expect(area).to_contain_text("calculate")
        page.get_by_role("tab",name="app.ts",exact=True).click()
        expect(area).to_contain_text("calculate")
        expect(area).not_to_contain_text("compute")
        page.wait_for_timeout(1150)
        assert page.evaluate("calls.filter(x=>x[0]==='save'&&x[1].startsWith('ts')).length")==0
        assert any("semantic.worker" in url for url in requests)

        doc("flow-start.ts");doc("flow-core.ts")
        center=area.get_by_text("center",exact=True)
        center.dblclick();center.click(button="right")
        menu_action("Ir para…");submenu.get_by_role("menuitem",name="Hierarquia de chamadas",exact=True).click()
        hierarchy=page.get_by_role("dialog",name="Hierarquia de chamadas",exact=True)
        expect(hierarchy.get_by_text("Chamadas recebidas · center")).to_be_visible()
        expect(hierarchy.get_by_text("Chamadas realizadas · center")).to_be_visible()
        expect(hierarchy.get_by_role("button",name=re.compile("start.*flow-start"))).to_be_visible()
        expect(hierarchy.get_by_role("button",name=re.compile("leaf.*flow-core"))).to_be_visible()
        page.keyboard.press("Escape")

        doc("fix.cts")
        # Unresolved identifiers need not have their own highlighted DOM span.
        area.click();page.keyboard.press("Control+Home");page.keyboard.press("End");page.keyboard.press("ArrowLeft")
        for _ in "knownValu": page.keyboard.press("Shift+ArrowLeft")
        page.keyboard.press("Shift+F10")
        menu_action("Correção rápida…")
        fixes=page.get_by_role("dialog",name="Correção rápida",exact=True)
        fixes.get_by_role("button",name=re.compile("knownValue",re.I)).first.click()
        fix_review=page.get_by_role("dialog",name="Revisar correção",exact=True)
        expect(fix_review.get_by_text("fix.cts",exact=True)).to_be_visible()
        fix_review.get_by_role("button",name="Aplicar aos editores").click()
        assert area.text_content().count("knownValue")==2
        assert not errors,errors
        browser.close()
        print("PASS: code context menu cut/copy/paste, undo, multi-selection, lossless JSON, lazy worker, navigation/references/call hierarchy, real quick fix and reviewed two-file rename, no automatic writes")

if __name__ == "__main__":
    run()

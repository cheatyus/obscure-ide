"""Exercise the visible ▶ and Build controls through the packaged editor."""
import os
import re

from playwright.sync_api import expect, sync_playwright

from bottom_panel import FIXTURE
from editor_group_menu import editor_group_action
from smoke import served


MOCK = FIXTURE + r"""
entries.push({id:'python-file',name:'My report.PY',kind:'file'},
  {id:'lua-file',name:'optional.lua',kind:'file'},
  {id:'build-file',name:'Sample.csproj',kind:'file'});
Object.assign(docs,{
  'python-file':{text:'print("hello")\n',language:'Python'},
  'lua-file':{text:'print("lua")\n',language:'Lua'},
  'build-file':{text:'<Project />\n',language:'XML'},
});
runtime.python.available=true;
const run = window.runFixture = {lookups:[],calls:[],saves:[],next:'cancel'};
const api=window.pywebview.api;
api.session_run_capability=id=>{
  run.lookups.push(id);
  switch(id){
    case 'python-file': case 'app': return ok({supported:true,available:true,action:'run'});
    case 'lua-file': return ok({supported:true,available:false,reason:'Lua não está instalado.',action:'run'});
    case 'build-file': return ok({supported:true,available:true,action:'build',tool:'MSBuild',target:'Sample.csproj'});
    default: return ok({supported:false,available:false});
  }
};
api.session_run_file=(profile,id)=>{
  run.calls.push({profile,id});
  const outcome=run.next;
  return new Promise(resolve=>setTimeout(()=>{
    if(outcome==='cancel')return resolve({ok:true,data:null});
    if(outcome==='error')return resolve({ok:false,error:'Falha de runtime confirmada.'});
    const label=entries.find(row=>row.id===id).name;
    const row=begin(id==='python-file'?'python':'node', 'run', 'workspace', 'pipes');
    row.label=label;
    sessions.get(row.id).append('Saída de '+label+'\n');
    resolve({ok:true,data:row});
  },350));
};
api.save_file=(id,text)=>{
  docs[id].text=text;
  run.saves.push(id);
  return ok({id,name:entries.find(e=>e.id===id).name});
};
"""

LABELS = {
    "pt-BR": ("Compilar projeto ativo", "Configurações"),
    "en": ("Build active project", "Settings"),
    "fr": ("Compiler le projet actif", "Paramètres"),
    "it": ("Compila progetto attivo", "Impostazioni"),
    "ru": ("Собрать активный проект", "Настройки"),
}


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1290, "height": 815})
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        def open_file(name):
            tree.get_by_role("button", name=name, exact=True).click()
        main = page.locator('[data-editor-group="main"]')
        play = main.locator("[data-run-active-file]")
        terminal = page.locator('[data-tool-content="terminal"]')
        panel = page.locator(".workbench-bottom")
        expect(panel).to_be_hidden()
        open_file("broken.json")
        page.wait_for_function("()=>runFixture.lookups.includes('json')")
        expect(play).to_have_count(0)
        open_file("optional.lua")
        expect(play).to_have_attribute("aria-disabled", "true")
        expect(play).to_have_attribute("aria-description", "Lua não está instalado.")
        play.dispatch_event("click")
        open_file("My report.PY")
        expect(play).to_have_accessible_name("Executar arquivo ativo")
        expect(play.locator("svg.lucide-play")).to_be_visible()
        expect(play).to_be_enabled()
        assert page.evaluate("()=>runFixture.calls.length") == 0

        editor = main.locator(".cm-content")
        editor.press("Control+End")
        page.keyboard.insert_text("# unsaved")
        expect(play).to_have_attribute("aria-description", "Salve o arquivo antes de executar.")
        expect(play).to_be_disabled()
        play.dispatch_event("click")
        assert page.evaluate("()=>runFixture.calls.length+runFixture.saves.length") == 0
        editor.press("Control+s")
        expect(play).to_be_enabled()
        assert page.evaluate("()=>runFixture.saves") == ["python-file"]

        # The native prompt is simulated: multiple activations while pending must
        # not start or queue another run, and cancellation shouldn't open anything.
        play.press("Enter")
        play.dispatch_event("click")
        expect(play).to_be_disabled()
        expect(play).to_be_enabled()
        expect(panel).to_be_hidden()
        assert page.evaluate("()=>runFixture.calls") == [{"profile": None, "id": "python-file"}]
        page.evaluate("()=>{runFixture.next='error'}")
        play.click()
        expect(page.get_by_role("status").filter(has_text="Falha de runtime confirmada.")).to_be_visible()
        expect(panel).to_be_hidden()

        # Starting a script creates a distinct run output and leaves the existing
        # interactive terminal, its draft, and its host intact.
        page.keyboard.press("Control+j")
        expect(panel).to_be_visible()
        terminal.get_by_role("button", name="Nova sessão", exact=True).click()
        command = terminal.get_by_role("textbox", name="Comando da sessão")
        command.fill("keep me; never send me")
        terminal.evaluate("(node)=>window.initialTerminal=node")
        page.keyboard.press("Control+j")
        expect(panel).to_be_hidden()
        page.evaluate("()=>{runFixture.next='success'}")
        play.click()
        expect(panel).to_be_visible()
        expect(terminal.get_by_text("Saída de My report.PY", exact=False)).to_be_visible()
        assert terminal.evaluate("(node)=>window.initialTerminal===node")
        expect(command).to_have_count(0)
        terminal.get_by_role("button", name="Encerrar sessão", exact=True).click()
        expect(terminal.get_by_text("Última parte final", exact=False)).to_be_visible()
        terminal.get_by_role("button", name="Remover sessão encerrada", exact=True).click()
        expect(command).to_have_value("keep me; never send me")
        assert page.evaluate("()=>panelFixture.started.length===1&&panelFixture.input.length===0&&panelFixture.stopped.length===1")

        # A click in a non-focused split launches that pane's exact file. Reveal
        # the existing Terminal tab in the editor without changing its placement.
        editor_group_action(page, main, "Dividir à direita")
        other = page.locator("[data-editor-group]").nth(1)
        open_file("app.js")
        expect(other.locator("[data-run-active-file]")).to_have_accessible_name("Executar arquivo ativo")
        terminal.get_by_role("button", name="Ações do terminal", exact=True).click()
        page.get_by_role("menuitem", name=re.compile("Mover.*editor")).click()
        editor_dock = page.locator('[data-terminal-slot="editor"] .workbench-bottom')
        expect(editor_dock).to_be_visible()
        page.get_by_role("tab", name="app.js", exact=True).click()
        expect(other).to_have_attribute("data-active-group", "true")
        expect(editor_dock).to_be_hidden()
        play.click()
        expect(editor_dock).to_be_visible()
        expect(terminal.get_by_text("Saída de My report.PY", exact=False)).to_be_visible()
        assert page.evaluate("()=>runFixture.calls.at(-1).id") == "python-file"
        assert terminal.evaluate("(node)=>window.initialTerminal===node")
        page.get_by_role("button", name="Mover para o painel", exact=True).click()

        # MSBuild targets show a distinct build action and native wording, not Play.
        open_file("Sample.csproj")
        button = page.locator('[data-run-active-file]').filter(has=page.locator("svg.lucide-hammer"))
        expect(button).to_have_accessible_name("Compilar projeto ativo")
        expect(button).to_have_attribute("title", "Compilar com MSBuild · Sample.csproj")
        button.click()
        expect(terminal.get_by_text("Saída de Sample.csproj", exact=False)).to_be_visible()
        assert page.evaluate("()=>runFixture.calls.at(-1)") == {"profile": None, "id": "build-file"}

        page.locator(".rail").get_by_role("button", name="Configurações", exact=True).click()
        selector = page.locator("#pref-language")
        for locale, (build_label, settings_label) in LABELS.items():
            selector.select_option(locale)
            expect(button).to_have_accessible_name(build_label)
            expect(page.locator("dialog.obs-preferences h2")).to_have_text(settings_label)
        assert not errors, errors
        browser.close()
    print("PASS: Play/Build, 5 locales, no auto-run/save, denied cancellation/conflict, exact split file, output, Stop/Remove, independent existing terminal and draft.")


if __name__ == "__main__":
    test()

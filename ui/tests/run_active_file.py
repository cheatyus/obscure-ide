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
const run = window.runFixture = {lookups:[],calls:[],saves:[],started:[],next:'cancel'};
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
    row.slot=id==='build-file'?'build':'run';
    const old=run.started.findLast(item=>item.slot===row.slot);
    if(old) row.replacesId=old.id;
    run.started.push({id:row.id,slot:row.slot,file:id});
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
        toolbar = page.locator("[data-active-editor-actions]")
        play = toolbar.locator("[data-run-active-file]")
        stop = toolbar.locator("[data-stop-play]")
        terminal = page.locator('[data-tool-content="terminal"]')
        panel = page.locator('[data-terminal-slot="dock"] .workbench-bottom')
        editor_dock = page.locator('[data-terminal-slot="editor"] .workbench-bottom')
        terminal_tab = page.get_by_role("tab", name="Terminal no editor", exact=True).filter(visible=True)

        def pick_session(label):
            terminal.get_by_role("button", name="Selecionar sessão", exact=True).click()
            page.get_by_role("listbox", name="Selecionar sessão", exact=True).get_by_role("option", name=label).click()

        def lower_saved():
            return page.evaluate("()=>!!prefs.profiles[prefs.activeProfile].settings.panel")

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
        expect(play.locator("svg[data-play-glyph]")).to_be_visible()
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

        # Create a manual console, then close the lower pane. Play uses the
        # exact same Terminal tool in the editor, not a shadow output viewer.
        page.keyboard.press("Control+j")
        expect(panel).to_be_visible()
        terminal.get_by_role("button", name="Nova sessão", exact=True).click()
        command = terminal.get_by_role("textbox", name="Comando da sessão")
        command.fill("keep me; never send me")
        terminal.evaluate("(node)=>window.initialTerminal=node")
        page.keyboard.press("Control+j")
        expect(panel).to_be_hidden()
        page.wait_for_function("()=>!prefs.profiles[prefs.activeProfile].settings.panel")
        page.evaluate("()=>{runFixture.next='success'}")
        play.click()
        expect(editor_dock.locator(".wb-log")).to_contain_text("Saída de My report.PY")
        expect(terminal_tab).to_have_attribute("aria-selected","true")
        expect(panel).to_be_hidden()
        assert not lower_saved()
        assert terminal.evaluate("(node)=>window.initialTerminal===node")
        expect(stop).to_be_enabled()
        expect(page.locator("[data-editor-run-console],[data-run-output-tab]")).to_have_count(0)

        # Return to code and revisit the real Terminal without touching lower
        # preferences, the editor draft, or the manual console.
        page.get_by_role("tab", name=re.compile("^My report.PY")).filter(visible=True).click()
        expect(editor_dock).to_be_hidden()
        editor.press("Control+End")
        page.keyboard.insert_text(" # local draft after launch")
        expect(editor).to_contain_text("local draft after launch")
        terminal_tab.click()
        expect(editor_dock.locator(".wb-log")).to_contain_text("Saída de My report.PY")
        assert not lower_saved()
        pick_session(re.compile(r"^1\."))
        expect(command).to_have_value("keep me; never send me")
        stop.click()
        page.wait_for_function("()=>panelFixture.stopped.length===1")
        assert page.evaluate("()=>panelFixture.stopped[0]===runFixture.started[0].id")
        pick_session(re.compile("My report.PY"))
        expect(editor_dock.locator(".wb-log")).to_contain_text("Última parte final")
        page.get_by_role("tab", name=re.compile("^My report.PY")).filter(visible=True).click()
        expect(editor).to_contain_text("local draft after launch")
        expect(stop).to_have_count(0)
        expect(panel).to_be_hidden()
        assert not lower_saved()

        # Reuse the already-docked Terminal editor tab from a different group.
        editor_group_action(page, main, "Dividir à direita")
        other = page.locator("[data-editor-group]").nth(1)
        open_file("app.js")
        expect(other).to_have_attribute("data-active-group", "true")
        play.click()
        expect(editor_dock.locator(".wb-log")).to_contain_text("Saída de app.js")
        expect(panel).to_be_hidden()
        assert not lower_saved()
        assert page.evaluate("()=>runFixture.calls.at(-1).id") == "app"
        stop.click()
        expect(stop).to_have_count(0)

        # An explicit move into the lower panel remains available. Once open,
        # Play selects this same lower Terminal instead of relocating it.
        editor_dock.get_by_role("button",name="Mover para o painel",exact=True).click()
        expect(panel).to_be_visible()
        expect(terminal_tab).to_have_count(0)
        pick_session(re.compile(r"^1\."))
        expect(command).to_have_value("keep me; never send me")
        before = panel.bounding_box()
        play.click()
        expect(panel.locator(".wb-log")).to_contain_text("Saída de app.js")
        expect(stop).to_be_enabled()
        expect(editor_dock).to_have_count(0)
        assert terminal.evaluate("(node)=>window.initialTerminal===node")
        assert page.evaluate("()=>runFixture.calls.at(-1).id") == "app"
        after = panel.bounding_box()
        assert all(abs(before[key] - after[key]) <= 2 for key in ("x","y","width","height")), (before, after)
        panel.get_by_role("button",name="Ocultar painel inferior",exact=True).click()
        expect(panel).to_be_hidden()
        expect(stop).to_be_enabled()
        assert page.evaluate("()=>panelFixture.stopped.length===2")
        stop.click()
        expect(stop).to_have_count(0)
        assert page.evaluate("()=>panelFixture.started.length===1&&panelFixture.input.length===0&&panelFixture.stopped[2]===runFixture.started[2].id")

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

        # A saved sidebar Terminal wins over the editor fallback even when its
        # sidebar is initially closed; no new lower panel or separate log tab.
        sidebar = browser.new_page(viewport={"width":1290,"height":815})
        sidebar.set_default_timeout(6000)
        sidebar.on("pageerror",lambda error:errors.append(str(error)))
        sidebar.add_init_script(MOCK + """
            runFixture.next='success';
            const group=(id,views)=>({kind:'group',id,views});
            prefs.profiles[prefs.activeProfile].settings={
              panel:false,secondarySidebar:false,
              toolLayout:{version:1,regions:{
                primary:group('tools-primary',['explorer','extensions']),
                secondary:group('tools-secondary',['outline','timeline','terminal']),
                panel:group('tools-main',['problems','output','debug','ports'])
              }}
            };
        """)
        sidebar.goto(url)
        sidebar.locator("[data-obscure-ready=true]").wait_for()
        sidebar.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        sidebar.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        side_terminal = sidebar.locator('.secondary-side [data-tool-content="terminal"]')
        expect(side_terminal).to_have_count(0)
        sidebar.locator("[data-active-editor-actions] [data-run-active-file]").click()
        expect(side_terminal.locator(".wb-log")).to_contain_text("Saída de app.js")
        expect(sidebar.locator(".workbench-bottom")).to_be_hidden()
        expect(sidebar.get_by_role("tab",name="Terminal no editor",exact=True)).to_have_count(0)
        assert sidebar.evaluate("()=>!prefs.profiles[prefs.activeProfile].settings.panel")
        sidebar.locator("[data-active-editor-actions] [data-stop-play]").click()
        expect(side_terminal.locator(".wb-log")).to_contain_text("Última parte final")
        assert not errors, errors
        browser.close()
    print("PASS: Python/Node share the real Terminal in editor, existing lower dock and sidebar, preserve drafts and no lower prefs on fallback; exact top Stop and Build.")


if __name__ == "__main__":
    test()

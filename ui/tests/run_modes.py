"""Production editor: distinct compile modes and actual debugger surface routing."""
import os

from playwright.sync_api import expect, sync_playwright

from run_active_file import MOCK
from smoke import served


MODES = MOCK + r"""
entries.push({id:'cpp-file',name:'sample.cpp',kind:'file'}, {id:'rust-file',name:'sample.rs',kind:'file'});
docs['cpp-file']={text:'int main() {}\n',language:'C++'};
docs['rust-file']={text:'fn main() {}\n',language:'Rust'};
const cap=api.session_run_capability;
const action=(id,tool,available=true,reason)=>({id,tool,available,reason});
const options={
  'python-file':{action:'run',actions:[action('run','Python'),action('debug','Python · pdb')]},
  app:{action:'run',actions:[action('run','Node.js'),action('debug','Node.js Inspector')]},
  'build-file':{action:'build',actions:[action('build','MSBuild'),action('release','MSBuild')]},
  'cpp-file':{action:'run',actions:[
    action('run','C++'),action('build','C++'),action('release','C++')
  ]},
  'rust-file':{action:'run',actions:[
    action('run','Rust'),action('build','Rust'),action('release','Rust',false,'Release indisponível.')
  ]},
};
const capabilityCalls=window.modeCapabilityCalls=[];
api.session_run_capability=id=>{
  capabilityCalls.push(id);
  return options[id] ? ok({supported:true,available:true,...options[id]}) : cap(id);
};
const calls=window.modeCalls=[];
api.session_file_action=(mode,id)=>{
  calls.push([mode,id]);
  if(run.next==='cancel')return ok(null);
  const nodeDebug=mode==='debug'&&id==='app';
  const pythonDebug=mode==='debug'&&id==='python-file';
  const row=begin(nodeDebug?'node':'python', nodeDebug?'debug':pythonDebug?'terminal':'run','workspace','pipes');
  const name=entries.find(row=>row.id===id).name;
  row.label=mode+' · '+name;
  sessions.get(row.id).append((nodeDebug?'Node pausado':pythonDebug?'Python pdb (Pdb)':mode+' concluído: '+name)+'\n');
  return ok(row);
};
"""

def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1170, "height": 790}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(MODES)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        toolbar = page.locator("[data-active-editor-actions]")
        play = toolbar.locator("[data-run-active-file]")
        options = toolbar.locator("[data-run-file-options]")
        menu = page.get_by_role("menu", name="Opções de execução", exact=True)
        terminal = page.locator('[data-tool-content="terminal"]')
        debug = page.locator('[data-tool-content="debug"]')
        panel = page.locator(".workbench-bottom")
        def open_file(name):
            tree.get_by_role("button", name=name, exact=True).click()
        def pick(name):
            menu.get_by_role("menuitem", name=name, exact=True).click()
        def calls():
            return page.evaluate("()=>modeCalls")

        open_file("broken.json")
        page.wait_for_function("()=>runFixture.lookups.includes('json')")
        expect(play).to_have_count(0)
        expect(options).to_have_count(0)
        open_file("optional.lua")
        expect(play).to_be_disabled()
        expect(options).to_have_count(0)
        open_file("My report.PY")
        expect(play.locator("svg[data-play-glyph]")).to_be_visible()
        expect(play).to_have_attribute("data-file-action", "run")
        expect(options).to_have_accessible_name("Opções de execução")
        assert calls() == []
        play.click()
        expect(panel).to_be_hidden()
        assert calls() == [["run", "python-file"]]

        page.evaluate("()=>{runFixture.next='success'}")
        options.press("ArrowDown")
        expect(menu).to_be_visible()
        expect(menu.get_by_role("menuitem")).to_have_count(2)
        expect(menu.get_by_role("menuitem", name="Executar", exact=True)).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(menu.get_by_role("menuitem", name="Depurar", exact=True)).to_be_focused()
        page.keyboard.press("Enter")
        expect(menu).to_be_hidden()
        expect(terminal.get_by_text("Python pdb (Pdb)", exact=False)).to_be_visible()
        command = terminal.get_by_role("textbox", name="Comando da sessão")
        command.fill("where")
        command.press("Enter")
        expect(terminal.get_by_text("Entrada aceita: where", exact=False)).to_be_visible()
        assert calls()[-1] == ["debug", "python-file"]

        open_file("app.js")
        options.click()
        pick("Depurar")
        expect(debug.get_by_text("Node pausado", exact=False)).to_be_visible()
        expect(debug.get_by_role("button", name="Continuar", exact=True)).to_be_enabled()
        assert calls()[-1] == ["debug", "app"]

        open_file("sample.cpp")
        editor = page.locator(".cm-content")
        expect(editor).to_contain_text("int main()")
        expect(play).to_have_count(0)
        expect(options).to_have_count(0)
        expect(page.locator("[data-launch-executable]")).to_have_count(0)
        page.locator('[data-tool-tab="terminal"]').click()
        terminal.get_by_role("button",name="Ações do terminal",exact=True).click()
        terminal_menu=page.get_by_role("menu",name="Ações do terminal",exact=True)
        expect(terminal_menu).to_be_visible()
        for label in ("Executar arquivo ativo", "Compilar projeto ativo"):
            expect(terminal_menu.get_by_role("menuitem",name=label,exact=True)).to_have_count(0)
        page.keyboard.press("Escape")
        assert "cpp-file" not in page.evaluate("()=>modeCapabilityCalls")

        open_file("sample.rs")
        editor.press("Control+End")
        page.keyboard.insert_text("// draft")
        expect(play).to_be_disabled()
        options.click()
        expect(menu.get_by_role("menuitem")).to_have_count(3)
        expect(menu.get_by_role("menuitem", name="Depurar", exact=True)).to_have_count(0)
        for item in menu.get_by_role("menuitem").all():
            expect(item).to_be_disabled()
        page.keyboard.press("Escape")
        expect(options).to_be_focused()
        assert calls()[-1] == ["debug", "app"]
        # Undo the local draft to restore the saved source and verify the
        # available modes come from the native action list.
        editor.press("Control+z")
        expect(play).to_be_enabled()
        options.click()
        expect(menu.get_by_role("menuitem", name="Compilar em Release", exact=True)).to_be_disabled()
        expect(menu.get_by_role("menuitem", name="Compilar em Release", exact=True)).to_have_attribute(
            "title", "Release indisponível.")
        page.keyboard.press("Escape")

        open_file("Sample.csproj")
        expect(play).to_have_accessible_name("Compilar projeto ativo")
        play.click()
        expect(terminal.get_by_text("build concluído: Sample.csproj", exact=False)).to_be_visible()
        assert calls()[-1] == ["build", "build-file"]
        page.set_viewport_size({"width": 620, "height": 540})
        options.click()
        expect(menu).to_be_visible()
        box = menu.bounding_box()
        assert box and 0 <= box["x"] < box["x"] + box["width"] <= 620
        assert 0 <= box["y"] < box["y"] + box["height"] <= 540
        pick("Compilar em Release")
        expect(terminal.get_by_text("release concluído: Sample.csproj", exact=False)).to_be_visible()
        assert calls() == [
            ["run", "python-file"], ["debug", "python-file"], ["debug", "app"],
            ["build", "build-file"], ["release", "build-file"],
        ]
        assert page.evaluate("()=>runFixture.calls.length") == 0
        assert not errors, errors
        browser.close()
    print("PASS: primary ▶, capability-only split menu, no loose C++ Run, exact Build/Release IPC, Python interactive pdb and Node Debug routing, dirty guard, keyboard and narrow-window placement.")


if __name__ == "__main__":
    test()

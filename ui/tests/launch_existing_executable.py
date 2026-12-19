"""Packaged editor: the new Play never builds and never infers executable paths."""
import os

from playwright.sync_api import expect, sync_playwright

from game_build_run import MOCK as GAME_FIXTURE
from smoke import served


MOCK = GAME_FIXTURE + r"""
const capExe=api.session_run_capability;
const direct=window.exeFixture={calls:[],reads:[],outcome:'cancel'};
entries.push(
  {id:'solution',name:'Game Suite.sln',kind:'file'},
  {id:'solution-xml',name:'Other.slnx',kind:'file'},
  {id:'runner-id',name:'Existing Game.EXE',kind:'file'},
  {id:'game-link',name:'Shortcut.exe',kind:'link'}
);
docs.solution={text:'Microsoft Visual Studio Solution File, Format Version 12.00\n',language:'Texto'};
docs['solution-xml']={text:'<Solution />\n',language:'XML'};
api.session_run_capability=id=>['solution','solution-xml'].includes(id) ? ok({
  supported:true,available:true,action:'build',actions:[action('build','MSBuild'),action('release','MSBuild')]
}) : capExe(id);
const readForExe=api.read_file;
api.read_file=id=>{
  direct.reads.push(id);
  return id==='runner-id' ? Promise.resolve({ok:false,error:'Somente arquivos de texto.'}) : readForExe(id);
};
api.read_hex=(id,offset)=>ok({size:16,offset,hex:'4d5a0000000000000000000000000000',next_offset:null});
api.session_launch_executable=(id,...extra)=>{
  direct.calls.push([id,...extra]);
  const outcome=direct.outcome;
  return new Promise(resolve=>setTimeout(()=>{
    if(outcome==='cancel')return resolve({ok:true,data:null});
    if(outcome==='error')return resolve({ok:false,error:'Arquivo .exe não aprovado.'});
    const row=begin('python','run','workspace','pipes');
    row.label=id?'Existing Game.EXE':'Picked Game.exe'; row.profile='executable';
    sessions.get(row.id).append(row.label+' · iniciado sem compilar\n');
    resolve({ok:true,data:row});
  },350));
};
"""

def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1100, "height": 760}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda cause: errors.append(str(cause)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        panel = page.locator(".workbench-bottom")
        terminal = page.locator('[data-tool-content="terminal"]')
        play = page.locator("[data-launch-executable]")
        def row(name):
            return tree.get_by_role("button", name=name, exact=True)
        def rec():
            return page.evaluate("()=>exeFixture")

        for name in ("broken.json", "sample.cpp"):
            row(name).click()
            expect(play).to_have_count(0)
            expect(page.locator("[data-run-active-file]")).to_have_count(0)
        row("Sample Game.VCXPROJ").click()
        expect(play).to_have_count(1)
        expect(play).to_have_accessible_name("Escolher e executar .exe…")
        expect(play.locator("svg.lucide-play")).to_be_visible()
        expect(play).to_have_attribute("data-launch-executable","picker")
        expect(page.locator("[data-run-active-file]")).to_have_attribute("data-file-action","build")
        page.locator("[data-run-file-options]").click()
        expect(page.get_by_role("menuitem", name="Compilar e executar", exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        assert rec()["calls"] == []

        # The project picker action is independent from dirty project source.
        editor = page.locator(".cm-content")
        editor.press("Control+End")
        page.keyboard.insert_text("<!-- keep draft -->")
        expect(page.locator("[data-run-active-file]")).to_be_disabled()
        expect(play).to_be_enabled()
        play.press("Enter")
        play.dispatch_event("click")
        expect(play).to_be_disabled()
        expect(play).to_be_enabled()
        expect(panel).to_be_hidden()
        expect(editor).to_contain_text("keep draft")
        assert rec()["calls"] == [[None]]

        row("Other.slnx").click()
        expect(play).to_have_attribute("data-launch-executable","picker")
        row("Game Suite.sln").click()
        expect(play).to_have_attribute("data-launch-executable","picker")
        page.evaluate("()=>{exeFixture.outcome='error'}")
        play.click()
        expect(page.get_by_role("status").filter(has_text="Arquivo .exe não aprovado.")).to_be_visible()
        expect(panel).to_be_hidden()
        assert rec()["calls"][-1] == [None]

        expect(row("Shortcut.exe")).to_be_disabled()
        row("Shortcut.exe").dispatch_event("contextmenu")
        expect(page.get_by_role("menuitem",name="Executar este .exe",exact=True)).to_have_count(0)
        page.keyboard.press("Escape")
        row("Existing Game.EXE").click(button="right")
        source_item = page.get_by_role("menuitem",name="Executar este .exe",exact=True)
        expect(source_item).to_be_visible()
        assert "runner-id" not in rec()["reads"]
        page.evaluate("()=>{exeFixture.outcome='success'}")
        source_item.click()
        expect(panel).to_be_visible()
        expect(terminal.get_by_text("Existing Game.EXE · iniciado sem compilar",exact=False)).to_be_visible()
        assert rec()["calls"][-1] == ["runner-id"] and "runner-id" not in rec()["reads"]
        expect(terminal.get_by_role("textbox",name="Comando da sessão")).to_have_count(0)
        terminal.get_by_role("button",name="Encerrar sessão",exact=True).click()
        expect(terminal.get_by_text("Última parte final",exact=False)).to_be_visible()
        terminal.get_by_role("button",name="Remover sessão encerrada",exact=True).click()

        row("Existing Game.EXE").click()
        expect(page.locator(".hex-grid")).to_be_visible()
        expect(play).to_have_accessible_name("Executar este .exe")
        expect(play).to_have_attribute("data-launch-executable","file")
        play.click()
        expect(terminal.get_by_text("Existing Game.EXE · iniciado sem compilar",exact=False)).to_be_visible()
        assert rec()["calls"][-1] == ["runner-id"]

        # Native picker result selects the new session; the binary is not reused implicitly.
        row("Game Suite.sln").click()
        play.click()
        expect(terminal.get_by_text("Picked Game.exe · iniciado sem compilar",exact=False)).to_be_visible()
        assert rec()["calls"] == [[None], [None], ["runner-id"], ["runner-id"], [None]]
        assert page.evaluate("()=>modeCalls.length + gameFixture.calls.length + runFixture.saves.length + panelFixture.input.length") == 0
        assert not errors, errors
        browser.close()
    print("PASS: separate visible solution/project Play, exact selected .exe including hex, native cancel/errors, no build/save/argv, Terminal selection and Stop.")


if __name__ == "__main__":
    test()

"""Browser acceptance for a saved vcxproj Build and Run without a debugger."""
import os

from playwright.sync_api import expect, sync_playwright

from run_modes import MODES
from smoke import served


MOCK = MODES + r"""
const capGame = api.session_run_capability;
const gameRecords=window.gameFixture = {lookups:[],calls:[],outcome:'cancel'};
entries.push(
  {id:'game-project',name:'Sample Game.VCXPROJ',kind:'file'},
  {id:'other-game',name:'Another Game.vcxproj',kind:'file'},
  {id:'native-lib',name:'Utilities.vcxproj',kind:'file'},
  {id:'no-tool',name:'Missing MSBuild.vcxproj',kind:'file'},
  {id:'stale-game',name:'Stale Game.vcxproj',kind:'file'},
);
for (const id of ['game-project','other-game','native-lib','no-tool','stale-game'])
  docs[id]={text:'<Project />\n',language:'XML'};
api.session_run_capability=id=>{
  if (!['game-project','other-game','native-lib','no-tool','stale-game'].includes(id)) return capGame(id);
  return ok({supported:true,available:true,action:'build',
    actions:[action('build','MSBuild'),action('release','MSBuild')],
    gameBuildAndRun:id!=='native-lib',gameBuildAndRunAvailable:id!=='no-tool',
    gameBuildAndRunReason:id==='no-tool'?'MSBuild do Visual Studio não está disponível.':undefined
  });
};
api.session_game_configurations=id=>{
  gameRecords.lookups.push(id);
  if(id==='stale-game')return ok([]);
  if(id==='other-game')return ok([{configuration:'Custom',platform:'ARM64'}]);
  return new Promise(resolve=>setTimeout(()=>resolve({ok:true,data:[
    {configuration:'Debug',platform:'Win32'}, {configuration:'Debug',platform:'x64'},
    {configuration:'Release',platform:'x64'}, {configuration:'Release',platform:'ARM64'},
  ]}),110));
};
api.session_game_build_and_run=(id,configuration,platform)=>{
  const outcome=gameRecords.outcome;
  gameRecords.calls.push([id,configuration,platform]);
  return new Promise(resolve=>setTimeout(()=>{
    if (outcome==='cancel') return resolve({ok:true,data:null});
    if (outcome==='error') return resolve({ok:false,error:'Projeto mudou no disco.'});
    const row=begin('python','run','workspace','pipes');
    row.label='Jogo · '+configuration+' | '+platform; row.profile='msbuild';
    sessions.get(row.id).append('Build concluído, jogo aberto sem depurador.\n');
    resolve({ok:true,data:row});
  },300));
};
"""

def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1024, "height": 740}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        dialog = page.locator("[data-game-build-dialog]")
        configuration = dialog.get_by_role("combobox", name="Configuração", exact=True)
        platform = dialog.get_by_role("combobox", name="Plataforma", exact=True)
        submit = dialog.locator("[data-game-build-run]")
        terminal = page.locator('[data-tool-content="terminal"]')
        panel = page.locator(".workbench-bottom")

        def open_file(name):
            tree.get_by_role("button", name=name, exact=True).click()

        def item(keyboard=False):
            trigger = page.locator("[data-active-editor-actions] [data-run-file-options]")
            if keyboard:
                trigger.press("ArrowDown")
            else:
                trigger.click()
            return page.get_by_role("menuitem", name="Compilar e executar", exact=True)

        def record():
            return page.evaluate("()=>gameFixture")

        open_file("Utilities.vcxproj")
        expect(item()).to_have_count(0)
        page.keyboard.press("Escape")
        open_file("Missing MSBuild.vcxproj")
        unavailable = item()
        expect(unavailable).to_be_disabled()
        expect(unavailable).to_have_attribute("title", "MSBuild do Visual Studio não está disponível.")
        page.keyboard.press("Escape")
        assert record()["lookups"] == [] and record()["calls"] == []

        open_file("Stale Game.vcxproj")
        item().click()
        expect(dialog.get_by_role("status")).to_have_text("Nenhuma configuração de aplicativo foi encontrada neste projeto.")
        expect(submit).to_be_disabled()
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)

        open_file("Sample Game.VCXPROJ")
        editor = page.locator(".cm-content")
        editor.press("Control+End")
        page.keyboard.insert_text("<!-- draft -->")
        expect(item()).to_be_disabled()
        page.keyboard.press("Escape")
        editor.press("Control+z")

        item(keyboard=True).press("Enter")
        expect(dialog).to_have_accessible_name("Compilar e executar")
        expect(dialog.get_by_text("Sample Game.VCXPROJ", exact=True)).to_be_visible()
        expect(configuration).to_be_focused()
        assert configuration.locator("option").all_text_contents() == ["Selecionar…", "Debug", "Release"]
        expect(platform).to_be_disabled()
        expect(submit).to_be_disabled()
        configuration.select_option("Debug")
        assert platform.locator("option").all_text_contents() == ["Selecionar…", "Win32", "x64"]
        platform.select_option("Win32")
        expect(submit).to_be_enabled()
        configuration.select_option("Release")
        assert platform.locator("option").all_text_contents() == ["Selecionar…", "x64", "ARM64"]
        expect(submit).to_be_disabled()
        expect(platform).to_have_value("")
        platform.select_option("ARM64")
        assert record()["calls"] == []
        submit.click()
        submit.dispatch_event("click")
        expect(submit).to_be_disabled()
        expect(submit).to_be_enabled()  # native confirmation cancelled
        expect(panel).to_be_hidden()
        assert record()["calls"] == [["game-project","Release","ARM64"]]

        page.evaluate("()=>{gameFixture.outcome='error'}")
        submit.click()
        expect(dialog.get_by_role("alert")).to_have_text("Projeto mudou no disco.")
        expect(panel).to_be_hidden()
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(page.locator("[data-run-file-options]")).to_be_focused()

        # Use the exact other pane's project when the active editor is a different vcxproj.
        main = page.locator('[data-editor-group="main"]')
        page.locator("[data-editor-group-new]").click()
        side = page.locator("[data-editor-group]").nth(1)
        open_file("Another Game.vcxproj")
        expect(side.get_by_role("tab", name="Another Game.vcxproj", exact=True)).to_be_visible()
        expect(side).to_have_attribute("data-active-group","true")
        page.evaluate("()=>{gameFixture.outcome='success'}")
        main.get_by_role("tab",name="Sample Game.VCXPROJ",exact=True).click()
        expect(main).to_have_attribute("data-active-group","true")
        item().click()
        expect(dialog.get_by_text("Sample Game.VCXPROJ", exact=True)).to_be_visible()
        configuration.select_option("Debug")
        platform.select_option("x64")
        submit.click()
        expect(dialog).to_have_count(0)
        expect(terminal.get_by_text("jogo aberto sem depurador.", exact=False)).to_be_visible()
        expect(page.locator('[data-tool-content="debug"]')).to_be_hidden()
        expect(terminal.get_by_role("textbox", name="Comando da sessão")).to_have_count(0)
        assert record()["calls"][-1] == ["game-project","Debug","x64"]
        assert page.evaluate("()=>modeCalls.length + panelFixture.input.length") == 0
        terminal.get_by_role("button", name="Encerrar sessão", exact=True).click()
        expect(terminal.get_by_text("Última parte final", exact=False)).to_be_visible()
        terminal.get_by_role("button", name="Remover sessão encerrada", exact=True).click()
        assert page.evaluate("()=>panelFixture.stopped.length") == 1
        assert not errors, errors
        browser.close()
    print("PASS: eligible .vcxproj only, valid Debug/Release/platform pairs, exact target, no debugger/auto-run, native cancel/error guard, selectable Terminal output, Stop and Remove.")


if __name__ == "__main__":
    test()

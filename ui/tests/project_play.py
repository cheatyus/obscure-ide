"""Packaged editor: Visual Studio project controls and separate Start / Build APIs."""
import os

from playwright.sync_api import expect, sync_playwright

from launch_existing_executable import MOCK as EXE_FIXTURE
from smoke import served


MOCK = EXE_FIXTURE + r"""
const project=window.projectFixture={lookups:[],calls:[],builds:[],outcome:'cancel',remembered:null};
const pair=(configuration,platform)=>({configuration,platform});
const game={id:'title-token-game',name:'Game',configurations:[pair('Debug','x64'),pair('Release','x64')]};
const a={id:'title-token-a',name:'Game UI',configurations:[pair('Debug','x64'),pair('Release','Any CPU')]};
const b={id:'title-token-b',name:'Tools',configurations:[pair('Debug','x64'),pair('Release','Any CPU')]};
api.session_project_run_targets=id=>{
  project.lookups.push(id);
  const result=id==='game-project'?[game]:id!=='solution'?[]:[a,b].map(row=>
    project.remembered?.target===row.id ? {...row,preferred:true,preferredConfiguration:project.remembered.pair} : row);
  return new Promise(resolve=>setTimeout(()=>resolve({ok:true,data:result}),110));
};
api.session_project_build_configurations=id=>ok(
  id==='game-project'?game.configurations:
  id==='solution'?[...a.configurations,pair('Release','Win32')]:
  id==='native-lib'?[pair('Debug','x64')]:[]);
function nativeResult(label){
  const row=begin('python','run','workspace','pipes');
  row.label=label; row.profile='msbuild';
  sessions.get(row.id).append(label+'\n');
  return {ok:true,data:row};
}
api.session_project_run=(id,target,configuration,platform,...extra)=>{
  project.calls.push([id,target,configuration,platform,...extra]);
  const requested=project.outcome;
  return new Promise(resolve=>setTimeout(()=>{
    if(requested==='cancel')return resolve({ok:true,data:null});
    if(id==='solution')project.remembered={target,pair:pair(configuration,platform)};
    resolve(nativeResult(target+' · '+configuration+' | '+platform+' · iniciado sem compilar'));
  },280));
};
api.session_project_build=(id,configuration,platform,...extra)=>{
  project.builds.push([id,configuration,platform,...extra]);
  return Promise.resolve(nativeResult('Build '+configuration+' | '+platform+' · sem iniciar'));
};
"""

def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1060, "height": 770}, device_scale_factor=1.25)
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda cause: errors.append(str(cause)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        toolbar = page.locator("[data-project-start-toolbar]")
        play = toolbar.locator("[data-launch-project]")
        build = toolbar.locator("[data-run-active-file]")
        config = toolbar.locator("[data-project-run-configuration]")
        platform = toolbar.locator("[data-project-run-platform]")
        options = toolbar.locator("[data-run-file-options]")
        terminal = page.locator('[data-tool-content="terminal"]')
        panel = page.locator(".workbench-bottom")
        dialog = page.locator("[data-project-run-dialog]")
        target = dialog.locator("[data-project-run-target]")
        submit = dialog.locator("[data-project-run-submit]")
        def open_file(name):
            tree.get_by_role("button",name=name,exact=True).click()
        def records():
            return page.evaluate("()=>projectFixture")
        def mode(label):
            options.click()
            return page.get_by_role("menuitem",name=label,exact=True)
        def stop():
            terminal.get_by_role("button",name="Encerrar sessão",exact=True).click()
            expect(terminal.get_by_text("Última parte final",exact=False)).to_be_visible()

        open_file("sample.cpp")
        expect(toolbar).to_have_count(0)
        expect(page.locator("[data-run-active-file]")).to_have_count(0)
        open_file("Sample Game.VCXPROJ")
        expect(toolbar).to_have_count(1)
        expect(config).to_have_value("Debug")
        expect(platform).to_have_value("x64")
        expect(play).to_have_accessible_name("Iniciar sem depurar")
        expect(play).to_have_attribute("aria-keyshortcuts","Ctrl+F5")
        expect(play).to_have_attribute("aria-description","Executa o resultado já compilado, sem compilar.")
        expect(build).to_have_attribute("data-file-action","build")
        expect(toolbar.get_by_role("button",name="Iniciar com depuração",exact=True)).to_have_count(0)
        assert records()["lookups"] == ["game-project"]
        assert records()["calls"] == [] and records()["builds"] == []

        # A project draft does not get saved or trigger Build from Start.
        editor=page.locator(".cm-content")
        editor.press("Control+End")
        page.keyboard.insert_text("<!-- draft -->")
        expect(build).to_be_disabled()
        expect(play).to_be_enabled()
        editor.press("Control+Shift+b")
        assert records()["builds"] == []
        play.press("Enter")
        play.dispatch_event("click")
        expect(play).to_be_disabled()
        expect(play).to_be_enabled()
        expect(dialog).to_have_count(0)
        expect(panel).to_be_hidden()
        assert records()["calls"] == [["game-project","title-token-game","Debug","x64"]]
        expect(editor).to_contain_text("<!-- draft -->")
        editor.press("Control+z")

        page.evaluate("()=>{projectFixture.outcome='success'}")
        config.select_option("Release")
        expect(platform).to_have_value("x64")
        editor.press("Control+F5")
        expect(terminal.locator(".wb-log").get_by_text("title-token-game · Release | x64 · iniciado sem compilar",exact=False)).to_be_visible()
        expect(dialog).to_have_count(0)
        stop()

        # Only an actual startup ambiguity opens a dialog; pair is already chosen.
        open_file("Game Suite.sln")
        expect(config).to_have_value("Debug")
        expect(platform).to_have_value("x64")
        config.select_option("Release")
        options_for_platform=platform.locator("option").all_text_contents()
        assert options_for_platform == ["Plataforma", "Any CPU", "Win32"], options_for_platform
        platform.select_option("Win32")
        expect(build).to_be_enabled()
        expect(play).to_be_disabled()  # buildable but no startup app for this pair
        platform.select_option("Any CPU")
        expect(play).to_be_enabled()
        play.click()
        expect(dialog).to_have_accessible_name("Iniciar sem depurar")
        expect(dialog).to_contain_text("Release | Any CPU")
        expect(target).to_be_focused()
        expect(submit).to_be_disabled()
        assert len(records()["calls"]) == 2
        assert target.locator("option").all_text_contents() == ["Selecionar…", "Game UI", "Tools"]
        target.select_option(label="Tools")
        submit.click()
        expect(dialog).to_have_count(0)
        expect(terminal.locator(".wb-log").get_by_text("title-token-b · Release | Any CPU · iniciado sem compilar",exact=False)).to_be_visible()
        assert records()["calls"][-1] == ["solution","title-token-b","Release","Any CPU"]

        play.click()
        page.wait_for_function("()=>projectFixture.calls.length===4")
        expect(dialog).to_have_count(0)
        expect(play).to_be_enabled()
        assert records()["calls"][-1] == ["solution","title-token-b","Release","Any CPU"]
        mode("Escolher projeto de inicialização…").click()
        expect(dialog).to_be_visible()
        expect(target).to_have_value("title-token-b")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(options).to_be_focused()
        assert len(records()["calls"]) == 4

        expect(build).to_have_accessible_name("Compilar solução")
        expect(build).to_have_attribute("aria-keyshortcuts","Ctrl+Shift+B")
        editor.press("Control+Shift+b")
        expect(terminal.locator(".wb-log").get_by_text("Build Release | Any CPU · sem iniciar",exact=False)).to_be_visible()
        assert records()["builds"] == [["solution","Release","Any CPU"]]
        assert len(records()["calls"]) == 4
        sidebar=page.locator(".primary-side")
        expect(sidebar).to_be_visible()
        editor.press("Control+b")
        expect(sidebar).to_be_hidden()
        editor.press("Control+b")
        expect(sidebar).to_be_visible()

        open_file("Utilities.vcxproj")
        expect(config).to_have_value("Debug")
        expect(build).to_be_enabled()
        expect(play).to_be_disabled()
        open_file("Sample Game.VCXPROJ")
        expect(mode("Compilar e executar")).to_be_visible()
        expect(page.get_by_role("menuitem",name="Escolher e executar .exe…",exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        assert page.evaluate("()=>exeFixture.calls.length+modeCalls.length+gameFixture.calls.length+runFixture.saves.length") == 0
        assert not errors, errors
        browser.close()
    print("PASS: one VS-style project strip; exact configuration/platform incl. Any CPU; native Start without build vs configured Build without launch; ambiguity only, shortcuts, no picker fallback.")


if __name__ == "__main__":
    test()

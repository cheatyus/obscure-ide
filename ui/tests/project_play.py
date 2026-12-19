"""Packaged frontend: incremental project Play and only genuine startup ambiguity."""
import os

from playwright.sync_api import expect, sync_playwright

from launch_existing_executable import MOCK as EXE_FIXTURE
from smoke import served


MOCK = EXE_FIXTURE + r"""
const project=window.projectFixture={lookups:[],calls:[],outcome:'cancel',remembered:null};
const pair=(configuration,platform)=>({configuration,platform});
const a={id:'title-token-a',name:'Game',configurations:[pair('Debug','x64'),pair('Release','x64')]};
const b={id:'title-token-b',name:'Tools',configurations:[pair('Debug','Win32'),pair('Release','ARM64')]};
api.session_project_run_targets=id=>{
  project.lookups.push(id);
  const result=id==='game-project'?[a]:id!=='solution'?[]:[a,b].map(row=>
    project.remembered?.target===row.id ? {...row,preferred:true,preferredConfiguration:project.remembered.pair} : row);
  return new Promise(resolve=>setTimeout(()=>resolve({ok:true,data:result}),110));
};
api.session_project_run=(id,target,configuration,platform,...extra)=>{
  project.calls.push([id,target,configuration,platform,...extra]);
  const requested=project.outcome;
  return new Promise(resolve=>setTimeout(()=>{
    if(requested==='cancel')return resolve({ok:true,data:null});
    if(id==='solution')project.remembered={target,pair:pair(configuration,platform)};
    const row=begin('python','run','workspace','pipes');
    row.label=target+' · '+configuration+' | '+platform;
    row.profile='msbuild';
    sessions.get(row.id).append(row.label+' · incremental concluído\n');
    resolve({ok:true,data:row});
  },280));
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
        play = page.locator("[data-launch-project]")
        build = page.locator("[data-run-active-file]")
        options = page.locator("[data-run-file-options]")
        terminal = page.locator('[data-tool-content="terminal"]')
        panel = page.locator(".workbench-bottom")
        dialog = page.locator("[data-project-run-dialog]")
        target = dialog.locator("[data-project-run-target]")
        config = dialog.locator("[data-project-run-configuration]")
        platform = dialog.locator("[data-project-run-platform]")
        submit = dialog.locator("[data-project-run-submit]")
        def open_file(name):
            tree.get_by_role("button",name=name,exact=True).click()
        def records():
            return page.evaluate("()=>projectFixture")
        def mode(label):
            options.click()
            return page.get_by_role("menuitem",name=label,exact=True)

        open_file("sample.cpp")
        expect(play).to_have_count(0)
        expect(build).to_have_count(0)
        open_file("Sample Game.VCXPROJ")
        expect(play).to_have_accessible_name("Executar projeto")
        expect(play).to_have_attribute("aria-description","Compila apenas o necessário e executa o projeto.")
        expect(build).to_have_attribute("data-file-action","build")
        expect(page.locator("[data-launch-executable='picker']")).to_have_count(0)
        assert records()["lookups"] == []

        # Dirty project metadata is not saved or quietly built.
        editor=page.locator(".cm-content")
        editor.press("Control+End")
        page.keyboard.insert_text("<!-- draft -->")
        expect(play).to_be_disabled()
        play.dispatch_event("click")
        assert records()["lookups"] == []
        editor.press("Control+z")
        expect(play).to_be_enabled()

        play.press("Enter")
        play.dispatch_event("click")
        expect(play).to_be_disabled()
        expect(play).to_be_enabled()
        expect(dialog).to_have_count(0)
        expect(panel).to_be_hidden()
        assert records()["calls"] == [["game-project","title-token-a","Debug","x64"]]
        assert records()["lookups"] == ["game-project"]

        page.evaluate("()=>{projectFixture.outcome='success'}")
        play.click()
        expect(terminal.get_by_text("title-token-a · Debug | x64 · incremental concluído",exact=False)).to_be_visible()
        expect(dialog).to_have_count(0)
        terminal.get_by_role("button",name="Encerrar sessão",exact=True).click()
        expect(terminal.get_by_text("Última parte final",exact=False)).to_be_visible()

        # A multi-startup solution offers projects, not executable paths.
        open_file("Game Suite.sln")
        play.click()
        expect(dialog).to_have_accessible_name("Executar projeto")
        expect(target).to_be_focused()
        expect(config).to_be_disabled()
        expect(platform).to_be_disabled()
        expect(submit).to_be_disabled()
        assert len(records()["calls"]) == 2
        assert target.locator("option").all_text_contents() == ["Selecionar…", "Game", "Tools"]
        target.select_option(label="Tools")
        config.select_option("Release")
        expect(platform).to_have_value("ARM64")
        expect(submit).to_be_enabled()
        submit.click()
        expect(dialog).to_have_count(0)
        expect(terminal.get_by_text("title-token-b · Release | ARM64 · incremental concluído",exact=False)).to_be_visible()
        assert records()["calls"][-1] == ["solution","title-token-b","Release","ARM64"]

        # On later launches the native preferred target+pair wins; the menu can change it.
        play.click()
        page.wait_for_function("()=>projectFixture.calls.length===4")
        expect(dialog).to_have_count(0)
        expect(play).to_be_enabled()
        assert records()["calls"][-1] == ["solution","title-token-b","Release","ARM64"]
        mode("Escolher projeto de inicialização…").click()
        expect(dialog).to_be_visible()
        expect(target).to_have_value("title-token-b")
        expect(config).to_have_value("Release")
        expect(platform).to_have_value("ARM64")
        target.select_option(label="Game")
        expect(config).to_have_value("Debug")
        expect(platform).to_have_value("x64")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(options).to_be_focused()
        assert len(records()["calls"]) == 4

        open_file("Other.slnx")
        play.click()
        expect(page.get_by_role("status").filter(has_text="Nenhum projeto de inicialização foi encontrado.")).to_be_visible()
        expect(dialog).to_have_count(0)
        open_file("Sample Game.VCXPROJ")
        expect(mode("Compilar e executar")).to_be_visible()
        expect(page.get_by_role("menuitem",name="Escolher e executar .exe…",exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        assert page.evaluate("()=>exeFixture.calls.length+modeCalls.length+gameFixture.calls.length+runFixture.saves.length") == 0
        assert not errors, errors
        browser.close()
    print("PASS: incremental project Play, exact Debug|x64 default, native cancel, genuine startup ambiguity, remembered target, explicit selector, no fallback to manual .exe or other build commands.")


if __name__ == "__main__":
    test()

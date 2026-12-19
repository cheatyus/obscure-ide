"""Production toolbar Stop owns the run token; automatic sessions reuse purpose slots."""
import os
import re

from playwright.sync_api import expect, sync_playwright
from project_play import MOCK as PROJECT_FIXTURE
from smoke import served


MOCK = PROJECT_FIXTURE + r"""
const lifecycle=window.fixtureSlots={runs:[],builds:[],waitingBuild:false};
const slots={};
function automatic(slot,label){
  const old=slots[slot];
  if(old && sessions.get(old)?.running) return {ok:false,error:'Automatic slot is already running.'};
  const row=begin('python','run','workspace','pipes');
  row.label=label;
  row.slot=slot;
  if(old)row.replacesId=old;
  slots[slot]=row.id;
  lifecycle[slot==='run'?'runs':'builds'].push(row.id);
  sessions.get(row.id).append('START '+label+'\n');
  return {ok:true,data:row};
}
api.session_project_run=()=>Promise.resolve(automatic('run','Game '+(lifecycle.runs.length+1)));
api.session_project_build=()=>new Promise(resolve=>{
  lifecycle.waitingBuild=true;
  window.finishBuild=()=>{
    lifecycle.waitingBuild=false;
    resolve(automatic('build','Build '+(lifecycle.builds.length+1)));
  };
});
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
        tree=page.locator(".tree")
        tree.get_by_role("button",name="Sample Game.VCXPROJ",exact=True).click()
        toolbar=page.locator("[data-project-start-toolbar]")
        play=toolbar.locator("[data-launch-project]")
        build=toolbar.locator("[data-file-action=build]")
        top_stop=page.locator("[data-stop-play]")
        terminal=page.locator('[data-tool-content="terminal"]')
        session_picker=terminal.get_by_role("button",name="Selecionar sessão",exact=True)
        editor=page.locator(".cm-content")

        def show_sessions():
            session_picker.click()
            return page.get_by_role("listbox",name="Selecionar sessão",exact=True)

        expect(top_stop).to_have_count(1)
        expect(page.locator("[data-active-editor-actions] [data-stop-play]")).to_have_count(1)
        expect(page.locator(".statusbar [data-stop-play]")).to_have_count(0)
        expect(top_stop).to_be_disabled()
        editor.press("Control+j")
        terminal.get_by_role("button",name="Nova sessão",exact=True).click()
        command=terminal.get_by_role("textbox",name="Comando da sessão")
        command.fill("draft for the manual shell")

        play.click()
        expect(terminal.locator(".wb-log")).to_contain_text("START Game 1")
        expect(top_stop).to_have_accessible_name("Parar execução")
        expect(top_stop).to_have_attribute("aria-description","Game 1")
        expect(top_stop).to_be_enabled()
        expect(play).to_be_disabled()
        play.dispatch_event("click")
        assert len(page.evaluate("()=>fixtureSlots.runs")) == 1
        show_sessions().get_by_role("option",name=re.compile(r"^1\.")).click()
        expect(command).to_have_value("draft for the manual shell")

        # A pending unrelated Build must not swallow Stop or change its target.
        expect(build).to_be_enabled()
        build.click()
        page.wait_for_function("()=>fixtureSlots.waitingBuild")
        expect(top_stop).to_be_enabled()
        top_stop.click()
        top_stop.dispatch_event("click")
        page.wait_for_function("()=>panelFixture.stopped.length===1")
        assert page.evaluate("()=>panelFixture.stopped[0]===fixtureSlots.runs[0]")
        expect(command).to_have_value("draft for the manual shell")
        page.evaluate("()=>finishBuild()")
        expect(terminal.locator(".wb-log")).to_contain_text("START Build 1")
        expect(top_stop).to_be_disabled()
        expect(play).to_be_enabled()

        play.click()
        expect(terminal.locator(".wb-log")).to_contain_text("START Game 2")
        options=show_sessions().get_by_role("option")
        expect(options).to_have_count(3)
        expect(options.filter(has_text="Game 1")).to_have_count(0)
        expect(options.filter(has_text="Build 1")).to_have_count(1)
        page.keyboard.press("Escape")

        # Leaving the project keeps its Stop in the same top toolbar; a different process
        # stays selected and running, and it survives automatic run replacement.
        tree.get_by_role("button",name="app.js",exact=True).click()
        expect(toolbar).to_have_count(0)
        expect(top_stop).to_have_count(1)
        expect(page.locator("[data-active-editor-actions] [data-stop-play]")).to_be_enabled()
        top_stop.click()
        page.wait_for_function("()=>panelFixture.stopped.length===2")
        assert page.evaluate("()=>panelFixture.stopped[1]===fixtureSlots.runs[1]")
        expect(page.locator("[data-stop-play]:not([aria-disabled=true])")).to_have_count(0)
        tree.get_by_role("button",name="Sample Game.VCXPROJ",exact=True).click()
        play.click()
        expect(terminal.locator(".wb-log")).to_contain_text("START Game 3")
        options=show_sessions().get_by_role("option")
        expect(options).to_have_count(3)
        expect(options.filter(has_text="Game 2")).to_have_count(0)
        expect(options.filter(has_text="Build 1")).to_have_count(1)
        options.filter(has_text="Build 1").click()
        expect(terminal.locator(".wb-log")).to_contain_text("START Build 1")
        assert page.evaluate("()=>panelFixture.stopped.every(id=>fixtureSlots.runs.includes(id))")
        assert page.evaluate("()=>panelFixture.input.length") == 0
        terminal.get_by_role("button",name="Encerrar sessão",exact=True).click()
        expect(terminal.get_by_role("button",name="Remover sessão encerrada",exact=True)).to_be_enabled()
        build.click()
        page.wait_for_function("()=>fixtureSlots.waitingBuild")
        page.evaluate("()=>finishBuild()")
        expect(terminal.locator(".wb-log")).to_contain_text("START Build 2")
        options=show_sessions().get_by_role("option")
        expect(options).to_have_count(3)
        expect(options.filter(has_text="Build 1")).to_have_count(0)
        expect(options.filter(has_text="Game 3")).to_have_count(1)
        page.keyboard.press("Escape")

        # Synthetic xterm focus can be outside the panel; the global editor
        # capture handler must leave its keys alone and preserve raw listeners.
        page.evaluate("""()=>{
          const mount=document.createElement("div"); mount.className="xterm";
          const control=document.createElement("textarea");
          mount.append(control); document.body.append(mount); window.terminalKeys=[];
          control.addEventListener("keydown",event=>terminalKeys.push(event.key));control.focus();
        }""")
        for key in ("Escape","ArrowUp","Control+c","Control+v"):
            page.keyboard.press(key)
        assert page.evaluate("()=>terminalKeys.filter(k=>k!=='Control')") == ["Escape","ArrowUp","c","v"]
        assert not errors, errors
        browser.close()
    print("PASS: one reusable Run row, exact separate Stop during pending Build, manual drafts and Build preserved, fallback Stop, xterm focus owns keys.")


if __name__ == "__main__":
    test()

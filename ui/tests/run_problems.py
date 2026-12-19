"""Compiled-workbench regression: terminal output becomes safe, scoped Problems."""
import os
import re

from playwright.sync_api import expect, sync_playwright

from bottom_panel import FIXTURE
from context_menu import served

MOCK = FIXTURE + r"""
entries.push({id:'script',name:'broken.py',kind:'file'},
  {id:'native',name:'fixture.vcxproj',kind:'file'});
docs.script={text:'a = 1\nb = 2\nc = 3\nprint(a+b+c)\n',language:'Python'};
docs.native={text:'<Project>\n\n\n  <ItemGroup />\n</Project>\n',language:'XML'};
runtime.msbuild={label:'MSBuild',available:true,kind:'run'};
const run=window.fixtureProblems={launches:[],identified:[],sourceVersions:{}};
const api=window.pywebview.api;
api.diagnose_text=()=>ok([]);
api.entry_paths=id=>{
  run.identified.push(id);
  const file=entries.find(x=>x.id===id);
  if(!file) throw Error('Never look up subprocess paths');
  return ok({absolute:'C:\\Owned\\'+file.name,relative:file.name});
};
api.session_run_capability=id=>ok(['script','native'].includes(id)
  ? {supported:true,available:true,action:id==='script'?'run':'build'} : {supported:false,available:false});
const runFile=(_,id)=>{
  run.launches.push(id);
  const version=run.sourceVersions[id]=(run.sourceVersions[id]??0)+1;
  const profile=id==='script'?'python':'msbuild';
  const session=begin(profile,'run','Owned','pipes');
  const task=sessions.get(session.id);
  session.label=entries.find(row=>row.id===id).name;
  if(id==='script'&&version===1){
    task.append('Traceback (most recent call last):\r\n', 'stderr');
    task.append('  File "C:\\Other\\broken.py", line 99\nNameError: чужой файл\n','stderr');
    task.append('  File "C:\\Owned\\broken.py", line 4\r\n    print(a+b+c)\n         ^\nSyn','stderr');
    task.append('taxError: expected terminal marker','stderr');
  } else if(id==='native') {
    const m="C:\\Owned\\fixture.vcxproj(4): warning MSB8005: manifest warning";
    task.append(m+'\r\n\u001b[33m');
    task.append(m+'\u001b[0m\n');
  } else task.append('Clean run\n');
  task.running=false;
  return ok({...session,sourceId:id,action:id==='script'?'run':'build'});
};
api.session_run_file=runFile;
api.session_file_action=runFile;
"""


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1280, "height": 815})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        tree = page.locator(".tree")
        toggle = page.locator(".workbench-bottom").get_by_role("tab", name=re.compile("^Problemas"))
        terminal = page.locator('[data-tool-content="terminal"]')
        editor_output = page.locator("[data-editor-run-console]")
        panel = page.locator(".workbench-bottom")
        problems = page.locator('[data-tool-content="problems"]')
        play = page.locator("[data-run-active-file]")
        def open_file(name):
            tree.get_by_role("button", name=name, exact=True).click()
        open_file("broken.py")
        expect(play).to_be_enabled()
        play.click()
        expect(editor_output.locator(".wb-log")).to_contain_text("SyntaxError: expected terminal marker")
        expect(panel).to_be_hidden()
        page.keyboard.press("Control+j")
        expect(toggle).to_be_visible()
        toggle.click()
        local = problems.get_by_role("button", name=re.compile("SyntaxError: expected terminal marker"))
        foreign = problems.locator("span.wb-row").filter(has_text="NameError: чужой файл")
        expect(local).to_contain_text("Linha 4, coluna 6 · Python")
        expect(local.locator('[data-level=error]')).to_be_visible()
        expect(foreign).to_be_visible()
        expect(problems.get_by_role("button", name=re.compile("NameError"))).to_have_count(0)
        local.click()
        expect(editor_output).to_be_hidden()
        expect(page.locator(".cm-content")).to_be_visible()
        expect(page.locator(".statusbar")).to_contain_text("Ln 4, Col 6")

        open_file("fixture.vcxproj")
        expect(problems.get_by_role("button", name=re.compile("SyntaxError"))).to_have_count(0)
        expect(play).to_be_enabled()
        play.click()
        expect(terminal.locator(".wb-log")).to_contain_text("warning MSB8005")
        toggle.click()
        warning = problems.get_by_role("button", name=re.compile("manifest warning"))
        expect(warning).to_have_count(1)
        expect(warning).to_contain_text("Linha 4 · MSBuild MSB8005")
        expect(warning.locator('[data-level=warning]')).to_be_visible()
        warning.click()
        expect(page.locator(".statusbar")).to_contain_text("Ln 4, Col 1")
        problems.get_by_role("button", name="Mostrar avisos", exact=True).click()
        expect(warning).to_have_count(0)
        problems.get_by_role("button", name="Mostrar avisos", exact=True).click()
        expect(warning).to_be_visible()

        # A later confirmed run on the same source clears old diagnostics,
        # even after closing the later, clean output tab.
        open_file("broken.py")
        expect(play).to_be_enabled()
        play.click()
        expect(editor_output.locator(".wb-log")).to_contain_text("Clean run")
        page.get_by_role("button", name="Fechar aba da execução", exact=True).click()
        toggle.click()
        expect(problems.get_by_text(re.compile("SyntaxError|NameError"))).to_have_count(0)
        assert page.evaluate("fixtureProblems.identified.every(id=>['script','native'].includes(id))")
        assert page.evaluate("fixtureProblems.launches") == ["script", "native", "script"]
        assert not errors, errors
        browser.close()
    print("PASS: Problems maps confirmed terminal diagnostics, safe active-file jump, exact warnings, repeat and editor output close lifecycle.")


if __name__ == "__main__":
    test()

"""Exercise the integrated lower workbench with an isolated bridge fixture (no OS commands)."""
import os
import re
from playwright.sync_api import expect, sync_playwright
from smoke import served

FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const entries=[
  {id:'app',name:'app.js',kind:'file'},
  {id:'json',name:'broken.json',kind:'file'},
];
const docs={
  app:{text:'const n = 42;\nconsole.log(n);\n',language:'JavaScript'},
  json:{text:'{\n  invalid\n}\n',language:'JSON'},
};
const runtime={
  powershell:{label:'PowerShell',kind:'shell',available:true},
  cmd:{label:'CMD',kind:'shell',available:true},
  python:{label:'Python',kind:'repl',available:false},
  node:{label:'Node.js',kind:'repl',available:true},
};
const sessions=new Map();
const records={started:[],input:[],resized:[],stopped:[],debug:[],actions:[]};
window.panelFixture=records;
function begin(profile,kind,fid,transport='conpty') {
  const id='task-'+(sessions.size+1);
  const desc={id,profile,label:kind==='debug'?'Node.js · app.js':runtime[profile].label,kind,folder:fid,transport};
  const task={desc,running:true,debug:kind==='debug',paused:true,seq:0,lines:[],backlog:false};
  task.append=(text,stream='stdout')=>task.lines.push({seq:++task.seq,stream,text});
  task.append(kind==='debug'?'Node Inspector local em 127.0.0.1:45351\n':'Sessão aberta\r\n');
  sessions.set(id,task);
  return desc;
}
let prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
  load_preferences:()=>ok(prefs),save_preferences:value=>{prefs=value;return ok(value)},
  builtin_theme:()=>ok({}),list_plugins:()=>ok([]),set_dirty:()=>ok(null),
  choose_folder:()=>ok({id:'workspace',name:'Obscure demo'}),list_folder:()=>ok({items:entries,next_offset:null}),
  read_file:id=>ok({...docs[id],encoding:'UTF-8',newline:'LF'}),
  diagnose_text:()=>ok([{line:2,column:3,message:'JSON inválido',severity:'error',source:'JSON'}]),
  session_profiles:()=>ok(Object.entries(runtime).map(([id,x])=>({id,...x}))),
  session_start:(profile,folder)=>{
    records.started.push({profile,folder}); return ok(begin(profile,runtime[profile].kind,folder));
  },
  session_input:(id,text)=>{
    records.input.push({id,text}); const t=sessions.get(id);
    t.append('\x1b[32'); t.append('mEntrada aceita: '+text+'\x1b[0m\r');
    t.append('\n\x1b]8;;file:///TEXTO_OCULTO'); t.append('\x1b\\<img alt="Exemplo de markup">\n');
    return ok({written:text.length+1});
  },
  session_poll:(id,after)=>{
    const t=sessions.get(id);
    let chunks=t.lines.filter(c=>c.seq>after);
    const has_more=!t.running&&chunks.length>1;
    if (has_more) chunks=chunks.slice(0,1);
    return ok({
      chunks,next_cursor:chunks.at(-1)?.seq||after,running:t.running,
      exit_code:t.running?null:0,dropped:false,has_more,
      ports:t.debug&&t.running?[{host:'127.0.0.1',port:45351,kind:'node-inspector'}]:[],
    });
  },
  session_stop:id=>{
    records.stopped.push(id); const t=sessions.get(id);
    t.append('Primeira parte final\n');
    t.append('Última parte final\n');
    t.running=false;
    return ok({stopped:true});
  },
  session_resize:(id,cols,rows)=>{
    records.resized.push({id,cols,rows});return ok({resized:true});
  },
  session_debug_start:id=>{
    records.debug.push(id); return ok(begin('node','debug',null,'pipes'));
  },
  session_debug_state:id=>ok({connected:true,paused:sessions.get(id).paused,reason:'other',file:'app.js',line:2}),
  session_debug_action:(id,action)=>{
    records.actions.push(action);
    const t=sessions.get(id);t.paused=action!=='continue';t.append(action+'\n');
    return ok(true);
  },
}};
"""


def select(page, trigger, label, option):
    trigger.click()
    menu = page.get_by_role("listbox", name=label, exact=True)
    menu.get_by_role("option", name=re.compile("^" + re.escape(option))).click()
    expect(menu).to_have_count(0)
    expect(trigger).to_be_focused()


def assert_docked(page, panel):
    bounds = panel.bounding_box()
    stage = page.locator(".stage").bounding_box()
    minimap = page.locator(".obscure-minimap-shell:visible").bounding_box()
    expected_end = minimap["x"] if minimap else stage["x"] + stage["width"]
    assert abs(bounds["x"] - stage["x"]) < 2 and abs(bounds["x"] + bounds["width"] - expected_end) < 2, (bounds, stage, minimap)
    assert bounds["height"] <= stage["height"] * .45 + 2, (bounds, stage)
    head = panel.locator(".wb-head").bounding_box()
    close = panel.get_by_role("button", name="Ocultar painel inferior").bounding_box()
    assert 26 <= close["width"] <= 28 and abs(head["y"]+head["height"]/2-close["y"]-close["height"]/2) <= 1, (head, close)
    assert panel.locator("select").count() == 0


def test():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1180, "height": 740})
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        page.get_by_role("button", name="app.js", exact=True).click()
        panel = page.get_by_role("region", name="Painel inferior")
        toggle = page.get_by_role("button", name="Alternar painel inferior", exact=True)
        if not panel.is_visible():
            toggle.click()
        expect(panel).to_be_visible()
        assert page.evaluate("panelFixture.started.length") == 0
        panel.get_by_role("tab", name=re.compile("^Terminal")).click()
        assert_docked(page, panel)
        profile = panel.get_by_role("button", name="Opções de nova sessão", exact=True)
        expect(profile).to_be_enabled()
        profile.press("Enter")
        options = page.get_by_role("menu", name="Opções de nova sessão", exact=True)
        expect(options.get_by_role("menuitem", name="Python · indisponível")).to_be_disabled()
        expect(options.get_by_role("group", name="Perfil", exact=True)).to_be_visible()
        assert page.evaluate("panelFixture.started.length") == 0
        page.keyboard.press("Escape")
        expect(options).to_have_count(0)
        expect(profile).to_be_focused()
        profile.click()
        options.get_by_role("menuitem",name="PowerShell",exact=True).click()
        start = panel.get_by_role("button", name="Nova sessão", exact=True)
        command = panel.get_by_role("textbox", name="Comando da sessão")
        expect(command).to_be_focused()
        command.fill("echo Obscure")
        command.press("Enter")
        log = panel.locator(".wb-log")
        expect(log).to_contain_text("Entrada aceita: echo Obscure")
        expect(log).to_contain_text('<img alt="Exemplo de markup">')
        assert log.locator("img").count() == 0 and "TEXTO_OCULTO" not in log.inner_text()
        command.press("Control+f")
        find=panel.get_by_role("searchbox",name="Buscar na saída",exact=True)
        expect(find).to_be_focused()
        find.fill("echo Obscure")
        expect(log.locator("mark")).to_contain_text("echo Obscure")
        panel.get_by_role("button",name="Fechar busca na saída",exact=True).click()
        command.press("ArrowUp")
        expect(command).to_have_value("echo Obscure")
        assert page.evaluate("panelFixture.started[0].folder") == "workspace"
        expect(start).to_have_attribute("title","Nova sessão · CMD")
        start.click()
        chooser = panel.get_by_role("button", name="Selecionar sessão", exact=True)
        expect(chooser).to_have_attribute("data-selected-value", "task-2")
        chooser.click()
        session_options = page.get_by_role("listbox", name="Selecionar sessão", exact=True)
        expect(session_options.get_by_role("option")).to_have_count(2)
        session_options.get_by_role("option", name=re.compile("1. PowerShell")).click()
        panel.get_by_role("button", name="Ocultar painel inferior").click()
        expect(panel).to_be_hidden()
        toggle.click()
        expect(chooser).to_have_attribute("data-selected-value", "task-1")
        divider = panel.get_by_role("separator", name="Altura do painel inferior")
        starting_height = int(divider.get_attribute("aria-valuenow"))
        divider.press("ArrowUp")
        assert int(divider.get_attribute("aria-valuenow")) > starting_height
        page.wait_for_function("()=>panelFixture.resized.some(x=>x.cols>=20&&x.rows>=4)")
        panel.get_by_role("button", name="Encerrar sessão").click()
        expect(log).to_contain_text("Última parte final")
        expect(panel.get_by_role("button", name="Remover sessão encerrada")).to_be_enabled()
        panel.get_by_role("tab", name="Saída", exact=True).click()
        expect(panel.get_by_role("list", name="Registros da sessão")).to_contain_text("PowerShell encerrada")
        page.get_by_role("button", name="broken.json", exact=True).click()
        panel.get_by_role("tab", name=re.compile("^Problemas")).click()
        panel.get_by_role("button", name=re.compile("JSON inválido")).click()
        expect(page.locator(".statusbar")).to_contain_text("Ln 2, Col 3")
        page.get_by_role("button", name="app.js", exact=True).click()
        panel.get_by_role("tab", name="Console de depuração").click()
        panel.get_by_role("button", name="Iniciar arquivo JS").click()
        page.wait_for_function("()=>panelFixture.debug[0]==='app'")
        expect(panel.get_by_text("Pausado · app.js:2")).to_be_visible()
        panel.get_by_role("button", name="Avançar sobre a chamada").click()
        panel.get_by_role("button", name="Continuar").click()
        expect(panel.get_by_role("button", name="Pausar", exact=True)).to_be_enabled()
        panel.get_by_role("button", name="Pausar", exact=True).click()
        expect(panel.get_by_text("Pausado · app.js:2")).to_be_visible()
        assert page.evaluate("panelFixture.actions")==["step_over","continue","pause"]
        if snapshot := os.environ.get("OBSCURE_PANEL_SHOT"):
            page.screenshot(path=snapshot)
        panel.get_by_role("tab", name=re.compile("^Portas")).click()
        expect(panel.get_by_role("table")).to_contain_text("127.0.0.1:45351")
        assert not errors, errors
        page.set_viewport_size({"width": 800, "height": 560})
        panel.get_by_role("tab", name=re.compile("^Terminal")).click()
        divider.press("End")
        assert_docked(page, panel)
        divider.press("Home")
        profile.click()
        expect(options).to_be_visible()
        box = options.bounding_box()
        field = profile.bounding_box()
        assert box["x"] >= 7 and box["y"] >= 7 and box["x"] + box["width"] <= 793 and box["y"] + box["height"] <= 553, box
        assert box["y"] + box["height"] <= field["y"] or box["y"] >= field["y"]+field["height"], (box, field)
        if snapshot := os.environ.get("OBSCURE_PICKER_SHOT"):
            page.screenshot(path=snapshot)
        page.keyboard.press("Escape")
        expect(profile).to_be_focused()
        expect(options).to_have_count(0)
        assert not errors, errors
        print("PASS: compact central tray and custom keyboard picker at two viewports; profiles, line input, bounded plain output, concurrent sessions, graceful drain, pane toggle/resize, logs, diagnostics jump, debugger controls and known ports")
        browser.close()


if __name__ == "__main__":
    test()

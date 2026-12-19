"""Browser replay of the compiled xterm surface against a bounded ConPTY fixture."""
import os
import re

from playwright.sync_api import expect, sync_playwright

from bottom_panel import FIXTURE
from context_menu import served


MOCK = FIXTURE + r"""
window.xtermRecords = {writes:[], opens:[], clip:[], reads:0, pasteText:"paste fixture"};
const xrec = window.xtermRecords, api = window.pywebview.api;
window.open = (...args) => {xrec.opens.push(args); return null;};
Object.defineProperty(navigator,"clipboard",{value:{
  writeText:text=>{xrec.clip.push(text); return Promise.resolve();},
  readText:()=>{xrec.clip.push("read"); return Promise.resolve("");},
}});
const baseStart = api.session_start;
const basePoll = api.session_poll;
api.clipboard_text=()=>{xrec.reads++;return ok(xrec.pasteText);};
api.session_start = (profile,folder) => {
  if(profile !== "cmd") return baseStart(profile,folder);
  const descriptor = begin(profile,"terminal",folder,"conpty");
  descriptor.interactive=true;
  const task=sessions.get(descriptor.id);
  const start=task.lines.at(-1);
  start.text="";start.raw="\x1b[31mred prompt\x1b[0m\r\n\x1b]8;;https://example.invalid\x07unsafe text\x1b]8;;\x07\r\n";
  task.lines.push({seq:++task.seq,stream:"stdout",text:"",raw:"\x1b]52;c;Y2xpcGJvYXJk\x07\x1b[?1000h\x1b[?1004h> "});
  return ok(descriptor);
};
api.session_poll = (id,after) => basePoll(id,after);
api.session_terminal_write = (id,data) => {
  xrec.writes.push([id,data]);
  const task=sessions.get(id);
  if(data === "\r") {
    task.lines.push({seq:++task.seq, stream:"stdout",text:"",raw:"\r\nechoed by local shell\r\n> "});
  }
  return ok({written:new TextEncoder().encode(data).length});
};
"""


def test():
    with served() as url, sync_playwright() as runner:
        browser=runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                        headless=True,args=["--disable-dev-shm-usage","--no-sandbox"])
        page=browser.new_page(viewport={"width":1220,"height":790})
        page.set_default_timeout(6500)
        errors=[]
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="Alternar painel inferior",exact=True).click()
        panel=page.locator(".workbench-bottom")
        panel.get_by_role("tab",name="Terminal",exact=True).click()
        panel.get_by_role("button",name="Nova sessão",exact=True).click()
        term=page.locator(".wb-xterm-host")
        field=term.get_by_role("textbox", name="Terminal interativo", exact=True)
        rows=term.locator(".xterm-rows")
        expect(field).to_be_focused()
        expect(rows).to_contain_text("red prompt")
        expect(rows).to_contain_text("unsafe text")
        assert rows.locator("a").count()==0
        page.wait_for_function("()=>panelFixture.resized.some(r=>r.cols>=20&&r.rows>=4)")
        # xterm can split a line into a different set of spans on focus or
        # font fit. Address the terminal row, not its transient text spans.
        test_row=rows.locator(":scope > div").filter(has_text="unsafe text").first
        expect(test_row).to_be_visible()
        click_box=test_row.bounding_box()
        page.mouse.click(click_box["x"]+5, click_box["y"]+click_box["height"]/2)
        assert page.evaluate("()=>xtermRecords.writes.length+xtermRecords.opens.length+xtermRecords.clip.length+xtermRecords.reads")==0

        # Select a real word using xterm's mouse behavior; only the explicit keyboard request copies.
        expect(test_row).to_be_visible()
        word=test_row.bounding_box()
        y=word["y"]+word["height"]/2
        page.mouse.dblclick(word["x"]+15,y)
        field.press("Control+Shift+c")
        page.wait_for_function("()=>xtermRecords.clip.some(value=>value.includes('unsafe'))")

        page.keyboard.type("echo test")
        page.keyboard.press("Enter")
        page.keyboard.press("ArrowUp")
        page.keyboard.press("Control+c")
        expect(rows).to_contain_text("echoed by local shell")
        page.wait_for_function(r"""()=> {
          const raw=xtermRecords.writes.map(r=>r[1]).join("");
          return raw.includes("echo test\r") && /\x1b(?:\[|O)A/.test(raw) && raw.includes("\x03");
        }""")
        assert page.evaluate("panelFixture.input.length")==0

        field.evaluate(r"""el=>{
          const content=new DataTransfer();
          content.setData("text/plain","line one\nline two");
          el.dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:content}));
        }""")
        expect(panel.get_by_role("status").filter(has_text="Envie apenas uma linha por vez.")).to_be_visible()
        assert not page.evaluate("xtermRecords.writes.some(row=>row[1].includes('line one'))")

        field.press("Control+Shift+v")
        page.wait_for_function("()=>xtermRecords.writes.some(row=>row[1].includes('paste fixture'))")
        page.evaluate("()=>{xtermRecords.pasteText='bad one\\nbad two';}")
        field.press("Control+Shift+v")
        page.wait_for_function("()=>xtermRecords.reads===2")
        expect(panel.get_by_role("status").filter(has_text="Envie apenas uma linha por vez.")).to_be_visible()
        assert not page.evaluate("xtermRecords.writes.some(row=>row[1].includes('bad one'))")
        page.evaluate(r"""()=>{xtermRecords.pasteText='unsafe control\u009bA';}""")
        field.press("Control+Shift+v")
        page.wait_for_function("()=>xtermRecords.reads===3")
        expect(panel.get_by_role("status").filter(has_text="O texto para colar é inválido ou excede o limite.")).to_be_visible()
        assert not page.evaluate("xtermRecords.writes.some(row=>row[1].includes('unsafe control'))")
        field.press("Control+f")
        find=panel.get_by_role("searchbox",name="Buscar na saída", exact=True)
        expect(find).to_be_focused()
        find.fill("echoed")
        expect(panel.locator(".wb-find-count")).to_have_text("1 / 1")
        find.press("Escape")
        expect(find).to_have_count(0)
        expect(field).to_be_focused()
        page.evaluate("()=>document.documentElement.style.setProperty('--panel','#e5eff8')")
        expect(term.locator(".xterm-scrollable-element")).to_have_css("background-color","rgb(229, 239, 248)")

        panel.get_by_role("button",name="Opções de nova sessão",exact=True).click()
        page.get_by_role("menuitem",name="PowerShell",exact=True).click()
        expect(panel.get_by_role("textbox",name="Comando da sessão")).to_be_visible()
        expect(term).to_have_count(0)
        panel.get_by_role("button",name="Selecionar sessão",exact=True).click()
        page.get_by_role("option",name=re.compile("1. CMD")).click()
        expect(rows).to_contain_text("echoed by local shell")
        assert page.evaluate("()=>xtermRecords.opens.length") == 0
        assert page.evaluate("()=>xtermRecords.clip.length") == 1
        assert not errors, errors
        browser.close()
    print("PASS: ANSI, direct typing/arrow/Ctrl+C, focus, search, theme, secure output, explicit copy/paste, paste bounds and legacy fallback")


if __name__ == "__main__":
    test()

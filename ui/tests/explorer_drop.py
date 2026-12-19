"""Test a local Explorer drag through the packaged UI and scoped bridge contract."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from workspace import FIXTURE

DRAG_FIXTURE = FIXTURE + r"""
const inbox = row('inbox','Entrada','dir'), nested = row('nested','Arquivados','dir'),
  conflict = row('conflict','Conflito','dir');
entries.a.push(inbox,conflict,row('link','falso.txt','link'));
entries.inbox = [nested];
entries.nested = [];
entries.conflict = [row('a1-block','alpha.txt')];
function parents(id) {
  const ancestry=[];
  let next=id;
  while(next && !roots.some(root=>root.id===next)) {
    const pair=Object.entries(entries).find(([,items])=>items.some(item=>item.id===next));
    if(!pair) break;
    const entry=pair[1].find(item=>item.id===next);
    ancestry.unshift(entry);
    next=pair[0];
  }
  return ancestry;
}
window.pywebview.api.list_folder = id => ok({items:(entries[id] || []).map(entry => ({
  ...entry, ancestors: parents(id)
})),next_offset:null});
window.pywebview.api.move_entry = (sourceId,parentId) => {
  calls.push(['move',sourceId,parentId]);
  const source = Object.entries(entries).find(([,items])=>items.some(x=>x.id===sourceId));
  const entry = source?.[1].find(x=>x.id===sourceId);
  if (!entry || !entries[parentId] || (entry.kind !== 'file' && entry.kind !== 'dir') || parents(parentId).some(x=>x.id===sourceId) ||
      entries[parentId].some(x=>x.name===entry.name))
    return Promise.resolve({ok:false,error:'Já existe um item com este nome no destino.'});
  entries[source[0]]=source[1].filter(x=>x.id!==sourceId);
  entries[parentId].push(entry);
  return ok({...entry, ancestors:parents(parentId)});
};
"""


def mid(locator):
    box = locator.bounding_box()
    assert box
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def drag_hover(page, source, destination):
    page.mouse.move(*mid(source))
    page.mouse.down()
    x, y = mid(destination)
    page.mouse.move(x, y, steps=8)
    page.mouse.move(x+1, y, steps=2)


def run():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1150, "height": 740})
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(DRAG_FIXTURE)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        explorer = page.locator(".workspace-roots")

        def item(name):
            return explorer.get_by_role("button", name=name, exact=True)

        alpha, beta, root, inbox, nested, conflict = map(item, [
            "alpha.txt", "beta.txt", "Projeto A", "Entrada", "Arquivados", "Conflito",
        ])
        expect(alpha).to_have_attribute("data-explorer-drag-source", "a1")
        expect(inbox).to_have_attribute("data-explorer-drag-source", "inbox")
        assert root.get_attribute("data-explorer-drag-source") is None
        expect(item("falso.txt")).to_be_disabled()

        alpha.click()
        editor = page.locator(".edit-area .cm-content")
        expect(editor).to_contain_text("alpha content")
        tab = page.get_by_role("tab", name="alpha.txt", exact=True)
        expect(tab).to_have_attribute("aria-selected", "true")

        # Dirty source cannot start; its still-open editor and draft stay intact.
        editor.focus()
        page.keyboard.press("Control+End")
        page.keyboard.type(" unsaved")
        drag_hover(page, alpha, inbox)
        page.mouse.up()
        assert not page.evaluate("calls.some(x=>x[0]==='move')")
        expect(editor).to_contain_text("unsaved")
        editor.focus()
        page.keyboard.press("Control+s")
        page.wait_for_function("calls.some(x=>x[0]==='save'&&x[1]==='a1')")

        # Internal clipboard must survive the move gesture and stay keyboard-accessible.
        beta.focus()
        page.keyboard.press("Control+c")
        page.wait_for_function("calls.some(x=>x[0]==='copy'&&x[1]==='a2')")
        drag_hover(page, alpha, inbox)
        expect(inbox).to_have_attribute("data-explorer-drop-target", "move")
        expect(inbox).to_have_attribute("aria-expanded", "true")
        expect(nested).to_be_visible()
        x, y = mid(nested)
        page.mouse.move(x,y, steps=4)
        page.mouse.move(x+1,y)
        expect(nested).to_have_attribute("data-explorer-drop-target", "move")
        page.mouse.up()
        page.wait_for_function("calls.some(x=>x[0]==='move'&&x[1]==='a1'&&x[2]==='nested')")
        expect(nested).to_have_attribute("aria-expanded", "true")
        expect(alpha).to_be_focused()
        expect(alpha).to_have_class("tree-item selected")
        crumbs = page.locator(".crumb")
        expect(crumbs).to_contain_text("Arquivados")
        expect(tab).to_have_attribute("aria-selected", "true")
        expect(editor).to_contain_text("unsaved")

        drag_hover(page, alpha, root)
        expect(root).to_have_attribute("data-explorer-drop-target", "move")
        page.mouse.up()
        page.wait_for_function("calls.filter(x=>x[0]==='move').at(-1)?.[2]==='a'")
        expect(alpha).to_be_focused()
        expect(crumbs).not_to_contain_text("Arquivados")
        assert page.evaluate("calls.filter(x=>x[0]==='copy').length")==1
        root.focus()
        page.keyboard.press("Control+v")
        expect(item("copied.txt")).to_be_visible()

        # Existing sibling with the same name makes the move fail, not replace.
        drag_hover(page, alpha, conflict)
        page.mouse.up()
        expect(page.get_by_text("Já existe um item com este nome no destino.", exact=True)).to_be_visible()
        expect(alpha).to_be_visible()
        expect(editor).to_contain_text("unsaved")

        calls_before = page.evaluate("calls.filter(x=>x[0]==='move').length")
        drag_hover(page, alpha, root)   # Already here: no same-parent operation.
        expect(root).not_to_have_attribute("data-explorer-drop-target", "move")
        page.mouse.up()
        assert page.evaluate("calls.filter(x=>x[0]==='move').length") == calls_before

        # Folder moves use the same pointer gesture and the same guardrail.
        # A descendant is not a valid target, regardless of whether it is expanded.
        drag_hover(page, inbox, nested)
        expect(nested).not_to_have_attribute("data-explorer-drop-target", "move")
        page.mouse.up()
        assert page.evaluate("calls.filter(x=>x[0]==='move').length") == calls_before
        drag_hover(page, inbox, conflict)
        expect(conflict).to_have_attribute("data-explorer-drop-target", "move")
        page.mouse.up()
        page.wait_for_function("calls.some(x=>x[0]==='move'&&x[1]==='inbox'&&x[2]==='conflict')")
        expect(inbox).to_be_focused()
        drag_hover(page, inbox, root)
        page.mouse.up()
        page.wait_for_function("calls.some(x=>x[0]==='move'&&x[1]==='inbox'&&x[2]==='a')")
        expect(inbox).to_be_focused()
        calls_before += 2

        # An OS file drop cannot grant or trigger an internal move.
        inbox.evaluate("""el=>{
          const fake=new DataTransfer();
          fake.setData('application/x-obscure-explorer-file','move');
          fake.items.add(new File(['fixture'],'external.txt',{type:'text/plain'}));
          const options={bubbles:true,cancelable:true,dataTransfer:fake};
          el.dispatchEvent(new DragEvent('dragover',options));
          const drop=new DragEvent('drop',options);
          el.dispatchEvent(drop);
          if (!drop.defaultPrevented) throw Error('The native file drop was not suppressed');
        }""")
        assert page.evaluate("calls.filter(x=>x[0]==='move').length") == calls_before
        assert not errors,errors
        browser.close()
        print("PASS: Pointer Events file and folder drag with nested auto-expand, return to root, tab/breadcrumb/focus, save gate, conflict, clipboard preserved and external drop ignored")


if __name__ == "__main__":
    run()

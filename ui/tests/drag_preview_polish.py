"""A compact drag preview keeps a long file extension visible at 125%."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from explorer_drop import DRAG_FIXTURE, drag_hover


def test():
    filename = "configuracao-internacional-com-nome-imenso-" * 4 + "settings.json"
    fixture = DRAG_FIXTURE + "\nentries.a.push(row('long42'," + repr(filename) + "));"
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                          args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 620, "height": 650},
                                device_scale_factor=1.25, reduced_motion="reduce")
        page.add_init_script(fixture)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        source=page.get_by_role("button",name=filename,exact=True)
        folder=page.get_by_role("button",name="Entrada",exact=True)
        source.scroll_into_view_if_needed()
        drag_hover(page,source,folder)
        preview=page.locator("[data-drag-preview=explorer]")
        extension=preview.locator(".obscure-drag-preview-ext")
        expect(extension).to_have_text(".json")
        expect(preview.locator(".obscure-drag-preview-detail")).to_have_text("Mover para Entrada")
        assert preview.evaluate("""el => {
          const r=el.getBoundingClientRect(), ext=el.querySelector('.obscure-drag-preview-ext').getBoundingClientRect();
          const start=ext.left, end=ext.right;
          const stem=el.querySelector('.obscure-drag-preview-label > span:first-child');
          return getComputedStyle(el).pointerEvents==='none' && r.width<=285 &&
                 r.left>=0 && r.right<=innerWidth && r.top>=0 && r.bottom<=innerHeight &&
                 start>=r.left && end<=r.right && stem.scrollWidth>stem.clientWidth;
        }""")
        page.keyboard.press("Escape")
        page.mouse.up()
        expect(preview).not_to_be_visible()
        assert not page.evaluate("calls.some(x=>x[0]==='move')")
        browser.close()
        print("PASS: compact, readable long .json extension at 125%, destination, viewport and on Escape")
if __name__=="__main__":
    test()

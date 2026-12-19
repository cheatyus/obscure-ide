"""Find controls stay compact and usable with long translations and narrow panes."""
import os

from playwright.sync_api import expect, sync_playwright

from locale_preferences import FIXTURE, LOCALES
from smoke import served


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        for locale in LOCALES:
            page = browser.new_page(viewport={"width": 1340, "height": 830}, reduced_motion="reduce")
            seeded = FIXTURE.replace("'Padrão':{settings:{}}", "'Padrão':{settings:{locale:'" + locale + "'}}")
            page.add_init_script(seeded)
            page.goto(url)
            expect(page.locator("html")).to_have_attribute("lang", locale)
            # The file dialog returns a synthetic project and its one text file.
            page.locator(".welcome .main-launch").click()
            page.locator(".tree-item").filter(has_text="Salvar").click()
            page.locator(".cm-content").click()
            page.keyboard.press("Control+f")
            panel = page.locator(".obscure-floating-find")
            expect(panel).to_be_visible()
            assert panel.evaluate("el => el.offsetWidth") <= 456
            for width, zoom in [(1340, "1"), (800, "1.25")]:
                page.set_viewport_size({"width": width, "height": 760})
                page.locator("body").evaluate("(el, zoom) => { el.style.zoom = zoom; }", zoom)
                layout = panel.evaluate("""el => {
                    const panel = el.getBoundingClientRect();
                    const scale = panel.height / el.offsetHeight;
                    const controls = Array.from(el.querySelectorAll('.cm-textfield, button:not(.obscure-find-handle)'));
                    return [el.scrollWidth - el.clientWidth,
                      controls.every(control => {
                        const box = control.getBoundingClientRect();
                        return box.height >= 29 * scale && box.width > 0 &&
                               box.left >= panel.left - 1 && box.right <= panel.right + 1;
                      })];
                }""")
                assert layout[0] <= 1 and layout[1], (locale, width, zoom, layout)
            panel.locator("input[name=search]").fill("Arquivo")
            panel.locator("button[name=next]").click()
            expect(page.locator(".cm-searchMatch-selected")).to_be_visible()
            page.keyboard.press("Escape")
            expect(panel).not_to_be_visible()
            page.close()
        browser.close()
        print("PASS: compact Find, all five languages, narrow/zoomed editor, search and Escape")


if __name__ == "__main__":
    test()

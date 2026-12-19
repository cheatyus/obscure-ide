"""Spacing regressions on the packaged frontend at normal and minimum sizes."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from workspace import FIXTURE


def rect(node):
    box = node.bounding_box()
    assert box, "Control should be rendered"
    return box


def fits(inside, outer):
    return (inside["x"] >= outer["x"] - 1 and inside["y"] >= outer["y"] - 1
            and inside["x"] + inside["width"] <= outer["x"] + outer["width"] + 1
            and inside["y"] + inside["height"] <= outer["y"] + outer["height"] + 1)


def run():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        for width, height, zoom in [(1180, 760, 100), (700, 520, 125), (580, 360, 125)]:
            page = browser.new_page(viewport={"width": width, "height": height},
                                    device_scale_factor=1.25 if zoom == 125 else 1)
            page.set_default_timeout(6500)
            fixture = FIXTURE.replace("settings:{},bindings:{}", f"settings:{{uiZoom:{zoom}}},bindings:{{}}")
            page.add_init_script(fixture)
            page.goto(url)
            page.locator("[data-obscure-ready=true]").wait_for()
            expect(page.locator("html")).to_have_css("--obs-ui-scale", str(zoom / 100).removesuffix(".0"))
            welcome = page.locator(".welcome")
            heading = welcome.get_by_role("heading", name="Espaço de trabalho.")
            open_folder = welcome.locator(".main-launch")
            palette_shortcut = welcome.get_by_role("button", name="Paleta de comandos", exact=False)
            assert fits(rect(heading), rect(welcome)), (width, rect(heading), rect(welcome))
            assert fits(rect(open_folder), rect(welcome))
            assert fits(rect(palette_shortcut), rect(welcome))
            if width == 580:
                # With no room for all content (e.g. reduced by a panel), the
                # welcome area scrolls instead of clipping its first/last row.
                page.set_viewport_size({"width": width, "height": 300})
                palette_shortcut.scroll_into_view_if_needed()
                assert fits(rect(palette_shortcut), rect(welcome))
                page.set_viewport_size({"width": width, "height": height})
            assert rect(open_folder)["height"] >= 36
            sidebar_button = page.locator(".side-empty button")
            assert rect(sidebar_button)["height"] >= 25
            assert fits(rect(sidebar_button), rect(page.locator(".primary-side")))
            if (shot_dir := os.environ.get("OBSCURE_SPACING_SHOTS")):
                welcome.locator(".welcome-scroll").evaluate("(el)=>el.scrollTop=0")
                page.screenshot(path=Path(shot_dir) / f"obscure-space-new-{width}-welcome.png")

            command = page.locator(".command-button")
            close = page.get_by_role("button", name="Fechar janela", exact=True)
            bar = page.locator(".topbar")
            assert fits(rect(close), rect(bar)) and rect(close)["width"] >= 34
            assert fits(rect(command), rect(bar)) and rect(command)["height"] >= 26
            if width == 700:
                expect(command.locator("kbd")).to_be_hidden()
                # At this width give the text the space, not a clipped shortcut.
                assert rect(command.locator(":scope > span"))["width"] >= 40

            open_folder.click()
            page.locator(".tree").get_by_role("button", name="alpha.txt", exact=True).click()
            tab = page.get_by_role("tab", name="alpha.txt", exact=True)
            expect(tab).to_be_visible()
            assert abs(rect(tab.locator(".."))["width"] - 148) <= .5
            page.get_by_role("button", name="Alternar painel inferior", exact=True).click()
            panel = page.get_by_role("region", name="Painel inferior")
            panel.get_by_role("tab", name="Saída", exact=True).click()
            toolbar = panel.locator(".wb-output-toolbar")
            field = toolbar.get_by_role("searchbox", name="Buscar nos registros")
            filter_btn = toolbar.get_by_role("button", name="Filtrar saída")
            clear_btn = toolbar.get_by_role("button", name="Limpar registros")
            assert fits(rect(field), rect(toolbar)) and rect(field)["height"] >= 25
            assert fits(rect(filter_btn), rect(toolbar)) and rect(filter_btn)["height"] >= 25
            assert fits(rect(clear_btn), rect(toolbar)) and rect(clear_btn)["height"] >= 25
            max_toolbar = 34 if width >= 700 else 64
            assert rect(toolbar)["height"] <= max_toolbar, (width, rect(toolbar))
            assert rect(panel.locator(".wb-empty"))["y"] < rect(panel)["y"] + rect(panel)["height"]
            if shot_dir:
                page.screenshot(path=Path(shot_dir) / f"obscure-space-new-{width}-editor.png")
            page.get_by_role("button", name="Visualizar", exact=True).click()
            menu = page.get_by_role("menu", name="Visualizar", exact=True)
            expect(menu).to_be_visible()
            row = menu.get_by_role("menuitem", name="Layout", exact=True)
            assert abs(rect(row)["height"] - 26) <= .5
            assert rect(menu)["width"] == 252
            page.keyboard.press("Escape")
            expect(menu).to_be_hidden()
            page.close()
        browser.close()
        print("PASS: opening controls and shell fit at 1180×760/100%, 700×520/125% and 580×360/125%; output toolbar, menu hit targets and fixed tabs")


if __name__ == "__main__":
    run()

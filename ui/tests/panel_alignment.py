"""The Code OSS alignment modes use physical footprints, not overlapping panels."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from panel_docking import box, close_layout, near, open_layout
from terminal_dock import MOCK


def right(r):
    return r["x"] + r["width"]


def bottom(r):
    return r["y"] + r["height"]


def verify(page, position, mode):
    editor, panel, primary, secondary, rail = (
        box(page.locator(s)) for s in (
            ".editor-workspace", ".workbench-bottom", ".primary-side", ".secondary-side", ".rail",
        )
    )
    left, right_side = sorted((primary, secondary), key=lambda r: r["x"])
    spans_left = mode in ("left", "justify")
    spans_right = mode in ("right", "justify")
    scenario = (position, mode, editor, panel, left, right_side)
    assert near(panel["x"], left["x"] if spans_left else editor["x"]), scenario
    minimap = page.locator(".obscure-minimap-shell:visible")
    expected_end = box(minimap)["x"] if mode == "center" and minimap.count() else right(editor)
    assert near(right(panel), right(right_side) if spans_right else expected_end), scenario
    assert right(rail) <= panel["x"] + 2 or rail["x"] >= right(panel) - 2, scenario
    for side, spans in ((left, spans_left), (right_side, spans_right)):
        if position == "bottom":
            assert near(bottom(editor), panel["y"]), scenario
            assert near(bottom(side), panel["y"] if spans else bottom(panel)), scenario
        else:
            assert near(bottom(panel), editor["y"]), scenario
            assert near(side["y"], bottom(panel) if spans else panel["y"]), scenario


def test():
    with served() as url, sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                          args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width":1320,"height":840}, reduced_motion="reduce")
        page.set_default_timeout(7000)
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("html[data-obscure-preferences=true]").wait_for()
        page.locator(".side-empty button").click()
        page.locator(".tree").get_by_role("button",name="app.js",exact=True).click()
        prefs=open_layout(page)
        prefs.get_by_role("checkbox",name="Barra lateral secundária",exact=True).check()
        close_layout(prefs)
        page.get_by_role("button",name="Alternar painel inferior",exact=True).click()
        panel=page.locator(".workbench-bottom")
        expect(panel).to_be_visible()
        panel.evaluate("el=>window.persistentPanel=el")

        for primary in ("left","right"):
            for position in ("bottom","top"):
                for mode in ("center","left","right","justify"):
                    prefs=open_layout(page)
                    prefs.get_by_role("combobox",name="Posição da barra principal").select_option(primary)
                    prefs.get_by_role("combobox",name="Posição do painel").select_option(position)
                    prefs.get_by_role("combobox",name="Alinhamento do painel").select_option(mode)
                    close_layout(prefs)
                    verify(page,position,mode)
                    assert panel.evaluate("el=>el===window.persistentPanel")
        # Per Code OSS, choosing a horizontal alignment from a vertical dock
        # returns to the bottom without creating a new panel host.
        prefs=open_layout(page)
        prefs.get_by_role("combobox",name="Alinhamento do painel").select_option("center")
        prefs.get_by_role("combobox",name="Posição do painel").select_option("left")
        prefs.get_by_role("combobox",name="Alinhamento do painel").select_option("center")
        close_layout(prefs)
        verify(page,"bottom","center")
        assert panel.evaluate("el=>el===window.persistentPanel")
        browser.close()
        print("PASS: four panel footprints, both physical sidebar orders, top/bottom, no overlap, persistent panel host")


if __name__=="__main__":
    test()

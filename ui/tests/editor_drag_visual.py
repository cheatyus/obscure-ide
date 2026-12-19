"""Compiled editor drag design: readable carried names without disturbing hit geometry."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from tab_reorder import FIXTURE


LONG_NAME = "configuração-" + "NomeExtenso".join(["para-teste"] * 10) + ".mts"
CASES = (
    ("dark", 1180, 770, 100, "builtin", "PT.config.js"),
    ("light", 790, 660, 125, "builtin:light-modern", LONG_NAME),
)


def run():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                    headless=True, args=["--disable-dev-shm-usage","--no-sandbox"])
        for label,width,height,zoom,theme,name in CASES:
            page = browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1.25,
                                    reduced_motion="reduce",locale="pt-BR")
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(FIXTURE.replace("PT.config.js",name)
                + f"prefs.profiles['Padrão'].settings={{uiZoom:{zoom},theme:'{theme}'}};")
            page.goto(url)
            page.locator("body[data-obscure-ready=true]").wait_for()
            page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
            tree=page.locator(".tree")
            tree.get_by_role("button",name="PT.json",exact=True).click()
            tree.get_by_role("button",name=name,exact=True).click()
            expect(page.locator("html")).to_have_attribute("data-theme",label)
            group=page.locator("[data-editor-group]")
            strip=group.get_by_role("tablist")
            dragged=strip.get_by_role("tab",name=name,exact=True)
            target=strip.get_by_role("tab",name="PT.json",exact=True)
            overlay = page.locator("[data-drag-preview=editor]")
            card = overlay.locator(".editor-drag-card")

            def start():
                bounds=dragged.bounding_box()
                assert bounds
                page.mouse.move(bounds["x"]+bounds["width"]/2,bounds["y"]+bounds["height"]/2)
                page.mouse.down()

            start()
            dest=target.bounding_box()
            page.mouse.move(dest["x"]+dest["width"]*.24,dest["y"]+dest["height"]/2,steps=8)
            expect(card).to_have_attribute("data-editor-drag-intent","before")
            expect(overlay).to_have_attribute("data-drag-allowed","true")
            expect(card.locator("[data-editor-drag-label]")).to_have_text(name)
            expect(card.locator("[data-editor-drag-destination]")).to_have_text("Antes de PT.json")
            expect(strip.locator("[data-tab-insert='before']").get_by_role("tab",name="PT.json",exact=True)).to_be_visible()
            expect(strip.locator("[data-tab-carrying]")).to_have_count(1)
            assert strip.locator("[data-tab-carrying]").evaluate("el=>getComputedStyle(el).boxShadow")=="none"
            assert overlay.evaluate("el=>getComputedStyle(el).pointerEvents")=="none"
            assert overlay.bounding_box()["y"] >= group.locator(".tab-strip").bounding_box()["y"] + group.locator(".tab-strip").bounding_box()["height"]
            if label=="light":
                rows=card.locator("[data-editor-drag-label]").evaluate("""el=>{
                    const range=document.createRange(); range.selectNodeContents(el);
                    return [...range.getClientRects()].map(rect=>rect.width);
                }""")
                assert len(rows) >= 2, rows
                assert card.locator("[data-editor-drag-label]").evaluate("el=>el.scrollHeight<=el.clientHeight+1")

            if env:=os.environ.get("OBSCURE_TAB_DRAG_SHOTS"):
                page.screenshot(path=Path(env)/f"obscure-r3-tab-drag-after-{label}.png")
            if label=="dark":
                # Dropping on the precise insertion edge reorders, without a new group.
                page.mouse.up()
                expect(strip.locator(".tab-label")).to_have_text([name,"PT.json"])
                expect(overlay).to_have_count(0)
                expect(group).to_have_count(1)
                start()
                box=group.bounding_box()
                page.mouse.move(box["x"]+4,box["y"]+box["height"]*.58,steps=10)
                cue=group.locator('[data-editor-dock-cue="left"]')
                expect(cue).to_be_visible()
                expect(card).to_have_attribute("data-editor-drag-intent","left")
                expect(card.locator("[data-editor-drag-destination]")).to_contain_text("Dividir à esquerda")
                assert cue.evaluate("(el)=>getComputedStyle(el).pointerEvents")=="none"
                if env:=os.environ.get("OBSCURE_TAB_DRAG_SHOTS"):
                    page.screenshot(path=Path(env)/"obscure-r3-tab-drag-dock.png")
            else:
                page.mouse.move(width-2,height-2,steps=10)
                expect(card).to_have_attribute("data-editor-drag-intent","idle")
                expect(overlay).not_to_have_attribute("data-drag-allowed","true")
                page.wait_for_function("""() => {
                    const rect=document.querySelector('[data-drag-preview=editor]')?.getBoundingClientRect();
                    return rect && rect.right<innerWidth && rect.bottom<innerHeight && rect.x>0 && rect.y>0;
                }""")
            page.keyboard.press("Escape")
            page.mouse.up()
            expect(overlay).to_have_count(0)
            expect(group).to_have_count(1)
            assert not errors, errors
            assert not page.evaluate("window.diskCalls.length")
            page.close()
        browser.close()
    print("PASS: full wrapped name, dark/light 125%, exact insertion marker, target not occluded, edge clamp, docking preview, cancellation and reorder")


if __name__ == "__main__":
    run()

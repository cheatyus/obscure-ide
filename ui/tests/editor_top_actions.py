"""Packaged frontend: one shared top strip, one Play triangle, and active-file controls."""
import os

from playwright.sync_api import expect, sync_playwright

from play_stop_slots import MOCK as SLOT_FIXTURE
from smoke import served


MOCK = SLOT_FIXTURE + r"""
const launchSource=api.session_file_action;
api.session_file_action=(action,id)=>action==='run' && id==='python-file'
  ? Promise.resolve(automatic('run','Python fixture')) : launchSource(action,id);
"""

def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1250,"height":810},device_scale_factor=1.25)
        page.set_default_timeout(7000)
        errors=[]
        page.on("pageerror",lambda cause:errors.append(str(cause)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        bar=page.locator("[data-active-editor-actions]")
        stage=page.locator(".stage")
        footer=page.locator(".statusbar")
        tree=page.locator(".tree")
        groups=page.locator("[data-editor-group]")
        new_file=bar.locator("[data-editor-group-new-file]")
        split=bar.locator("[data-editor-group-new]")
        more=bar.locator("[data-editor-group-actions]")
        layout=bar.locator("[data-editor-layout]")
        stop=bar.locator("[data-stop-play]")
        script=bar.locator("[data-run-active-file]")
        project=bar.locator("[data-launch-project]")
        exe=bar.locator("[data-launch-executable='file']")
        hex=bar.get_by_role("button",name="Visualizar bytes em hexadecimal",exact=True)
        statuses="[data-editor-group-new-file], [data-editor-group-new], [data-editor-group-actions], [data-editor-layout], [data-stop-play]"
        def triangle(button):
            glyph=button.locator("svg[data-play-glyph]")
            expect(glyph).to_be_visible()
            expect(glyph).to_have_attribute("fill","currentColor")
            expect(glyph).to_have_attribute("stroke","none")
            expect(glyph.locator("polygon")).to_have_attribute("points","4.5,2.6 13,8 4.5,13.4")
            return glyph.evaluate("(element)=>element.getBoundingClientRect().width")
        def open_file(name):
            tree.get_by_role("button",name=name,exact=True).click()

        expect(bar).to_have_count(1)
        expect(stage.locator(":scope > [data-active-editor-actions]")).to_be_visible()
        for button in (new_file,split,more,layout):
            expect(button).to_be_visible()
        expect(footer.locator(statuses)).to_have_count(0)
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()

        open_file("Sample Game.VCXPROJ")
        expect(project).to_be_enabled()
        widths=[triangle(project)]
        expect(bar.get_by_role("button",name="Salvar arquivo",exact=True)).to_be_visible()
        expect(hex).to_be_visible()
        expect(stop).to_be_disabled()
        centers=[round(button.bounding_box()["y"]+button.bounding_box()["height"]/2,1)
            for button in (project,new_file,split,more,layout,hex,stop)]
        assert max(centers)-min(centers)<1,centers

        open_file("Existing Game.EXE")
        expect(exe).to_be_enabled()
        widths.append(triangle(exe))
        expect(bar.get_by_role("button",name="Salvar arquivo",exact=True)).to_have_count(0)
        expect(project).to_have_count(0)

        open_file("app.js")
        expect(script).to_be_enabled()
        widths.append(triangle(script))
        assert max(widths)-min(widths)<.2,widths
        split.click()
        expect(groups).to_have_count(2)
        side=groups.nth(1)
        expect(side).to_have_attribute("data-active-group","true")
        expect(script).to_have_count(0)
        new_file.click()
        expect(side.get_by_role("tab",name="Sem título 1",exact=True)).to_be_visible()
        expect(bar.get_by_role("button",name="Salvar editor lateral",exact=True)).to_be_visible()
        expect(groups.locator(statuses)).to_have_count(0)

        open_file("My report.PY")
        expect(side.get_by_role("tab",name="My report.PY",exact=True)).to_be_visible()
        expect(script).to_be_enabled()
        script.click()
        expect(stop).to_be_enabled()
        expect(page.get_by_role("tab",name="Terminal no editor",exact=True)).to_be_visible()
        expect(page.locator("[data-editor-run-console]")).to_have_count(0)
        expect(stop).to_have_accessible_name("Parar execução")
        assert script.evaluate("node=>node.nextElementSibling?.hasAttribute('data-stop-play')")
        expect(page.locator("[data-stop-play]")).to_have_count(1)
        expect(footer.locator(statuses)).to_have_count(0)
        first_run=page.evaluate("()=>fixtureSlots.runs[0]")
        assert first_run

        # The toolbar is independent of status bar and panel placement.
        layout.click()
        preferences=page.locator("dialog.obs-preferences")
        expect(preferences).to_be_visible()
        expect(preferences.get_by_role("heading",name="Layout",exact=True)).to_be_visible()
        preferences.get_by_role("button",name="Fechar preferências",exact=True).click()
        stop.click()
        page.wait_for_function("id=>panelFixture.stopped.includes(id)",arg=first_run)
        expect(stop).to_have_count(0)

        # The open project can be reactivated through Explorer even when a
        # terminal output view is showing the combined tab strip.
        open_file("Sample Game.VCXPROJ")
        expect(project).to_be_visible()
        page.set_viewport_size({"width":580,"height":520})
        expect(bar).to_be_visible()
        for button in (project,new_file,split,more,layout,hex):
            expect(button).to_be_visible()
        assert bar.evaluate("node => node.scrollWidth <= node.clientWidth+1")
        assert not errors,errors
        browser.close()
    print("PASS: one compact top actions strip, run triangle and Stop with Python, active-group Save/Hex, functional layout/split/new, no status duplicates, no overflow at 580px.")


if __name__=="__main__":
    test()

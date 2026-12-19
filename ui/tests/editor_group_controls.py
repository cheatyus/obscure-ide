"""Use the visible single New File/Split controls and each local group close."""
import os

from playwright.sync_api import expect, sync_playwright

from bottom_panel import FIXTURE
from smoke import served

GROUPS = "[data-editor-group]"
NEW_FILE = "[data-editor-group-new-file]"
NEW_GROUP = "[data-editor-group-new]"
CLOSE = "[data-editor-group-close]"
ACTIONS = "[data-active-editor-actions]"


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1190, "height": 770}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(FIXTURE)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        groups = page.locator(GROUPS)
        new_file, split = page.locator(NEW_FILE), page.locator(NEW_GROUP)
        expect(groups).to_have_count(1)
        expect(new_file).to_have_count(1)
        expect(split).to_have_count(1)
        expect(page.locator(ACTIONS + " " + NEW_FILE)).to_have_accessible_name("Novo arquivo")
        expect(page.locator(".statusbar " + NEW_FILE)).to_have_count(0)
        expect(page.locator(".statusbar " + NEW_GROUP)).to_have_count(0)
        expect(split).to_have_accessible_name("Novo grupo de editores")
        expect(page.locator(CLOSE)).to_have_count(0)
        page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
        page.locator(".tree").get_by_role("button", name="app.js", exact=True).click()
        main = groups.first
        before = main.locator(".cm-content")
        before.press("Control+End")
        page.keyboard.insert_text("// work in first group")
        expect(before).to_contain_text("work in first group")

        split.click()
        expect(groups).to_have_count(2)
        side = groups.nth(1)
        expect(side).to_have_attribute("data-active-group", "true")
        expect(side.locator(".editor-group-empty")).to_be_visible()
        expect(side.locator(CLOSE)).to_have_accessible_name("Fechar grupo de editores 2")
        expect(page.locator(CLOSE)).to_have_count(2)
        expect(new_file).to_have_count(1)
        expect(split).to_have_count(1)

        before.click()
        expect(main).to_have_attribute("data-active-group", "true")
        side.locator(".editor-group-empty").click()
        expect(side).to_have_attribute("data-active-group", "true")
        new_file.click()
        draft = side.get_by_role("tab", name="Sem título 1", exact=True)
        expect(draft).to_have_attribute("aria-selected", "true")
        side.locator(".cm-content").press("End")
        page.keyboard.insert_text("keep this unsaved draft")
        expect(side.locator(".cm-content")).to_contain_text("keep this unsaved draft")

        side.locator(CLOSE).click()
        expect(groups).to_have_count(1)
        expect(page.get_by_role("alertdialog")).to_have_count(0)
        expect(page.get_by_role("tab", name="Sem título 1", exact=True)).to_have_attribute("aria-selected", "true")
        migrated = groups.locator(".cm-content")
        expect(migrated).to_be_focused()
        expect(migrated).to_contain_text("keep this unsaved draft")
        migrated.press("Control+z")
        expect(migrated).not_to_contain_text("keep this unsaved draft")
        migrated.press("Control+Shift+z")
        expect(migrated).to_contain_text("keep this unsaved draft")
        groups.get_by_role("tab", name="app.js", exact=True).click()
        expect(before).to_contain_text("work in first group")

        split.press("Enter")
        expect(groups).to_have_count(2)
        expect(side.locator(".editor-group-empty")).to_be_visible()
        side.locator(CLOSE).press("Enter")
        expect(groups).to_have_count(1)
        expect(before).to_contain_text("work in first group")
        expect(page.locator(CLOSE)).to_have_count(0)
        assert not errors, errors

        # The editor toolbar stays available once when the status bar is hidden.
        narrow = browser.new_page(viewport={"width": 620, "height": 540}, device_scale_factor=1.25)
        narrow.add_init_script(FIXTURE + """
          prefs.profiles['Padrão'].settings.layout = {statusBarVisible:false};
          prefs.profiles['Padrão'].settings.locale = 'en';
        """)
        narrow.goto(url)
        expect(narrow.locator("[data-obscure-preferences=true]")).to_be_attached()
        expect(narrow.locator(".statusbar")).to_be_hidden()
        expect(narrow.locator(NEW_FILE)).to_have_count(1)
        expect(narrow.locator(ACTIONS + " " + NEW_FILE)).to_have_accessible_name("New file")
        expect(narrow.locator(ACTIONS + " " + NEW_GROUP)).to_have_accessible_name("New editor group")
        narrow.locator(NEW_GROUP).click()
        expect(narrow.locator(GROUPS)).to_have_count(2)
        narrow.locator(NEW_FILE).click()
        expect(narrow.locator(GROUPS).nth(1).get_by_role("tab", name="Untitled 1", exact=True)).to_be_visible()
        expect(narrow.locator(GROUPS).nth(1).locator(CLOSE)).to_have_accessible_name("Close editor group 2")
        browser.close()
    print("PASS: visible singleton New File/Split, empty-group hit/focus, local mouse/keyboard close, dirty and undo retained, top toolbar independent of the status bar.")


if __name__ == "__main__":
    test()

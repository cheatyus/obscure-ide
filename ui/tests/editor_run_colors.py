"""Play and Stop remain green/red with contrast on both editor surfaces."""
import os
import re

from playwright.sync_api import expect, sync_playwright

from play_stop_slots import MOCK
from smoke import served


def rgb(s):
    return [int(x) for x in re.findall(r"\d+", s)[:3]]


def contrast(x, y):
    def lum(rgb):
        total = 0
        for value, weight in zip(rgb, (.2126, .7152, .0722)):
            c = value / 255
            total += weight * (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)
        return total
    a, b = sorted((lum(x), lum(y)))
    return (b + .05) / (a + .05)


def test():
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
            headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])
        for theme in ("Dark Modern", "Light Modern", "Dracula"):
            page = browser.new_page(viewport={"width": 1100, "height": 760}, device_scale_factor=1.25)
            page.add_init_script(MOCK)
            page.goto(url)
            page.locator("[data-obscure-ready=true]").wait_for()
            page.get_by_role("button", name="Configurações", exact=True).last.click()
            page.get_by_role("button", name="Temas", exact=True).click()
            page.get_by_role("button", name=theme, exact=True).click()
            page.get_by_role("button", name="Fechar preferências").click()
            page.get_by_role("button", name="Abrir pasta", exact=True).first.click()
            page.locator(".tree").get_by_role("button", name="Sample Game.VCXPROJ", exact=True).click()
            bar = page.locator("[data-active-editor-actions]")
            play = bar.locator("[data-launch-project]")
            stop = bar.locator("[data-stop-play]")
            glyph = play.locator("[data-play-glyph]")
            expect(play).to_be_enabled()
            expect(stop).to_be_disabled()
            bg = rgb(bar.evaluate("el=>getComputedStyle(el).backgroundColor"))
            green = rgb(glyph.evaluate("el=>getComputedStyle(el).fill"))
            assert green[1] > max(green[0], green[2]) + 12 and contrast(green, bg) >= 4.5, (theme, green, bg)
            play.click()
            expect(stop).to_be_enabled()
            red = rgb(stop.locator("svg").evaluate("el=>getComputedStyle(el).fill"))
            assert red[0] > max(red[1], red[2]) + 12 and contrast(red, bg) >= 4.5, (theme, red, bg)
            stop.click()
            expect(stop).to_be_disabled()
            page.close()
        browser.close()
    print("PASS: vivid green Play and red Stop remain legible across dark, light and Dracula themes; disabled state preserved.")


if __name__ == "__main__":
    test()

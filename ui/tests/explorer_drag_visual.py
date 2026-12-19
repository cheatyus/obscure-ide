"""Explorer-only carry preview, three destination states and theme treatment."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from explorer_drop import DRAG_FIXTURE, drag_hover, mid

_LONG = "ajuste-da-ferramenta-internacional-" * 5 + "cliente.config.cpp"


def contrast(locator):
    return locator.evaluate("""node => {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 1;
        const ctx = canvas.getContext('2d', {willReadFrequently: true});
        const components = color => {
            ctx.clearRect(0,0,1,1);
            ctx.fillStyle = color;
            ctx.fillRect(0,0,1,1);
            return Array.from(ctx.getImageData(0,0,1,1).data,x=>x/255);
        };
        const composite = (fg,bg) => fg.slice(0,3).map((v,i)=>v*fg[3]+bg[i]*(1-fg[3])).concat(1);
        const ancestors = [];
        for (let el=node; el; el=el.parentElement) ancestors.push(components(getComputedStyle(el).backgroundColor));
        const background = ancestors.reverse().reduce((bg,fg)=>composite(fg,bg), [1,1,1,1]);
        const foreground = composite(components(getComputedStyle(node).color), background);
        const luminance = rgb => rgb.slice(0,3).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
                                 .reduce((total,x,i)=>total+x*[.2126,.7152,.0722][i],0);
        const a=luminance(foreground),b=luminance(background);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }""")


def test():
    fixture = DRAG_FIXTURE + "\nentries.a.push(row('long-cpp'," + repr(_LONG) + "));"
    shots = os.environ.get("OBSCURE_TEST_SHOTS")
    with served() as url, sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                          args=["--no-sandbox", "--disable-dev-shm-usage"])
        for theme, key, force in (("Dark Modern","dark",False), ("Light Modern","light",False),
                                  ("Alto contraste claro","high-contrast",True)):
            page = browser.new_page(viewport={"width":600,"height":660}, device_scale_factor=1.25,
                                    reduced_motion="reduce", forced_colors="active" if force else "none")
            page.add_init_script(fixture)
            page.goto(url)
            page.locator("[data-obscure-ready=true]").wait_for()
            page.get_by_role("button", name="Configurações", exact=True).last.click()
            page.get_by_role("button", name="Temas", exact=True).click()
            page.get_by_role("button", name=theme, exact=True).click()
            page.get_by_role("button", name="Fechar preferências").click()
            page.locator(".side-empty button").click()
            tree=page.locator(".workspace-roots")
            source=tree.get_by_role("button",name=_LONG,exact=True)
            folder=tree.get_by_role("button",name="Entrada",exact=True)
            root=tree.get_by_role("button",name="Projeto A",exact=True)
            source.scroll_into_view_if_needed()
            drag_hover(page,source,folder)
            ghost=page.locator("[data-drag-preview=explorer]")
            card=ghost.locator(".explorer-drag-card")
            route=card.locator(".explorer-drag-destination")
            expect(card).to_have_attribute("data-explorer-feedback","move")
            expect(route.locator("svg")).to_be_visible()
            expect(route).to_have_text("Mover para Entrada")
            expect(card.locator(".obscure-drag-preview-ext")).to_have_text(".cpp")
            expect(source).to_have_css("outline-style","dashed")
            assert card.evaluate("(el)=>parseFloat(getComputedStyle(el).transitionDuration)") < .001
            x,y=mid(folder)
            assert ghost.evaluate("""(el,[x,y])=>{
                const box=el.getBoundingClientRect();
                return box.width<=285&&box.height<=62&&box.left>=0&&box.top>=0
                    &&box.right<=innerWidth&&box.bottom<=innerHeight
                    &&!el.contains(document.elementFromPoint(x,y))
                    &&((box.left>x)||(box.right<x)||(box.top>y)||(box.bottom<y));
            }""", [x,y]), theme
            if not force:
                assert contrast(card.locator(".obscure-drag-preview-label"))>=4.5, theme
                assert contrast(route)>=4.5, theme
            if shots:
                page.screenshot(path=str(Path(shots)/f"explorer-drag-{key}.png"))
            page.mouse.move(598,658,steps=7)
            expect(card).to_have_attribute("data-explorer-feedback","waiting")
            expect(route).to_have_text("Escolha uma pasta")
            assert not tree.locator('[data-explorer-drop-target="move"]').count()
            if not force:
                assert contrast(route)>=4.5, theme
            page.wait_for_function("""()=>{
                const el=document.querySelector('[data-drag-preview=explorer]');
                const box=el?.getBoundingClientRect();
                return box&&box.right<=innerWidth&&box.bottom<=innerHeight&&box.top>400;
            }""")
            page.mouse.move(*mid(root),steps=6)
            expect(card).to_have_attribute("data-explorer-feedback","blocked")
            expect(route).to_have_text("Já está nesta pasta")
            assert not tree.locator('[data-explorer-drop-target="move"]').count()
            if not force:
                assert contrast(route)>=4.5, theme
            page.keyboard.press("Escape")
            page.mouse.up()
            expect(ghost).to_have_count(0)
            assert not page.evaluate("calls.some(x=>x[0]==='move')")
            page.close()
        browser.close()
    print("PASS: Explorer carry visual, status, suffix, viewport, contrast, reduced motion and Escape")


if __name__ == "__main__":
    test()

"""The center panel and its drag preview stop exactly at the real outer minimap lane."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from panel_alignment import right
from panel_docking import close_layout, open_layout
from terminal_below_editor import near, rect, start_drag, point
from terminal_dock import MOCK


def run():
    with served() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                    args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width":950, "height":700}, device_scale_factor=1.25)
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(MOCK + """
          prefs.profiles['Padrão'].settings={panel:true,secondarySidebar:true,uiZoom:125,layout:{panelPosition:"right"}};
          entries.push({id:'md',name:'README.md',kind:'file'});
          docs.md={text:'# Documentation\\n\\nExample content.\\n',language:'Markdown'};
        """)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.locator(".side-empty button").click()
        tree = page.locator(".tree")
        tree.get_by_role("button",name="app.js",exact=True).click()
        panel=page.locator(".workbench-bottom")
        editor=page.locator(".editor-workspace")
        main=page.locator("[data-editor-group=main]")
        maps=page.locator(".obscure-minimap-shell:visible")
        expect(panel).to_have_attribute("data-dock","right")
        expect(maps).to_have_count(0)

        def edge(map_):
            page.wait_for_function("""([panel,lane])=>{
              const right=document.querySelector(panel).getBoundingClientRect().right;
              const bounds=lane.getBoundingClientRect();
              return Math.abs(right-(lane.classList.contains('obscure-minimap-shell')?bounds.left:bounds.right))<1.5;
            }""",arg=[".workbench-bottom",map_.element_handle()])
            assert near(rect(panel)["x"],rect(editor)["x"])
            assert near(right(rect(panel)),rect(map_)["x"] if map_.get_attribute("class")=="obscure-minimap-shell" else right(rect(map_)))

        def move_panel(position):
            start_drag(page,panel.get_by_role("button",name="Mover painel",exact=True))
            target=page.locator(f"[data-dock-target={position}]")
            expect(target).to_be_visible()
            x,y=point(target)
            page.mouse.move(x,y,steps=12)
            expect(target).to_have_attribute("data-hovered","true")
            preview=rect(page.locator("[data-panel-dock-footprint]"))
            page.mouse.up()
            expect(panel).to_have_attribute("data-dock",position)
            return preview

        # The right dock starts too narrow for a minimap; the prospective
        # bottom panel must already know the map will become visible.
        preview=move_panel("bottom")
        edge(maps)
        assert all(near(preview[key],rect(panel)[key]) for key in preview), (preview,rect(panel))

        # The semantic drop strip also ends at the visible code edge. Moving
        # across into the minimap must clear the dock affordance, not accept.
        start_drag(page,panel.locator("[data-tool-tab=terminal]"))
        strip=page.locator("[data-tool-dock-below-editor]")
        expect(strip).to_be_visible()
        assert near(right(rect(strip)),rect(maps)["x"])
        x,y=point(strip)
        page.mouse.move(x,y,steps=8)
        expect(strip).to_have_attribute("data-tool-preview","true")
        map_x,_=point(maps)
        page.mouse.move(map_x,y,steps=8)
        expect(strip).not_to_have_attribute("data-tool-preview","true")
        page.keyboard.press("Escape")
        page.mouse.up()
        expect(strip).to_have_count(0)

        page.set_viewport_size({"width":580,"height":360})
        expect(maps).to_have_count(0)
        edge(editor)
        page.set_viewport_size({"width":1510,"height":900})
        expect(maps).to_have_count(1)
        edge(maps)

        # Toggling preferences removes the lane rather than leaving a blank gap.
        prefs=open_layout(page)
        prefs.get_by_role("checkbox",name="Minimapa",exact=True).uncheck()
        close_layout(prefs)
        expect(maps).to_have_count(0)
        edge(editor)
        prefs=open_layout(page)
        prefs.get_by_role("checkbox",name="Minimapa",exact=True).check()
        close_layout(prefs)
        edge(maps)

        # An open Markdown reader at the outer edge makes its map an interior
        # lane. Closing just the reader restores alignment to the real map.
        tree.get_by_role("button",name="README.md",exact=True).click()
        expect(page.locator(".md-reader")).to_be_visible()
        expect(maps).to_have_count(1)
        assert right(rect(maps))<rect(editor)["x"]+rect(editor)["width"]-100
        edge(editor)
        page.get_by_role("button",name="Fechar prévia",exact=True).click()
        edge(maps)
        page.get_by_role("tab",name="app.js",exact=True).click()
        edge(maps)

        # Focused or equal-width interior editors cannot choose the panel edge.
        main.get_by_role("button",name="Dividir à direita",exact=True).click()
        groups=page.locator("[data-editor-group]")
        expect(groups).to_have_count(2)
        side=groups.nth(1)
        edge(editor)
        side.get_by_role("button",name="Nova aba no grupo lateral",exact=True).click()
        side_map=side.locator(".obscure-minimap-shell")
        expect(side_map).to_be_visible()
        main.locator(".cm-content").focus()
        edge(side_map)
        # Bottom traverses the nearest vertical row, not the populated upper
        # group. Docking to top rejoins the upper-right minimap instead.
        side.get_by_role("button",name="Dividir abaixo",exact=True).click()
        expect(groups).to_have_count(3)
        edge(editor)
        preview=move_panel("top")
        edge(side_map)
        assert all(near(preview[key],rect(panel)[key]) for key in preview), (preview,rect(panel))
        assert not errors,errors
        browser.close()
        print("PASS: real minimap edge at 125%, side→bottom and split→top previews, hidden/narrow/Markdown/outer editor fallbacks")


if __name__=="__main__":
    run()

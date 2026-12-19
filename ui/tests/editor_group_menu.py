"""Test helpers for the sole, stable editor group actions menu."""
from playwright.sync_api import expect

TRIGGER="Ações do grupo ativo"

def editor_group_menu(page, group=None):
    if group is not None:
        # The compact numbered grip retains pointer and keyboard focus
        # independently of the tab's own selected state.
        grip=group.locator("[data-editor-group-grip]")
        if grip.count():
            grip.focus()
        else:
            group.locator(".cm-content").focus()
    trigger=page.get_by_role("button",name=TRIGGER,exact=True)
    expect(trigger).to_have_count(1)
    trigger.click()
    menu=page.locator('[data-menu-kind="editor-group"][data-menu-depth="0"]')
    expect(menu).to_be_visible()
    if group is not None:
        expect(group).to_have_attribute("data-active-group","true")
    return menu

def editor_group_action(page, group, *path):
    menu=editor_group_menu(page,group)
    for depth,name in enumerate(path):
        menu.get_by_role("menuitem",name=name,exact=True).click()
        if depth+1<len(path):
            menu=page.locator(f'[data-menu-kind="editor-group"][data-menu-depth="{depth+1}"]')
            expect(menu).to_be_visible()

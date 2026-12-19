"""Cold-load real grammars through Explorer and apply the same modes in Markdown fences."""
import json
import os
from playwright.sync_api import expect, sync_playwright
from markdown_source import CHECK
from smoke import served

CASES = {
    "main.CS": ("using System;\n// comentário C#\npublic class Sample { string msg = \"texto\"; }",
                (0, "using", "keyword"), (1, "comentário", "comment"), (2, '"texto"', "string")),
    "Main.VB": ("' comentário VB\nPublic Class Sample\n    Dim msg As String = \"texto\"\nEnd Class",
                (0, "comentário", "comment"), (1, "Public", "keyword"), (2, '"texto"', "string")),
    "Main.java": ("// Java fixture\npublic class Main { String msg = \"texto\"; }",
                  (0, "fixture", "comment"), (1, "class", "keyword"), (1, '"texto"', "string")),
    "src.rs": ("// Rust fixture\nfn main() { let msg = \"texto\"; }",
               (0, "fixture", "comment"), (1, "fn", "keyword"), (1, '"texto"', "string")),
    "src.lua": ("-- Lua fixture\nlocal msg = \"texto\"",
                (0, "fixture", "comment"), (1, "local", "keyword"), (1, '"texto"', "string")),
    "src.go": ("// Go fixture\nfunc main() { var msg = \"texto\" }",
               (0, "fixture", "comment"), (1, "func", "keyword"), (1, '"texto"', "string")),
    "source.sql": ("-- SQL fixture\nSELECT 'texto';",
                   (0, "fixture", "comment"), (1, "SELECT", "keyword"), (1, "'texto'", "string")),
    "run.sh": ("# Shell fixture\nif true; then echo \"texto\"; fi",
               (0, "fixture", "comment"), (1, "if", "keyword"), (1, '"texto"', "string")),
    "classic.cmd": ("REM Batch fixture\necho \"texto\"",
                    (0, "fixture", "comment"), (1, "echo", "keyword"), (1, '"texto"', "string")),
    "settings.jsonc": ('// JSONC fixture\n{"msg": "texto"}',
                       (0, "fixture", "comment"), (1, '"texto"', "string")),
    "settings.yml": ('# YAML fixture\nmsg: "texto"',
                     (0, "fixture", "comment"), (1, '"texto"', "string")),
    "Cargo.lock": ('# TOML fixture\nmsg = "texto"',
                   (0, "fixture", "comment"), (1, '"texto"', "string")),
    "script.rb": ('# Ruby fixture\nputs "texto"',
                  (0, "fixture", "comment"), (1, '"texto"', "string")),
    "script.php": ('<?php\n// PHP fixture\necho "texto";',
                   (1, "fixture", "comment"), (2, '"texto"', "string")),
    "source.ps": ("% PostScript fixture\n/texto (texto (nested)) def\n42 7 moveto",
                  (0, "fixture", "comment"), (1, "(texto", "string"),
                  (1, "def", "keyword"), (2, "42", "number")),
    "theme.css": ('/* CSS fixture */\nbody { color: #1e2b44; }',
                  (0, "fixture", "comment"), (1, "color", "property")),
    "project.vcxproj.filters": ('<Project attr="texto"><!-- XML fixture --></Project>',
                               (0, 'attr', "property"), (0, '"texto"', "string"), (0, "fixture", "comment")),
}
MARKDOWN = """## Demo

```csharp
// csharp fence
public class Demo {}
```

```vbnet
' vb fence
Public Class Demo
End Class
```

```lua
-- lua fence
local msg = "texto"
```
"""
FIXTURE = r"""
const ok=value=>Promise.resolve({ok:true,data:value});
const profiles={version:1,activeProfile:'Padrão',profiles:{'Padrão':{bindings:{},settings:{}}}};
const files=Object.keys(DOCS).map(name=>({id:name,name,kind:'file'}));
window.pywebview={api:{
  builtin_theme:()=>ok({}),list_plugins:()=>ok([]),
  load_preferences:()=>ok(profiles),save_preferences:x=>ok(x),set_dirty:()=>ok(true),
  choose_folder:()=>ok({id:'fixture',name:'Syntax bank'}),list_folder:()=>ok({items:files,next_offset:null}),
  read_file:id=>ok({text:DOCS[id],encoding:'UTF-8',newline:'LF',language:id.endsWith('.md')?'Markdown':'Fixture'}),
  workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
}};
"""
MATCH = f"(checks)=>{{const content=document.querySelector('.cm-content');return !!content && !({CHECK})(content,[checks]).length;}}"

def run():
    docs={name:source for name,(source,*_) in CASES.items()} | {"fences.md":MARKDOWN}
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1320,"height":900})
        page.set_default_timeout(5500)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.add_init_script("const DOCS="+json.dumps(docs)+";"+FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        editor=page.locator(".cm-content")
        for name,(source,*checks) in CASES.items():
            page.locator(".tree").get_by_role("button",name=name,exact=True).click()
            expect(page.get_by_role("tab",name=name,exact=True)).to_have_attribute("aria-selected","true")
            expected=[(source.splitlines()[row], token, "color", kind) for row,token,kind in checks]
            try:
                page.wait_for_function(MATCH,arg=expected)
            except Exception as error:
                raise AssertionError((name,editor.evaluate(CHECK,[expected]))) from error
            assert not page.locator(".md-preview").is_visible()
            page.get_by_role("button",name="Fechar "+name,exact=True).click()
        page.locator(".tree").get_by_role("button",name="fences.md",exact=True).click()
        page.wait_for_function(MATCH,arg=[
            ("// csharp fence","csharp","color","comment"),("public class Demo {}","class","color","keyword"),
            ("' vb fence","vb","color","comment"),("Public Class Demo","Public","color","keyword"),
            ("-- lua fence","lua","color","comment"),('local msg = "texto"','local',"color","keyword"),
        ])
        expect(page.locator(".md-preview h2")).to_have_text("Demo")
        assert not errors,errors
        print(f"PASS: {len(CASES)} real grammar cases including C#/VB and Markdown fences")
        browser.close()

if __name__=="__main__":
    run()

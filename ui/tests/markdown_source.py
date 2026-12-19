"""Compiled workbench: Markdown editing, embedded syntax and unchanged source on save."""
import json
import os
from playwright.sync_api import expect, sync_playwright
from smoke import served

SOURCE = """# Markdown fixture

Mix **bold**, *emphasis*, ~~deleted~~ and `inline code`.
[Reference](https://example.invalid/notes)

````CSS panel
.card {
  color: #abc; /* first comment
                  next part */
}
````

~~~js
const text = "// a string"; // a comment
~~~

<!-- html comment
     still a comment -->

```unknownlang
// ordinary fallback
```

| A | B |
| --- | --- |
| 1 | 2 |

Normal prose."""
FIXTURE = r"""
const ok=data=>Promise.resolve({ok:true,data});
const file={id:'md',name:'notes.md',kind:'file'};
const prefs={version:1,activeProfile:'Padrão',profiles:{'Padrão':{settings:{},bindings:{}}}};
window.pywebview={api:{
  builtin_theme:()=>ok({}),load_preferences:()=>ok(prefs),save_preferences:value=>ok(value),
  list_plugins:()=>ok([]),set_dirty:()=>ok(null),choose_folder:()=>ok({id:'d',name:'Sample'}),
  list_folder:()=>ok({items:[file],next_offset:null}),workspace_settings:()=>ok({}),folder_settings:()=>ok({}),
  read_file:()=>ok({text:SOURCE,encoding:'UTF-8',newline:'LF',language:'Markdown'}),
  save_file:(id,text)=>{window.saved=text;return ok(file)}
}};
"""
CHECK = """(content,[items])=>{
  const colors=new Map();
  function color(token){
    if(!colors.has(token)){
      const probe=document.createElement('span');
      probe.style.color='var(--syntax-'+token+')';content.after(probe);
      colors.set(token,getComputedStyle(probe).color);probe.remove();
    }
    return colors.get(token);
  }
  return items.flatMap(([line,part,prop,want])=>{
    const row=[...content.querySelectorAll('.cm-line')].find(r=>r.textContent===line);
    if(!row)return [[line,'missing']];
    const start=line.indexOf(part),walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT);
    let n,offset=0;
    while(n=walker.nextNode()){
      const end=offset+n.length;
      if(start>=offset && start<end){
        const val=getComputedStyle(n.parentElement)[prop];
        const expected=prop==='color'?color(want):want;
        return val===expected?[]:[[line,part,val,expected]];
      }
      offset=end;
    }
    return [[part,'missing']];
  })
}"""


def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1450,"height":1000})
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.add_init_script("const SOURCE="+json.dumps(SOURCE)+";"+FIXTURE)
        page.goto(url)
        page.locator("body[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        page.get_by_role("button",name="notes.md",exact=True).click()
        expect(page.locator(".md-preview h1")).to_have_text("Markdown fixture")
        editor=page.locator(".cm-content")
        lines=SOURCE.splitlines()
        checks=[
            (lines[0],"Markdown","color","heading"),
            (lines[2],"bold","fontWeight","700"),
            (lines[2],"emphasis","fontStyle","italic"),
            (lines[2],"deleted","textDecorationLine","line-through"),
            (lines[2],"inline code","color","string"),
            (lines[3],"https","color","link"),
            (lines[5],"`","color","comment"),(lines[5],"CSS","color","type"),
            (lines[6],"card","color","type"),(lines[7],"color","color","property"),
            (lines[7],"#abc","color","string"),(lines[7],"first","color","comment"),
            (lines[8],"next","color","comment"),
            (lines[13],"const","color","keyword"),(lines[13],"a string","color","string"),
            (lines[13],"a comment","color","comment"),
            (lines[16],"html comment","color","comment"),(lines[17],"still","color","comment"),
            (lines[20],"ordinary","color","string"),
        ]
        expect(editor.locator(".cm-line").last).to_have_text("Normal prose.")
        missing=editor.evaluate(CHECK,[checks])
        assert not missing,missing
        assert editor.locator(".cm-line").all_text_contents()==lines
        # Changing a fence's info string re-parses that block, not the whole document as CSS.
        editor.focus()
        page.keyboard.press("Control+Home")
        for _ in range(5):
            page.keyboard.press("ArrowDown")
        page.keyboard.press("End")
        page.keyboard.press("Shift+Home")
        page.keyboard.insert_text("````not-a-language")
        expect(editor.get_by_text("````not-a-language", exact=True)).to_have_count(1)
        assert not editor.evaluate(CHECK, [[(lines[7], "color", "color", "string")]])
        page.keyboard.press("Control+z")
        expect(editor.locator(".cm-line").nth(5)).to_have_text(lines[5])
        assert not editor.evaluate(CHECK, [[(lines[7], "color", "color", "property")]])
        # The editable source, not the rendered preview, is saved literally.
        editor.focus()
        page.keyboard.press("Control+End")
        page.keyboard.type("!")
        page.keyboard.press("Control+s")
        page.wait_for_function("expected => window.saved === expected", arg=SOURCE+"!")
        assert not errors,errors
        print("PASS: compiled Markdown source: GFM, fences/aliases, CSS/JS tokens, comments, unknown fallback, raw save")
        browser.close()

if __name__=="__main__":
    test()

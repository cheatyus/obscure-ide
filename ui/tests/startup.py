"""Launch the literal Vite bundle behind the real native static host/CSP.

Chromium stands in for WebView2 on Linux. Only WebView's RPC transport and delayed
injection are simulated; the methods and preference file are the Python host's.
"""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "app"))
from assets import BundledUI, LocalFrontend
from bridge import NativeFiles
from main import ChromeApi
from preferences import defaults

START = r"""
window.pywebview={api:{}};
window.startupProbe={};
window.addEventListener('securitypolicyviolation',event=>{
  (window.startupProbe.csp ??= []).push(event.blockedURI);
});
document.addEventListener('DOMContentLoaded',()=>{
  const script=document.createElement('script');
  script.src=new URL('startup-probe.js',document.baseURI);
  document.head.append(script);
});
"""
FINISH = r"""
const probe=window.startupProbe;
const api=window.pywebview.api;
function expose(name){
  // WebView2 injects RPC wrappers natively. A page-script proxy simulates
  // transport on Linux without changing or bypassing either CSP policy.
  api[name]=(...args)=>window.nativeStartupRpc(name,args);
}
setTimeout(()=>{
  probe.earlyReady=window.obscureReady===true;
  probe.earlyError=document.body.innerText.includes('Preferências não carregadas');
  // A premature event is not enough; the methods below must exist first.
  window.dispatchEvent(new Event('pywebviewready'));
  try { expose('load_preferences'); } catch(e) { probe.stubError=String(e); }
  probe.partial=true;
},350);
setTimeout(()=>{
  probe.partialReady=window.obscureReady===true;
  probe.partialError=document.body.innerText.includes('Preferências não carregadas');
  try {
    for (const name of ['builtin_theme','list_plugins','read_file','set_dirty','workspace_roots','save_preferences']) expose(name);
    if (window.startupDispatchFinish) window.dispatchEvent(new Event('pywebviewready'));
  } catch(e) { probe.stubError=String(e); }
  probe.finished=true;
},1050);
"""

def run():
    with TemporaryDirectory(prefix="obscure-startup-") as path, sync_playwright() as p:
        native = NativeFiles(SimpleNamespace(dirty=lambda _value: None), Path(path))
        host = ChromeApi(native, lambda: True)
        initial = defaults()
        initial["profiles"][initial["activeProfile"]]["settings"].update(fontSize=19, secondarySidebar=True)
        host._settings.save(initial, 0)
        calls = []
        allowed = {"builtin_theme", "list_plugins", "read_file", "set_dirty", "workspace_roots",
                   "load_preferences", "save_preferences"}
        def invoke(name, args):
            assert name in allowed, name
            calls.append(name)
            return getattr(host, name)(*args)

        engine = LocalFrontend(BundledUI(root / "ui" / "dist"))
        engine.start()
        try:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/chromium"),
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            for dispatch_finish in (True, False):
                calls.clear()
                page = browser.new_page()
                page.set_default_timeout(6000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.expose_function("nativeStartupRpc", invoke)
                page.add_init_script(START+"\nwindow.startupDispatchFinish="+str(dispatch_finish).lower()+";")
                page.route(engine.url+"startup-probe.js",
                    lambda route: route.fulfill(content_type="text/javascript", body=FINISH))
                response = page.goto(engine.url)
                assert "object-src 'none'" in response.headers["content-security-policy"]
                page.locator(".workbench").wait_for()
                page.locator(".rail .rail-settings").click()
                prefs = page.get_by_role("dialog", name="Preferências")
                page.wait_for_function("()=>window.startupProbe.finished")
                probe = page.evaluate("()=>window.startupProbe")
                assert not probe.get("stubError") and not probe.get("csp"), probe
                assert not probe.get("earlyReady") and not probe.get("partialReady"), probe
                assert not probe.get("earlyError") and not probe.get("partialError"), probe
                page.locator("body[data-obscure-ready=true]").wait_for(state="attached")
                expect(prefs.get_by_label("Fonte do código")).to_have_value("19")
                expect(prefs.get_by_label("Fonte do código")).to_be_enabled()
                assert page.locator("html").evaluate("(el)=>getComputedStyle(el).getPropertyValue('--obs-code-font')") == "19px"
                assert calls.count("load_preferences") == 1 and "save_preferences" not in calls, calls
                assert not errors, errors
                page.close()
            browser.close()
            print("PASS: real LocalFrontend CSP and compiled page; delayed callable bridge, with or without finish event; real preference startup hydration, no writes")
        finally:
            engine.stop()
            host._close_services()

if __name__ == "__main__":
    run()

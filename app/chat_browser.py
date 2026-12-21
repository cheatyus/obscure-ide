"""Lightweight headless Chromium CDP controller for Obscure workspace tools."""
from __future__ import annotations

import base64
from collections import deque
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_ACTIONS = frozenset(("open", "read", "click", "type", "eval", "screenshot", "close"))

_READ_PAGE_JS = r"""(() => {
  const clean = (s, cap) => String(s || "").replace(/\s+/g, " ").trim().slice(0, cap);
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const st = getComputedStyle(el);
    return st.visibility !== "hidden" && st.display !== "none";
  };
  const cssEsc = (v) => {
    try { return CSS.escape(v); } catch (_) { return String(v).replace(/[^a-zA-Z0-9_-]/g, "\\$&"); }
  };
  const selectorFor = (el) => {
    if (el.id) return "#" + cssEsc(el.id);
    const tid = el.getAttribute("data-testid") || el.getAttribute("data-test");
    if (tid) return `[data-testid="${tid.replace(/"/g, '\\"')}"]`;
    const tag = el.tagName.toLowerCase();
    const name = el.getAttribute("name");
    if (name) return `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
    const aria = el.getAttribute("aria-label");
    if (aria) return `${tag}[aria-label="${aria.replace(/"/g, '\\"')}"]`;
    const parts = [];
    let cur = el;
    for (let i = 0; i < 4 && cur && cur.nodeType === 1; i++) {
      let part = cur.tagName.toLowerCase();
      if (cur.id) { parts.unshift("#" + cssEsc(cur.id)); break; }
      const p = cur.parentElement;
      if (p) {
        const same = Array.from(p.children).filter(c => c.tagName === cur.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(cur) + 1})`;
      }
      parts.unshift(part);
      cur = p;
    }
    return parts.join(" > ");
  };
  const items = [];
  const nodes = document.querySelectorAll("a, button, input, select, textarea, [role='button'], [role='link']");
  for (const el of nodes) {
    if (items.length >= 35) break;
    if (!visible(el)) continue;
    const tag = el.tagName.toLowerCase();
    const entry = {
      tag,
      selector: selectorFor(el),
      text: clean(el.innerText || el.value || el.getAttribute("aria-label") || el.getAttribute("placeholder"), 80),
    };
    const href = el.getAttribute("href");
    if (href) entry.href = clean(href, 120);
    const typ = el.getAttribute("type");
    if (tag === "input" && typ) entry.type = typ;
    items.push(entry);
  }
  const bodyText = String(document.body?.innerText || "").replace(/\n{3,}/g, "\n\n").trim().slice(0, 6000);
  return {
    url: location.href,
    title: clean(document.title, 200),
    readyState: document.readyState,
    text: bodyText,
    elements: items,
  };
})()"""


class ChatBrowserError(Exception):
    """Expected operational error raised during browser automation."""


def validate_browser_url(raw_url: str) -> str:
    text = str(raw_url or "").strip()
    if not text or len(text) > 2048 or any(ord(ch) < 32 for ch in text):
        raise ChatBrowserError("URL inválida para o navegador.")
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ChatBrowserError("Use uma URL completa http:// ou https://.")
    return text


def _playwright_candidates() -> list[Path]:
    candidates: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return candidates
    pw_root = Path(local) / "ms-playwright"
    if not pw_root.is_dir():
        return candidates
    try:
        dirs = sorted(pw_root.iterdir(), key=lambda p: p.name, reverse=True)
    except OSError:
        return candidates
    for d in dirs:
        if d.name.startswith("chromium_headless_shell-"):
            candidates.extend((
                d / "chrome-headless-shell-win64" / "chrome-headless-shell.exe",
                d / "chrome-headless-shell-win" / "chrome-headless-shell.exe",
            ))
        elif d.name.startswith("chromium-"):
            candidates.extend((
                d / "chrome-win64" / "chrome.exe",
                d / "chrome-win" / "chrome.exe",
            ))
    return candidates


def find_browser_executable() -> Path | None:
    override = os.environ.get("OBSCURE_BROWSER_EXE", "").strip()
    if override:
        p = Path(override)
        if p.is_file():
            return p
    candidates: list[Path] = []
    candidates.extend(_playwright_candidates())
    pf = os.environ.get("ProgramFiles", "")
    pf86 = os.environ.get("ProgramFiles(x86)", "")
    local = os.environ.get("LOCALAPPDATA", "")
    for base in (pf, pf86, local):
        if not base:
            continue
        b = Path(base)
        candidates.append(b / "Google" / "Chrome" / "Application" / "chrome.exe")
        candidates.append(b / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _read_cdp_targets(port: int) -> list[dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=1.2) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return data if isinstance(data, list) else []


class BrowserSession:
    """Single headless Chromium CDP session scoped to a chat turn."""

    def __init__(self, *, cancel=None):
        self._cancel = cancel
        self._proc: subprocess.Popen | None = None
        self._profile_dir: tempfile.TemporaryDirectory[str] | None = None
        self._ws = None
        self._msg_id = 0
        self._errors: deque[str] = deque(maxlen=20)

    def _cancelled(self) -> bool:
        return self._cancel is not None and self._cancel.is_set()

    def _ensure_started(self) -> None:
        if self._ws is not None:
            return
        exe = find_browser_executable()
        if exe is None:
            raise ChatBrowserError(
                "Nenhum navegador Chromium/Chrome/Edge foi encontrado nesta máquina."
            )
        try:
            import websocket
        except ImportError:
            raise ChatBrowserError("O módulo websocket-client não está disponível.") from None

        port = _free_loopback_port()
        self._profile_dir = tempfile.TemporaryDirectory(prefix="obscure-cdp-")
        args = [
            str(exe),
            f"--remote-debugging-port={port}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={self._profile_dir.name}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--metrics-recording-only",
            "--mute-audio",
            "--window-size=1280,860",
        ]
        if "headless-shell" not in exe.name.casefold():
            args.append("--headless=new")
        args.append("about:blank")

        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
            )
        except OSError as exc:
            self.close()
            raise ChatBrowserError(f"Falha ao iniciar o navegador: {exc}") from None

        ws_url = None
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            if self._cancelled():
                self.close()
                raise InterruptedError("Browser session cancelled")
            if self._proc.poll() is not None:
                self.close()
                raise ChatBrowserError("O processo do navegador encerrou inesperadamente.")
            try:
                for row in _read_cdp_targets(port):
                    if row.get("type") == "page" and row.get("webSocketDebuggerUrl"):
                        ws_url = str(row["webSocketDebuggerUrl"])
                        break
            except Exception:
                pass
            if ws_url:
                break
            time.sleep(0.15)
        if not ws_url:
            self.close()
            raise ChatBrowserError("O navegador não respondeu na porta de depuração local.")

        self._ws = websocket.create_connection(ws_url, timeout=15)
        for domain in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            self._cdp(domain)

    def _record_event(self, msg: dict) -> None:
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if method == "Runtime.consoleAPICalled" and params.get("type") in ("error", "assert"):
            parts = [str(a.get("value") or a.get("description") or "") for a in (params.get("args") or [])]
            txt = " ".join(p for p in parts if p).strip()
            if txt:
                self._errors.append(f"console.{params.get('type')}: {txt[:220]}")
        elif method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            txt = str(details.get("text") or "")
            exc_desc = str(((details.get("exception") or {}).get("description")) or "")
            combined = (exc_desc or txt).strip()
            if combined:
                self._errors.append(f"pageerror: {combined[:220]}")
        elif method == "Log.entryAdded":
            entry = params.get("entry") or {}
            if entry.get("level") == "error" and entry.get("text"):
                self._errors.append(f"log.error: {str(entry['text'])[:220]}")
        elif method == "Network.responseReceived":
            resp = params.get("response") or {}
            status = resp.get("status")
            if isinstance(status, int) and status >= 400:
                self._errors.append(f"HTTP {status}: {str(resp.get('url') or '')[:180]}")

    def _cdp(self, method: str, params: dict | None = None, timeout: float = 12.0) -> dict:
        if self._ws is None:
            raise ChatBrowserError("Sessão de navegador não iniciada.")
        self._msg_id += 1
        mid = self._msg_id
        payload = {"id": mid, "method": method, "params": params or {}}
        self._ws.settimeout(timeout)
        self._ws.send(json.dumps(payload))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._cancelled():
                raise InterruptedError("Browser session cancelled")
            raw = self._ws.recv()
            msg = json.loads(raw)
            if "id" not in msg:
                self._record_event(msg)
                continue
            if msg["id"] == mid:
                if "error" in msg:
                    err = msg["error"]
                    desc = err.get("message") if isinstance(err, dict) else str(err)
                    raise ChatBrowserError(f"CDP {method}: {desc}")
                res = msg.get("result")
                return res if isinstance(res, dict) else {}
        raise ChatBrowserError(f"Tempo esgotado aguardando {method}.")

    def _drain_events(self) -> None:
        if self._ws is None:
            return
        self._ws.settimeout(0.05)
        for _ in range(40):
            try:
                raw = self._ws.recv()
                msg = json.loads(raw)
                if "id" not in msg:
                    self._record_event(msg)
            except Exception:
                break

    def _eval_js(self, expression: str, *, await_promise: bool = True):
        res = self._cdp(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
        )
        details = res.get("exceptionDetails")
        if details:
            exc = (details.get("exception") or {}).get("description") or details.get("text") or "Erro JS"
            raise ChatBrowserError(str(exc)[:300])
        obj = res.get("result") or {}
        if "value" in obj:
            return obj["value"]
        return obj.get("description")

    def read_snapshot(self) -> dict:
        self._ensure_started()
        self._drain_events()
        snap = self._eval_js(_READ_PAGE_JS, await_promise=False)
        if not isinstance(snap, dict):
            snap = {"url": "", "title": "", "text": "", "elements": []}
        snap["errors"] = list(self._errors)[-12:]
        return snap

    def navigate(self, url: str) -> dict:
        target = validate_browser_url(url)
        self._ensure_started()
        self._errors.clear()
        nav = self._cdp("Page.navigate", {"url": target}, timeout=15.0)
        if nav.get("errorText"):
            raise ChatBrowserError(f"Falha ao abrir {target}: {nav['errorText']}")
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if self._cancelled():
                raise InterruptedError("Browser session cancelled")
            try:
                state = self._eval_js("document.readyState", await_promise=False)
                if state == "complete":
                    break
            except Exception:
                pass
            time.sleep(0.15)
        time.sleep(0.25)
        return self.read_snapshot()

    def click(self, selector: str) -> dict:
        sel = str(selector or "").strip()
        if not sel:
            raise ChatBrowserError("Informe o seletor ou texto do elemento para clicar.")
        self._ensure_started()
        find_js = (
            "((raw) => {\n"
            "  let el = null;\n"
            "  if (raw.startsWith('text=')) {\n"
            "    const q = raw.slice(5).trim().toLowerCase();\n"
            "    el = Array.from(document.querySelectorAll('a, button, [role=\"button\"], [role=\"link\"], input[type=\"submit\"], label'))\n"
            "      .find(n => (n.innerText || n.value || n.getAttribute('aria-label') || '').toLowerCase().includes(q));\n"
            "  } else {\n"
            "    try { el = document.querySelector(raw); } catch (_) {}\n"
            "    if (!el) {\n"
            "      const q = raw.toLowerCase();\n"
            "      el = Array.from(document.querySelectorAll('a, button, [role=\"button\"], [role=\"link\"]'))\n"
            "        .find(n => (n.innerText || n.getAttribute('aria-label') || '').trim().toLowerCase() === q);\n"
            "    }\n"
            "  }\n"
            "  if (!el) return null;\n"
            "  el.scrollIntoView({block: 'center', inline: 'center'});\n"
            "  const r = el.getBoundingClientRect();\n"
            "  return {found: true, x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height};\n"
            "})(" + json.dumps(sel) + ")"
        )
        loc = self._eval_js(find_js, await_promise=False)
        if not isinstance(loc, dict) or not loc.get("found"):
            raise ChatBrowserError(f"Elemento não encontrado: {sel}")
        if (loc.get("w") or 0) > 0 and (loc.get("h") or 0) > 0:
            x, y = float(loc["x"]), float(loc["y"])
            for evt in ("mouseMoved", "mousePressed", "mouseReleased"):
                params = {"type": evt, "x": x, "y": y}
                if evt != "mouseMoved":
                    params.update({"button": "left", "clickCount": 1})
                self._cdp("Input.dispatchMouseEvent", params)
        else:
            fallback_js = f"document.querySelector({json.dumps(sel)})?.click()"
            self._eval_js(fallback_js, await_promise=False)
        time.sleep(0.35)
        return self.read_snapshot()

    def fill(self, selector: str, value: str) -> dict:
        sel = str(selector or "").strip()
        if not sel:
            raise ChatBrowserError("Informe o seletor do campo para preencher.")
        self._ensure_started()
        fill_js = (
            "((raw, val) => {\n"
            "  let el = null;\n"
            "  try { el = document.querySelector(raw); } catch (_) {}\n"
            "  if (!el) {\n"
            "    const q = raw.toLowerCase();\n"
            "    el = Array.from(document.querySelectorAll('input, textarea, select'))\n"
            "      .find(n => [n.getAttribute('name'), n.getAttribute('placeholder'), n.getAttribute('aria-label')]\n"
            "        .some(a => a && a.toLowerCase().includes(q)));\n"
            "  }\n"
            "  if (!el) return false;\n"
            "  el.focus();\n"
            "  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;\n"
            "  const desc = Object.getOwnPropertyDescriptor(proto, 'value');\n"
            "  if (desc && desc.set) desc.set.call(el, val); else el.value = val;\n"
            "  el.dispatchEvent(new Event('input', {bubbles: true}));\n"
            "  el.dispatchEvent(new Event('change', {bubbles: true}));\n"
            "  return true;\n"
            "})(" + json.dumps(sel) + ", " + json.dumps(str(value or "")) + ")"
        )
        ok = self._eval_js(fill_js, await_promise=False)
        if not ok:
            raise ChatBrowserError(f"Campo não encontrado: {sel}")
        time.sleep(0.15)
        snap = self.read_snapshot()
        snap["filled"] = sel
        return snap

    def eval(self, script: str) -> dict:
        code = str(script or "").strip()
        if not code:
            raise ChatBrowserError("Informe uma expressão JS para avaliar.")
        self._ensure_started()
        value = self._eval_js(code, await_promise=True)
        encoded = json.dumps(value, ensure_ascii=False, default=str)
        if len(encoded) > 8000:
            encoded = encoded[:8000] + "...[truncated]"
            return {"value_preview": encoded, "truncated": True, "errors": list(self._errors)[-12:]}
        return {"value": value, "errors": list(self._errors)[-12:]}

    def screenshot(self, destination: Path | None = None) -> dict:
        self._ensure_started()
        res = self._cdp("Page.captureScreenshot", {"format": "png"}, timeout=12.0)
        b64 = res.get("data")
        if not isinstance(b64, str) or not b64:
            raise ChatBrowserError("Não foi possível capturar screenshot da página.")
        raw = base64.b64decode(b64)
        saved_path = None
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
            saved_path = str(destination)
        return {"captured": True, "bytes": len(raw), **({"path": saved_path} if saved_path else {})}

    def close(self) -> None:
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        pdir, self._profile_dir = self._profile_dir, None
        if pdir is not None:
            try:
                pdir.cleanup()
            except Exception:
                pass

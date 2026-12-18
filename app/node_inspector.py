"""Small DevTools controller: only the Inspector of a Node child that this app launched."""
from __future__ import annotations

import itertools
import json
import re
import threading


ENDPOINT = re.compile(r"ws://127\.0\.0\.1:([1-9]\d{0,4})/([0-9a-fA-F-]{36})\Z")
COMMANDS = {
    "pause": "Debugger.pause", "continue": "Debugger.resume",
    "step_over": "Debugger.stepOver", "step_into": "Debugger.stepInto",
    "step_out": "Debugger.stepOut",
}


class Controller:
    def __init__(self, url):
        m = ENDPOINT.fullmatch(url) if isinstance(url, str) else None
        if not m or not (1 <= int(m[1]) <= 65535):
            raise ValueError("Inspetor local da sessão não encontrado.")
        import websocket
        self._timeout = websocket.WebSocketTimeoutException
        self._socket = websocket.create_connection(url, timeout=.8, suppress_origin=True,
            http_no_proxy=["127.0.0.1"], http_proxy_host=None, redirect_limit=0, enable_multithread=True)
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._state = {"connected": True, "paused": False, "reason": "", "file": "", "line": 0}
        self._scripts = {}
        self._pending = {}
        self._closed = False
        threading.Thread(target=self._listen, name="ObscureNodeDebug", daemon=True).start()
        self._send("Debugger.enable")
        self._send("Runtime.runIfWaitingForDebugger")

    def _send(self, method):
        with self._lock:
            if self._closed:
                raise ValueError("O inspetor foi desconectado.")
            if len(self._pending) >= 32:
                raise ValueError("Aguarde o inspetor responder.")
            token = next(self._ids)
            self._pending[token] = method
            try:
                self._socket.send(json.dumps({"id": token, "method": method}, separators=(",", ":")))
            except Exception as error:
                self._pending.pop(token, None)
                raise OSError("Não foi possível enviar a ação ao inspetor local.") from error

    def _listen(self):
        try:
            while True:
                try:
                    raw = self._socket.recv()
                except self._timeout:
                    continue
                if not isinstance(raw, str) or not raw or len(raw) > 1024 * 1024:
                    break
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                with self._lock:
                    if "id" in msg:
                        self._pending.pop(msg["id"], None)
                        if isinstance(msg.get("error"), dict):
                            self._state["reason"] = "O inspetor recusou a última ação."
                    if msg.get("method") == "Debugger.scriptParsed" and len(self._scripts) < 8_000:
                        p = msg.get("params", {})
                        self._scripts[str(p.get("scriptId"))] = str(p.get("url", "")).rsplit("/", 1)[-1][:160]
                    elif msg.get("method") == "Debugger.paused":
                        p = msg.get("params", {})
                        frames = p.get("callFrames") or [{}]
                        loc = frames[0].get("location", {})
                        self._state.update(paused=True, reason=str(p.get("reason", ""))[:100],
                            file=self._scripts.get(str(loc.get("scriptId")), ""), line=int(loc.get("lineNumber", -1))+1)
                    elif msg.get("method") == "Debugger.resumed":
                        self._state.update(paused=False, reason="", file="", line=0)
        except Exception:
            pass
        finally:
            with self._lock:
                self._closed = True
                self._state.update(connected=False, paused=False)
                self._pending.clear()
            try:
                self._socket.close(timeout=.2)
            except Exception:
                pass

    def act(self, action):
        if not isinstance(action, str) or action not in COMMANDS:
            raise ValueError("Ação de depuração desconhecida.")
        self._send(COMMANDS[action])
        return True

    def state(self):
        with self._lock:
            return self._state.copy()

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._state.update(connected=False, paused=False)
        try:
            self._socket.close(timeout=.2)
        except Exception:
            pass

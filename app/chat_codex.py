"""Official OpenAI Codex CLI app-server connector (`codex app-server --stdio`)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import threading
import time as _time
from time import monotonic
import webbrowser

ID = "codex"
_USAGE_TTL = 45.0
_NPM_PACKAGE = "@openai/codex"

ERRORS = {
    "codex_cli_missing": "Instale o Codex CLI (@openai/codex) em Configurações para conectar sua conta ChatGPT / Codex.",
    "codex_auth_required": "Entre com sua conta ChatGPT / Codex em Configurações → Chat → Conexões.",
    "codex_cancelled": "Operação no Codex interrompida.",
    "codex_timeout": "O servidor Codex demorou para responder.",
    "codex_error": "Não foi possível concluir a solicitação pelo Codex CLI.",
}

_EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "ultra", "persistent", "max")
_EFFORT_SET = frozenset(_EFFORT_ORDER)


class CodexError(ValueError):
    def __init__(self, code: str, message: str | None = None):
        self.code = code
        super().__init__(message or ERRORS.get(code, ERRORS["codex_error"]))


def _npm_vendor_binaries(root: Path) -> list[Path]:
    codex_pkg = root / "node_modules" / "@openai" / "codex"
    return [
        codex_pkg / "node_modules" / "@openai" / "codex-win32-x64" / "vendor" / "x86_64-pc-windows-msvc" / "bin" / "codex.exe",
        codex_pkg / "node_modules" / "@openai" / "codex-win32-arm64" / "vendor" / "aarch64-pc-windows-msvc" / "bin" / "codex.exe",
        codex_pkg / "bin" / "codex.exe",
    ]


def find_codex_executable() -> str | None:
    """Locate the native Codex binary without spawning any child processes."""
    candidates: list[Path] = []
    if os.name == "nt":
        app_data = os.environ.get("APPDATA")
        if app_data:
            candidates.extend(_npm_vendor_binaries(Path(app_data) / "npm"))
        candidates.extend(_npm_vendor_binaries(Path.home() / "AppData" / "Roaming" / "npm"))
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "codex" / "codex.exe")
        candidates.append(Path.home() / "AppData" / "Local" / "codex" / "codex.exe")
    for path in candidates:
        if path.is_file():
            return str(path)

    for exe_name in ("codex.exe", "codex.cmd", "codex"):
        found = shutil.which(exe_name)
        if not found:
            continue
        found_path = Path(found)
        if os.name == "nt" and found_path.suffix.lower() == ".ps1":
            continue
        if os.name == "nt" and found_path.suffix.lower() == ".cmd":
            for sib in _npm_vendor_binaries(found_path.parent):
                if sib.is_file():
                    return str(sib)
        return str(found_path)

    posix_bin = Path.home() / ".local" / "bin" / ("codex.exe" if os.name == "nt" else "codex")
    if posix_bin.is_file():
        return str(posix_bin)
    return None


def _is_auth_error_message(message: str) -> bool:
    low = (message or "").lower()
    return any(tok in low for tok in ("auth", "login", "sign in", "signin", "credential", "token", "unauthoriz", "401"))


class _CodexProcess:
    def __init__(self, binary: str, cwd: str):
        if os.name == "nt" and binary.lower().endswith(".cmd"):
            args = ["cmd.exe", "/c", binary, "app-server", "--stdio"]
        else:
            args = [binary, "app-server", "--stdio"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            args,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=flags,
        )
        self._next_id = 1
        self._queue: Queue[dict | None] = Queue()
        self._closed = threading.Event()
        self._write_lock = threading.Lock()
        self._reader = threading.Thread(target=self._read_loop, name="obscure-codex-read", daemon=True)
        self._reader.start()

    def _read_loop(self):
        try:
            assert self.proc.stdout is not None
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    self._queue.put(msg)
        finally:
            self._queue.put(None)

    def send(self, payload: dict):
        with self._write_lock:
            if self._closed.is_set() or self.proc.stdin is None:
                raise CodexError("codex_error")
            try:
                self.proc.stdin.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                raise CodexError("codex_error") from None

    def notify(self, method: str, params: dict | None = None):
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)

    def reply(self, req_id, result: dict):
        self.send({"jsonrpc": "2.0", "id": req_id, "result": result})

    def _raise_rpc_error(self, err: dict):
        err_msg = str(err.get("message") or "")
        if _is_auth_error_message(err_msg):
            raise CodexError("codex_auth_required", err_msg or ERRORS["codex_auth_required"])
        raise CodexError("codex_error", err_msg or ERRORS["codex_error"])

    def request(
        self,
        method: str,
        params: dict | None = None,
        *,
        cancel=None,
        timeout: float = 45.0,
        on_notify=None,
        on_server_request=None,
    ) -> dict:
        req_id = self._next_id
        self._next_id += 1
        payload: dict = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)
        hard_deadline = monotonic() + max(timeout * 3.0, 1800.0) if timeout >= 60.0 else monotonic() + timeout
        deadline = monotonic() + timeout
        while True:
            if cancel is not None and cancel.is_set():
                raise CodexError("codex_cancelled")
            remaining = min(deadline, hard_deadline) - monotonic()
            if remaining <= 0:
                raise CodexError("codex_timeout")
            try:
                msg = self._queue.get(timeout=min(0.15, remaining))
            except Empty:
                continue
            if msg is None:
                raise CodexError("codex_error")
            if "id" in msg and "method" not in msg and msg["id"] == req_id:
                if "error" in msg and isinstance(msg["error"], dict):
                    self._raise_rpc_error(msg["error"])
                result = msg.get("result")
                return result if isinstance(result, dict) else {}
            mname = msg.get("method")
            if isinstance(mname, str):
                if timeout >= 60.0:
                    deadline = min(hard_deadline, monotonic() + timeout)
                mparams = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                if "id" in msg:
                    if on_server_request is not None:
                        outcome = on_server_request(mname, mparams)
                    else:
                        outcome = {"decision": "decline"}
                    self.reply(msg["id"], outcome)
                elif on_notify is not None:
                    on_notify(mname, mparams)

    def pump(
        self,
        until,
        *,
        cancel=None,
        timeout: float = 600.0,
        on_notify=None,
        on_server_request=None,
    ):
        hard_deadline = monotonic() + max(timeout * 3.0, 1800.0) if timeout >= 60.0 else monotonic() + timeout
        deadline = monotonic() + timeout
        while not until():
            if cancel is not None and cancel.is_set():
                raise CodexError("codex_cancelled")
            remaining = min(deadline, hard_deadline) - monotonic()
            if remaining <= 0:
                raise CodexError("codex_timeout")
            try:
                msg = self._queue.get(timeout=min(0.15, remaining))
            except Empty:
                continue
            if msg is None:
                raise CodexError("codex_error")
            mname = msg.get("method")
            if isinstance(mname, str):
                if timeout >= 60.0:
                    deadline = min(hard_deadline, monotonic() + timeout)
                mparams = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                if "id" in msg:
                    if on_server_request is not None:
                        outcome = on_server_request(mname, mparams)
                    else:
                        outcome = {"decision": "decline"}
                    self.reply(msg["id"], outcome)
                elif on_notify is not None:
                    on_notify(mname, mparams)

    def close(self):
        self._closed.set()
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                try:
                    self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
        for pipe in (self.proc.stdout, self.proc.stderr):
            try:
                if pipe:
                    pipe.close()
            except OSError:
                pass


def _open_browser_url(url: str):
    if os.name == "nt":
        try:
            os.startfile(url)
            return
        except OSError:
            pass
    webbrowser.open(url)


def _format_reset_iso(value) -> str | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _classify_codex_window(window_mins, fallback: str) -> tuple[str, str]:
    if isinstance(window_mins, (int, float)) and window_mins > 0:
        mins = float(window_mins)
        if mins <= 360:
            return "5h", "5 horas"
        if mins >= 6 * 24 * 60:
            return "weekly", "Semanal"
        hours = int(round(mins / 60.0))
        return f"{hours}h", f"{hours} horas"
    if fallback == "weekly":
        return "weekly", "Semanal"
    return "5h", "5 horas"


def _parse_codex_window(raw: dict | None, fallback: str, group_name: str, slot_name: str) -> dict | None:
    if not isinstance(raw, dict):
        return None
    used_raw = raw.get("usedPercent")
    if not isinstance(used_raw, (int, float)):
        return None
    used_pct = round(max(0.0, min(100.0, float(used_raw))), 1)
    rem_pct = round(max(0.0, min(100.0, 100.0 - used_pct)), 1)
    win_key, label = _classify_codex_window(raw.get("windowDurationMins"), fallback)
    return {
        "id": f"{group_name}:{slot_name}:{win_key}",
        "window": win_key,
        "group": group_name,
        "label": label,
        "usedPercent": used_pct,
        "remainingPercent": rem_pct,
        "resetAt": _format_reset_iso(raw.get("resetsAt")),
        "description": "",
    }


def _parse_codex_rate_limits(result: dict) -> dict:
    if not isinstance(result, dict):
        return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}

    snapshots: list[tuple[str, dict]] = []
    by_id = result.get("rateLimitsByLimitId")
    if isinstance(by_id, dict) and by_id:
        ordered_keys = (["codex"] if "codex" in by_id else []) + [k for k in by_id if k != "codex"]
        for key in ordered_keys:
            snap = by_id.get(key)
            if isinstance(snap, dict):
                snapshots.append((str(key), snap))
    single = result.get("rateLimits")
    if isinstance(single, dict) and not snapshots:
        snapshots.append((str(single.get("limitId") or "codex"), single))

    parsed_groups: list[dict] = []
    flat_windows: list[dict] = []
    plan_type: str | None = None
    notes: list[str] = []

    for limit_key, snap in snapshots:
        pt = snap.get("planType")
        if plan_type is None and isinstance(pt, str) and pt.strip() and pt.strip() != "unknown":
            plan_type = pt.strip()
        raw_name = snap.get("limitName")
        g_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else ("Codex" if limit_key == "codex" else limit_key)

        buckets: list[dict] = []
        primary = _parse_codex_window(snap.get("primary"), "5h", g_name, "primary")
        if primary is not None:
            buckets.append(primary)
        secondary = _parse_codex_window(snap.get("secondary"), "weekly", g_name, "secondary")
        if secondary is not None:
            buckets.append(secondary)

        if not buckets:
            continue

        seen_win = {b["window"] for b in buckets}
        if len(seen_win) != len(buckets):
            # Preserve unique order when two slots exist with different labels.
            for idx, bkt in enumerate(buckets):
                bkt["id"] = f"{g_name}:{idx}:{bkt['window']}"

        credits = snap.get("credits")
        desc = ""
        if isinstance(credits, dict):
            if credits.get("unlimited") is True:
                desc = "Ilimitado"
            elif credits.get("hasCredits") is True and isinstance(credits.get("balance"), str) and credits["balance"].strip():
                desc = f"Créditos: {credits['balance'].strip()}"

        parsed_groups.append({
            "name": g_name,
            "description": desc,
            "models": [],
            "buckets": buckets,
        })
        flat_windows.extend(buckets)
        if desc and desc not in notes:
            notes.append(desc)

    if not parsed_groups:
        return {
            "supported": True,
            "provider": ID,
            "planType": plan_type,
            "groups": [],
            "windows": [],
            "updatedAt": int(_time.time()),
            "note": "",
        }

    return {
        "supported": True,
        "provider": ID,
        "planType": plan_type,
        "groups": parsed_groups,
        "windows": flat_windows,
        "updatedAt": int(_time.time()),
        "note": " · ".join(notes),
    }


def _parse_fast_tier(row: dict) -> tuple[bool, str | None]:
    tiers = row.get("serviceTiers")
    if isinstance(tiers, list):
        for tier in tiers:
            if isinstance(tier, dict) and str(tier.get("id") or "").lower() in ("priority", "fast"):
                desc = str(tier.get("description") or tier.get("name") or "")
                match = re.search(r"(\d+(?:\.\d+)?)\s*x", desc, flags=re.IGNORECASE)
                return True, f"{match.group(1)}x" if match else None
            if isinstance(tier, str) and tier.lower() in ("priority", "fast"):
                return True, None
    extra = row.get("additionalSpeedTiers")
    if isinstance(extra, list) and any(str(t).lower() in ("priority", "fast") for t in extra):
        return True, None
    return False, None


def _parse_codex_models(result: dict) -> list[dict]:
    data = result.get("data") if isinstance(result, dict) else None
    if not isinstance(data, list):
        return []
    models: list[dict] = []
    seen: set[str] = set()
    for row in data:
        if not isinstance(row, dict) or row.get("hidden") is True:
            continue
        mid = str(row.get("model") or row.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        raw_label = row.get("displayName")
        label = raw_label.strip() if isinstance(raw_label, str) and raw_label.strip() else mid

        raw_efforts = row.get("supportedReasoningEfforts")
        efforts: list[str] = []
        if isinstance(raw_efforts, list):
            for opt in raw_efforts:
                val = opt.get("reasoningEffort") if isinstance(opt, dict) else opt
                if isinstance(val, str):
                    norm = val.strip().lower()
                    if norm in _EFFORT_SET and norm not in efforts:
                        efforts.append(norm)
        def_eff = row.get("defaultReasoningEffort")
        default_effort = def_eff.strip().lower() if isinstance(def_eff, str) and def_eff.strip().lower() in efforts else None

        supports_fast, fast_mult = _parse_fast_tier(row)
        entry: dict = {
            "id": mid,
            "label": label,
            "supportsWorkspaceTools": True,
        }
        if efforts:
            entry["reasoningEfforts"] = efforts
        if default_effort:
            entry["defaultReasoningEffort"] = default_effort
        if supports_fast:
            entry["supportsFast"] = True
            if fast_mult:
                entry["fastMultiplier"] = fast_mult
        if row.get("isDefault") is True:
            entry["isDefault"] = True
        models.append(entry)
    return models


def _format_history_prompt(history: list[dict]) -> str:
    if len(history) == 1:
        return history[0]["text"]
    lines = ["Contexto recente da conversa:"]
    for row in history[:-1]:
        speaker = "Usuário" if row["role"] == "user" else "Assistente"
        lines.append(f"{speaker}: {row['text']}")
    lines.append(f"\nSolicitação atual:\n{history[-1]['text']}")
    return "\n\n".join(lines)


def _normalize_path(raw: str, cwd: str = "") -> str:
    text = raw.strip()
    if len(text) >= 4 and text[0] == "/" and text[1].isalpha() and text[2] == ":" and text[3] in ("/", "\\"):
        text = text.lstrip("/")
    if cwd:
        try:
            rel = Path(text).resolve(strict=False).relative_to(Path(cwd).resolve(strict=False)).as_posix()
            if rel and rel != ".":
                return rel[:260]
        except ValueError:
            pass
    return text.replace("\\", "/")[:260]


def _command_activity_info(item: dict, cwd: str) -> tuple[str, str, str]:
    cmd = str(item.get("command") or "").strip()
    actions = item.get("commandActions")
    if isinstance(actions, list) and actions:
        first = actions[0]
        if isinstance(first, dict):
            atype = str(first.get("type") or "")
            path_val = first.get("path")
            if atype == "read" and isinstance(path_val, str) and path_val.strip():
                return "read", "Ler arquivo", _normalize_path(path_val, cwd)
            if atype == "listFiles":
                target = _normalize_path(path_val, cwd) if isinstance(path_val, str) and path_val.strip() else _normalize_path(str(item.get("cwd") or cwd), cwd)
                return "find", "Listar pasta", target or "."
            if atype == "search":
                q = str(first.get("query") or first.get("path") or cmd).strip()
                return "find", "Buscar no projeto", q[:260]
    return "run", cmd[:120] or "Executar comando", cmd[:260]


def _item_status(raw: str | None) -> str:
    low = (raw or "").lower()
    if low in ("completed", "done", "success"):
        return "done"
    if low in ("failed", "declined", "error"):
        return "error"
    return "running"


def _patch_kind(kind_val) -> str:
    if isinstance(kind_val, dict):
        return str(kind_val.get("type") or "update").lower()
    if isinstance(kind_val, str):
        return kind_val.lower()
    return "update"


def _parse_unified_diff_sides(diff_text: str) -> tuple[str | None, str]:
    before_lines: list[str] = []
    after_lines: list[str] = []
    saw_hunk = False
    for line in (diff_text or "").splitlines():
        if line.startswith("@@"):
            saw_hunk = True
            continue
        if not saw_hunk and (line.startswith("---") or line.startswith("+++") or line.startswith("diff ") or line.startswith("index ")):
            continue
        if line.startswith("-"):
            before_lines.append(line[1:])
        elif line.startswith("+"):
            after_lines.append(line[1:])
        elif line.startswith(" "):
            before_lines.append(line[1:])
            after_lines.append(line[1:])
    before = "\n".join(before_lines) if before_lines else None
    after = "\n".join(after_lines)
    return before, after


class CodexAdapter:
    """Official OpenAI Codex CLI adapter using `codex app-server --stdio`."""

    def __init__(self, config, *, which=find_codex_executable, process_factory=_CodexProcess, open_browser=_open_browser_url):
        self._config = config
        self._which = which
        self._process_factory = process_factory
        self._open_browser = open_browser
        self._lock = threading.Lock()
        self._usage_lock = threading.Lock()
        self._pending_cancel: threading.Event | None = None
        self._pending_login_id: str | None = None
        self._pending_client: _CodexProcess | None = None
        self._cached_models: list[dict] = []
        self._usage_cache: tuple[float, dict] | None = None

    def _binary(self) -> str | None:
        return self._which()

    def _is_connected(self) -> bool:
        try:
            return self._config.read().get("codex", {}).get("connected") is True
        except ValueError:
            return False

    def status(self) -> dict:
        binary = self._binary()
        with self._lock:
            connecting = self._pending_cancel is not None
        return {
            "installed": binary is not None,
            "connected": bool(binary) and self._is_connected(),
            "connecting": connecting,
        }

    def probe(self) -> dict:
        # Never spawn subprocesses or touch ~/.codex during cold startup probe.
        state = self.status()
        if not state["installed"]:
            return {"available": False, "detail": ERRORS["codex_cli_missing"]}
        if not state["connected"]:
            return {"available": False, "detail": ERRORS["codex_auth_required"]}
        return {"available": True, "detail": "Conectado ao Codex CLI oficial."}

    def _initialize(self, client: _CodexProcess, cancel=None) -> dict:
        res = client.request(
            "initialize",
            {
                "clientInfo": {"name": "obscure_ide", "title": "Obscure IDE", "version": "0.6.9"},
                "capabilities": {"experimentalApi": True},
            },
            cancel=cancel,
            timeout=25.0,
        )
        client.notify("initialized")
        return res

    def _cwd(self, workspace_handler=None) -> str:
        cwd = getattr(workspace_handler, "cwd", None) if workspace_handler is not None else None
        if isinstance(cwd, str) and Path(cwd).is_dir():
            return cwd
        return str(Path.home())

    def connect(self) -> dict:
        binary = self._binary()
        if not binary:
            raise CodexError("codex_cli_missing")
        with self._lock:
            if self._pending_cancel is not None:
                raise CodexError("codex_error", "Já existe uma conexão Codex em andamento.")
            cancel = self._pending_cancel = threading.Event()
        client = self._process_factory(binary, str(Path.home()))
        with self._lock:
            self._pending_client = client
        login_id: str | None = None
        try:
            self._initialize(client, cancel)
            acct = client.request("account/read", {"refreshToken": False}, cancel=cancel, timeout=20.0)
            if not isinstance(acct.get("account"), dict):
                start = client.request("account/login/start", {"type": "chatgpt"}, cancel=cancel, timeout=20.0)
                auth_url = start.get("authUrl")
                raw_lid = start.get("loginId")
                login_id = raw_lid if isinstance(raw_lid, str) and raw_lid else None
                with self._lock:
                    self._pending_login_id = login_id
                if isinstance(auth_url, str) and auth_url.strip():
                    self._open_browser(auth_url.strip())
                done_state: dict = {"done": False, "success": False, "error": None}

                def on_login_notify(method: str, params: dict):
                    if method == "account/login/completed":
                        pid = params.get("loginId")
                        if login_id and isinstance(pid, str) and pid and pid != login_id:
                            return
                        done_state["done"] = True
                        done_state["success"] = params.get("success") is True
                        done_state["error"] = params.get("error")

                client.pump(lambda: done_state["done"], cancel=cancel, timeout=180.0, on_notify=on_login_notify)
                if not done_state["success"]:
                    err_txt = str(done_state.get("error") or "")
                    raise CodexError("codex_auth_required", err_txt or ERRORS["codex_auth_required"])

            models_res = client.request("model/list", {"limit": 50}, cancel=cancel, timeout=20.0)
            parsed = _parse_codex_models(models_res)
            with self._lock:
                self._cached_models = parsed
            try:
                rl = client.request("account/rateLimits/read", {}, cancel=cancel, timeout=15.0)
                parsed_rl = _parse_codex_rate_limits(rl)
                with self._usage_lock:
                    self._usage_cache = (monotonic(), parsed_rl)
            except CodexError:
                with self._usage_lock:
                    self._usage_cache = None
            self._config.set_codex_connected(True)
            with self._lock:
                self._pending_cancel = None
            return self.status()
        except CodexError as exc:
            if exc.code == "codex_cancelled" and login_id:
                try:
                    client.request("account/login/cancel", {"loginId": login_id}, timeout=5.0)
                except CodexError:
                    pass
            raise
        finally:
            client.close()
            with self._lock:
                self._pending_cancel = None
                self._pending_login_id = None
                self._pending_client = None

    def cancel_connect(self) -> bool:
        with self._lock:
            if self._pending_cancel is None:
                return False
            self._pending_cancel.set()
            lid = self._pending_login_id
            cli = self._pending_client
        if cli is not None and lid:
            try:
                cli.request("account/login/cancel", {"loginId": lid}, timeout=3.0)
            except CodexError:
                pass
        return True

    def disconnect(self) -> dict:
        binary = self._binary()
        if binary:
            client = self._process_factory(binary, str(Path.home()))
            try:
                self._initialize(client)
                client.request("account/logout", {}, timeout=10.0)
            except CodexError:
                pass
            finally:
                client.close()
        with self._lock:
            self._cached_models = []
        with self._usage_lock:
            self._usage_cache = None
        self._config.set_codex_connected(False)
        return self.status()

    def install_cli(self) -> dict:
        npm_bin = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
        if not npm_bin:
            raise CodexError("codex_cli_missing", "Instale o Node.js/npm e execute `npm install -g @openai/codex`.")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.run(
            [npm_bin, "install", "-g", _NPM_PACKAGE],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            creationflags=flags,
        )
        if proc.returncode != 0 or not self._binary():
            raise CodexError("codex_cli_missing", "Não foi possível instalar o Codex CLI (@openai/codex).")
        return self.status()

    def usage(self, *, force: bool = False) -> dict:
        binary = self._binary()
        if not binary:
            return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "cli_missing"}
        if not self._is_connected():
            return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "disconnected"}
        with self._usage_lock:
            now = monotonic()
            if not force and self._usage_cache is not None and (now - self._usage_cache[0]) < _USAGE_TTL:
                return self._usage_cache[1]
        client = self._process_factory(binary, str(Path.home()))
        try:
            self._initialize(client)
            acct = client.request("account/read", {"refreshToken": False}, timeout=15.0)
            if not isinstance(acct.get("account"), dict):
                self._config.set_codex_connected(False)
                with self._usage_lock:
                    self._usage_cache = None
                return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "auth_required"}
            raw = client.request("account/rateLimits/read", {}, timeout=15.0)
            parsed = _parse_codex_rate_limits(raw)
            with self._usage_lock:
                self._usage_cache = (monotonic(), parsed)
            return parsed
        except CodexError as exc:
            if exc.code == "codex_auth_required":
                self._config.set_codex_connected(False)
                with self._usage_lock:
                    self._usage_cache = None
                return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "auth_required"}
            with self._usage_lock:
                if self._usage_cache is not None:
                    return self._usage_cache[1]
            return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
        except (OSError, subprocess.SubprocessError):
            with self._usage_lock:
                if self._usage_cache is not None:
                    return self._usage_cache[1]
            return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
        finally:
            client.close()

    def models(self, cancel) -> list[dict]:
        binary = self._binary()
        if not binary:
            raise CodexError("codex_cli_missing")
        if not self._is_connected():
            raise CodexError("codex_auth_required")
        client = self._process_factory(binary, str(Path.home()))
        try:
            self._initialize(client, cancel)
            acct = client.request("account/read", {"refreshToken": False}, cancel=cancel, timeout=20.0)
            if not isinstance(acct.get("account"), dict):
                self._config.set_codex_connected(False)
                raise CodexError("codex_auth_required")
            res = client.request("model/list", {"limit": 50}, cancel=cancel, timeout=25.0)
            parsed = _parse_codex_models(res)
            with self._lock:
                self._cached_models = parsed
            return parsed
        except CodexError as exc:
            if exc.code == "codex_auth_required":
                self._config.set_codex_connected(False)
            raise
        finally:
            client.close()

    def stream(
        self,
        history,
        model,
        emit,
        cancel,
        *,
        reasoning_effort=None,
        service_tier=None,
        workspace_handler=None,
    ):
        binary = self._binary()
        if not binary:
            raise CodexError("codex_cli_missing")
        if not self._is_connected():
            raise CodexError("codex_auth_required")

        mode = getattr(workspace_handler, "mode", "off") if workspace_handler is not None else "off"
        cwd = self._cwd(workspace_handler)
        if mode == "full_access":
            sandbox = "danger-full-access"
            approval_policy = "never"
        elif mode == "off":
            sandbox = "read-only"
            approval_policy = "on-request"
        else:
            sandbox = "workspace-write"
            approval_policy = "on-request"

        client = self._process_factory(binary, cwd)
        thread_id: str | None = None
        turn_id: str | None = None
        think_cb = getattr(emit, "thinking", None)
        activity_cb = getattr(emit, "activity", None)
        plan_cb = getattr(emit, "plan", None)
        model_plan_cb = getattr(emit, "model_plan", None)
        workspace_model_plan = getattr(workspace_handler, "record_model_plan", None)
        tracking = workspace_handler is not None and hasattr(workspace_handler, "begin_external_tracking")
        has_thinking_chunk = False
        recorded_cmds: set[str] = set()
        recorded_changes: set[str] = set()
        child_threads: dict[str, dict] = {}
        seen_parent_msgs: set[str] = set()
        emitted_text_len = 0

        def emit_activity(act_id: str, **kwargs):
            if workspace_handler is not None and hasattr(workspace_handler, "record_external_activity"):
                workspace_handler.record_external_activity(act_id, **kwargs)
            elif callable(activity_cb):
                activity_cb(act_id, **kwargs)

        def emit_subagent(ctid: str, *, status: str | None = None):
            info = child_threads.setdefault(ctid, {})
            if status:
                info["status"] = status
            role = info.get("role") or "Subagente"
            prompt_txt = info.get("prompt") or ""
            out_txt = info.get("output") or ""
            combined = ""
            if prompt_txt:
                combined += f"Tarefa:\n{prompt_txt}\n\n"
            if out_txt:
                combined += f"Resposta:\n{out_txt}"
            emit_activity(
                f"subagent-{ctid}",
                kind="subagent",
                title=f"Subagente · {role}"[:120],
                target=(prompt_txt or info.get("apath") or ctid[:12])[:260],
                status=info.get("status") or "running",
                detail=info.get("detail") or "",
                text=combined.strip()[:8192] or None,
            )

        try:
            self._initialize(client, cancel)
            thread_params: dict = {
                "cwd": cwd,
                "model": model,
                "approvalPolicy": approval_policy,
                "sandbox": sandbox,
                "ephemeral": True,
            }
            if service_tier == "fast":
                thread_params["serviceTier"] = "priority"
            started = client.request("thread/start", thread_params, cancel=cancel, timeout=30.0)
            thread_obj = started.get("thread") if isinstance(started.get("thread"), dict) else {}
            thread_id = thread_obj.get("id")
            if not isinstance(thread_id, str) or not thread_id:
                raise CodexError("codex_error")

            if tracking:
                workspace_handler.begin_external_tracking()

            turn_params: dict = {
                "threadId": thread_id,
                "input": [{"type": "text", "text": _format_history_prompt(history)}],
                "model": model,
                "summary": "detailed",
            }
            if reasoning_effort:
                turn_params["effort"] = reasoning_effort
            if service_tier == "fast":
                turn_params["serviceTier"] = "priority"

            turn_state: dict = {"completed": False, "status": "completed", "error": None}
            turn_res = client.request("turn/start", turn_params, cancel=cancel, timeout=30.0)
            if isinstance(turn_res.get("turn"), dict) and isinstance(turn_res["turn"].get("id"), str):
                turn_id = turn_res["turn"]["id"]

            def handle_item(item: dict, *, completed: bool, event_thread_id: str | None = None):
                iid = str(item.get("id") or "")
                itype = item.get("type")
                if not iid or not isinstance(itype, str):
                    return
                if isinstance(event_thread_id, str) and event_thread_id != thread_id:
                    if itype == "agentMessage" and completed and isinstance(item.get("text"), str) and item["text"]:
                        info = child_threads.setdefault(event_thread_id, {})
                        info["output"] = item["text"][:6144]
                        emit_subagent(event_thread_id)
                    return
                if itype == "agentMessage" and not completed:
                    if seen_parent_msgs and emitted_text_len > 0 and iid not in seen_parent_msgs:
                        emit("\n\n")
                    seen_parent_msgs.add(iid)
                elif itype == "subAgentActivity":
                    ctid = str(item.get("agentThreadId") or iid)
                    apath = str(item.get("agentPath") or "")
                    role = apath.rsplit("/", 1)[-1] or "Subagente"
                    detail = " · ".join(x for x in (item.get("model"), item.get("reasoningEffort")) if isinstance(x, str) and x)
                    info = child_threads.setdefault(ctid, {})
                    info["role"] = info.get("role") or role
                    info["apath"] = apath
                    if detail:
                        info["detail"] = detail
                    ak = str(item.get("kind") or "started").lower()
                    st = "done" if ak == "completed" else ("error" if ak == "interrupted" else info.get("status") or "running")
                    emit_subagent(ctid, status=st)
                elif itype == "collabAgentToolCall":
                    recvs = item.get("receiverThreadIds") if isinstance(item.get("receiverThreadIds"), list) else []
                    states = item.get("agentsStates") if isinstance(item.get("agentsStates"), dict) else {}
                    targets = list(dict.fromkeys([*(str(r) for r in recvs if r), *(str(k) for k in states.keys() if k)]))
                    if not targets:
                        if str(item.get("tool") or "").lower() == "wait" and child_threads:
                            return
                        targets = list(child_threads.keys()) or [iid]
                    prompt_val = item.get("prompt") if isinstance(item.get("prompt"), str) and item["prompt"].strip() else ""
                    detail = " · ".join(x for x in (item.get("model"), item.get("reasoningEffort")) if isinstance(x, str) and x)
                    call_st = _item_status(item.get("status"))
                    for rtid in targets:
                        info = child_threads.setdefault(rtid, {})
                        if detail:
                            info["detail"] = detail
                        if prompt_val:
                            info["prompt"] = prompt_val
                        st_obj = states.get(rtid) if isinstance(states.get(rtid), dict) else {}
                        raw_state = str(st_obj.get("status") or "").lower()
                        msg_out = st_obj.get("message")
                        if isinstance(msg_out, str) and msg_out.strip():
                            info["output"] = msg_out.strip()[:6144]
                        if raw_state in ("completed", "shutdown"):
                            sub_st = "done"
                        elif raw_state in ("errored", "interrupted", "notfound"):
                            sub_st = "error"
                        elif raw_state in ("pendinginit", "running"):
                            sub_st = "running"
                        else:
                            sub_st = call_st if not completed else ("error" if call_st == "error" else info.get("status") or "done")
                        emit_subagent(rtid, status=sub_st)
                elif itype == "commandExecution":
                    kind, title, target = _command_activity_info(item, cwd)
                    st = _item_status(item.get("status")) if completed else "running"
                    out_txt = str(item.get("aggregatedOutput") or "")
                    emit_activity(
                        iid,
                        kind=kind,
                        title=title,
                        target=target,
                        status=st,
                        text="\n".join(out_txt.splitlines()[:150])[:8192] if completed and kind == "read" and out_txt else None,
                    )
                    if completed and kind == "run" and iid not in recorded_cmds:
                        recorded_cmds.add(iid)
                        if workspace_handler is not None and hasattr(workspace_handler, "record_external_command"):
                            exit_code = item.get("exitCode") if isinstance(item.get("exitCode"), int) else (0 if st == "done" else 1)
                            workspace_handler.record_external_command(
                                str(item.get("command") or title),
                                cwd=str(item.get("cwd") or cwd),
                                output=out_txt,
                                exit_code=exit_code,
                                status="done" if exit_code == 0 else "error",
                            )
                    if completed and workspace_handler is not None and hasattr(workspace_handler, "sync_external_changes"):
                        workspace_handler.sync_external_changes()
                elif itype == "fileChange":
                    changes = item.get("changes") if isinstance(item.get("changes"), list) else []
                    first_path = _normalize_path(str(changes[0].get("path") or ""), cwd) if changes and isinstance(changes[0], dict) else ""
                    pkind = _patch_kind(changes[0].get("kind")) if changes and isinstance(changes[0], dict) else "update"
                    akind = "create" if pkind == "add" else ("delete" if pkind == "delete" else "update")
                    emit_activity(
                        iid,
                        kind=akind,
                        title={"create": "Criar arquivo", "delete": "Excluir arquivo"}.get(akind, "Editar arquivo"),
                        target=first_path,
                        status=_item_status(item.get("status")) if completed else "running",
                    )
                    if completed and iid not in recorded_changes:
                        recorded_changes.add(iid)
                        if workspace_handler is not None and hasattr(workspace_handler, "record_external_change"):
                            for ch in changes:
                                if not isinstance(ch, dict) or not isinstance(ch.get("path"), str):
                                    continue
                                rel = _normalize_path(ch["path"], cwd)
                                abs_path = Path(ch["path"]) if Path(ch["path"]).is_absolute() else (Path(cwd) / ch["path"])
                                k = _patch_kind(ch.get("kind"))
                                diff_txt = str(ch.get("diff") or "")
                                before, parsed_after = _parse_unified_diff_sides(diff_txt)
                                after = parsed_after
                                if k != "delete" and abs_path.is_file():
                                    try:
                                        raw_disk = abs_path.read_text(encoding="utf-8", errors="replace")
                                        after = raw_disk
                                    except OSError:
                                        pass
                                if k == "add":
                                    before = None
                                    ext_action = "create"
                                elif k == "delete":
                                    after = ""
                                    ext_action = "delete"
                                else:
                                    ext_action = "update"
                                workspace_handler.record_external_change(rel, before=before, after=after, action=ext_action)
                        if workspace_handler is not None and hasattr(workspace_handler, "sync_external_changes"):
                            workspace_handler.sync_external_changes()
                elif itype == "webSearch":
                    emit_activity(iid, kind="find", title="Pesquisar na web", target=str(item.get("query") or "")[:260], status="done" if completed else "running")
                elif itype in ("mcpToolCall", "dynamicToolCall"):
                    tname = str(item.get("tool") or itype)
                    emit_activity(iid, kind="analyze", title=tname[:120], target=str(item.get("server") or ""), status=_item_status(item.get("status")) if completed else "running")
                elif itype == "imageView":
                    emit_activity(iid, kind="read", title="Inspecionar imagem", target=_normalize_path(str(item.get("path") or ""), cwd), status="done" if completed else "running")

            def on_notify(method: str, params: dict):
                nonlocal has_thinking_chunk, turn_id, emitted_text_len
                ev_tid = params.get("threadId")
                is_child = isinstance(ev_tid, str) and ev_tid != thread_id
                if is_child:
                    if method == "item/agentMessage/delta":
                        delta = params.get("delta")
                        if isinstance(delta, str) and delta:
                            info = child_threads.setdefault(ev_tid, {})
                            cur = info.get("output") or ""
                            if len(cur) < 6144:
                                info["output"] = (cur + delta)[:6144]
                            emit_subagent(ev_tid)
                    elif method == "item/started":
                        if isinstance(params.get("item"), dict):
                            handle_item(params["item"], completed=False, event_thread_id=ev_tid)
                    elif method == "item/completed":
                        if isinstance(params.get("item"), dict):
                            handle_item(params["item"], completed=True, event_thread_id=ev_tid)
                    elif method == "turn/completed":
                        t = params.get("turn") if isinstance(params.get("turn"), dict) else {}
                        cst = str(t.get("status") or "completed").lower()
                        emit_subagent(ev_tid, status="error" if cst in ("failed", "interrupted") else "done")
                    return
                if method == "turn/started":
                    t = params.get("turn")
                    if isinstance(t, dict) and isinstance(t.get("id"), str) and not turn_id:
                        turn_id = t["id"]
                elif method == "item/agentMessage/delta":
                    delta = params.get("delta")
                    if isinstance(delta, str) and delta:
                        emitted_text_len += len(delta)
                        emit(delta)
                elif method in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
                    delta = params.get("delta")
                    if isinstance(delta, str) and delta and callable(think_cb):
                        has_thinking_chunk = True
                        think_cb(delta)
                elif method == "item/reasoning/summaryPartAdded":
                    if has_thinking_chunk and callable(think_cb):
                        think_cb("\n")
                elif method == "turn/plan/updated":
                    raw_plan = params.get("plan")
                    if isinstance(raw_plan,list):
                        entries = [
                            ({"content":row.get("step"),
                              "status":"in_progress" if row.get("status")=="inProgress" else row.get("status")}
                             if isinstance(row,dict) else None)
                            for row in raw_plan[:30]
                        ]
                        ev_turn = params.get("turnId")
                        if ev_turn is not None and ev_turn!=turn_id:
                            return
                        same_turn = ev_tid==thread_id and bool(turn_id) and ev_turn==turn_id
                        if same_turn and callable(workspace_model_plan):
                            workspace_model_plan(entries)
                        elif same_turn and callable(model_plan_cb):
                            model_plan_cb(entries)
                        elif workspace_handler is not None and hasattr(workspace_handler,"record_plan"):
                            workspace_handler.record_plan(entries)  # Legacy, no provenance marker.
                        elif callable(plan_cb):
                            plan_cb(entries)
                elif method == "item/started":
                    if isinstance(params.get("item"), dict):
                        handle_item(params["item"], completed=False, event_thread_id=ev_tid if isinstance(ev_tid, str) else None)
                elif method == "item/completed":
                    if isinstance(params.get("item"), dict):
                        handle_item(params["item"], completed=True, event_thread_id=ev_tid if isinstance(ev_tid, str) else None)
                elif method == "turn/diff/updated":
                    if workspace_handler is not None and hasattr(workspace_handler, "sync_external_changes"):
                        workspace_handler.sync_external_changes()
                elif method == "account/rateLimits/updated":
                    rl_snap = params.get("rateLimits")
                    if isinstance(rl_snap, dict):
                        parsed_rl = _parse_codex_rate_limits({"rateLimits": rl_snap})
                        with self._usage_lock:
                            self._usage_cache = (monotonic(), parsed_rl)
                elif method == "turn/completed":
                    t = params.get("turn") if isinstance(params.get("turn"), dict) else {}
                    tid = t.get("id")
                    if turn_id and isinstance(tid, str) and tid != turn_id:
                        return
                    turn_state["completed"] = True
                    turn_state["status"] = str(t.get("status") or "completed")
                    turn_state["error"] = t.get("error")

            def on_server_request(method: str, params: dict) -> dict:
                if cancel.is_set():
                    return {"decision": "cancel"}
                if method in ("item/commandExecution/requestApproval", "execCommandApproval"):
                    if mode == "full_access":
                        return {"decision": "accept"}
                    if mode == "off" or workspace_handler is None or not hasattr(workspace_handler, "request_external_permission"):
                        return {"decision": "decline"}
                    cmd = str(params.get("command") or "")
                    reason = str(params.get("reason") or cmd or "Executar comando no Codex")
                    preview = {"command": cmd, "cwd": str(params.get("cwd") or cwd)} if cmd else {"detail": reason}
                    try:
                        allow = workspace_handler.request_external_permission("run_command", reason, preview)
                    except InterruptedError:
                        return {"decision": "cancel"}
                    return {"decision": "accept" if allow else "decline"}
                if method in ("item/fileChange/requestApproval", "applyPatchApproval"):
                    if mode in ("full_access", "turbo"):
                        return {"decision": "accept"}
                    if mode == "off" or workspace_handler is None or not hasattr(workspace_handler, "request_external_permission"):
                        return {"decision": "decline"}
                    reason = str(params.get("reason") or "Alterar arquivos via Codex")
                    grant_root = str(params.get("grantRoot") or cwd)
                    try:
                        allow = workspace_handler.request_external_permission("update", reason, {"detail": grant_root})
                    except InterruptedError:
                        return {"decision": "cancel"}
                    return {"decision": "accept" if allow else "decline"}
                if method == "item/permissions/requestApproval":
                    return {"permissions": params.get("permissions") or {}, "scope": "turn"} if mode == "full_access" else {"permissions": {}, "scope": "turn"}
                if method == "item/tool/requestUserInput":
                    return {"answers": {}}
                if method == "mcpServer/elicitation/request":
                    return {"action": "cancel"}
                return {"decision": "decline"}

            try:
                client.pump(
                    lambda: turn_state["completed"],
                    cancel=cancel,
                    timeout=600.0,
                    on_notify=on_notify,
                    on_server_request=on_server_request,
                )
            finally:
                for ctid, info in list(child_threads.items()):
                    if info.get("status") == "running":
                        emit_subagent(ctid, status="done" if turn_state["status"] == "completed" else "error")
                if tracking:
                    try:
                        workspace_handler.sync_external_changes()
                    except Exception:
                        pass

            st = turn_state["status"]
            if st == "interrupted":
                raise InterruptedError("cancelled")
            if st == "failed":
                err = turn_state.get("error")
                err_msg = str(err.get("message") or "") if isinstance(err, dict) else str(err or "")
                if _is_auth_error_message(err_msg):
                    self._config.set_codex_connected(False)
                    raise CodexError("codex_auth_required", err_msg or ERRORS["codex_auth_required"])
                raise CodexError("codex_error", err_msg or ERRORS["codex_error"])
        except CodexError as exc:
            if exc.code == "codex_cancelled" or cancel.is_set():
                if thread_id and turn_id:
                    try:
                        client.request("turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, timeout=5.0)
                    except CodexError:
                        pass
                raise InterruptedError("cancelled") from None
            if exc.code == "codex_auth_required":
                self._config.set_codex_connected(False)
            raise
        finally:
            client.close()
            with self._usage_lock:
                self._usage_cache = None

    def voice_settings(self, cancel=None) -> dict:
        binary = self._binary()
        if not binary:
            raise CodexError("codex_cli_missing")
        if not self._is_connected():
            raise CodexError("codex_auth_required")
        client = self._process_factory(binary, str(Path.home()))
        try:
            self._initialize(client, cancel)
            return client.request("account/voiceSettings/read", {}, cancel=cancel, timeout=15.0)
        finally:
            client.close()

    def realtime_transcribe_wav(
        self,
        wav_bytes: bytes,
        *,
        locale: str = "pt-BR",
        voice: str | None = None,
        output_modality: str = "text",
        prompt: str | None = None,
        cancel=None,
    ) -> dict:
        """Use official Codex `thread/realtime/start` when API key auth is configured."""
        import base64 as _b64
        import wave as _wave
        import io as _io

        binary = self._binary()
        if not binary:
            raise CodexError("codex_cli_missing")
        if not self._is_connected():
            raise CodexError("codex_auth_required")
        with _wave.open(_io.BytesIO(wav_bytes), "rb") as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            pcm = w.readframes(w.getnframes())
        client = self._process_factory(binary, str(Path.home()))
        try:
            self._initialize(client, cancel)
            chosen_voice = voice
            if not chosen_voice:
                try:
                    vs = client.request("account/voiceSettings/read", {}, cancel=cancel, timeout=10.0)
                    chosen_voice = vs.get("selected") or "rio"
                except CodexError:
                    chosen_voice = "rio"
            started = client.request("thread/start", {"ephemeral": True}, cancel=cancel, timeout=20.0)
            tid = (started.get("thread") or {}).get("id")
            if not isinstance(tid, str) or not tid:
                raise CodexError("codex_error")
            want_audio = output_modality == "audio"
            state = {
                "started": False,
                "error": None,
                "user_text": "",
                "reply_text": "",
                "audio_pcm": bytearray(),
                "audio_sr": 24000,
                "audio_ch": 1,
                "done": False,
            }

            def on_rt(method: str, params: dict):
                if method == "thread/realtime/started":
                    state["started"] = True
                elif method == "thread/realtime/error":
                    state["error"] = str(params.get("message") or "realtime_error")
                    state["done"] = True
                elif method == "thread/realtime/transcript/done":
                    role = params.get("role")
                    txt = params.get("text")
                    if role == "user" and isinstance(txt, str):
                        state["user_text"] = txt.strip()
                        if not want_audio:
                            state["done"] = True
                    elif role == "assistant" and isinstance(txt, str):
                        state["reply_text"] = (state["reply_text"] + " " + txt.strip()).strip()
                elif method == "thread/realtime/outputAudio/delta":
                    chunk = params.get("audio") if isinstance(params, dict) else None
                    if isinstance(chunk, dict) and isinstance(chunk.get("data"), str):
                        try:
                            state["audio_pcm"].extend(_b64.b64decode(chunk["data"]))
                            if isinstance(chunk.get("sampleRate"), int) and chunk["sampleRate"] > 0:
                                state["audio_sr"] = chunk["sampleRate"]
                            if isinstance(chunk.get("numChannels"), int) and chunk["numChannels"] > 0:
                                state["audio_ch"] = chunk["numChannels"]
                        except (ValueError, TypeError):
                            pass
                elif method == "thread/realtime/closed":
                    state["done"] = True

            client.request(
                "thread/realtime/start",
                {
                    "threadId": tid,
                    "voice": chosen_voice,
                    "transport": {"type": "websocket"},
                    "outputModality": "audio" if want_audio else "text",
                    "prompt": prompt or f"Transcreva em {locale} o áudio recebido.",
                },
                cancel=cancel,
                timeout=15.0,
            )
            client.pump(lambda: state["started"] or state["error"] is not None, cancel=cancel, timeout=8.0, on_notify=on_rt)
            if state["error"]:
                raise CodexError("codex_error", state["error"])
            samples = len(pcm) // (2 * max(1, ch))
            client.request(
                "thread/realtime/appendAudio",
                {
                    "threadId": tid,
                    "audio": {
                        "data": _b64.b64encode(pcm).decode("ascii"),
                        "sampleRate": sr,
                        "numChannels": ch,
                        "samplesPerChannel": samples,
                    },
                },
                cancel=cancel,
                timeout=15.0,
            )
            client.pump(
                lambda: state["done"] or (want_audio and bool(state["user_text"]) and bool(state["reply_text"])),
                cancel=cancel,
                timeout=15.0,
                on_notify=on_rt,
            )
            try:
                client.request("thread/realtime/stop", {"threadId": tid}, timeout=5.0)
            except CodexError:
                pass
            if state["error"] and not state["user_text"]:
                raise CodexError("codex_error", state["error"])
            out = {"text": state["user_text"]}
            if state["reply_text"]:
                out["replyText"] = state["reply_text"]
            if state["audio_pcm"]:
                wb = _io.BytesIO()
                with _wave.open(wb, "wb") as ww:
                    ww.setnchannels(state["audio_ch"])
                    ww.setsampwidth(2)
                    ww.setframerate(state["audio_sr"])
                    ww.writeframes(bytes(state["audio_pcm"]))
                out["replyAudioBase64"] = _b64.b64encode(wb.getvalue()).decode("ascii")
            return out
        finally:
            client.close()

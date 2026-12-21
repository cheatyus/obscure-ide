"""Official Antigravity Agent Client Protocol (ACP) connector (`agy acp`)."""
from __future__ import annotations

import base64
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

ID = "antigravity"
INSTALL_URL = "https://antigravity.google/cli/install.ps1"
_USAGE_TTL = 45.0

ERRORS = {
    "antigravity_cli_missing": "Instale o Antigravity CLI (agy) em Configurações para conectar sua conta Antigravity.",
    "antigravity_auth_required": "Entre com sua conta Antigravity em Configurações → Chat → Conexões.",
    "antigravity_cancelled": "Operação no Antigravity interrompida.",
    "antigravity_timeout": "O servidor Antigravity ACP demorou para responder.",
    "antigravity_error": "Não foi possível concluir a solicitação pelo Antigravity ACP.",
}

_EFFORT_FROM_ACP = {
    "none": "none",
    "minimal": "minimal",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "extra": "xhigh",
    "xhigh": "xhigh",
    "max": "max",
}
_FAST_VOICE_MODELS = ("gemini-4-hydrogen", "gemini-helium", "gemini-4-carbon")
_LOWEST_VOICE_THOUGHTS = ("none", "minimal", "low")
_MAX_VOICE_TURNS_PER_SESSION = 4


def _pick_voice_model(config_options) -> tuple[str | None, str | None]:
    opt = _find_config_option(config_options, category="model", fallback_ids=("model",))
    if not opt or not isinstance(opt.get("id"), str):
        return None, None
    values = [row["value"] for row in _flatten_select_options(opt.get("options"))]
    for preferred in _FAST_VOICE_MODELS:
        for val in values:
            if val == preferred or preferred in val.lower():
                return opt["id"], val
    for val in values:
        low = val.lower()
        if "hydrogen" in low or "flash" in low or "helium" in low or "lite" in low:
            return opt["id"], val
    return None, None


def _pick_lowest_thought(config_options) -> tuple[str | None, str | None]:
    opt = _find_config_option(config_options, category="thought_level", fallback_ids=("thought_level", "reasoning_effort", "effort"))
    if not opt or not isinstance(opt.get("id"), str):
        return None, None
    rows = _flatten_select_options(opt.get("options"))
    for target in _LOWEST_VOICE_THOUGHTS:
        for row in rows:
            raw = row["value"]
            mapped = _EFFORT_FROM_ACP.get(raw.strip().lower())
            if raw.strip().lower() == target or mapped == target:
                return opt["id"], raw
    return None, None


def _parse_voice_turn_json(raw_text: str) -> dict:
    cleaned = str(raw_text or "").strip()
    if not cleaned:
        return {"heard": "", "speak": "", "intent": "silence", "taskPrompt": ""}
    fenced = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I | re.S).strip()
    parsed = None
    try:
        obj = json.loads(fenced)
        if isinstance(obj, dict):
            parsed = obj
    except ValueError:
        m = re.search(r"\{[\s\S]*\}", fenced)
        if m:
            try:
                obj = json.loads(m.group(0))
                if isinstance(obj, dict):
                    parsed = obj
            except ValueError:
                pass
    if parsed is None:
        if "[SILENCIO]" in cleaned.upper():
            return {"heard": "", "speak": "", "intent": "silence", "taskPrompt": ""}
        return {"heard": cleaned, "speak": "", "intent": "task", "taskPrompt": cleaned}
    heard = str(parsed.get("heard") or "").strip()
    speak = str(parsed.get("speak") or "").strip()
    intent = str(parsed.get("intent") or "").strip().lower()
    task_prompt = str(parsed.get("taskPrompt") or "").strip()
    if "[SILENCIO]" in heard.upper() or intent == "silence" or (not heard and not speak):
        return {"heard": "", "speak": "", "intent": "silence", "taskPrompt": ""}
    if intent not in ("reply", "task", "cancel"):
        intent = "task" if task_prompt else "reply"
    if intent == "task" and not task_prompt:
        task_prompt = heard
    return {"heard": heard, "speak": speak, "intent": intent, "taskPrompt": task_prompt}


class AntigravityError(ValueError):
    def __init__(self, code: str, message: str | None = None):
        self.code = code
        super().__init__(message or ERRORS.get(code, ERRORS["antigravity_error"]))


def find_agy_executable() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    candidates: list[Path] = []
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "agy" / "bin" / "agy.exe")
        candidates.append(Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe")
    candidates.append(Path.home() / ".local" / "bin" / ("agy.exe" if os.name == "nt" else "agy"))
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _flatten_select_options(options) -> list[dict]:
    flat: list[dict] = []
    if not isinstance(options, list):
        return flat
    for item in options:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("options"), list):
            flat.extend(_flatten_select_options(item["options"]))
        elif isinstance(item.get("value"), str):
            flat.append(item)
    return flat


def _find_config_option(config_options, *, category: str, fallback_ids: tuple[str, ...]) -> dict | None:
    if not isinstance(config_options, list):
        return None
    for opt in config_options:
        if isinstance(opt, dict) and opt.get("category") == category:
            return opt
    for opt in config_options:
        if isinstance(opt, dict) and opt.get("id") in fallback_ids:
            return opt
    return None


def _clamp_antigravity_effort(
    reasoning_effort: str | None,
    acp_map: dict[str, str],
    default_level: str | None,
) -> str | None:
    if not reasoning_effort or not acp_map:
        return None
    if reasoning_effort in acp_map:
        return acp_map[reasoning_effort]
    rank = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
    if reasoning_effort in rank:
        idx = rank.index(reasoning_effort)
        for cand in reversed(rank[:idx]):
            if cand in acp_map:
                return acp_map[cand]
        for cand in rank[idx + 1:]:
            if cand in acp_map:
                return acp_map[cand]
    if default_level and default_level in acp_map:
        return acp_map[default_level]
    return next(iter(acp_map.values()), None)


def _extract_thought_levels(config_options) -> tuple[list[str], str | None, dict[str, str]]:
    opt = _find_config_option(config_options, category="thought_level", fallback_ids=("thought_level", "reasoning_effort", "effort"))
    if not opt:
        return [], None, {}
    efforts: list[str] = []
    acp_map: dict[str, str] = {}
    for row in _flatten_select_options(opt.get("options")):
        raw_val = row["value"]
        mapped = _EFFORT_FROM_ACP.get(raw_val.strip().lower())
        if mapped and mapped not in acp_map:
            efforts.append(mapped)
            acp_map[mapped] = raw_val
    cur = opt.get("currentValue")
    default_effort = _EFFORT_FROM_ACP.get(cur.strip().lower()) if isinstance(cur, str) else None
    if default_effort not in efforts:
        default_effort = None
    return efforts, default_effort, acp_map


def _parse_models_from_session(result: dict) -> list[dict]:
    config_options = result.get("configOptions")
    efforts, default_effort, _ = _extract_thought_levels(config_options)
    model_opt = _find_config_option(config_options, category="model", fallback_ids=("model",))
    items: list[dict] = []
    if model_opt:
        for row in _flatten_select_options(model_opt.get("options")):
            mid = row["value"].strip()
            if not mid:
                continue
            label = row.get("name")
            item: dict = {
                "id": mid,
                "label": label.strip() if isinstance(label, str) and label.strip() else mid,
                "supportsWorkspaceTools": True,
            }
            if efforts:
                item["reasoningEfforts"] = list(efforts)
            if default_effort:
                item["defaultReasoningEffort"] = default_effort
            items.append(item)
        if items:
            return items
    legacy_models = result.get("models")
    if isinstance(legacy_models, dict):
        available = legacy_models.get("availableModels")
        if isinstance(available, list):
            for row in available:
                if not isinstance(row, dict) or not isinstance(row.get("modelId"), str):
                    continue
                mid = row["modelId"].strip()
                if not mid:
                    continue
                label = row.get("name")
                item = {
                    "id": mid,
                    "label": label.strip() if isinstance(label, str) and label.strip() else mid,
                    "supportsWorkspaceTools": True,
                }
                if efforts:
                    item["reasoningEfforts"] = list(efforts)
                if default_effort:
                    item["defaultReasoningEffort"] = default_effort
                items.append(item)
    return items


class _AcpProcess:
    def __init__(self, binary: str, cwd: str, *, skip_permissions: bool = False):
        args = [binary, "acp"]
        if skip_permissions:
            args.append("--dangerously-skip-permissions")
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
        self._reader = threading.Thread(target=self._read_loop, name="obscure-acp-read", daemon=True)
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
                raise AntigravityError("antigravity_error")
            try:
                self.proc.stdin.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                raise AntigravityError("antigravity_error") from None

    def notify(self, method: str, params: dict | None = None):
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)

    def reply(self, req_id, result: dict):
        self.send({"jsonrpc": "2.0", "id": req_id, "result": result})

    def request(self, method: str, params: dict | None = None, *, cancel=None, timeout: float = 45.0,
                on_update=None, on_permission=None) -> dict:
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
                raise AntigravityError("antigravity_cancelled")
            now = monotonic()
            remaining = min(deadline, hard_deadline) - now
            if remaining <= 0:
                raise AntigravityError("antigravity_timeout")
            try:
                msg = self._queue.get(timeout=min(0.2, remaining))
            except Empty:
                continue
            if msg is None:
                raise AntigravityError("antigravity_error")
            if "id" in msg and "method" not in msg and msg["id"] == req_id:
                if "error" in msg and isinstance(msg["error"], dict):
                    err = msg["error"]
                    code = err.get("code")
                    err_msg = str(err.get("message") or "")
                    low_msg = err_msg.lower()
                    if code == -32000 and (
                        not low_msg
                        or any(tok in low_msg for tok in ("auth", "login", "sign", "credential", "token", "unauthoriz"))
                    ):
                        raise AntigravityError("antigravity_auth_required")
                    raise AntigravityError("antigravity_error", err_msg or ERRORS["antigravity_error"])
                result = msg.get("result")
                return result if isinstance(result, dict) else {}
            if msg.get("method") == "session/update":
                if timeout >= 60.0:
                    deadline = min(hard_deadline, monotonic() + timeout)
                if on_update is not None:
                    on_update(msg.get("params") or {})
            elif "id" in msg and msg.get("method") == "session/request_permission":
                if timeout >= 60.0:
                    deadline = min(hard_deadline, monotonic() + timeout)
                if on_permission is not None:
                    outcome = on_permission(msg.get("params") or {})
                else:
                    outcome = {"outcome": {"outcome": "cancelled"}}
                self.reply(msg["id"], outcome)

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


_ACP_SUBAGENT_WORDS = ("subagent", "sub-agent", "invoke_subagent", "spawn_agent", "delegate", "run_agent")


def _acp_activity_kind(acp_kind: str, title: str = "", name: str = "") -> str:
    low = (acp_kind or "").lower()
    if low in ("agent", "subagent", "sub_agent", "delegate", "task"):
        return "subagent"
    tlow = f"{title or ''} {name or ''}".lower()
    if any(w in tlow for w in _ACP_SUBAGENT_WORDS):
        return "subagent"
    mapping = {
        "read": "read",
        "search": "find",
        "edit": "update",
        "delete": "delete",
        "move": "update",
        "execute": "run",
        "think": "thought",
        "fetch": "analyze",
    }
    if low in mapping:
        return mapping[low]
    if any(w in tlow for w in ("create", "criar", "write", "escrever")):
        return "create"
    if any(w in tlow for w in ("read", "ler", "view", "open", "inspect")):
        return "read"
    if any(w in tlow for w in ("find", "search", "grep", "list", "procurar", "buscar")):
        return "find"
    if any(w in tlow for w in ("run", "exec", "test", "build", "cmd", "powershell")):
        return "run"
    return "analyze"


def _acp_status(status: str | None) -> str:
    low = (status or "").lower()
    if low == "completed":
        return "done"
    if low in ("failed", "cancelled", "rejected"):
        return "error"
    if low in ("pending", "in_progress", "running"):
        return "running"
    return "running"


def _extract_update_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        inner = content.get("content")
        if isinstance(inner, str):
            return inner
        if isinstance(inner, dict) and isinstance(inner.get("text"), str):
            return inner["text"]
    if isinstance(content, list):
        parts = [_extract_update_text(item) for item in content]
        return "".join(p for p in parts if p)
    return ""


def _acp_read_bounds(tool: dict, out_text: str) -> tuple[int | None, int | None]:
    raw_in = tool.get("rawInput")
    start: int | None = None
    end: int | None = None
    if isinstance(raw_in, dict):
        for key in ("start_line", "StartLine", "startLine", "offset", "line"):
            val = raw_in.get(key)
            if isinstance(val, int) and val >= 1:
                start = val
                break
        for key in ("end_line", "EndLine", "endLine"):
            val = raw_in.get(key)
            if isinstance(val, int) and val >= 1:
                end = val
                break
        if end is None and start is not None:
            for key in ("limit", "num_lines", "line_count"):
                val = raw_in.get(key)
                if isinstance(val, int) and val >= 1:
                    end = start + val - 1
                    break
    if start is None:
        locs = tool.get("locations")
        if isinstance(locs, list):
            for loc in locs:
                if isinstance(loc, dict) and isinstance(loc.get("line"), int) and loc["line"] >= 1:
                    start = loc["line"]
                    break
    if out_text:
        nlines = len(out_text.splitlines())
        if start is None:
            start = 1
        if end is None and nlines > 0:
            end = start + nlines - 1
    return start, end


def _normalize_acp_path(raw: str, cwd: str = "") -> str:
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


def _acp_target(tool: dict, cwd: str = "") -> str:
    raw_in = tool.get("rawInput")
    if isinstance(raw_in, dict):
        cmd = raw_in.get("command")
        if isinstance(cmd, str) and cmd.strip():
            return cmd.strip()[:260]
        for key in ("path", "directory", "folder", "dir_path", "DirectoryPath",
                    "AbsolutePath", "SearchPath", "file", "file_path", "target", "pattern", "query"):
            val = raw_in.get(key)
            if isinstance(val, str) and val.strip():
                if key in ("pattern", "query"):
                    return val.strip()[:260]
                return _normalize_acp_path(val, cwd)
    locs = tool.get("locations")
    if isinstance(locs, list):
        for loc in locs:
            if isinstance(loc, dict) and isinstance(loc.get("path"), str) and loc["path"].strip():
                return _normalize_acp_path(loc["path"], cwd)
    return str(tool.get("title") or "")[:260]


def _format_history_prompt(history: list[dict]) -> str:
    if len(history) == 1:
        return history[0]["text"]
    lines = ["Contexto recente da conversa:"]
    for row in history[:-1]:
        speaker = "Usuário" if row["role"] == "user" else "Assistente"
        lines.append(f"{speaker}: {row['text']}")
    lines.append(f"\nSolicitação atual:\n{history[-1]['text']}")
    return "\n\n".join(lines)


def _parse_antigravity_usage(raw_output: str) -> dict:
    payload = json.loads(raw_output)
    data = payload.get("command", {}).get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
    raw_groups = data.get("groups")
    if not isinstance(raw_groups, list):
        raw_groups = []
    parsed_groups: list[dict] = []
    flat_windows: list[dict] = []
    for grp in raw_groups:
        if not isinstance(grp, dict):
            continue
        g_name = str(grp.get("name") or "").strip()
        g_desc = str(grp.get("description") or "").strip()
        models_hint: list[str] = []
        if ":" in g_desc:
            tail = g_desc.split(":", 1)[1]
            models_hint = [m.strip() for m in tail.split(",") if m.strip()]
        buckets_out: list[dict] = []
        for bkt in grp.get("buckets") or []:
            if not isinstance(bkt, dict):
                continue
            win_raw = str(bkt.get("window") or "").strip().lower()
            bid = str(bkt.get("id") or "").strip()
            bname = str(bkt.get("name") or "").strip()
            if not win_raw:
                low_id = f"{bid} {bname}".lower()
                if "5h" in low_id or "five hour" in low_id or "5-hour" in low_id:
                    win_raw = "5h"
                elif "week" in low_id or "seman" in low_id:
                    win_raw = "weekly"
                else:
                    continue
            frac = bkt.get("remaining_fraction")
            if not isinstance(frac, (int, float)):
                continue
            clamped = max(0.0, min(1.0, float(frac)))
            rem_pct = round(clamped * 100.0, 1)
            used_pct = round(100.0 - rem_pct, 1)
            entry = {
                "id": bid or f"{g_name}:{win_raw}",
                "window": win_raw,
                "group": g_name,
                "label": "5 horas" if win_raw == "5h" else ("Semanal" if win_raw == "weekly" else (bname or win_raw)),
                "usedPercent": used_pct,
                "remainingPercent": rem_pct,
                "resetAt": bkt.get("reset_time") if isinstance(bkt.get("reset_time"), str) else None,
                "description": str(bkt.get("description") or "").strip(),
            }
            buckets_out.append(entry)
            flat_windows.append(entry)
        if g_name or buckets_out:
            parsed_groups.append({
                "name": g_name or "Antigravity",
                "description": g_desc,
                "models": models_hint,
                "buckets": buckets_out,
            })
    return {
        "supported": True,
        "provider": ID,
        "planType": data.get("plan_type") if isinstance(data.get("plan_type"), str) else None,
        "groups": parsed_groups,
        "windows": flat_windows,
        "updatedAt": int(_time.time()),
        "note": str(data.get("description") or "").strip(),
    }


def _run_agy_usage_cli(binary: str) -> tuple[int, str, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [binary, "usage", "--json"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=flags,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


class AntigravityAdapter:
    """Official Antigravity ACP adapter using the local `agy` CLI."""

    def __init__(self, config, *, which=find_agy_executable, process_factory=_AcpProcess, usage_runner=_run_agy_usage_cli):
        self._config = config
        self._which = which
        self._process_factory = process_factory
        self._usage_runner = usage_runner
        self._lock = threading.Lock()
        self._usage_lock = threading.Lock()
        self._voice_lock = threading.Lock()
        self._voice_client: _AcpProcess | None = None
        self._voice_session_id: str | None = None
        self._voice_turns = 0
        self._pending_cancel: threading.Event | None = None
        self._cached_models: list[dict] = []
        self._usage_cache: tuple[float, dict] | None = None

    def _binary(self) -> str | None:
        return self._which()

    def _is_connected(self) -> bool:
        try:
            return self._config.read().get("antigravity", {}).get("connected") is True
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
        # Never spawn subprocesses or browser flows during cold startup probe.
        state = self.status()
        if not state["installed"]:
            return {"available": False, "detail": ERRORS["antigravity_cli_missing"]}
        if not state["connected"]:
            return {"available": False, "detail": ERRORS["antigravity_auth_required"]}
        return {"available": True, "detail": "Conectado ao Antigravity via ACP oficial (agy acp)."}

    def _initialize(self, client: _AcpProcess, cancel=None) -> dict:
        return client.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "obscure-ide", "title": "Obscure IDE", "version": "0.6.9"},
            },
            cancel=cancel,
            timeout=25.0,
        )

    def _cwd(self, workspace_handler=None) -> str:
        cwd = getattr(workspace_handler, "cwd", None) if workspace_handler is not None else None
        if isinstance(cwd, str) and Path(cwd).is_dir():
            return cwd
        return str(Path.home())

    def connect(self) -> dict:
        binary = self._binary()
        if not binary:
            raise AntigravityError("antigravity_cli_missing")
        with self._lock:
            if self._pending_cancel is not None:
                raise AntigravityError("antigravity_error", "Já existe uma conexão Antigravity em andamento.")
            cancel = self._pending_cancel = threading.Event()
        client = self._process_factory(binary, str(Path.home()))
        try:
            init = self._initialize(client, cancel)
            try:
                session = client.request("session/new", {"cwd": str(Path.home()), "mcpServers": []}, cancel=cancel, timeout=30.0)
            except AntigravityError as exc:
                if exc.code != "antigravity_auth_required":
                    raise
                methods = init.get("authMethods") or []
                method_id = next(
                    (m.get("id") for m in methods if isinstance(m, dict) and m.get("id") == "oauth-personal"),
                    next((m.get("id") for m in methods if isinstance(m, dict) and m.get("type", "agent") == "agent" and isinstance(m.get("id"), str)), None),
                )
                if not method_id:
                    raise
                client.request("authenticate", {"methodId": method_id}, cancel=cancel, timeout=180.0)
                session = client.request("session/new", {"cwd": str(Path.home()), "mcpServers": []}, cancel=cancel, timeout=30.0)
            parsed = _parse_models_from_session(session)
            with self._lock:
                self._cached_models = parsed
            with self._usage_lock:
                self._usage_cache = None
            self._config.set_antigravity_connected(True)
            return self.status()
        finally:
            client.close()
            with self._lock:
                if self._pending_cancel is cancel:
                    self._pending_cancel = None
            with self._usage_lock:
                self._usage_cache = None

    def close(self):
        self.cancel_connect()
        self._close_voice_session()

    def _close_voice_session(self):
        with self._voice_lock:
            client = self._voice_client
            self._voice_client = None
            self._voice_session_id = None
            self._voice_turns = 0
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _ensure_voice_session(self, cancel=None) -> tuple[_AcpProcess, str]:
        binary = self._binary()
        if not binary:
            raise AntigravityError("antigravity_cli_missing")
        if not self._is_connected():
            raise AntigravityError("antigravity_auth_required")
        client = self._voice_client
        if client is not None:
            proc = getattr(client, "_proc", None)
            if proc is not None and proc.poll() is not None:
                try:
                    client.close()
                except Exception:
                    pass
                client = None
                self._voice_client = None
                self._voice_session_id = None
                self._voice_turns = 0
        if client is None:
            client = self._process_factory(binary, str(Path.home()))
            try:
                self._initialize(client, cancel)
            except Exception:
                client.close()
                raise
            self._voice_client = client
            self._voice_session_id = None
            self._voice_turns = 0

        if not self._voice_session_id or self._voice_turns >= _MAX_VOICE_TURNS_PER_SESSION:
            session = client.request("session/new", {"cwd": str(Path.home()), "mcpServers": []}, cancel=cancel, timeout=30.0)
            sid = session.get("sessionId") if isinstance(session, dict) else None
            if not isinstance(sid, str) or not sid:
                raise AntigravityError("antigravity_error")
            cfg_opts = session.get("configOptions") if isinstance(session, dict) else None
            m_id, m_val = _pick_voice_model(cfg_opts)
            if m_id and m_val:
                try:
                    updated = client.request(
                        "session/set_config_option",
                        {"sessionId": sid, "configId": m_id, "value": m_val},
                        cancel=cancel,
                        timeout=10.0,
                    )
                    if isinstance(updated, dict) and isinstance(updated.get("configOptions"), list):
                        cfg_opts = updated["configOptions"]
                except AntigravityError:
                    pass
            t_id, t_val = _pick_lowest_thought(cfg_opts)
            if t_id and t_val:
                try:
                    client.request(
                        "session/set_config_option",
                        {"sessionId": sid, "configId": t_id, "value": t_val},
                        cancel=cancel,
                        timeout=10.0,
                    )
                except AntigravityError:
                    pass
            self._voice_session_id = sid
            self._voice_turns = 0
        return client, self._voice_session_id

    def _voice_prompt(self, prompt_blocks: list[dict], *, cancel=None, timeout: float = 45.0) -> str:
        with self._voice_lock:
            for attempt in range(2):
                client: _AcpProcess | None = None
                sid: str | None = None
                try:
                    client, sid = self._ensure_voice_session(cancel=cancel)
                    chunks: list[str] = []

                    def on_update(params: dict):
                        update = params.get("update")
                        if isinstance(update, dict) and update.get("sessionUpdate") == "agent_message_chunk":
                            content = update.get("content")
                            if isinstance(content, dict) and content.get("type") == "text" and isinstance(content.get("text"), str):
                                chunks.append(content["text"])

                    client.request(
                        "session/prompt",
                        {"sessionId": sid, "prompt": prompt_blocks},
                        cancel=cancel,
                        timeout=timeout,
                        on_update=on_update,
                    )
                    self._voice_turns += 1
                    return "".join(chunks).strip()
                except AntigravityError as exc:
                    if exc.code == "antigravity_cancelled" and sid and client is not None:
                        try:
                            client.notify("session/cancel", {"sessionId": sid})
                        except AntigravityError:
                            pass
                        raise InterruptedError("cancelled") from None
                    if exc.code == "antigravity_auth_required":
                        self._config.set_antigravity_connected(False)
                    old = self._voice_client
                    self._voice_client = None
                    self._voice_session_id = None
                    self._voice_turns = 0
                    if old is not None:
                        try:
                            old.close()
                        except Exception:
                            pass
                    if attempt == 0 and exc.code not in ("antigravity_cli_missing", "antigravity_auth_required", "antigravity_cancelled"):
                        continue
                    raise
        return ""

    def warm_voice(self) -> bool:
        try:
            with self._voice_lock:
                self._ensure_voice_session()
            return True
        except AntigravityError:
            return False

    def transcribe_audio(self, wav_bytes: bytes, *, locale: str = "pt-BR", cancel=None) -> str:
        """Transcribe recorded WAV audio directly via fast warm Antigravity ACP multimodal prompt."""
        if not wav_bytes:
            return ""
        lang_hint = "português do Brasil" if str(locale).lower().startswith("pt") else (
            "inglês" if str(locale).lower().startswith("en") else str(locale or "mesmo idioma falado")
        )
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        text = self._voice_prompt(
            [
                {
                    "type": "text",
                    "text": (
                        f"Transcreva fielmente em {lang_hint} apenas o que foi falado neste áudio, "
                        "preservando termos técnicos, comandos e nomes de arquivos. "
                        "Responda apenas com o texto transcrito, sem aspas nem explicações. "
                        "Se houver apenas silêncio ou ruído sem fala, responda exatamente: [SILENCIO]"
                    ),
                },
                {"type": "audio", "mimeType": "audio/wav", "data": b64},
            ],
            cancel=cancel,
            timeout=45.0,
        )
        if not text or "[SILENCIO]" in text.upper():
            return ""
        return text

    def voice_turn(self, wav_bytes: bytes, *, locale: str = "pt-BR", context: dict | None = None, cancel=None) -> dict:
        """Run a low-latency Antigravity Talker voice turn directly from captured WAV audio."""
        if not wav_bytes:
            return {"heard": "", "speak": "", "intent": "silence", "taskPrompt": ""}
        lang_hint = "português do Brasil" if str(locale).lower().startswith("pt") else (
            "inglês" if str(locale).lower().startswith("en") else str(locale or "português do Brasil")
        )
        ctx = context if isinstance(context, dict) else {}
        ctx_compact = {
            "activeProvider": str(ctx.get("activeProvider") or "")[:60],
            "activeModel": str(ctx.get("activeModel") or "")[:80],
            "agentRunning": bool(ctx.get("agentRunning")),
            "accessMode": str(ctx.get("accessMode") or "off")[:32],
            "recent": (ctx.get("recent") or [])[-4:],
        }
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        instruction = (
            f"Você é o Talker de voz em tempo real do Obscure IDE, falando em {lang_hint} de forma natural, humana e direta.\n"
            "NÃO use ferramentas nem modifique arquivos; você apenas conversa, entende o pedido e decide se deve despachar ao agente principal.\n"
            f"Contexto atual da sessão JSON: {json.dumps(ctx_compact, ensure_ascii=False)}\n"
            "Ouça o áudio em anexo e responda EXCLUSIVAMENTE um JSON válido com estas 4 chaves:\n"
            '- "heard": transcrição exata e fiel do que o usuário falou.\n'
            '- "speak": resposta falada curta e natural (1 a 3 frases curtas, sem markdown/asteriscos/crases). '
            'Se intent="task", apenas confirme em futuro/presente imediato o que você vai mandar o agente fazer (nunca diga que já concluiu!).\n'
            '- "intent":\n'
            '  * "silence" se houver só ruído/silêncio/tosse sem fala inteligível\n'
            '  * "cancel" se o usuário mandar parar, cancelar, esperar ou abortar a execução atual\n'
            '  * "reply" para conversa casual, cumprimentos, confirmações, dúvidas rápidas ou pergunta sobre o status atual que você mesmo já responde no "speak"\n'
            '  * "task" sempre que o usuário pedir para criar/ler/editar/analisar código ou arquivos, rodar comandos ou executar alguma tarefa no projeto/PC\n'
            '- "taskPrompt": quando intent="task", escreva o pedido completo e claro para o agente executar; caso contrário "".'
        )
        raw = self._voice_prompt(
            [
                {"type": "text", "text": instruction},
                {"type": "audio", "mimeType": "audio/wav", "data": b64},
            ],
            cancel=cancel,
            timeout=45.0,
        )
        return _parse_voice_turn_json(raw)

    def summarize_for_speech(self, text: str, *, locale: str = "pt-BR", cancel=None) -> str:
        """Condense long completed agent responses into crisp conversational speech."""
        body = str(text or "").strip()
        if not body:
            return ""
        lang_hint = "português do Brasil" if str(locale).lower().startswith("pt") else str(locale or "português")
        out = self._voice_prompt(
            [
                {
                    "type": "text",
                    "text": (
                        f"Resuma a resposta técnica abaixo em 1 a 3 frases curtas e naturais em {lang_hint} para leitura em voz alta. "
                        "Use apenas fatos presentes no texto, sem inventar nada, sem markdown, sem aspas e sem listar código:\n\n"
                        + body[:4000]
                    ),
                }
            ],
            cancel=cancel,
            timeout=25.0,
        )
        return out.strip()

    def cancel_connect(self) -> bool:
        with self._lock:
            if self._pending_cancel is None:
                return False
            self._pending_cancel.set()
            return True

    def disconnect(self) -> dict:
        self._close_voice_session()
        binary = self._binary()
        if binary:
            client = self._process_factory(binary, str(Path.home()))
            try:
                init = self._initialize(client)
                logout_cap = (init.get("agentCapabilities") or {}).get("auth", {}).get("logout")
                if logout_cap is not None:
                    client.request("logout", {}, timeout=10.0)
            except AntigravityError:
                pass
            finally:
                client.close()
        with self._lock:
            self._cached_models = []
        with self._usage_lock:
            self._usage_cache = None
        self._config.set_antigravity_connected(False)
        return self.status()

    def install_cli(self) -> dict:
        if os.name != "nt":
            raise AntigravityError("antigravity_error", "Instalador automático disponível apenas no Windows.")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", f"irm {INSTALL_URL} | iex"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=flags,
        )
        if proc.returncode != 0 or not self._binary():
            raise AntigravityError("antigravity_cli_missing", "Não foi possível instalar o Antigravity CLI (agy).")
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
            try:
                rc, stdout, stderr = self._usage_runner(binary)
            except (OSError, subprocess.SubprocessError):
                if self._usage_cache is not None:
                    return self._usage_cache[1]
                return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
            if rc != 0:
                low = (stderr + "\n" + stdout).lower()
                if any(tok in low for tok in ("auth", "login", "sign", "credential", "unauthoriz")):
                    self._usage_cache = None
                    return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "auth_required"}
                if self._usage_cache is not None:
                    return self._usage_cache[1]
                return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
            try:
                parsed = _parse_antigravity_usage(stdout)
            except (ValueError, TypeError, json.JSONDecodeError):
                if self._usage_cache is not None:
                    return self._usage_cache[1]
                return {"supported": False, "provider": ID, "planType": None, "groups": [], "windows": [], "reason": "unavailable"}
            self._usage_cache = (monotonic(), parsed)
            return parsed

    def models(self, cancel) -> list[dict]:
        binary = self._binary()
        if not binary:
            raise AntigravityError("antigravity_cli_missing")
        if not self._is_connected():
            raise AntigravityError("antigravity_auth_required")
        client = self._process_factory(binary, str(Path.home()))
        try:
            self._initialize(client, cancel)
            session = client.request("session/new", {"cwd": str(Path.home()), "mcpServers": []}, cancel=cancel, timeout=30.0)
            config_options = session.get("configOptions")
            sid = session.get("sessionId")
            models = _parse_models_from_session(session)
            # Query exact per-model thought_level options when ACP exposes model configOption.
            model_opt = _find_config_option(config_options, category="model", fallback_ids=("model",))
            if model_opt and isinstance(sid, str) and len(models) <= 16:
                refined = []
                for item in models:
                    if cancel.is_set():
                        raise AntigravityError("antigravity_cancelled")
                    try:
                        updated = client.request(
                            "session/set_config_option",
                            {"sessionId": sid, "configId": model_opt["id"], "value": item["id"]},
                            cancel=cancel,
                            timeout=10.0,
                        )
                        efforts, default_effort, _ = _extract_thought_levels(updated.get("configOptions"))
                        row = dict(item)
                        if efforts:
                            row["reasoningEfforts"] = efforts
                            if default_effort:
                                row["defaultReasoningEffort"] = default_effort
                            else:
                                row.pop("defaultReasoningEffort", None)
                        refined.append(row)
                    except AntigravityError:
                        refined.append(item)
                models = refined
            with self._lock:
                self._cached_models = models
            return models
        except AntigravityError as exc:
            if exc.code == "antigravity_auth_required":
                self._config.set_antigravity_connected(False)
            raise
        finally:
            client.close()
            with self._usage_lock:
                self._usage_cache = None

    def stream(self, history, model, emit, cancel, *, reasoning_effort=None, workspace_handler=None):
        binary = self._binary()
        if not binary:
            raise AntigravityError("antigravity_cli_missing")
        if not self._is_connected():
            raise AntigravityError("antigravity_auth_required")
        mode = getattr(workspace_handler, "mode", "off") if workspace_handler is not None else "off"
        cwd = self._cwd(workspace_handler)
        client = self._process_factory(binary, cwd, skip_permissions=(mode == "full_access"))
        session_id: str | None = None
        tool_kinds: dict[str, str] = {}
        tools_state: dict[str, dict] = {}
        recorded_cmds: set[str] = set()
        think_cb = getattr(emit, "thinking", None)
        activity_cb = getattr(emit, "activity", None)
        plan_cb = getattr(emit, "plan", None)
        model_plan_cb = getattr(emit, "model_plan", None)
        workspace_model_plan = getattr(workspace_handler, "record_model_plan", None)
        tracking = workspace_handler is not None and hasattr(workspace_handler, "begin_external_tracking")
        try:
            self._initialize(client, cancel)
            session = client.request("session/new", {"cwd": cwd, "mcpServers": []}, cancel=cancel, timeout=30.0)
            session_id = session.get("sessionId")
            if not isinstance(session_id, str) or not session_id:
                raise AntigravityError("antigravity_error")
            config_options = session.get("configOptions")
            model_opt = _find_config_option(config_options, category="model", fallback_ids=("model",))
            if model and model_opt:
                updated = client.request(
                    "session/set_config_option",
                    {"sessionId": session_id, "configId": model_opt["id"], "value": model},
                    cancel=cancel,
                    timeout=15.0,
                )
                if updated.get("configOptions"):
                    config_options = updated["configOptions"]
            elif model:
                client.request("session/set_model", {"sessionId": session_id, "modelId": model}, cancel=cancel, timeout=15.0)
            if reasoning_effort:
                thought_opt = _find_config_option(config_options, category="thought_level", fallback_ids=("thought_level", "reasoning_effort", "effort"))
                _, default_level, acp_map = _extract_thought_levels(config_options)
                target_val = _clamp_antigravity_effort(reasoning_effort, acp_map, default_level)
                if thought_opt and target_val:
                    client.request(
                        "session/set_config_option",
                        {"sessionId": session_id, "configId": thought_opt["id"], "value": target_val},
                        cancel=cancel,
                        timeout=15.0,
                    )
            mode_opt = _find_config_option(config_options, category="mode", fallback_ids=("mode",))
            acp_mode = {"off": "plan", "request": "default", "automatic": "default", "turbo": "accept-edits", "full_access": "auto"}.get(mode)
            if acp_mode and mode_opt:
                available_modes = {row["value"] for row in _flatten_select_options(mode_opt.get("options"))}
                if acp_mode in available_modes:
                    client.request(
                        "session/set_config_option",
                        {"sessionId": session_id, "configId": mode_opt["id"], "value": acp_mode},
                        cancel=cancel,
                        timeout=10.0,
                    )

            def push_activity(tid: str, tool: dict):
                akind = _acp_activity_kind(str(tool.get("kind") or ""), str(tool.get("title") or ""), str(tool.get("name") or ""))
                title = str(tool.get("title") or akind)[:120]
                target = _acp_target(tool, cwd)
                st = _acp_status(tool.get("status"))
                detail = ""
                line_start = None
                line_end = None
                preview_text = None
                if akind == "subagent":
                    raw_in = tool.get("rawInput") if isinstance(tool.get("rawInput"), dict) else {}
                    role = next(
                        (
                            str(raw_in[k]).strip()
                            for k in ("Role", "role", "TypeName", "type_name", "subagent_type", "agent", "name")
                            if isinstance(raw_in.get(k), str) and raw_in[k].strip()
                        ),
                        "",
                    )
                    if role:
                        title = f"Subagente · {role}"[:120]
                    prompt_val = next(
                        (
                            str(raw_in[k]).strip()
                            for k in ("Prompt", "prompt", "task", "description")
                            if isinstance(raw_in.get(k), str) and raw_in[k].strip()
                        ),
                        "",
                    )
                    if prompt_val:
                        target = prompt_val[:260]
                    out_txt = _extract_update_text(tool.get("rawOutput"))
                    if not out_txt and isinstance(tool.get("content"), list):
                        out_txt = _extract_update_text(tool["content"])
                    if prompt_val or out_txt:
                        preview_text = (
                            (f"Tarefa:\n{prompt_val}\n\n" if prompt_val else "")
                            + (f"Resultado:\n{out_txt}" if out_txt else "")
                        )[:8192]
                elif akind == "read":
                    raw_out = tool.get("rawOutput")
                    out_txt = _extract_update_text(raw_out)
                    if not out_txt and isinstance(tool.get("content"), list):
                        out_txt = _extract_update_text(tool["content"])
                    line_start, line_end = _acp_read_bounds(tool, out_txt)
                    if line_start is not None and line_end is not None:
                        detail = f"L{line_start}–L{line_end}"
                    elif line_start is not None:
                        detail = f"L{line_start}+"
                    if out_txt:
                        preview_text = "\n".join(out_txt.splitlines()[:150])[:8192]
                if workspace_handler is not None and hasattr(workspace_handler, "record_external_activity"):
                    workspace_handler.record_external_activity(
                        tid, kind=akind, title=title, target=target, status=st,
                        detail=detail, line_start=line_start, line_end=line_end, text=preview_text,
                    )
                elif callable(activity_cb):
                    activity_cb(
                        tid, kind=akind, title=title, target=target, status=st,
                        detail=detail, line_start=line_start, line_end=line_end, text=preview_text,
                    )

            def on_update(params: dict):
                update = params.get("update")
                if not isinstance(update, dict):
                    return
                kind = update.get("sessionUpdate")
                if kind == "agent_message_chunk":
                    content = update.get("content")
                    if isinstance(content, dict) and content.get("type") == "text" and isinstance(content.get("text"), str):
                        emit(content["text"])
                elif kind == "agent_thought_chunk":
                    txt = _extract_update_text(update.get("content") or update.get("text") or update.get("delta"))
                    if txt and callable(think_cb):
                        think_cb(txt)
                elif kind == "plan":
                    entries = update.get("entries")
                    if isinstance(entries,list):
                        ev_session = params.get("sessionId")
                        if ev_session is not None and ev_session!=session_id:
                            return
                        same_session = bool(session_id) and ev_session==session_id
                        if same_session and callable(workspace_model_plan):
                            workspace_model_plan(entries)
                        elif same_session and callable(model_plan_cb):
                            model_plan_cb(entries)
                        elif workspace_handler is not None and hasattr(workspace_handler,"record_plan"):
                            workspace_handler.record_plan(entries)  # Legacy, no provenance marker.
                        elif callable(plan_cb):
                            plan_cb(entries)
                elif kind in ("tool_call", "tool_call_update"):
                    tid = update.get("toolCallId") or f"tc-{len(tools_state) + 1}"
                    if not isinstance(tid, str):
                        return
                    prev = tools_state.setdefault(tid, {})
                    for key in ("kind", "title", "status", "locations", "rawInput", "rawOutput", "name"):
                        if key in update and update[key] is not None:
                            prev[key] = update[key]
                    if "kind" not in prev and update.get("name"):
                        prev["title"] = prev.get("title") or update["name"]
                    tk = prev.get("kind")
                    if isinstance(tk, str):
                        tool_kinds[tid] = tk
                    content = update.get("content")
                    if isinstance(content, list):
                        prev["content"] = content
                        if workspace_handler is not None and hasattr(workspace_handler, "record_external_change"):
                            for block in content:
                                if isinstance(block, dict) and block.get("type") == "diff" and isinstance(block.get("path"), str):
                                    workspace_handler.record_external_change(
                                        block["path"],
                                        before=block.get("oldText") if isinstance(block.get("oldText"), str) else None,
                                        after=block.get("newText") if isinstance(block.get("newText"), str) else "",
                                        action="create" if block.get("oldText") is None else "update",
                                    )
                    push_activity(tid, prev)
                    if str(prev.get("status") or "").lower() in ("completed", "failed", "cancelled"):
                        if str(prev.get("kind") or "").lower() == "execute" and tid not in recorded_cmds:
                            recorded_cmds.add(tid)
                            if workspace_handler is not None and hasattr(workspace_handler, "record_external_command"):
                                raw_in = prev.get("rawInput") if isinstance(prev.get("rawInput"), dict) else {}
                                cmd_text = str(raw_in.get("command") or prev.get("title") or "")
                                raw_out = prev.get("rawOutput")
                                out_text = ""
                                exit_code = 0 if str(prev.get("status")).lower() == "completed" else 1
                                if isinstance(raw_out, dict):
                                    out_text = str(raw_out.get("stdout") or raw_out.get("output") or "")
                                    if isinstance(raw_out.get("stderr"), str) and raw_out["stderr"]:
                                        out_text = (out_text + "\n" + raw_out["stderr"]).strip()
                                    if isinstance(raw_out.get("exitCode"), int):
                                        exit_code = raw_out["exitCode"]
                                elif isinstance(raw_out, str):
                                    out_text = raw_out
                                if not out_text and isinstance(prev.get("content"), list):
                                    out_text = _extract_update_text(prev["content"])
                                workspace_handler.record_external_command(
                                    cmd_text,
                                    cwd=str(raw_in.get("cwd") or cwd),
                                    output=out_text,
                                    exit_code=exit_code,
                                    status="done" if exit_code == 0 else "error",
                                )
                        if workspace_handler is not None and hasattr(workspace_handler, "sync_external_changes"):
                            workspace_handler.sync_external_changes()

            def pick_option(options: list, preferred_kinds: tuple[str, ...]) -> str | None:
                for wanted in preferred_kinds:
                    for opt in options:
                        if isinstance(opt, dict) and opt.get("kind") == wanted and isinstance(opt.get("optionId"), str):
                            return opt["optionId"]
                return None

            def on_permission(params: dict) -> dict:
                if cancel.is_set():
                    return {"outcome": {"outcome": "cancelled"}}
                options = params.get("options") if isinstance(params.get("options"), list) else []
                tc = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
                tid = tc.get("toolCallId", "")
                kind = tc.get("kind") or tool_kinds.get(tid, "other")
                title = tc.get("title") or tc.get("name") or "Operação do Antigravity"
                allow_id = pick_option(options, ("allow_once", "allow_always"))
                reject_id = pick_option(options, ("reject_once", "reject_always"))
                allow = False
                if mode == "full_access":
                    allow = True
                elif mode == "turbo" and kind in ("read", "search", "edit", "think"):
                    allow = True
                elif mode == "automatic" and kind in ("read", "search", "think"):
                    allow = True
                elif workspace_handler is not None and hasattr(workspace_handler, "request_external_permission"):
                    raw_input = tc.get("rawInput")
                    cmd = raw_input.get("command") if isinstance(raw_input, dict) and isinstance(raw_input.get("command"), str) else None
                    preview = {"command": cmd, "cwd": cwd} if cmd else {"detail": str(title)}
                    action_name = "run_command" if kind == "execute" else ("update" if kind == "edit" else kind)
                    try:
                        allow = workspace_handler.request_external_permission(action_name, str(title), preview)
                    except InterruptedError:
                        return {"outcome": {"outcome": "cancelled"}}
                chosen = allow_id if allow else reject_id
                if chosen:
                    return {"outcome": {"outcome": "selected", "optionId": chosen}}
                return {"outcome": {"outcome": "cancelled"}}

            if tracking:
                workspace_handler.begin_external_tracking()
            prompt_text = _format_history_prompt(history)
            try:
                client.request(
                    "session/prompt",
                    {"sessionId": session_id, "prompt": [{"type": "text", "text": prompt_text}]},
                    cancel=cancel,
                    timeout=600.0,
                    on_update=on_update,
                    on_permission=on_permission,
                )
            finally:
                if tracking:
                    try:
                        workspace_handler.sync_external_changes()
                    except Exception:
                        pass
        except AntigravityError as exc:
            if exc.code == "antigravity_cancelled" or cancel.is_set():
                if session_id:
                    try:
                        client.notify("session/cancel", {"sessionId": session_id})
                    except AntigravityError:
                        pass
                raise InterruptedError("cancelled") from None
            if exc.code == "antigravity_auth_required":
                self._config.set_antigravity_connected(False)
            raise
        finally:
            client.close()
            with self._usage_lock:
                self._usage_cache = None

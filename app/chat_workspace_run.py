"""A single bounded workspace/PC tool grant for a native chat turn."""
from __future__ import annotations

from hashlib import sha1
import os
from pathlib import Path
import re
from threading import Condition
from time import monotonic

from chat_workspace import ChatWorkspaceError, _diff, diff_preview

MAX_STEPS = 40
TURN_TIMEOUT = 600
APPROVAL_TIMEOUT = 180
SUBAGENT_TIMEOUT = 120
MAX_SUBAGENTS = 3

_IGNORE_DIRS = frozenset({
    ".git", "node_modules", "__pycache__", ".venv", ".build-venv",
    "dist", "build", "Recovery", ".pytest_cache", ".mypy_cache",
})
_MAX_SCAN_FILES = 1500
_MAX_SNAP_FILE_BYTES = 128 * 1024
_MAX_SNAP_TOTAL_BYTES = 6 * 1024 * 1024
_MAX_ACTIVITIES = 120
_MAX_MODEL_PLAN_ENTRIES = 30
_MODEL_PLAN_STATUSES = frozenset(("pending","in_progress","completed"))


def clean_model_plan(entries):
    """Bound verbatim structured entries; not a parser of assistant prose."""
    if not isinstance(entries,list):
        return None
    clean=[]
    for row in entries[:_MAX_MODEL_PLAN_ENTRIES]:
        if not isinstance(row,dict):
            continue
        content,status=row.get("content"),row.get("status")
        if (not isinstance(content,str) or not content.strip()
                or not isinstance(status,str) or status not in _MODEL_PLAN_STATUSES):
            continue
        item={"content":content[:240],"status":status}
        evidence=row.get("evidence")
        if isinstance(evidence,str) and evidence.strip():
            item["evidence"]=evidence[:220]
        clean.append(item)
    # An actually empty structured plan can clear the previous one; a
    # malformed non-empty event cannot impersonate a cleared checklist.
    return clean if clean or not entries else None


_ACTION_LABELS = {
    "list": ("list", "Listar pasta"),
    "read": ("read", "Ler arquivo"),
    "create": ("create", "Criar arquivo"),
    "update": ("update", "Editar arquivo"),
    "delete": ("delete", "Excluir arquivo"),
    "run_command": ("run", "Executar comando"),
    "read_terminal": ("run", "Ler terminal"),
    "read_problems": ("analyze", "Ler problemas"),
    "spawn_subagent": ("subagent", "Subagente"),
    "browser": ("browser", "Navegador"),
    "windows_version": ("analyze", "Verificar ambiente"),
}


class _WorkspaceDiskTracker:
    """Bounded filesystem baseline tracker to capture diffs made by commands or external agents."""

    def __init__(self, root: Path):
        self.root = root
        self._baseline: dict[str, tuple[int, int, bytes | None]] = {}
        self.last_snapshots: dict[str, tuple[bytes | None, bytes | None, str]] = {}
        self.reset()

    def _scan(self, reuse: dict[str, tuple[int, int, bytes | None]] | None = None) -> dict[str, tuple[int, int, bytes | None]]:
        if not self.root.is_dir():
            return {}
        entries: dict[str, tuple[int, int, bytes | None]] = {}
        total_bytes = 0
        count = 0
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in _IGNORE_DIRS and not d.startswith(".obscure"))
            for fname in sorted(filenames):
                if count >= _MAX_SCAN_FILES:
                    return entries
                fpath = Path(dirpath) / fname
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if not os.path.isfile(fpath):
                    continue
                try:
                    rel = fpath.relative_to(self.root).as_posix()
                except ValueError:
                    continue
                count += 1
                mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000))
                size = st.st_size
                prev = reuse.get(rel) if reuse else None
                if prev is not None and prev[0] == mtime_ns and prev[1] == size:
                    raw = prev[2]
                    if raw is not None:
                        total_bytes += len(raw)
                elif size <= _MAX_SNAP_FILE_BYTES and total_bytes + size <= _MAX_SNAP_TOTAL_BYTES:
                    try:
                        raw = fpath.read_bytes()
                    except OSError:
                        raw = None
                    if raw is not None:
                        total_bytes += len(raw)
                else:
                    raw = None
                entries[rel] = (mtime_ns, size, raw)
        return entries

    def reset(self):
        self._baseline = self._scan()

    def diff_receipts(self) -> list[dict]:
        current = self._scan(reuse=self._baseline)
        receipts: list[dict] = []
        snapshots: dict[str, tuple[bytes | None, bytes | None, str]] = {}
        all_paths = sorted(set(self._baseline) | set(current))
        for rel in all_paths:
            old = self._baseline.get(rel)
            new = current.get(rel)
            if old is not None and new is not None and old[0] == new[0] and old[1] == new[1]:
                continue
            before_raw = old[2] if (old is not None and old[2] is not None) else b""
            after_raw = new[2] if (new is not None and new[2] is not None) else b""
            if old is not None and new is not None and old[2] is not None and new[2] is not None and old[2] == new[2]:
                continue
            added, removed = _diff(before_raw, after_raw)
            preview = diff_preview(before_raw, after_raw, rel)
            if new is None:
                preview["action"] = "delete"
            elif old is None:
                preview["action"] = "create"
            cid = "ext-" + sha1(rel.encode("utf-8")).hexdigest()[:12]
            act = preview.get("action") or "update"
            snap_before = None if old is None else old[2]
            snap_after = None if new is None else new[2]
            snapshots[cid] = (snap_before, snap_after, act, False)
            receipts.append({
                "id": cid,
                "path": rel,
                "added": added,
                "removed": removed,
                **preview,
            })
        self.last_snapshots = snapshots
        return receipts


def _extract_list_items(res: dict) -> list[str]:
    if not isinstance(res, dict):
        return []
    data = res.get("result")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return []
    names: list[str] = []
    for entry in data["entries"][:25]:
        if isinstance(entry, dict):
            name = str(entry.get("name") or "").strip()
            if name:
                if entry.get("kind") == "dir" and not name.endswith("/"):
                    name += "/"
                names.append(name[:100])
        elif isinstance(entry, str) and entry.strip():
            names.append(entry.strip()[:100])
    return names


def _format_tool_detail(action: str, res: dict) -> str:
    if not isinstance(res, dict):
        return ""
    status = res.get("status")
    if status == "blocked":
        return str(res.get("message") or "Bloqueado")
    data = res.get("result")
    if not isinstance(data, dict):
        return ""
    if action == "list" and isinstance(data.get("entries"), list):
        return f"{len(data['entries'])} itens"
    if action == "read" and isinstance(data.get("text"), str):
        lines = len(data["text"].splitlines())
        return f"L1–L{lines}" if lines else "0 linhas"
    if action in ("create", "update", "delete"):
        added = data.get("added", 0)
        removed = data.get("removed", 0)
        return f"+{added} -{removed}"
    if action == "run_command":
        code = data.get("exit_code")
        return f"código {code}" if isinstance(code, int) else "concluído"
    return ""


class WorkspaceHandler:
    """Callable wrapper passed to adapters, carrying mode metadata."""

    def __init__(self, run: WorkspaceRun):
        self._run = run
        self.mode = run.mode
        self.allow_pc = run.mode == "full_access"
        root = getattr(run.broker, "_root", None)
        self.cwd = str(root) if root is not None else ""

    def __call__(self, action, args):
        return self._run.call(action, args)

    def request_external_permission(self, action: str, path: str, preview: dict) -> bool:
        return self._run.request_external_permission(action, path, preview)

    def begin_external_tracking(self) -> None:
        self._run.begin_external_tracking()

    def sync_external_changes(self) -> None:
        self._run.sync_external_changes()

    def record_external_change(self, path: str, *, before: str | None = None, after: str | None = None,
                               action: str | None = None) -> None:
        self._run.record_external_change(path, before=before, after=after, action=action)

    def record_external_command(self, command: str, *, cwd: str = "", output: str = "",
                                exit_code: int = 0, status: str = "done") -> None:
        self._run.record_external_command(command, cwd=cwd, output=output, exit_code=exit_code, status=status)

    def record_external_activity(self, activity_id: str, *, kind: str, title: str, target: str = "",
                                 status: str = "done", detail: str = "", duration_ms: int | None = None,
                                 line_start: int | None = None, line_end: int | None = None,
                                 text: str | None = None, items: list[str] | None = None) -> None:
        self._run.record_activity(activity_id, kind=kind, title=title, target=target,
                                  status=status, detail=detail, duration_ms=duration_ms,
                                  line_start=line_start, line_end=line_end, text=text, items=items)

    def record_plan(self, entries: list[dict]) -> None:
        self._run.record_plan(entries)

    def record_model_plan(self, entries: list[dict]) -> None:
        self._run.record_plan(entries,source="model")


class _SubagentCancel:
    def __init__(self, run, approved_plan=None, *, on_text=None):
        self._run = run
        self._deadline = monotonic() + SUBAGENT_TIMEOUT
        self.approved_plan = approved_plan
        self.on_text = on_text

    def is_set(self):
        if monotonic() >= self._deadline:
            return True
        try:
            self._run.check()
        except InterruptedError:
            return True
        return False


class WorkspaceRun:
    def __init__(self, broker, mode, valid, *, terminal_reader=None, problems_reader=None,
                 subagent_prepare=None, subagent_runner=None, subagent_depth: int = 0):
        self.broker, self.mode, self.valid = broker, mode, valid
        self._terminal_reader = terminal_reader
        self._problems_reader = problems_reader
        self._subagent_prepare = subagent_prepare
        self._subagent_runner = subagent_runner
        self._subagent_depth = int(subagent_depth)
        self._subagents_started = 0
        self.wait = Condition()
        self.pending = None
        self.decision = None
        self.cancel = None
        self.started = monotonic()
        self.receipts = []
        self.command_receipts = []
        self.known_changes = {row["id"] for row in broker.changes()}
        self.known_commands = {row["id"] for row in broker.commands()} if hasattr(broker, "commands") else set()
        self.steps = 0
        self.activities: list[dict] = []
        self.plan_entries: list[dict] = []
        self._explicit_external: dict[str, dict] = {}
        self._scanned_external: list[dict] = []
        self._undo_snapshots: dict[str, tuple[bytes | None, bytes | None, str, bool]] = {}
        self._external_commands: list[dict] = []
        self._tracker: _WorkspaceDiskTracker | None = None
        self._on_activity = None
        self._browser = None
        self._browser_approved = False

    def close_runtime(self) -> None:
        with self.wait:
            browser, self._browser = self._browser, None
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass

    def _broker_changes(self) -> list[dict]:
        rows = self.broker.change_details() if hasattr(self.broker, "change_details") else self.broker.changes()
        normalized = []
        for row in rows:
            item = dict(row)
            if isinstance(item.get("path"), str):
                item["path"] = self._normalize_external_path(item["path"])
            normalized.append(item)
        return normalized

    def _refresh_receipts(self) -> None:
        broker_rows = [row for row in self._broker_changes() if row["id"] not in self.known_changes]
        seen_paths = {row.get("path") for row in broker_rows if isinstance(row.get("path"), str)}
        merged = list(broker_rows)
        scanned_by_path = {row["path"]: row for row in self._scanned_external if isinstance(row.get("path"), str)}
        for path, row in scanned_by_path.items():
            if path not in seen_paths:
                seen_paths.add(path)
                merged.append(row)
        for path, row in self._explicit_external.items():
            if path not in seen_paths:
                seen_paths.add(path)
                merged.append(row)
        self.receipts = merged

    def begin_external_tracking(self) -> None:
        root = getattr(self.broker, "_root", None)
        if not isinstance(root, Path) or not root.is_dir():
            return
        with self.wait:
            if self._tracker is None:
                self._tracker = _WorkspaceDiskTracker(root)

    def sync_external_changes(self) -> None:
        with self.wait:
            tracker = self._tracker
        if tracker is None:
            return
        rows = tracker.diff_receipts()
        snaps = dict(getattr(tracker, "last_snapshots", {}) or {})
        with self.wait:
            self._scanned_external = rows
            self._undo_snapshots.update(snaps)
            self._refresh_receipts()

    def undo_snapshot(self, change_id: str) -> tuple[bytes | None, bytes | None, str, bool] | None:
        if not isinstance(change_id, str) or not change_id:
            return None
        with self.wait:
            return self._undo_snapshots.get(change_id)

    def _normalize_external_path(self, raw_path: str) -> str:
        text = str(raw_path or "").strip()
        if text:
            # ACP on Windows often prefixes drive paths as "/C:/Users/...".
            text = re.sub(r"^/+([A-Za-z]:[/\\])", r"\1", text)
        root = getattr(self.broker, "_root", None)
        if isinstance(root, Path) and text:
            try:
                p = Path(text)
                if p.is_absolute():
                    return p.resolve(strict=False).relative_to(root.resolve(strict=False)).as_posix()
            except ValueError:
                pass
        return text.replace("\\", "/")

    def record_external_change(self, path: str, *, before: str | None = None, after: str | None = None,
                               action: str | None = None) -> None:
        label = self._normalize_external_path(path)
        if not label:
            return
        if action not in ("create", "update", "delete"):
            if before is None and isinstance(after, str) and after:
                action = "create"
            elif before is not None and not after:
                action = "delete"
            else:
                action = "update"
        before_raw = (before or "").encode("utf-8", errors="replace")
        after_raw = (after or "").encode("utf-8", errors="replace")
        added, removed = _diff(before_raw, after_raw)
        preview = diff_preview(before_raw, after_raw, label)
        preview["action"] = action
        cid = "ext-" + sha1(label.encode("utf-8")).hexdigest()[:12]
        entry = {
            "id": cid,
            "path": label,
            "added": added,
            "removed": removed,
            **preview,
        }
        snap_before = None if (action == "create" or before is None or len(before_raw) > 256 * 1024) else before_raw
        snap_after = None if (action == "delete" or after is None or len(after_raw) > 256 * 1024) else after_raw
        with self.wait:
            self._explicit_external[label] = entry
            self._undo_snapshots[cid] = (snap_before, snap_after, action, True)
            self._refresh_receipts()

    def record_external_command(self, command: str, *, cwd: str = "", output: str = "",
                                exit_code: int = 0, status: str = "done") -> None:
        cmd = str(command or "").strip()
        if not cmd:
            return
        out_text = str(output or "")
        if len(out_text) > 12000:
            out_text = out_text[:12000] + "\n...[truncated]"
        with self.wait:
            cid = f"extcmd-{len(self._external_commands) + 1}"
            self._external_commands.append({
                "id": cid,
                "command": cmd[:400],
                "cwd": str(cwd or getattr(self.broker, "_root", "")),
                "shell": "agent",
                "exit_code": int(exit_code),
                "stdout": out_text,
                "stderr": "",
                "status": status,
            })
            broker_cmds = [row for row in self.broker.commands() if row["id"] not in self.known_commands] if hasattr(self.broker, "commands") else []
            self.command_receipts = [*broker_cmds, *self._external_commands]

    def record_activity(self, activity_id: str, *, kind: str, title: str, target: str = "",
                        status: str = "done", detail: str = "", duration_ms: int | None = None,
                        items: list[str] | None = None, line_start: int | None = None,
                        line_end: int | None = None, text: str | None = None,
                        subagent_task: str | None = None, subagent_response: str | None = None,
                        subagent_progress: str | None = None) -> None:
        child = ({key:value[:limit] for key,value,limit in (
            ("subagent_task",subagent_task,4000),("subagent_response",subagent_response,12000),
            ("subagent_progress",subagent_progress,24)) if isinstance(value,str)}
            if kind=="subagent" else {})
        if target and kind in ("read", "update", "create", "delete", "list", "find"):
            cleaned = self._normalize_external_path(target)
            if cleaned:
                target = cleaned
        now_ms = int(max(0.0, (monotonic() - self.started) * 1000))
        with self.wait:
            found = None
            for item in self.activities:
                if item["id"] == activity_id:
                    found = item
                    item["kind"] = kind or item["kind"]
                    if title:
                        item["title"] = title
                    if target:
                        item["target"] = target
                    item["status"] = status
                    item.update(child)
                    if detail:
                        item["detail"] = detail
                    if items is not None:
                        item["items"] = list(items[:25])
                    if line_start is not None:
                        item["line_start"] = int(line_start)
                    if line_end is not None:
                        item["line_end"] = int(line_end)
                    if text is not None:
                        item["text"] = str(text)[:8192]
                    if duration_ms is not None:
                        item["duration_ms"] = duration_ms
                    elif status in ("done", "error", "blocked") and "started_ms" in item:
                        item["duration_ms"] = max(0, now_ms - item["started_ms"])
                    break
            if found is None:
                entry = {
                    "id": str(activity_id),
                    "kind": str(kind),
                    "title": str(title)[:120],
                    "target": str(target)[:260],
                    "status": str(status),
                    "detail": str(detail)[:240],
                    "started_ms": now_ms,
                    **child,
                }
                if items:
                    entry["items"] = list(items[:25])
                if line_start is not None:
                    entry["line_start"] = int(line_start)
                if line_end is not None:
                    entry["line_end"] = int(line_end)
                if text is not None:
                    entry["text"] = str(text)[:8192]
                if duration_ms is not None:
                    entry["duration_ms"] = duration_ms
                self.activities.append(entry)
                if len(self.activities) > _MAX_ACTIVITIES:
                    del self.activities[:-_MAX_ACTIVITIES]
            cb = self._on_activity
        if callable(cb):
            try:
                cb(
                    activity_id, kind=kind, title=title, target=target, status=status,
                    detail=detail, duration_ms=duration_ms, items=items,
                    line_start=line_start, line_end=line_end, text=text, **child,
                )
            except TypeError:
                cb(activity_id, kind=kind, title=title, target=target, status=status,
                   detail=detail, duration_ms=duration_ms)

    def record_plan(self, entries: list[dict], *, source=None) -> None:
        if source!="model":
            return
        clean=clean_model_plan(entries)
        if clean is not None:
            with self.wait:
                self.plan_entries=clean

    def attach(self, cancel, on_activity=None):
        self.cancel = cancel
        self._on_activity = on_activity
        return WorkspaceHandler(self)

    def check(self):
        if (self.cancel is None or self.cancel.is_set() or not self.valid()
                or monotonic() > self.started + TURN_TIMEOUT):
            raise InterruptedError("Workspace grant expired")

    def _wait_approval(self, aid: str, action: str, path: str, preview: dict) -> bool:
        with self.wait:
            self.pending = {"id": aid, "action": action, "path": path,
                            "preview": preview if isinstance(preview, dict) else {}}
            self.decision = None
            try:
                until = monotonic() + APPROVAL_TIMEOUT
                while self.decision is None and monotonic() < until:
                    self.check()
                    self.wait.wait(.25)
                self.check()
                return self.decision is True
            finally:
                self.pending = None
                self.decision = None

    def request_external_permission(self, action: str, path: str, preview: dict) -> bool:
        self.check()
        import secrets
        aid = secrets.token_urlsafe(12)
        return self._wait_approval(aid, action, path, preview)

    def call(self, action, args):
        self.check()
        if action=="update_checklist":
            from chat_workspace_tools import parse_checklist
            try:
                if not isinstance(args,dict) or set(args)!={"entries"}:
                    raise ValueError()
                rows=parse_checklist(args["entries"])
            except ValueError:
                return {"status":"blocked","message":"Checklist inválido ou etapa sem resultado."}
            self.record_plan(rows,source="model")
            return {"status":"complete","result":{"items":len(rows)}}
        read_offset = None
        if action in ("read", "read_range"):
            if not isinstance(args, dict) or set(args) != ({"path"} if action=="read" else {"path","offset"}):
                return {"status":"blocked","message":"Informe um caminho e o cursor de leitura retornado."}
            cursor = args.get("offset", "0")
            if not isinstance(cursor,str) or not cursor.isascii() or not cursor.isdecimal() or len(cursor)>15:
                return {"status":"blocked","message":"Cursor de leitura inválido."}
            read_offset = int(cursor)
            action, args = "read", {"path": args["path"]}
        allowed_actions = {
            "list", "read", "create", "update", "delete",
            "run_command", "read_terminal", "read_problems", "spawn_subagent", "browser", "windows_version",
        }
        allowed_keys = ({"role","task","provider","model","effort"} if action == "spawn_subagent" else
                        {"path","text","expected_hash","command","cwd","shell","action","url","selector","value"})
        if action not in allowed_actions or not isinstance(args, dict) or set(args) - allowed_keys:
            return {"status": "blocked", "message": "Operação fora do workspace."}
        self.steps += 1
        if self.steps > MAX_STEPS:
            return {"status": "blocked", "message": "Limite de ações atingido."}
        if action == "browser":
            return self._call_browser(args)
        if action == "spawn_subagent":
            return self._call_subagent(args)
        if action in ("read_terminal", "read_problems"):
            act_kind, act_title = _ACTION_LABELS[action]
            act_target = "Aba Terminal" if action == "read_terminal" else "Aba Problemas"
            act_id = f"step-{self.steps}"
            act_start = monotonic()
            self.record_activity(act_id, kind=act_kind, title=act_title, target=act_target, status="running")
            try:
                if self.mode == "request":
                    approved = self._wait_approval(
                        f"wb-{self.steps}", action, act_target,
                        {"detail": "Ler saída recente do terminal" if action == "read_terminal" else "Ler diagnósticos e erros da aba Problemas"},
                    )
                    if not approved:
                        self.record_activity(act_id, kind=act_kind, title=act_title, target=act_target, status="blocked",
                                             detail="Não aprovado", duration_ms=int((monotonic() - act_start) * 1000))
                        return {"status": "blocked", "message": "A operação não foi aprovada."}
                if action == "read_terminal":
                    sessions = list(self._terminal_reader()) if callable(self._terminal_reader) else []
                    res = {"status": "complete", "result": {"sessions": sessions}}
                    detail = f"{len(sessions)} sessões"
                else:
                    problems = list(self._problems_reader()) if callable(self._problems_reader) else []
                    res = {"status": "complete", "result": {"problems": problems}}
                    detail = f"{len(problems)} problemas"
                self.record_activity(act_id, kind=act_kind, title=act_title, target=act_target, status="done",
                                     detail=detail, duration_ms=int((monotonic() - act_start) * 1000))
                return res
            except InterruptedError:
                self.record_activity(act_id, kind=act_kind, title=act_title, target=act_target, status="error",
                                     duration_ms=int((monotonic() - act_start) * 1000))
                raise
        if action == "run_command":
            self.begin_external_tracking()
        act_kind, act_title = _ACTION_LABELS.get(action, ("analyze", action))
        raw_path = str(args.get("path") or "").strip()
        if action == "list":
            clean_sub = raw_path.strip("/")
            if clean_sub:
                act_target = clean_sub + "/"
            else:
                root = getattr(self.broker, "_root", None)
                act_target = (f"{root.name}/" if isinstance(root, Path) and root.name else "./")
        else:
            act_target = str(args.get("command") or raw_path or "")[:240]
        act_id = f"step-{self.steps}"
        act_start = monotonic()
        self.record_activity(act_id, kind=act_kind, title=act_title, target=act_target, status="running")
        try:
            result = self.broker.request(
                self.mode,
                action,
                args.get("path", ""),
                text=args.get("text"),
                expected_hash=args.get("expected_hash"),
                **({"read_offset":read_offset} if read_offset is not None else {}),
                command=args.get("command"),
                cwd=args.get("cwd", ""),
                shell=args.get("shell"),
            )
            if result.get("status") == "approval_required":
                aid = result["approval_id"]
                preview = self.broker.preview(aid)
                display_path = args.get("path") or (preview.get("cwd") if isinstance(preview, dict) else "") or ""
                approved = False
                try:
                    approved = self._wait_approval(aid, action, display_path, preview)
                    if approved:
                        result = self.broker.approve(aid)
                    else:
                        return {"status": "blocked", "message": "A operação não foi aprovada."}
                finally:
                    if not approved:
                        try:
                            self.broker.reject(aid)
                        except (ValueError, OSError, RuntimeError):
                            pass
            self.check()
            if action == "run_command":
                self.sync_external_changes()
            with self.wait:
                self._refresh_receipts()
                if hasattr(self.broker, "commands"):
                    broker_cmds = [row for row in self.broker.commands() if row["id"] not in self.known_commands]
                    self.command_receipts = [*broker_cmds, *self._external_commands]
            final_status = "blocked" if isinstance(result, dict) and result.get("status") == "blocked" else "done"
            listed_items = _extract_list_items(result) if action == "list" else None
            read_ls = read_le = None
            read_preview = None
            if action == "read" and isinstance(result, dict) and isinstance(result.get("result"), dict):
                raw_txt = result["result"].get("text")
                if isinstance(raw_txt, str):
                    lines_list = raw_txt.splitlines()
                    read_ls = 1
                    read_le = len(lines_list)
                    read_preview = "\n".join(lines_list[:150])[:8192]
            self.record_activity(
                act_id, kind=act_kind, title=act_title, target=act_target,
                status=final_status, detail=_format_tool_detail(action, result),
                duration_ms=int((monotonic() - act_start) * 1000),
                items=listed_items, line_start=read_ls, line_end=read_le, text=read_preview,
            )
            return result
        except InterruptedError:
            self.record_activity(
                act_id, kind=act_kind, title=act_title, target=act_target,
                status="error", duration_ms=int((monotonic() - act_start) * 1000),
            )
            raise
        except ChatWorkspaceError as exc:
            self.record_activity(
                act_id, kind=act_kind, title=act_title, target=act_target,
                status="blocked", detail=str(exc), duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "blocked", "message": str(exc)}
        except ValueError:
            self.record_activity(
                act_id, kind=act_kind, title=act_title, target=act_target,
                status="blocked", duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "blocked", "message": "A operação foi bloqueada pelo workspace."}
        except (OSError, RuntimeError):
            self.record_activity(
                act_id, kind=act_kind, title=act_title, target=act_target,
                status="error", duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "blocked", "message": "Não foi possível concluir a operação com segurança."}

    def _call_subagent(self,args):
        if (self._subagent_depth >= 1 or not callable(self._subagent_prepare)
                or not callable(self._subagent_runner) or self._subagents_started >= MAX_SUBAGENTS):
            return {"status":"blocked","message":"Subagentes indisponíveis neste nível ou limite atingido."}
        if set(args) - {"role","task","provider","model","effort"} or any(not isinstance(value,str) for value in args.values()):
            return {"status":"blocked","message":"Dados da subtarefa inválidos."}
        role, task = args.get("role","").strip() or "Subagente", args.get("task","").strip()
        try:
            self.check()
            prepared = self._subagent_prepare(
                role, task, provider=args.get("provider",""),model=args.get("model",""),effort=args.get("effort",""))
        except InterruptedError:
            raise
        except ValueError as exc:
            return {"status":"blocked","message":str(exc)[:250]}
        except (OSError,RuntimeError):
            return {"status":"blocked","message":"Não foi possível validar o destino da subtarefa."}
        actual_effort = prepared.reasoning_effort or "padrão do provedor"
        selection = f"{prepared.provider_label} · {prepared.model} · {actual_effort}"
        act_id = f"subagent-{self.steps}"
        title = f"Subagente · {prepared.role}"[:120]
        started = monotonic()
        child_parts = []
        child_size = 0
        last_publish = None
        asks_first = self.mode == "request" or prepared.requires_approval
        def record(status, progress, detail, response=None):
            partial = "".join(child_parts) if response is None else str(response)[:12000]
            legacy = f"{selection}\n\nTarefa:\n{prepared.task}"
            if partial:
                legacy += "\n\nResposta:\n" + partial
            self.record_activity(
                act_id,kind="subagent",title=title,target=prepared.task[:260],status=status,
                detail=detail,duration_ms=int((monotonic()-started)*1000) if status!="running" else None,
                text=legacy[:8192],subagent_task=prepared.task,subagent_response=partial,
                subagent_progress=progress,
            )
        def on_text(chunk):
            nonlocal child_size, last_publish
            self.check()
            if not isinstance(chunk,str) or not chunk or child_size >= 12000:
                return
            chunk = chunk[:12000-child_size]
            child_parts.append(chunk)
            child_size += len(chunk)
            now = monotonic()
            if last_publish is None or now-last_publish >= .12:
                last_publish = now
                record("running","responding",selection)
        record("running","awaiting_approval" if asks_first else "starting",selection)
        try:
            approved_plan = None
            if asks_first:
                detail = (f"Destino: {prepared.provider_label} ({prepared.destination})\n"
                          f"Modelo: {prepared.model} · Esforço: {actual_effort}\n"
                          "Apenas esta subtarefa será enviada, sem ferramentas ou arquivos. "
                          "A solicitação pode consumir a cota do provedor.\n\n"
                          f"Tarefa completa:\n{prepared.task}")
                if not self._wait_approval(f"wb-{self.steps}","spawn_subagent",title,{"detail":detail}):
                    record("blocked","blocked",f"{selection} · Não aprovado")
                    return {"status":"blocked","message":"A subtarefa não foi aprovada."}
                approved_plan = prepared
                record("running","starting",selection)
            self.check()
            if self._subagents_started >= MAX_SUBAGENTS:
                record("blocked","blocked",f"{selection} · Limite atingido")
                return {"status":"blocked","message":"Limite de subagentes atingido."}
            self._subagents_started += 1
            flag = _SubagentCancel(self,approved_plan,on_text=on_text)
            try:
                output = self._subagent_runner(prepared,flag)
            except InterruptedError:
                self.check()  # Preserve explicit cancellation/revocation of the parent.
                record("blocked","interrupted",f"{selection} · Tempo limite")
                return {"status":"blocked","message":"O tempo da subtarefa expirou."}
            self.check()
            if flag.is_set():
                record("blocked","interrupted",f"{selection} · Tempo limite")
                return {"status":"blocked","message":"O tempo da subtarefa expirou."}
            record("done","completed",selection,response=output)
            return {"status":"complete","result":{"role":prepared.role,"provider":prepared.provider_id,
                    "model":prepared.model,"effort":prepared.reasoning_effort,"output":str(output)[:12000]}}
        except InterruptedError:
            record("error","interrupted",selection)
            raise
        except (ValueError,OSError,RuntimeError) as exc:
            record("error","failed",selection)
            return {"status":"blocked","message":str(exc)[:250] if isinstance(exc,ValueError)
                    else "Não foi possível concluir a subtarefa."}

    def _call_browser(self, args: dict) -> dict:
        from chat_browser import BrowserSession, ChatBrowserError

        op = str(args.get("action") or "").strip().lower()
        url = str(args.get("url") or "").strip()
        selector = str(args.get("selector") or "").strip()
        value = str(args.get("value") or "")
        act_id = f"step-{self.steps}"
        act_title = f"Navegador · {op}"[:120]
        target = (url if op == "open" else selector if op in ("click", "type") else value[:120] if op == "eval" else op)[:260]
        act_start = monotonic()
        self.record_activity(act_id, kind="browser", title=act_title, target=target, status="running")
        try:
            need_approval = op != "close" and (
                self.mode == "request" or (self.mode in ("automatic", "turbo") and not self._browser_approved)
            )
            if need_approval:
                detail = url or selector or value[:240] or "Sessão headless Chromium"
                approved = self._wait_approval(f"wb-{self.steps}", "browser", target or "Navegador", {"detail": detail})
                if not approved:
                    self.record_activity(
                        act_id, kind="browser", title=act_title, target=target,
                        status="blocked", detail="Não aprovado",
                        duration_ms=int((monotonic() - act_start) * 1000),
                    )
                    return {"status": "blocked", "message": "A operação não foi aprovada."}
                self._browser_approved = True

            if op == "close":
                self.close_runtime()
                self.record_activity(
                    act_id, kind="browser", title=act_title, target=target,
                    status="done", detail="Fechado", duration_ms=int((monotonic() - act_start) * 1000),
                )
                return {"status": "complete", "result": {"closed": True}}

            with self.wait:
                if self._browser is None:
                    self._browser = BrowserSession(cancel=self.cancel)
                browser = self._browser

            if op == "open":
                res = browser.navigate(url)
                detail = res.get("title") or res.get("url") or "Aberto"
            elif op == "read":
                res = browser.read_snapshot()
                detail = res.get("title") or "Lido"
            elif op == "click":
                res = browser.click(selector)
                detail = res.get("title") or selector
            elif op == "type":
                res = browser.fill(selector, value)
                detail = selector
            elif op == "eval":
                res = browser.eval(value)
                detail = "JS avaliado"
            elif op == "screenshot":
                dest = None
                raw_dest = value.strip()
                if raw_dest:
                    root = getattr(self.broker, "_root", None)
                    allow_pc = self.mode == "full_access"
                    if not isinstance(root, Path):
                        raise ChatBrowserError("Pasta do workspace indisponível para salvar screenshot.")
                    cand = Path(raw_dest) if (allow_pc and Path(raw_dest).is_absolute()) else (root / raw_dest)
                    resolved = cand.resolve(strict=False)
                    if not allow_pc and not resolved.is_relative_to(root.resolve(strict=False)):
                        raise ChatBrowserError("Caminho de screenshot fora do workspace.")
                    dest = resolved
                res = browser.screenshot(dest)
                if dest is not None:
                    self.begin_external_tracking()
                    self.sync_external_changes()
                detail = f"{res.get('bytes', 0)} bytes"
            else:
                raise ChatBrowserError("Ação de navegador inválida.")

            self.record_activity(
                act_id, kind="browser", title=act_title, target=target,
                status="done", detail=str(detail)[:180],
                duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "complete", "result": res}
        except InterruptedError:
            self.record_activity(
                act_id, kind="browser", title=act_title, target=target,
                status="error", duration_ms=int((monotonic() - act_start) * 1000),
            )
            raise
        except ChatBrowserError as exc:
            self.record_activity(
                act_id, kind="browser", title=act_title, target=target,
                status="blocked", detail=str(exc)[:180],
                duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "blocked", "message": str(exc)[:300]}
        except Exception as exc:
            self.record_activity(
                act_id, kind="browser", title=act_title, target=target,
                status="error", detail=str(exc)[:180],
                duration_ms=int((monotonic() - act_start) * 1000),
            )
            return {"status": "blocked", "message": "Não foi possível operar o navegador."}

    def decide(self, approval, allow):
        with self.wait:
            self.check()
            if (not self.pending or self.pending["id"] != approval or self.decision is not None
                    or type(allow) is not bool):
                raise ValueError("Esta solicitação não está mais aguardando sua decisão.")
            self.decision = allow
            self.wait.notify_all()
        return {"decided": True}

    def snapshot(self):
        with self.wait:
            return {
                "pending": self.pending,
                "changes": list(self.receipts),
                "commands": list(self.command_receipts),
                "activities": list(self.activities),
                "plan": [dict(row) for row in self.plan_entries],
                **({"plan_source":"model"} if self.plan_entries else {}),
            }

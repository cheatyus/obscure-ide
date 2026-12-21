"""Persistent local chat conversation storage outside opened project workspaces."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
import threading


DEFAULT_DIR = Path.home() / ".obscurecode"
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_MAX_SESSIONS = 60
_MAX_TURNS = 2000
_MAX_SESSION_BYTES = 48 * 1024 * 1024
_MAX_TEXT = 1024 * 1024
_MAX_DIFF_LINES = 240
_MAX_CMD_OUT = 12 * 1024
_SAFE_STATUSES = frozenset({"complete", "cancelled", "failed", "interrupted"})
_SAFE_FLOWS = frozenset({"plan", "apply-plan", "research", "advisor"})
_SAFE_PLAN_DECISIONS = frozenset({"approved", "rejected"})


def _harden(path: Path, *, mode: int):
    if os.name != "nt":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_str(value, limit: int = _MAX_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", "")
    return text[:limit] if len(text) > limit else text


def _clean_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return max(0, int(value))
    return default


def _sanitize_goal(raw):
    if not isinstance(raw,dict):
        return None
    text=_clean_str(raw.get("text"),1000).strip()
    provider=_clean_str(raw.get("providerId"),96)
    if not text or not provider:
        return None
    goal={"text":text,"providerId":provider,
          "sessionScope":_clean_str(raw.get("sessionScope"),240) or None,
          "workspaceId":_clean_str(raw.get("workspaceId"),120)}
    src=raw.get("mission")
    if not isinstance(src,dict) or not isinstance(src.get("steps"),list):
        return goal
    steps=[]
    seen=set()
    for row in src["steps"][:8]:
        if not isinstance(row,dict):
            continue
        ident=_clean_str(row.get("id"),64)
        title=_clean_str(row.get("text"),240).strip()
        if not ident or not title or ident in seen:
            continue
        seen.add(ident)
        evidence=_clean_str(row.get("evidence"),1000).strip()
        state=row.get("status")
        if state not in ("pending","running","done","blocked") or (state=="done" and not evidence):
            state="pending"
        steps.append({"id":ident,"text":title,"status":state,
                      "attempts":min(2,max(0,_clean_int(row.get("attempts")))),
                      **({"evidence":evidence} if evidence else {})})
    if steps:
        state=src.get("state")
        if all(row["status"]=="done" for row in steps):
            state="done"
        elif state not in ("paused","running","blocked"):
            state="paused"
        goal["mission"]={"state":state,"steps":steps}
    return goal


def _sanitize_workspace(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    out: dict = {}
    changes = []
    for item in (raw.get("changes") or [])[:40]:
        if not isinstance(item, dict):
            continue
        path = _clean_str(item.get("path"), 300)
        cid = _clean_str(item.get("id"), 100)
        if not path or not cid:
            continue
        row: dict = {
            "id": cid,
            "path": path,
            "added": _clean_int(item.get("added")),
            "removed": _clean_int(item.get("removed")),
        }
        action = item.get("action")
        if action in ("create", "update", "delete"):
            row["action"] = action
        if isinstance(item.get("before"), str):
            row["before"] = _clean_str(item["before"], 64 * 1024)
        if isinstance(item.get("after"), str):
            row["after"] = _clean_str(item["after"], 64 * 1024)
        if isinstance(item.get("diff"), list):
            row["diff"] = [_clean_str(line, 512) for line in item["diff"][:_MAX_DIFF_LINES] if isinstance(line, str)]
        if item.get("truncated") is True:
            row["truncated"] = True
        if item.get("binary") is True:
            row["binary"] = True
        changes.append(row)
    if changes:
        out["changes"] = changes

    commands = []
    for item in (raw.get("commands") or [])[:30]:
        if not isinstance(item, dict):
            continue
        cid = _clean_str(item.get("id"), 100)
        cmd = _clean_str(item.get("command"), 400)
        if not cid or not cmd:
            continue
        commands.append({
            "id": cid,
            "command": cmd,
            "cwd": _clean_str(item.get("cwd"), 300),
            "shell": _clean_str(item.get("shell"), 32),
            "exit_code": int(item["exit_code"]) if isinstance(item.get("exit_code"), int) and not isinstance(item.get("exit_code"), bool) else 0,
            "stdout": _clean_str(item.get("stdout"), _MAX_CMD_OUT),
            "stderr": _clean_str(item.get("stderr"), _MAX_CMD_OUT),
            "status": _clean_str(item.get("status"), 32) or "done",
        })
    if commands:
        out["commands"] = commands
    return out or None


def _sanitize_activities(raw) -> list[dict]:
    items = []
    for row in (raw if isinstance(raw,list) else [])[-120:]:
        if not isinstance(row, dict):
            continue
        aid = _clean_str(row.get("id"), 80)
        kind = _clean_str(row.get("kind"), 32)
        title = _clean_str(row.get("title"), 120)
        if not aid or not title:
            continue
        status = row.get("status")
        if status == "running":
            status = "error"
        elif status not in ("done", "pending", "blocked", "error"):
            status = "pending"
        cleaned: dict = {
            "id": aid,
            "kind": kind or "analyze",
            "title": title,
            "target": _clean_str(row.get("target"), 260),
            "status": status,
            "detail": _clean_str(row.get("detail"), 240),
        }
        if isinstance(row.get("started_ms"), (int, float)):
            cleaned["started_ms"] = max(0, int(row["started_ms"]))
        if isinstance(row.get("duration_ms"), (int, float)):
            cleaned["duration_ms"] = max(0, int(row["duration_ms"]))
        if isinstance(row.get("line_start"), int) and not isinstance(row.get("line_start"), bool):
            cleaned["line_start"] = max(0, row["line_start"])
        if isinstance(row.get("line_end"), int) and not isinstance(row.get("line_end"), bool):
            cleaned["line_end"] = max(0, row["line_end"])
        if isinstance(row.get("text"), str) and row["text"]:
            cleaned["text"] = _clean_str(row["text"], 8192)
        if isinstance(row.get("items"), list) and row["items"]:
            cleaned["items"] = [_clean_str(x, 120) for x in row["items"][:25] if isinstance(x, str)]
        if kind=="subagent":
            for key,limit in (("subagent_task",4000),("subagent_response",12000)):
                if isinstance(row.get(key),str):
                    cleaned[key]=_clean_str(row[key],limit)
            phase=row.get("subagent_progress")
            if phase in ("awaiting_approval","starting","responding","completed","interrupted","blocked","failed"):
                cleaned["subagent_progress"]=("interrupted" if phase in ("awaiting_approval","starting","responding") else phase)
        items.append(cleaned)
    return items


def _sanitize_plan(raw) -> list[dict]:
    items = []
    for row in (raw if isinstance(raw,list) else [])[:30]:
        if not isinstance(row, dict):
            continue
        content = _clean_str(row.get("content"), 240).strip()
        if not content:
            continue
        status = row.get("status")
        if status not in ("pending", "in_progress", "completed"):
            continue
        item={"content":content,"status":status}
        if isinstance(row.get("evidence"),str) and row["evidence"]:
            item["evidence"]=_clean_str(row["evidence"],220)
        items.append(item)
    return items


def _sanitize_turns(raw) -> list[dict]:
    turns = []
    for row in (raw or [])[:_MAX_TURNS]:
        if not isinstance(row, dict):
            continue
        tid = _clean_str(row.get("id"), 100)
        prompt = _clean_str(row.get("prompt"), 64 * 1024)
        if not tid or not prompt.strip():
            continue
        status = row.get("status")
        if status == "running":
            status = "cancelled"
        elif status not in _SAFE_STATUSES:
            status = "complete"
        turn: dict = {
            "id": tid,
            "prompt": prompt,
            "response": _clean_str(row.get("response"), _MAX_TEXT),
            "status": status,
            "provider": _clean_str(row.get("provider"), 64),
            "model": _clean_str(row.get("model"), 160),
        }
        for key, size in (("providerId",64),("providerLabel",120),("modelLabel",160),
                          ("agentId",160),("workspaceId",140)):
            if isinstance(row.get(key), str):
                turn[key]=_clean_str(row[key],size)
        if "sessionScope" in row and (row["sessionScope"] is None or isinstance(row["sessionScope"],str)):
            turn["sessionScope"] = None if row["sessionScope"] is None else _clean_str(row["sessionScope"],180)
        # Saved flow/decision and the origin ID are historical metadata.
        # Live grants and approval capabilities stay in memory.
        flow = row.get("flow")
        if isinstance(flow, str) and flow in _SAFE_FLOWS:
            turn["flow"] = flow
        approval_id = row.get("sourcePlanId")
        if turn.get("flow")=="apply-plan" and isinstance(approval_id,str) and _SESSION_ID_RE.fullmatch(approval_id):
            turn["sourcePlanId"]=approval_id
        plan_decision = row.get("planDecision")
        if flow == "plan" and status == "complete" and isinstance(plan_decision, str) and plan_decision in _SAFE_PLAN_DECISIONS:
            turn["planDecision"] = plan_decision

        if isinstance(row.get("message"), str) and row["message"]:
            turn["message"] = _clean_str(row["message"], 3000)
        if isinstance(row.get("thinking"), str) and row["thinking"]:
            turn["thinking"] = _clean_str(row["thinking"], 128 * 1024)
        if isinstance(row.get("elapsedMs"), (int, float)):
            turn["elapsedMs"] = max(0, int(row["elapsedMs"]))
        if isinstance(row.get("createdAt"), (int, float)) and not isinstance(row.get("createdAt"), bool):
            turn["createdAt"] = max(0, int(row["createdAt"]))
        if row.get("feedback") in ("up", "down"):
            turn["feedback"] = row["feedback"]
        if row.get("excluded") is True:
            turn["excluded"] = True
        if row.get("clipped") is True:
            turn["clipped"] = True
        if isinstance(row.get("reasoning"), str) and row["reasoning"]:
            turn["reasoning"] = _clean_str(row["reasoning"], 32)
        if isinstance(row.get("serviceTier"), str) and row["serviceTier"]:
            turn["serviceTier"] = _clean_str(row["serviceTier"], 32)
        if isinstance(row.get("workspaceMode"), str) and row["workspaceMode"]:
            turn["workspaceMode"] = _clean_str(row["workspaceMode"], 32)
        if isinstance(row.get("agent"), str) and row["agent"]:
            turn["agent"] = _clean_str(row["agent"], 120)
        if isinstance(row.get("skills"), list):
            turn["skills"] = [_clean_str(s, 120) for s in row["skills"][:16] if isinstance(s, str)]
        if isinstance(row.get("attachments"), list):
            turn["attachments"] = [_clean_str(a, 160) for a in row["attachments"][:16] if isinstance(a, str)]
        ws = _sanitize_workspace(row.get("workspace"))
        if ws:
            turn["workspace"] = ws
        acts = _sanitize_activities(row.get("activities"))
        if acts:
            turn["activities"] = acts
        plan = _sanitize_plan(row.get("plan"))
        if plan and row.get("planSource")=="model":
            turn["plan"] = plan
            turn["planSource"] = "model"
        turns.append(turn)
    return turns


class ChatSessionsStore:
    """Thread-safe atomic storage for persistent chat conversations."""

    def __init__(self, directory: Path | None = None):
        base = Path(directory) if directory else DEFAULT_DIR
        self.root = base / "chats"
        self._lock = threading.Lock()

    def _file_for(self, session_id: str) -> Path:
        if not isinstance(session_id, str) or not _SESSION_ID_RE.fullmatch(session_id):
            raise ValueError("Identificador de conversa inválido.")
        target = (self.root / f"{session_id}.json").resolve(strict=False)
        if target.parent != self.root.resolve(strict=False):
            raise ValueError("Caminho de conversa inválido.")
        return target

    @staticmethod
    def _summary(data: dict) -> dict:
        turns = data.get("turns") if isinstance(data.get("turns"), list) else []
        preview = ""
        if turns and isinstance(turns[-1], dict):
            preview = _clean_str(turns[-1].get("prompt") or turns[-1].get("response") or "", 120).replace("\n", " ").strip()
        return {
            "id": data["id"],
            "title": data["title"],
            "workspaceId": data.get("workspaceId") or "",
            "workspaceName": data.get("workspaceName") or "",
            "provider": data.get("provider") or "",
            "model": data.get("model") or "",
            "createdAt": data.get("createdAt") or "",
            "updatedAt": data.get("updatedAt") or "",
            "turnCount": len(turns),
            "preview": preview,
        }

    def list(self) -> list[dict]:
        with self._lock:
            if not self.root.is_dir():
                return []
            rows: list[dict] = []
            for path in self.root.glob("*.json"):
                if not _SESSION_ID_RE.fullmatch(path.stem):
                    continue
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    continue
                if isinstance(raw, dict) and isinstance(raw.get("id"), str) and isinstance(raw.get("title"), str):
                    rows.append(self._summary(raw))
            rows.sort(key=lambda r: (r.get("updatedAt") or "", r.get("createdAt") or ""), reverse=True)
            return rows[:_MAX_SESSIONS]

    def get(self, session_id: str) -> dict:
        path = self._file_for(session_id)
        with self._lock:
            if not path.is_file():
                raise ValueError("Conversa salva não encontrada.")
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ValueError("Não foi possível ler a conversa salva.") from exc
        if not isinstance(raw, dict):
            raise ValueError("Conversa salva corrompida.")
        return {
            "id": session_id,
            "title": _clean_str(raw.get("title"), 120) or "Conversa",
            "workspaceId": _clean_str(raw.get("workspaceId"), 120),
            "workspaceName": _clean_str(raw.get("workspaceName"), 120),
            "provider": _clean_str(raw.get("provider"), 64),
            "model": _clean_str(raw.get("model"), 160),
            "createdAt": _clean_str(raw.get("createdAt"), 64) or _now_iso(),
            "updatedAt": _clean_str(raw.get("updatedAt"), 64) or _now_iso(),
            "turns": _sanitize_turns(raw.get("turns")),
            "goal": _sanitize_goal(raw.get("goal")),
        }

    def save(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("Dados de conversa inválidos.")
        sid = payload.get("id")
        if not isinstance(sid, str) or not _SESSION_ID_RE.fullmatch(sid):
            raise ValueError("Identificador de conversa inválido.")
        if not isinstance(payload.get("turns"), list) or len(payload["turns"])>_MAX_TURNS:
            raise ValueError("A conversa atingiu o limite de armazenamento; o histórico já salvo foi preservado.")
        turns = _sanitize_turns(payload["turns"])
        goal = _sanitize_goal(payload.get("goal"))
        last_turn=turns[-1] if turns else {}
        raw_title = _clean_str(payload.get("title"), 120).strip()
        if not raw_title:
            first = turns[0]["prompt"] if turns else goal["text"] if goal else ""
            first_prompt = first.strip().splitlines()[0] if first.strip() else "Conversa"
            raw_title = (first_prompt[:52] + ".") if len(first_prompt) > 52 else first_prompt
        now = _now_iso()
        path = self._file_for(sid)
        with self._lock:
            created = _clean_str(payload.get("createdAt"), 64)
            if not created and path.is_file():
                try:
                    existing = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(existing, dict) and isinstance(existing.get("createdAt"), str):
                        created = existing["createdAt"]
                except (OSError, UnicodeError, json.JSONDecodeError):
                    created = ""
            doc = {
                "id": sid,
                "title": raw_title,
                "workspaceId": _clean_str(payload.get("workspaceId"), 120),
                "workspaceName": _clean_str(payload.get("workspaceName"), 120),
                "provider": _clean_str(payload.get("provider") or last_turn.get("provider"), 64),
                "model": _clean_str(payload.get("model") or last_turn.get("model"), 160),
                "createdAt": created or now,
                "updatedAt": now,
                "turns": turns,
                "goal": goal,
            }
            encoded = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            # Trim large diff previews first if session payload approaches cap.
            if len(encoded) > _MAX_SESSION_BYTES:
                for t in doc["turns"]:
                    ws = t.get("workspace")
                    if isinstance(ws, dict):
                        for ch in ws.get("changes") or []:
                            if isinstance(ch, dict):
                                ch.pop("before", None)
                                ch.pop("after", None)
                                if isinstance(ch.get("diff"), list):
                                    ch["diff"] = ch["diff"][:60]
                                    ch["truncated"] = True
                encoded = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > _MAX_SESSION_BYTES:
                raise ValueError("A conversa excede o tamanho máximo para armazenamento.")
            self.root.mkdir(parents=True, exist_ok=True)
            _harden(self.root, mode=0o700)
            fd, tmp = tempfile.mkstemp(dir=self.root, prefix=f".{sid}.", suffix=".tmp")
            try:
                try:
                    with os.fdopen(fd, "wb", closefd=False) as handle:
                        handle.write(encoded)
                        handle.flush()
                        os.fsync(fd)
                finally:
                    os.close(fd)
                _harden(Path(tmp), mode=0o600)
                os.replace(tmp, path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            self._prune_locked()
            return self._summary(doc)

    def _prune_locked(self):
        items = []
        for path in self.root.glob("*.json"):
            if not _SESSION_ID_RE.fullmatch(path.stem):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                stamp = (raw.get("updatedAt") or raw.get("createdAt") or "") if isinstance(raw, dict) else ""
                items.append((stamp, path))
            except (OSError, UnicodeError, json.JSONDecodeError):
                items.append(("", path))
        if len(items) <= _MAX_SESSIONS:
            return
        items.sort(key=lambda pair: pair[0])
        for _, victim in items[: len(items) - _MAX_SESSIONS]:
            try:
                victim.unlink()
            except OSError:
                pass

    def delete(self, session_id: str) -> bool:
        path = self._file_for(session_id)
        with self._lock:
            if not path.is_file():
                return False
            path.unlink()
            return True

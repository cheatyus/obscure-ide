"""A single bounded workspace grant for a native chat turn."""
from __future__ import annotations
from threading import Condition
from time import monotonic

class WorkspaceRun:
    def __init__(self, broker, mode, valid):
        self.broker, self.mode, self.valid = broker, mode, valid
        self.wait = Condition()
        self.pending = None
        self.decision = None
        self.cancel = None
        self.started = monotonic()
        self.receipts = []
        self.known_changes = {row["id"] for row in broker.changes()}
        self.steps = 0

    def attach(self, cancel):
        self.cancel = cancel
        return self.call

    def check(self):
        if (self.cancel is None or self.cancel.is_set() or not self.valid()
                or monotonic() > self.started + 240):
            raise InterruptedError("Workspace grant expired")

    def call(self, action, args):
        self.check()
        if (action not in {"list", "read", "create", "update", "windows_version"}
                or not isinstance(args, dict) or set(args) - {"path", "text", "expected_hash"}):
            return {"status": "blocked", "message": "Operação fora do workspace."}
        self.steps += 1
        if self.steps > 6:
            return {"status": "blocked", "message": "Limite de ações atingido."}
        try:
            result = self.broker.request(self.mode, action, args.get("path", ""),
                text=args.get("text"), expected_hash=args.get("expected_hash"))
            if result.get("status") == "approval_required":
                aid = result["approval_id"]
                preview = self.broker.preview(aid)
                with self.wait:
                    self.pending = {"id": aid, "action": action, "path": args.get("path", ""),
                                    "preview": preview if isinstance(preview, dict) else {}}
                    self.decision = None
                    try:
                        until = monotonic() + 120
                        while self.decision is None and monotonic() < until:
                            self.check()
                            self.wait.wait(.25)
                        self.check()
                        if self.decision is True:
                            result = self.broker.approve(aid)
                        else:
                            return {"status": "blocked", "message": "A operação não foi aprovada."}
                    finally:
                        try:
                            self.broker.reject(aid)
                        except (ValueError,OSError,RuntimeError):
                            pass
                        self.pending = None
                        self.decision = None
            self.check()
            with self.wait:
                self.receipts = [row for row in self.broker.changes() if row["id"] not in self.known_changes]
            return result
        except InterruptedError:
            raise
        except ValueError:
            return {"status": "blocked", "message": "A operação foi bloqueada pelo workspace."}
        except (OSError, RuntimeError):
            return {"status": "blocked", "message": "Não foi possível concluir a operação com segurança."}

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
            return {"pending": self.pending, "changes": list(self.receipts)}

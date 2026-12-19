"""ChatGPT OAuth profile lifecycle. Native caller supplies secure storage and consent UI."""
from datetime import datetime
import time

try:
    from .siwc_oidc import SCOPE, SignInError, browser_authorization, verify_id_token
except ImportError:
    from siwc_oidc import SCOPE, SignInError, browser_authorization, verify_id_token


def _credentials(response, previous=None):
    previous = previous or {}
    kind = response.get("token_type")
    if not isinstance(kind, str) or kind.lower() != "bearer":
        raise SignInError("invalid_credentials")
    access = response.get("access_token")
    refresh = response.get("refresh_token", previous.get("refresh_token"))
    if any(not isinstance(value, str) or not value or len(value) > 65536 or not value.isascii()
           or any(ord(c) < 33 or ord(c) > 126 for c in value) for value in (access, refresh)):
        raise SignInError("invalid_credentials")
    seconds = response.get("expires_in")
    if type(seconds) not in (int, float) or not 0 < seconds <= 7 * 24 * 3600:
        raise SignInError("invalid_credentials")
    scopes = response.get("scope")
    if scopes is None and previous:
        granted = previous.get("scopes", [])
    elif not isinstance(scopes, str) or len(scopes) > 8192:
        raise SignInError("invalid_credentials")
    else:
        granted = scopes.split()
    if SCOPE not in granted:
        raise SignInError("sharing_required")
    earliest = response.get("earliest_refresh_at")
    if isinstance(earliest, str):
        try:
            earliest = datetime.fromisoformat(earliest.replace("Z", "+00:00"))
            earliest = earliest.timestamp() if earliest.tzinfo is not None else None
        except (ValueError, OverflowError, OSError):
            earliest = None
    if type(earliest) not in (int, float) or not 0 < earliest < 10**15:
        earliest = 0
    if earliest > 10**11:
        earliest /= 1000
    return {"access_token": access, "refresh_token": refresh, "scopes": granted,
            "expiry": time.time() + seconds, "earliest_refresh_at": earliest}


_TERMINAL_REFRESH = {"invalid_grant", "invalid_refresh_token", "token_expired",
                     "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}


def _clear_credentials(record, retain_identity=False):
    for key in ("refresh_token", "access_token", "scopes", "expiry", "earliest_refresh_at"):
        record.pop(key, None)
    if not retain_identity:
        record.pop("id_token", None)


class PlanSessions:
    """Each store transaction must hold a cross-process lock and atomically encrypt.

    store.transaction() is a context manager yielding a mutable private dict. It
    persists only successful writes; failures roll back. Never use the shared
    renderer-facing ChatConfig JSON as this store. A synthetic store may be
    provided for tests, but native production must use Windows DPAPI.
    """
    def __init__(self, store, transport, open_browser):
        self._store = store
        self._transport = transport
        self._open_browser = open_browser

    def status(self):
        with self._store.transaction() as state:
            active = state.get("active")
            rows = state.get("accounts", {})
            return {"active": active, "accounts": [
                {"id": key, "label": record["label"], "connected": "access_token" in record,
                 "signedIn": "id_token" in record, "sharingEnabled": SCOPE in record.get("scopes", ())}
                for key, record in rows.items()
            ]}

    def connect(self, account_id, cancel):
        if cancel.is_set():
            raise SignInError("cancelled")
        with self._store.transaction() as state:
            host = state["host_id"]
            previous = state.get("accounts", {}).get(account_id) if account_id else None
            if account_id and previous is None:
                raise SignInError("account_unknown")
            previous = dict(previous or {})
        fields, nonce = browser_authorization(
            host, open_browser=self._open_browser, cancel=cancel, client_id=previous.get("client_id"),
            id_token_hint=previous.get("id_token"),
            reconsent=bool(previous.get("id_token")) and SCOPE not in previous.get("scopes", ()),
        )
        if cancel.is_set():
            raise SignInError("cancelled")
        response = self._transport.exchange(fields)
        client_id = fields["client_id"]
        validated = verify_id_token(response.get("id_token"), client_id=client_id, nonce=nonce,
                                    jwks=self._transport.jwks(), subject=previous.get("subject"))
        scopes = response.get("scope")
        if not isinstance(scopes, str) or len(scopes) > 8192:
            raise SignInError("invalid_credentials")
        # A verified sign-in without plan consent is a valid saved registration,
        # not a provider usable for inference and not a reason to lose its ID.
        credentials = _credentials(response) if SCOPE in scopes.split() else {}
        private = {**credentials, "client_id": client_id, "subject": validated["sub"],
                   "id_token": response["id_token"]}
        if cancel.is_set():
            raise SignInError("cancelled")
        with self._store.transaction() as state:
            rows = state.setdefault("accounts", {})
            current = rows.get(client_id)
            if (current is not None and current["subject"] != private["subject"]
                    or (account_id and current != previous)
                    or (not account_id and current is not None)):
                raise SignInError("account_changed")
            email = validated.get("email")
            nickname = email if isinstance(email, str) and len(email) <= 120 else "ChatGPT"
            private["label"] = previous.get("label") or f"{nickname} ({client_id[-6:]})"
            rows[client_id] = private
            state["active"] = client_id
        return self.status()

    def _bearer(self, account_id=None):
        issue = None
        with self._store.transaction() as state:
            if account_id is not None and account_id != state.get("active"):
                raise SignInError("account_changed")
            record = state.get("accounts", {}).get(state.get("active"))
            if record is None or "refresh_token" not in record:
                raise SignInError("sign_in_required")
            now = time.time()
            if record["expiry"] < now + 60:
                if record.get("earliest_refresh_at", 0) > now:
                    if record["expiry"] <= now:
                        raise SignInError("refresh_not_available")
                else:
                    try:
                        reply = self._transport.refresh(record["client_id"], record["refresh_token"])
                        record.update(_credentials(reply, record))
                    except SignInError as error:
                        if str(error) not in _TERMINAL_REFRESH | {"sharing_required"}:
                            raise
                        _clear_credentials(record, retain_identity=str(error) == "sharing_required")
                        issue = "sharing_required" if str(error) == "sharing_required" else "reauth_required"
            bearer = record.get("access_token")
        if issue:
            raise SignInError(issue)
        return bearer

    def disconnect(self, account_id=None):
        confirmed = True
        with self._store.transaction() as state:
            account_id = account_id or state.get("active")
            record = state.get("accounts", {}).get(account_id)
            if record is not None:
                refresh = record.get("refresh_token")
                if refresh:
                    for delay in (0, 0.25, 0.5):
                        time.sleep(delay)
                        try:
                            confirmed = self._transport.revoke(record["client_id"], refresh)
                        except SignInError:
                            confirmed = False
                        if confirmed:
                            break
                _clear_credentials(record)
                if state.get("active") == account_id:
                    state["active"] = None
        return {"revoked": confirmed, **self.status()}

    def models(self, account_id=None):
        return self._transport.models(self._bearer(account_id))

    def stream(self, model, history, emit, cancel, account_id=None, *, reasoning_effort=None):
        if cancel.is_set():
            raise SignInError("cancelled")
        options = {} if reasoning_effort is None else {"reasoning_effort": reasoning_effort}
        return self._transport.stream(self._bearer(account_id), model, history, emit, cancel, **options)

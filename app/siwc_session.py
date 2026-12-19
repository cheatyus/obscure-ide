"""ChatGPT OAuth profile lifecycle. Native caller supplies secure storage and consent UI."""
from datetime import datetime
from hashlib import sha256
import threading
import time

try:
    from .siwc_oidc import SCOPE, SignInError, browser_authorization, verify_id_token
except ImportError:
    from siwc_oidc import SCOPE, SignInError, browser_authorization, verify_id_token


_CATALOG_TTL_SECONDS = 15 * 60


def _catalog_binding(account_id, bearer):
    # Never retain an access token in the metadata cache, or share capabilities
    # across credentials even for the same saved registration.
    return account_id, sha256(bearer.encode("ascii")).digest()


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
        self._catalog_lock = threading.Lock()
        self._catalog = None

    def _forget_catalog(self):
        with self._catalog_lock:
            self._catalog = None

    def status(self):
        with self._store.transaction() as state:
            active = state.get("active")
            rows = state.get("accounts", {})
            with self._catalog_lock:
                if self._catalog is not None:
                    binding, deadline, _models = self._catalog
                    token = rows.get(active, {}).get("access_token")
                    if not token or binding != _catalog_binding(active, token) or deadline <= time.monotonic():
                        self._catalog = None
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
        self._forget_catalog()
        return self.status()

    def _bearer(self, account_id=None, *, refresh=True):
        issue = None
        with self._store.transaction() as state:
            active = state.get("active")
            if account_id is not None and account_id != active:
                self._forget_catalog()
                raise SignInError("account_changed")
            record = state.get("accounts", {}).get(active)
            if record is None or "refresh_token" not in record:
                raise SignInError("sign_in_required")
            now = time.time()
            if not refresh and record["expiry"] <= now:
                self._forget_catalog()
                raise SignInError("model_catalog_stale")
            if refresh and record["expiry"] < now + 60:
                if record.get("earliest_refresh_at", 0) > now:
                    if record["expiry"] <= now:
                        raise SignInError("refresh_not_available")
                else:
                    try:
                        reply = self._transport.refresh(record["client_id"], record["refresh_token"])
                        record.update(_credentials(reply, record))
                        self._forget_catalog()
                    except SignInError as error:
                        if str(error) not in _TERMINAL_REFRESH | {"sharing_required"}:
                            raise
                        _clear_credentials(record, retain_identity=str(error) == "sharing_required")
                        self._forget_catalog()
                        issue = "sharing_required" if str(error) == "sharing_required" else "reauth_required"
            bearer = record.get("access_token")
        if issue:
            raise SignInError(issue)
        if not bearer:
            raise SignInError("sign_in_required")
        return active, bearer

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
        self._forget_catalog()
        return {"revoked": confirmed, **self.status()}

    def models(self, account_id=None):
        # A failed refresh must not leave an old cached capability usable.
        self._forget_catalog()
        active, bearer = self._bearer(account_id)
        rows = self._transport.models(bearer)
        if not isinstance(rows, list):
            raise SignInError("provider_reply_invalid")
        binding = _catalog_binding(active, bearer)
        if binding != _catalog_binding(*self._bearer(active, refresh=False)):
            raise SignInError("account_changed")
        capabilities = {
            row["id"]: (tuple(row.get("reasoningEfforts", ())), row.get("supportsFast") is True,
                        row.get("supportsWorkspaceTools") is True)
            for row in rows
        }
        with self._catalog_lock:
            self._catalog = binding, time.monotonic() + _CATALOG_TTL_SECONDS, capabilities
        return rows

    def _validate_catalog(self, binding, model, reasoning_effort, service_tier, *, workspace_tools=False):
        with self._catalog_lock:
            if self._catalog is None:
                raise SignInError("model_catalog_stale")
            cached_binding, deadline, models = self._catalog
            if cached_binding != binding or deadline <= time.monotonic():
                self._catalog = None
                raise SignInError("model_catalog_stale")
            item = models.get(model)
            if item is None:
                raise SignInError("model_not_in_catalog")
            efforts, fast, workspace = item
            if workspace_tools and not workspace:
                raise SignInError("workspace_tools_unavailable")
            if reasoning_effort is not None and reasoning_effort not in efforts:
                raise SignInError("unsupported_reasoning_effort")
            if service_tier is not None and (service_tier != "fast" or not fast):
                raise SignInError("unsupported_service_tier")

    def validate_options(self, model, account_id=None, *, reasoning_effort=None, service_tier=None):
        if reasoning_effort is not None or service_tier is not None:
            self._validate_catalog(_catalog_binding(*self._bearer(account_id, refresh=False)),
                                   model, reasoning_effort, service_tier)

    def validate_workspace(self, model, account_id=None):
        self._validate_catalog(_catalog_binding(*self._bearer(account_id, refresh=False)),
                               model, None, None, workspace_tools=True)

    def stream(self, model, history, emit, cancel, account_id=None, *, reasoning_effort=None, service_tier=None,
               workspace_handler=None):
        if cancel.is_set():
            raise SignInError("cancelled")
        active, bearer = self._bearer(account_id)
        options = {}
        if reasoning_effort is not None or service_tier is not None:
            # Recheck at the actual network boundary: a prepared request can
            # outlive the catalog, an account selection or an OAuth refresh.
            self._validate_catalog(_catalog_binding(active, bearer), model, reasoning_effort, service_tier)
            if reasoning_effort is not None:
                options["reasoning_effort"] = reasoning_effort
            if service_tier is not None:
                options["service_tier"] = service_tier
        if workspace_handler is not None:
            if not callable(workspace_handler):
                raise SignInError("workspace_tools_unavailable")
            binding = _catalog_binding(active, bearer)

            def guard():
                if cancel.is_set():
                    raise SignInError("cancelled")
                if binding != _catalog_binding(*self._bearer(active, refresh=False)):
                    raise SignInError("account_changed")
                self._validate_catalog(binding, model, reasoning_effort, service_tier, workspace_tools=True)

            guard()
            options.update(workspace_handler=workspace_handler, workspace_guard=guard)
        return self._transport.stream(bearer, model, history, emit, cancel, **options)

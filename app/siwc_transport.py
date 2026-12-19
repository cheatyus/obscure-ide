"""Official ChatGPT plan HTTP transport. No custom endpoints or paid fallback."""
from contextlib import contextmanager
import json
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

try:
    from .siwc_oidc import DISCOVERY, ISSUER, JWKS, RESOURCE, SCOPE, TOKEN, SignInError
    from .chat_workspace_tools import DOCUMENTED_FUNCTION_MODELS, stream_workspace, workspace_tools
except ImportError:
    from siwc_oidc import DISCOVERY, ISSUER, JWKS, RESOURCE, SCOPE, TOKEN, SignInError
    from chat_workspace_tools import DOCUMENTED_FUNCTION_MODELS, stream_workspace, workspace_tools


# Fixed efforts documented for this exact Responses model, not all Astra
# variants, account models, snapshots, or providers.
ASTRA_MODEL = "gpt-6.3-astra"
ASTRA_EFFORTS = ("low", "medium", "high", "xhigh", "max")
RESPONSES_EFFORTS = frozenset(("none", "minimal", "low", "medium", "high", "xhigh", "max"))


def _visible_model(m):
    if not isinstance(m, dict) or m.get("visibility") != "list":
        return None
    slug, name = m.get("slug"), m.get("display_name", "")
    if (not isinstance(slug, str) or not 1 <= len(slug) <= 160 or not slug.isprintable()
            or slug.strip() != slug or not isinstance(name, str)):
        return None
    model = {"id": slug, "label": name or slug}
    if "supported_reasoning_levels" in m:
        raw = m["supported_reasoning_levels"]
        efforts = [entry.get("effort") for entry in raw if isinstance(entry, dict)] if isinstance(raw, list) else []
        model["reasoningEfforts"] = list(dict.fromkeys(
            effort for effort in efforts if isinstance(effort, str) and effort in RESPONSES_EFFORTS))
    tiers = m.get("service_tiers")
    if isinstance(tiers, list) and any(
            isinstance(tier, dict) and tier.get("id") in ("priority", "fast") for tier in tiers):
        model["supportsFast"] = True
    if slug in DOCUMENTED_FUNCTION_MODELS:
        model["supportsWorkspaceTools"] = True
    return model


class _RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


_REVOKE = ISSUER + "/api/accounts/oauth/revoke"
_MODELS = RESOURCE + "/models"
_RESPONSES = RESOURCE + "/responses"
_ALLOWED = frozenset((DISCOVERY, JWKS, TOKEN, _REVOKE, _MODELS, _RESPONSES))
_LIMIT = 1024 * 1024
_KNOWN_REMOTE = frozenset(("invalid_grant", "access_denied", "subscription_sharing_usage_limit_exceeded",
                          "subscription_sharing_usage_unavailable", "subscription_sharing_user_not_eligible",
                          "subscription_sharing_user_unavailable", "subscription_sharing_unsupported_capability",
                          "subscription_sharing_route_not_supported", "chatpass_v2_scope_not_authorized",
                          "chatpass_v2_invalid_authorization_context", "subscription_sharing_invalid_user",
                          "invalid_client", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                          "refresh_token_invalidated", "refresh_token_reused"))


def _remote_error(value):
    if isinstance(value, dict):
        status = value.get("error", value.get("code"))
        if isinstance(status, dict):
            status = status.get("code")
        if isinstance(status, str) and status in _KNOWN_REMOTE:
            return status
    return "provider_error"


class PlanTransport:
    def __init__(self, *, opener=None):
        self._open = opener or build_opener(
            ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), _RejectRedirect(),
        ).open

    @contextmanager
    def _request(self, url, *, body=None, content_type=None, bearer=None, stream=False):
        if url not in _ALLOWED:
            raise SignInError("invalid_provider_endpoint")
        headers = {"Accept": "text/event-stream" if stream else "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        if bearer is not None:
            if (not isinstance(bearer, str) or not bearer or len(bearer) > 65536 or not bearer.isascii()
                    or any(ord(char) < 33 or ord(char) > 126 for char in bearer)):
                raise SignInError("invalid_credentials")
            headers["Authorization"] = "Bearer " + bearer
        try:
            with self._open(Request(url, body, headers), timeout=15) as response:
                yield response
        except HTTPError as error:
            try:
                raw = error.read(8192)
                if 300 <= error.code < 400:
                    raise SignInError("provider_redirect")
                decoded = json.loads(raw)
            except (OSError, UnicodeError, json.JSONDecodeError):
                decoded = None
            finally:
                error.close()
            code = _remote_error(decoded)
            if code == "provider_error" and url in (_MODELS, _RESPONSES):
                code = {401: "reauth_required", 403: "permission_denied", 503: "provider_temporarily_unavailable"}.get(error.code, code)
            raise SignInError(code) from None
        except (URLError, OSError):
            raise SignInError("provider_unreachable") from None

    def _json(self, url, **kwargs):
        with self._request(url, **kwargs) as response:
            data = response.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            raise SignInError("provider_reply_too_large")
        try:
            result = json.loads(data)
        except (UnicodeError, json.JSONDecodeError):
            raise SignInError("provider_reply_invalid") from None
        if not isinstance(result, dict):
            raise SignInError("provider_reply_invalid")
        return result

    def jwks(self):
        return self._json(JWKS)

    def exchange(self, fields):
        return self._form(TOKEN, fields)

    def refresh(self, client_id, refresh_token):
        return self._form(TOKEN, {"grant_type": "refresh_token", "client_id": client_id,
                                  "refresh_token": refresh_token, "resource": RESOURCE})

    def revoke(self, client_id, refresh_token):
        discovery = self._json(DISCOVERY)
        if discovery.get("issuer") != ISSUER or discovery.get("revocation_endpoint") != _REVOKE:
            raise SignInError("invalid_provider_endpoint")
        fields = {"token": refresh_token, "token_type_hint": "refresh_token", "client_id": client_id}
        with self._request(_REVOKE, body=urlencode(fields).encode("ascii"),
                           content_type="application/x-www-form-urlencoded") as response:
            return response.status == 200

    def _form(self, url, fields):
        return self._json(url, body=urlencode(fields).encode("ascii"),
                          content_type="application/x-www-form-urlencoded")

    def models(self, bearer):
        data = self._json(_MODELS, bearer=bearer).get("models")
        if not isinstance(data, list):
            raise SignInError("provider_reply_invalid")
        models = {}
        duplicates = set()
        for entry in data[:300]:
            row = _visible_model(entry)
            if row is None:
                continue
            ident = row["id"]
            if ident in models:
                duplicates.add(ident)
            else:
                models[ident] = row
        # Duplicated slugs are ambiguous for authorization, even if visible.
        return [row for ident, row in models.items() if ident not in duplicates][:256]

    def stream(self, bearer, model, history, emit, cancel, *, reasoning_effort=None, service_tier=None,
               workspace_handler=None, workspace_guard=None):
        if cancel.is_set():
            raise SignInError("cancelled")
        payload = {"model": model, "input": history, "store": False, "stream": True}
        if reasoning_effort is not None:
            if not isinstance(reasoning_effort, str) or reasoning_effort not in RESPONSES_EFFORTS:
                raise SignInError("unsupported_reasoning_effort")
            payload["reasoning"] = {"effort": reasoning_effort}
        if service_tier is not None:
            if service_tier != "fast":
                raise SignInError("unsupported_service_tier")
            payload["service_tier"] = "priority"
        if workspace_handler is not None:
            if model not in DOCUMENTED_FUNCTION_MODELS or not callable(workspace_guard):
                raise SignInError("workspace_tools_unavailable")

            def request_round(items, allow_tools, check):
                return self._stream_response(
                    bearer, {**payload, "input": items, "tools": workspace_tools(),
                             "parallel_tool_calls": False, "tool_choice": "auto" if allow_tools else "none"},
                    emit, cancel, check=check)

            return stream_workspace(history, request_round, cancel, workspace_handler, guard=workspace_guard)
        return self._stream_response(bearer, payload, emit, cancel)

    def _stream_response(self, bearer, payload, emit, cancel, *, check=None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > 128 * 1024:
            raise SignInError("bad_input")
        with self._request(_RESPONSES, body=body, content_type="application/json", bearer=bearer,
                           stream=True) as response:
            data = bytearray()
            output_bytes = 0
            while not cancel.is_set():
                if check is not None:
                    check()
                line = response.readline(_LIMIT + 1)
                if check is not None:
                    check()
                if not line:
                    break
                if len(line) > _LIMIT:
                    raise SignInError("provider_reply_too_large")
                line = line.rstrip(b"\r\n")
                if line.startswith(b"data:"):
                    data.extend(line[5:].removeprefix(b" ") + b"\n")
                    if len(data) > _LIMIT:
                        raise SignInError("provider_reply_too_large")
                elif not line and data:
                    try:
                        event = json.loads(data)
                    except (UnicodeError, json.JSONDecodeError):
                        raise SignInError("provider_reply_invalid") from None
                    data.clear()
                    if not isinstance(event, dict):
                        raise SignInError("provider_reply_invalid")
                    kind = event.get("type")
                    if kind == "response.completed":
                        if check is None:
                            return
                        result = event.get("response")
                        if not isinstance(result, dict) or not isinstance(result.get("output"), list):
                            raise SignInError("provider_reply_invalid")
                        return result["output"]
                    if kind in ("response.failed", "response.incomplete", "error"):
                        reply = event.get("response", event)
                        raise SignInError(_remote_error(reply))
                    if kind == "response.output_text.delta":
                        delta = event.get("delta")
                        if not isinstance(delta, str):
                            raise SignInError("provider_reply_invalid")
                        output_bytes += len(delta.encode("utf-8"))
                        if output_bytes > 128 * 1024:
                            raise SignInError("output_limit")
                        emit(delta)
        raise SignInError("cancelled" if cancel.is_set() else "response_incomplete")

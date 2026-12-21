"""Official ChatGPT plan HTTP transport. No custom endpoints or paid fallback."""
from contextlib import contextmanager
import http.client
import json
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

try:
    from .siwc_oidc import DISCOVERY, ISSUER, JWKS, RESOURCE, SCOPE, TOKEN, SignInError
    from .chat_workspace_tools import stream_workspace, workspace_tools
except ImportError:
    from siwc_oidc import DISCOVERY, ISSUER, JWKS, RESOURCE, SCOPE, TOKEN, SignInError
    from chat_workspace_tools import stream_workspace, workspace_tools


RESPONSES_EFFORTS = frozenset(("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent"))
_WIRE_EFFORT_MAP = {"ultra": "max", "persistent": "max"}
_EFFORT_MODE_INSTRUCTIONS = {
    "ultra": (
        "Ultra mode: apply maximum reasoning depth and verify every detail. "
        "When workspace tools are available on multi-part or exploratory tasks, delegate independent analysis or verification via workspace.spawn_subagent."
    ),
    "persistent": (
        "Persistent mode: work systematically through multi-step tasks without stopping prematurely until all requested changes are complete and verified."
    ),
}
_SPEED_MULTIPLIER = re.compile(r"\b(\d+(?:[.,]\d+)?x)\b", re.I)


def _fast_multiplier(tier):
    for field in ("description", "name"):
        text = tier.get(field)
        if not isinstance(text, str):
            continue
        match = _SPEED_MULTIPLIER.search(text)
        if match:
            return match.group(1).lower().replace(",", ".")
    return None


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
        filtered = list(dict.fromkeys(
            effort for effort in efforts if isinstance(effort, str) and effort in RESPONSES_EFFORTS))
        model["reasoningEfforts"] = filtered
        default_effort = m.get("default_reasoning_level")
        if isinstance(default_effort, str) and default_effort in filtered:
            model["defaultReasoningEffort"] = default_effort
    tiers = m.get("service_tiers")
    if isinstance(tiers, list):
        for tier in tiers:
            if isinstance(tier, dict) and tier.get("id") in ("priority", "fast"):
                model["supportsFast"] = True
                multiplier = _fast_multiplier(tier)
                if multiplier is not None:
                    model["fastMultiplier"] = multiplier
                break
    if m.get("supported_in_api") is not False and m.get("tool_mode") != "none":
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
        err = value.get("error")
        if isinstance(err, dict):
            if err.get("code") == "invalid_value" and err.get("param") == "reasoning.effort":
                return "unsupported_reasoning_effort"
            code = err.get("code")
        else:
            code = err if isinstance(err, str) else value.get("code")
        if isinstance(code, str) and code in _KNOWN_REMOTE:
            return code
    return "provider_error"


_INCOMPLETE_REASONS = {
    "max_output_tokens": "response_incomplete_limit",
    "content_filter": "response_incomplete_filtered",
}


def _incomplete_error(response):
    error = _remote_error(response)
    if error != "provider_error":
        return error
    details = response.get("incomplete_details") if isinstance(response,dict) else None
    reason = details.get("reason") if isinstance(details,dict) else None
    return _INCOMPLETE_REASONS.get(reason,"response_incomplete") if isinstance(reason,str) else "response_incomplete"


def _parse_rate_limit_headers(headers) -> dict | None:
    if not headers:
        return None
    low = {str(k).lower(): str(v).strip() for k, v in headers.items()}

    def _float_hdr(*keys):
        for k in keys:
            val = low.get(k)
            if val is not None:
                try:
                    return float(val)
                except ValueError:
                    pass
        return None

    def _window_entry(prefix: str, default_minutes: int, default_kind: str):
        used = _float_hdr(f"x-codex-{prefix}-used-percent")
        if used is None:
            return None
        used = round(max(0.0, min(100.0, used)), 1)
        remaining = round(100.0 - used, 1)
        mins = _float_hdr(f"x-codex-{prefix}-window-minutes")
        wmin = int(mins) if mins and mins > 0 else default_minutes
        kind = "5h" if wmin <= 360 else ("weekly" if wmin >= 6 * 24 * 60 else default_kind)
        reset_raw = low.get(f"x-codex-{prefix}-reset-at") or low.get(f"x-codex-{prefix}-resets-at")
        reset_iso = None
        if reset_raw:
            try:
                from datetime import datetime, timezone
                ts = float(reset_raw)
                reset_iso = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                reset_iso = reset_raw
        return {
            "id": f"chatgpt-{prefix}-{kind}",
            "window": kind,
            "group": "ChatGPT",
            "label": "5 horas" if kind == "5h" else ("Semanal" if kind == "weekly" else f"{wmin}m"),
            "usedPercent": used,
            "remainingPercent": remaining,
            "resetAt": reset_iso,
            "description": "",
        }

    windows = []
    p_win = _window_entry("primary", 300, "5h")
    if p_win is not None:
        windows.append(p_win)
    s_win = _window_entry("secondary", 10080, "weekly")
    if s_win is not None:
        windows.append(s_win)
    if not windows:
        return None
    return {
        "planType": low.get("x-codex-plan-type") or None,
        "windows": windows,
    }


class PlanTransport:
    def __init__(self, *, opener=None):
        self._open = opener or build_opener(
            ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), _RejectRedirect(),
        ).open
        self._last_rate_limits = None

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
            with self._open(Request(url, body, headers), timeout=300 if stream else 20) as response:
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
        except TimeoutError:
            raise SignInError("timeout") from None
        except http.client.HTTPException:
            raise SignInError("response_incomplete" if stream else "provider_reply_invalid") from None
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
               workspace_handler=None, workspace_guard=None, deep_research=False):
        if cancel.is_set():
            raise SignInError("cancelled")
        payload = {"model": model, "input": history, "store": False, "stream": True}
        if reasoning_effort is not None:
            if not isinstance(reasoning_effort, str) or reasoning_effort not in RESPONSES_EFFORTS:
                raise SignInError("unsupported_reasoning_effort")
            wire_effort = _WIRE_EFFORT_MAP.get(reasoning_effort, reasoning_effort)
            reasoning_cfg = {"effort": wire_effort}
            if callable(getattr(emit, "thinking", None)) and wire_effort != "none":
                reasoning_cfg["summary"] = "detailed"
            payload["reasoning"] = reasoning_cfg
            if reasoning_effort in _EFFORT_MODE_INSTRUCTIONS:
                payload["instructions"] = _EFFORT_MODE_INSTRUCTIONS[reasoning_effort]
        if service_tier is not None:
            if service_tier != "fast":
                raise SignInError("unsupported_service_tier")
            payload["service_tier"] = "priority"
        if deep_research:
            from time import monotonic
            from chat_research import MAX_RESEARCH_SECONDS, ResearchError, research_payload, research_report
            if workspace_handler is not None:
                raise SignInError("research_unavailable")
            try:
                question=history[-1]["content"] if history else ""
                research=research_payload("chatgpt-plan",model,question)
                deadline=monotonic()+MAX_RESEARCH_SECONDS
                def check_research():
                    if cancel.is_set():
                        raise SignInError("cancelled")
                    if monotonic()>deadline:
                        raise SignInError("research_timeout")
                # Do not stream a draft containing unverified claims before annotations arrive.
                items=self._stream_response(bearer,research,lambda _:None,cancel,check=check_research)
                text=research_report({"status":"completed","output":items}).markdown
                emit(text)
                return
            except ResearchError as exc:
                raise SignInError(getattr(exc,"code","research_no_evidence")) from None
        if workspace_handler is not None:
            if not callable(workspace_guard):
                raise SignInError("workspace_tools_unavailable")

            def request_round(items, allow_tools, check):
                return self._stream_response(
                    bearer, {**payload, "input": items, "tools": workspace_tools(),
                             "parallel_tool_calls": False, "tool_choice": "auto" if allow_tools else "none"},
                    emit, cancel, check=check)

            max_rounds = 80 if reasoning_effort == "persistent" else 40
            return stream_workspace(
                history, request_round, cancel, workspace_handler,
                guard=workspace_guard, allow_pc=bool(getattr(workspace_handler, "allow_pc", False)),
                max_requests=max_rounds,
            )
        return self._stream_response(bearer, payload, emit, cancel)

    def _stream_response(self, bearer, payload, emit, cancel, *, check=None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > 2 * 1024 * 1024:
            raise SignInError("bad_input")
        with self._request(_RESPONSES, body=body, content_type="application/json", bearer=bearer,
                           stream=True) as response:
            parsed_rl = _parse_rate_limit_headers(getattr(response, "headers", None))
            if parsed_rl is not None:
                self._last_rate_limits = parsed_rl
            data = bytearray()
            output_bytes = 0
            collected_items = []
            think = getattr(emit, "thinking", None)
            saw_reasoning_delta = False
            saw_event = False

            def emit_reasoning_item(item: dict) -> None:
                if not callable(think) or saw_reasoning_delta or item.get("type") != "reasoning":
                    return
                parts = []
                for field_name in ("summary", "content"):
                    entries = item.get(field_name)
                    if isinstance(entries, list):
                        for entry in entries:
                            if isinstance(entry, dict) and isinstance(entry.get("text"), str) and entry["text"]:
                                parts.append(entry["text"])
                if parts:
                    think("\n\n".join(parts) + "\n")

            while not cancel.is_set():
                if check is not None:
                    check()
                line = response.readline(_LIMIT + 1)
                if cancel.is_set():
                    raise SignInError("cancelled")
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
                    saw_event = True
                    kind = event.get("type")
                    if kind == "response.output_item.done":
                        item = event.get("item")
                        if isinstance(item, dict):
                            collected_items.append(item)
                            emit_reasoning_item(item)
                    elif kind == "response.completed":
                        result = event.get("response")
                        status = result.get("status") if isinstance(result,dict) else None
                        # An explicit negative status cannot commit a completed
                        # turn or dispatch tool items, even in a mislabelled event.
                        if status == "incomplete":
                            raise SignInError(_incomplete_error(result))
                        if status == "cancelled":
                            raise SignInError("response_cancelled")
                        if status == "failed":
                            raise SignInError(_remote_error(result))
                        if status not in (None,"completed"):
                            raise SignInError("provider_reply_invalid")
                        if not saw_reasoning_delta and callable(think):
                            if isinstance(result,dict) and isinstance(result.get("output"),list):
                                for out_item in result["output"]:
                                    if isinstance(out_item,dict):
                                        emit_reasoning_item(out_item)
                        if check is None:
                            return
                        if not isinstance(result, dict) or not isinstance(result.get("output"), list):
                            raise SignInError("provider_reply_invalid")
                        return result["output"] or collected_items
                    if kind == "response.incomplete":
                        raise SignInError(_incomplete_error(event.get("response",event)))
                    if kind in ("response.failed", "error"):
                        raise SignInError(_remote_error(event.get("response",event)))
                    if kind in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta",
                                "response.reasoning.delta", "response.reasoning_summary.delta"):
                        delta = event.get("delta")
                        if callable(think) and isinstance(delta, str) and delta:
                            saw_reasoning_delta = True
                            think(delta)
                    elif kind == "response.reasoning_summary_part.done":
                        if callable(think):
                            if saw_reasoning_delta:
                                think("\n\n")
                            else:
                                part = event.get("part")
                                if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"]:
                                    think(part["text"] + "\n\n")
                    elif kind in ("response.reasoning_summary_text.done", "response.reasoning_text.done"):
                        if callable(think) and not saw_reasoning_delta:
                            txt = event.get("text")
                            if isinstance(txt, str) and txt:
                                think(txt + "\n\n")
                    elif kind == "response.output_text.delta":
                        delta = event.get("delta")
                        if not isinstance(delta, str):
                            raise SignInError("provider_reply_invalid")
                        output_bytes += len(delta.encode("utf-8"))
                        if output_bytes > 1024 * 1024:
                            raise SignInError("output_limit")
                        emit(delta)
        if cancel.is_set():
            raise SignInError("cancelled")
        raise SignInError("response_incomplete" if saw_event else "response_incomplete_empty")

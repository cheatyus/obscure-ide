import io
import json
import threading
import unittest
from urllib.parse import parse_qs
from urllib.error import HTTPError

from app.siwc_oidc import ISSUER, RESOURCE, SignInError
from app.siwc_transport import PlanTransport


class FakeResponse(io.BytesIO):
    status = 200


class PlanTransportTest(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.responses = []
        self.transport = PlanTransport(opener=self.open)

    def open(self, request, timeout):
        self.seen.append((request.full_url, request.get_method(), dict(request.headers), request.data, timeout))
        reply = self.responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, dict):
            reply = json.dumps(reply).encode()
        return FakeResponse(reply)

    def test_models_visibility_and_fixed_origin(self):
        self.responses.append({"models": [{"slug":"fixture", "display_name":"Fixture", "visibility":"list"},
                                           {"slug":"hidden", "visibility":"internal"}]})
        self.assertEqual(self.transport.models("fixture-token"),
                         [{"id":"fixture","label":"Fixture","supportsWorkspaceTools":True}])
        self.assertEqual(self.seen[0][:3], (RESOURCE + "/models", "GET",
                                          {"Accept":"application/json","Authorization":"Bearer fixture-token"}))

    def test_refresh_uses_public_client_and_no_extra_scope(self):
        self.responses.append({"access_token":"fixture-token"})
        self.transport.refresh("oaiapp_fixture", "fixture-refresh")
        grant = parse_qs(self.seen[0][3].decode())
        self.assertEqual(grant, {"grant_type":["refresh_token"], "client_id":["oaiapp_fixture"],
                                 "refresh_token":["fixture-refresh"], "resource":[RESOURCE]})

    def test_discovery_cannot_redirect_revocation_secret(self):
        self.responses.append({"issuer":ISSUER,"revocation_endpoint":"https://example.test/revoke"})
        with self.assertRaisesRegex(SignInError, "invalid_provider_endpoint"):
            self.transport.revoke("oaiapp_fixture","fixture-refresh")
        self.assertEqual(len(self.seen),1)
        self.assertNotIn("fixture-refresh",repr(self.seen))

    def test_stream_requires_completion_and_never_stores(self):
        self.responses.extend([
            b'data: {"type":"response.output_text.delta","delta":"oi"}\n\ndata: {"type":"response.completed"}\n\n',
            b'data: {"type":"response.output_text.delta","delta":"oi"}\n\n',
        ])
        history = [{"role":"user","content":"oi"}]
        output = []
        self.transport.stream("fixture-token","fixture",history,output.append,threading.Event())
        self.assertEqual(output,["oi"])
        body = json.loads(self.seen[0][3])
        self.assertEqual(body,{"model":"fixture","input":history,"store":False,"stream":True})
        with self.assertRaisesRegex(SignInError,"response_incomplete"):
            self.transport.stream("fixture-token","fixture",history,output.append,threading.Event())

    def test_model_metadata_filters_exact_options_and_requires_authoritative_speed(self):
        def row(slug, **extras):
            return {"slug":slug, "visibility":"list", **extras}
        self.responses.append({"models":[
            row("gpt-6.3-astra", supported_in_api=True),
            row("gpt-6.3-astra-2026-12-15", tool_mode="none"),
            row("with_metadata", supported_reasoning_levels=[
                {"effort":"none"}, {"effort":"minimal"}, {"effort":"low"}, {"effort":"low"},
                {"effort":"light"}, {"effort":[]}, {"effort":"max"}, {}, "xhigh"],
                default_reasoning_level="low",
                service_tiers=[{"id":"priority"}, {"id":[]}, "fast"]),
            row("only_legacy_speed", additional_speed_tiers=["fast"]),
            row("explicit_speed_alias", service_tiers=[{"id":"fast", "description":"1.5x speed"}]),
            row("double_speed", service_tiers=[{"id":"priority", "description":"2x speed, increased usage"}]),
            row("duplicate", service_tiers=[{"id":"fast"}]), row("duplicate"),
        ]})
        self.assertEqual(self.transport.models("fixture-token"),[
            {"id":"gpt-6.3-astra", "label":"gpt-6.3-astra", "supportsWorkspaceTools":True},
            {"id":"gpt-6.3-astra-2026-12-15", "label":"gpt-6.3-astra-2026-12-15"},
            {"id":"with_metadata", "label":"with_metadata", "reasoningEfforts":["none","minimal","low","max"],
             "defaultReasoningEffort":"low", "supportsFast":True, "supportsWorkspaceTools":True},
            {"id":"only_legacy_speed", "label":"only_legacy_speed", "supportsWorkspaceTools":True},
            {"id":"explicit_speed_alias", "label":"explicit_speed_alias", "supportsFast":True,
             "fastMultiplier":"1.5x", "supportsWorkspaceTools":True},
            {"id":"double_speed", "label":"double_speed", "supportsFast":True,
             "fastMultiplier":"2x", "supportsWorkspaceTools":True},
        ])
        for explicit in ([], None, "high", [{"effort":"turbo"}]):
            self.responses.append({"models":[row("gpt-6.3-astra", supported_reasoning_levels=explicit)]})
            self.assertEqual(self.transport.models("fixture-token")[0]["reasoningEfforts"],[])

    def test_options_wire_only_for_explicit_supported_values(self):
        self.responses.append(b'data: {"type":"response.completed"}\n\n')
        self.transport.stream("fixture-token","model-from-catalog",[],lambda _: None,threading.Event(),
                              reasoning_effort="minimal",service_tier="fast")
        body = json.loads(self.seen[0][3])
        self.assertEqual(body["reasoning"],{"effort":"minimal"})
        self.assertEqual(body["service_tier"],"priority")
        self.assertIs(body["store"],False)
        self.assertNotIn("tools",body)
        with self.assertRaisesRegex(SignInError,"unsupported_reasoning_effort"):
            self.transport.stream("fixture-token","gpt-6.3-sol",[],lambda _: None,threading.Event(),
                                  reasoning_effort="light")
        with self.assertRaisesRegex(SignInError,"unsupported_service_tier"):
            self.transport.stream("fixture-token","gpt-6.3-sol",[],lambda _: None,threading.Event(),
                                  service_tier="ultrafast")
        self.assertEqual(len(self.seen),1)

    def test_stream_usage_limit_is_not_success(self):
        self.responses.append(b'data: {"type":"response.failed","response":{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}}\n\n')
        with self.assertRaisesRegex(SignInError,"subscription_sharing_usage_limit_exceeded"):
            self.transport.stream("fixture-token","fixture",[],lambda _: None,threading.Event())

    def test_catalog_admission_code_not_a_generic_login_failure(self):
        self.responses.append(HTTPError(
            RESOURCE + "/models",403,"forbidden",{},io.BytesIO(
                b'{"error":{"code":"subscription_sharing_user_not_eligible"}}')))
        with self.assertRaisesRegex(SignInError,"subscription_sharing_user_not_eligible"):
            self.transport.models("fixture-token")

    def test_http_redirect_does_not_repeat_with_bearer(self):
        self.responses.append(HTTPError(RESOURCE + "/models",302,"redirect",{},io.BytesIO(b"")))
        with self.assertRaisesRegex(SignInError,"provider_redirect"):
            self.transport.models("fixture-token")
        self.assertEqual(len(self.seen),1)

    def test_detailed_reasoning_summary_and_output_item_fallback(self):
        self.responses.append(
            b'data: {"type":"response.output_item.done","item":{"type":"reasoning","summary":[{"type":"summary_text","text":"Detailed step one."}]}}\n\n'
            b'data: {"type":"response.output_text.delta","delta":"Resposta"}\n\n'
            b'data: {"type":"response.completed","response":{"output":[]}}\n\n'
        )
        thoughts = []
        out = []
        def emit(t): out.append(t)
        emit.thinking = thoughts.append
        self.transport.stream("fixture-token","model-from-catalog",[],emit,threading.Event(),reasoning_effort="high")
        body = json.loads(self.seen[0][3])
        self.assertEqual(body["reasoning"],{"effort":"high","summary":"detailed"})
        self.assertIn("Detailed step one.", "".join(thoughts))
        self.assertEqual("".join(out), "Resposta")

    def test_parses_optional_rate_limit_headers_respecting_weekly_only_tiers(self):
        from app.siwc_transport import _parse_rate_limit_headers

        plus = _parse_rate_limit_headers({
            "x-codex-plan-type": "plus",
            "x-codex-primary-used-percent": "42",
            "x-codex-primary-window-minutes": "300",
            "x-codex-secondary-used-percent": "18.5",
            "x-codex-secondary-window-minutes": "10080",
        })
        self.assertEqual(plus["planType"], "plus")
        self.assertEqual([w["window"] for w in plus["windows"]], ["5h", "weekly"])
        self.assertEqual(plus["windows"][0]["usedPercent"], 42.0)

        pro = _parse_rate_limit_headers({
            "x-codex-plan-type": "pro",
            "x-codex-secondary-used-percent": "12",
            "x-codex-secondary-window-minutes": "10080",
        })
        self.assertEqual(pro["planType"], "pro")
        self.assertEqual([w["window"] for w in pro["windows"]], ["weekly"])
        self.assertIsNone(_parse_rate_limit_headers({"x-other": "1"}))

    def test_ultra_and_persistent_map_wire_effort_to_max_with_instructions(self):
        self.responses.extend([
            b'data: {"type":"response.output_text.delta","delta":"ultra ok"}\n\ndata: {"type":"response.completed"}\n\n',
            b'data: {"type":"response.output_text.delta","delta":"pers ok"}\n\ndata: {"type":"response.completed"}\n\n',
            HTTPError(RESOURCE + "/responses", 400, "bad", {}, io.BytesIO(
                b'{"error":{"code":"invalid_value","param":"reasoning.effort","message":"Invalid value"}}')),
        ])
        out_u = []
        self.transport.stream("fixture-token", "gpt-6.3-astra", [{"role": "user", "content": "oi"}],
                              out_u.append, threading.Event(), reasoning_effort="ultra")
        self.assertEqual("".join(out_u), "ultra ok")
        body_u = json.loads(self.seen[0][3])
        self.assertEqual(body_u["reasoning"], {"effort": "max"})
        self.assertIn("spawn_subagent", body_u["instructions"])

        out_p = []
        self.transport.stream("fixture-token", "gpt-6.3-astra", [{"role": "user", "content": "oi"}],
                              out_p.append, threading.Event(), reasoning_effort="persistent")
        self.assertEqual("".join(out_p), "pers ok")
        body_p = json.loads(self.seen[1][3])
        self.assertEqual(body_p["reasoning"], {"effort": "max"})
        self.assertIn("Persistent mode", body_p["instructions"])

        with self.assertRaisesRegex(SignInError, "unsupported_reasoning_effort"):
            self.transport.stream("fixture-token", "gpt-6.3-astra", [], lambda _: None, threading.Event(), reasoning_effort="high")


if __name__ == "__main__":
    unittest.main()

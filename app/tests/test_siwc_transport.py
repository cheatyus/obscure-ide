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
        self.assertEqual(self.transport.models("fixture-token"), [{"id":"fixture","label":"Fixture"}])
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
            row("gpt-6.3-astra"),
            row("gpt-6.3-astra-2026-12-15"),
            row("with_metadata", supported_reasoning_levels=[
                {"effort":"none"}, {"effort":"minimal"}, {"effort":"low"}, {"effort":"low"},
                {"effort":"light"}, {"effort":[]}, {"effort":"max"}, {}, "xhigh"],
                service_tiers=[{"id":"priority"}, {"id":[]}, "fast"]),
            row("only_legacy_speed", additional_speed_tiers=["fast"]),
            row("explicit_speed_alias", service_tiers=[{"id":"fast"}]),
            row("duplicate", service_tiers=[{"id":"fast"}]), row("duplicate"),
        ]})
        self.assertEqual(self.transport.models("fixture-token"),[
            {"id":"gpt-6.3-astra", "label":"gpt-6.3-astra", "reasoningEfforts":["low","medium","high","xhigh","max"]},
            {"id":"gpt-6.3-astra-2026-12-15", "label":"gpt-6.3-astra-2026-12-15"},
            {"id":"with_metadata", "label":"with_metadata", "reasoningEfforts":["none","minimal","low","max"], "supportsFast":True},
            {"id":"only_legacy_speed", "label":"only_legacy_speed"},
            {"id":"explicit_speed_alias", "label":"explicit_speed_alias", "supportsFast":True},
        ])
        for explicit in ([], None, "high", [{"effort":"ultra"}]):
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


if __name__ == "__main__":
    unittest.main()

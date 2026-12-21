import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

from app.siwc_session import PlanSessions, SignInError, SCOPE
from app.siwc_store import ProtectedPlanStore


class PlanSessionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        blobs = {}
        def testing_encryption(data, decrypt):
            if decrypt:
                return blobs[data]
            key = uuid.uuid4().bytes
            blobs[key] = data
            return key
        self.store = ProtectedPlanStore(self.directory, dpapi=testing_encryption)
        self.transport = Mock()
        self.transport.models.return_value = []
        self.sessions = PlanSessions(self.store, self.transport, Mock())
        browser = patch("app.siwc_session.browser_authorization")
        identity = patch("app.siwc_session.verify_id_token")
        self.browser = browser.start()
        self.identity = identity.start()
        self.addCleanup(browser.stop)
        self.addCleanup(identity.stop)

    def connect(self, client_id, *, scope=SCOPE + " resource.invoke"):
        self.browser.return_value = ({"client_id":client_id},"nonce")
        self.identity.return_value = {"sub":client_id,"email":"same@example.test"}
        self.transport.exchange.return_value = {
            "access_token":"protected-access-fixture","refresh_token":"protected-refresh-fixture",
            "id_token":"protected-id-fixture","scope":scope,"token_type":"Bearer","expires_in":3600}
        return self.sessions.connect(None, threading.Event())

    def test_same_email_registrations_separate_and_ciphertext_only(self):
        self.connect("oaiapp_a")
        status = self.connect("oaiapp_b")
        self.assertEqual(status["active"],"oaiapp_b")
        self.assertEqual([x["id"] for x in status["accounts"]], ["oaiapp_a","oaiapp_b"])
        self.assertNotEqual(*[x["label"] for x in status["accounts"]])
        self.assertNotIn(b"protected-", (self.directory / "chatgpt-plan.dpapi").read_bytes())
        self.assertNotIn("protected-", repr(status))

    def test_prepared_request_never_retargets_switched_account(self):
        self.connect("oaiapp_a")
        self.connect("oaiapp_b")
        with self.assertRaisesRegex(SignInError, "account_changed"):
            self.sessions.models("oaiapp_a")
        self.transport.models.assert_not_called()

    def test_verified_sign_in_without_sharing_keeps_registration_for_reauthorization(self):
        status = self.connect("oaiapp_b", scope="email")
        self.assertEqual(status["active"], "oaiapp_b")
        self.assertEqual(status["accounts"][0], {"id":"oaiapp_b", "label":"same@example.test (iapp_b)",
                                                  "signedIn":True, "sharingEnabled":False, "connected":False})
        with self.assertRaisesRegex(SignInError, "sign_in_required"):
            self.sessions.models("oaiapp_b")
        self.transport.models.assert_not_called()
        self.transport.exchange.return_value["scope"] = SCOPE
        status = self.sessions.connect("oaiapp_b", threading.Event())
        self.assertEqual(self.browser.call_args.kwargs["client_id"],"oaiapp_b")
        self.assertTrue(self.browser.call_args.kwargs["reconsent"])
        self.assertTrue(status["accounts"][0]["connected"])
        self.assertTrue(status["accounts"][0]["sharingEnabled"])

    def test_terminal_refresh_rejection_retains_registration_and_clears_credentials(self):
        self.connect("oaiapp_a")
        with self.store.transaction() as state:
            state["accounts"]["oaiapp_a"]["expiry"] = 1
        self.transport.refresh.side_effect = SignInError("refresh_token_expired")
        with self.assertRaisesRegex(SignInError, "reauth_required"):
            self.sessions.models("oaiapp_a")
        with self.store.transaction() as state:
            record = state["accounts"]["oaiapp_a"]
            self.assertEqual(record["client_id"], "oaiapp_a")
            self.assertNotIn("refresh_token", record)
        self.assertFalse(self.sessions.status()["accounts"][0]["connected"])

    def test_earliest_provider_refresh_is_respected(self):
        self.connect("oaiapp_a")
        with self.store.transaction() as state:
            record = state["accounts"]["oaiapp_a"]
            record["expiry"] = time.time() + 30
            record["earliest_refresh_at"] = time.time() + 20
        self.sessions.models("oaiapp_a")
        self.transport.refresh.assert_not_called()
        self.transport.models.assert_called_once_with("protected-access-fixture")

    def test_refresh_rotates_under_native_store(self):
        self.connect("oaiapp_a")
        with self.store.transaction() as state:
            state["accounts"]["oaiapp_a"]["expiry"] = 1
        self.transport.refresh.return_value = {"access_token":"new-access","refresh_token":"new-refresh",
                                                "token_type":"Bearer","expires_in":3600}
        self.sessions.models()
        self.transport.refresh.assert_called_once_with("oaiapp_a","protected-refresh-fixture")
        self.transport.models.assert_called_once_with("new-access")
        with self.store.transaction() as state:
            self.assertEqual(state["accounts"]["oaiapp_a"]["refresh_token"],"new-refresh")

    def test_revocation_failure_still_removes_local_account(self):
        self.connect("oaiapp_a")
        self.transport.revoke.return_value = False
        with patch("app.siwc_session.time.sleep"):
            status = self.sessions.disconnect()
        self.assertFalse(status["revoked"])
        self.assertEqual(self.transport.revoke.call_count,3)
        self.assertEqual(status["accounts"], [])
        self.assertIsNone(status["active"])
        with self.store.transaction() as state:
            self.assertNotIn("oaiapp_a", state["accounts"])
            self.assertIsNone(state["active"])

    def test_same_subject_sign_in_replaces_prior_registration_without_duplicates(self):
        self.browser.return_value = ({"client_id": "oaiapp_first"}, "nonce")
        self.identity.return_value = {"sub": "user-123", "email": "user@example.test"}
        self.transport.exchange.return_value = {
            "access_token": "protected-access-first", "refresh_token": "protected-refresh-first",
            "id_token": "protected-id-first", "scope": SCOPE + " resource.invoke",
            "token_type": "Bearer", "expires_in": 3600,
        }
        first = self.sessions.connect(None, threading.Event())
        self.assertEqual([x["id"] for x in first["accounts"]], ["oaiapp_first"])
        self.browser.return_value = ({"client_id": "oaiapp_second"}, "nonce")
        self.identity.return_value = {"sub": "user-123", "email": "user@example.test"}
        self.transport.exchange.return_value = {
            "access_token": "protected-access-second", "refresh_token": "protected-refresh-second",
            "id_token": "protected-id-second", "scope": SCOPE + " resource.invoke",
            "token_type": "Bearer", "expires_in": 3600,
        }
        second = self.sessions.connect(None, threading.Event())
        self.assertEqual([x["id"] for x in second["accounts"]], ["oaiapp_second"])
        self.assertEqual(second["active"], "oaiapp_second")
        self.transport.revoke.assert_called_once_with("oaiapp_first", "protected-refresh-first")

    def test_status_prunes_disconnected_duplicate_ghost_when_email_reconnected(self):
        self.connect("oaiapp_old")
        with self.store.transaction() as state:
            for key in ("refresh_token", "access_token", "scopes", "expiry", "earliest_refresh_at", "id_token"):
                state["accounts"]["oaiapp_old"].pop(key, None)
            state["active"] = None
        self.connect("oaiapp_new")
        status = self.sessions.status()
        self.assertEqual([x["id"] for x in status["accounts"]], ["oaiapp_new"])
        self.assertEqual(status["active"], "oaiapp_new")

    def test_options_apply_only_to_selected_account_and_loaded_exact_model(self):
        self.connect("oaiapp_a")
        self.transport.models.return_value = [
            {"id":"fixture", "label":"Fixture", "reasoningEfforts":["none","minimal","xhigh"], "supportsFast":True},
            {"id":"fixture-nospeed", "label":"Slow", "reasoningEfforts":["low"]},
        ]
        event, sink = threading.Event(), Mock()
        with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
            self.sessions.validate_options("fixture", "oaiapp_a", service_tier="fast")
        self.sessions.models("oaiapp_a")
        self.sessions.validate_options("fixture", "oaiapp_a", reasoning_effort="minimal", service_tier="fast")
        with self.assertRaisesRegex(SignInError,"model_not_in_catalog"):
            self.sessions.stream("fixture-by-prefix", [], sink, event, "oaiapp_a", reasoning_effort="none")
        with self.assertRaisesRegex(SignInError,"unsupported_reasoning_effort"):
            self.sessions.stream("fixture", [], sink, event, "oaiapp_a", reasoning_effort="low")
        with self.assertRaisesRegex(SignInError,"unsupported_service_tier"):
            self.sessions.stream("fixture-nospeed", [], sink, event, "oaiapp_a", service_tier="fast")
        self.transport.stream.assert_not_called()
        self.sessions.stream("fixture", [], sink, event, "oaiapp_a", reasoning_effort="minimal", service_tier="fast")
        self.transport.stream.assert_called_once_with("protected-access-fixture","fixture",[],sink,event,
                                                      reasoning_effort="minimal",service_tier="fast")
        self.connect("oaiapp_b")
        with self.assertRaisesRegex(SignInError,"account_changed"):
            self.sessions.stream("fixture", [], sink, event, "oaiapp_a", service_tier="fast")
        with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
            self.sessions.stream("fixture", [], sink, event, "oaiapp_b", service_tier="fast")
        self.assertEqual(self.transport.stream.call_count,1)
        self.sessions.stream("fixture", [], sink, event, "oaiapp_b")
        self.assertEqual(self.transport.stream.call_args.kwargs,{})

    def test_required_catalog_admits_text_only_default_and_rechecks_before_network(self):
        self.connect("oaiapp_a")
        self.transport.models.return_value=[{"id":"text-only","label":"Text-only","supportsWorkspaceTools":False}]
        self.sessions.models("oaiapp_a")
        self.sessions.validate_catalog_model("text-only","oaiapp_a")
        with self.assertRaisesRegex(SignInError,"workspace_tools_unavailable"):
            self.sessions.validate_workspace("text-only","oaiapp_a")
        stop,sink=threading.Event(),Mock()
        self.sessions.stream("text-only",[],sink,stop,"oaiapp_a",catalog_required=True)
        self.transport.stream.assert_called_once_with("protected-access-fixture","text-only",[],sink,stop)
        self.transport.stream.reset_mock()
        with self.assertRaisesRegex(SignInError,"model_not_in_catalog"):
            self.sessions.stream("model-not-listed",[],sink,stop,"oaiapp_a",catalog_required=True)
        # Simulate token rotation after preparation; never reuse the stale listing
        # to send an otherwise unspecified-effort direct inference request.
        with self.store.transaction() as state:
            record=state["accounts"]["oaiapp_a"]
            record["expiry"]=1
        self.transport.refresh.return_value={"access_token":"rotated","refresh_token":"rotated-refresh",
                                             "token_type":"Bearer","expires_in":3600}
        with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
            self.sessions.stream("text-only",[],sink,stop,"oaiapp_a",catalog_required=True)
        self.transport.stream.assert_not_called()

    def test_option_refresh_failure_expiry_and_token_change_fail_closed(self):
        self.connect("oaiapp_a")
        self.transport.models.return_value = [{"id":"fixture", "label":"Fixture", "supportsFast":True}]
        event, sink = threading.Event(), Mock()
        self.sessions.models("oaiapp_a")
        with patch("app.siwc_session.time.monotonic", return_value=time.monotonic()+901):
            with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
                self.sessions.stream("fixture", [], sink, event, "oaiapp_a", service_tier="fast")
        self.sessions.models("oaiapp_a")
        self.transport.models.side_effect=SignInError("permission_denied")
        with self.assertRaisesRegex(SignInError,"permission_denied"):
            self.sessions.models("oaiapp_a")
        with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
            self.sessions.stream("fixture", [], sink, event, "oaiapp_a", service_tier="fast")
        self.transport.models.side_effect=None
        self.sessions.models("oaiapp_a")
        self.sessions.validate_options("fixture", "oaiapp_a", service_tier="fast")
        with self.store.transaction() as state:
            state["accounts"]["oaiapp_a"]["expiry"] = 1
        self.transport.refresh.return_value = {"access_token":"rotated","refresh_token":"rotated-refresh",
                                                "token_type":"Bearer","expires_in":3600}
        with self.assertRaisesRegex(SignInError,"model_catalog_stale"):
            self.sessions.stream("fixture", [], sink, event, "oaiapp_a", service_tier="fast")
        self.transport.stream.assert_not_called()

    def test_store_rolls_back_failed_edit(self):
        self.sessions.status()
        with self.assertRaises(ValueError), self.store.transaction() as state:
            state["active"] = "broken"
            raise ValueError()
        self.assertIsNone(self.sessions.status()["active"])

    def test_usage_reports_api_unavailable_without_rate_limit_headers(self):
        disconn = self.sessions.usage()
        self.assertFalse(disconn["supported"])
        self.assertEqual(disconn["reason"], "disconnected")
        self.connect("oaiapp_a")
        unavail = self.sessions.usage()
        self.assertFalse(unavail["supported"])
        self.assertEqual(unavail["reason"], "api_unavailable")


if __name__ == "__main__":
    unittest.main()

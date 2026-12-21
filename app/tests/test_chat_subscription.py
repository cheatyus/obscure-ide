import threading
from pathlib import Path
import unittest
from unittest.mock import Mock

from agent_chat import ChatHub
from chat_subscription import SubscriptionAdapter, SubscriptionError
from siwc_oidc import SignInError


class ChatSubscriptionTest(unittest.TestCase):
    def test_unsupported_is_local_and_never_attempts_login(self):
        adapter = SubscriptionAdapter()
        self.assertFalse(adapter.status()["supported"])
        self.assertFalse(adapter.probe()["available"])
        with self.assertRaisesRegex(SubscriptionError, "não oferece"):
            adapter.connect()

    def test_signed_in_plan_is_separate_from_openai_api(self):
        s = Mock()
        s.status.return_value = {"active": "oaiapp_mock",
                                 "accounts": [{"id":"oaiapp_mock", "label":"ChatGPT", "connected":True}]}
        adapter = SubscriptionAdapter(s)
        config = Mock(directory=Path('/nonexistent-synthetic-directory'))
        config.read.return_value = {"providers": []}
        chat = ChatHub(config=config, adapters={}, subscription=adapter)
        by_id = {row["id"]:row for row in chat.providers()}
        self.assertNotIn("openai", by_id)
        self.assertNotIn("anthropic", by_id)
        self.assertNotIn("claude-code", by_id)
        self.assertTrue(by_id["chatgpt-plan"]["available"])
        s.connect.assert_not_called()
        s.models.assert_not_called()
        s.stream.side_effect = lambda model, turns, emit, signal, account_id: emit(turns[0]["content"])
        output = []
        adapter.bound().stream([{"role":"user","text":"oi"}],"fixture",output.append,threading.Event())
        self.assertEqual(output,["oi"])
        s.stream.assert_called_once()
        self.assertEqual(s.stream.call_args.args[-1], "oaiapp_mock")

    def test_plan_metadata_and_explicit_selection_are_scoped_to_bound_plan(self):
        sessions = Mock()
        sessions.status.return_value = {"active":"oaiapp_mock",
                    "accounts":[{"id":"oaiapp_mock", "label":"ChatGPT", "connected":True}]}
        astra = {"id":"gpt-6.3-astra","label":"Astra","reasoningEfforts":["none","xhigh"],"supportsFast":True}
        snapshot = {"id":"gpt-6.3-astra-2026-12-15","label":"Astra snapshot"}
        def validate(model, account_id, *, reasoning_effort=None, service_tier=None):
            if model != astra["id"] or reasoning_effort not in (None,*astra["reasoningEfforts"]):
                raise SignInError("unsupported_reasoning_effort")
            if service_tier is not None and service_tier!="fast":
                raise SignInError("unsupported_service_tier")
        sessions.validate_options.side_effect=validate
        sessions.models.return_value = [astra, snapshot]
        config = Mock(directory=Path("/nonexistent-synthetic-directory"))
        config.read.return_value = {"providers":[]}
        paid = Mock()
        paid.probe.return_value = {"available":True}
        paid.models.return_value = [astra]
        chat = ChatHub(config=config,adapters={"openai":paid},subscription=SubscriptionAdapter(sessions))
        self.assertEqual(chat.models("chatgpt-plan"),[astra,snapshot])
        self.assertEqual(chat.models("openai"),[{"id":astra["id"],"label":astra["label"]}])
        history = [{"role":"user","text":"Oi"}]
        plan = chat.plan("chatgpt-plan",astra["id"],history,expected_scope="oaiapp_mock",
                         reasoning_effort="xhigh",service_tier="fast")
        self.assertEqual((plan.reasoning_effort,plan.service_tier),("xhigh","fast"))
        sessions.validate_options.assert_called_once_with(astra["id"],"oaiapp_mock",
                                                          reasoning_effort="xhigh",service_tier="fast")
        with self.assertRaises(SubscriptionError):
            chat.plan("chatgpt-plan",astra["id"],history,expected_scope="unrelated",service_tier="fast")
        with self.assertRaises(ValueError):
            chat.plan("chatgpt-plan",astra["id"],history,service_tier="fast")
        with self.assertRaises(ValueError):
            chat.plan("openai",astra["id"],history,service_tier="fast")
        for provider, model, effort in [("openai",astra["id"],"xhigh"),("chatgpt-plan",snapshot["id"],"high"),
                                       ("chatgpt-plan",astra["id"],"auto"),("chatgpt-plan",astra["id"],["high"])]:
            with self.subTest(model=model,effort=effort), self.assertRaisesRegex(ValueError,"esforço"):
                chat.plan(provider,model,history,expected_scope="oaiapp_mock",reasoning_effort=effort)

    def test_connect_can_be_cancelled_without_another_sign_in(self):
        s = Mock()
        pending = threading.Event()
        s.status.return_value = {"active":None,"accounts":[]}
        def connect(account, flag):
            self.assertIsNone(account)
            pending.set()
            flag.wait(timeout=2)
        s.connect.side_effect = connect
        adapter = SubscriptionAdapter(s)
        worker = threading.Thread(target=adapter.connect)
        worker.start()
        self.assertTrue(pending.wait(timeout=2))
        self.assertTrue(adapter.status()["connecting"])
        with self.assertRaisesRegex(SubscriptionError,"em andamento"):
            adapter.connect()
        self.assertTrue(adapter.cancel())
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(adapter.status()["connecting"])

    def test_stream_error_codes_and_timeout_map_to_specific_messages(self):
        from agent_chat import public_error

        sessions = Mock()
        for code in ("output_limit", "bad_input", "provider_reply_too_large", "provider_reply_invalid", "response_incomplete"):
            sessions.status.side_effect = SignInError(code)
            adapter = SubscriptionAdapter(sessions)
            with self.assertRaises(SubscriptionError) as cm:
                adapter.status()
            self.assertNotIn("Confira modelo, acesso e conexão.", public_error(cm.exception))
        sessions.status.side_effect = TimeoutError("socket stall")
        adapter = SubscriptionAdapter(sessions)
        with self.assertRaises(SubscriptionError) as cm:
            adapter.status()
        self.assertEqual(cm.exception.code, "timeout")
        self.assertEqual(public_error(cm.exception), "O provedor demorou para responder.")


if __name__ == "__main__":
    unittest.main()

import threading
from pathlib import Path
import unittest
from unittest.mock import Mock

from agent_chat import ChatHub
from chat_subscription import SubscriptionAdapter, SubscriptionError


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
        self.assertFalse(by_id["openai"]["available"])
        self.assertTrue(by_id["chatgpt-plan"]["available"])
        s.connect.assert_not_called()
        s.models.assert_not_called()
        s.stream.side_effect = lambda model, turns, emit, signal, account_id: emit(turns[0]["content"])
        output = []
        adapter.bound().stream([{"role":"user","text":"oi"}],"fixture",output.append,threading.Event())
        self.assertEqual(output,["oi"])
        s.stream.assert_called_once()
        self.assertEqual(s.stream.call_args.args[-1], "oaiapp_mock")

    def test_effort_catalog_and_validation_only_for_exact_plan_astra(self):
        sessions = Mock()
        sessions.status.return_value = {"active":"oaiapp_mock",
                    "accounts":[{"id":"oaiapp_mock", "label":"ChatGPT", "connected":True}]}
        astra = {"id":"gpt-6.3-astra","label":"Astra"}
        snapshot = {"id":"gpt-6.3-astra-2026-12-15","label":"Astra snapshot"}
        sessions.models.return_value = [astra, snapshot]
        config = Mock(directory=Path("/nonexistent-synthetic-directory"))
        config.read.return_value = {"providers":[]}
        paid = Mock()
        paid.probe.return_value = {"available":True}
        paid.models.return_value = [astra]
        chat = ChatHub(config=config,adapters={"openai":paid},subscription=SubscriptionAdapter(sessions))
        self.assertEqual(chat.models("chatgpt-plan"),[dict(astra,reasoningEfforts=["low","medium","high","xhigh","max"]),snapshot])
        self.assertEqual(chat.models("openai"),[astra])
        history = [{"role":"user","text":"Oi"}]
        plan = chat.plan("chatgpt-plan",astra["id"],history,reasoning_effort="xhigh")
        self.assertEqual(plan.reasoning_effort,"xhigh")
        for provider, model, effort in [("openai",astra["id"],"xhigh"),("chatgpt-plan",snapshot["id"],"high"),
                                       ("chatgpt-plan",astra["id"],"auto"),("chatgpt-plan",astra["id"],["high"])]:
            with self.subTest(model=model,effort=effort), self.assertRaisesRegex(ValueError,"esforço"):
                chat.plan(provider,model,history,reasoning_effort=effort)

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


if __name__ == "__main__":
    unittest.main()

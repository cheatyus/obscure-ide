"""Offline model-catalog admission tests for concurrent native calls."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from agent_chat import ChatHub
from chat_subscription import SubscriptionError


class PlanCatalogFlightTests(unittest.TestCase):
    def setUp(self):
        fixture=tempfile.TemporaryDirectory(prefix="Obscure-plan-catalog-")
        self.addCleanup(fixture.cleanup)
        self.config=Mock(directory=Path(fixture.name))
        self.config.read.return_value={"providers":[]}
        self.sub=Mock()
        self.a=Mock(_account_id="alpha")
        self.b=Mock(_account_id="bravo")
        self.a.models.return_value=[{"id":"alpha-text","label":"Alpha","reasoningEfforts":["none"]}]
        self.b.models.return_value=[{"id":"bravo-text","label":"Bravo"}]
        self.active="alpha"
        def bound(scope=None):
            scope=scope or self.active
            if scope!=self.active:
                raise SubscriptionError("account_changed")
            return {"alpha":self.a,"bravo":self.b}[scope]
        self.sub.bound.side_effect=bound
        self.hub=ChatHub(config=self.config,adapters={},subscription=self.sub,
                         codex=Mock(),antigravity=Mock(),voice=Mock())

    def launch(self,fn):
        outcome=[]
        def work():
            try:
                outcome.append(fn())
            except Exception as exc:
                outcome.append(exc)
        worker=threading.Thread(target=work,daemon=True)
        worker.start()
        return worker,outcome

    def stop_after(self, function, value):
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def wait(*_):
            entered.set()
            if not release.wait(2):
                raise TimeoutError()
            if isinstance(value,Exception):
                raise value
            return value
        function.side_effect=wait
        return entered,release

    def joined(self, leader, waiter, release):
        release.set()
        for job in (leader,waiter):
            job.join(2)
            self.assertFalse(job.is_alive())

    def test_parallel_picker_and_access_restore_share_exact_account_request(self):
        started, release=self.stop_after(self.a.models,self.a.models.return_value)
        joins=threading.Event()
        join=self.hub._join_plan_catalog
        def observed(scope,flight):
            joins.set()
            return join(scope,flight)
        with patch.object(self.hub,"_join_plan_catalog",side_effect=observed):
            leader,a=self.launch(lambda:self.hub.models("chatgpt-plan","alpha",reuse_fresh=True))
            self.assertTrue(started.wait(2))
            follower,b=self.launch(lambda:self.hub.models("chatgpt-plan","alpha"))
            self.assertTrue(joins.wait(2))
            self.joined(leader,follower,release)
        self.assertEqual(a,b)
        self.assertEqual(a[0][0]["id"],"alpha-text")
        self.a.models.assert_called_once()
        self.a.validate_catalog_model.assert_called_once_with("alpha-text")
        a[0][0]["reasoningEfforts"].append("mutated")
        self.assertEqual(b[0][0]["reasoningEfforts"],["none"])

    def test_only_workspace_opt_in_reuses_three_second_validated_catalog(self):
        first=self.hub.models("chatgpt-plan","alpha")
        self.assertEqual(self.hub.models("chatgpt-plan","alpha",reuse_fresh=True),first)
        self.a.validate_catalog_model.assert_called_once_with("alpha-text")
        self.a.models.assert_called_once()
        self.assertEqual(self.hub.models("chatgpt-plan","alpha"),first)
        self.assertEqual(self.a.models.call_count,2)
        with patch("agent_chat.monotonic",return_value=time.monotonic()+5):
            self.assertEqual(self.hub.models("chatgpt-plan","alpha",reuse_fresh=True),first)
        self.assertEqual(self.a.models.call_count,3)

    def test_rotated_credentials_trigger_fresh_listing_not_workspace_reuse(self):
        self.hub.models("chatgpt-plan","alpha")
        self.a.validate_catalog_model.side_effect=SubscriptionError("model_catalog_stale")
        self.a.models.return_value=[{"id":"new-text","label":"New current generation"}]
        refreshed=self.hub.models("chatgpt-plan","alpha",reuse_fresh=True)
        self.assertEqual(refreshed,[{"id":"new-text","label":"New current generation"}])
        self.assertEqual(self.a.models.call_count,2)

    def test_exclusive_auth_and_different_provider_still_refuse_immediately(self):
        self.hub.models("chatgpt-plan","alpha")
        started,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def authorized_action():
            started.set()
            release.wait(2)
            return "completed exclusive fixture"
        job,outcome=self.launch(lambda:self.hub._background_request(authorized_action))
        self.assertTrue(started.wait(2))
        with self.assertRaisesRegex(ValueError,"Outra consulta"):
            self.hub.models("chatgpt-plan","alpha",reuse_fresh=True)
        with self.assertRaisesRegex(ValueError,"Outra consulta"):
            self.hub.models("codex")
        self.a.validate_catalog_model.assert_not_called()
        self.hub.codex.models.assert_not_called()
        release.set()
        job.join(2)
        self.assertEqual(outcome,["completed exclusive fixture"])

    def test_catalog_for_new_scope_never_joins_old_inflight_account(self):
        started,release=self.stop_after(self.a.models,self.a.models.return_value)
        leader,_=self.launch(lambda:self.hub.models("chatgpt-plan","alpha"))
        self.assertTrue(started.wait(2))
        self.active="bravo"
        with self.assertRaisesRegex(ValueError,"Outra consulta"):
            self.hub.models("chatgpt-plan","bravo")
        self.b.models.assert_not_called()
        release.set()
        leader.join(2)
        self.assertEqual(self.hub.models("chatgpt-plan","bravo",reuse_fresh=True),
                         [{"id":"bravo-text","label":"Bravo"}])
        self.b.models.assert_called_once()

    def test_waiter_timeout_does_not_start_another_catalog_or_abort_leader(self):
        started,release=self.stop_after(self.a.models,self.a.models.return_value)
        leader,a=self.launch(lambda:self.hub.models("chatgpt-plan","alpha"))
        self.assertTrue(started.wait(2))
        with patch("agent_chat._PLAN_CATALOG_JOIN_SECONDS",.02):
            with self.assertRaisesRegex(ValueError,"demorou"):
                self.hub.models("chatgpt-plan","alpha")
        self.assertTrue(leader.is_alive())
        self.a.models.assert_called_once()
        release.set()
        leader.join(2)
        self.assertIsInstance(a[0],list)

    def test_failure_shared_without_retry_and_following_explicit_refresh_recovers(self):
        started,release=self.stop_after(self.a.models,RuntimeError("do not expose this provider error"))
        joins=threading.Event()
        join=self.hub._join_plan_catalog
        def observed(scope,flight):
            joins.set()
            return join(scope,flight)
        with patch.object(self.hub,"_join_plan_catalog",side_effect=observed):
            leader,a=self.launch(lambda:self.hub.models("chatgpt-plan","alpha"))
            self.assertTrue(started.wait(2))
            follower,b=self.launch(lambda:self.hub.models("chatgpt-plan","alpha",reuse_fresh=True))
            self.assertTrue(joins.wait(2))
            self.joined(leader,follower,release)
        self.assertIsInstance(a[0],ValueError)
        self.assertIsInstance(b[0],ValueError)
        self.assertEqual(str(a[0]),str(b[0]))
        self.assertNotIn("do not expose",str(a[0]))
        self.a.models.assert_called_once()
        self.a.models.side_effect=None
        self.assertIsInstance(self.hub.models("chatgpt-plan","alpha"),list)
        self.assertEqual(self.a.models.call_count,2)

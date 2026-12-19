import json
import time
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.siwc_oidc import (Authorization, ISSUER, RESOURCE, SCOPE, SignInError,
                           browser_authorization, verify_id_token)


class NativeOIDCTest(unittest.TestCase):
    def setUp(self):
        self.host = "127.0.0.1:13937"
        self.host_id = "urn:uuid:f81d4fae-7dec-4d0e-a765-00a0c91e6bf6"
        self.auth = Authorization(13937, self.host_id)
        self.client = "oaiapp_fixture"

    def callback(self, **overrides):
        params = {"state": self.auth.state, "code": "fixture-code", "client_id": self.client, **overrides}
        return "/auth/callback?" + urlencode(params)

    def test_initial_consent_and_exchange(self):
        query = parse_qs(urlsplit(self.auth.url()).query)
        self.assertEqual(query["client_id"], ["dynamic_agent_client"])
        self.assertEqual(query["agent_name_hint"], ["Obscure IDE"])
        self.assertEqual(query["resource"], [RESOURCE])
        self.assertIn(SCOPE, query["scope"][0].split())
        self.assertNotIn(self.auth.verifier, self.auth.url())
        grant = self.auth.exchange_fields(self.callback(), self.host)
        self.assertEqual(grant["client_id"], self.client)
        self.assertEqual(grant["redirect_uri"], query["redirect_uri"][0])

    def test_reauth_rejects_client_switch(self):
        auth = Authorization(13937, self.host_id, self.client)
        query = parse_qs(urlsplit(auth.url("mock-id-token-hint")).query)
        self.assertEqual(query["id_token_hint"], ["mock-id-token-hint"])
        self.assertNotIn("agent_name_hint", query)
        self.assertNotIn("prompt", query)
        forced = parse_qs(urlsplit(auth.url(reconsent=True)).query)
        self.assertEqual(forced["prompt"], ["consent"])
        with self.assertRaisesRegex(SignInError, "callback_client"):
            auth.exchange_fields(self.callback(state=auth.state, client_id="oaiapp_different"), self.host)

    def test_callback_checks_host_state_issuer_duplicates_and_denial(self):
        variants = [
            (self.callback(), "localhost:13937", "callback_target"),
            (self.callback(state="bad"), self.host, "callback_state"),
            (self.callback(iss="https://example.test"), self.host, "callback_issuer"),
            (self.callback() + "&code=more", self.host, "callback_duplicate"),
            (self.callback(error="access_denied"), self.host, "access_denied"),
        ]
        for target, host, error in variants:
            with self.subTest(error=error), self.assertRaisesRegex(SignInError, error):
                self.auth.exchange_fields(target, host)

    def test_system_browser_receives_only_authorize_url_and_real_loopback_completes(self):
        import threading
        from urllib.request import urlopen

        seen = []
        jobs = []
        def browser(url):
            self.assertEqual(urlsplit(url).netloc, "auth.openai.com")
            query = parse_qs(urlsplit(url).query)
            seen.append(query["nonce"][0])
            callback = query["redirect_uri"][0] + "?" + urlencode(
                {"state": query["state"][0], "code": "fixture-code", "client_id": self.client})
            def complete():
                with urlopen(callback, timeout=1) as response:
                    seen.append(response.status)
                    self.assertNotIn(b"fixture-code", response.read())
            job = threading.Thread(target=complete)
            jobs.append(job)
            job.start()

        grant, nonce = browser_authorization(self.host_id, open_browser=browser,
                                             cancel=threading.Event(), timeout=2)
        for job in jobs:
            job.join(timeout=2)
        self.assertEqual(seen, [nonce, 200])
        self.assertEqual(grant["client_id"], self.client)

    def test_verified_identity(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
        jwk.update(kid="mock-kid", alg="RS256", use="sig")
        now = int(time.time())
        base = {"iss": ISSUER, "sub": "fixture-subject", "aud": self.client,
                "iat": now, "exp": now + 60, "nonce": self.auth.nonce}
        def validate(**override):
            token = jwt.encode({**base, **override}, key, algorithm="RS256", headers={"kid": "mock-kid"})
            return verify_id_token(token, client_id=self.client, nonce=self.auth.nonce, jwks={"keys": [jwk]},
                                   subject="fixture-subject")
        self.assertEqual(validate()["sub"], "fixture-subject")
        for override in ({"nonce": "bad"}, {"sub": "different"}, {"exp": now - 30}, {"aud": "oaiapp_no"}):
            with self.assertRaisesRegex(SignInError, "invalid_identity"):
                validate(**override)


if __name__ == "__main__":
    unittest.main()

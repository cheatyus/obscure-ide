"""Native-only OIDC primitives for OpenAI's documented open-source flow.

No proprietary DevKit code or browser/session credentials. The caller owns
protected profile storage, system-browser consent, and enabled lifecycle.
"""
import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
JWKS = ISSUER + "/.well-known/jwks.json"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
RESOURCE = "https://api.openai.com/v1"
SCOPE = "chatgpt.tokens.use.direct"
DYNAMIC = "dynamic_agent_client"
CALLBACK = "/auth/callback"


class SignInError(ValueError):
    """Public errors never include token, URL, account name or callback data."""


def _valid_client(value):
    return isinstance(value, str) and re.fullmatch(r"oaiapp_[A-Za-z0-9_-]{1,240}", value)


@dataclass(frozen=True)
class Authorization:
    port: int
    host_id: str
    client_id: str | None = None
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    nonce: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(48), repr=False)

    def __post_init__(self):
        if not isinstance(self.port, int) or not 1 <= self.port <= 65535:
            raise SignInError("callback_port")
        if not re.fullmatch(r"urn:uuid:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", self.host_id):
            raise SignInError("host_id")
        if self.client_id is not None and not _valid_client(self.client_id):
            raise SignInError("client_id")

    @property
    def redirect_uri(self):
        return f"http://127.0.0.1:{self.port}{CALLBACK}"

    def url(self, id_token_hint=None, *, reconsent=False):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        params = {
            "client_id": self.client_id or DYNAMIC, "ext_agent_host_id": self.host_id,
            "response_type": "code", "redirect_uri": self.redirect_uri, "resource": RESOURCE,
            "scope": f"openid profile email offline_access resource.invoke {SCOPE}",
            "state": self.state, "nonce": self.nonce, "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        if not self.client_id:
            params["agent_name_hint"] = "Obscure IDE"
        elif id_token_hint:
            params["id_token_hint"] = id_token_hint
        if self.client_id and reconsent:
            params["prompt"] = "consent"
        return AUTHORIZE + "?" + urlencode(params)

    def exchange_fields(self, request_target, host):
        if host != f"127.0.0.1:{self.port}" or len(request_target) > 8192:
            raise SignInError("callback_target")
        try:
            parsed = urlsplit(request_target)
        except ValueError:
            raise SignInError("callback_target") from None
        if parsed.scheme or parsed.netloc or parsed.fragment or parsed.path != CALLBACK:
            raise SignInError("callback_target")
        try:
            values = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=12)
        except ValueError:
            raise SignInError("callback_target") from None
        if any(len(row) != 1 for row in values.values()):
            raise SignInError("callback_duplicate")
        value = {key: row[0] for key, row in values.items()}
        if not hmac.compare_digest(value.get("state", "").encode("utf-8"), self.state.encode("ascii")):
            raise SignInError("callback_state")
        if value.get("iss", ISSUER) != ISSUER:
            raise SignInError("callback_issuer")
        if "error" in value:
            raise SignInError("access_denied" if value["error"] == "access_denied" else "provider_error")
        client = value.get("client_id", self.client_id)
        if not _valid_client(client) or (self.client_id is not None and client != self.client_id):
            raise SignInError("callback_client")
        code = value.get("code")
        if not code or len(code) > 4096 or not code.isascii() or any(ord(c) < 33 for c in code):
            raise SignInError("callback_code")
        return {"grant_type": "authorization_code", "client_id": client, "code": code,
                "redirect_uri": self.redirect_uri, "code_verifier": self.verifier, "resource": RESOURCE}


def verify_id_token(token, *, client_id, nonce, jwks, subject=None):
    """Use PyJWT for RS256; caller fetches fixed JWKS origin with no redirects."""
    import jwt

    if not isinstance(token, str) or len(token) > 65536 or not _valid_client(client_id):
        raise SignInError("invalid_identity")
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise SignInError("invalid_identity")
        keys = [key for key in jwks["keys"] if key.get("kid") == header["kid"]]
        if len(keys) != 1:
            raise SignInError("invalid_identity")
        key = keys[0]
        if (key.get("kty") != "RSA" or key.get("alg", "RS256") != "RS256"
                or key.get("use", "sig") != "sig" or "verify" not in key.get("key_ops", ("verify",))):
            raise SignInError("invalid_identity")
        key = jwt.PyJWK.from_dict(key, algorithm="RS256").key
        if key.key_size < 2048:
            raise SignInError("invalid_identity")
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=ISSUER, audience=client_id,
                            leeway=5, options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]})
    except (jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError):
        raise SignInError("invalid_identity") from None
    if (not isinstance(claims.get("nonce"), str)
            or not hmac.compare_digest(claims["nonce"].encode("utf-8"), nonce.encode("ascii"))
            or not claims["sub"] or (subject is not None and claims["sub"] != subject)
            or claims.get("azp", client_id) != client_id
            or (isinstance(claims["aud"], list) and len(claims["aud"]) > 1 and claims.get("azp") != client_id)):
        raise SignInError("invalid_identity")
    return claims


def browser_authorization(host_id, *, open_browser, cancel, client_id=None, id_token_hint=None, reconsent=False, timeout=180):
    """Bind before opening a secure system-browser URL; return exchange fields only."""
    import time
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Loopback(HTTPServer):
        timeout = 0.2

        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(0.6)
            return connection, address

        def handle_error(self, *_):
            pass

    result = None
    denied = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            nonlocal result, denied
            code = 400
            message = "This callback was not accepted. Return to Obscure IDE."
            hosts = self.headers.get_all("Host", [])
            try:
                if len(hosts) != 1:
                    raise SignInError("callback_target")
                result = authorization.exchange_fields(self.path, hosts[0])
                code = 200
                message = "Browser step received. Return to Obscure IDE to check whether sign-in finished."
            except SignInError as error:
                if str(error) == "access_denied":
                    denied = True
                    code = 200
                    message = "Authorization cancelled. Return to Obscure IDE."
            payload = message.encode("ascii")
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    try:
        with Loopback(("127.0.0.1", 0), Handler) as listener:
            authorization = Authorization(listener.server_port, host_id, client_id)
            if cancel.is_set():
                raise SignInError("cancelled")
            open_browser(authorization.url(id_token_hint, reconsent=reconsent))
            end = time.monotonic() + timeout
            while not cancel.is_set() and time.monotonic() < end:
                listener.handle_request()
                if denied:
                    raise SignInError("access_denied")
                if result is not None and not cancel.is_set():
                    return result, authorization.nonce
    except OSError:
        raise SignInError("callback_unavailable") from None
    raise SignInError("cancelled" if cancel.is_set() else "callback_timeout")

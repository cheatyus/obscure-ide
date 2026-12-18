"""Read-only WSGI mount: only files that were bundled by Vite, no filesystem API."""
from pathlib import Path
import secrets
from socketserver import ThreadingMixIn
import threading
from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler
from urllib.parse import urlsplit


MIME = {".html":"text/html; charset=UTF-8", ".js":"text/javascript; charset=UTF-8",
        ".css":"text/css; charset=UTF-8", ".woff2":"font/woff2", ".woff":"font/woff",
        ".png":"image/png", ".svg":"image/svg+xml", ".ico":"image/x-icon"}
# pywebview's native JS RPC stub is generated with new Function. No inline or remote scripts.
CSP = ("default-src 'none'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-src 'none'; "
       "object-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")


class BundledUI:
    def __init__(self, dist: Path):
        dist = dist.resolve(strict=True)
        self.assets = {}
        for path in dist.rglob("*"):
            if path.is_file() and path.suffix in MIME and not path.is_symlink() and path.resolve().is_relative_to(dist):
                self.assets["/" + path.relative_to(dist).as_posix()] = path
        self.assets["/"] = self.assets["/index.html"]

    def __call__(self, env, respond):
        route = env.get("PATH_INFO", "/")
        path = self.assets.get(route)
        headers = [("Content-Security-Policy", CSP), ("X-Content-Type-Options","nosniff"),
                   ("Referrer-Policy","no-referrer"), ("Cache-Control","no-store")]
        if not path or env.get("REQUEST_METHOD") not in {"GET","HEAD"}:
            respond("404 Not Found", headers + [("Content-Type","text/plain")])
            return [b""]
        body = path.read_bytes()
        respond("200 OK", headers + [("Content-Type", MIME[path.suffix]), ("Content-Length", str(len(body)))])
        return [body if env.get("REQUEST_METHOD") == "GET" else b""]


def permitted_page(url, home):
    try:
        target, base = urlsplit(str(url)), urlsplit(str(home))
        return (base.scheme == "http" and base.hostname == "127.0.0.1" and base.port is not None
                and target.scheme == base.scheme and target.netloc == base.netloc
                and target.path in (base.path, base.path.rstrip("/") + "/index.html") and not target.query)
    except (TypeError, ValueError):
        return False


class _ThreadedLocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _QuietRequests(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        pass


class LocalFrontend:
    """A per-run, unguessable static mount bound exclusively to an OS-selected loopback port.
    The desktop APIs travel via the native WebView2 bridge, never an HTTP endpoint.
    """
    def __init__(self, assets):
        self.assets = assets
        self.prefix = "/" + secrets.token_urlsafe(32) + "/"
        self.http = make_server("127.0.0.1", 0, self.dispatch,
                                server_class=_ThreadedLocalServer, handler_class=_QuietRequests)
        self.host = f"127.0.0.1:{self.http.server_port}"
        self.url = "http://" + self.host + self.prefix
        self.thread = threading.Thread(target=self.http.serve_forever, name="obscure-assets", daemon=True)

    def dispatch(self, env, respond):
        path = env.get("PATH_INFO", "")
        if env.get("HTTP_HOST") != self.host or not path.startswith(self.prefix):
            respond("404 Not Found", [("Content-Type","text/plain"),("Content-Length","0"),
                                      ("Cache-Control","no-store")])
            return [b""]
        return self.assets({**env, "PATH_INFO": "/" + path[len(self.prefix):]}, respond)

    def start(self):
        self.thread.start()

    def stop(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=2)

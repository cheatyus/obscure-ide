"""Bounded native HTTP for the chat providers, with no redirects or proxy discovery."""
from contextlib import contextmanager
from http.client import HTTPResponse, HTTPSConnection
from io import BufferedReader, RawIOBase
import ssl
from time import monotonic


class ChatTransportCancelled(Exception):
    """The local caller stopped this request."""


def _check(cancel, deadline):
    if cancel.is_set():
        raise ChatTransportCancelled
    if monotonic() >= deadline:
        raise TimeoutError


class _ReadHandle(RawIOBase):
    def __init__(self, transport):
        super().__init__()
        self.transport = transport

    def readable(self):
        return True

    def readinto(self, buffer):
        return self.transport.poll(self.transport.socket.recv_into, buffer)


class _PollingSocket:
    def __init__(self, socket, cancel, deadline, io_timeout):
        self.socket = socket
        self.cancel = cancel
        self.deadline = deadline
        self.io_timeout = io_timeout

    def poll(self, operation, buffer, idle_deadline=None):
        limit = min(self.deadline, idle_deadline if idle_deadline is not None else monotonic() + self.io_timeout)
        while True:
            _check(self.cancel, limit)
            self.socket.settimeout(min(0.1, max(0.001, limit - monotonic())))
            try:
                count = operation(buffer)
            except TimeoutError:
                # Keep short polls below BufferedReader: a timeout reaching
                # socket.makefile() would invalidate its partially read data.
                continue
            _check(self.cancel, limit)
            return count

    def sendall(self, data):
        view = memoryview(data)
        limit = monotonic() + self.io_timeout
        while view:
            sent = self.poll(self.socket.send, view, limit)
            if sent <= 0:
                raise ConnectionError
            view = view[sent:]

    def makefile(self, mode):
        return BufferedReader(_ReadHandle(self))

    def close(self):
        self.socket.close()


@contextmanager
def open_chat_response(host, method, path, headers, body, cancel, deadline, *,
                       connection_factory=None, io_timeout=20.0):
    """Use stdlib TLS verification and HTTP framing; interrupt established I/O promptly.

    The caller supplies a fixed provider host. No cookies, redirects, user-configured
    proxies, TLS key logging, retries, or change to the platform CA trust store.
    """
    _check(cancel, deadline)
    # SSLContext rather than create_default_context prevents SSLKEYLOGFILE use.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    _check(cancel, deadline)
    timeout = max(0.001, min(io_timeout, deadline - monotonic()))
    factory = connection_factory or HTTPSConnection
    connection = factory(host, timeout=timeout, context=context)
    with use_chat_connection(connection, method, path, headers, body, cancel, deadline, io_timeout=io_timeout) as response:
        yield response


@contextmanager
def use_chat_connection(connection, method, path, headers, body, cancel, deadline, *, io_timeout):
    """Apply the same polling to an already selected HTTPS or local HTTP connection."""
    connection.set_debuglevel(0)
    try:
        # DNS and the initial TLS handshake use the normal connection timeout.
        # Recheck before sending headers, including credentials, if cancelled.
        connection.connect()
        _check(cancel, deadline)
        stream = _PollingSocket(connection.sock, cancel, deadline, io_timeout)
        connection.sock = stream
        connection.request(method, path, body=body, headers=headers)
        # There is one request per connection; keep the socket owned by this
        # context even when the response says 'Connection: close'. In particular
        # it must live through all SSE reads, on Windows as well as POSIX.
        with HTTPResponse(stream, method=method) as response:
            response.begin()
            _check(cancel, deadline)
            yield response
    except (OSError, ValueError):
        if cancel.is_set():
            raise ChatTransportCancelled from None
        raise
    finally:
        connection.close()

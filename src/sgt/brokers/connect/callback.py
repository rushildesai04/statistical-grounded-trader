"""The loopback end of an OAuth sign-in: a one-shot HTTPS listener on 127.0.0.1 that receives the broker's redirect.

Brokers that require an ``https://`` callback (Schwab) can be given ``https://127.0.0.1:<port>``. The browser is
redirected there after the owner signs in at the broker; this listener takes the authorization code out of that one
request and the code never crosses a terminal, a clipboard or a chat. The certificate is made for this run with the
system's ``openssl`` and deleted afterwards; the browser warns about it once (it is self-signed), which is expected.

Rules:
- bound to 127.0.0.1 only; one path; lives for ``timeout_s`` at most;
- the ``state`` it was started with must come back unchanged (a redirect that carries another state is refused);
- the first valid code is the answer; the same redirect arriving again (a reload, a double redirect) is answered
  politely and changes nothing; a different code after the first is refused;
- the page it serves says only "received" or "refused": it never echoes a query value;
- nothing about the request is logged except what kind of request it was.
"""
from __future__ import annotations

import hmac
import re
import ssl
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LOOPBACK = "127.0.0.1"
OK_PAGE = b"Received. You can close this tab and return to the terminal."
DUP_PAGE = b"Already received. You can close this tab."
NO_PAGE = b"Refused: this is not the sign-in this setup is waiting for. Return to the terminal."
NO_STATE = "the redirect carried a code but not this sign-in's state, so it was refused"
# 2026-12-12 (the first real Schwab sign-in): the browser's certificate warning used to appear when the broker sent it
# back here, AFTER the broker had issued its short-lived code, so the time spent on the warning came out of the code's
# life. The sign-in now starts HERE: the browser is opened at ``START_PATH`` on this listener, the owner accepts the
# warning, and the listener answers with a redirect to the broker's own sign-in page (``start_url``, fixed by the
# caller). When the broker sends the browser back, the certificate is already accepted and the code is taken at once.
START_PATH = "/sgt-start"


def start_address(redirect_uri: str) -> str | None:
    """Where the browser is opened first for a callback this machine serves over https; None for any other."""
    port = loopback_port(redirect_uri)
    return f"https://{LOOPBACK}:{port}{START_PATH}" if port is not None else None


class _Quiet(ThreadingHTTPServer):
    """The listener's server. A connection the browser drops (its certificate warning does exactly that, before the
    owner chooses to continue) is expected: nothing about it is printed. The standard server prints a traceback."""
    daemon_threads = True

    def handle_error(self, request, client_address):  # noqa: D102 - nothing is written anywhere about a request
        pass


@dataclass
class Result:
    code: str | None
    reason: str                     # "received", or why there is no code
    duplicates: int = 0
    refused: int = 0


def loopback_port(redirect_uri: str, schemes: tuple[str, ...] = ("https",)) -> int | None:
    """The port to listen on for ``redirect_uri``, or None when it cannot be served here (a scheme not in
    ``schemes``, not loopback, no explicit port, or a port a normal user may not bind). Schwab requires https; a
    public OAuth client with PKCE (Robinhood's agent endpoint) may use plain http on the loopback address."""
    u = urlparse(redirect_uri)
    if u.scheme not in schemes or u.hostname != LOOPBACK or u.port is None or not 1024 <= u.port <= 65535:
        return None
    return u.port


def free_port() -> int:
    """A port on 127.0.0.1 that is free right now (for a callback address chosen at registration)."""
    import socket

    with socket.socket() as s:
        s.bind((LOOPBACK, 0))
        return s.getsockname()[1]


def make_cert(folder: Path) -> tuple[Path, Path]:
    """A self-signed certificate for 127.0.0.1, valid two days, made with the system's openssl."""
    key, crt = folder / "key.pem", folder / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", str(key),
                    "-out", str(crt), "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
                   check=True, capture_output=True, timeout=60)
    key.chmod(0o600)
    return key, crt


def wait_for_code(redirect_uri: str, state: str, *, timeout_s: float = 300.0, on_ready=None, tls: bool | None = None,
                  require_state: bool = True, stateless_grace_s: float = 10.0, start_url: str | None = None) -> Result:
    """Listen for the redirect and return its authorization code. ``on_ready()`` is called once the listener is
    bound (open the browser there). TLS follows the address's scheme (https: a certificate made for this run; http:
    none), unless ``tls`` says otherwise (tests). Never raises for a bad request."""
    if tls is None:
        tls = urlparse(redirect_uri).scheme == "https"
    port = loopback_port(redirect_uri, ("https", "http"))
    if port is None:
        return Result(None, "this callback address cannot be served on this machine (it needs https://127.0.0.1 with a port)")
    path = urlparse(redirect_uri).path or "/"
    got = Result(None, f"no sign-in arrived within {int(timeout_s)} s")
    done = threading.Event()
    stateless: list[float | None] = [None]              # when a redirect with a code and no state at all first arrived

    class Handler(BaseHTTPRequestHandler):
        timeout = 10                                    # an idle connection is dropped; it cannot hold the listener

        def log_message(self, *a):                      # nothing about a request is written anywhere
            pass

        def _say(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - the handler's fixed name
            u = urlparse(self.path)
            q = parse_qs(u.query)
            code, back, err = (q.get(k, [None])[0] for k in ("code", "state", "error"))
            if start_url and u.path == START_PATH and path != START_PATH:
                # the first stop of the sign-in (see START_PATH): on to the broker's own page, and nothing else
                self.send_response(302)
                self.send_header("Location", start_url)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            if (u.path or "/") != path:
                return self._say(404, b"Not found.")
            try:
                wrong_state = (back is None and require_state) or (back is not None and not hmac.compare_digest(back, state))
            except TypeError:                           # a state that is not plain text is not ours
                wrong_state = True
            if wrong_state or not (code or err):        # nothing is believed, not even an error, without our state
                got.refused += 1
                if code and back is None and require_state and stateless[0] is None:
                    stateless[0] = time.monotonic()     # see the wait below: refused, and the wait is cut short
                return self._say(400, NO_PAGE)
            if err:
                got.reason = "the broker reported: " + re.sub(r"[^a-zA-Z0-9_ .-]", "?", str(err))[:60]
                done.set()
                return self._say(200, NO_PAGE)
            if got.code is not None:
                if hmac.compare_digest(code, got.code):
                    got.duplicates += 1
                    return self._say(200, DUP_PAGE)
                got.refused += 1
                return self._say(400, NO_PAGE)
            got.code, got.reason = code, "received"
            done.set()
            return self._say(200, OK_PAGE)

    try:
        server = _Quiet((LOOPBACK, port), Handler)
    except OSError as exc:
        return Result(None, f"port {port} on this machine is in use ({type(exc).__name__})")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            if tls:
                key, crt = make_cert(Path(tmp))
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(str(crt), str(key))
                # the handshake runs in the request's own thread, not in accept(): a connection that never speaks
                # cannot stall the listener
                server.socket = ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
            server.timeout = 0.5
            stop = threading.Event()

            def serve() -> None:
                while not stop.is_set():
                    server.handle_request()             # returns after ``server.timeout`` when nothing arrives
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            if on_ready is not None:
                on_ready()
            # 2026-12-12: a redirect that brings a code and no state is most likely the broker's own answer in a form
            # this listener cannot tie to the sign-in. It stays refused, and a valid redirect arriving after it is
            # still taken; but when none follows within ``stateless_grace_s`` the wait ends there (it used to run its
            # full five minutes) so the caller can say why and offer its fallback.
            deadline = time.monotonic() + timeout_s
            while not done.wait(0.2) and time.monotonic() < deadline:
                if stateless[0] is not None and time.monotonic() - stateless[0] >= stateless_grace_s:
                    got.reason = NO_STATE
                    break
            if got.code is not None:                    # a moment for a reload or a double redirect to be answered
                stop.wait(1.0)
            stop.set()
            thread.join(timeout=3.0)
        except (subprocess.SubprocessError, OSError, ssl.SSLError) as exc:
            return Result(None, f"the local listener could not start ({type(exc).__name__})")
        finally:
            server.server_close()
    return got

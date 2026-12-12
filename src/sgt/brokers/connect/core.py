"""What every broker connection shares: its stage, where its secrets live, what it may send, and its capability record."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import httpx

from sgt.core.secrets import KEYCHAIN_SERVICE, get_secret, set_secret

# Stages of a connection. A stage is what is TRUE now, read from what is stored and what the broker last answered.
UNSUPPORTED = "not supported"            # the broker offers no official interface for this (said, never worked around)
NEEDS_APP = "needs app credentials"      # the developer app's key / secret are not stored (or only one of them is)
NEEDS_LOGIN = "needs authorization"      # app credentials stored; no usable token: the owner's sign-in is next
CONNECTED = "connected"
EXPIRED = "expired"                      # the token's lifetime is over: the owner signs in again
REFUSED = "refused by the broker"        # the broker rejected the stored credentials (revoked, wrong, or disabled)
STAGES = (UNSUPPORTED, NEEDS_APP, NEEDS_LOGIN, CONNECTED, EXPIRED, REFUSED)

TIMEOUT_S = 15.0
MAX_BYTES = 2_000_000
CAPS_DIR = Path("reports/brokers")       # capability records: no secret, no account number, no token
UNAVAILABLE, NOT_VERIFIED = "unavailable", "not verified"


@dataclass
class Status:
    broker: str
    stage: str
    environment: str                     # "live", "sandbox (simulated)", "paper", or "-"
    detail: str = ""
    next_action: str = ""                # the one thing to do next, in the owner's words; "" when nothing is needed
    expires_at: str | None = None        # when the owner's sign-in is needed again (ISO, UTC), if known
    capabilities: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


class Secrets(Protocol):
    def get(self, name: str) -> str | None: ...
    def put(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeychainSecrets:
    """The OS keychain (service ``sgt``), the same store every broker module reads. Values never leave it in text."""

    def get(self, name: str) -> str | None:
        return get_secret(name, required=False)

    def put(self, name: str, value: str) -> None:
        set_secret(name, value)

    def delete(self, name: str) -> None:
        import keyring
        from keyring.errors import KeyringError, PasswordDeleteError

        try:
            keyring.delete_password(KEYCHAIN_SERVICE, name)
        except (PasswordDeleteError, KeyringError):
            pass                                        # not there: already what was asked


class MemorySecrets:
    """For tests: a dict, and a record of every write and delete."""

    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values, self.writes, self.deletes = dict(values or {}), [], []

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def put(self, name: str, value: str) -> None:
        self.values[name] = value
        self.writes.append(name)

    def delete(self, name: str) -> None:
        self.values.pop(name, None)
        self.deletes.append(name)


def clean_secret(raw: str, what: str) -> str:
    """A pasted credential, stripped; refused when it is empty, has whitespace inside, or is implausibly long. The
    error never repeats the value."""
    v = (raw or "").strip()
    if not v or re.search(r"\s", v) or len(v) > 4096:
        raise ValueError(f"{what}: not a usable value (empty, contains whitespace, or too long)")
    return v


def printable(text: object, limit: int = 400) -> str:
    """Text from a broker (or from anything a broker can influence) as it may reach a terminal or a record:
    printable ASCII only, and bounded. Escape sequences and control characters never get through."""
    return re.sub(r"[^\x20-\x7e]", "?", str(text))[:limit]


def read_json(r: httpx.Response) -> Any:
    """The JSON of an answer already bounded in size, or None when it is not JSON or is nested beyond reason."""
    try:
        return r.json()
    except (ValueError, RecursionError):
        return None


def bounded(http: httpx.Client, method: str, url: str, **kw) -> tuple[int, httpx.Response | None]:
    """One request whose body is read as a stream and dropped once it passes MAX_BYTES (status 413), so a hostile
    or broken answer is never all in memory. (0, None) when there was no answer. Redirects are not followed."""
    try:
        with http.stream(method, url, follow_redirects=False, **kw) as r:
            raw = bytearray()
            for chunk in r.iter_bytes():
                raw += chunk
                if len(raw) > MAX_BYTES:
                    return 413, None
            # 2026-12-12 (the first real Schwab sign-in): the bytes read above are already decoded, so the answer is
            # rebuilt WITHOUT the headers that describe the wire form. With "Content-Encoding: gzip" left in, httpx
            # tried to decompress plain bytes, raised, and a compressed answer (a token, an account list) came back
            # from here as "no answer" although the broker had answered.
            headers = [(k, v) for k, v in r.headers.multi_items()
                       if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
            return r.status_code, httpx.Response(r.status_code, headers=headers, content=bytes(raw))
    except httpx.HTTPError:
        return 0, None


class ReadOnlyHttp:
    """The only HTTP this package sends: GET anywhere under ``base``, and POST to the paths named in ``token_paths``
    (a broker's own token endpoint). Anything else raises before a byte leaves. Bounded in time and size. Errors
    carry the status and never the body, a header or the URL's query."""

    def __init__(self, base: str, *, token_paths: tuple[str, ...] = (), client: httpx.Client | None = None) -> None:
        self.base = base.rstrip("/")
        self._token_paths = token_paths
        self._http = client or httpx.Client(timeout=TIMEOUT_S)

    def get(self, path: str, *, headers: dict[str, str] | None = None, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        return self._send("GET", path, headers, params=params)

    def post_token(self, path: str, *, headers: dict[str, str], data: dict[str, str] | None = None,
                   json_body: dict[str, Any] | None = None) -> tuple[int, Any]:
        if path not in self._token_paths:
            raise PermissionError(f"POST is allowed only to a token endpoint; {path!r} is not one")
        return self._send("POST", path, headers, data=data, json_body=json_body)

    def _send(self, method: str, path: str, headers, *, params=None, data=None, json_body=None) -> tuple[int, Any]:
        if method not in ("GET", "POST"):
            raise PermissionError(f"{method} is never sent by a connection check")
        # the path is joined to the base as text: it must be a plain absolute path, so it can never name another host
        if not re.fullmatch(r"/[A-Za-z0-9_\-./]*", path) or path.startswith("//") or ".." in path:
            raise PermissionError("not a plain path under the broker's own address")
        code, r = bounded(self._http, method, self.base + path, headers=headers, params=params, data=data, json=json_body)
        if r is None:
            return code, ("no answer" if code == 0 else None)
        return code, read_json(r)

    def close(self) -> None:
        self._http.close()


def save_capabilities(broker: str, caps: dict[str, Any], root: Path = CAPS_DIR, now: datetime | None = None) -> Path:
    """Write the capability record of one broker (what the connection can and cannot do, as last verified). The
    record is checked before it is written: a value that looks like a credential or an account number is refused."""
    text = json.dumps({"broker": broker, "verified_at": (now or datetime.now(timezone.utc)).isoformat(), **caps},
                      indent=2, default=str)
    if re.search(r"[A-Za-z0-9_\-]{40,}", text) or re.search(r"\b\d{8,}\b", text):
        raise ValueError(f"{broker}: the capability record holds something that looks like a credential or an "
                         f"account number; not written")
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{broker}.tmp"
    tmp.write_text(text)
    os.replace(tmp, root / f"{broker}.json")
    return root / f"{broker}.json"


def load_capabilities(broker: str, root: Path = CAPS_DIR) -> dict[str, Any] | None:
    try:
        rec = json.loads((root / f"{broker}.json").read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None

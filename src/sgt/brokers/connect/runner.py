"""The cloud runner's READ-ONLY link to a broker (owner 2026-12-05: "do not stop at a local login if the objective is
unattended runner access"; "least-privilege access where supported; secure token storage and refresh; revocation,
reconnect, expiry, and failure reporting; no secrets in repository files, logs, site pages, or chat; order submission
remains disabled").

How it works. The owner signs in on the Mac (a browser, the broker's own page or app: the only place a password, a
two-factor code or a consent is ever entered). ``broker_setup.py handover <broker>`` then sends that sign-in to the
runner over the encrypted ``fly ssh`` session, on standard input (never a command-line argument, never a Fly secret,
so nothing is written to a release, a log or the process list and the machine is not restarted). On the runner,
``broker_runner.py adopt`` checks the bundle and writes it to one file per broker under ``$SGT_SECRET_STORE_DIR``
(directory 0700, file 0600, on the machine's encrypted volume). ONE function (``run``, behind ``broker_runner.py
check``) is the only thing that ever uses those files, one process at a time under one lock: it verifies each link
with read-only requests, which also renews what must be renewed (Schwab's access token; Webull's 15-day idle clock; a
rotated refresh token is stored before it is used), and writes what it found to ``reports/brokers/runner_link.json``
with no secret in it. The site and the nightly report read that file. After a hand-over the Mac forgets its own copy
of the renewable sign-in: one holder, one writer.

What the times are (owner 2026-12-06: "distinguish access-token expiry, refresh-token expiry, and mandatory browser
reauthorization"; "do not characterize the twice-daily job as proof of continuous connectivity"):
- Schwab's ACCESS token lasts about 30 minutes and is never stored. So every read, at any hour, renews first; the
  renewal is the one above, under the lock. A read between the two scheduled checks is ``broker_runner.py check
  schwab`` (the same function), not a second way in.
- Schwab's REFRESH token is what the link file holds. It ends 7 days after the browser sign-in, renewed or not
  (``schwab_login_at`` is never moved by a renewal). Whether Schwab issues a new one at each renewal is not verified
  on Schwab's own pages; the code is safe either way (it stores whatever comes back before using it, and never sends
  a copy that may have been replaced).
- The BROWSER sign-in every 7 days is the owner's, on the Mac, and nothing here can stand in for it.
- Webull has no refresh call: the token works while it is used at least every 15 days, and a new one needs the
  owner's approval in the Webull App.
- The scheduled check runs at 08:20 and 18:20 ET. Each is one moment: a link that verified then is not known to
  work an hour later until something reads again.

Isolation from the order path. The files here are a store of their own. The order-capable code (``sgt.pilot``, off
unless ``SGT_PILOT_SCHWAB=1``) reads Schwab's credentials from the environment and from ``schwab_token.json``; a
hand-over writes neither, so a link existing can never give that code a sign-in. This module sends only what
``sgt.brokers.connect`` sends: GET, and POST to a broker's own token endpoint.

What each broker supports, as read on its own pages on 2026-12-05 (``SUPPORT``):
- Schwab: authorization-code sign-in in a browser, at the app's registered HTTPS callback; a refresh token that lasts
  7 days and cannot be renewed by a program, so the owner signs in again every week (Schwab's rule; no way around it
  is built). Where an individual's tokens may be stored is NOT verified: Schwab's developer portal refuses automated
  reading. The hand-over therefore asks the owner to confirm they read their app's terms.
- Webull: its FAQ says of the token "You can verify it on one machine and use it on another server, or after your IP
  address changes" and "A token becomes invalid after 15 consecutive days without any API call"; "Individual
  developers do not need to set up an IP whitelist" (the application form still offers optional IP segments: left
  empty). Of the keys it says: "Do not upload or store your App Key and App Secret on
  third-party platforms or hosted services (for example, QuantConnect or ChatGPT). Run your code on your own computer
  or your own server, and keep the credentials there." Whether a rented cloud machine that runs only the owner's code
  is their "own server" is the owner's reading of their agreement, not this program's: the hand-over shows the
  sentence and asks.
- Robinhood (read again 2026-12-12): its support pages name the supported clients, a list of AI apps "and any
  localhost platform". A program on the owner's Mac is that; a program running unattended on a rented server is not a
  documented client, so no runner link is built for it: ``handover robinhood`` says so and sends nothing. Its
  Customer Agreement (section 29) requires Robinhood's written consent for other API use.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from sgt.brokers import link_state, store_owner
from sgt.brokers.connect import schwab, webull
from sgt.brokers.connect.core import CONNECTED, EXPIRED, REFUSED, ReadOnlyHttp, Secrets, Status, printable
from sgt.brokers.link_state import NOT_LINKED, NOT_SUPPORTED, STATE, UNVERIFIED

STORE_ENV = "SGT_SECRET_STORE_DIR"
FOLDER = "broker_link"                              # under the secret store: never the folder the order path reads
PILOT_ENV = "SGT_PILOT_SCHWAB"
MAX_BUNDLE, MAX_VALUE = 16_384, 4096
BROKERS = ("schwab", "webull", "robinhood")

# broker -> (a runner link is built, why / what the broker's own pages say)
SUPPORT: dict[str, tuple[bool, str]] = {
    "schwab": (True, "sign-in in your browser every 7 days (Schwab's rule: a program cannot renew it); in between, "
                     "every read from the runner renews the 30-minute access token first, one read at a time. Its "
                     "check runs twice a day: each is one moment, not a standing connection"),
    "webull": (True, "the token is approved once in the Webull App and Webull says it can be used \"on another "
                     "server\"; it stays valid while it is used at least every 15 days, which the runner's twice-daily "
                     "check does (each check is one moment, not a standing connection)"),
    "robinhood": (False, "Robinhood's pages name the supported clients: a list of AI apps \"and any localhost "
                         "platform\". An unattended program on a rented server is not a documented client, so no "
                         "runner link is built; asking Robinhood's support for another platform is the documented "
                         "route. The Mac check (broker_setup.py connect / verify robinhood) is what exists"),
}
# What the owner is shown, and asked to confirm, before a sign-in leaves the Mac. The quoted sentences are the
# broker's own (read 2026-12-05); nothing here decides what the owner's agreement allows.
STORAGE: dict[str, str] = {
    "schwab": "Where Schwab lets an individual developer keep tokens is NOT verified by this program (Schwab's "
              "developer portal refuses automated reading). Read your app's terms at developer.schwab.com before you "
              "answer.",
    "webull": "Webull's FAQ: \"Do not upload or store your App Key and App Secret on third-party platforms or hosted "
              "services (for example, QuantConnect or ChatGPT). Run your code on your own computer or your own "
              "server, and keep the credentials there.\" The runner is a cloud machine you rent that runs only your "
              "code; whether that is your \"own server\" under your agreement is your reading, not this program's.",
}
# Every name a hand-over may carry, per broker; a bundle with any other name is refused whole.
NAMES: dict[str, tuple[str, ...]] = {
    "schwab": ("schwab_app_key", "schwab_app_secret", "schwab_callback_url", "schwab_refresh_token",
               "schwab_refresh_issued_at", "schwab_login_at"),
    "webull": ("webull_app_key", "webull_app_secret", "webull_access_token", "webull_token_expires"),
    "robinhood": (),
}
REQUIRED: dict[str, tuple[str, ...]] = {
    "schwab": ("schwab_app_key", "schwab_app_secret", "schwab_refresh_token", "schwab_login_at"),
    "webull": ("webull_app_key", "webull_app_secret", "webull_access_token"),
    "robinhood": (),
}
# What the Mac forgets once the runner holds the link (the renewable part: one holder, one writer). The app's key
# and secret stay on the Mac: the next sign-in needs them, and they are not renewable.
HANDED: dict[str, tuple[str, ...]] = {
    "schwab": ("schwab_refresh_token", "schwab_refresh_issued_at", "schwab_login_at"),
    "webull": ("webull_access_token", "webull_token_expires"),
    "robinhood": (),
}
MARK = "{}_runner_handed_at"                        # on the Mac, not a secret: when the link was handed over
PENDING = "{}_runner_pending_at"                    # on the Mac, not a secret: a hand-over was sent and not yet answered
# What makes two hand-overs the SAME sign-in. The runner never stores a hand-over of a sign-in it already holds: its
# own copy may have been renewed since, and the one in the repeat may be spent (owner 2026-12-06).
SAME: dict[str, tuple[str, ...]] = {"schwab": ("schwab_app_key", "schwab_login_at"),
                                    "webull": ("webull_app_key", "webull_access_token")}


def _broker_of(name: str) -> str | None:
    return next((b for b in BROKERS if name in NAMES[b]), None)


def check_bundle(broker: str, bundle: object) -> str:
    """"" when ``bundle`` is exactly a hand-over of ``broker``: known names only, the required ones present, every
    value a bounded string with no whitespace or control character. The reason otherwise; it never repeats a value."""
    if broker not in BROKERS or not SUPPORT[broker][0]:
        return f"no runner link is built for {printable(broker, 20)}"
    if not isinstance(bundle, dict) or not bundle:
        return "the hand-over is not a set of named values"
    extra = sorted(str(k) for k in bundle if k not in NAMES[broker])
    if extra:
        return f"the hand-over carries {len(extra)} name(s) that do not belong to {broker}"
    missing = [n for n in REQUIRED[broker] if not bundle.get(n)]
    if missing:
        return f"the hand-over lacks {', '.join(missing)}"
    for k, v in bundle.items():
        if not isinstance(v, str) or not v or len(v) > MAX_VALUE or re.search(r"[\s\x00-\x1f\x7f]", v):
            return f"the value of {k} is not usable (empty, too long, or it holds whitespace)"
    return ""


class FileSecrets:
    """The runner's store of handed-over sign-ins: one JSON file per broker in a 0700 folder, each 0600, replaced
    atomically. It answers only the names in ``NAMES``; anything else is not there (get) or refused (put)."""

    def __init__(self, root: Path) -> None:
        # mkdir(parents=True) gives a missing PARENT the default mode, so the secret store itself is made first,
        # private, when it does not exist yet (the token store of the order path makes it 0700 the same way)
        # 2026-12-14: only the store's own user gets past this line (sgt.brokers.store_owner: a root shell once
        # replaced the link file, and the job user could not read it)
        store_owner.require(Path(root), FOLDER)
        Path(root).mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = Path(root) / FOLDER
        self.root.mkdir(mode=0o700, exist_ok=True)
        os.chmod(self.root, 0o700)

    def _path(self, broker: str) -> Path:
        return self.root / f"{broker}.json"

    def _read(self, broker: str) -> dict[str, str]:
        p = self._path(broker)
        try:
            raw = p.read_bytes()
        except FileNotFoundError:
            return {}
        if len(raw) > MAX_BUNDLE:
            raise ValueError(f"the stored {broker} link is larger than a link can be")
        data = json.loads(raw)
        return {k: v for k, v in data.items() if k in NAMES[broker] and isinstance(v, str)} if isinstance(data, dict) else {}

    def _write(self, broker: str, data: dict[str, str]) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".link-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._path(broker))
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def linked(self, broker: str) -> bool:
        return self._path(broker).exists()

    def foreign(self, broker: str) -> str:
        """"" when ``broker``'s link file is this user's and private (or is not there); else the sentence. The file is
        not opened and not repaired: the job user cannot re-own it, and a wider mode is a fault to be seen."""
        try:
            s = os.lstat(self._path(broker))
        except FileNotFoundError:
            return ""
        me = os.geteuid()
        if s.st_uid != me:
            return (f"the link file belongs to user id {s.st_uid} and this check runs as user id {me}: it cannot be "
                    "read until its owner is put right")
        if stat.S_IMODE(s.st_mode) & 0o077:
            return f"the link file can be read by other users (mode {stat.S_IMODE(s.st_mode):04o}): it is not used until it is private"
        return ""

    def get(self, name: str) -> str | None:
        b = _broker_of(name)
        return self._read(b).get(name) if b else None

    def put(self, name: str, value: str) -> None:
        b = _broker_of(name)
        if b is None or not self.linked(b):
            raise ValueError(f"{name!r} is not a value of a linked broker")       # a renewal never creates a link
        cur = self._read(b)
        cur[name] = value
        self._write(b, cur)

    def delete(self, name: str) -> None:
        b = _broker_of(name)
        if b and self.linked(b):
            cur = self._read(b)
            if cur.pop(name, None) is not None:
                self._write(b, cur)

    def adopt(self, broker: str, bundle: object) -> str:
        """Replace ``broker``'s link with this hand-over. "" when stored; the reason when refused (nothing changes)."""
        why = check_bundle(broker, bundle)
        if not why:
            self._write(broker, dict(bundle))       # type: ignore[arg-type]
        return why

    def forget(self, broker: str) -> bool:
        """Delete ``broker``'s link from this machine. True when there was one."""
        try:
            self._path(broker).unlink()
            return True
        except FileNotFoundError:
            return False


def store_root() -> Path | None:
    v = os.environ.get(STORE_ENV)
    return Path(v) if v else None


@contextlib.contextmanager
def locked(root: Path) -> Iterator[None]:
    """One process at a time uses the links: the scheduled check, a hand-over and a removal never interleave (a
    renewal that is half done when a new sign-in arrives would store the older token over the newer one)."""
    store_owner.require(Path(root), FOLDER, f"{FOLDER}/.lock")
    Path(root).mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(root) / FOLDER
    folder.mkdir(mode=0o700, exist_ok=True)
    with os.fdopen(os.open(folder / ".lock", os.O_WRONLY | os.O_CREAT, 0o600), "w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def bundle_from(store: Secrets, broker: str) -> tuple[dict[str, str] | None, str]:
    """On the Mac: the hand-over of ``broker`` out of the keychain, or (None, why). Values stay in memory."""
    if not SUPPORT[broker][0]:
        return None, SUPPORT[broker][1]
    got = {n: v for n in NAMES[broker] if (v := store.get(n))}
    why = check_bundle(broker, got)
    return (None, why) if why else (got, "")


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _verify(broker: str, store: Secrets, now: datetime, clients: dict[str, Any],
            holdings_sink: Callable[[list[dict]], None] | None = None) -> Status:
    if broker == "schwab":
        http = clients.get("schwab_http") or ReadOnlyHttp(schwab.SCHWAB_BASE_URL, token_paths=(schwab.TOKEN_PATH,))
        try:
            return schwab.verify(store, http, now, token_client=clients.get("schwab_token_client"),
                                 holdings_sink=holdings_sink)
        finally:
            if "schwab_http" not in clients:
                http.close()
    return webull.verify(store, now, False, factory=clients.get("webull_factory"))


def check(broker: str, store: FileSecrets, now: datetime, before: dict | None = None,
          clients: dict[str, Any] | None = None, holdings_sink: Callable[[list[dict]], None] | None = None) -> dict:
    """One broker's link, as a row with no secret in it. A linked broker is verified read-only (that is also its
    renewal). ``before`` is the row of the last check: it carries the last success and the run of failures."""
    before = before if isinstance(before, dict) else {}
    row: dict[str, Any] = {"broker": broker, "checked_at": _iso(now), "last_ok_at": before.get("last_ok_at"),
                           "fails": 0, "expires_at": None, "capabilities": {}}
    if not SUPPORT[broker][0]:
        return {**row, "stage": NOT_SUPPORTED, "detail": SUPPORT[broker][1], "last_ok_at": None}
    if not store.linked(broker):
        return {**row, "stage": NOT_LINKED, "detail": "no sign-in has been handed to the runner", "last_ok_at": None}
    try:
        # 2026-12-14: a link file of another user (or one others can read) is said in words, and the broker is not asked
        why = store.foreign(broker)
        st = Status(broker, UNVERIFIED, "-", why) if why else _verify(broker, store, now, clients or {}, holdings_sink)
    except Exception as exc:  # noqa: BLE001 - one broker's failure is its row; it never stops the other, never raises a text
        st = Status(broker, UNVERIFIED, "-", f"the check stopped ({type(exc).__name__})")
    raw = st.capabilities or {}
    ok = st.stage == CONNECTED and "checked" not in raw
    # the verdict only: a capability's sentence can name the last digits of an account, and this row feeds the site
    caps = {k: link_state.verdict(raw[k]) for k in link_state.SHOWN if k in raw}
    stage = st.stage if st.stage in (CONNECTED, EXPIRED, REFUSED) and (ok or st.stage != CONNECTED) else UNVERIFIED
    return {**row, "stage": stage, "detail": printable(st.detail, 300), "expires_at": st.expires_at,
            "capabilities": caps if ok else {}, "last_ok_at": _iso(now) if ok else before.get("last_ok_at"),
            "fails": 0 if ok else int(before.get("fails") or 0) + 1}


def looks_secret(text: str) -> bool:
    """A token-like run, or a long run of digits (an account number): never written to the state.
    Security review 2026-12-05 (low): the first form of this (40 plain characters in a row) missed 32-character app
    keys, base64 with + / = and dotted tokens. Now: 32 plain characters in a row, or 24 of the wider token alphabet
    in a row that mix upper case, lower case and a digit (what an encoded token looks like and a path, a host name
    or a class name does not). It is a backstop: no raw value is ever put in a row."""
    if re.search(r"[A-Za-z0-9_\-]{32,}", text) or re.search(r"\b\d{8,}\b", text):
        return True
    return any(re.search(r"[a-z]", m) and re.search(r"[A-Z]", m) and re.search(r"\d", m)
               for m in re.findall(r"[A-Za-z0-9_\-+/=.]{24,}", text))


def write_state(rows: dict[str, dict], now: datetime, path: Path = STATE) -> dict:
    """Write the link state. A row that looks like it holds a credential or an account number is replaced by a row
    that says so: the state file is read by the site, so it is checked before it exists."""
    safe = {}
    for b, r in rows.items():
        if looks_secret(json.dumps(r, default=str)):
            r = {"broker": b, "checked_at": _iso(now), "stage": UNVERIFIED, "fails": int(r.get("fails") or 0),
                 "last_ok_at": r.get("last_ok_at") if not looks_secret(str(r.get("last_ok_at"))) else None,
                 "expires_at": None, "capabilities": {},
                 "detail": "the check's answer looked like it held a credential or an account number; not written"}
        safe[b] = r
    state = {"written_at": _iso(now), "order_path": "on" if os.environ.get(PILOT_ENV) == "1" else "off", "links": safe}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=1, default=str))
    os.replace(tmp, path)
    return state


HOLDINGS_NAME = "holdings.json"                     # beside the link state; read by sgt.brokers.holdings_state
HOLDINGS_SOURCES = {"schwab": schwab.HOLDINGS_SOURCE}


def write_holdings(rows: dict[str, dict], seen: dict[str, list[dict]], now: datetime, path: Path) -> dict:
    """What each linked broker's accounts hold, as read by THIS check (owner brief 2026-12-18 #69). For every broker
    checked now: a fresh read replaces the entry; a check that could not read keeps the last good read with its own
    time and says it was not refreshed (the page shows the age, never an empty account); a broker with no link on
    this machine has no entry (the reader says "not linked" / "local connection only"). No account number, hash or
    token: an entry that looks like it holds one is dropped and said. Owner-only file (0600), written whole."""
    try:
        raw = path.read_bytes()
        old = json.loads(raw) if len(raw) <= 2_000_000 else {}
    except (OSError, ValueError):
        old = {}
    brokers = dict(old.get("brokers")) if isinstance(old, dict) and isinstance(old.get("brokers"), dict) else {}
    for b, row in rows.items():
        if b in seen and row.get("stage") == CONNECTED:
            entry = {"source": HOLDINGS_SOURCES.get(b, "read-only"), "as_of": _iso(now), "checked_at": _iso(now),
                     "refreshed": True, "why": "", "accounts": seen[b]}
            # the TEXT fields only: a market value of eight digits is a number, not an account number
            words = " | ".join(str(v) for a in seen[b] for v in [a.get("label"), a.get("type")]
                               + [x for p in a.get("positions", []) for x in (p.get("symbol"), p.get("asset"))])
            if looks_secret(words):
                entry = {**entry, "accounts": [], "refreshed": False,
                         "why": "the answer looked like it held an account number or a credential; not written"}
            brokers[b] = entry
        elif row.get("stage") in (NOT_LINKED, NOT_SUPPORTED):
            brokers.pop(b, None)                     # nothing on this machine can read it: no stale copy is kept
        elif isinstance(brokers.get(b), dict):
            brokers[b] = {**brokers[b], "checked_at": _iso(now), "refreshed": False,
                          "why": printable(f"{row.get('stage')}: {row.get('detail') or 'no detail'}", 300)}
        else:
            brokers[b] = {"source": HOLDINGS_SOURCES.get(b, "read-only"), "as_of": None, "checked_at": _iso(now),
                          "refreshed": False, "why": printable(f"{row.get('stage')}: {row.get('detail') or 'no detail'}", 300),
                          "accounts": []}
    state = {"written_at": _iso(now), "brokers": brokers}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(state, indent=1, default=str))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return state


def _checks(store: FileSecrets, now: datetime, path: Path, only: str | None, clients: dict[str, Any] | None,
            say: Callable[[str], None] | None) -> dict:
    """Check every broker (or ``only``) and write the state. The caller holds the lock."""
    old = link_state.read(path).get("links", {})
    rows = {b: old[b] for b in BROKERS if isinstance(old.get(b), dict)}
    seen: dict[str, list[dict]] = {}
    for b in BROKERS:
        if only in (None, b):
            rows[b] = check(b, store, now, old.get(b), clients, holdings_sink=lambda accounts, b=b: seen.__setitem__(b, accounts))
            if say:
                say(f"{b}: {rows[b]['stage']}" + (f" ({rows[b]['detail']})" if rows[b].get("detail") else ""))
    state = write_state(rows, now, path)
    try:       # the holdings snapshot is the page's, not the link's: its failure never fails the link check
        write_holdings({b: r for b, r in rows.items() if only in (None, b)}, seen, now, path.with_name(HOLDINGS_NAME))
    except Exception as exc:  # noqa: BLE001 - said in the job's log; the link state above is already written
        if say:
            say(f"holdings snapshot not written ({type(exc).__name__})")
    return state


def run(store: FileSecrets, now: datetime, path: Path = STATE, only: str | None = None,
        clients: dict[str, Any] | None = None, say: Callable[[str], None] | None = None) -> dict:
    """The check: every broker (or ``only``), one after the other, under the lock; the state is written before the
    lock is let go. It is the scheduled job AND the way to read a broker at any other hour (``broker_runner.py check
    [broker]``): an access token is never stored, so every read renews first, and because every read is this one
    function under this one lock, a renewed sign-in is always stored before the next read starts. Returns the state."""
    with locked(store.root.parent):
        return _checks(store, now, path, only, clients, say)


def adopt(store: FileSecrets, broker: str, bundle: object, now: datetime, path: Path = STATE,
          clients: dict[str, Any] | None = None) -> tuple[int, str]:
    """Take a hand-over: store it, verify it read-only from this machine, and answer (exit code, one line with no
    secret). The whole of it runs under the lock, so no check and no other hand-over can come between its steps.

    What is true after each answer (owner 2026-12-06: "if transfer or verification fails, preserve a recoverable
    valid credential state"):
    - ``LINKED``: verified from here. The Mac deletes its renewable copy: this machine is the one holder.
    - ``HELD, not verified``: the broker RENEWED the sign-in for this machine (so the copy the Mac holds may be spent
      and this one is the only copy known to be current) but the read check did not complete. It is kept, never
      deleted; the Mac deletes its copy; the next check reports again.
    - ``NOT linked``: the broker did not accept it, or could not be reached, and nothing was renewed here. The copy
      sent is deleted, the link held before (if any) is put back exactly, and the Mac keeps its copy.
    - ``refused``: not a usable hand-over, or older than the sign-in already held. Nothing changes anywhere.
    A hand-over of the sign-in this machine already holds is never stored (and so never sent to the broker): the copy
    here may have been renewed since. That makes repeating a hand-over whose answer never arrived safe."""
    why = check_bundle(broker, bundle)
    if why:
        return 1, f"{broker}: refused: {why}; nothing was stored"
    sent: dict[str, str] = dict(bundle)             # type: ignore[arg-type]
    with locked(store.root.parent):
        held = store._read(broker) if store.linked(broker) else None
        before = link_state.read(path).get("links", {}).get(broker)
        same = held is not None and all(held.get(n) == sent.get(n) for n in SAME[broker])
        if held is not None and not same and broker == "schwab":
            have, new = schwab._when(held.get("schwab_login_at")), schwab._when(sent.get("schwab_login_at"))
            if have is not None and new is not None and new < have:
                return 1, (f"{broker}: refused: this machine already holds a newer sign-in than the one sent "
                           f"(signed in {have:%Y-%m-%d}); nothing changed")
        if not same:
            store._write(broker, sent)
        row = _checks(store, now, path, broker, clients, None)["links"][broker]
        words = f"{row['stage']}: {row.get('detail') or 'no detail'}"
        if row["stage"] == CONNECTED:
            return 0, (f"{broker}: LINKED and verified read-only from this machine"
                       + (f"; next sign-in due by {row['expires_at'][:16].replace('T', ' ')} UTC" if row.get("expires_at") else "")
                       + (" (this sign-in was already here; its renewed copy was kept)" if same else ""))
        if same:
            if row["stage"] == UNVERIFIED:
                return 0, (f"{broker}: HELD, not verified: this machine already holds this sign-in and could not verify "
                           f"it now ({words}). It keeps its copy; its next check reports again")
            return 1, (f"{broker}: NOT linked: this machine already holds this sign-in and the broker does not accept it "
                       f"({words}); nothing changed here. Sign in again on the Mac: broker_setup.py connect {broker}")
        if store._read(broker) != sent:             # a renewal was stored: this copy is the current one
            return 0, (f"{broker}: HELD, not verified: the broker renewed this sign-in for this machine, but the read "
                       f"check after it did not complete ({words}). This machine keeps it (it may be the only valid "
                       f"copy); its next check reports again")
        if held is not None:                        # nothing was renewed: put back what was here, and its row
            store._write(broker, held)
            if isinstance(before, dict):            # its row as it was: a failed hand-over is not that link's failure
                write_state({**link_state.read(path).get("links", {}), broker: before}, now, path)
            else:                                   # no row to put back (the state file was lost): check the link itself
                _checks(store, now, path, broker, clients, None)
        else:
            store.forget(broker)
            _checks(store, now, path, broker, clients, None)
        kept = "; the link held before was kept" if held is not None else ""
        if row["stage"] == UNVERIFIED:
            return 1, (f"{broker}: NOT linked: it could not be verified from this machine ({words}); the copy sent here "
                       f"was deleted{kept}. The Mac keeps its copy; if the broker refuses that copy at its next use, sign "
                       f"in again: broker_setup.py connect {broker}")
        return 1, (f"{broker}: NOT linked: the broker did not accept it from this machine ({words}); the copy sent here "
                   f"was deleted{kept}")


def forget(store: FileSecrets, broker: str, now: datetime, path: Path = STATE) -> tuple[int, str]:
    """Delete THIS machine's copy of a link. It does not withdraw the authorization at the broker: only the broker's
    own settings (or the sign-in lapsing) do that."""
    with locked(store.root.parent):
        had = store.forget(broker)
        row = _checks(store, now, path, broker, None, None)["links"][broker]
    return 0, (f"{broker}: " + ("this machine's copy of the link was deleted" if had else "there was no link")
               + f"; now {row['stage']}. The authorization at the broker itself is not withdrawn by this")

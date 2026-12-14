"""One bounded test of Schwab's streaming connection (owner 2026-12-13: "test the supported streaming connection ...
with bounded subscriptions and clean shutdown. Keep it isolated from trading decisions").

``run`` opens ONE socket to the address Schwab's own preferences answer gave this sign-in, logs in, subscribes at most
``MAX_KEYS`` symbols to two services (level-one equity quotes and minute candles), listens for ``LISTEN_S`` seconds,
logs out and closes. What it keeps is counts, statuses, field NUMBERS, value kinds and timings: never a price, the
access token, the customer / correlation identifiers or the full address. Nothing reads its result but the
measurement record; no book, order path or reader imports this module.

The access token travels on this socket, so the address is checked first: ``wss`` only, a host under schwab.com or
schwabapi.com (the address every other Schwab request of ours already uses) only, the standard port only. Anything else and nothing is sent. Only four (service, command) pairs can be sent at
all (``ALLOWED``); the streamer's account-activity service is not among them.

The request shapes and the field numbers were written from the published streamer interface as known on 2026-12-13
and are NOT confirmed against Schwab's documentation (its portal refuses automated reading): the record keeps every
answer code and every field number that came back, so the record itself confirms or refutes them.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from typing import Any, Callable
from urllib.parse import urlsplit

from sgt.brokers.connect.core import printable

ALLOWED = frozenset({("ADMIN", "LOGIN"), ("ADMIN", "LOGOUT"), ("LEVELONE_EQUITIES", "SUBS"), ("CHART_EQUITY", "SUBS")})
HOST = r"(?:[a-z0-9-]{1,40}\.){1,3}(?:schwab|schwabapi)\.com"   # schwabapi.com is where the token already goes
PATH = r"(?:/[A-Za-z0-9_-]{1,40}){0,3}"
LISTEN_S, MAX_KEYS, MAX_FRAMES, MAX_FRAME_BYTES, MAX_TIMINGS = 45.0, 10, 4000, 1_000_000, 20_000
ANSWER_S, RECV_S = 10.0, 2.0
# Field numbers as third-party clients publish them (Schwab's own guide was not readable by this program): symbol,
# bid, ask, last, bid size, ask size, volume, last size, 33, quote time, trade time. Seen on Schwab 2026-12-13: 34 and
# 35 are times in milliseconds; 33 came back as a number, so its meaning is not known here. Size units: not verified.
QUOTE_FIELDS = "0,1,2,3,4,5,8,9,33,34,35"
CHART_FIELDS = "0,1,2,3,4,5,6,7"
COMPARE = ("1", "2", "3", "4", "5")              # handed back in memory only, to compare with the request-answer quote
SYMBOL = r"[A-Z]{1,5}"


def address(info: object) -> tuple[str, str] | None:
    """(address, host) when the streamer address is Schwab's own; None otherwise (nothing is then sent)."""
    raw = info.get("streamerSocketUrl") if isinstance(info, dict) else None
    if not isinstance(raw, str) or len(raw) > 200:
        return None
    try:
        u = urlsplit(raw)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return None
    if u.scheme != "wss" or u.username or u.password or u.query or u.fragment or port not in (None, 443):
        return None
    if not re.fullmatch(HOST, host) or not re.fullmatch(PATH, u.path or ""):
        return None
    return f"wss://{host}{u.path or ''}", host


class _Socket:
    """The real socket (the ``websockets`` library's blocking client). ``max_size`` makes the library refuse a frame
    larger than ``MAX_FRAME_BYTES`` before it is held in memory (it closes the connection instead), and its receive
    queue holds a few frames at most: what a peer can make this process keep is bounded by the library, not by a
    check made after the fact."""

    def __init__(self, url: str) -> None:
        from websockets.sync.client import connect       # imported here so nothing else loads it

        self._conn = connect(url, max_size=MAX_FRAME_BYTES, max_queue=16, open_timeout=ANSWER_S, close_timeout=5.0,
                             user_agent_header=None, compression=None)
        self._wait = ANSWER_S

    def settimeout(self, seconds: float) -> None:
        self._wait = seconds

    def send(self, text: str) -> None:
        self._conn.send(text)

    def recv(self) -> object:
        return self._conn.recv(timeout=self._wait)

    def close(self) -> None:
        self._conn.close()


def _open(url: str) -> _Socket:
    return _Socket(url)


def _timed_out(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError)


def _kind(v: object) -> str:
    if isinstance(v, bool):
        return "flag"
    if isinstance(v, (int, float)):
        return "time" if 1e11 < v < 1e14 else "number"
    return "text" if isinstance(v, str) else "other"


def _stats(xs: list[float]) -> dict:
    return {"n": len(xs), "median": round(statistics.median(xs), 2) if xs else None, "max": round(max(xs), 2) if xs else None}


def run(info: object, token: str, names: list[str], *, connect: Callable[[str], Any] = _open, listen_s: float = LISTEN_S,
        clock: Callable[[], float] = time.time, mono: Callable[[], float] = time.monotonic) -> tuple[dict, dict]:
    """(record, first values). The first values ({symbol: {field number: value}} for ``COMPARE``) are for an in-memory
    comparison by the caller and are never written anywhere."""
    keys = [s for s in dict.fromkeys(names) if isinstance(s, str) and re.fullmatch(SYMBOL, s)][:MAX_KEYS]
    rec: dict[str, Any] = {"status": "started", "asked": len(keys), "frames": 0, "heartbeats": 0, "sent": [], "closed": False}
    where = address(info)
    ids = [info.get(k) if isinstance(info, dict) else None for k in
           ("schwabClientCustomerId", "schwabClientCorrelId", "schwabClientChannel", "schwabClientFunctionId")]
    if where is None:
        return {**rec, "status": "address refused: not a Schwab streaming address"}, {}
    if not all(isinstance(v, str) and 0 < len(v) <= 200 for v in ids) or not keys:
        return {**rec, "status": "no streamer details" if keys else "no symbols"}, {}
    customer, correl, channel, function = ids
    rec["host"] = where[1]
    answers: dict[str, int | None] = {}
    first: dict[str, dict] = {}
    updates: dict[str, int] = {}
    candles: dict[str, int] = {}
    numbers: dict[str, dict[str, int]] = {}
    kinds: dict[str, dict[str, str]] = {}
    delayed = {"true": 0, "false": 0}
    lags: list[float] = []
    quote_lags: list[float] = []
    gaps: list[float] = []
    state = {"last": None, "first_data": None, "subs_at": None, "why": None}

    try:
        ws = connect(where[0])
    except Exception as exc:  # noqa: BLE001 - a refused connection is a recorded state of a measurement
        return {**rec, "status": "no connection", "error": type(exc).__name__}, {}

    def send(rid: int, service: str, command: str, params: dict) -> None:
        if (service, command) not in ALLOWED:
            raise PermissionError("not a reviewed streamer request")
        ws.send(json.dumps({"requests": [{"requestid": str(rid), "service": service, "command": command,
                                          "SchwabClientCustomerId": customer, "SchwabClientCorrelId": correl, "parameters": params}]}))
        rec["sent"].append(f"{service} {command}")

    def take(frame: object) -> None:
        at, m = clock(), mono()
        if state["last"] is not None:
            gaps.append(m - state["last"])
        state["last"] = m
        rec["frames"] += 1
        if isinstance(frame, bytes):
            frame = frame.decode("utf-8", "replace")
        if not isinstance(frame, str) or len(frame) > MAX_FRAME_BYTES:
            return
        try:
            msg = json.loads(frame)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        for r in msg.get("response") if isinstance(msg.get("response"), list) else []:
            if isinstance(r, dict) and isinstance(r.get("content"), dict):
                code = r["content"].get("code")
                answers[str(r.get("requestid"))[:4]] = code if isinstance(code, int) and not isinstance(code, bool) else None
                text = r["content"].get("msg")
                if r.get("command") == "LOGIN" and isinstance(text, str):
                    found = re.search(r"status=([A-Za-z]{1,6})", text)
                    rec["permission"] = found.group(1) if found else None
                    if code != 0:
                        state["why"] = printable(text.replace(token, "<hidden>"), 80)
        rec["heartbeats"] += len(msg["notify"]) if isinstance(msg.get("notify"), list) else 0
        for d in msg.get("data") if isinstance(msg.get("data"), list) else []:
            if not isinstance(d, dict) or not isinstance(d.get("content"), list):
                continue
            service = printable(d.get("service"), 24)
            if state["first_data"] is None and state["subs_at"] is not None:
                state["first_data"] = round(m - state["subs_at"], 2)
            if isinstance(d.get("timestamp"), (int, float)) and 1e11 < d["timestamp"] < 1e14 and len(lags) < MAX_TIMINGS:
                lags.append(at - d["timestamp"] / 1000)
            for row in d["content"][:200]:
                if not isinstance(row, dict) or not isinstance(row.get("key"), str) or row["key"] not in keys:
                    continue
                sym = row["key"]
                book = updates if service == "LEVELONE_EQUITIES" else candles
                book[sym] = book.get(sym, 0) + 1
                if isinstance(row.get("delayed"), bool):
                    delayed["true" if row["delayed"] else "false"] += 1
                for k, v in list(row.items())[:80]:
                    if isinstance(k, str) and k.isdigit() and len(k) <= 3:
                        numbers.setdefault(service, {})[k] = numbers.setdefault(service, {}).get(k, 0) + 1
                        kinds.setdefault(service, {}).setdefault(k, _kind(v))
                if service == "LEVELONE_EQUITIES":
                    if sym not in first:
                        first[sym] = {k: row[k] for k in COMPARE if isinstance(row.get(k), (int, float)) and not isinstance(row.get(k), bool)}
                    if _kind(row.get("34")) == "time" and len(quote_lags) < MAX_TIMINGS:
                        quote_lags.append(at - row["34"] / 1000)

    def listen(until: float, done: Callable[[], bool]) -> None:
        while mono() < until and rec["frames"] < MAX_FRAMES and not done():
            try:
                take(ws.recv())
            except Exception as exc:  # noqa: BLE001 - a quiet socket is normal; anything else ends the listening, recorded
                if not _timed_out(exc):
                    rec["error"] = type(exc).__name__
                    return

    try:
        send(0, "ADMIN", "LOGIN", {"Authorization": token, "SchwabClientChannel": channel, "SchwabClientFunctionId": function})
        listen(mono() + ANSWER_S, lambda: "0" in answers)
        rec["login_code"] = answers.get("0")
        if answers.get("0") != 0:
            rec["status"] = "login refused" if "0" in answers else "no answer to the login"
            if state["why"]:
                rec["why"] = state["why"]
        else:
            ws.settimeout(RECV_S)
            send(1, "LEVELONE_EQUITIES", "SUBS", {"keys": ",".join(keys), "fields": QUOTE_FIELDS})
            send(2, "CHART_EQUITY", "SUBS", {"keys": ",".join(keys), "fields": CHART_FIELDS})
            state["subs_at"] = mono()
            listen(state["subs_at"] + max(1.0, min(listen_s, 120.0)), lambda: False)
            rec["listened_s"] = round(mono() - state["subs_at"], 1)
            send(3, "ADMIN", "LOGOUT", {})
            listen(mono() + 5.0, lambda: "3" in answers)
            rec["logout_code"] = answers.get("3")
            rec["status"] = "done"
    except Exception as exc:  # noqa: BLE001 - recorded, and the socket is still closed below
        rec["status"], rec["error"] = "error", type(exc).__name__
    finally:
        try:
            ws.close()
            rec["closed"] = True
        except Exception as exc:  # noqa: BLE001 - recorded: an unclosed socket must be visible in the record
            rec["close_error"] = type(exc).__name__
    rec.update({
        "subscriptions": {"LEVELONE_EQUITIES": answers.get("1"), "CHART_EQUITY": answers.get("2")},
        "quote_updates": dict(sorted(updates.items())), "symbols_with_quote_updates": len(updates),
        "candle_messages": dict(sorted(candles.items())), "symbols_with_candles": len(candles),
        "field_numbers": {s: dict(sorted(v.items(), key=lambda kv: int(kv[0]))) for s, v in numbers.items()},
        "field_kinds": {s: dict(sorted(v.items(), key=lambda kv: int(kv[0]))) for s, v in kinds.items()},
        "marked_delayed": delayed, "first_data_s": state["first_data"],
        "delivery_lag_s": _stats(lags), "quote_time_lag_s": _stats(quote_lags), "gap_between_frames_s": _stats(gaps),
    })
    return rec, first

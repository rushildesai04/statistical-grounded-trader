"""The Desk page (owner 2026-12-23): every alert followed through heard / rules / quote / traded / result, a silent
session said as such, the page rendered safely, and the template pinned statically (it sanitises only in a browser)."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sgt.ops import chartserver, desk
from sgt.ops.store import OpsStore

TEMPLATE = Path(desk.TEMPLATE)
NOW = datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)


def _db(tmp_path) -> OpsStore:
    db = OpsStore(tmp_path / "ops.db")
    c = sqlite3.connect(db.path)
    for i, (sym, session, status, reason, net) in enumerate([
            ("AAA", "2026-12-17", "filtered", "price 0.7800 outside $1-50", None),
            ("BBB", "2026-12-17", "skipped", "no trade print within 5 min (halted or no quote)", None),
            ("CCC", "2026-12-17", "settled", "60 min", 0.10),
            ("DDD", "2026-12-18", "settled", "stop (official tape, seen late)", -0.20),
            ("EEE", "2026-12-18", "open", None, None)]):
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, "
                  "weight, net, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (sym, session, "new_high", f"{session}T15:0{i}:00+00:00", "SECRET-CHANNEL", 9000 + i, status, reason,
                   0.0125, net, f"{session}T15:0{i}:01+00:00"))
    for session, ret in (("2026-12-17", 0.01), ("2026-12-18", -0.02), ("2026-12-21", 0.0), ("2026-12-22", 0.03)):
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES ('megacap_long',?,?,?,'{}')",
                  (session, 100000.0, ret))
    c.commit()
    c.close()
    return db


def test_each_alert_is_placed_at_the_step_where_it_stopped_and_days_add_up(tmp_path):
    d = desk.data(_db(tmp_path), NOW)
    assert d["sessions"] == ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"] and d["errors"] == []
    assert {a["symbol"]: a["stage"] for a in d["alerts"]} == {"AAA": "rules", "BBB": "quote", "CCC": "result",
                                                               "DDD": "result", "EEE": "traded"}
    day = {x["session"]: x for x in d["days"]}
    a, b = day["2026-12-17"], day["2026-12-18"]
    assert (a["heard"], a["rules"], a["quote"], a["traded"], a["result"], a["wins"], a["losses"]) == (3, 1, 1, 1, 1, 1, 0)
    assert (b["heard"], b["traded"], b["result"], b["open"], b["losses"], b["stops"]) == (2, 2, 1, 1, 1, 1)
    for x in d["days"]:                                    # every heard alert is in exactly one step
        assert x["heard"] == x["rules"] + x["quote"] + x["traded"] and x["traded"] == x["result"] + x["open"]
    assert abs(a["book_pct"] - 0.10 * 0.0125) < 1e-12 and abs(b["book_pct"] + 0.20 * 0.0125) < 1e-12


def test_a_session_with_no_alert_is_named_not_left_out(tmp_path):
    d = desk.data(_db(tmp_path), NOW)
    assert d["feed"]["silent"] == ["2026-12-21", "2026-12-22"]
    assert d["feed"]["last_alert"].startswith("2026-12-18") and d["feed"]["catchup_ok"] is None


def test_books_are_compared_over_the_same_sessions_and_the_channel_is_never_sent(tmp_path):
    db = _db(tmp_path)
    d = desk.data(db, NOW)
    books = {b["key"]: b for b in d["books"]}
    assert abs(books["megacap_long"]["ret"] - (1.01 * 0.98 * 1.0 * 1.03 - 1)) < 1e-12 and books["megacap_long"]["sessions"] == 4
    assert abs(books["fade"]["ret"] - (0.10 - 0.20) * 0.0125) < 1e-12 and books["fade"]["sessions"] == 2
    assert [b["ret"] for b in d["books"]] == sorted((b["ret"] for b in d["books"]), reverse=True)
    html = desk.build(db, NOW)
    assert "SECRET-CHANNEL" not in html and "message_id" not in html and "channel" not in json.dumps(d["alerts"])


def test_untrusted_text_can_never_end_the_script_and_bad_numbers_become_blanks():
    html = desk.render({"generated": NOW.isoformat(), "sessions": [], "stages": list(desk.STAGES), "days": [], "books": [],
                        "feed": {}, "errors": [],
                        "alerts": [{"id": 1, "symbol": "</script><script>alert(1)</script>", "net": float("nan")}]})
    assert html.count("</script>") == 2 and "\\u003c/script>\\u003cscript>alert(1)" in html   # the page's own two
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1))
    assert data["alerts"][0]["net"] is None and html.startswith("<!doctype html>")


def test_the_template_writes_text_only_loads_no_outside_script_and_never_holds_the_secret_path():
    js = TEMPLATE.read_text() + desk.SCRIPT.read_text()          # the page and its script, as shipped
    for sink in ("innerHTML", "insertAdjacentHTML", "document.write", "outerHTML", "eval(", "new Function"):
        assert sink not in js, sink
    assert re.search(r"const el = \(tag, cls, text\) => \{[^}]*e\.textContent = text", js)
    assert "/*DESK*/null" in js and js.count("<script") == 2 and "<script src" not in js      # its own two; none from a host
    assert 'location.pathname.replace(/\\/desk\\/?$/, "")' in js and "fly.dev" not in js
    assert "token" not in js.lower().replace("/*sgt-tokens*/", "")             # the design-token marker is not a secret
    assert "/*DESK-JS*/" in TEMPLATE.read_text() and "</script" not in desk.SCRIPT.read_text()
    assert "prefers-reduced-motion" in js                                      # the animations can be turned off
    for part in ('id="feed"', 'id="strip"', 'id="pipe"', 'id="field"', 'id="curves"', 'id="stats"', 'id="borrow"', 'id="detail"', 'id="reasons"', 'id="exits"',
                 'id="log"', 'id="books"', 'id="problems"'):
        assert part in js, part


def test_the_server_serves_the_desk_under_the_secret_path_only(tmp_path):
    token = "t" * 40
    page = tmp_path / "desk.html"
    page.write_text("<!doctype html>desk")
    handler = chartserver.make_handler(token, desk=page)
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        for path in (f"/{token}/desk", f"/{token}/desk/"):
            with urllib.request.urlopen(base + path, timeout=5) as r:      # noqa: S310 - the test's own server
                assert r.status == 200 and r.read() == b"<!doctype html>desk"
                assert "default-src 'none'" in r.headers["Content-Security-Policy"]
        try:
            urllib.request.urlopen(base + "/desk", timeout=5)               # noqa: S310
            raise AssertionError("served without the secret path")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_borrow_group_comes_from_the_fact_recorded_at_the_alert():
    assert desk.cohort_of(None, None) == "unknown" and desk.cohort_of(0, 250.0) == "none"
    assert desk.cohort_of(5000, 100.0) == "hf" and desk.cohort_of(5000, 99.9) == "lf" and desk.cohort_of(5000, None) == "lf"


def test_the_page_carries_its_script_the_stop_and_the_alert_longs_book(tmp_path):
    db = _db(tmp_path)
    c = sqlite3.connect(db.path)
    c.execute("UPDATE fade_trades SET ib_avail = 8000, ib_fee = 390.0 WHERE symbol = 'CCC'")
    for i, (session, net, weight) in enumerate((("2026-12-17", -0.04, 0.05), ("2026-12-18", 0.02, 0.05), ("2026-12-18", None, 0.05))):
        c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, weight, net, created_at) VALUES (?,?,?,?,?,?,?)",
                  (i + 1, "LLL", session, "settled" if net is not None else "open", weight, net, session))
    c.commit()
    c.close()
    d = desk.data(db, NOW)
    assert {a["symbol"]: a["cohort"] for a in d["alerts"]}["CCC"] == "hf" and d["alerts"][0]["cohort"] == "unknown"
    books = {b["key"]: b for b in d["books"]}
    assert abs(books["long"]["ret"] - (-0.04 + 0.02) * 0.05) < 1e-12 and books["long"]["sessions"] == 2
    assert [p[0] for p in books["long"]["curve"]] == d["sessions"]
    assert d["stop"] == 0.20 and d["hf_fee"] == 100.0 and d["hold_after"] == "2026-12-18"
    html = desk.build(db, NOW)
    assert "/*DESK-JS*/" not in html and "function fieldFrame(" in html and html.count("</script>") == 2

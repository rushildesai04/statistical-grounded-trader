"""The Books page file (owner 2026-12-05): rendered safely, the owner-setup list bounded and kept apart from alerts,
and the template pinned statically (the page's sanitisation runs only in a browser)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from sgt.ops import books_page

TEMPLATE = Path(books_page.TEMPLATE)


def test_untrusted_text_can_never_end_the_script_and_bad_numbers_become_blanks():
    html = books_page.render({"books": [{"key": "x", "name": "</script><script>alert(1)</script>", "value": float("nan")}],
                              "episodes": [], "events": [], "errors": [], "reliable": [], "setup": []})
    assert html.count("</script>") == 2 and "\\u003c/script>\\u003cscript>alert(1)" in html   # the page's own two
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1))
    assert data["books"][0]["value"] is None and html.startswith("<!doctype html>")


def test_the_template_writes_text_only_and_never_holds_the_secret_path():
    js = TEMPLATE.read_text()
    for sink in ("innerHTML", "insertAdjacentHTML", "document.write", "outerHTML", "eval(", "new Function"):
        assert sink not in js, sink
    assert re.search(r"const el = \(tag, cls, text\) => \{[^}]*e\.textContent = text", js)
    # links to the other pages are built from the address the page was opened at; no token is ever written in it
    assert 'location.pathname.replace(/\\/books\\/?$/, "")' in js and "fly.dev" not in js
    assert "token" not in js.lower().replace("/*sgt-tokens*/", "")             # the design-token marker is not a secret
    assert "/*BOOKS*/null" in js and js.count("<script") == 2 and "<script src" not in js   # its own two; none from a host
    # a spreadsheet must never run an exported cell as a formula
    assert re.search(r"/\^\[=\+\\-@\\t\\r\]/\.test\(s\)\) s = \"'\" \+ s", js)
    for part in ('id="positions"', 'id="history"', 'id="detail"', 'id="f-book"', 'id="f-symbol"', 'id="f-from"', 'id="f-to"',
                 'id="f-side"', 'id="f-kind"', 'id="export"', 'id="older"', 'id="hist-empty"', 'id="problems"', 'id="setup"'):
        assert part in js, part


def test_the_setup_list_is_bounded_plain_and_drops_what_is_done(tmp_path):
    p = tmp_path / "owner_setup.json"
    p.write_text(json.dumps({"items": [
        {"id": "a", "title": "Schwab app", "action": "x" * 900, "since": "2026-12-04T10:00"},
        {"id": "b", "title": "done thing", "action": "y", "done": "2026-12-05"},
        *[{"id": f"n{i}", "title": f"t{i}", "action": "z"} for i in range(40)]]}))
    items = books_page.setup_items(p)
    assert items[0] == {"id": "a", "title": "Schwab app", "action": "x" * 400, "since": "2026-12-04", "kind": "action",
                        "state": "", "link": ""}
    assert len(items) == 19 and all(i["title"] != "done thing" for i in items)          # 20 read, one of them done
    assert books_page.setup_line(p) == ("Setup waiting on you: 19 (not alerts; nothing is failing). "
                                        "List and steps: site, Books page.")


def test_a_missing_or_broken_setup_list_is_empty_and_never_raises(tmp_path):
    assert books_page.setup_items(tmp_path / "none.json") == [] and books_page.setup_line(tmp_path / "none.json") is None
    for text in ("{", "[]", '{"items": 5}', '{"items": [{"id": 1}]}', '{"items": ["x"]}'):
        p = tmp_path / "bad.json"
        p.write_text(text)
        assert books_page.setup_items(p) == [], text
    big = tmp_path / "big.json"
    big.write_text(json.dumps({"items": [{"id": "a", "title": "t", "action": "x" * 60_000}]}))
    assert books_page.setup_items(big) == []


def test_the_shipped_setup_list_reads_and_names_no_credential_or_account():
    items = books_page.setup_items()
    assert items and all(set(i) == {"id", "title", "action", "since", "kind", "state", "link"} for i in items)
    assert [i["title"] for i in items if i["kind"] == "broker"] == ["Charles Schwab", "Webull", "Robinhood"]
    assert all(i["link"].startswith("https://") for i in items if i["kind"] == "broker")
    rh = next(i for i in items if i["title"] == "Robinhood")
    assert "not signed in" in rh["state"] and "is not a sign-in" in rh["action"]          # discovery is never called a login
    text = json.dumps([{k: v for k, v in i.items() if k != "link"} for i in items]).lower().replace("https://127.0.0.1:8182", "")
    for word in ("password", "secret", "account number", "@", "http"):
        assert word not in text, word


def test_the_setup_list_is_copied_into_the_runner_image_where_the_code_looks_for_it():
    """2026-12-05, found before the first deploy: the image copied only config/models, so on the runner the list
    would have been missing and the page and the report would have shown no setup at all, silently."""
    root = Path(__file__).resolve().parents[2]
    docker = (root / "deploy" / "fly" / "Dockerfile").read_text()
    rel = books_page.SETUP.relative_to(root).as_posix()
    assert rel == "config/owner_setup.json" and f"COPY {rel} /app/{rel}" in docker
    assert "COPY src /app/src" in docker and "COPY scripts /app/scripts" in docker      # the page, its template, its script
    # the build context is an allow-list: a file the image copies must be let through it, or the build itself fails
    allowed = [ln[1:].strip() for ln in (root / ".dockerignore").read_text().splitlines() if ln.startswith("!")]
    for src in re.findall(r"^COPY (?!--from)(.+?) /app/", docker, flags=re.M):
        for one in src.split():
            assert any(one == a or one.startswith(a.rstrip("/") + "/") for a in allowed), f"{one} is not let through .dockerignore"


def test_a_setup_link_is_kept_only_when_it_is_an_official_https_address(tmp_path):
    p = tmp_path / "owner_setup.json"
    links = ["https://developer.schwab.com", "https://developer.webull.com/apply", "https://robinhood.com",
             "http://developer.schwab.com", "https://evil.example/x", "javascript:alert(1)", "https://robinhood.com.evil.example",
             "https://developer.schwab.com/?next=//evil", "https://user@robinhood.com", "/secret/books", ""]
    p.write_text(json.dumps({"items": [{"id": f"i{k}", "kind": "broker", "title": "t", "action": "a", "state": "s" * 300, "link": x}
                                      for k, x in enumerate(links)]}))
    got = books_page.setup_items(p)
    assert [i["link"] for i in got] == links[:3] + [""] * 8 and all(len(i["state"]) == 120 and i["kind"] == "broker" for i in got)


def test_every_page_gets_the_one_design_system_and_no_marker_is_left_or_comes_from_data():
    from sgt.ops import theme

    tokens, polish = theme.parts()
    assert "--accent:" in tokens and ':root[data-theme="light"]' in tokens and "prefers-reduced-motion" in polish
    lab = (Path(theme.__file__).parents[1] / "lab" / "lab.html").read_text()
    main = (Path(theme.__file__).with_name("templates") / "trade_charts.html").read_text()
    for name, raw in (("books", TEMPLATE.read_text()), ("fade tape", main), ("lab", lab)):
        for marker in ("<!--SGT-FONTS-->", "/*SGT-TOKENS*/", "/*SGT-POLISH*/", "/*SGT-THEME-EARLY*/"):
            assert raw.count(marker) == 1, (name, marker)
        assert not re.search(r"#[0-9a-fA-F]{6}\b", re.sub(r"<linearGradient.*?</linearGradient>", "", raw, flags=re.S)), name   # no colour of its own
        done = theme.apply(raw)
        assert "SGT-TOKENS" not in done and "SGT-POLISH" not in done and "SGT-FONTS" not in done and "SGT-THEME" not in done
        assert done.count("Space+Grotesk") == 1 and "@keyframes ping" not in polish
    # a marker inside the data is data: the payload goes in after the theme, escaped
    html = books_page.render({"books": [{"key": "x", "name": "/*SGT-POLISH*/ <!--SGT-FONTS-->"}], "episodes": [], "events": [],
                              "errors": [], "reliable": [], "setup": []})
    assert html.count("/*SGT-POLISH*/") == 1 and "\\u003c!--SGT-FONTS-->" in html
    # nothing pulses to suggest live data, and money is written once
    assert ".dot::after { content: none; animation: none; }" in polish
    assert "node.textContent = fmt(to);\n}" in main and "requestAnimationFrame(step)" not in main


def test_the_page_shows_capital_and_return_per_book_and_how_a_trade_was_booked():
    """Owner 2026-12-05: each book's allocated capital beside its dollars and its return; the headline is said to be a
    sum of separate books; a late-booked trade's detail tells its four facts apart. Template-level: the sections and
    the words exist, and every figure in them is written as text from the data (never a number typed into the page)."""
    t = (Path(books_page.__file__).parent / "templates" / "books.html").read_text()
    for must in ('id="capital"', 'id="cap-table"', 'id="cap-note"', "renderCapital()", "Allocated (simulated)", "Return on its own capital",
                 'id="d-booking-wrap"', '"trade date"', '"booked dollars"', '"reconstructed comparison"', "not booked anywhere",
                 "no total row is shown", "of its own"):
        assert must in t, must
    assert "cap.note" in t and "b.pilot.usd" in t and "b.pilot.note" in t          # the words come from the data
    assert "$2,000" not in t.split("<script>")[1].replace("the pilot design's $2,000 is not applied", "")   # one stated sentence only


def test_fade_tape_never_shows_zero_dollars_when_it_could_not_draw_and_fits_a_phone():
    """Seen on the deployed page in a real browser, 2026-12-05: with the chart library blocked the tiles read "$0" and
    "0 trades" (nothing had been counted), and at 390 px the one column was 16 px wider than the screen."""
    t = (Path(books_page.__file__).parent / "templates" / "trade_charts.html").read_text()
    assert 'id="s-usd">–</span>' in t and 'id="s-n">–</span>' in t and 'id="s-usd">$0' not in t
    assert "no figure above is a result" in t and 'setAttribute("role", "alert")' in t
    assert "grid-template-columns: minmax(0, 1fr); }" in t.split(".wrap {")[1].split("}")[0] + "}"


def test_the_page_shows_what_this_server_holds_of_each_broker_and_a_link_that_needs_the_owner(tmp_path):
    """Owner 2026-12-05: "show the actual connection state"; expiry and refusal are reported. The page reads the state
    the scheduled check wrote (no secret in it); a missing or broken state is an empty table, never a stopped page."""
    from datetime import datetime, timezone

    from sgt.brokers import link_state

    now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    rows, needs = books_page.broker_links(now, tmp_path)                       # never written: three "not linked" rows
    assert [r["stage"] for r in rows[1:]] == [link_state.NOT_LINKED] * 3 and rows[0]["ever"] is False and needs == []
    d = tmp_path / "brokers"
    d.mkdir()
    (d / "runner_link.json").write_text(json.dumps({"written_at": "2026-12-07T13:20:00+00:00", "order_path": "off", "links": {
        "schwab": {"stage": "expired", "checked_at": "2026-12-07T13:20:00+00:00", "detail": "the weekly sign-in lapsed", "fails": 1}}}))
    rows, needs = books_page.broker_links(now, tmp_path)
    assert rows[1]["tone"] == "bad" and rows[1]["words"] == "expired" and len(needs) == 1 and needs[0].startswith("Charles Schwab runner link")
    (d / "runner_link.json").write_text("{not json")
    assert books_page.broker_links(now, tmp_path)[1] == []
    t = (Path(books_page.__file__).parent / "templates" / "books.html").read_text()
    for must in ('id="links-table"', "renderLinks()", "DATA.link_needs", "Order submission from this server is", "head.order_path"):
        assert must in t, must


def test_the_rendered_page_carries_the_six_overview_sections_in_order_and_the_file_sections(tmp_path):
    """Owner brief 2026-12-18 (W2): the page is the overview of the whole system. The six sections appear in the
    fixed order, the options and broker-paper files are read when present, and the rename leaves no "long calls"."""
    import json as _json
    from datetime import datetime, timezone

    from sgt.ops import book_status, positions
    from sgt.ops.store import OpsStore

    # the production layout: the ops database is reports/ops/ops.db and the page derives its root (the reports
    # folder) from it; no root is handed in, so a reader that looks anywhere else finds nothing and this test fails
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    now = datetime(2026, 11, 20, 3, 0, tzinfo=timezone.utc)
    (tmp_path / "reports" / "options_book").mkdir(parents=True)
    (tmp_path / "reports" / "options_book" / "book.json").write_text(_json.dumps({
        "rule": "buy one call at entry", "strategy": {"key": "k", "name": "Turn-of-month call", "underlying": "SPY",
                                                      "spec": [["entry", "T-2"]]},
        "state": "flat", "positions": [], "orders": [], "events": [], "marks": [], "limitations": [], "errors": []}))
    (tmp_path / "reports" / "pilot_paper").mkdir(parents=True)
    (tmp_path / "reports" / "pilot_paper" / "state.json").write_text(_json.dumps({
        "venue": "alpaca-paper", "strategy": "fade", "cap": 4000.0, "positions": [], "orders": [],
        "reconcile": None, "check": None, "kill": False, "limitations": [], "errors": []}))
    data = positions.build(db, now, setup=[])
    assert data["options"]["present"] and data["pilot_paper"]["present"]
    html = books_page.render(data)
    titles = [g["title"] for g in book_status.GROUPS]
    idx = [html.find(t) for t in titles]
    assert all(i >= 0 for i in idx) and idx == sorted(idx)          # all present and in the fixed order
    assert book_status.OPTIONS_LABEL in html and book_status.PILOT_PAPER_LABEL in html
    assert "Turn-of-month call" in html and "alpaca-paper" in html
    assert "long calls" not in html and html.startswith("<!doctype html>")


def test_the_books_template_renders_the_overview_groups_and_the_file_sections_as_text():
    t = (Path(books_page.__file__).parent / "templates" / "books.html").read_text()
    for must in ("renderBooks()", "renderLiveBroker", "renderPilotPaper", "renderOptions", "DATA.groups",
                 "DATA.live_broker", "DATA.pilot_paper", "DATA.options", "DATA.headline_extra", "splitLine",
                 "renderHeadlineExtra", 'id="hl-notadded"', "Not added to the headline"):
        assert must in t, must
    # the new sections write text only, never raw HTML (the whole page already forbids these sinks)
    for sink in ("innerHTML", "insertAdjacentHTML", "document.write", "outerHTML"):
        assert sink not in t, sink


def test_no_table_on_the_books_page_is_forced_wider_than_its_card_and_narrow_navigation_wraps():
    """Seen on the deployed pages in a real browser, 2026-12-05 19:05 ET: a minimum width on two columns cut the
    capital table's last columns off at 1440 px; a long status was cut at 390 px; five navigation items on one row
    squeezed the page links into four-line columns on Fade Tape."""
    t = (Path(books_page.__file__).parent / "templates" / "books.html").read_text()
    assert "#cap-table td:nth-child" not in t and "#links-table .badge { white-space: normal; }" in t
    css = (Path(books_page.__file__).parent / "templates" / "theme.css").read_text()
    assert "@media (max-width: 720px) { .tabs { flex-wrap: wrap; } .tabs .lablink { white-space: nowrap; }" in css

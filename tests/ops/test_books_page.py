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
    assert html.count("</script>") == 1 and "\\u003c/script>\\u003cscript>alert(1)" in html
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1))
    assert data["books"][0]["value"] is None and html.startswith("<!doctype html>")


def test_the_template_writes_text_only_and_never_holds_the_secret_path():
    js = TEMPLATE.read_text()
    for sink in ("innerHTML", "insertAdjacentHTML", "document.write", "outerHTML", "eval(", "new Function"):
        assert sink not in js, sink
    assert re.search(r"const el = \(tag, cls, text\) => \{[^}]*e\.textContent = text", js)
    # links to the other pages are built from the address the page was opened at; no token is ever written in it
    assert 'location.pathname.replace(/\\/books\\/?$/, "")' in js and "fly.dev" not in js and "token" not in js.lower()
    assert "/*BOOKS*/null" in js and js.count("<script") == 1                  # no script from another host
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
    assert items[0] == {"id": "a", "title": "Schwab app", "action": "x" * 400, "since": "2026-12-04"}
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
    assert items and all(set(i) == {"id", "title", "action", "since"} for i in items)
    text = json.dumps(items).lower()
    for word in ("password", "token", "secret", "account number", "@", "http"):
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

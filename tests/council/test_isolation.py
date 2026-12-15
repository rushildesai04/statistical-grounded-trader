"""The council scaffold is on no trading path and can reach no network (owner 2026-12-15: "Keep broker credentials
and order submission outside research agents"; "Leave paid calls inactive"; "Do not put a deliberating council inside
the two-second monitoring loop")."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COUNCIL = ROOT / "src" / "sgt" / "council"
FORBIDDEN = {"httpx", "requests", "urllib", "socket", "aiohttp", "openai", "anthropic", "subprocess", "sqlite3", "os"}


def imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def test_the_scaffold_imports_only_itself_and_the_standard_library_without_io():
    for path in COUNCIL.glob("*.py"):
        mods = imports(path)
        assert not {m.split(".")[0] for m in mods} & FORBIDDEN, path.name
        assert all(m.startswith("sgt.council") for m in mods if m.startswith("sgt")), path.name


def test_nothing_else_in_the_system_imports_the_scaffold():
    users = [str(p.relative_to(ROOT)) for folder in ("src", "scripts") for p in (ROOT / folder).rglob("*.py")
             if COUNCIL not in p.parents and any(m.startswith("sgt.council") for m in imports(p))]
    assert users == []
    assert "council" not in (ROOT / "deploy" / "fly" / "crontab").read_text() + (ROOT / "deploy" / "fly" / "entrypoint.sh").read_text()

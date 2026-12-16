"""The evidence collector is on no trading path and can make no request (owner 2026-12-15: "Protect entry and stop
monitoring"; "Keep records isolated from trading state and existing sealed studies"; "no paid inference")."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "src" / "sgt" / "evidence"
NETWORK = {"httpx", "requests", "urllib", "socket", "aiohttp", "openai", "anthropic", "subprocess", "telethon", "pandas"}


def imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def test_the_collector_imports_the_standard_library_and_nothing_of_the_trading_code():
    for path in [*PKG.glob("*.py"), ROOT / "scripts" / "evidence_collector.py"]:
        mods = imports(path)
        assert not {m.split(".")[0] for m in mods} & NETWORK, path.name
        assert all(m.startswith("sgt.evidence") for m in mods if m.startswith("sgt")), path.name


def test_only_the_nightly_report_reads_it_and_no_sealed_or_trading_path_is_named():
    users = sorted(str(p.relative_to(ROOT)) for folder in ("src", "scripts") for p in (ROOT / folder).rglob("*.py")
                   if PKG not in p.parents and any(m.startswith("sgt.evidence") for m in imports(p)))
    # 2026-12-15: the nightly report's automatic check of the record (sgt.ops.followups -> sgt.evidence.verify)
    assert users == ["scripts/evidence_collector.py", "src/sgt/ops/digest.py", "src/sgt/ops/followups.py"]
    text = (PKG / "collector.py").read_text()
    for word in ("ssr_limit", "sealed", "lock10", "feed_shadow", "feed_trial", "exec_model", "long_trades", "decisions "):
        assert word not in text
    assert "mode=ro" in text and "INSERT" not in text and "UPDATE" not in text and "DELETE" not in text and "unlink" not in text


def test_the_runner_starts_it_as_its_own_lowest_priority_process_with_a_hand_switch():
    sh = (ROOT / "deploy" / "fly" / "entrypoint.sh").read_text()
    assert "nice -n 19 python /app/scripts/evidence_collector.py run >> reports/evidence/collector.log" in sh
    start = sh[sh.index("# Evidence collector (2026-12-15, evidence-collector-v1)"):sh.index("# Fade Tape server")]
    assert "env -i PATH=" in start and "SGT_SECRET" not in start and "APCA" not in start      # no trading secret reaches it
    assert "PYTHONUNBUFFERED=1 nice -n 19" in start       # its start and failure lines are written at once
    assert 'if [ "${1:-}" = "evidence" ]; then' in sh and "on|off|state|status" in sh
    sys.path.insert(0, str(ROOT / "scripts"))
    import evidence_collector as cli

    assert cli.switch("state", ROOT / "no_such_evidence_folder").endswith("on (no OFF file)")

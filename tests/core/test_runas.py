"""Root never changes state that belongs to the job user (owner 2026-12-16: "prevent diagnostic probes from creating
runner state as root again: use the job-user wrapper consistently and check ownership before mutations. Repair the
cause rather than relying on cleanup after each probe.")."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from sgt.core import runas
from sgt.ops import store
from sgt.ops.store import OpsStore

ROOT = Path(__file__).resolve().parents[2]
NOT_ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="needs a folder that is not root's")


@NOT_ROOT
def test_root_is_refused_where_the_place_belongs_to_another_user_and_nobody_else_is_touched(tmp_path):
    for target in (tmp_path, tmp_path / "ops.db", tmp_path / "new" / "deeper" / "ops.db"):
        with pytest.raises(runas.WrongUser) as e:
            runas.check(target, euid=0)                              # the nearest existing parent decides
        assert str(tmp_path) in str(e.value) and "entrypoint.sh as-job" in str(e.value)
        assert isinstance(e.value, PermissionError)
        runas.check(target, euid=os.geteuid())                       # the owner itself: nothing
        runas.check(target, euid=54321)                              # another plain user: the file system refuses it
    runas.check(tmp_path / "x")                                      # this process is not root: nothing


def test_root_may_write_what_is_roots_own():
    owned = next((p for p in (Path("/etc"), Path("/usr"), Path("/")) if p.exists() and p.stat().st_uid == 0), None)
    if owned is None:
        pytest.skip("no root-owned folder here")
    runas.check(owned / "not-there" / "file", euid=0)                # e.g. the image build: nothing


@NOT_ROOT
def test_the_store_checks_before_it_creates_or_migrates_anything(tmp_path, monkeypatch):
    monkeypatch.setattr(store.runas.os, "geteuid", lambda: 0)        # a hand command over `fly ssh` is root
    with pytest.raises(runas.WrongUser):
        OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    assert list(tmp_path.iterdir()) == []                            # no folder, no database, no journal was made
    monkeypatch.undo()
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")           # the job user: as always
    db.set_flag("k", "v")
    monkeypatch.setattr(store.runas.os, "geteuid", lambda: 0)
    with pytest.raises(runas.WrongUser):
        OpsStore(db.path)                                            # nor is an existing one opened for a migration
    src = (ROOT / "src/sgt/ops/store.py").read_text()
    init = src[src.index("    def __init__(self, path: Path = DB_PATH)"):]
    assert init.index("runas.check(path)") < init.index("mkdir(") < init.index("sqlite3.connect(")


def test_as_job_runs_the_whole_command_and_makes_or_owns_nothing_itself(tmp_path):
    """`entrypoint.sh as-job <command...>`: what a hand command goes through. As root it only drops to the job user
    (no recursive ownership change: that is the boot's); as the job user it runs the command in the volume's folder."""
    sh = ROOT / "deploy/fly/entrypoint.sh"
    env = {**os.environ, "SGT_HOME": str(tmp_path)}
    r = subprocess.run(["sh", str(sh), "as-job", "sh", "-c", "pwd; id -u; mkdir -p made/here"], env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    where, uid = r.stdout.split()
    assert Path(where).resolve() == tmp_path.resolve() and int(uid) == os.geteuid()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["made"]    # only what the command made: no reports/ tree
    r = subprocess.run(["sh", str(sh), "as-job"], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "usage: entrypoint.sh as-job" in r.stderr
    r = subprocess.run(["sh", str(sh), "as-job", "sh", "-c", "exit 7"], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 7                                         # the command's own answer
    text = sh.read_text()
    root = text[text.index('if [ "$(id -u)" = "0" ]; then'):text.index('cd "${SGT_HOME:?}"')]
    assert 'if [ "${1:-}" != "as-job" ]; then mkdir -p "${SGT_HOME:?}" && chown -R sgt:sgt "$SGT_HOME"; fi' in root
    assert root.index("chown -R") < root.index('exec setpriv --reuid=sgt --regid=sgt --init-groups "$0" "$@"')
    block = text[text.index('if [ "${1:-}" = "as-job" ]; then'):]
    block = block[:block.index("\nfi\n")]
    assert "mkdir" not in block and "chown" not in block and 'exec "$@"' in block
    assert text.index('if [ "${1:-}" = "as-job" ]; then') < text.index("mkdir -p reports/feed_trial")

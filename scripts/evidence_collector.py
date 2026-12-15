"""The evidence collector's process and its hand commands (evidence-collector-v1; ``sgt.evidence.collector``).

    python scripts/evidence_collector.py run            # the supervised process on the runner (one poll a second)
    python scripts/evidence_collector.py state|on|off   # the off switch (file reports/evidence/OFF); no restart
    python scripts/evidence_collector.py status         # the process's own counts, limits and resource use
    python scripts/evidence_collector.py report [DAY]   # coverage and timing of a UTC day's record (default: today)
    python scripts/evidence_collector.py pack EVENT SECONDS   # what was available SECONDS after the alert's receipt

Record only: it reads the ops database read-only, makes no request and writes only ``reports/evidence``.
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from datetime import timedelta
from pathlib import Path

from sgt.evidence import collector as ec


def switch(state: str, root: Path = ec.ROOT) -> str:
    off = Path(root) / ec.OFF_NAME
    if state == "off":
        Path(root).mkdir(parents=True, exist_ok=True)
        off.write_text("")
    elif state == "on" and off.exists():
        off.unlink()
    return ("evidence collector: OFF (file reports/evidence/OFF exists; nothing is read, and alerts in this time are "
            "never collected afterwards)" if off.exists() else "evidence collector: on (no OFF file)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("run", "state", "on", "off", "status", "report", "pack"))
    ap.add_argument("args", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # a stop leaves a final status, like any other exit
        ec.run()
        return 0
    if a.cmd in ("state", "on", "off"):
        print(switch(a.cmd))
        return 0
    if a.cmd == "status":
        try:
            print(json.dumps(json.loads((ec.ROOT / ec.STATUS_NAME).read_text()), indent=1, sort_keys=True))
        except (OSError, ValueError):
            print("no status file: the collector has not run here")
            return 2
        return 0
    if a.cmd == "report":
        day = a.args[0] if a.args else ec.utcnow().strftime("%Y-%m-%d")
        print(json.dumps({"day": day, **ec.report(ec.lines(day=day))}, indent=1, sort_keys=True, default=str))
        return 0
    event, seconds = a.args[0], float(a.args[1])
    record = ec.lines()
    head = next((x for x in record if x.get("kind") == "event" and x.get("event") == event), None)
    if head is None:
        print(f"no such event in the record: {event}")
        return 2
    print(json.dumps(ec.pack(record, event, ec._when(head["received_at"]) + timedelta(seconds=seconds)), indent=1,
                     sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

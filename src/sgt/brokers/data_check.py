"""The nightly report's one line about a broker market-data check (owner 2026-12-13: a measurement reaches the owner
through an existing report, never only a file). It reads the records ``sgt.brokers.connect.schwab_data`` writes and
nothing else: no network, no secret, and no import of the connection package (the report must not depend on it).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("reports/brokers/schwab_data")


def _plain(text: object, limit: int = 20) -> str:
    return "".join(c if " " <= c <= "~" else "?" for c in str(text))[:limit]


def _n(d: object, key: str) -> object:
    v = d.get(key) if isinstance(d, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else "?"


def _stream(s: dict) -> str:
    st = s.get("stream") if isinstance(s.get("stream"), dict) else {}
    if st.get("status") != "done":
        return f"stream test: {_plain(st.get('status') or 'not run', 48)}"
    lag = st.get("delivery_lag_s") if isinstance(st.get("delivery_lag_s"), dict) else {}
    return (f"stream test: logged in, quote updates for {_n(st, 'symbols_with_quote_updates')} of {_n(st, 'asked')} symbols in "
            f"{_n(st, 'listened_s')} s (median delay {_n(lag, 'median')} s), {'closed cleanly' if st.get('closed') is True else 'NOT closed cleanly'}")


def report_line(day: str, root: Path = ROOT) -> str | None:
    """One line for the nightly report, only on a day the check ran: counts with their denominators. It describes the
    last run made in regular hours (the last run of any hour when there was none). None on any other day."""
    try:
        paths = sorted(root.glob(f"{day}_*.json"))
        recs = [json.loads(p.read_text()) for p in paths[-8:]]
    except (OSError, ValueError):
        return "Schwab data check: today's record could not be read"
    recs = [r for r in recs if isinstance(r, dict)]
    done = [r["summary"] for r in recs if isinstance(r.get("summary"), dict) and r["summary"].get("status") == "done"]
    if not recs:
        return None
    if not done:
        return f"Schwab data check: ran {len(recs)} time(s) today, none completed ({_plain(recs[-1].get('status'), 70)})"
    s = ([d for d in done if d.get("hours") == "regular"] or done)[-1]
    hours = {"regular": "regular hours", "pre": "pre-market", "post": "post-market"}.get(s.get("hours"), "hours not recorded")
    asked = s.get("pairs_asked") if isinstance(s.get("pairs_asked"), int) else s.get("looks")
    alert = (s.get("by_class") or {}).get("alert") if isinstance(s.get("by_class"), dict) else None
    names = (s.get("symbols_by_class") or {}).get("alert") if isinstance(s.get("symbols_by_class"), dict) else None
    alerts = (f"; {_n({'n': names}, 'n')} alert name(s): two-sided on {_n(alert, 'two_sided')} of {_n(alert, 'looks')} looks, "
              f"median spread {_n(alert, 'median_spread_bps')} bp, median quote age {_n(alert, 'median_quote_age_s')} s"
              if isinstance(alert, dict) and alert.get("looks") else "; no alert name was in the check")
    act = s.get("activity") if isinstance(s.get("activity"), dict) else {}
    if isinstance(act.get("alert_counts"), dict) and names:
        # A recently posted name may hardly trade now: the quiet ones are counted apart, and the spread and the quote
        # age are given for the ones that traded, so a quiet stock is never read as a failure of the source.
        c, live = act["alert_counts"], act.get("alert_active")
        alerts = (f"; {_n({'n': names}, 'n')} alert name(s): {_n(c, 'active')} traded in the last 5 minutes, {_n(c, 'quiet')} quiet "
                  f"(answered, no recent trade: a quiet stock, not a failed answer), {_n(c, 'not answered')} not answered"
                  + (f"; on the ones that traded, two-sided on {_n(live, 'two_sided')} of {_n(live, 'looks')} looks, median spread "
                     f"{_n(live, 'median_spread_bps')} bp, median quote age {_n(live, 'median_quote_age_s')} s"
                     if isinstance(live, dict) and live.get("looks") else ""))
    newer = (f"; last trade newer than our feed's on {_n(s, 'schwab_trade_newer')} of {_n(s, 'compared')} looks" if s.get("compared") else "")
    return (f"Schwab data check ({len(done)} of {len(recs)} run(s) completed; this one in {hours}): quotes answered for "
            f"{_n(s, 'looks')} of {_n({'n': asked}, 'n')} symbol looks, marked real time on {_n(s, 'realtime_true')}{alerts}{newer}; "
            + (f"minute candles answered for {_n(s, 'candles_answered')} of {_n(s, 'candles_asked')} symbols, "
               f"{_n(s, 'candles_served')} with a candle in the answer" if "candles_answered" in s
               else f"candles for {_n(s, 'candles_served')} of {_n(s, 'candles_asked')} symbols") + f"; {_stream(s)}. "
            "A measurement of one day, not a decision; whether a quote is the national best bid and offer is not shown by it, "
            "and the unit of a displayed size is not verified")

"""Owner-facing SHORT trade texts (owner 2026-12-08: "I should understand each message in approximately ten
seconds": what happened, which stock, what we gained or lost, what matters next, do I need to do anything).

Until this date the entry card was about 1,600 characters (past win rates, beta buckets, filings history, social
counts, chart reads, tested payoff, live record) and the exit card about 470. Those cards are kept as they were
(``fade_texts.ask_text`` / ``out_text``, ``long_book.entry_text`` / ``exit_text``): the entry card is still stored
with the trade's approval row and shown on the site's report page. What is TEXTED is built here.

Rules of this module (each from the owner's brief of 2026-12-08, with the standing wording rules):
- Plain sentences, one fact each. One mark at the head, bold on the head line only, no other styling.
- No historical average, win rate, indicator read or research sample: a past average is not a forecast for this
  trade, and none is shown.
- The reason given for an entry is the recorded one. Both alert books enter on a generic rule, and the text says so
  instead of inventing a reason.
- A paper price is a reference or an estimate, never a fill. An exit booked afterwards from the official tape is a
  "reconstructed result", never "closed at".
- A stop is a trigger, never a cap on the loss.
- A material data or execution warning stays in the text: an old print, a missing borrow, a failed news check.

Pure functions of their arguments: nothing here reads the database, a clock or a secret, and nothing here decides,
prices or sizes a trade.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

from sgt.fast.fade_rule import ET, STOP, VETO_EXIT
from sgt.ops.sms_style import bold

log = logging.getLogger(__name__)

# A print older than this is called out as a warning in an exit text. A WORDING threshold only: nothing reads it to
# decide or to price. Five minutes with no trade on our feed is a halt or a feed gap, either of which makes "the last
# print" a poor description of a price somebody could have had.
OLD_PRINT_S = 300.0
LATE_STOP = "stop (official tape, seen late)"       # = fade_texts.LATE_STOP = tape_check.LATE (pinned by a test)
ALERT = {"volume_increasing": "rising volume", "volume_spike": "a volume spike", "gaining_volume": "rising volume",
         "gaining_momentum": "momentum", "new_high": "a new high", "intraday_high": "a high of the day",
         "testing_high": "a test of the high", "price_level": "a price level", "resumed": "a halt resume",
         "news": "news"}


def basic(head: str, facts, link: str = "", tag: bool = True) -> str:
    """The compact stand-in for a text that could not be built: the recorded figures, named, and the details link.
    Nothing is computed or styled here (``str`` of what it is handed), so the fault that broke the usual text cannot
    break this one. ``facts``: (name, value) pairs; a pair without a value is left out."""
    bits = "; ".join(f"{k} {v}" for k, v in facts if v is not None and v != "")
    lines = [("[SGT] " if tag else "") + f"⚠️ {head}", (bits + ".") if bits else "No figures could be read.",
             "The usual text could not be built (fault logged); these are the recorded figures."]
    return "\n".join(lines + ([f"Details: {link}"] if link else []))


def safe(build: Callable[[], str], earlier: Callable[[], str], what: str, *, compact: Callable[[], str] | None = None,
         note: Callable[[str, BaseException], None] | None = None) -> str:
    """The short text. If it cannot be built: the fault is logged and handed to ``note`` (the caller records it, so
    the nightly report can say it happened), then ``compact`` (a few recorded figures and the link, ``basic``), then
    the earlier long card, then one fixed line. Never raises: a fault in the wording must never leave a trade without
    a text, and (owner 2026-12-08) must not bring the long card back as the routine substitute either."""
    try:
        return build()
    except Exception as exc:  # noqa: BLE001 - logged and recorded; a stand-in goes out instead
        log.exception("short text for %s could not be built: a stand-in is sent", what)
        if note is not None:
            try:
                note(what, exc)
            except Exception:  # noqa: BLE001 - the record of the fault is best effort; the text still goes out
                log.exception("the fault in the text for %s could not be recorded", what)
    for alt in (compact, earlier):
        if alt is None:
            continue
        try:
            return alt()
        except Exception:  # noqa: BLE001 - logged; the next stand-in is tried
            log.exception("a stand-in text for %s could not be built", what)
    return f"[SGT] ⚠️ {what}: its text could not be built (fault logged). The trade itself is recorded; see the site."


def px(p: float | None) -> str:
    """A price as it is read aloud: cents from $5 up; under $5 the third decimal when there is one (half a cent is
    0.3% of a $1.50 stock, and stops on these stocks sit at such prices); four decimals under $1."""
    if p is None:
        return "n/a"
    if p >= 5:
        return f"${p:.2f}"
    if p >= 1:
        s = f"{p:.3f}"
        return "$" + (s[:-1] if s.endswith("0") else s)
    return f"${p:.4f}"


def dollars(x: float) -> str:
    return f"${abs(x):,.0f}"


def signed(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.0f}"


def age(seconds: float | None) -> str:
    """"45 s old" / "3 min old" / "" (unknown). Never guesses."""
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return ""
    if s < 0:
        return ""
    return f"{s:.0f} s old" if s < 90 else f"{s / 60:.0f} min old"


def _result(usd: float, pct: float, cost: float) -> str:
    word = "gain" if usd >= 0 else "loss"
    basis = "after costs" if cost > 0 else "before costs"
    return f"{bold(f'{dollars(usd)} {word}')} ({abs(pct):.1%} {basis})"


def _tail(lines: list[str], warnings, link: str) -> list[str]:
    lines += [f"⚠️ {w}" for w in warnings if w]
    if link:
        lines.append(f"Details: {link}")
    return lines


# ---- entries ----
def short_warnings(r: dict, ctx: dict, print_age_s: float | None = None) -> list[str]:
    """Material data and execution warnings of a short entry, from what the book recorded at the decision: the age
    of the reference print, the borrow sources, the news check, a share registration on file. [] when none."""
    out = []
    try:
        if print_age_s is not None and float(print_age_s) >= 60:
            out.append(f"The reference price is a print {age(print_age_s)}.")
    except (TypeError, ValueError):
        pass
    # Borrow: only what would stop a real short is a warning. The paper broker's own "not shortable" flag is on
    # every one of these stocks (8 of 8 entries on 2026-12-07 and 12-08), so it says nothing about this trade and is
    # not repeated in every text; the listed shares and the loan rate stay on the card (site, report page).
    avail = r.get("ib_avail")
    if avail is None:
        out.append("Borrow not checked: IBKR's share list was not read.")
    elif avail <= 0:
        out.append("IBKR lists no shares to borrow: a real short may not be possible.")
    news = (ctx or {}).get("news")
    if (ctx or {}).get("context_failed") or ("news" in (ctx or {}) and news is None):   # None = the read failed
        out.append("The news check failed: we do not know whether the company has news today.")
    elif isinstance(news, dict) and news.get("news_own"):
        out.append("The company has news of its own today.")
    fl = (ctx or {}).get("filings") or {}
    if fl.get("dilution_30d"):
        try:
            days = f" {float(fl['dilution_days']):.0f} days ago"
        except (KeyError, TypeError, ValueError):
            days = " in the last 30 days"
        out.append(f"A share registration ({fl.get('dilution_form') or 'form not named'}) was filed{days}; not read.")
    return out


def short_entry(symbol: str, alert_type: str, price: float | None, usd: float, out_at: datetime | None, *,
                chg_day: float | None = None, warnings=(), link: str = "", auto: bool = False) -> str:
    """The short's entry text, without the "[SGT] " prefix and without the reply line (the caller adds both)."""
    what = ALERT.get(alert_type, alert_type.replace("_", " "))
    day = "" if chg_day is None else f" The stock is {'up' if chg_day >= 0 else 'down'} {abs(chg_day):.0%} today."
    stop = f"near {px(price * (1 + STOP))} ({STOP:.0%} against us)" if price else f"{STOP:.0%} against us"
    out = f"otherwise out by {out_at.astimezone(ET):%H:%M} ET" if out_at else "otherwise out after 60 minutes"
    lines = [f"🔻 {bold(f'Short {symbol}')}, about {dollars(usd)} (paper)" + (" · entered automatically" if auto else ""),
             f"Reference price {px(price)}." if price else "Reference price: none read.",
             f"Why: the alert channel flagged {what}.{day} This is our standard rule for these alerts; there is no "
             "reason specific to this stock.",
             f"Plan: stop {stop}, {out}. A stop is a trigger, not a limit: the loss can be larger."]
    return "\n".join(_tail(lines, warnings, link))


# How far a price read at the booking may sit from the reference price before the entry text says so. A WORDING
# threshold only (nothing reads it to decide, to price or to size): under 1% the difference is inside what the
# estimated cost already assumes for these stocks; above it the reader should know the reference was not on offer.
REF_GAP = 0.01


def long_warnings(ref: dict | None, priced: dict | None = None) -> list[str]:
    """Material data / execution warnings for a long's entry text, from its recorded entry reference
    (``long_book.entry_reference``). Each is a recorded fact; none of them decided anything. ``priced`` (owner
    2026-12-09): the long was priced from the offer (``long_book.price_entry``); the warnings are then about that
    price: how far above the signal it was, and shares the offer did not show."""
    out: list[str] = []
    if priced:
        try:
            gap = float(priced["px"]) / float(priced["reference"]) - 1
            if gap >= REF_GAP:
                out.append(f"The offer was {gap:.1%} above the signal price, so there is less room to the target.")
            if priced.get("partial"):
                out.append(f"The offer showed {float(priced['size']):,.0f} shares; the size rule wanted "
                           f"{float(priced['intended_shares']):,.0f}. Only the shares shown are priced.")
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            out.append("The pricing record could not be read in full.")
        return out
    if not ref:
        return ["The entry reference was not recorded: we do not know how old the reference price was."]
    try:
        gap = ref.get("venue_ask_vs_booked")
        if gap is not None and float(gap) >= REF_GAP:
            out.append(f"The one exchange we can see was offering {px(float(ref['venue_ask']))}, {float(gap):.1%} above "
                       "the reference price.")
        elif ref.get("last_vs_booked") is not None and abs(float(ref["last_vs_booked"])) >= REF_GAP:
            d = float(ref["last_vs_booked"])
            out.append(f"Our feed's last trade was {px(float(ref['last_px']))}, {abs(d):.1%} "
                       f"{'above' if d > 0 else 'below'} the reference price.")
        if ref.get("venue_covers_order") is False:
            out.append("That exchange showed fewer shares on offer than this order.")
    except (KeyError, TypeError, ValueError):
        out.append("The entry reference could not be read in full.")
    return out


def long_entry(symbol: str, setup: str, price: float, usd: float, stop: float, target: float, out_at: datetime, *,
               test_size: bool = False, warnings=(), link: str = "", basis: str = "", priced: dict | None = None,
               signal: float | None = None) -> str:
    """The long's entry text, with its "[SGT] " prefix (the long book sends it as is). ``basis``: what the booked
    price is, in the recorded reference's own words ("the break candle's close"). ``priced`` (owner 2026-12-09):
    ``price`` is the offer the paper long was priced from; the text says so, with the quote's displayed size and
    age, names the ``signal`` price apart, and gives the distances to the stop and the target from the priced entry."""
    risk = (price - stop) / price
    if priced:
        said = (f"Priced at the offer we can see: {px(price)}, {float(priced['size']):,.0f} shares shown, quote "
                f"{float(priced['age_s']):.0f} s old (one exchange; not a fill)."
                + (f" Signal price {px(signal)}" + (f": {basis}." if basis else ".") if signal else ""))
        plan = (f"Plan: stop {px(stop)} ({risk:.1%} below), target {px(target)} ({(target - price) / price:.1%} above), "
                f"otherwise out by {out_at.astimezone(ET):%H:%M} ET. A stop is a trigger, not a limit: the loss can be "
                "larger.")
    else:
        said = f"Reference price {px(price)}" + (f": {basis}; not a fill." if basis else ".")
        plan = (f"Plan: stop {px(stop)} ({risk:.1%} below), target {px(target)}, otherwise out by "
                f"{out_at.astimezone(ET):%H:%M} ET. A stop is a trigger, not a limit: the loss can be larger.")
    lines = [f"[SGT] 🔺 {bold(f'Buy {symbol}')}, about {dollars(usd)} (paper" + (", test size)" if test_size else ")"),
             said,
             f"Why: the stock formed our \"{setup}\" setup after its alert. This is a standard rule; there is no reason "
             "specific to this stock.",
             plan]
    return "\n".join(_tail(lines, warnings, link))


# ---- exits ----
def _why(side: str, why: str, stop: float | None, target: float | None) -> str:
    against = "rose" if side == "short" else "fell"
    level = f" ({px(stop)})" if stop else ""
    if why == "stop":
        return f"The price {against} through our stop{level}."
    if why in ("60 min", "time"):
        return "It reached its 60-minute time limit." if why == "60 min" else "It reached its time limit."
    if why == "close":
        return "The market closed, so the position was closed."
    if why == VETO_EXIT:
        return "You texted NO, so it was closed."
    if why == "target":
        return f"It reached the target{f' ({px(target)})' if target else ''}."
    if why == "red":
        return "The entry candle closed red, so the rule sold at the next open."
    return f"Exit reason on record: {why}."


def _old(observed: bool | None, age_s: float | None) -> bool:
    """Is the exit price a print whose time is on record and OLD_PRINT_S or more old?"""
    try:
        return bool(observed) and age_s is not None and float(age_s) >= OLD_PRINT_S
    except (TypeError, ValueError):
        return False


def _estimate(side: str, entry: float, exit_px: float, why: str, stop: float | None, age_s: float | None,
              observed: bool | None, source: str, carried: bool = False) -> list[str]:
    """How the exit price is known, and the warning when it is known badly. The distance past a stop is in points
    of the entry price, the same base as the result, so the parts add up (to the stop, past it, costs)."""
    if why == "stop" and stop:
        beyond = ((exit_px - stop) if side == "short" else (stop - exit_px)) / entry
        how = (f"{px(exit_px)}, {beyond * 100:.1f} points worse than the stop" if beyond > 0.0005
               else f"the stop level, {px(exit_px)}")
        lines = [f"The exit estimate is {how}. A stop is a trigger, not a limit; an actual broker fill could differ."]
    else:
        a = age(age_s) if observed else ""
        lines = [(f"No new price was read at the exit, so the estimate uses the last price our feed had seen, "
                  f"{px(exit_px)}" if carried else f"The exit estimate uses {source} at {px(exit_px)}")
                 + f"{f' ({a})' if a else ''}; an actual broker fill could differ."]
    if _old(observed, age_s):
        lines.append(f"⚠️ Our feed's last print was {age(age_s)}: that price may not have been tradable at the exit.")
    elif observed is False:
        lines.append("⚠️ The time of that price is not on record, so its age is unknown.")
    return lines


def day_words(book: str, n_closed: int, closed_usd: float, n_open: int = 0, open_usd: float = 0.0) -> str:
    """The day so far, each count beside its own dollars (2026-12-07: closed and still-open are never summed)."""
    line = f"Today's {book} so far: {n_closed} closed, {signed(closed_usd)}"
    if n_open:
        line += f"; {n_open} still open ({signed(open_usd)} at {'its last print' if n_open == 1 else 'their last prints'})"
    return line + "."


def _last_seen(late: dict) -> str:
    """What our own feed last showed for a trade whose stop was found afterwards ("" when nothing is on record)."""
    if not late.get("last"):
        return ""
    at = late.get("last_at")
    try:
        at = datetime.fromisoformat(at) if isinstance(at, str) else at
        when = f" at {at.astimezone(ET):%H:%M} ET" if isinstance(at, datetime) and at.tzinfo else ""
    except ValueError:
        when = ""
    return f" Our live feed last showed {px(float(late['last']))}{when}."


def exit_text(side: str, symbol: str, *, usd: float, pct: float, cost: float, entry: float, exit_px: float, why: str,
              stop: float | None = None, target: float | None = None, age_s: float | None = None,
              observed: bool | None = None, source: str = "a market print", late: dict | None = None,
              day: str = "", link: str = "", carried: bool = False, final: str | None = None,
              blind_min: float | None = None) -> str:
    """One exit text for either book.

    ``blind_min`` (2026-12-10, ``sgt.fast.feed_health``): minutes this position was UNMONITORED because the live feed
    could not be read while it was open. Said in its own sentence: the estimate is uncertain, and nothing was
    protecting the position meanwhile. None = it never was.

    ``final``: what tonight's figure IS, when it is not simply this estimate made final (2026-12-09: a long priced
    from the offer settles as the rule replay from the signal price, a different record). It replaces the last line.

    ``late``: the exit was booked afterwards from the official tape (``{"at": crossing time, "found_at": when the
    check booked it, "last": our feed's last print, "last_at": its time, "open_through": bool}``). It is worded as a
    reconstructed result, never as a close that was observed. ``observed``: True = the exit price is a print whose
    time is on record (``age_s`` is its age), False = its time is missing, None = not a print (candles).
    ``carried``: no price was read at the exit, so the book used the last one it had."""
    name = f"{symbol} {'short' if side == 'short' else 'long'}"
    if late is not None:
        at = late.get("at")
        when = f" at {at.astimezone(ET):%H:%M} ET" if isinstance(at, datetime) else ""
        found = late.get("found_at")
        lag = ""
        if isinstance(at, datetime) and isinstance(found, datetime) and found > at:
            lag = f"; it was booked {(found - at).total_seconds() / 60:.0f} min later"
        how = ("that minute's open, beyond the stop" if late.get("open_through") else "the stop level")
        lines = [f"[SGT] 🛑 {bold(name)}: reconstructed result, an estimated {_result(usd, pct, cost)}.",
                 f"The official tape crossed our stop{f' ({px(stop)})' if stop else ''}{when}. Our live feed did not "
                 f"show it{lag}.",
                 f"The price used is the rule's ({how}, {px(exit_px)}), not an observed fill."
                 + _last_seen(late)]
    else:
        if why != "stop" and _old(observed, age_s):
            # 2026-12-08 (owner: "the compact message must clearly flag an exit estimate based on a stale price";
            # CIGL that day: a 60-minute exit priced from a print 60 minutes old). The flag leads the text, the
            # figure is called unreliable, and no "the price went from ... to ..." is claimed.
            lines = [f"[SGT] ⚠️ {bold(name)} closed on a STALE price. Estimated {_result(usd, pct, cost)}: not reliable.",
                     _why(side, why, stop, target),
                     f"Our feed's last print ({px(exit_px)}) was {age(age_s)} at the exit, so the price at the exit is "
                     f"not known. Paper reference {px(entry)}. Tonight's settled result replaces this estimate."]
        else:
            mark = "🛑" if why == "stop" else ("🟢" if usd >= 0 else "🔴")
            lines = [f"[SGT] {mark} {bold(name)} closed with an estimated {_result(usd, pct, cost)}.",
                     _why(side, why, stop, target)
                     + ("" if why == "stop" else f" The price went from {px(entry)} to {px(exit_px)}.")]
            lines += _estimate(side, entry, exit_px, why, stop, age_s, observed, source, carried)
    if blind_min is not None:
        lines.append(f"⚠️ Unmonitored for {'an unknown time' if blind_min == float('inf') else f'{blind_min:.0f} min'} "
                     "while live market data was unavailable: no exit check ran then, so this estimate is uncertain.")
    if day:
        lines.append(day)
    lines.append(final or "Final figures come in tonight's report.")
    if link:
        lines.append(f"Details: {link}")
    return "\n".join(lines)


def correction(side: str, symbol: str, *, usd: float, pct: float, was_pct: float, cost: float, at: datetime,
               stop: float | None, exit_px: float, link: str = "") -> str:
    """The one text that replaces a result already texted from the live feed (the official tape shows the stop
    traded before our exit)."""
    name = f"{symbol} {'short' if side == 'short' else 'long'}"
    return "\n".join([
        f"[SGT] ✏️ {bold(f'Correction: {name}')} is now an estimated {_result(usd, pct, cost)}, not the "
        f"{was_pct:+.1%} texted earlier.",
        f"The official tape shows our stop{f' ({px(stop)})' if stop else ''} traded at {at.astimezone(ET):%H:%M} ET, "
        "before our exit. Our live feed did not show it.",
        f"The new price is the rule's ({px(exit_px)}), not an observed fill. A late correction, not stop protection.",
        "Final figures come in tonight's report."] + ([f"Details: {link}"] if link else []))

"""Owner-facing fade texts: the entry card (FADE IN / request), the FADE OUT text and their display-only history
tables (confidence by news group, SEC filings, time of day). Split from fade.py 2026-11-06 (file size); the live
book imports and re-exports everything here, so callers keep using ``fade.ask_text`` etc."""
from __future__ import annotations

from datetime import datetime

from sgt.fast import news
from sgt.fast.fade_rule import (AVG_LOSS, AVG_WIN, BASE_EV, BASE_N, BASE_WIN, ET, JUDGE_N, STOP, STOP_RATE,
                                STOPPED_NET, STOPS, VETO_EXIT)
from sgt.ops import chartserver
from sgt.ops.sms_style import bold, italic

# Confidence (prereg_fade_news_2026-11-05 A1, reports/fade_news/confidence.json): 100 x P(mean net of trades like
# this one > 0), session bootstrap over all 3,109 tested events in the trade's news group. Display only. The
# alert-time price/volume features carry no per-trade signal (prereg_fade_confidence); company news does.
# group: (confidence, win rate, avg net, n)
CONF = {"none": (100, 0.58, 0.0165, 1839), "own": (55, 0.53, 0.0007, 1004), "earn": (55, 0.52, 0.0014, 266),
        "all": (100, 0.56, 0.0101, 3109)}


CONF_MAX = 99                                   # never show certainty


# Past no-news shorts by the stock's beta (owner 2026-11-10: the confidence must mean something; beta is information the
# 11-04 per-trade model never had). All 3,109 tested events, beta from the year before each alert; a split of SEEN data,
# shown as context, not a tested rule (F7 already skips >= 3). bucket: (win rate, avg net, n).
BETA_HIST = {"<1.5": (0.61, 0.0309, 662), "1.5-3": (0.55, 0.0115, 267), ">=3": (0.21, -0.0667, 29)}


def beta_line(b: float | None) -> str | None:
    if b is None:
        return None
    k = ">=3" if b >= 3 else ("1.5-3" if b >= 1.5 else "<1.5")
    win, avg, n = BETA_HIST[k]
    return (f"📐 β {b:.1f} · past no-news shorts at β {k}: win {win:.0%}, avg {avg:+.1%} ({n:,}) "
            + italic("(split of past data, not a tested rule)"))


# 2026-12-01 (BIAF): "none" is what the news vendor's feed held, not a fact about the company (that morning it had an
# 8-K press release, a channel news alert and catalyst posts, and the feed held nothing for it in 14 days).
CONF_LABEL = {"none": "no news in our feed", "own": "company news today", "earn": "earnings news today",
              "all": "news check failed"}


# History by SEC filing at the alert (prereg_fade_filings_2026-11-05, dev 2025-01..2026-06; both gates FAIL, so
# display only): (win rate, avg net, n). Offering in 30 days vs not; 8-K/6-K since yesterday's close vs not.
FILING_HIST = {"dil": (0.57, 0.0108, 511), "no_dil": (0.54, 0.0095, 1481), "8k": (0.52, 0.0079, 401)}


PLAIN = {"volume_increasing": "volume rising", "volume_spike": "volume spike", "gaining_volume": "volume rising",
         "gaining_momentum": "momentum", "new_high": "new high", "intraday_high": "high of day",
         "testing_high": "testing high", "price_level": "price level", "resumed": "halt resumed", "news": "news"}


def _fmt(px: float | None) -> str:
    return "n/a" if px is None else (f"{px:.2f}" if px >= 1 else f"{px:.4f}")


def _qty(n: int) -> str:
    return f"{n / 1e6:.0f}M" if n >= 1e6 else (f"{n / 1e3:.0f}k" if n >= 1e3 else str(n))


def borrow_note(r) -> str:
    """'IBKR 75k sh @ 44%/yr' / 'none at IBKR (real short unlikely)' / '' (unknown); Alpaca easy-to-borrow."""
    r, parts = dict(r), []
    if r.get("ib_avail") is not None:
        fee = "fee n/a" if r.get("ib_fee") is None else f"@ {r['ib_fee']:.0f}%/yr"
        parts.append("none at IBKR (real short unlikely)" if r["ib_avail"] <= 0 else
                     f"IBKR {_qty(r['ib_avail'])} sh {fee}")
    if r.get("alp_etb") == 1:
        parts.append("Alpaca easy")
    return "; ".join(parts)


def _usd(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.0f}"


# Confidence v2 (prereg_fade_news amendment A2, 2026-11-06; display only). Owner: "why is it always 55?" - v1 had two
# levels. Same definition (100 x P(mean net of trades like this > 0), session bootstrap over all 3,109 tested fades), finer
# "like this": news (company news found OR a news-type alert) x entry window. cell -> (confidence, win, avg net, n).
CONF2 = {("news", "pre11"): (38, 0.53, -0.0014, 1006), ("news", "11-14"): (47, 0.52, -0.0007, 292),
         ("news", "14-16"): (66, 0.55, 0.0071, 86), ("none", "pre11"): (98, 0.57, 0.0117, 1074),
         ("none", "11-14"): (100, 0.59, 0.0274, 491), ("none", "14-16"): (100, 0.65, 0.0398, 160),
         ("all", "pre11"): (93, 0.55, 0.0054, 2080), ("all", "11-14"): (100, 0.56, 0.0169, 783),
         ("all", "14-16"): (100, 0.61, 0.0283, 246)}
WINDOW_LABEL = {"pre11": "before 11:00 ET", "11-14": "11:00-14:00 ET", "14-16": "after 14:00 ET"}


def window(at: datetime) -> str:
    t = at.astimezone(ET)
    m = t.hour * 60 + t.minute
    return "pre11" if m < 11 * 60 else ("11-14" if m < 14 * 60 else "14-16")


def _row(alert_type: str, ctx: dict, at: datetime | None) -> tuple[tuple[int, float, float, int], str]:
    """The confidence table row for a trade and its label (v1 without a time, v2 with one)."""
    g = news_group(ctx)
    if at is None:
        return CONF[g], CONF_LABEL[g]
    cell = "news" if alert_type == "news" or g in ("own", "earn") else g
    what = ("news alert" if alert_type == "news" and g not in ("own", "earn") else CONF_LABEL[g]) if cell == "news" \
        else CONF_LABEL[g]
    return CONF2[(cell, window(at))], f"{what}, {WINDOW_LABEL[window(at)]}"


def confidence(alert_type: str, ctx: dict, at: datetime | None) -> tuple[int, float, float, str]:
    """(confidence 0-99, win rate, avg net, label) for the stored ``conf``. Without a time, v1."""
    (conf, win, avg, _), label = _row(alert_type, ctx, at)
    return min(conf, CONF_MAX), win, avg, label


def news_group(ctx: dict) -> str:
    """'none' / 'own' / 'earn' from the live news flags; 'all' when the news lookup failed (unknown)."""
    n = ctx.get("news")
    if not n:
        return "all"
    return "earn" if n.get("news_earn") else ("own" if n.get("news_own") else "none")


def signals_line(sig: dict | None) -> str | None:
    """Chart read at entry (owner request 2026-11-05): RSI, EMA 9/21, MACD, PSAR, PVT and how many say 'stretched'.
    Display only: these reads were tested and carry no edge on their own (docs/research/signals_research_2026-11-05)."""
    if not sig:
        return None
    parts, votes = [], []
    if sig.get("rsi14") is not None:
        parts.append(f"RSI {sig['rsi14']:.0f}")
        votes.append(sig["rsi14"] >= 70)
    if sig.get("ema_cross_state") is not None:
        gap = sig.get("ema9_21_gap_pct")
        parts.append(f"EMA9 {'above' if sig['ema_cross_state'] > 0 else 'below'} 21"
                     + (f" ({gap:+.1%})" if gap is not None else ""))
        votes.append(sig["ema_cross_state"] < 0)
    if sig.get("macd_hist_pct") is not None:
        parts.append("MACD " + ("fading" if sig["macd_hist_pct"] < 0 else "rising"))
        votes.append(sig["macd_hist_pct"] < 0)
    if sig.get("psar_side") is not None:
        votes.append(sig["psar_side"] < 0)
    if sig.get("pvt_trend") is not None:
        votes.append(sig["pvt_trend"] < 0)
    if sig.get("off_hod_pct") is not None:
        votes.append(sig["off_hod_pct"] >= -0.02)
    if not parts and not votes:
        return None
    tail = f" · {sum(votes)}/{len(votes)} reads favor the short" if votes else ""
    return "📈 " + " · ".join(parts) + tail + " " + italic("(chart read, not a tested filter)")


# Champion net by ET entry window, training 2025-01..2026-06 (prereg_fade_hold_2026-11-05 secondary; display only,
# time-of-day sizing is a forward shadow, prereg_fade_tod_2026-11-06): (win rate, avg net, label).
TOD_HIST = ((11 * 60, (0.55, 0.0058, "Before 11:00 ET")), (14 * 60, (0.55, 0.0163, "11:00-14:00 ET")),
            (24 * 60, (0.59, 0.0233, "After 14:00 ET")))


def tod_hist(at: datetime) -> tuple[float, float, str]:
    t = at.astimezone(ET)
    m = t.hour * 60 + t.minute
    return next(v for cut, v in TOD_HIST if m < cut)


def social_line(st: dict | None) -> str | None:
    """StockTwits attention at the alert (owner decision 2026-11-06). Recorded forward; not a tested filter."""
    if not st or st.get("st_span_min") is None:
        return None
    watch = st.get("st_watch")
    w = f" · {watch / 1e3:.0f}k watching" if watch and watch >= 1000 else (f" · {watch} watching" if watch else "")
    return (f"🗣 StockTwits: {st['st_n60']} posts last hour ({st['st_bull']} bull / {st['st_bear']} bear); latest 30 "
            f"span {st['st_span_min']:.0f} min{w} " + italic("(retail buzz, recorded, not a tested filter)"))


def x_line(xs: dict) -> str:
    """X attention + catalyst check (2026-11-09): posts in the last hour, and posts in 24 h that name a catalyst."""
    head = f"𝕏 {xs['x_n60']} posts last hour"
    cat = xs.get("x_cat24")
    if cat is None:
        return head
    if not cat:
        return f"{head}; no catalyst posts in 24h"
    top = (xs.get("x_cat_posts") or [{}])[0].get("text", "")
    return f"{head}; ⚠️ {cat} catalyst posts in 24h" + (f": “{top[:90]}”" if top else "")


def reddit_line(rd: dict) -> str:
    """Reddit stock-subreddit mentions over 24 h (ApeWisdom, 2026-11-08)."""
    if rd.get("rd_rank") is None:
        return "👽 Reddit: not among the ~700 most-mentioned stock tickers today"
    prev = rd.get("rd_mentions_prev")
    was = f" (was {prev} a day earlier)" if prev is not None else ""
    return f"👽 Reddit: #{rd['rd_rank']} most-mentioned, {rd['rd_mentions']} mentions in 24h{was}"


PAST_NOTE = ("Past figures: a bar replay of every alert, with no borrow check and no real fills. Averages of past "
             "trades, not a forecast for this one.")


def live_note(mean: float, side: str) -> str:
    """Beside a live record that is still short of its registered decision (owner 2026-11-25: "too few to judge"
    must not obscure existing unfavourable evidence). It says which way the record stands, that this is not yet
    decisive, and which registered reviews decide."""
    way = "losing so far" if mean < 0 else "ahead so far" if mean > 0 else "flat so far"
    review = ("the forward record at 300 alerts and the real-quote review at 50 trades" if side == "short" else
              "the real-quote review at 30 trades, and 300 settled trades for size")
    return f"({way}; not yet decisive: decided by {review})"


def ask_text(symbol: str, alert_type: str, px: float | None, size: float, ctx: dict, borrow: str,
             live: tuple[int, float | None] = (0, None), out_at: datetime | None = None,
             at: datetime | None = None, forward: dict | None = None) -> str:
    """Trade text body (owner requests 2026-11-04/05): trade in plain words, confidence by news group, headline,
    why, tape, risk, tested payoff, live record, borrow, chart. ``out_at`` set = the F5 entry text (already short).
    Unicode bold + emoji = UCS-2 SMS; see sms_style."""
    head = f"{bold(f'SHORT {symbol}')} @ {bold('$' + _fmt(px)) if px else 'market'}"
    (_, win, avg, n_past), label = _row(alert_type, ctx, at)
    lines = [f"✅ {bold('FADE IN')} · {head}" if out_at else f"🔻 {head}",
             # Owner 2026-12-07: the entry price of a paper trade is a reference (a print of our feed), never a fill.
             (f"💬 Paper short reference ${_fmt(px)}: ${size:,.0f} of {symbol}; we make money if it falls" if out_at and px
              else f"💬 Short ${size:,.0f} of {symbol}: we make money if it falls"),
             # OMH review 2026-11-09: "Confidence 98/100" read as "98% sure this trade wins". Owner 2026-11-10: the
             # confidence "makes no sense". The stored ``conf`` (how sure the AVERAGE is positive) is no per-trade
             # number, so the text shows only the win rate and average of the past trades it comes from, and how
             # many there are. A per-trade model added no skill (prereg_fade_confidence: Brier = base rate).
             # Audit 2026-11-21: "Win chance" read as this trade's odds. It is the share of PAST trades of this kind
             # that won in the backtest, so the text says that; ``forward`` (below) says when live is not matching it.
             f"🎲 Past win rate {bold(f'{win:.0%}')} · {label}: "
             + italic(f"avg {avg:+.1%}/trade over {n_past:,} past trades")]
    bl = beta_line(ctx.get("beta"))
    if bl:
        lines.append(bl)
    head_line = (ctx.get("news") or {}).get("headline")
    if head_line:
        lines.append(f"📰 “{head_line}”")
    fl = ctx.get("filings")
    if fl:                                       # None = EDGAR unknown: say nothing rather than "no filings"
        # 2026-12-01 (BIAF): the flag is a FORM TYPE on file (S-1, S-3, F-1, F-3, their amendments, 424B) in 30 days.
        # The filing is not read: it can be a sale by the company or a resale by holders, effective or not. The text
        # said "offering filed ... company selling shares"; BIAF's S-1/A registered a resale by warrant holders.
        sec = (f"⚠️ {fl['dilution_form']} filed {fl['dilution_days']:.0f}d ago (share registration or prospectus; "
               "not read: company sale or holders' resale)"
               if fl.get("dilution_30d") else "no share registration or prospectus filed in 30 days")
        hw, ha, _ = FILING_HIST["8k" if fl.get("eightk_today") else ("dil" if fl.get("dilution_30d") else "no_dil")]
        lines.append(f"📄 SEC: {sec}" + (" · 8-K/6-K today" if fl.get("eightk_today") else "")
                     + " " + italic(f"(past fades like this: win {hw:.0%}, avg {ha:+.1%})"))
    line = social_line(ctx.get("social"))
    if line:
        lines.append(line)
    xs = ctx.get("x")
    if xs:
        lines.append(x_line(xs) + " " + italic("(recorded, not a tested filter)"))
    rd = ctx.get("reddit")
    if rd:
        lines.append(reddit_line(rd) + " " + italic("(recorded, not a tested filter)"))
    why = [PLAIN.get(alert_type, alert_type)]
    if ctx.get("chg_day") is not None:
        why.append(f"{'up' if ctx['chg_day'] >= 0 else 'down'} {abs(ctx['chg_day']):.0%} today")
    if ctx.get("chg_open") is not None:
        why.append(f"{ctx['chg_open']:+.0%} from open")
    lines.append("📣 " + " · ".join(why))
    tape = []
    if ctx.get("off_high") is not None:
        tape.append(f"{abs(ctx['off_high']):.0%} off high")
    if ctx.get("vwap") and px:
        tape.append(f"{px / ctx['vwap'] - 1:+.0%} vs VWAP ${_fmt(ctx['vwap'])}")
    if ctx.get("rvol"):
        tape.append(f"vol {ctx['rvol']:.1f}x yday")
    if tape:
        lines.append("📊 " + " · ".join(tape) + " " + italic("(IEX)"))
    sig_line = signals_line(ctx.get("signals"))
    if sig_line:
        lines.append(sig_line)
    stop = f"${_fmt(px * (1 + STOP))}" if px else "+20%"
    hold = f"⏰ out {out_at.astimezone(ET):%H:%M} ET" if out_at else "⏳ 60 min"
    # Owner 2026-11-25: the stop is a trigger (past stopped trades averaged STOPPED_NET, worse than the 20%); the
    # past figures are a bar replay of every alert, not a forecast; and "too few to judge" hid a losing live record.
    lines += [f"💵 ${size:,.0f} · 🛑 stop {stop} (a trigger, not a cap: past stopped trades averaged "
              f"{STOPPED_NET:+.1%}) ≈ {_usd(size * STOPPED_NET)} · {hold}",
              f"🎯 Tested ({BASE_N} unseen): win {BASE_WIN:.0%}, avg {bold(_usd(size * BASE_EV))}",
              # 2026-11-25: the registered count with its population (was a typed "16% stopped"; see fade_rule.STOPS)
              f"    wins {_usd(size * AVG_WIN)} · losses {_usd(size * AVG_LOSS)} · stopped {STOPS} of {BASE_N} "
              f"({STOP_RATE:.0%})",
              "    " + italic(PAST_NOTE)]
    n, mean = live
    if n and mean is not None:
        lines.append(f"📈 Live paper record: {n} trades, avg {mean:+.1%}" + (" " + italic(live_note(mean, "short"))
                                                                              if n < JUDGE_N else ""))
    if forward and forward.get("n"):             # the drift guard is in alarm: the tested figures are not being met
        lines.append(f"⚠️ Forward record, {forward['n']} alerts: {forward['win']:.0%} won, avg {forward['mean']:+.1%}. "
                     + italic("Below the test: the past figures above are not holding live."))
    none = borrow.startswith("none")
    lines.append(f"🏦 {'⚠️ ' if none else ''}{borrow or 'borrow unknown'}")
    chart = news.chart_url(symbol)
    if chart:
        lines.append(f"🔗 {chart}")
    return "\n".join(lines)


# Owner 2026-11-25 (ALGS: stop $2.316, estimated exit $2.35, -23.5% after costs under "loss capped"): a stop is a
# trigger, not a cap. The exit says that the stop triggered; ``stop_lines`` then gives the intended price risk, the
# estimated exit price, what was lost beyond the stop and the costs, each as its own number.
LATE_STOP = "stop (official tape, seen late)"       # = sgt.fast.tape_check.LATE (a test pins the two together)
EXIT_WHY = {"stop": "🛑 stop triggered: price rose 20% over our short", "60 min": "⏰ 60 minutes up",
            "close": "🔔 market close", VETO_EXIT: "👋 you texted NO",
            # sgt.fast.tape_check (2026-11-17): the official tape crossed the stop and the free live feed did not show it
            LATE_STOP: "🛑 stop triggered on the official tape about 15 minutes ago; the free live feed did not show it"}


def late_stop_lines(r: dict, entry: float, exit_px: float) -> list[str]:
    """The two prices of a stop that the official-tape check booked afterwards (owner 2026-12-07, ICCM: "Do not
    present a retrospective model close as an observed execution"). The text of 10:17:10 ET said "bought back $1.45"
    while our own feed's last print was 1.08 and nothing of ours had watched the tape when it crossed at 10:01:45.
    The booked price is the rule's assumption (the stop level, or that minute's open when it opened above the stop)
    and is worded as one; our feed's last print before the check, when the row still holds it, is said beside it.
    ``r`` is the row as it stood BEFORE the check closed it. Never raises: the text must go out."""
    how = "that minute's open, above the stop" if exit_px > entry * (1 + STOP) + 1e-9 else "the stop level"
    lines = [f"Paper short reference ${_fmt(entry)} → reconstructed exit by rule at ${_fmt(exit_px)} ({how}), not an "
             "observed fill", EXIT_WHY[LATE_STOP]]
    try:
        last, last_at = r.get("est_last"), r.get("est_last_print_at")
        if last and last_at:
            at = datetime.fromisoformat(str(last_at)).astimezone(ET)
            lines.append(f"👁 Our live feed's last print before that: ${_fmt(float(last))} at {at:%H:%M:%S} ET")
    except (TypeError, ValueError):
        pass                                     # a display line read from the row: without it the text still says all
    return lines


# Owner 2026-12-07: one vocabulary for every text and the site. An entry price of a paper trade is a "paper short
# reference" / "paper buy reference"; an exit the live feed gave is an "estimated cover" / "estimated sale"; an exit
# booked afterwards from the official tape is a "reconstructed exit by rule, not an observed fill". "Filled" and
# "broker-confirmed" are kept for records a broker supplies; none exists in a paper book.
EXIT_LABEL = {"short": "Estimated cover", "long": "Estimated sale"}
RECONSTRUCTED = "Reconstructed exit"


def age_words(src: dict | None) -> str:
    """" (last trade, 6 s old)" for an exit whose price is a print with a known age, else "". Read from the exit's
    own source record (``exit_src_age_s``); never raises and never guesses an age."""
    try:
        age = (src or {}).get("exit_src_age_s")
        note = str((src or {}).get("exit_src_note") or "")
        return f" (last trade, {float(age):.0f} s old)" if age is not None and note == "observed" else ""
    except (TypeError, ValueError):
        return ""


def stop_lines(side: str, entry: float, stop: float, exit_px: float, cost: float, late: bool = False) -> list[str]:
    """What a stop exit actually cost, in parts (owner 2026-11-25): the stop level and the price risk it stood for,
    the estimated exit price and how far past the stop that is, and the estimated costs. ``side`` "short" | "long".
    An estimate from the free feed: a real stop order becomes a market order when it triggers and fills where the
    market then is, so the loss can be larger than the intended risk. Nothing here is a fill."""
    sign = -1.0 if side == "short" else 1.0
    risk = sign * (stop - entry) / entry                       # negative: the loss at exactly the stop
    got = sign * (exit_px - entry) / entry
    beyond = got - risk                                        # <= 0 when the exit is worse than the stop
    past = (f"{abs(beyond) * 100:.1f} points beyond the stop" if beyond < -0.00005 else "at the stop level")
    return [f"🛑 Stop ${_fmt(stop)} triggered: intended price risk {risk:+.1%}. A stop is a trigger, not a cap.",
            f"    {RECONSTRUCTED if late else EXIT_LABEL[side]} ${_fmt(exit_px)}: {past}"
            + (f" · about {cost * 100:.1f} points of costs" if cost > 0 else "")]


def day_line(n_day: int, day_usd: float, open_day: tuple[int, float] | None = None) -> str:
    """The day so far, each count beside its own dollars (2026-12-07, CHGA / STAK): the closed trades, then any
    short still open at its last print. One line used to say "3 trades, -$848" where $45 of it was a fourth, open
    trade's mark; the next text's total then did not follow from it."""
    line = f"📅 Today: {n_day} closed trade{'s' if n_day != 1 else ''}, {bold(_usd(day_usd))}"
    n_open, open_usd = open_day or (0, 0.0)
    if n_open:
        line += f" · {n_open} still open, {_usd(open_usd)} at {'its last print' if n_open == 1 else 'their last prints'}"
    return line


def out_text(r, entry: float, exit_px: float, why: str, usd: float, day_usd: float, n_day: int,
             cost: float = 0.0, src: dict | None = None, open_day: tuple[int, float] | None = None) -> str:
    """FADE OUT text (owner request 2026-11-05: plain words): result first, what happened, why, the day so far.
    ``cost`` = the trade's estimated cost (``est_costs``, 2026-11-16): the headline percent is after it, like ``usd``
    and ``day_usd``; the two prices and the price move stay as traded. ``day_usd`` and ``n_day`` are the CLOSED
    trades; ``open_day`` = (count, dollars at the last mark) of shorts still open, said apart."""
    r = dict(r)
    g = (entry - exit_px) / entry - cost
    mark = "🛑" if why.startswith("stop") else ("🟢" if g > 0 else "🔴")
    verb = "made" if usd >= 0 else "lost"
    lines = [f"[SGT] {mark} {bold('FADE OUT')} · {bold(r['symbol'])} · {verb} {bold(f'{_usd(usd)} ({g:+.1%})')}"]
    lines += (late_stop_lines(r, entry, exit_px) if why == LATE_STOP else
              [f"Paper short reference ${_fmt(entry)} → estimated cover ${_fmt(exit_px)}{age_words(src)} · "
               f"{EXIT_WHY.get(why, why)}"])
    move = exit_px / entry - 1
    because = (f"price fell {abs(move):.1%} while we were short" if move < 0 else
               f"price rose {move:.1%} while we were short" if move > 0 else "price did not move")
    lines.append(f"💡 Why: {because}")
    # Owner 2026-12-01 (BIAF): the price move describes the result; a flag known at the entry does not explain it.
    # Both flags used to be appended to "Why" ("... · an offering was filed (S-1/A) in the last 30 days").
    known = []
    if r.get("news_own"):
        known.append("company news that day (" + ("earnings" if r.get("news_earn") else "news") +
                     "; past fades with news about broke even)")
    if r.get("filing_dilution"):
        known.append(f"{r.get('filing_form') or 'a share registration or prospectus'} filed in the 30 days before")
    if known:
        lines.append("📎 Known at entry, not the cause: " + " · ".join(known))
    if why.startswith("stop"):                       # owner 2026-11-25: the stop's loss in its parts, never "capped"
        lines += stop_lines("short", entry, entry * (1 + STOP), exit_px, cost, late=why == LATE_STOP)
    lines.append(day_line(n_day, day_usd, open_day))
    chart = news.chart_url(r["symbol"])
    if chart:
        lines.append(f"📈 {chart}")
    page = chartserver.link()
    if page:
        lines.append(f"🖼 All trades: {page}")
    lines.append(italic(f"Estimate after about {cost:.1%} costs (spread + locate); official numbers in the midnight "
                        "summary." if cost > 0 else "Estimate before costs; official numbers in the midnight summary."))
    return "\n".join(lines)

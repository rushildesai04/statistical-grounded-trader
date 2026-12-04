# Locate feasibility, the alert-time answer record, and paid-feed acceptance (2026-12-02)

Status: PREPARED. No account was opened or funded, no agreement accepted, no locate requested, no order sent, nothing
bought. Everything that needs an account is marked "after authorization".

What a pass here would and would not show. Thirty alert-time answers from a broker establish ACCESS (the broker
answers our question, unattended, at the alert) and COVERAGE (how often the answer is "shares available", and at what
quoted fee). They do not establish that an order would have filled, at what price, or that the short book makes
money after the fee. Those need orders, which are not authorized.

## 1. Recommendation: one broker, one endpoint

**Use the locate-quote endpoint of the broker we already use for paper trading, on a live margin account. Keep the
second broker's stock-loan list as the cross-reference it already is.**

Reason: it is the only candidate whose own reference documents an account-specific quantity and a quoted locate fee
per symbol, by API key, with a stated rule that a quote reserves nothing. The alternative needs a person to log in
every week and returns an indicative firm-wide figure.

| Asked | Recommended path (locate quotes) | Fallback (stock-loan figures at the second broker) |
|---|---|---|
| Account eligibility and minimum funding | "In order to trade on margin or sell short, you must have $2,000 or more account equity." Hard-to-borrow shorts are "Restricted to eligible margin accounts and requires an approved locate". The page does not define "eligible": question 11 of the vendor message | margin account, $2,000 net liquidating value to short; the lower-cost service tier cannot use the trading API (search excerpts only) |
| API access, unattended authentication | key and secret headers on each request; no interactive session. The endpoint is **live only**: "This endpoint is not available in paper trading." Our paper keys get HTTP 404 (measured 19:30 ET 12-02) | a desktop gateway that restarts itself daily, with a weekly two-factor login a person must complete; or a web session kept alive by a call a minute (search excerpts only) |
| What the API returns | `GET /v1/locates/quotes?symbols=` (at most 100 symbols): `available_qty` ("Available locate quantity."), `price` ("Locate fee per share. Omitted when no quantity is available."), `quoted_at`; per-symbol errors `symbol_not_found`, `easy_to_borrow`, `threshold_security`, `corporate_action`, `quote_unavailable`. Described as "real-time, account-specific availability and pricing" | shortable shares and a shortable indicator, which the broker's own reference calls "an indicative"; a fee rate in the web API and in the public file we already store every 15 minutes. No locate-request endpoint found |
| Does a query create a charge or commitment | "Quotes are advisory and do not reserve shares." Whether a quote is free is **not stated**: question 12. A locate REQUEST (`POST /v1/locates`) is a different call: it returns a `total_fee`, and "Locate fees ... are not credited back if you choose not to use the locate." The record below never calls it | not stated on any page read |
| Market data needed | none for the quote call itself. Our own time stamps and the price at the alert come from the feed we already have | a paid subscription is required for API market data, with $500 in the account on top (search excerpts only) |
| Official fee sources | locate fee: per share, quoted per request, no schedule published. Borrow fee while short: "Daily HTB stock borrow fee = Σ((each stock's HTB short $ market value x that stock's HTB rate) / 360)", charged "in the nearest round lot (100 shares)"; no rate is published | bundle $10 a month, waived at $30 of commissions (search excerpt only) |

Read on the vendor's own pages on 2026-12-02: the margin and short-selling page and the two locate references
(sources 1 to 3). Not verified, and asked in the vendor message: which accounts are "eligible"; whether quotes are
free and rate-limited; the hours quotes are served; how long a locate lasts. An older support page of the same
vendor (source 5) still says hard-to-borrow shorting is "not yet available"; the reference pages and a dated
announcement (source 4) are newer. Every statement about the second broker is a search excerpt, because its site
refuses automated reading; the one page read there is the API tick reference (source 6).

One limit to keep in view: a locate fee per share is not an annual borrow rate. The quote answers "can I, and what
does the locate cost"; the daily borrow fee on a held position is a second cost and its rate is not published.

## 2. Exact owner actions that unblock it

1. Send the vendor message (day audit, section 12). No commitment.
2. Decide: open, or designate, a live margin account at that broker with at least $2,000 of equity, and say that
   read-only keys for it may be put in the runner's secret store. Account, funding and agreements are the owner's
   acts; the keys are entered by the owner, never pasted in chat.
3. After that: one word to start the record in section 3. No order permission is needed for it and none is asked.

## 3. The alert-time answer record (defined before any answer exists)

Identifier `locate-answer-v1`. A record of answers, not a study of returns: it reads no outcome, and no outcome is
joined to it until its count is complete. It is separate from H1 (`short-ssr-limit-v1`), from the registered cohort
and from every registered sample; nothing here changes what the short book does.

| Item | Rule |
|---|---|
| Population | every alert the short book's entry rule evaluates in a session, in the order received: entered, skipped by a gate, and blocked alike. Not chosen examples. An alert whose symbol the broker does not know is a record ("symbol_not_found"), not an exclusion |
| When | one request per alert, sent when the entry decision is taken (the same moment the existing borrow flags are stamped). No second request for the same alert; no request at any other time |
| What is asked | the locate quote for the symbol. Nothing is requested, reserved or ordered |
| Intended quantity | the shares the book's sizing rule gives at that decision (weight x book value / price), computed before the answer is read and stored as computed; also the next round lot of 100 above it, because locates are sold in round lots |
| Stored per alert | alert id; symbol; our send time and our receipt time (our clock); the vendor's `quoted_at`; HTTP status; `available_qty`; `price` (fee per share); the error code if any; intended shares and round lot; whether `available_qty` covers the round lot; the second broker's list state at the same alert (already stored); the request's own latency |
| Meaning and freshness | an answer is fresh when `quoted_at` is within 5 seconds of our receipt time; otherwise it is stored and labelled stale. The quote is advisory: "available" means quoted as available to this account at that time, never "an order would have been accepted" |
| Missing, rejected, unavailable | each has its own class and all are counted: no answer in 5 seconds (one try, no retry inside the entry path); HTTP error by status; `quote_unavailable`; `threshold_security`; `corporate_action`; `easy_to_borrow`; zero quantity; quantity below the round lot. None is dropped and none is filled in later |
| Fees or commitments | none intended: only the quote call. If any charge appears on the account for quote calls, the record stops itself (OFF file) and the charge is reported the same day |
| Size and stop | 30 consecutive eligible alerts from the first one after it is switched on, then it stops and is read once. No extension, no restart, no dropping of an alert after seeing what the trade did |
| What is reported | counts by class; the share of alerts with the round lot covered; quoted fee per share and as a fraction of the position's dollars, as a distribution; agreement with the second broker's list; latency. No return is computed from it |
| What it must not touch | the entry decision. The request runs beside the entry path with its own 5-second limit; a failure or a slow answer changes nothing in the book |
| Activation | after the owner's authorization and a code review of the recorder; it needs live read keys, so it cannot be dry-run on the paper keys (HTTP 404) |

What 30 answers can decide: whether the next step (a real locate on a real order, which costs money and is a
separate decision) is worth asking for, and for which share of alerts. What they cannot decide: whether the short
book is profitable after fees.

## 4. Paid feeds: configuration and acceptance checks (nothing bought)

Three entitlements, bought and checked separately: the full stock tape, the option exchange feed (a paid plan and a
separately signed agreement), and locate quotes (a live account, section 1).

Prepared: `scripts/entitlement_check.py` (read-only, eight requests). It answers yes / no / unknown per feed for the
keys in use and prints no option price. Run on the runner at 00:15 ET on 2026-12-03 it answered "no" seven times
(403 for each full-tape stock request and for the option feed, 404 for locate quotes on paper keys). Run it the
hour an entitlement is approved, and again inside a session.

Criteria, fixed now so they cannot be fitted to the result. Proposed by me; they become binding when the owner
approves a purchase.

| Feed | Passes when | Measured today (free plan) |
|---|---|---|
| Stock full tape | the check's three full-tape requests answer "yes"; and at three in-session runs (10:00, 13:00, 15:55 ET) at least 20 of the 21 model names have a usable quote (two-sided, at most 1% wide, at most 5 seconds old) | recent full-tape data refused (HTTP 403); on the one-exchange feed 14 of 21 names usable at one mid-afternoon read |
| Stock full tape, the short book's question | on 20 consecutive alerts, the full tape's first print at or above the stop is seen by the live check within 5 seconds of the print (today: BFRG's stop crossing on 12-02 was seen 15.5 minutes late, by the official-candle check) | not measurable without the feed |
| Option exchange feed | the check's two option requests answer "yes"; at the options recorder's capture second at least 20 of 21 selected contracts have a two-sided quote at most 5 seconds old on 5 consecutive sessions | refused (HTTP 403, agreement not signed) |
| Locate quotes | section 3 | HTTP 404 on paper keys |

What is NOT prepared on purpose: the live path's feed is not switched by a setting today (the one-exchange feed is
written into the listener's requests), and the options recorder's feed is part of its registered record. Moving
either to a paid feed is a reviewed code change made after the entitlement passes, recorded as a new version beside
the old one, never a silent swap.

## 5. Data access: what is verified, the one message, the smallest trial (2026-12-04)

Why this section exists: the same missing-feed finding has come back three times (the late-seen stop of 12-02, the
six model names with no usable quote at the options capture, seven of 23 short entry steps not decided). It is one
bottleneck. Everything that can be settled without the vendor is settled here; what is left is one message.

| Question | Answer | How it is known |
|---|---|---|
| What the keys in use have today | the free plan: real-time data from one exchange; the full tape only once it is 15 minutes old; recent full-tape requests are refused with "subscription does not permit querying recent SIP data" | read on the runner, 2026-12-04 13:45 ET |
| The paid plan | "Algo Trader Plus", "$99 / month": stocks from "All US Stock Exchanges", unlimited streaming symbols, 10,000 history requests a minute; options on the exchange feed | vendor's market-data page (source 8) |
| The free plan, for comparison | one exchange, 30 streaming symbols, 200 requests a minute; options on the indicative feed | source 8 |
| What the indicative option feed is | quotes "are not actual OPRA quotes, they're just indicative derivatives"; trades "are also derivatives and they're delayed by 15 minutes" | vendor's option-data page (source 9) |
| Option history | "since February 2024"; bars, trades and quotes | source 9 |
| The option exchange feed for these keys | refused with "OPRA agreement is not signed": an agreement, apart from the plan | read on the runner, 2026-12-04 |
| How to subscribe | dashboard, "Plans & Features" in the left sidebar, then "Upgrade to AlgoTrader Plus" in the Market Data box | vendor's market-data FAQ (source 10) |
| Does the paid plan cover requests made with paper-trading keys | **not stated**; the pages say only that the free plan is the default "for both Paper and Live trading accounts" | question 1 |
| Fees beyond $99; professional or non-professional category | **not stated** | question 2 |
| Billing, activation time, cancelling, a partial month | **not stated** | question 3 |
| Where the option agreement is signed, its cost, whether it needs the paid plan | **not stated**; the two support articles one would expect do not exist (HTTP 404) | question 5 |

**The one message.** Destination: the vendor's support request form, https://alpaca.markets/support/request, sent
by the owner while logged in to the account the questions are about (no support e-mail address is printed on the
vendor's support or contact pages). It asks; it asserts nothing about the account. It replaces the 15-question
draft of 12-03: four of those are answered above.

> Subject: Questions before subscribing to Algo Trader Plus and using locates
>
> Hello. I would like written answers to the questions below, for the account this request is sent from.
>
> Market data plan
> 1. Does an Algo Trader Plus subscription apply to market-data requests made with the paper-trading API keys of
>    the same login, or only to live-trading keys? Can it be subscribed from an account that so far has only
>    used paper trading?
> 2. Beyond the $99 a month shown on your plans page, are there exchange, per-user or other fees? Is a
>    professional or non-professional declaration required, what decides the category, and what does each cost?
> 3. How is the subscription billed, how soon after upgrading is the entitlement active, can it be cancelled at any
>    time, and is a partial month pro-rated or refunded?
> 4. Is automated use by the account holder alone, with no display or redistribution to anyone else, permitted
>    under the standard terms?
>
> Options data
> 5. A request for the OPRA feed is refused with "OPRA agreement is not signed". Where is that agreement signed,
>    does it carry any fee, is it available without Algo Trader Plus, and does it apply to paper-trading keys?
> 6. With the OPRA feed, can historical quotes and trades of expired contracts be queried?
>
> Short locates (the locate quote and locate request endpoints in your API reference)
> 7. Your documentation says hard-to-borrow short sales are restricted to eligible margin accounts. What makes an
>    account eligible, and how is eligibility requested?
> 8. Is there any charge, commitment or limit for calling the locate QUOTE endpoint without requesting a locate?
>    What rate limit applies to it?
> 9. During which hours are locate quotes served, and how fresh is the quantity and fee in a quote?
> 10. How long does an accepted locate last, and is its fee charged when the locate is accepted or when it is used?
> 11. Where can the stock borrow rate that applies to a held hard-to-borrow short position be read (API field or
>     report) before the position is opened?
>
> Thank you.

**The smallest useful trial (the owner's decision; nothing is subscribed).** One month of the paid plan, $99 by the
plans page, plus whatever question 2 adds.

| Step | When | What it settles |
|---|---|---|
| `scripts/entitlement_check.py` on the runner | the hour the plan is active | whether the entitlement reaches the keys the runner uses (question 1 answered by measurement if the vendor has not answered) |
| The same check inside a session, three times | first session | 20 of 21 model names with a usable quote (today 14 to 15) |
| A full-tape reader BESIDE the live path, deciding nothing | 20 consecutive alerts | how many entry steps and stop crossings the full tape would have let the book decide in time (today: seven of 23 entry steps not decided; a stop seen 15.5 minutes late) |
| Report against the criteria of section 4 | after the 20th alert | pass or fail, by the criteria fixed before the purchase |
| Cancel, or ask for the next decision | before the month renews | switching the live path's feed is a separate authorization and a reviewed change of its own; so is the option feed for the recorder |

What the trial cannot show: that a timely stop or a decided entry makes the short book profitable. It removes a
known measurement and execution gap; the economics are the registered cohort's to answer.

## Sources

1. Vendor documentation, margin and short selling: https://docs.alpaca.markets/us/docs/margin-and-short-selling.md (read 2026-12-02)
2. Vendor API reference, locate quotes: https://docs.alpaca.markets/us/reference/listlocatequotes (read 2026-12-02)
3. Vendor API reference, create locates: https://docs.alpaca.markets/us/reference/createlocates (read 2026-12-02)
4. Vendor announcement of locates by API, dated 2026-06-24: https://alpaca.markets/blog/htb-trading-api-locates/ (as reported by the research pass)
5. Vendor support page saying hard-to-borrow shorting is not yet available (older): https://alpaca.markets/support/short-selling-fees (as reported by the research pass)
6. Second broker, API tick reference (page marked deprecated): https://interactivebrokers.github.io/tws-api/tick_types.html (read 2026-12-02)
7. Vendor support request form: https://alpaca.markets/support/request (read 2026-12-02)
8. Vendor documentation, market data plans: https://docs.alpaca.markets/docs/about-market-data-api (read 2026-12-04)
9. Vendor documentation, historical option data: https://docs.alpaca.markets/docs/historical-option-data (read 2026-12-04)
10. Vendor documentation, market data FAQ: https://docs.alpaca.markets/docs/market-data-faq (read 2026-12-04)

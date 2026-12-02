# Review of the owner's options guide ("Becoming an Options Pro", 50 pages) against current sources

Written 2026-12-02. The guide was read whole, page images included (payoff diagrams, the two option-chain
screenshots, the candlestick cheat sheet, the two trade screenshots on page 35). It is treated as source material to
be checked, not as a specification. It is paraphrased and cited by page; its text is not copied into the repository
(its glossary reproduces a day-trading book's glossary, with that book's first-person rules and figure references
left in, pages 37 to 50).

**What the guide is.** A beginner's primer: definitions (chapters 1 to 2), seven textbook structures with
expiration payoff diagrams (chapter 3), chart and candlestick pattern descriptions (chapters 4 to 7), three kinds of
analysis (chapter 8), the author's personal hedging habits (chapter 9) and a glossary. **It contains no trading rule
that can be automated as written**: no universe, no entry signal, no contract-selection rule, no exit rule, no size
rule, no measured result. Every pattern claim ("typically", "extremely strong") is stated without data. Its numeric
examples are illustrations at expiration; two of them are priced unrealistically (below).

Legend for "Kind": M = mechanics (checkable fact), A = discretionary advice, E = example, T = testable strategy as
written (none found).

## 1. Review matrix

| Pages | Topic | What it says | Kind | Assumptions / conditions | Missing for automation | Accuracy and correction | Relevance to us |
|---|---|---|---|---|---|---|---|
| 4 | Option definition, four elements | right not obligation; underlying, strike, expiration; 100 shares a contract; "most people sell the option back" | M | standard equity option | exercise style, settlement, adjusted contracts | Mostly right. Wrong or incomplete: (a) "after the date has passed ... worth nothing": an option at least $0.01 in the money at expiration is exercised by exception unless the holder instructs otherwise, and becomes a stock position [S1]; (b) the strike is the price of the UNDERLYING on exercise, not "the price the option can be bought or sold at"; (c) 100 shares holds only for unadjusted contracts: after splits, special dividends and mergers the deliverable and multiplier can differ [S3] | must-have guard: refuse contracts whose size is not 100 or whose root differs from the underlying |
| 4-5 | Car-deposit analogy | deposit = premium; resell the deal or exercise | E | | | fine as an analogy | none |
| 5 | Calls; Figure 1 (four quadrants); Figure 2 | call buyers bullish, sellers bearish or neutral; example: $100 call bought for $2, stock $110 at expiry, profit $8 a share | M, E | at expiration | | arithmetic right. Figure 2 is an EXPIRATION payoff (flat -$200, break-even 102). Before expiration the value also moves with time and implied volatility | definitional |
| 6 | Puts; Figure 3; reading a chain (Figure 4, AAPL 1/20/21) | put buyers bearish; chain columns: ask = price to buy, bid = price to sell | M, E | | | labels right. Example "bought for $0.72, stock falls to $250, sells the option, makes $1,000 minus premium" equates the sale price with intrinsic value: true only at expiration; earlier the option carries extrinsic value, and the sale is at the BID | bid/ask convention is the fill model's basis |
| 7 | Moneyness (Figure 5, FB chain) | ITM / ATM / OTM for calls and puts | M | | | figure labels are correct. Side note is wrong: "long calls and puts ... any reasonable increase in the underlying will raise the option's premium": a put loses value when the stock rises, and a call can lose value while the stock rises (time decay, falling implied volatility) | key risk for any long-option arm |
| 7-8 | Intrinsic and extrinsic value (Figure 6) | premium = intrinsic + extrinsic; extrinsic = time value and implied volatility; extrinsic goes to zero at expiration | M | | | right. The TSLA put example says "we sell a put": intrinsic value does not depend on which side one is on | definitional |
| 9 | Delta | change in option price per $1 in the underlying; call 0 to 1; "put 1-0" | M | small moves, other inputs fixed | | put delta runs from -1 to 0 (the sign is the point). Delta is a model output, not an observation | a delta-based selection rule imports a pricing model; prefer a moneyness rule |
| 9 | Theta | price lost per day; highest at the money | M | | | "an option with theta -0.50 loses 50 cents every day" is not constant: decay accelerates into expiration | dominant cost for one-day holds |
| 9 | Gamma | change in delta per $1; highest at the money and near expiration | M | | | right | explains expiry-week risk |
| 9 | Vega | price change per 1% change in implied volatility | M | | | "1%" means one volatility point. Not said anywhere: implied volatility usually falls after a scheduled event, so a long option can lose on a correct direction call | earnings nights |
| 10 | Long put; long call (Figures 7, 8) | loss capped at the premium; "break-even does not matter as much" to someone flipping the premium; a call "will give a much better return" than shares | A | | which strike, which expiration, when to sell | "much better return" is leverage: the percentage loss is as much larger, up to 100% of the premium. "Unlike a short put" should read "unlike a short stock position" | the only structures simple enough for a first arm |
| 10-11 | Short put (Figure 9) | income; "buy the stock at a discount" if assigned | A | cash or margin to take assignment | collateral, assignment handling | omitted: the seller is OBLIGATED to buy at the strike; loss is the strike less the premium, per share, times 100; assignment can come at any time for American-style options [S2] | not for us now: assignment creates stock positions |
| 11 | Covered call (Figure 10) | "a safer option strategy"; income; protection against a decline | A | holds 100 shares per call for the option's life | | protection is only the premium received; upside is capped; a short call in the money before an ex-dividend date can be assigned early [S2] | not applicable: our model calls last one day and hold no multi-week stock |
| 11-12 | Married put (Figure 11) | a floor under a stock holding; cost is the premium | M, A | | | right | not applicable (same reason) |
| 12 | Debit spreads (Figures 12, 13) | buy one option, sell one further out of the money; max loss = debit; max gain = width less debit | M, E | both legs filled together; held to expiration | leg selection, exit before expiration | arithmetic right. Omitted: short leg can be assigned early; at expiration a stock price between the strikes leaves an exercised long leg and an unexercised short leg, or the reverse [S1] | defined risk, but multi-leg execution and expiration handling |
| 13 | Credit spreads (Figures 14, 15) | sell one option, buy one further out; max loss = width less credit; "great ... for growing a small account"; best in high implied volatility | A, E | | selection, management, assignment | collateral rule right [S10]. **Both examples are in-the-money spreads presented as income trades.** Bullish: stock 140, sell the 148 put, buy the 147 put, "credit $80, risk $20": it only wins if the stock rises above 148; the small risk is the price of a low probability. Bearish: stock 140, sell the 135 call, buy the 140 call for a $4.50 credit on a $5 width: the short call is already in the money (early-assignment risk), and that credit is not a realistic price with the stock at 140. "Consistent income" and "high IV is the best time" are convention, not evidence | not for us now |
| 14 | Iron condor (Figure 16); AMZN earnings example | sell an out-of-the-money call spread and put spread; example: $5-wide wings, 2405/2420 short strikes, "credit 475, max loss 25" | A, E | held to expiration | | arithmetic right for the stated prices, but the conclusion is upside down: a credit of $4.75 on $5 of risk means the market gives about a 5% chance of finishing in a 15-point range on a $2,400 stock through earnings. Full profit needs a close between the SHORT strikes 2405 and 2420, not "between 2400 and 2425". Four legs, pin risk at expiration [S1] | no |
| 14-15 | Long straddle, long strangle (Figures 17, 18) | unlimited gain, loss limited to premium; for events (earnings, FDA) | A | | when to exit; what "large move" is priced | right as far as it goes; omits that the premium already prices the expected move and that implied volatility falls after the event | no forecast of volatility exists here |
| 15-18 | Reversal patterns: double top and bottom, head and shoulders (and inverse), rising and falling wedge (Figures 19-24) | shape, "confirmation: a close beyond the trend line", volume description | A | | **objective definition is unspecified**: no pivot rule, no minimum size, no time frame, no measured hit rate, no stop except one line (page 17: stop at the bottom of the right shoulder) | no reliability evidence given. "This will typically result in ..." is unsupported | not usable as written |
| 18-20 | Continuation patterns: wedges, rectangles, pennants (Figures 25-30) | same format | A | | same | the falling-wedge text is copied from the reversal chapter and still says it "will result in a reversal" under the heading "continuation" | not usable |
| 20-21 | Triangles ("bilateral") | ascending, descending, symmetrical | A | | same | ascending triangle is described with "horizontal support" (the flat line is resistance); "if we see a downside breakout we sell (puts) upside and we buy (calls)" is garbled; the symmetrical triangle is called "bullish" although the chapter is titled bilateral | not usable |
| 21-26 | Candlesticks: hammer, engulfing, morning and evening star, three soldiers / crows, doji, spinning top, three methods; third-party cheat sheet | pattern names with "potential direction" | A | "taken on multiple time frames" | objective definitions (body and wick ratios, trend definition) unspecified | no evidence; several internal slips (the three-white-soldiers text describes one candle; doji listed under continuation) | not usable. Note: our long book's base-break setups are defined numerically and tested; nothing here adds to them |
| 26-27 | Sentiment analysis; SNAP example | a celebrity tweet and a 7% fall | E | | | one anecdote; the fall was the next trading day | none |
| 27-29 | Fundamental analysis | statements, moat, management, governance | A | long-term investing | | generic; not about options | none |
| 29-31 | Technical indicators: MA, EMA, stochastic, MACD, Bollinger, RSI, Fibonacci | definitions and customary thresholds (20/80, 30/70) | M, A | | which indicator, which threshold, which action | definitions fine; thresholds are customs. The glossary (page 47) uses 10/90 for RSI instead | none new |
| 32-36 | Hedging, the author's habits | hedge long calls with SPY or QQQ puts or VXX / UVXY / SQQQ calls; 5 to 30 trading days out, near the money; 10 to 20% of the long-option dollars; two examples | A, E | a portfolio of long calls in a bull market | when to hedge ("suspicion"), which instrument, exit | errors: UVXY is described as "2x VXX"; it is 1.5x the short-term VIX futures index [S6]. VXX is called "VIX"; it tracks VIX futures, not the spot index, and decays from the futures roll [S6]. SQQQ is a daily-reset 3x inverse fund; over more than a day its return is path dependent. "You want your hedge decaying as much as possible" contradicts the preceding sentence (lower theta is wanted). The two examples (SPY puts +220% in a week, October 2020; VXX and UVXY calls +31% and +62% in five minutes, 2021-01-06) are selected winners with no record of the hedges that expired worthless | no: our books are paper, sized small, and no drawdown problem has been shown that a hedge would solve at its cost |
| 33 | Position size for hedges | 10 to 20% of the long-option capital | A | | | a habit, no basis given | none |
| 36 | Trade management | take the hedge's profit when it has paid for the positions; "average down" a losing hedge or roll it; "cash is king" | A | | | averaging down a decaying option adds to a losing position; no rule | none |
| 37-50 | Glossary | about 190 terms, mostly stock day-trading | M | | | errors that matter: "EOD: trading day ends at 4:30 pm" (the regular session ends 16:00 ET; standard equity options stop trading at 16:00 and the exercise decision can be made until 17:30 ET at most brokers [S1]); "Volume: contracts traded" (shares, for stock); "market cap = dollar value of the float" (shares outstanding times price); the pattern-day-trader $25,000 rule is described as current: FINRA replaced it with intraday margin standards effective 2026-06-04, phase-in to 2027-10-20 [S4]; the short-sale restriction entry says "can only short when the price is going higher": the rule is that a short sale must be priced above the national best bid for the rest of that day and the next [our H1 documents]; "thinkorswim by TD Ameritrade" (now Schwab) | the SSR entry matters to our short book and is already handled correctly in H1 |
| 50 | Notice | "nonprofit educational purposes", a fair-use statement | - | | | the glossary's source is not credited | do not copy the text into the repository |

## 2. Points the guide simplifies, checked against current sources

"Verified" means the cited page states it (found by search on 2026-12-02; the rule text itself was not opened unless
said). "Runner" means read from our own account with existing keys the same day. "Inference" is ours.

| Topic | Finding | Status |
|---|---|---|
| Contract multiplier, adjusted contracts | standard contract delivers 100 shares; splits by a whole number change the number of contracts and the strike; other splits, reverse splits, spin-offs, mergers and special cash dividends (at least $12.50 a contract) change the deliverable; ordinary dividends change nothing; adjusted contracts trade beside standard ones and are often illiquid | verified [S3] |
| Exercise style and settlement | stock and ETF options are American-style and settle in shares; broad index options (SPX, XSP) are European-style and settle in cash | verified [S5] |
| Expiration and automatic exercise | options $0.01 or more in the money at expiration are exercised by exception; a broker may use another threshold; a holder can instruct otherwise until the broker's cutoff (17:30 ET cited); a spread can expire with one leg exercised | verified [S1]; OCC rule text not opened |
| Assignment, early assignment | a short American-style option can be assigned any day; most likely for an in-the-money call just before an ex-dividend date when the dividend exceeds the remaining time value, and for hard-to-borrow stocks | verified [S2] |
| Option value despite a favourable move | time decay and a fall in implied volatility can outweigh delta | inference from the definitions on the guide's own page 9; standard |
| Bid / ask | a buyer pays the ask, a seller receives the bid; a stop order's stop price is a trigger, not a price | verified [S7] |
| Maximum loss and gain | long option: premium. Debit spread: debit / width less debit. Credit spread: width less credit / credit, and that amount is the collateral | verified [S10] |
| Spread leg risk, capital | legs filled separately leave a naked leg; at Alpaca a multi-leg order is cancelled or replaced only as a whole | verified [S8] |
| Liquidity and stop orders | stop orders on options can trigger on a wide quote and fill far from the stop; exchanges no longer accept stop orders, brokers simulate them | verified [S7] |
| Dividends, corporate actions | see assignment and adjustments | verified [S2][S3] |
| Day-trading rule | $25,000 pattern-day-trader minimum replaced by intraday margin standards, effective 2026-06-04 | verified [S4] |
| Broker approval | a broker must deliver the options disclosure document at or before approving an account for options and approve each account specifically | verified [S9] |
| Our paper account | options approved level 3, trading level 3 (multi-leg), paper options buying power about $50,000 | runner, 2026-12-02 |
| Options market data on our keys | indicative feed: answers (quotes are derived, not OPRA quotes; trades 15 minutes late). OPRA feed: refused, "OPRA agreement is not signed" | runner; [S8] |
| Fees at Alpaca | no commission for retail API accounts; per contract: options regulatory fee $0.02685 (buys and sells), OCC clearing $0.02, FINRA activity fee $0.00279 on sells; subject to change | verified [S8], not the fee schedule itself |
| Expiration handling at Alpaca | positions at risk are closed by the broker from about 15:30 ET on expiration day on a best-efforts basis; automatic exercise of in-the-money contracts; do-not-exercise only through support; assignments appear only by polling, a day late in paper | verified [S8] |

## 3. What each structure would need before it could be automated

"Unspecified" means the guide gives nothing; any value would be ours and must be labelled so.

| Structure (pages) | Universe | Signal | Contract selection | Entry / exit | Size | Events, expiration, assignment | Verdict |
|---|---|---|---|---|---|---|---|
| Long call or put (10) | unspecified | unspecified ("if you think ... will drop") | unspecified (one example strike) | unspecified ("flip the premium") | unspecified | long only: no assignment; must never be held into expiration by accident | automatable only with OUR signal and OUR selection rule |
| Short put (10-11) | unspecified | unspecified | one example | unspecified | unspecified | assignment at any time creates stock | no |
| Covered call, married put (11-12) | holder of 100 shares | none | unspecified | unspecified | 1 per 100 shares | early assignment around dividends | not applicable to one-day books |
| Debit spread (12) | unspecified | unspecified | "further out of the money" | unspecified | unspecified | two legs; short-leg assignment; expiry between strikes | possible later; adds multi-leg execution |
| Credit spread (13) | unspecified | "high implied volatility" (no threshold) | unspecified | unspecified | unspecified | as above, with the short leg nearer the money | no |
| Iron condor (14) | unspecified | "no move" / an earnings date | unspecified | hold to expiration | unspecified | four legs; pin risk | no |
| Straddle, strangle (14-15) | unspecified | a scheduled event | same strike / out of the money | unspecified | unspecified | volatility collapse after the event | no: no volatility forecast |
| Chart and candle patterns (15-26) | unspecified | pattern "confirmation" | none | "close beyond the line"; one stop mentioned | none | none | definitions unspecified: not automatable without inventing them |
| Hedge overlay (32-36) | a book of long calls | "suspicion" of a pullback | near the money, 5 to 30 trading days | profit covers the hedged dollars | 10-20% of the hedged dollars | none stated | no demonstrated need |

Ranking for our environment (data we can get, execution complexity, risk, research cost, testability):

| Rank | Candidate | Why here |
|---|---|---|
| 1 | **A long call in place of the stock for the registered megacap long-call signal** | the only place we have a registered signal on optionable, liquid names (all 21); one leg; loss capped at the premium; the stock version is already a registered ledger, so the comparison "stock, option, no trade" exists by construction; data can be collected prospectively at no cost |
| 2 | A long put in place of the short stock for the alert fade | would remove the fade's hardest problems (borrow, the price test, loss beyond the stop), but **30 of the 38 stocks shorted since 11-01 have no listed options at all** (runner, 2026-12-02), and options on the rest are thin after a 60% morning. A coverage count, not a build |
| 3 | Put debit spread on optionable fades | as 2, plus two legs |
| 4 | Hedge overlay | no need shown; steady cost |
| 5 | Credit spreads, condors, straddles | no signal of ours; short-option tail risk; multi-leg; assignment |
| - | Covered call, married put, patterns | not applicable or undefined |

The plan built on rank 1 is `options_arm_plan_2026-12-02.md`.

## Sources

- [S1] Options Industry Council, options exercise FAQ: https://www.optionseducation.org/referencelibrary/faq/options-exercise ; E*TRADE, expiration process and risks: https://us.etrade.com/l/h/options/expiration-process-risk ; Interactive Brokers, delivery, exercise and corporate actions: https://www.interactivebrokers.com/en/index.php?f=1567
- [S2] Schwab, the risks of options assignment: https://www.schwab.com/learn/story/risks-options-assignment ; Cboe, dividend risk on short calls: https://www.cboe.com/insights/posts/dont-get-stuck-paying-the-dividend-on-your-short-trade ; Fidelity, dividends and assignment risk: https://fidelity.com/learning-center/investment-products/options/dividends-options-assignment-risk
- [S3] Options Industry Council, splits, mergers, spin-offs: https://www.optionseducation.org/referencelibrary/faq/splits-mergers-spinoffs-bankruptcies ; Fidelity, contract adjustments: https://www.fidelity.com/learning-center/investment-products/options/contract-adjustment
- [S4] FINRA Regulatory Notice 26-10: https://www.finra.org/rules-guidance/notices/26-10 ; Federal Register, 2026-04-17: https://www.federalregister.gov/documents/2026/04/17/2026-07485/self-regulatory-organizations-financial-industry-regulatory-authority-inc-notice-of-filing-of
- [S5] Cboe, product comparison and settlement style: https://www.cboe.com/en/tradable-products/product-comparison/ ; https://www.cboe.com/insights/posts/why-option-settlement-style-matters
- [S6] ProShares UVXY: https://www.proshares.com/our-etfs/strategic/uvxy ; S&P VIX futures indices methodology: https://spglobal.com/spdji/tc/documents/methodologies/methodology-sp-vix-futures-indices.pdf
- [S7] SEC investor bulletin on stop orders: https://www.investor.gov/additional-resources/news-alerts/alerts-bulletins/investor-bulletin-stop-stop-limit-trailing-stop ; FINRA, stop orders in volatile markets: https://finra.org/investors/insights/stop-orders-factors-consider-during-volatile-markets ; Interactive Brokers, use of stop orders: https://www.interactivebrokers.com/support/faq/content/1000188511
- [S8] Alpaca documentation: options trading https://docs.alpaca.markets/docs/options-trading ; multi-leg in paper https://docs.alpaca.markets/us/changelog/multi-leg-level-3-options-trading-in-paper ; expiration FAQ https://docs.alpaca.markets/us/docs/options-expiration-0-dte-faq ; market data plans https://docs.alpaca.markets/docs/market-data ; historical option data https://docs.alpaca.markets/us/docs/historical-option-data ; OPRA default-feed change of 2026-11-10 https://docs.alpaca.markets/us/v1.4.2/changelog/2026-11-10-opra-feed-b3cd237 ; option contracts endpoint https://docs.alpaca.markets/reference/get-options-contracts ; fees https://alpaca.markets/support/what-are-the-fees-associated-with-options-trading ; regulatory fees https://docs.alpaca.markets/us/docs/regulatory-fees
- [S9] FINRA Rule 2360: https://www.finra.org/rules-guidance/rulebooks/finra-rules/2360 ; Regulatory Notice 21-15: https://www.finra.org/rules-guidance/notices/21-15
- [S10] Cboe strategy-based margin: https://www.cboe.com/us/options/strategy_based_margin ; Cboe margin manual: https://cdn.cboe.com/resources/membership/Margin_Manual.pdf

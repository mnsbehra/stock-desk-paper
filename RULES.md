# The rules

These are the swing rules the code follows (`rules.py`, settings in `portfolio.yml` under `swing_rules`).
They were picked by the 10-year walk-forward test in [results/backtest.md](results/backtest.md). General guidance only:
the desk sends alerts and never places an order. You decide and trade in IBKR yourself.

**Honest status:** no tested combination passed every check in both test periods. Under fixed sizing (5) the live
rules (with the REPEAT filter since the 6 Dec 2026 combination test) pass every check in the first 7 years, but in the
last 3 years their return per unit of drawdown is below simply holding SPY, and they make far less than SPY overall. Treat it as a disciplined way to trade
dips, not as a proven edge.

**Live rules today, same 10-year test** (entry D, the exits in 6, ranking order, REPEAT filter on, RED = STRONG only
within the 50% cap, sized on a fixed EUR 10,000, 5): first 7 years 4.70% a year (max drawdown -11.34%), last 3 years
4.71% (-13.57%), full 10 years 3.88% (-15.33%). Before the combination test (no REPEAT filter): 3.21% (-12.78%), 3.30%
(-17.52%), 3.00% (-14.70%). Holding SPY in EUR made 14.4% a year over the same 10 years (QQQ 19.5%, VWCE 11.7%). The Backtest
tab shows these next to the grid pick, and its equity chart shows the live rules.

**RED rule (6 Dec 2026, adopted):** RED allows **only STRONG setups (5.1), half size, up to 50% of the fund invested**
(EUR 5,000, holdings count); the open-risk, sector and max-position caps still apply and non-STRONG setups are blocked.
In the same 10-year test (fixed sizing, old factor order): last 3 years 11.91% a year, max drawdown -13.00%; full 10
years 3.41% a year (old 2-dip-trade rule: 15.39% / -9.48% and 4.04%; the dip-or-STRONG funds rule: 5.06% / -13.85% and
2.51%). Under fixed sizing the old 2-dip-trade rule did better in the last 3 years and the full 10 years; the mode stays
`strong` until the owner decides. See the RED rule section of
results/backtest.md. `swing_rules.red_mode` in `portfolio.yml` selects the mode: `strong` (live), `funds` (dip or STRONG,
same cap) or `slots` (the old 2 dip trades).

**Ranking, REPEAT filter and 52-week-high exclusion (6 Dec 2026):** setups are **ranked best first (#1, #2, ...)**
on the owner dashboard, the guest view and in alerts, and capital is allocated in rank order (4.2). The **REPEAT filter
(4.1) is on**; the 52-week-high exclusion is built and shown on every setup but is **off**.

**Combination test (6 Dec 2026, owner's choice: switch to the best):** under fixed sizing, repeat filter {off, on} x
order {ranking, factor} x RED {STRONG only, old 2 dip trades}, plus the 52-week-high exclusion and the news proxy on the
best 2 base combos (14 combos; table in results/backtest.md, "Combination test"). Pick rule: beat the old live rules on
CAGR/DD in both periods, worst drop at most 15% in each, highest CAGR/DD in the weaker period, simpler if within 0.03.
Two combos beat the old live rules in both periods; the winner, now live, is **ranking + REPEAT filter + RED = STRONG
only** (CAGR/DD 0.41 and 0.35 vs 0.25 and 0.19). The other, REPEAT filter with the old factor order (0.25 and 0.49),
beat the old live rules in the first 7 years by only 0.002, so it was not picked. With 14 combos tried on one history,
part of the gain is likely luck.

**News check (6 Dec 2026):** the top 25 setup candidates are checked against headlines from the last 3 trading days
(4.3). Material bad news blocks a setup and the capital moves to the next rank; mildly negative news costs 30 ranking
points, clearly positive news adds 10; a market-wide warning banner shows on big macro bad news. It cannot be
backtested (no free historical headlines); a price/volume proxy for news-driven drops was tested and is **off** because
no variant raised return/drawdown in both periods on top of the live rules (results/backtest.md, "News check and the news proxy").

**India market (8 Dec 2026): WATCH ONLY.** A US | India switch at the top of the dashboard shows the same rules on
the Nifty 500 set (Nifty 50 + Next 50 + Midcap 150 + Smallcap 250, 500 NSE stocks), with a Nifty 50 market light, sizes in
INR and whole shares (10). In the same 10-year test India made 6.77% a year (max drawdown -11.73%, CAGR/DD 0.58) in the
first 7 years and 4.75% (-16.23%, 0.29) in the last 3: ahead of the US live rules (0.41) in the first period, behind them
(0.35) in the last 3 years, with a drop over 15% there, on a universe that flatters it (today's members only). India setups
are shown and sized for reference but never alerted; the owner keeps India watch only whatever the backtest says.

**Recovery watch table (6 Dec 2026):** a separate Recovery tab lists stocks at least 50% below their 52-week high that
are turning up with clean news, a healthy P/E, no results collapse, a cash cushion and growth ahead (9). Watch only: it
never sizes, orders or changes the swing rules, and it is not backtested (no free historical fundamentals).

## 1. Scope

- **Swing trades only.** Long-term holdings (`rule: long_term_200dma`, today NVDA) are never sized, capped or stopped by
  these rules. They live on the dashboard's Long-term tab with one rule: alert once when a *finished* daily close crosses
  below the 200-day average (an info alert when it is back above).
- Swing account: **EUR 10,000**. US prices are converted at the day's ECB reference rate.
- **India (10)** runs the same rules on NSE stocks in its own dashboard view; it is **watch only**.

## 2. Universe

- S&P 500 + Nasdaq-100 + S&P 400 midcaps (Wikipedia lists, refreshed at most weekly; prices every run).
- Liquid only: price above $10 and 20-day average dollar volume above $20M.

## 3. Market light (traffic light)

- **RED:** QQQ closes below its 50-day average.
- **GREEN:** QQQ and SPY above their 50-day averages and QQQ's 20-day above its 50-day.
- **YELLOW:** anything else.

## 4. Entry (rule D = B or C)

Trend filter (both B and C): price above the 200-day, 50-day above the 200-day, within 35% of the 52-week high, and the
6-month return in the top half of the universe.

The 52-week-high condition is `swing_rules.trend_max_below_high_pct` in `portfolio.yml` (**35**, live; `null` = off).
Tested 6 Dec 2026 at 25%, 50% and removed (section "Trend filter: the 'within 35% of the 52-week high' condition" in
results/backtest.md): none beat 35% on CAGR/DD in both periods with the live rules (25% lowered both; 50% and removed
lowered the first 7 years and the full 10 years and tied the last 3), and removing it adds only ~1-2 stocks a day to the trend filter, so 35% stays. Setups,
watchlist and holdings tables show the 52-week closing high and low, % below the high and % above the low (shown only,
no effect on the rules).

- **B, mild dip:** the lowest of the last 3 closes is 3-8% below the 20-day closing high, a recent low touched within 2%
  of the 20-day or 50-day average, and today closes above the 50-day.
- **C, medium dip:** the lowest of the last 3 closes is 8-15% below the 20-day closing high, still above the 200-day.
- **Bounce day (both):** today closes higher than yesterday and in the upper half of today's range.
- **No entry** within 5 trading days of earnings.
- When several stocks qualify, they are ranked by the score in 4.2. The factor score (momentum, low volatility, RSI near
  60, distance to the averages, volume trend, drawdown) and the cycle phase only rank; they never create a trade.
- Signals are judged on the **finished close**. The ~19:30 Helsinki run sees an unfinished bar, so anything it finds is
  marked **PENDING close** and is confirmed (or dropped) by the next run after the US close. Act at the next open.

### 4.1 REPEAT history (shown on every setup; filter off)

- **Counted setups:** the days rule D fired in the previous **126 trading days** (about 6 months, today excluded). Counted
  from the oldest, a setup counts only if it is **at least 10 trading days** after the previous counted one, so one long
  dip counts once.
- **Worked:** after entry at the next open, the price (daily high) reached **+5%** or got back to its **prior 20-day
  closing high**, whichever is lower, before the daily low touched the stop (the tighter of 2x ATR and -7.5%). A day that
  touches both counts as stopped; a setup still open today has not worked yet.
- Each setup shows "repeats worked/counted" and the dates with worked or failed.
- **REPEAT filter** (`swing_rules.repeat_filter`, **on** since 6 Dec 2026): a setup needs at least `repeat_min_worked` (2)
  counted setups that worked; others show "BLOCKED: repeat filter". Under fixed sizing it raised CAGR/DD from 0.25 to 0.41
  (first 7 years) and from 0.19 to 0.35 (last 3 years); CAGR 4.70% / 4.71% / 3.88% (first 7 / last 3 / full). Standalone, setups whose earlier dips had worked twice or more still averaged less per trade
  than first-time dips; the gain comes from which setups get the capital.
- **52-week-high exclusion** (`swing_rules.near_high_exclude`, **off**, `near_high_pct` 3): when on, setups closing within
  3% of the 52-week closing high are blocked. Off: under fixed sizing it lowered CAGR/DD in the first 7 years (0.11 vs
  0.25) and raised it in the last 3 (0.39 vs 0.19), so it does not qualify. The room below the
  52-week high still counts in the ranking.

### 4.2 Ranking (live)

**score = 100 if STRONG (5.1), else 0; plus 40 x min(repeats worked, 3)/3 + 20 x repeat success rate (worked/counted)
+ 30 x factor score/100 + 10 x min(room below the 52-week high, 15%)/15%.** Highest score = **#1**.

- STRONG setups always rank above the rest; within each group the 0-100 points reward a repeat track record, the
  factor score and room below the 52-week high (capped at 15%, so a deep fall does not score extra).
- Every signal today is ranked; the dashboard shows the best 25. Capital is allocated in rank order (#1 first), then
  every cap applies as before. The guest view numbers its holdings-free list from #1 without gaps.
- Tested (fixed sizing): without the REPEAT filter, versus the old factor order, CAGR/DD was 0.25 vs 0.17 in the first
  7 years, 0.19 vs 0.92 in the last 3 years and 0.20 vs 0.20 over 10 years. With the REPEAT filter (live): 0.41 vs 0.25,
  0.35 vs 0.49 and 0.25 vs 0.33. Ranking stays live because it was the only order that clearly beat the old live rules in
  both periods (combination test). Rank buckets are not cleanly monotonic, so
  treat the order as a tie-breaker, not a proven edge.

### 4.3 News check (live; `swing_rules.news_filter`)

- **Who:** only the best `news_check_top` (25) ranked candidates, so runs stay fast. Headlines are cached in
  `data/news_cache.json` for 3 hours, so each scheduled run (premarket, intraday) fetches fresh ones.
- **Sources (free, no keys):** Yahoo Finance and Nasdaq ticker RSS, kept only when the article link is on an allow-listed
  publisher domain (Yahoo Finance, Nasdaq, Reuters, AP, CNBC, MarketWatch, WSJ, Barron's, Bloomberg, FT, Investor's
  Business Daily, Business Wire, PR Newswire, GlobeNewswire, SEC); Zacks, Motley Fool, InvestorPlace, MarketBeat, Benzinga
  and similar bylines are dropped. SEC EDGAR 8-K item codes are read too. Opinion, listicle and promo headlines ("should
  you buy", "fair value", law-firm class-action ads, market-size reports) are ignored.
- **Window:** headlines published since the start (New York time) of the 3rd most recent trading session
  (`news_lookback_tdays`), weekend news included.
- **About the company:** a headline counts only if it names the company (its name, a distinctive first word of the name,
  or the ticker as $TICK, (TICK), NYSE:TICK or a capitalised word). Only the clause that names the company is scored, so
  "Wells Fargo lifts Amgen, cuts Gilead" is negative for Gilead and not for Amgen.
- **Bad news = hard block** ("BLOCKED: bad news: <reason>"): guidance cut or profit warning, analyst downgrade (or a fresh
  Sell call), SEC/DOJ/FTC probe or major lawsuit, accounting issue or restatement, CEO/CFO sudden exit, dilutive share
  offering, FDA rejection or failed trial, recall, bankruptcy or credit downgrade, big customer loss, hack or outage,
  delisting; 8-K items 1.03, 1.05, 3.01, 4.02. The block flows through allocation, so the capital goes to the next rank.
- **Negative = -30 points** (`news_penalty`): price target cut, analyst cut, shares fall, earnings miss, weakness,
  concern, layoffs, lawsuits or probes not named above, insider selling; 8-K items 1.02, 2.06, 4.01.
- **Positive = +10 points** (`news_bonus`): upgrade, guidance raise, buyback, price target raise, beat, FDA approval or
  contract win. A price jump alone earns nothing. **Neutral = 0.** Worst headline wins; a failed feed is "unchecked" (no
  change, never a block).
- **Market warning:** a banner (owner and guest) and an ntfy alert when an allowed headline in the window reports macro
  bad news (emergency Fed move, circuit breaker, stocks plunge/tumble/rout/sell-off, worst day, bank failure) or the data
  show QQQ down 2.5% or more, SPY down 2% or more, or VIX above 30. Warning only: it never blocks a trade.
- **Shown:** the news tag (bad/negative/neutral/positive), one headline with its source link and the reason for any block,
  on the owner dashboard, the guest view (a headline naming a holding is hidden there) and in ntfy setup alerts.
- **Not backtested:** free historical headlines are not available, so there is no honest test of this rule; it is a
  judgement rule written down in advance. Keyword rules can misread a headline: read it yourself before buying.
- **News proxy** (`news_proxy_filter`, **off**): skip a setup if, in the 5 sessions before the signal, a day opened more
  than 5% below the prior close or closed down on more than 3x its 50-day average volume. Tested on top of the live rules
  (fixed sizing, REPEAT filter on) the full proxy lowered CAGR in both periods (2.76% vs 4.70%, 2.02% vs 4.71%); the
  gap-only variant lowered the first 7 years; none helps in both periods, so it stays off; each setup
  still records whether it had such a drop.

## 5. Size and limits

| Light | Limit (holdings count) | Which setups | Size |
|---|---|---|---|
| GREEN | 5 positions, 70% invested | the live entry rule (D) | full |
| YELLOW | 3 positions, 70% invested | the live entry rule (D) | half |
| RED | no position count: **up to 50% of the fund invested** (EUR 5,000) | **STRONG setups only** (5.1); everything else blocked | half |

- **Fixed sizing base: EUR 10,000** (`account.size_eur` in `portfolio.yml`), live and in the backtest. Profits are not compounded: they stay
  as cash. Losses reduce the cash available (in the backtest a buy never exceeds the cash on hand). All caps below use the EUR 10,000
  base.
- Full size: risk 1% of the account (about EUR 100) between entry and initial stop, capped at EUR 2,000 per position.
  With the 7.5% stop that is about EUR 1,333 full and EUR 667 half.
- **Fractional shares:** IBKR trades fractions of US stocks, so the size in EUR is turned into shares rounded *down* to
  3 decimals (e.g. EUR 667 of a $1,424 stock = 0.505 shares). Shown on the dashboard, in alerts and in the backtest.
- At most 2 positions per sector, counting what you already hold.
- At most 70% of the account invested (EUR 7,000; 50% under RED) and at most 5% at risk across all open swing positions
  (EUR 500; risk = entry minus stop, zero once the stop is at or above entry). A cap may shrink a new position, but never
  below a quarter of its normal size; below that it is blocked.

### 5.1 STRONG opportunity

A setup is **STRONG** when all of these hold on the finished close:

1. The live entry rule (D) fires, i.e. it passes everything it would need under a GREEN light (trend filter, dip, bounce).
2. Its factor score is in the **top 20%** of the whole universe that day.
3. At least one **independent extra confirmation**: the strict rule A also fires, or RSI(2) is below 10 (today or
   yesterday), or RSI(14) was below 40 yesterday. So at least 3 signals agree.
4. **No earnings** within 5 trading days.

"Cycle up" is shown in the agreeing list but does not count: the trend filter already requires the 50-day above the
200-day, so it adds almost nothing. A looser "entry rule + factor top 20%" test was tried on 4 Dec 2026 data and flagged
all 25 candidates, because dip setups that pass the trend filter nearly always rank in the top 20%; it would not single
anything out.

STRONG setups (which always rank first, 4.2) get a highlighted box at the top of the Swing tab (the guest view shows a holdings-free form: ticker, rule,
entry, stop and agreeing signals only), are listed first, and get a high-priority ntfy alert starting with "STRONG".
Under RED they are the **only** setups allowed (half size, within the 50% cap; open-risk, sector and max-position caps
still apply). Non-STRONG setups, dip entries included, show as "BLOCKED: RED light, STRONG setups only". (In the
selectable `funds` mode, dip entries are also allowed, ranked after STRONG.)
An intraday STRONG stays **PENDING close** like any other signal.

## 6. Exits (the baseline exit style, which beat the ATR-trail variants in the test)

- Initial stop **7.5% below entry**.
- Stop moves to **break-even** once a close is 7% above entry.
- At **+15%**, sell half; trail the other half **10% below the highest close** since entry.
- **Time stop:** exit if the position is up less than 5% after 30 trading days (20 days tested worse).
- All exit checks use daily closes, starting with the close of the day you bought (day 1 of the time stop, as in the
  backtest); the alert says to review the exit at the next open.

The adaptive ATR trail (k = 3/2.5/2 by light, 1.5 when stretched, near earnings or VIX > 30, initial stop 2x ATR capped
at -8%, 1/3 + 1/3 scale-outs, close below the 50-day) is fully coded and tested. It lost to these exits in the test, so it
is off. Switch with `swing_rules.exit_style` (`thirds`, `half15`, `trail`) in `portfolio.yml` if a later test favours it.

## 7. Records

- `trades.yml`: closed trades in EUR, the mistakes log, and loss carry-forward. The owner dashboard shows this year's
  realised result and the **tax set-aside: 30% of net realised gains, 34% on the part above EUR 30,000**.
- Each setup on the dashboard shows entry, stop, size in EUR, the bull and bear case, and which rules agree.

## 8. Runs and alerts

- Two runs per US trading day: about 15:30 and about 19:30 Helsinki, plus late catch-up triggers (see README).
- Alerts go to ntfy; quiet hours 23:00-07:00 Helsinki except critical ones. Nothing ever trades.

## 9. Recovery watch table (watch only; `recovery` in `portfolio.yml`)

A separate **watch list**, on its own Recovery tab (owner and guest; the guest table drops held names and hides headlines
that name a holding). **No allocation, no sizing, no orders, no trading alerts, and it never changes the swing rules.**
**Not backtested: no free historical fundamentals.** Code: `recovery.py` (runs after `s2_analyze.py`; a failure never
stops the run).

- **Who:** index members (not portfolio-only names) that pass the universe liquidity rule (close over $10, 20-day average
  dollar volume over $20M) and are **at least 50% below their 52-week closing high**. Only these are listed.
- **The 7 criteria** (each one shown with its numbers; a missing value is "n/a" and **fails** that criterion):
  1. **Down at least 50%** from the 52-week closing high. A one-day drop of 40% or more inside the year is treated as a
     possible unadjusted split: n/a.
  2. **Trending up:** close above the 20-day and 50-day averages, the 50-day higher than 10 sessions ago, at least +15%
     above the 52-week low, and a **higher low** (lowest close of the last 20 sessions above the lowest close of the 20
     sessions before).
  3. **News positive or neutral** over the last 10 trading days, using the 4.3 classifier and sources. Bad, negative or
     unchecked (no feed) fails.
  4. **Healthy P/E:** positive trailing EPS, P/E (price / trailing EPS) under 30 and at most 1.5x the sector median
     (median Yahoo trailing P/E of the universe's sector, profitable names only, refreshed weekly; at least 5 names).
  5. **Not a results collapse:** latest quarter revenue and TTM revenue (or last fiscal year if the TTM history is
     unavailable) not down more than 5% y/y; TTM (or FY) EPS not down more than 25% y/y (from a loss: must not get worse);
     no guidance cut, profit warning, restatement or accounting issue, probe or earnings miss in the news window.
  6. **Cash cushion:** net cash (cash and short-term investments above total debt), or current ratio above 1.5 with
     debt/equity below 1; and positive free cash flow (TTM).
  7. **Growth ahead:** revenue up y/y, and either analyst forward EPS above trailing EPS (Yahoo, free) or revenue up y/y
     in each of the last 4 quarters (SEC history).
- **Order:** stocks passing all 7 first; then up to 10 **near misses** that pass 5 or 6 (with what failed), most criteria
  first, then the deepest fall.
- **Reason for the fall** (a hint, not proof): from the 52-week-high date to the lowest close since, if the median sector
  peer fell at least half as much it says "sector selloff", else if SPY did, "market drop", else if criterion 5 failed
  "weak results", else "unclear: stock-specific".
- **Data (free, no keys):** prices from the run's cache; Yahoo Finance quote summary and statements (P/E inputs, forward
  EPS, cash, debt, current ratio, debt/equity, FCF, quarterly and annual revenue and EPS); SEC EDGAR companyfacts XBRL
  for 8 quarters of revenue and EPS (TTM growth, 4-quarter test) when reachable. Growth values say TTM or FY.
  Fundamentals are cached weekly in `data/recovery_fund.json` and `data/recovery_pe.json`; the table is
  `data/recovery.json`. Thresholds are in `portfolio.yml` under `recovery`.

## 10. India market (watch only; `india` in `portfolio.yml`)

The US rules (1-9) stay exactly as they are. India runs the **same rules** on NSE stocks and has its own view behind
the **US | India switch** at the top of the dashboard (US is the default): Swing, Holdings (owner only), Recovery,
Backtest and Market tabs, prices in ₹. Code: `india.py` (settings, universe), `in_universe.py` (prices),
`in_analyze.py` (signals), `recovery.py --market IN`, `india_view.py` (dashboard), `backtest/india_bt.py` (test).

- **Status: WATCH ONLY** (`india.watch_only: true`), the owner's decision (8 Dec 2026) whatever the backtest says.
  Nifty 500 set: first 7 years 6.77% a year, max drawdown -11.73%, CAGR/DD 0.58; last 3 years 4.75%, -16.23%, 0.29; full
  10 years 5.41%, -12.21%, 0.44. It beats the US live rules (0.41) in the first 7 years but not in the last 3 (0.35), and
  the last-3-year drop is over 15%. The first 250-stock version (no smallcaps) made 0.33 / 0.28. Survivorship bias
  (today's members only) flatters India, the smallcaps most.
  India setups are ranked and sized for reference only: no ntfy alerts, nothing counted against the US book. Going live
  needs the owner's decision and a follow-up change (alerts). Check that your broker offers NSE stocks before acting.
- **Universe:** today's official lists of **Nifty 50 + Nifty Next 50 + Nifty Midcap 150 + Nifty Smallcap 250 = 500
  stocks** (the Nifty 500 set; `india.indices`), from the niftyindices.com constituent CSVs (NSE archive as fallback),
  refreshed weekly into `data/in/`; the copies in `india/` are used if both downloads fail. Yahoo `.NS` prices, free, no
  keys, fetched in batches of 50 with a pause and backoff retries (20s, 60s) if Yahoo rate-limits.
- **Liquidity:** close above ₹50 and 20-day average traded value above ₹25 crore (the US $10 / $20M would drop most
  Indian midcaps).
- **Market light:** the US light with the **Nifty 50 index (^NSEI)** in both roles: RED when it closes below its
  50-day; GREEN when it is above its 50-day and its 20-day is above its 50-day; YELLOW otherwise. India VIX is shown.
- **Entry, REPEAT filter, ranking, STRONG, caps, exits:** exactly 4-6 (trend filter incl. within 35% of the 52-week
  high, rule D dip and bounce, REPEAT filter on, ranking, -7.5% stop, break-even at +7%, half at +15%, trail 10%,
  30-day time stop). Earnings dates from Yahoo.
- **Size:** the fixed **EUR 10,000** converted to INR at the day's ECB reference rate (about ₹10 lakh); **whole shares**
  rounded down (NSE has no fractions), so a very high-priced stock can get 0 shares at half size. The India book
  (`india.holdings`, cost in ₹) is capped on its own; it does not share the US caps.
- **News check (4.3 classifier):** headlines from the free Google News RSS search for the company name, kept only when
  the publisher is Economic Times, Mint, Business Standard, Moneycontrol, BusinessLine, Financial Express, CNBC-TV18,
  NDTV Profit, Business Today, The Hindu, Reuters, Bloomberg, FT, WSJ or CNBC (Yahoo's ticker feed is empty for NSE and
  NSE's announcement API refuses scripts). Window: the last 3 NSE sessions (India time).
- **Recovery tab:** the same 7 criteria (9) with INR liquidity and Yahoo fundamentals only (SEC has no NSE companies).
  Yahoo gives NSE revenue as "Operating Revenue" and no EPS rows, so EPS y/y is net income to shareholders y/y
  (today's share count).
- **Runs:** India-only runs about 10:15, 13:15 and after the 15:30 close (IST) on NSE trading days, and every US run
  and every manual or Refresh-button run refreshes India too (see README for the cron times).
- **Backtest:** `python backtest/bt_data_in.py && python backtest/india_bt.py` (section "India market" in
  results/backtest.md): same simulator, costs and calendar periods as the US test.


## 11. Market screens (display only; `screens.py`, `screens_view.py`)

Three extra tabs for US (S&P 500 + Nasdaq-100, deduplicated) and India (Nifty 500), on the owner and the public guest page, plus a top-5 summary of each near the bottom of the Swing tab. They are market data and watchlists only: never used by the rules, the ranking, the sizing or the alerts, and nothing is ordered. The guest page removes held names and renumbers the ranks. Free data only (Yahoo prices in the run's cache, Yahoo analyst consensus via `analysts.py`).

11.1 **Most traded.** All names, ranked by average daily share volume over the last 20 sessions. Also shown: latest-day volume, average traded value per day (close × volume, 20 sessions; $ or ₹ crore), price and sector.

11.2 **Analyst upside.** Ranked by % upside from the last close to the Yahoo mean analyst price target, best first. Only names with at least 5 analysts. Analyst text as elsewhere (rating, mean, count, target). `analysts.py` fetches the whole screen universe in chunks of 100 with a 2-second pause, 4 at a time, backoff 20 s then 60 s, and reuses good results for 20 hours (about one full pass a day). A failed refresh keeps the last good value for up to 7 days, else '–'.

11.3 **Breakout watch** (watchlist, not a signal). From month-end closes (the current month left out):
- Base: the longest stretch of month-end closes ending last month whose highest close is at most 2× its lowest close (range width ≤ 100%). It must be at least 5 years (60 months).
- Qualifies when today's close is between 15% below and 5% above the base's highest close (range high), and above its 50-day average.
- Score 0-100 = 40 × (1 − % below range high / 15; full 40 at or above the high) + 25 × (1 − range width / 100%) + 15 × min(1, (years in base − 5) / 5) + 20 × min(1, max(0, (50-day avg volume / 1-year avg volume − 1) / 0.5)).
- The top 50 by score are shown per market, with years in range, range low and high, width, % vs range high, base trend (%/year, log fit) and the volume ratio. A range top often acts as resistance; only a monthly close above it on rising volume confirms a breakout.

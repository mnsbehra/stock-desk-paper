# stock-desk

Free US swing-trading desk for one person: two runs per trading day, a phone dashboard, ntfy alerts and why cards.
General guidance only. It never places orders; nothing here trades.

- **The rules:** [RULES.md](RULES.md) (code: `rules.py`, settings: `portfolio.yml` > `swing_rules`).
- **Why these rules:** [results/backtest.md](results/backtest.md), a 10-year walk-forward test (re-run with
  `python backtest/bt_data.py && python backtest/backtest.py && python backtest/report.py`, then the live-rule variants
  `backtest/rank_repeat.py`, `news_proxy.py` and `trend_high.py`, each rewriting only its own section; downloads go to `bt_cache/`, not committed).
- `portfolio.yml`: EUR 10,000 swing account, holdings (swing or `long_term_200dma`), watchlist. Edit when positions change.
  The repo is public, so this file is public.
- `trades.yml`: closed trades, mistakes log, loss carry-forward (owner dashboard shows the 30%/34% tax set-aside).
- `run_all.sh`: `s1_universe.py` prices for S&P 500 + Nasdaq-100 + S&P 400 (Parquet cache), `s2_analyze.py` signals,
  sizing, holdings, alerts.json, `s_edgar.py` SEC filings (best-effort), `s3_dashboard.py` dashboard.
- Dashboard tabs: Swing (setups, sector heat map, top names per sector, holdings with stop/trail/next profit level),
  Long-term (NVDA's 200-day rule, owner only), Backtest, Market. Shows the last run and warns when a run is missed.
- **Analysts column:** `analysts.py` fetches the free Yahoo Finance analyst consensus (rating, mean 1-5, number of analysts, mean target and upside vs the last close) for the tickers on the dashboard only, cached 20 h in `data/analysts.json`; display only, never used by the rules or the ranking. (IBKR ratings need a login with 2FA, so they cannot be pulled unattended.)
- **India (RULES.md 10, watch only):** a US | India switch at the top of the dashboard. `in_universe.py` (Nifty 500 set:
  Nifty 50 + Next 50 + Midcap 150 + Smallcap 250 lists from niftyindices.com, copies in `india/`, Yahoo `.NS` prices in `data/in/`), `in_analyze.py`,
  `recovery.py --market IN`, `india_view.py`. Backtest: `python backtest/bt_data_in.py && python backtest/india_bt.py`.
  India crons (UTC, Mon-Fri; Helsinki winter time = UTC+2): 04:41 and 05:17 (in-open, 06:41 / 07:17), 07:43 and 08:19
  (in-mid, 09:43 / 10:19), 10:23 and 11:07 (in-close, 12:23 / 13:07). India slots run only the India part (`MARKETS=IN`;
  the US part of the page is restored from `data/results_us.json`); US slots, manual runs and the Refresh button run both.
- `functions/_middleware.js`: the guest page is **public** (no login): `/` redirects to `/guest/`, which never shows
  holdings (swing or long-term), share counts, cost basis, P&L or sizes (`s3_dashboard.py` leak check on the whole page).
  Everything else (owner page, its charts, `/api/refresh`) needs HTTP Basic Auth as laxmi (DASHBOARD_PASSWORD); the
  public page has an **Owner login** button (`/login`), the owner page keeps **Log out**.
- **Refresh now** (`functions/api/refresh.js`): on the owner page (3-minute cooldown, run status shown) and on the public
  page (POST only from this site, at most one run per 15 minutes: refused while a stock-desk.yml run is queued/running or
  one started in the last 15 minutes, checked on GitHub). Both only start stock-desk.yml on main with alerts=true.
- `gate.py` + `.github/workflows/stock-desk.yml`: pre-market ~15:30 and intraday ~19:30 Helsinki on NYSE trading days.
  Crons use odd minutes with backups and late catch-ups, because GitHub often starts scheduled runs late; the gate runs
  the slot still due today (New York date) and a cache marker stops duplicates. The 19:30 run marks signals PENDING
  until the real close.
- `tests/`: `python -m pytest -q tests` (also runs in the `tests` workflow on pull requests).

Secrets (never in the repo): `NTFY_TOPIC`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` (GitHub), `DASHBOARD_PASSWORD` (Pages).
Local run: `pip install -r requirements.txt && ./run_all.sh`, then open `dashboard/index.html`.

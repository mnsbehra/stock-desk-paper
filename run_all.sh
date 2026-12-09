#!/bin/bash
# Pipeline: prices -> analysis -> SEC filings -> dashboard. Never sends alerts, never places orders.
# MARKETS=ALL (default: US + India), US (US only) or IN (India only; the US part of the page comes from the last run's
# copies in data/, which is in the Actions cache). India steps never stop the run (RULES.md 10).
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python}
M=${MARKETS:-ALL}
if [ "$M" = "IN" ] && { [ ! -f data/results_us.json ] || [ ! -f data/alerts_us.json ]; }; then
  echo "no cached US results yet: running both markets"; M=ALL
fi
if [ "$M" != "IN" ]; then
  $PY s1_universe.py
  $PY s2_analyze.py
  $PY recovery.py || true   # watch table only; a failure never stops the run
  $PY s_edgar.py || true
  cp results.json data/results_us.json; cp alerts.json data/alerts_us.json
  mkdir -p data/us_dash && cp dashboard/*.png dashboard/heartbeat.json data/us_dash/ 2>/dev/null || true
else
  cp data/results_us.json results.json
  mkdir -p dashboard && cp data/us_dash/* dashboard/ 2>/dev/null || true
  # India-only run: nothing to alert (India is watch only; US alerts were handled by the US run)
  echo '{"items": [], "merged_message": null, "priority": null, "quiet_hours_now": false, "note": "India-only run: no alerts"}' > alerts.json
fi
if [ "$M" != "US" ]; then
  $PY in_universe.py || echo "india prices failed"
  $PY in_analyze.py || echo "india analysis failed"
  $PY recovery.py --market IN || true
fi
$PY screens.py || true   # Most traded / Breakout watch screens (display only, RULES.md 11)
$PY analysts.py || true   # analyst consensus for the dashboard tickers (display only)
$PY s3_dashboard.py

#!/bin/bash
# Paper-trading branch: runs the stock-desk pipeline (US only) for the paper book.
# Started by launchd (paper/com.stockdesk.paper.plist) at 16:20, 19:20, 22:20 Mon-Fri, Helsinki time.
# Never sends alerts, never places orders.
cd "$(dirname "$0")/.." || exit 1
mkdir -p paper/logs
LOG="paper/logs/run_$(date +%Y%m%d_%H%M).log"
if [ ! -x .venv/bin/python ]; then echo "no .venv: create it with python3.13 -m venv .venv" > "$LOG"; exit 1; fi
export MARKETS=US
export PATH="$PWD/.venv/bin:$PATH"
./run_all.sh > "$LOG" 2>&1
echo "exit $?" >> "$LOG"
# keep the last 60 logs
ls -1t paper/logs/run_*.log | tail -n +61 | while read f; do : > "$f"; done

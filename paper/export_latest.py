"""Write a small, guest-safe summary of results.json for the paper book (no holdings, sizes, shares or P&L)."""
import json, os, sys
src, dst = sys.argv[1], sys.argv[2]
r = json.load(open(src))
keep = ["ticker", "sector", "rule", "entry", "stop", "stop_pct", "first_profit", "agree", "earnings", "status", "rank"]
out = {
    "run_at": r.get("run_at"), "data_date": r.get("data_date"), "bar_final": r.get("bar_final"),
    "bar_note": r.get("bar_note"), "light": r.get("light"),
    "strong": (r.get("sizing") or {}).get("strong", []),
    "setups": [{k: s.get(k) for k in keep} for s in r.get("setups", [])],
}
os.makedirs(os.path.dirname(dst), exist_ok=True)
json.dump(out, open(dst, "w"), indent=1)
print(f"{len(out['setups'])} setups, light {(out['light'] or {}).get('today')}, data {out['data_date']}")

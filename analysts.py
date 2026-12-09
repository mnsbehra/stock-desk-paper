"""Analyst consensus for the tickers shown on the dashboard (display only; never used by the rules or the ranking).
Source: Yahoo Finance consensus via yfinance Ticker.info (free, no key): recommendationKey, recommendationMean,
numberOfAnalystOpinions, targetMeanPrice; upside = mean target vs the last close in data/ (or Yahoo's previous close).
The dashboard tickers (US setups, holdings, watchlist, long-term, top names per sector, recovery; India setups, holdings,
recovery) come first, then the screen universes for the Analyst upside tab (S&P 500 + Nasdaq-100, Nifty 500; screens.py),
a few at a time in chunks with a pause and backoff; good results are reused for CACHE_HOURS (about one full pass a day). Writes data/analysts.json.
A failed fetch shows '–' and never stops the run. Run after the analysis steps, before s3_dashboard.py."""
import datetime as dt, json, os, time
from concurrent.futures import ThreadPoolExecutor
ROOT=os.path.dirname(os.path.abspath(__file__)); D=f"{ROOT}/data"; OUT=f"{D}/analysts.json"
CACHE_HOURS=20; WORKERS=4; BACKOFF=(20,60); STALE_DAYS=7; CHUNK=100; PAUSE=2   # polite to Yahoo: ~1,100 tickers take about 2 minutes once a day
SOURCE="Yahoo Finance analyst consensus (recommendation mean: 1 = strong buy … 5 = sell; number of analysts; mean price target vs the last close)"

def ysym(t): return t if str(t).endswith('.NS') else str(t).replace('.','-')   # BRK.B -> BRK-B for Yahoo
def parse(info,close=None):
    """The fields we show from a Yahoo info dict; None when Yahoo has no analyst coverage."""
    info=info or {}; key=info.get('recommendationKey'); mean=info.get('recommendationMean'); n=info.get('numberOfAnalystOpinions')
    tgt=info.get('targetMeanPrice'); px=close or info.get('previousClose') or info.get('regularMarketPrice')
    if (not key or key=='none') and mean is None and tgt is None: return None
    up=round((tgt/px-1)*100,1) if tgt and px else None
    return {'key':None if key in (None,'none') else key,'mean':round(float(mean),2) if mean is not None else None,'n':int(n) if n else None,
            'target':round(float(tgt),2) if tgt else None,'close':round(float(px),2) if px else None,'upside_pct':up,'currency':info.get('currency')}
def cell(A,t,cur=None):
    """'Buy 2.1 · 38 · target $X (+12%)' for ticker t (as stored: US 'AAPL', India 'RELIANCE.NS'); '–' if unknown."""
    a=(A or {}).get(t) if t else None
    if not a: return '–'
    cur=cur or ('INR' if str(t).endswith('.NS') or a.get('currency')=='INR' else 'USD'); sym='₹' if cur=='INR' else '$'
    parts=[]
    if a.get('key') or a.get('mean') is not None:
        parts.append(' '.join(x for x in ((a['key'] or '').replace('_',' ').capitalize(),f"{a['mean']:.1f}" if a.get('mean') is not None else '') if x))
    if a.get('n'): parts.append(str(a['n']))
    if a.get('target'):
        tg=f"{sym}{a['target']:,.0f}" if cur=='INR' or a['target']>=1000 else f"{sym}{a['target']:,.2f}"
        parts.append(f"target {tg}"+(f" ({a['upside_pct']:+.0f}%)" if a.get('upside_pct') is not None else ''))
    return ' · '.join(parts) or '–'

def dashboard_tickers(root=ROOT):
    """Every ticker the dashboard shows, US and India (stored form: US plain, India with '.NS')."""
    def j(p):
        try: return json.load(open(p))
        except Exception: return {}
    out=[]
    R=j(f"{root}/results.json") or j(f"{root}/data/results_us.json")
    out+=[r['ticker'] for r in R.get('setups',[])]+list(R.get('holdings',{}))+list(R.get('watchlist',{}))+list(R.get('long_term',{}))
    out+=[x['ticker'] for lst in (R.get('sector_watch') or {}).values() for x in lst]   # top names per sector
    I=j(f"{root}/data/in/results.json"); out+=[r['ticker'] for r in I.get('setups',[])]+list(I.get('holdings',{}))
    for f in (f"{root}/data/recovery.json",f"{root}/data/in/recovery.json"):
        rc=j(f); out+=[r['ticker'] for k in ('full','near') for r in (rc.get(k) or []) if isinstance(r,dict)]
    return list(dict.fromkeys(t for t in out if t))
def last_close(t):
    import pandas as pd
    for p in (f"{D}/in/{t}.parquet",f"{D}/{ysym(t)}.parquet",f"{D}/{t}.parquet"):
        if os.path.exists(p):
            try: return float(pd.read_parquet(p)['Close'].dropna().iloc[-1])
            except Exception: pass
    return None
def fetch(tickers,cache=None,get_info=None,now=None,log=print,sleep=time.sleep):
    """{ticker: parsed or None}. Reuses cache entries younger than CACHE_HOURS; retries errors (rate limits) with BACKOFF."""
    now=now or dt.datetime.now(dt.timezone.utc); cache=cache or {}
    if get_info is None:
        import yfinance as yf
        get_info=lambda t: yf.Ticker(ysym(t)).info
    fresh=lambda c: c and c.get('at') and (now-dt.datetime.fromisoformat(c['at'])).total_seconds()<CACHE_HOURS*3600
    out={t:cache[t] for t in tickers if fresh(cache.get(t))}; todo=[t for t in tickers if t not in out]
    def one(t):
        try: return t,{'at':now.isoformat(),'data':parse(get_info(t),last_close(t))},None
        except Exception as ex: return t,None,type(ex).__name__
    def run(lst):
        res=[]
        with ThreadPoolExecutor(WORKERS) as ex:
            for i in range(0,len(lst),CHUNK):
                if i: sleep(PAUSE)
                res+=list(ex.map(one,lst[i:i+CHUNK]))
        return res
    for k in range(len(BACKOFF)+1):
        if not todo: break
        res=run(todo)
        out.update({t:v for t,v,_ in res if v}); err=[t for t,v,_ in res if not v]
        if err and k<len(BACKOFF): log(f"analysts: {len(err)} failed ({res[[r[0] for r in res].index(err[0])][2]}), retry after {BACKOFF[k]}s"); sleep(BACKOFF[k])
        todo=err
    keep=lambda c: c and c.get('at') and (now-dt.datetime.fromisoformat(c['at'])).days<STALE_DAYS
    out.update({t:cache[t] for t in todo if keep(cache.get(t))})   # a failed refresh keeps the last good value (up to STALE_DAYS); retried next run
    return out,todo

if __name__=='__main__':
    from common import log
    t0=time.time()
    try:
        T=dashboard_tickers()
        try:
            import screens as SC   # screen universes (Analyst upside tab), after the dashboard tickers
            T=list(dict.fromkeys(T+[u['Symbol'] for u in SC.us_universe()+SC.in_universe()]))
        except Exception as ex: log(f"analysts: screen universe unavailable ({type(ex).__name__})")
        try: old=json.load(open(OUT)).get('cache',{})
        except Exception: old={}
        got,failed=fetch(T,old,log=log)
        A={t:v['data'] for t,v in got.items() if v.get('data')}
        ind=[t for t in T if t.endswith('.NS')]
        json.dump({'source':SOURCE,'fetched_utc':dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),'items':A,'cache':got,'failed':failed},open(OUT,'w'),indent=1)
        log(f"analysts: {len(A)}/{len(T)} with data (India {sum(t in A for t in ind)}/{len(ind)}), {len(failed)} failed, {time.time()-t0:.0f}s")
    except Exception as ex: log(f"analysts skipped: {type(ex).__name__}")
def load(root=ROOT):
    """{ticker: parsed} from data/analysts.json ({} if missing or broken)."""
    try: return json.load(open(f"{root}/data/analysts.json")).get('items') or {}
    except Exception: return {}
NOTE="Analysts: "+SOURCE+"; display only, not used by the rules or the ranking. '–' = no coverage or fetch failed."

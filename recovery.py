"""Recovery watch table (RULES.md 9): index stocks at least 50% below their 52-week high that are turning up, with clean
news, a healthy P/E, no results collapse, a cash cushion and growth ahead. WATCH ONLY: no allocation, no orders, no
trading alerts, and it never touches the swing rules. Not backtested: no free historical fundamentals.
Free data, no keys: prices from the run's Parquet cache; fundamentals from Yahoo Finance (quote summary + statements via
yfinance) and SEC EDGAR companyfacts XBRL (quarterly revenue/EPS history); news from news.py (RULES.md 4.3).
Fundamentals are cached weekly in data/recovery_fund.json (data/ is in the Actions cache). A missing value is 'n/a' and
fails its criterion: nothing is guessed. Run after s2_analyze.py: writes data/recovery.json for s3_dashboard.py."""
import json, os, re, time, datetime as dt, html
import numpy as np
from common import tlink, sector_code, sector_legend
import analysts as AN

CRITERIA=('below_high','trend_up','news','pe','results','cash','growth')
LABEL={'below_high':'≥50% below high','trend_up':'trending up','news':'news ok','pe':'healthy P/E','results':'results ok',
       'cash':'cash cushion','growth':'growth ahead'}
DEFAULTS=dict(min_below_high_pct=50,min_above_low_pct=15,sma50_slope_days=10,higher_low_days=20,news_lookback_tdays=10,
              max_pe=30,max_pe_vs_sector=1.5,max_rev_decline_pct=5,max_eps_decline_pct=25,min_current_ratio=1.5,
              max_debt_to_equity=1.0,near_miss_min=5,near_miss_show=10,fund_cache_days=7)
BAD_RESULT_NEWS=re.compile(r"guidance|profit warning|restatement|accounting|probe|earnings miss",re.I)
NOTE='Not backtested: no free historical fundamentals.'

def cfg(P):
    c=dict(DEFAULTS); c.update((P or {}).get('recovery') or {}); return c
def num(x):
    try: x=float(x)
    except (TypeError,ValueError): return None
    return x if np.isfinite(x) else None
def pct(new,old):
    """% change; None when unknown or the base is not positive (a change from a loss has no meaningful %)."""
    new,old=num(new),num(old)
    return None if new is None or old is None or old<=0 else round((new/old-1)*100,1)

# ------------------------------------------------------------ price criteria (pure)
def price_facts(close,c):
    """close: pd.Series of daily closes (oldest first). 52-week closing high/low, as on the Swing tab."""
    cl=close.dropna(); n=len(cl); x=float(cl.iloc[-1]); w=cl.iloc[-252:]
    hi,lo=float(w.max()),float(w.min()); k=int(c['sma50_slope_days']); h=int(c['higher_low_days'])
    s20=float(cl.iloc[-20:].mean()) if n>=20 else None; s50=cl.rolling(50).mean()
    s50_now=num(s50.iloc[-1]) if n>=50 else None; s50_then=num(s50.iloc[-1-k]) if n>=50+k else None
    low_recent=float(cl.iloc[-h:].min()) if n>=2*h else None; low_before=float(cl.iloc[-2*h:-h].min()) if n>=2*h else None
    return {'close':round(x,2),'hi52':round(hi,2),'lo52':round(lo,2),'below_hi_pct':round((1-x/hi)*100,1),'above_lo_pct':round((x/lo-1)*100,1),
            'sma20':s20,'sma50':s50_now,'sma50_prev':s50_then,'low_recent':low_recent,'low_before':low_before,
            'worst_day_pct':round(float(w.pct_change().min())*100,1) if n>1 else None,
            'hi_date':str(w.idxmax().date()) if hasattr(w.idxmax(),'date') else None}
SPLIT_GUARD_PCT=-40   # a one-day close-to-close drop this big in the window looks like an unadjusted split: n/a, not a fall
def c_below_high(p,c):
    if p.get('worst_day_pct') is not None and p['worst_day_pct']<=SPLIT_GUARD_PCT: return False,f"n/a (one-day move {p['worst_day_pct']:.0f}%: possible split error)"
    ok=p['below_hi_pct']>=c['min_below_high_pct']; return ok,f"{p['below_hi_pct']:.0f}% below the 52-week high"
def c_trend_up(p,c):
    """Close above the 20- and 50-day averages, 50-day higher than k sessions ago, at least +15% off the 52-week low,
    and a higher low (lowest close of the last h sessions above the lowest close of the h sessions before)."""
    need=('sma20','sma50','sma50_prev','low_recent','low_before')
    if any(p.get(k) is None for k in need): return False,'n/a (price history too short)'
    fails=[]
    if not p['close']>p['sma20']: fails.append('below 20-day')
    if not p['close']>p['sma50']: fails.append('below 50-day')
    if not p['sma50']>p['sma50_prev']: fails.append('50-day falling')
    if not p['above_lo_pct']>=c['min_above_low_pct']: fails.append(f"only +{p['above_lo_pct']:.0f}% off the low")
    if not p['low_recent']>p['low_before']: fails.append('no higher low')
    return (not fails),('up: above 20/50-day, 50-day rising, higher low' if not fails else ', '.join(fails))

# ------------------------------------------------------------ news (RULES.md 4.3 classifier, longer window)
def news_facts(items,sources,ticker,names,cutoff,NW):
    """Worst tag over the window, plus every reason seen (for the results check). No feed = unchecked (fails)."""
    if not sources: return {'tag':'unchecked','reason':'news feeds unavailable','reasons':[]}
    s=NW.summarize(items,ticker,names,cutoff); reasons=[]
    for it in items:
        if it.get('published') is None or it['published']<cutoff: continue
        r=NW.classify_8k(it.get('items8k')) if it.get('source')==NW.SEC_PUB else NW.classify_headline(it['title'],ticker,names)
        if r and r[1]: reasons.append(r[1])
    return {**s,'reasons':reasons}
def c_news(n,c):
    t=(n or {}).get('tag','unchecked')
    return t in ('positive','neutral'),(t+(f": {n['reason']}" if n.get('reason') else '')) if n else 'unchecked'

# ------------------------------------------------------------ fundamentals (pure parsing)
REV_TAGS=('RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet','RevenueFromContractWithCustomerIncludingAssessedTax')
EPS_TAGS=('EarningsPerShareDiluted','EarningsPerShareBasic')
def sec_quarters(facts,tags,unit):
    """Calendar-quarter values from SEC companyfacts frames (CY2025Q3 = 3-month value; CY2025 = full year). A missing Q4
    is derived as year - Q1 - Q2 - Q3 (EPS this way is approximate). Uses the tag with the latest data. -> {'2025Q3': v}"""
    best={}
    for tg in tags:
        try: rows=facts['facts']['us-gaap'][tg]['units'][unit]
        except (KeyError,TypeError): continue
        q,y={},{}
        for r in rows:
            fr=r.get('frame') or ''
            m=re.fullmatch(r'CY(\d{4})Q([1-4])',fr)
            if m: q[f"{m[1]}Q{m[2]}"]=float(r['val'])
            elif re.fullmatch(r'CY\d{4}',fr): y[fr[2:]]=float(r['val'])
        for yr,v in y.items():
            ks=[f"{yr}Q{i}" for i in (1,2,3)]
            if f"{yr}Q4" not in q and all(k in q for k in ks): q[f"{yr}Q4"]=v-sum(q[k] for k in ks)
        if q and (not best or max(q)>max(best)): best=q
    return best
def _qkey(k): return int(k[:4])*4+int(k[-1])-1
def last_n_quarters(q,n):
    """The latest n contiguous quarters (oldest first) or None."""
    if not q: return None
    ks=sorted(q,key=_qkey)[-n:]
    if len(ks)<n or _qkey(ks[-1])-_qkey(ks[0])!=n-1: return None
    return [q[k] for k in ks]
def sec_metrics(rev_q,eps_q):
    out={}
    r8=last_n_quarters(rev_q,8); e8=last_n_quarters(eps_q,8)
    if r8:
        out['rev_ttm_yoy']=pct(sum(r8[4:]),sum(r8[:4])); out['rev_q_yoy']=pct(r8[-1],r8[3])
        out['rev_4q_up']=all(r8[i+4]>r8[i] for i in range(4))
    if e8:
        out['eps_ttm']=round(sum(e8[4:]),2); out['eps_ttm_prev']=round(sum(e8[:4]),2)
    return out
def yahoo_metrics(info,q_rev,a_rev,a_eps):
    """info: yfinance .info subset; q_rev: quarterly revenue newest first [(date,val)]; a_rev/a_eps: annual, newest first."""
    i=info or {}; out={}
    for k in ('trailingEps','forwardEps','totalCash','totalDebt','currentRatio','freeCashflow','trailingPE'):
        out[k]=num(i.get(k))
    de=num(i.get('debtToEquity')); out['debt_to_equity']=round(de/100,2) if de is not None else None   # Yahoo gives D/E in %
    if q_rev and len(q_rev)>=5:
        d0,v0=q_rev[0]; d4,v4=q_rev[4]
        if 330<=(dt.date.fromisoformat(d0)-dt.date.fromisoformat(d4)).days<=400: out['rev_q_yoy']=pct(v0,v4)
    if a_rev and len(a_rev)>=2: out['rev_fy_yoy']=pct(a_rev[0][1],a_rev[1][1])
    if a_eps and len(a_eps)>=2: out['eps_fy']=num(a_eps[0][1]); out['eps_fy_prev']=num(a_eps[1][1])
    return out
def merge(price,y,s):
    """One metric set per stock; SEC preferred for growth history, Yahoo for valuation and balance sheet. Each growth
    value says where it came from (TTM = last 4 quarters vs the 4 before; FY = last fiscal year vs the one before)."""
    m={}
    m['eps_ttm']=y.get('trailingEps') if y.get('trailingEps') is not None else s.get('eps_ttm')
    m['pe']=round(price/m['eps_ttm'],1) if m['eps_ttm'] and m['eps_ttm']>0 else None
    m['fwd_eps']=y.get('forwardEps')
    m['rev_q_yoy']=y.get('rev_q_yoy') if y.get('rev_q_yoy') is not None else s.get('rev_q_yoy')
    if s.get('rev_ttm_yoy') is not None: m['rev_yoy'],m['rev_src']=s['rev_ttm_yoy'],'TTM'
    elif y.get('rev_fy_yoy') is not None: m['rev_yoy'],m['rev_src']=y['rev_fy_yoy'],'FY'
    else: m['rev_yoy'],m['rev_src']=None,None
    if s.get('eps_ttm') is not None and s.get('eps_ttm_prev') is not None: m['eps_now'],m['eps_prev'],m['eps_src']=s['eps_ttm'],s['eps_ttm_prev'],'TTM'
    elif y.get('eps_fy') is not None and y.get('eps_fy_prev') is not None: m['eps_now'],m['eps_prev'],m['eps_src']=y['eps_fy'],y['eps_fy_prev'],'FY'
    else: m['eps_now'],m['eps_prev'],m['eps_src']=None,None,None
    m['eps_yoy']=pct(m['eps_now'],m['eps_prev'])
    m['rev_4q_up']=s.get('rev_4q_up')
    cash,debt=y.get('totalCash'),y.get('totalDebt')
    m['net_cash']=cash-debt if cash is not None and debt is not None else None
    m['current_ratio']=y.get('currentRatio'); m['debt_to_equity']=y.get('debt_to_equity'); m['fcf']=y.get('freeCashflow')
    return m

# ------------------------------------------------------------ fundamental criteria (pure)
def c_pe(m,sector_median,c):
    pe=m.get('pe')
    if m.get('eps_ttm') is None: return False,'n/a (no trailing EPS)'
    if m['eps_ttm']<=0: return False,f"loss-making (EPS {m['eps_ttm']:g})"
    if sector_median is None: return False,f"P/E {pe:g}, sector median n/a"
    ok=pe<c['max_pe'] and pe<=c['max_pe_vs_sector']*sector_median
    return ok,f"P/E {pe:g} vs sector {sector_median:g}"+('' if ok else (f" (over {c['max_pe']:g})" if pe>=c['max_pe'] else f" (over {c['max_pe_vs_sector']:g}x sector)"))
def c_results(m,n,c):
    """Not a results collapse: quarterly and TTM/FY revenue not down more than 5% y/y, EPS not down more than 25% y/y
    (from a loss: must not be worse), and no guidance cut, restatement, probe or earnings miss in the news window."""
    fails=[]
    if m.get('rev_q_yoy') is None: fails.append('quarterly revenue n/a')
    elif m['rev_q_yoy']<-c['max_rev_decline_pct']: fails.append(f"quarterly revenue {m['rev_q_yoy']:+.0f}%")
    if m.get('rev_yoy') is None: fails.append('revenue y/y n/a')
    elif m['rev_yoy']<-c['max_rev_decline_pct']: fails.append(f"{m['rev_src']} revenue {m['rev_yoy']:+.0f}%")
    if m.get('eps_now') is None or m.get('eps_prev') is None: fails.append('EPS y/y n/a')
    elif m['eps_prev']>0 and m['eps_yoy']<-c['max_eps_decline_pct']: fails.append(f"{m['eps_src']} EPS {m['eps_yoy']:+.0f}%")
    elif m['eps_prev']<=0 and m['eps_now']<m['eps_prev']: fails.append(f"{m['eps_src']} loss widened")
    bad=[r for r in (n or {}).get('reasons',[]) if BAD_RESULT_NEWS.search(r)]
    if bad: fails.append('news: '+bad[0])
    return (not fails),('revenue and EPS holding up' if not fails else ', '.join(fails))
def c_cash(m,c):
    if m.get('fcf') is None: return False,'FCF n/a'
    netc=m.get('net_cash'); cr=m.get('current_ratio'); de=m.get('debt_to_equity')
    cushion=(netc is not None and netc>0) or (cr is not None and de is not None and cr>c['min_current_ratio'] and de<c['max_debt_to_equity'])
    why=('net cash' if netc is not None and netc>0 else (f"current ratio {cr:g}, D/E {de:g}" if cr is not None and de is not None else ('net debt' if netc is not None else 'cash/debt n/a')))
    ok=cushion and m['fcf']>0
    return ok,why+(', FCF positive' if m['fcf']>0 else ', FCF negative')
def c_growth(m,c):
    if m.get('rev_yoy') is None: return False,'revenue y/y n/a'
    fe,te=m.get('fwd_eps'),m.get('eps_ttm')
    fwd=fe is not None and te is not None and te>0 and fe>te
    ok=m['rev_yoy']>0 and (fwd or m.get('rev_4q_up') is True)
    parts=[f"{m['rev_src']} revenue {m['rev_yoy']:+.0f}%"]
    parts.append(f"forward EPS {fe:.2f} vs {te:.2f}" if fe is not None and te is not None else 'forward EPS n/a')
    if m.get('rev_4q_up') is not None: parts.append('4 quarters up y/y' if m['rev_4q_up'] else 'not 4 quarters up')
    return ok,', '.join(parts)

def fall_reason(stock_fall,sector_fall,market_fall,results_ok):
    """Most likely reason for the drop since the 52-week high: compare the stock's fall to its lowest close since the high with
    the median sector peer's and SPY's falls over the same window (positive %). Half or more of the stock's fall = that cause."""
    if stock_fall is None: return 'unclear'
    if sector_fall is not None and sector_fall>=0.5*stock_fall: return f"sector selloff (sector median -{sector_fall:.0f}%)"
    if market_fall is not None and market_fall>=0.5*stock_fall: return f"market drop (SPY -{market_fall:.0f}%)"
    if results_ok is False: return 'weak results (see results column)'
    return 'unclear: stock-specific'

def evaluate(t,p,m,n,sector_median,c):
    checks={'below_high':c_below_high(p,c),'trend_up':c_trend_up(p,c),'news':c_news(n,c),'pe':c_pe(m,sector_median,c),
            'results':c_results(m,n,c),'cash':c_cash(m,c),'growth':c_growth(m,c)}
    passed=[k for k in CRITERIA if checks[k][0]]
    return {'ticker':t,'checks':{k:{'ok':bool(v[0]),'why':v[1]} for k,v in checks.items()},'passed':len(passed),
            'failed':[LABEL[k] for k in CRITERIA if not checks[k][0]]}
def split(rows,c):
    """All 7 first; near misses (5-6 of 7, at least 50% below the high) best first; a stock must be 50% down to be listed."""
    rows=[r for r in rows if r['checks']['below_high']['ok']]
    key=lambda r:(-r['passed'],-(r.get('below_hi_pct') or 0))
    full=sorted([r for r in rows if r['passed']==7],key=key)
    near=sorted([r for r in rows if c['near_miss_min']<=r['passed']<7],key=key)[:int(c['near_miss_show'])]
    return full,near

# ------------------------------------------------------------ rendering (owner and guest; guest drops held names)
COLS=[('ticker','ticker'),('name','name'),('sector','sector'),('analysts','analysts'),('news_txt','news'),('close','price'),('hi52','52w high'),('lo52','52w low'),('below_hi_pct','% below high'),
      ('above_lo_pct','% off low'),('trend','trend'),('pe_txt','P/E (sector median)'),('rev_txt','revenue y/y'),('eps_txt','EPS y/y'),('cash_txt','net cash (debt)'),
      ('fcf_txt','FCF TTM'),('reason','reason for the fall'),('score','criteria'),('failed_txt','failed')]
def money(v,cur='USD'):
    if v is None: return 'n/a'
    a=abs(v); s='-' if v<0 else ''
    if cur=='INR': return f"{s}₹{a/1e7:,.0f} Cr"   # crore = 10 million rupees
    return f"{s}${a/1e9:.1f}B" if a>=1e9 else f"{s}${a/1e6:.0f}M"
def cells(r,cur='USD'):
    m=r['m']; f=lambda v,suf='%': 'n/a' if v is None else f"{v:+.1f}{suf}"
    rv=f(m.get('rev_yoy'))+(f" {m['rev_src']}" if m.get('rev_src') else '')+(f" (Q {f(m.get('rev_q_yoy'))})" if m.get('rev_q_yoy') is not None else '')
    ep=('n/a' if m.get('eps_now') is None else (f(m.get('eps_yoy')) if m.get('eps_yoy') is not None else f"{m['eps_prev']:g} → {m['eps_now']:g}")+f" {m['eps_src']}")
    return {'trend':'up' if r['checks']['trend_up']['ok'] else r['checks']['trend_up']['why'],
            'pe_txt':('n/a' if m.get('pe') is None else f"{m['pe']:g}")+f" ({'n/a' if r.get('sector_pe') is None else format(r['sector_pe'],'g')})",
            'rev_txt':rv,'eps_txt':ep,'cash_txt':money(m.get('net_cash'),cur),'fcf_txt':money(m.get('fcf'),cur),
            'news_txt':r['news'].get('tag','unchecked')+(f": {r['news']['reason']}" if r['news'].get('reason') else ''),
            'score':f"{r['passed']}/7",'failed_txt':'; '.join(f"{LABEL[k]}: {v['why']}" for k,v in r['checks'].items() if not v['ok']) or '–'}
def render(rec,guest,held,safe_text=lambda s:s,an=None):
    """HTML for the Recovery tab. guest: held tickers removed and headlines naming a holding hidden (leak guard)."""
    e=html.escape
    if not rec: return "<h2>Recovery watch</h2><p class=note>No recovery data this run.</p>"
    def tbl(rows):
        rows=[r for r in rows if not (guest and r['ticker'] in held)]
        if not rows: return "<p class=note>None today.</p>"
        h="".join(f"<th{' class=stk' if k=='ticker' else ''}>{e(n)}</th>" for k,n in COLS); b=""
        for r in rows:
            r={**r,**cells(r,rec.get('currency','USD')),'analysts':AN.cell(an,r['ticker'],rec.get('currency','USD'))}
            b+="<tr>"+"".join(f"<td title='{e(str(r[k]))}'>{e(sector_code(r[k]))}</td>" if k=='sector' and r.get(k) else f"<td{' class=stk' if k=='ticker' else ''}>{tlink(r[k]) if k=='ticker' else e('n/a' if r.get(k) is None else (f'{r[k]:,.2f}' if isinstance(r[k],float) else str(r[k])))}</td>" for k,_ in COLS)+"</tr>"
        li=""
        for r in rows:
            hd=r['news'].get('headline'); url=r['news'].get('url')
            if not hd: continue
            if guest and not safe_text(hd): hd,url='(headline hidden on the guest page)',None
            a=f"<a href='{e(url)}'>{e(hd)}</a>" if url else e(hd)
            li+=f"<li><b>{tlink(r['ticker'])}</b> {e(r['news'].get('tag',''))}: {a} <span class=src>{e(r['news'].get('source') or '')} · {e(r['news'].get('published') or '')}</span></li>"
        return f"<div class=tw><table><tr>{h}</tr>{b}</table></div><div class=note>Sectors: {e(sector_legend(r.get('sector') for r in rows))}</div>"+(f"<ul>{li}</ul>" if li else '')
    c=rec['config']
    rules=(f"Index stocks at least {c['min_below_high_pct']:g}% below their 52-week closing high that pass: trending up (close above the 20- and 50-day, "
           f"50-day higher than {c['sma50_slope_days']} sessions ago, at least +{c['min_above_low_pct']:g}% off the 52-week low, higher low over {c['higher_low_days']} sessions); "
           f"news over the last {c['news_lookback_tdays']} trading days positive or neutral; P/E under {c['max_pe']:g} and at most {c['max_pe_vs_sector']:g}x the sector median (positive EPS); "
           f"revenue not down more than {c['max_rev_decline_pct']:g}% and EPS not down more than {c['max_eps_decline_pct']:g}% y/y, no guidance cut, restatement or probe in the news; "
           f"net cash, or current ratio over {c['min_current_ratio']:g} with debt/equity under {c['max_debt_to_equity']:g}, and positive free cash flow; "
           f"revenue growing y/y with higher forward EPS (analyst estimate) or revenue up y/y in each of the last 4 quarters. Missing data = n/a = fail.")
    return (f"<h2>Recovery watch</h2><div class=pend><b>Watch list only.</b> No sizing, no orders, no trading alerts; it does not change the swing rules. {e(NOTE)}</div>"
            f"<div class=note>{e(rules)} Data {e(rec.get('data_date',''))}; fundamentals: {e(rec.get('sources',''))}. Checked {rec.get('checked',0)} stocks at least {c['min_below_high_pct']:g}% down. {e(AN.NOTE)}</div>"
            f"<h2>Pass all 7</h2>{tbl(rec['full'])}<h2>Near misses ({c['near_miss_min']}-6 of 7)</h2>{tbl(rec['near'])}")

# ------------------------------------------------------------ fetching (best-effort, cached weekly)
def ysym(t): return t if str(t).endswith('.NS') else str(t).replace('.','-')   # BRK.B -> BRK-B; NSE tickers keep '.NS'
def fetch_yahoo(t):
    import yfinance as yf
    tk=yf.Ticker(ysym(t)); out={'info':None,'q_rev':None,'a_rev':None,'a_eps':None}
    try:
        i=tk.info or {}
        out['info']={k:i.get(k) for k in ('trailingEps','forwardEps','totalCash','totalDebt','currentRatio','debtToEquity','freeCashflow','trailingPE','shortName')}
    except Exception: pass
    def rows(df,name):
        if df is None or getattr(df,'empty',True) or name not in df.index: return None
        s=df.loc[name].dropna(); return [(str(d.date()),float(v)) for d,v in s.sort_index(ascending=False).items()]
    nse=str(t).endswith('.NS')   # India (RULES.md 10): Yahoo names NSE revenue 'Operating Revenue' and has no EPS rows
    try:
        q=tk.quarterly_income_stmt; out['q_rev']=rows(q,'Total Revenue') or (rows(q,'Operating Revenue') if nse else None)
    except Exception: pass
    try:
        a=tk.income_stmt; out['a_rev']=rows(a,'Total Revenue') or (rows(a,'Operating Revenue') if nse else None); out['a_eps']=rows(a,'Diluted EPS')
        if nse and not out['a_eps']:   # EPS = net income to shareholders / today's share count, so EPS y/y = net income y/y
            ni=rows(a,'Net Income Common Stockholders'); sh=num((tk.info or {}).get('sharesOutstanding'))
            if ni and sh: out['a_eps']=[(d,v/sh) for d,v in ni]; out['eps_from_net_income']=True
    except Exception: pass
    return out
def fetch_sec(cik,get):
    from news import UA_SEC
    r=get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",headers=UA_SEC,timeout=30)
    if r.status_code!=200: raise RuntimeError(f"SEC {r.status_code}")
    f=r.json(); return {'rev':sec_quarters(f,REV_TAGS,'USD'),'eps':sec_quarters(f,EPS_TAGS,'USD/shares')}
def load_fund(tickers,cache_file,cik,days,get=None,today=None):
    """{ticker: {'yahoo':..., 'sec':..., 'fetched':date}} refreshed when older than `days` (or when a source failed last time)."""
    import requests
    from concurrent.futures import ThreadPoolExecutor
    get=get or requests.get; today=today or dt.date.today()
    try: c=json.load(open(cache_file))
    except Exception: c={}
    stale=lambda t:(t not in c or (today-dt.date.fromisoformat(c[t]['fetched'])).days>=days or not (c[t].get('yahoo') or {}).get('info')
                    or (cik.get(t.replace('-','.')) and c[t].get('sec') is None and c[t]['fetched']!=str(today)))
    need=[t for t in tickers if stale(t)]
    with ThreadPoolExecutor(6) as ex: ys=dict(zip(need,ex.map(fetch_yahoo,need)))
    for t in need:
        s=None; k=cik.get(t.replace('-','.')) or cik.get(t)
        if k:
            try: s=fetch_sec(k,get); time.sleep(0.15)   # SEC fair access: well under 10 requests/s
            except Exception: s=None
        c[t]={'fetched':str(today),'yahoo':ys[t],'sec':s}
    json.dump(c,open(cache_file,'w')); return {t:c[t] for t in tickers if t in c},len(need)
def load_sector_pe(tickers,cache_file,days,today=None):
    """Trailing P/E (Yahoo; only when EPS > 0) for the whole universe, refreshed weekly, for the sector medians."""
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor
    today=today or dt.date.today()
    try: c=json.load(open(cache_file))
    except Exception: c={}
    if c.get('fetched') and (today-dt.date.fromisoformat(c['fetched'])).days<days and len(c.get('pe',{}))>=0.8*len(tickers): return c['pe']
    def one(t):
        try: return t,num((yf.Ticker(ysym(t)).info or {}).get('trailingPE'))
        except Exception: return t,None
    with ThreadPoolExecutor(8) as ex: pe=dict(ex.map(one,tickers))
    got=sum(v is not None for v in pe.values())
    if got>=0.5*len(tickers): json.dump({'fetched':str(today),'pe':pe},open(cache_file,'w'))
    return pe
def sector_medians(pe,sector):
    by={}
    for t,v in pe.items():
        if v is not None and v>0 and sector.get(t): by.setdefault(sector[t],[]).append(v)
    return {s:round(float(np.median(v)),1) for s,v in by.items() if len(v)>=5}

def main(market='US'):
    """market 'US' (default, unchanged) or 'IN' (RULES.md 10: data/in/, Nifty universe, INR liquidity, Nifty 50 as the
    market, Indian publishers for news, Yahoo fundamentals only: SEC EDGAR has no NSE companies)."""
    import pandas as pd, yaml, glob
    import pandas_market_calendars as mcal
    import news as NW
    from common import log, ROOT, name
    t0=time.time(); P=yaml.safe_load(open(f"{ROOT}/portfolio.yml")); c=cfg(P)
    if c.get('enabled') is False: log('recovery: off'); return
    IND=market=='IN'
    if IND:
        import india as IN
        ic=IN.cfg(P); D=f"{ROOT}/data/in"; bench=IN.BENCH; calname=IN.CAL; tz=IN.TZ; minp,minv=float(ic['min_price_inr']),float(ic['min_traded_value_inr'])
        _nm=json.load(open(f"{D}/names.json")) if os.path.exists(f"{D}/names.json") else {}
        name=lambda t:_nm.get(t)
    else: D=f"{ROOT}/data"; bench='SPY'; calname='NYSE'; tz='America/New_York'; minp,minv=10,20e6
    uni=pd.read_csv(f"{D}/universe.csv"); uni=uni[uni.Index.astype(str).ne('Portfolio')].drop_duplicates('Symbol')
    sector=dict(zip(uni.Symbol,uni.Sector.fillna('n/a')))
    px={}
    for s in uni.Symbol:
        f=f"{D}/{s.replace('^','_')}.parquet"
        if os.path.exists(f):
            d=pd.read_parquet(f); d.index=pd.to_datetime(d.index).tz_localize(None).normalize(); px[s]=d[~d.index.duplicated(keep='last')]
    spy=pd.read_parquet(f"{D}/{bench.replace('^','_')}.parquet").Close; spy.index=pd.to_datetime(spy.index).tz_localize(None).normalize()
    data_date=spy.dropna().index[-1]
    liquid=lambda d:len(d)>=60 and d.Close.iloc[-1]>minp and (d.Close*d.Volume).iloc[-20:].mean()>minv   # the universe's liquidity rule (RULES.md 2; India: RULES.md 10)
    facts={s:price_facts(d.Close,c) for s,d in px.items() if liquid(d)}
    cand=[s for s,p in facts.items() if c_below_high(p,c)[0]]
    log(f"recovery: {len(cand)} of {len(facts)} liquid index stocks at least {c['min_below_high_pct']}% below the 52-week high")
    try: cik={} if IND else NW.cik_map(ROOT)
    except Exception as ex: cik={}; log(f"recovery: SEC ticker map unavailable ({type(ex).__name__})")
    fund,nf=load_fund(cand,f"{D}/recovery_fund.json",cik,c['fund_cache_days'])
    pe_all=load_sector_pe(list(facts),f"{D}/recovery_pe.json",c['fund_cache_days']); med=sector_medians(pe_all,sector)
    sess=mcal.get_calendar(calname).valid_days(start_date=data_date-pd.Timedelta(days=30),end_date=data_date)
    cut=pd.Timestamp(sess[-int(c['news_lookback_tdays'])].date()).tz_localize(tz).tz_convert('UTC').to_pydatetime()
    fetch=(lambda t:NW.fetch_ticker_in(t,name(t) or IN.nse(t),days=16)) if IND else None
    got=NW.cached_fetch(cand,f"{D}/news_cache.json",str(pd.Timestamp.now().date()),cik,workers=3 if IND else 6,fetch=fetch) if cand else {}
    def window_fall(s,hd):   # % fall from the close on the stock's 52-week-high date to the lowest close since
        if not hd: return None
        w=s.loc[hd:].dropna(); return None if len(w)<2 else round((1-float(w.min())/float(w.iloc[0]))*100,1)
    rows=[]; src={'yahoo':0,'sec':0}
    for s in cand:
        p=facts[s]; f=fund.get(s) or {}; y=f.get('yahoo') or {}; sc=f.get('sec') or {}
        src['yahoo']+=bool(y.get('info')); src['sec']+=bool(sc.get('rev') or sc.get('eps'))
        m=merge(p['close'],yahoo_metrics(y.get('info'),y.get('q_rev'),y.get('a_rev'),y.get('a_eps')),sec_metrics(sc.get('rev'),sc.get('eps')))
        it,ok=got.get(s,([],[]))
        n=news_facts(it,ok,IN.nse(s) if IND else s,NW.aliases(IN.nse(s) if IND else s,name(s)),cut,NW)
        r=evaluate(s,p,m,n,med.get(sector.get(s)),c)
        peers=[x for x in facts if sector.get(x)==sector.get(s) and x!=s]
        sf=[v for v in (window_fall(px[x].Close,p['hi_date']) for x in peers) if v is not None]
        r.update(p,name=name(s) or (y.get('info') or {}).get('shortName'),sector=sector.get(s),sector_pe=med.get(sector.get(s)),m=m,
                 news={k:n.get(k) for k in ('tag','reason','headline','url','source','published')},
                 reason=fall_reason(window_fall(px[s].Close,p['hi_date']),float(np.median(sf)) if sf else None,
                                    window_fall(spy,p['hi_date']),r['checks']['results']['ok']))
        rows.append(r)
    full,near=split(rows,c)
    rec={'market':market,'currency':'INR' if IND else 'USD','data_date':str(data_date.date()),'config':c,'checked':len(cand),'full':full,'near':near,'note':NOTE,
         'sources':f"Yahoo Finance quote summary for {src['yahoo']}/{len(cand)}, "+("no SEC data for NSE stocks" if IND else f"SEC EDGAR companyfacts for {src['sec']}/{len(cand)}")+f"; sector P/E medians from {sum(v is not None for v in pe_all.values())} Yahoo P/Es",
         'pass_counts':{k:sum(r['checks'][k]['ok'] for r in rows) for k in CRITERIA}}
    json.dump(rec,open(f"{D}/recovery.json","w"),indent=1,default=str)
    log(f"{'india ' if IND else ''}recovery table: {len(full)} pass all 7, {len(near)} near misses; {rec['sources']}; fetched {nf} fundamentals; per criterion {rec['pass_counts']}; {time.time()-t0:.0f}s")

if __name__=='__main__':
    import sys
    main(sys.argv[sys.argv.index('--market')+1] if '--market' in sys.argv else 'US')

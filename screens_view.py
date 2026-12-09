"""Most traded / Analyst upside / Breakout watch tabs (RULES.md 11), one set for US and one for India.
Pure rendering: s3_dashboard.py passes the data (data/screens.json, data/analysts.json) and its table() helper.
Guest page: held names are removed and the ranks renumbered (no gaps that would hint at a holding). Display only, no orders."""
import html
import analysts as AN
import screens as SC
e=html.escape
def big(v,cur=None):
    """12,345,678 -> '12.3M'; INR traded value in crore ('₹1,234 cr'); USD value '$1.2B'."""
    if v is None: return None
    if cur=='INR': return f"₹{v/1e7:,.0f} cr"
    p='$' if cur=='USD' else ''
    for d,s in ((1e9,'B'),(1e6,'M'),(1e3,'K')):
        if abs(v)>=d: return f"{p}{v/d:,.1f}{s}"
    return f"{p}{v:,.0f}"
def _rank(rows,hide):
    return [dict(r,rank=i+1) for i,r in enumerate(x for x in rows if x['ticker'] not in hide)]
def rows(S,A,market,guest,held):
    """Ranked rows per screen for the viewer (guest: held names removed, ranks renumbered): {'mt':..., 'au':..., 'bo':...}."""
    hide=set(held) if guest else set(); cur='INR' if market=='IN' else 'USD'
    up=SC.upside_rows([{'Symbol':r['ticker'],'Name':r.get('name'),'Sector':r.get('sector')} for r in S['traded']],A)
    return {'mt':[dict(r,avg_vol_s=big(r['avg_vol']),last_vol_s=big(r['last_vol']),value_s=big(r['avg_value'],cur)) for r in _rank(S['traded'],hide)],
            'au':[dict(r,analysts=AN.cell(A,r['ticker'],cur)) for r in _rank(up,hide)],
            'bo':[dict(r,vs_hi=-r['below_hi_pct']) for r in _rank(S['breakout'],hide)]}
NAMES={'mt':'Most traded','au':'Analyst upside','bo':'Breakout watch'}
def _go(market,key):
    """Button that opens the full tab: picks the market (US | India switch) and the tab, then scrolls to it."""
    m,t=('m_in',f"ti_{key}") if market=='IN' else ('m_us',f"t_{key}")
    return (f"<button class=lo style='float:none;margin:2px 0 8px;padding:3px 10px;font-size:12px;cursor:pointer' "
            f"onclick=\"document.getElementById('{m}').checked=true;var x=document.getElementById('{t}');x.checked=true;x.dispatchEvent(new Event('change'));window.scrollTo(0,0)\">Open full {NAMES[key]} tab</button>")
def summary(SS,A,guest,held_by_mkt,table,disp_by_mkt):
    """Top 5 of each screen for US and India, shown near the bottom of the main (Swing) tab."""
    out="<h2>Market screens: top 5</h2><div class=note>From the Most traded, Analyst upside and Breakout watch tabs (display only, not signals; Breakout watch is a watchlist). The button opens the full tab.</div>"
    for mk,title in (('US','US · S&P 500 + Nasdaq-100'),('IN','India · Nifty 500')):
        S=(SS or {}).get(mk); px='₹' if mk=='IN' else '$'
        out+=f"<h3>{e(title)}</h3>"
        if not S: out+="<p class=note>No screen data yet.</p>"; continue
        R=rows(S,A,mk,guest,held_by_mkt.get(mk,()))
        d=disp_by_mkt.get(mk) or (lambda t:t); show=lambda lst:[dict(r,ticker=d(r['ticker'])) for r in lst[:5]]
        cfg={'mt':(['rank','ticker','sector','avg_vol_s','value_s','close'],['#','ticker','sector',f'avg volume ({SC.VOL_DAYS}d)','avg traded value/day','price '+px]),
             'au':(['rank','ticker','sector','upside_pct','analysts'],['#','ticker','sector','upside %','analysts']),
             'bo':(['rank','ticker','sector','score','years','vs_hi','range_hi'],['#','ticker','sector','score','years in range','% vs range high',f'range high {px}'])}
        for k in ('mt','au','bo'):
            out+=f"<h4 style='margin:8px 0 2px'>{NAMES[k]}</h4>"+table(show(R[k]),*cfg[k],market=mk)+_go(mk,k)
    return out
def tabs(S,A,market,guest,held,table,disp=lambda t:t,id_prefix=''):
    """[(key, label, html)] for one market. S: screens.json[market] (None = not built yet); held: stored tickers to hide on the guest page."""
    if not S: return [(id_prefix+k,n,"<p class=note>No screen data yet. The next run fills this tab.</p>") for k,n in (('mt','Most traded'),('au','Analyst upside'),('bo','Breakout watch'))]
    cur='INR' if market=='IN' else 'USD'; px='₹' if cur=='INR' else '$'
    uni=('S&P 500 + Nasdaq-100' if market=='US' else 'Nifty 500')+f" ({S['n']} names)"
    nm=[] if market=='US' else ['name']; nh=[] if market=='US' else ['company']
    show=lambda r:dict(r,ticker=disp(r['ticker']))
    # 1. Most traded
    RW=rows(S,A,market,guest,held)
    tr=[show(r) for r in RW['mt']]
    mt=(f"<h2>Most traded: {e(uni)}</h2><div class=note>Ranked by average daily share volume over the last {SC.VOL_DAYS} sessions (Yahoo prices in the run's cache). "
        f"Traded value = average of close × volume over the same days. All {len(tr)} names; scroll inside the table. Market data only, not a signal.</div>"
        +table(tr,['rank','ticker']+nm+['sector','avg_vol_s','last_vol_s','value_s','close'],['#','ticker']+nh+['sector',f'avg volume ({SC.VOL_DAYS}d)','latest volume',f'avg traded value/day',f'price {px}'],market=market))
    # 2. Analyst upside
    cov=sum(1 for r in S['traded'] if (A or {}).get(r['ticker']) and A[r['ticker']].get('target'))
    ur=[show(r) for r in RW['au']]
    au=(f"<h2>Analyst upside: {e(uni)}</h2><div class=note>Ranked by % upside from the last close to the Yahoo mean analyst price target, best first. "
        f"Only names with at least {SC.MIN_ANALYSTS} analysts (so one-analyst outliers do not top the list): {len(ur)} names; {cov} of {S['n']} have a Yahoo target today. "
        f"Targets are opinions, often stale after big moves. {e(AN.NOTE)}</div>"
        +table(ur,['rank','ticker']+nm+['sector','upside_pct','analysts','close'],['#','ticker']+nh+['sector','upside to mean target %','analysts','price '+px],market=market))
    # 3. Breakout watch
    br=[show(r) for r in RW['bo']]
    bo=(f"<h2>Breakout watch: {e(uni)}</h2><div class=pend><b>Watchlist, not a signal.</b> Stocks that have moved sideways in a long flat range for more than 5 years and now trade near the top of it. "
        "A range top often acts as resistance; a breakout is only confirmed by a monthly close above it, ideally on rising volume. Not part of the swing rules, no alerts.</div>"
        f"<div class=note>Base: the longest stretch of month-end closes (ending last month, at least {SC.BASE_MIN_MONTHS//12} years) whose high is at most {1+SC.BASE_MAX_WIDTH:g}× its low. "
        f"Qualifies when the close is between {SC.NEAR_BELOW:g}% below and {SC.NEAR_ABOVE:g}% above the range high and above its 50-day average. "
        "Score (0-100) = closeness to the range high (40) + narrow range (25) + base length, full at 10 years (15) + volume pickup, 50-day vs 1-year average volume (20). "
        f"{S.get('breakout_qualified',len(br))} qualify today; the top {SC.TOP_N} are shown (RULES.md 11.3).</div>"
        +table(br,['rank','ticker']+nm+['sector','score','years','range_lo','range_hi','width_pct','vs_hi','close','drift_pct_yr','vol_ratio'],
               ['#','ticker']+nh+['sector','score','years in range',f'range low {px}',f'range high {px}','range width %','% vs range high','price '+px,'base trend %/yr','volume 50d/1y'],market=market))
    return [(id_prefix+'mt','Most traded',mt),(id_prefix+'au','Analyst upside',au),(id_prefix+'bo','Breakout watch',bo)]

"""The guest page shows no owner holding anywhere (swing or long-term); the leak guard catches any trace."""
import guest_view as GV
LT={'NVDA':{'ticker':'NVDA','rule':'long_term_200dma','shares':80,'cost_usd':115.9,'close':138.81,'sma200':201.22,'vs_200d_pct':-31.0,
    'value_usd':11105,'value_eur':10281,'pnl_pct':19.8,'pnl_usd':1833,'earnings':'2027-02-24','pending':False,'status':'long-term hold: ...'}}
HOLD={'ARM':{},'ANT':{}}
NAMES={'NVDA':'NVIDIA','ARM':'Arm Holdings','ANT':'Antero'}
name=NAMES.get
def table(rows,cols,hdr=None): return "<table><tr>"+"".join(f"<th>{h}</th>" for h in hdr)+"</tr>"+"".join("<tr>"+"".join(f"<td>{r.get(c)}</td>" for c in cols)+"</tr>" for r in rows)+"</table>"
def page(body): return "<html><a href=/logout>Log out</a><label>Swing</label>"+body+"<p>Swing setups for MSFT</p></html>"

def test_clean_guest_page_passes():
    assert GV.leak_check(page('<td><a class=tk href="https://www.google.com/search?q=MSFT+stock+price">MSFT</a></td>'),HOLD,LT,name)==[]

def test_no_holding_ticker_or_name_anywhere_on_the_guest_page():
    for inj,hit in (('<td>NVDA</td>','NVDA'),('<a href="https://www.google.com/search?q=NVDA+stock+price">x</a>','NVDA'),
                    ('<p>NVIDIA beats</p>','NVIDIA'),('<td>ARM</td>','ARM'),('<p>Antero</p>','Antero')):
        assert hit in GV.leak_check(page(inj),HOLD,LT,name), inj
    for w in ('<h2>Long-term rule watch</h2>','<img src=rule200.png>','<h2>Your swing holdings</h2>'):
        assert GV.leak_check(page(w),HOLD,LT,name), w


SETUPS=[{'flag':'STRONG','ticker':'LLY','rule':'D','entry':1424.0,'stop':1317.2,'agree':['B','factor top 20%','RSI(2) oversold'],'eur':1000,'shares':0.816,'status':'OK','risk_eur':75},
        {'flag':None,'ticker':'MSFT','rule':'D','entry':400.0,'stop':370.0,'agree':['C'],'eur':900,'shares':2.0,'status':'OK','risk_eur':60}]
def test_strong_banner_owner_and_guest():
    o=GV.strong_banner(SETUPS,'RED',False); g=GV.strong_banner(SETUPS,'RED',True)
    assert 'STRONG' in o and 'LLY' in o and '0.816' in o and '1,000' in o and 'MSFT' not in o
    assert 'STRONG' in g and 'LLY' in g and '1424.0' in g
    for w in ('0.816','€',' sh','OK','1,000','size','risk'): assert w not in g
    assert GV.leak_check(page(g),HOLD,LT,name)==[]
    assert GV.strong_banner(SETUPS[1:],'RED',True)==''

def test_guest_ranks_renumbered_without_gaps():
    rows=[{'ticker':'RGA','rank':1},{'ticker':'ARM','rank':2},{'ticker':'AIZ','rank':3}]
    g=GV.ranked([r for r in rows if r['ticker'] not in HOLD])
    assert [(r['ticker'],r['rank_label']) for r in g]==[('RGA','#1'),('AIZ','#2')]
    b=GV.strong_banner([dict(SETUPS[0],rank=1)],'RED',True)
    assert '#1 ' in b and GV.leak_check(page(b),HOLD,LT,name)==[]

def test_position_sizes_are_a_leak():
    assert 'position size' in GV.leak_check(page('<li>#1 LLY · €667 = 0.507 sh</li>'),HOLD,LT,name)

def test_public_guest_folder_only_gets_market_charts():
    import os, re
    src=open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'s3_dashboard.py')).read()
    m=re.search(r'for f in \(([^)]*)\):\n\s+if os.path.exists\(f"\{ROOT\}/dashboard/\{f\}"\): shutil.copy\(f"\{ROOT\}/dashboard/\{f\}",f"\{G\}/\{f\}"\)',src)
    assert m and set(re.findall(r'"([^"]+)"',m.group(1)))=={'market.png','backtest.png','seasonality.png','market_in.png'}
    assert 'longterm.png",f"{G}' not in src and 'holdings.png",f"{G}' not in src

def test_public_page_has_a_post_only_refresh_button():
    import os
    src=open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'s3_dashboard.py')).read()
    g=src[src.index('GUEST_REFRESH="""'):src.index('TABIN_CSS=(')]
    assert "method:'POST'" in g and "'X-Refresh':'1'" in g and "fetch('/api/refresh'," in g and '{GUEST_REFRESH if guest else REFRESH}' in src
    assert "fetch('/api/refresh'+" not in g   # no status polling from the public page (GET needs the owner login)

"""India market (RULES.md 10): universe loader, US | India switch, India gate slots, India news parsing. No network."""
import os, re, json
import pandas as pd, pytest, yaml
import india as IN, india_view as IV, gate as G, news as NW, recovery as RC
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
U=lambda s: pd.Timestamp(s,tz='UTC')
CSV="Company Name,Industry,Symbol,Series,ISIN Code\n"+"".join(f"Co {i} Ltd.,Sector {i%3},SYM{i},EQ,INE{i:09d}\n" for i in range(50))

# ---------------------------------------------------------------- universe loader
def test_seed_lists_give_the_nifty500_default_universe():
    keys=list(IN.DEFAULT_INDICES); u=IN.build(IN.read_seed(ROOT,keys))
    assert len(u)==500 and u.Symbol.is_unique
    assert u.Symbol.str.endswith('.NS').all()
    assert set(u.Index)=={'Nifty 50','Nifty Next 50','Nifty Midcap 150','Nifty Smallcap 250'}
    assert 'RELIANCE.NS' in set(u.Symbol) and u.Sector.notna().all()

def test_portfolio_uses_the_default_indices():
    c=IN.cfg(yaml.safe_load(open(f"{ROOT}/portfolio.yml")))
    assert c['indices']==list(IN.DEFAULT_INDICES) and c['share_decimals']==0 and c['watch_only'] is True

def test_unknown_index_is_rejected():
    with pytest.raises(ValueError): IN.cfg({'india':{'indices':['nifty50','nifty9000']}})

def test_ticker_mapping():
    assert IN.yahoo('reliance')=='RELIANCE.NS' and IN.yahoo('M&M')=='M&M.NS' and IN.yahoo('TCS.NS')=='TCS.NS' and IN.yahoo('^NSEI')=='^NSEI'
    assert IN.nse('BAJAJ-AUTO.NS')=='BAJAJ-AUTO' and IN.nse('^NSEI')=='^NSEI'

def test_broken_download_is_rejected():
    with pytest.raises(ValueError): IN.build({'niftymidcap150':CSV})          # 50 rows for a 150-stock index
    with pytest.raises(ValueError): IN.parse_list("a,b\n1,2\n",'nifty50')       # wrong columns
    u=IN.build({'nifty50':CSV}); assert len(u)==50 and u.Index.eq('Nifty 50').all()

def test_stock_in_two_lists_is_one_row():
    a=CSV; b=CSV.replace('SYM0,','SYMX,')
    u=IN.build({'nifty50':a,'niftynext50':b})
    assert len(u)==51 and u.set_index('Symbol').loc['SYM1.NS','Index']=='Nifty 50/Nifty Next 50'

class R_:
    def __init__(s,code,text): s.status_code=code; s.text=text
def test_loader_falls_back_to_committed_lists_then_uses_cache(tmp_path):
    def down(*a,**k): raise ConnectionError('blocked')
    logs=[]
    u=IN.load_universe(ROOT,list(IN.DEFAULT_INDICES),str(tmp_path),today='2026-12-08',get=down,log=logs.append)
    assert len(u)==500 and 'committed copy' in json.load(open(tmp_path/'universe_meta.json'))['source']
    calls=[]
    def counted(*a,**k): calls.append(1); raise ConnectionError
    u2=IN.load_universe(ROOT,list(IN.DEFAULT_INDICES),str(tmp_path),today='2026-12-10',get=counted,log=logs.append)
    assert len(u2)==500 and not calls                      # fresh cache (2 days old): no download
    IN.load_universe(ROOT,list(IN.DEFAULT_INDICES),str(tmp_path),today='2026-12-20',get=counted,log=logs.append)
    assert calls                                            # a week later it tries to refresh

def test_loader_uses_fresh_download(tmp_path):
    seed=IN.read_seed(ROOT,['nifty50'])
    get=lambda url,**k: R_(200,seed['nifty50'])
    u=IN.load_universe(ROOT,['nifty50'],str(tmp_path),today='2026-12-08',get=get,log=lambda m:None)
    assert len(u)==50 and json.load(open(tmp_path/'universe_meta.json'))['source'].startswith('niftyindices')

# ---------------------------------------------------------------- gate: India slots
TUE_US=(U('2026-12-08 14:30'),U('2026-12-08 21:00')); TUE_IN=(U('2026-12-08 03:45'),U('2026-12-08 10:00'))
def test_india_slots():
    assert G.decide_in(U('2026-12-08 04:41'),TUE_IN)[:2]==(True,'in-open')
    assert G.decide_in(U('2026-12-08 07:43'),TUE_IN)[:2]==(True,'in-mid')
    assert G.decide_in(U('2026-12-08 10:23'),TUE_IN)[:2]==(True,'in-close')
    assert G.decide_in(U('2026-12-08 12:05'),TUE_IN)[0] is False          # ends 2 h after the NSE close
    assert G.decide_in(U('2026-12-08 04:41'),None)[0] is False             # NSE holiday

def test_route_us_slot_runs_both_markets_india_slot_only_india():
    assert G.route(U('2026-12-08 13:31'),'schedule',TUE_US,TUE_IN)[:3]==(True,'premarket','ALL')
    r=G.route(U('2026-12-08 10:23'),'schedule',TUE_US,TUE_IN); assert r[:3]==(True,'in-close','IN') and r[3]=='2026-12-08'
    assert G.route(U('2026-12-08 12:05'),'schedule',TUE_US,TUE_IN)[0] is False
    assert G.route(U('2026-12-08 12:05'),'workflow_dispatch',None,None)[2]=='ALL'   # manual / Refresh button = both

def test_every_cron_hits_a_slot_on_a_trading_day():
    wf=yaml.safe_load(open(f"{ROOT}/.github/workflows/stock-desk.yml"))
    crons=[c['cron'] for c in (wf.get('on') or wf.get(True))['schedule']]
    for c in crons:
        mi,h=c.split()[:2]; now=U(f'2026-12-08 {int(h):02d}:{int(mi):02d}')
        summer=(now.replace(hour=13,minute=30),now.replace(hour=20,minute=0))   # NYSE in US summer time (some US crons are summer-only)
        assert G.route(now,'schedule',TUE_US,TUE_IN)[0] or G.route(now,'schedule',summer,TUE_IN)[0], c
    assert sum(int(c.split()[1])<12 for c in crons)>=6         # India crons are in the NSE window / after close

# ---------------------------------------------------------------- US | India switch
def test_switch_defaults_to_us_and_wraps_both():
    h=IV.market_switch('<p>US PAGE</p>','<p>INDIA PAGE</p>')
    assert re.search(r'id=m_us checked',h) and not re.search(r'id=m_in checked',h)
    assert h.index('id=mk_us')<h.index('US PAGE')<h.index('id=mk_in')<h.index('INDIA PAGE')
    assert '#m_us:checked~#mk_us' in IV.SWITCH_CSS and '#m_in:checked~#mk_in' in IV.SWITCH_CSS

def _ri():
    row={'ticker':'TCS.NS','name':'Tata Consultancy Services Ltd.','sector':'Information Technology','rule':'D','entry':2673.8,'stop':2473.27,'stop_pct':-7.5,'first_profit':2860.97,
         'shares':50.0,'inr':133690,'eur':1327,'risk_eur':99,'factor':80.0,'earnings':None,'agree':['B'],'rank':1,'score':150,'repeats':'3/4','flag':None,'hi52':3000,'lo52':2000,
         'below_hi_pct':10.9,'above_lo_pct':33.7,'news_tag':'neutral','status':'WATCH ONLY · BLOCKED: position limit 5 (GREEN) incl. 0 held'}
    return {'market':'IN','data_date':'2026-12-08','bar_final':True,'bar_note':'','watch_only':True,'universe':'Nifty 50 + Nifty Next 50 + Nifty Midcap 150 + Nifty Smallcap 250 (500 stocks)',
            'light':{'today':'GREEN','NIFTY':26000.0,'NIFTY_sma50':24000.0,'NIFTY_sma20':25500.0,'INDIAVIX':14.0,'pending':False},
            'sizing':{'account_eur':10000,'account_inr':1007500,'max_positions':5,'red_rule_text':'RED: only STRONG','share_decimals':0,'exits_text':'x','min_price_inr':50,'min_traded_value_inr':25e7,'formula':'f','repeat_text':'r'},
            'fx':{'ecb_date':'2026-12-07','EUR_INR':100.75},'news':{'enabled':True,'lookback_tdays':3,'market':{'warning':False}},'setups':[row],'holdings':{},'sectors':[],'heartbeat':{'last_run':'x','slot':'in-close'}}
def _table(rows,cols,hdr=None,cellstyle=None,market=None):
    return "<table><tr>"+"".join(f"<th>{c}</th>" for c in (hdr or cols))+"</tr>"+"".join("<tr>"+"".join(f"<td>{r.get(c)}</td>" for c in cols)+"</tr>" for r in rows)+"</table>"

def test_india_view_owner_and_guest():
    own=IV.render(_ri(),None,None,False,_table); gst=IV.render(_ri(),None,None,True,_table)
    assert 'WATCH ONLY' in own and 'entry ₹' in own and 'size ₹' in own and 'India swing holdings' in own
    assert 'size ₹' not in gst and 'risk €' not in gst and 'Holdings' not in gst and 'incl.' not in gst
    assert '>TCS<' in gst and 'WATCH ONLY' in gst

def test_guest_status_hides_caps():
    assert IV.guest_status('WATCH ONLY · BLOCKED: position limit 5 (GREEN) incl. 0 held')=='WATCH ONLY'
    assert IV.guest_status('WATCH ONLY · BLOCKED: repeat filter (1 of 2)')=='WATCH ONLY · BLOCKED: repeat filter (1 of 2)'
    assert IV.guest_status('OK')=='signal'

def test_no_india_data_yet():
    assert 'No India run yet' in IV.render(None,None,None,False,_table)

# ---------------------------------------------------------------- India news and recovery helpers
GN="""<rss><channel>
<item><title>Citi downgrades Reliance Industries to neutral - Business Standard</title><link>https://news.google.com/a</link><pubDate>Mon, 07 Dec 2026 13:42:59 GMT</pubDate><source url="https://www.business-standard.com">Business Standard</source></item>
<item><title>RELIANCE Outlook for the Week - Equitypandit</title><link>https://news.google.com/b</link><pubDate>Fri, 04 Dec 2026 08:00:00 GMT</pubDate><source url="https://www.equitypandit.com">Equitypandit</source></item>
</channel></rss>"""
def test_google_news_keeps_allow_listed_publishers_only():
    it=NW.parse_gnews(GN)
    assert len(it)==1 and it[0]['source']=='business-standard.com' and it[0]['title']=='Citi downgrades Reliance Industries to neutral'
    assert NW.classify_headline(it[0]['title'],'RELIANCE',NW.aliases('RELIANCE','Reliance Industries Ltd.'))[0]=='bad'
    assert NW.in_query_name('GAIL (India) Ltd.')=='GAIL (India)'

def test_inr_money_format_and_us_unchanged():
    assert RC.money(2.5e9,'INR')=='₹250 Cr' and RC.money(-1e8,'INR')=='-₹10 Cr'
    assert RC.money(2.5e9)=='$2.5B'


def test_first_250_stock_version_is_a_subset_kept_for_the_backtest_comparison():
    lm=IN.build(IN.read_seed(ROOT,list(IN.LARGEMID_INDICES))); full=IN.build(IN.read_seed(ROOT,list(IN.DEFAULT_INDICES)))
    assert len(lm)==250 and set(lm.Symbol)<=set(full.Symbol)

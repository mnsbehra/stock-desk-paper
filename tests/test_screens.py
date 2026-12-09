"""Market screens (RULES.md 11): volume ranking, analyst upside filter, breakout base and score, guest filtering."""
import numpy as np, pandas as pd
import screens as SC, screens_view as SV

def frame(closes,vol=1000,freq='B',end='2026-12-08'):
    idx=pd.bdate_range(end=end,periods=len(closes)); c=np.asarray(closes,float)
    return pd.DataFrame({'Open':c,'High':c,'Low':c,'Close':c,'Volume':np.full(len(c),vol,float)},index=idx)

def test_traded_uses_last_20_sessions():
    df=frame([10.0]*30); df.loc[df.index[-20:],'Volume']=2000; df.loc[df.index[-1],'Volume']=4000
    t=SC.traded(df)
    assert t['avg_vol']==2100 and t['last_vol']==4000 and t['close']==10.0 and round(t['avg_value'])==21000

def flat_then(n_years,lo=50,hi=95,last=93.0,vol_recent=1.0):
    """Sideways between lo and hi for n_years, then a last close near the top."""
    n=int(n_years*261); x=np.linspace(0,n_years*2*np.pi,n); c=(lo+hi)/2+(hi-lo)/2*np.sin(x)
    df=frame(np.r_[c,np.linspace(last-3,last,60)])
    df.loc[df.index[-50:],'Volume']=1000*vol_recent
    return df

def test_breakout_qualifies_long_flat_base_near_top():
    b=SC.breakout(flat_then(8))
    assert b and b['years']>=5 and b['width_pct']<=100 and -5<=-b['below_hi_pct']<=5 and 0<b['score']<=100

def test_breakout_rejects_short_base_trend_and_far_from_top():
    assert SC.breakout(flat_then(3)) is None                               # under 5 years
    assert SC.breakout(frame(np.linspace(10,100,261*8))) is None           # steady uptrend: no flat base
    assert SC.breakout(flat_then(8,last=60.0)) is None                     # far below the range high

def test_breakout_volume_pickup_raises_score():
    assert SC.breakout(flat_then(8,vol_recent=1.6))['score']>SC.breakout(flat_then(8))['score']

def test_bad_zero_prints_ignored():
    df=flat_then(8); df.iloc[:30,df.columns.get_loc('Close')]=-0.03
    assert SC.breakout(df) is not None

def test_upside_needs_min_analysts_and_sorts_best_first():
    U=[{'Symbol':s,'Name':s,'Sector':'Energy'} for s in 'ABC']
    A={'A':{'upside_pct':80.0,'n':1},'B':{'upside_pct':20.0,'n':12},'C':{'upside_pct':35.0,'n':5}}
    assert [r['ticker'] for r in SC.upside_rows(U,A)]==['C','B']

def test_build_ranks_traded_by_volume_and_caps_breakout():
    U=[{'Symbol':'X','Name':'','Sector':''},{'Symbol':'Y','Name':'','Sector':''},{'Symbol':'Z','Name':'','Sector':''}]
    data={'X':frame([5.0]*30,vol=100),'Y':frame([5.0]*30,vol=900)}
    r=SC.build(U,data.get,'US')
    assert [x['ticker'] for x in r['traded']]==['Y','X'] and r['missing']==['Z'] and r['n']==3

def tbl(rows,cols,hdr=None,market=None): return "<table>"+"".join("<tr>"+"".join(f"<td>{r.get(c)}</td>" for c in cols)+"</tr>" for r in rows)+"</table>"
S={'n':3,'traded':[{'ticker':'NVDA','avg_vol':900,'last_vol':1,'avg_value':1e9,'close':1.0,'sector':'Information Technology'},
                   {'ticker':'MSFT','avg_vol':500,'last_vol':1,'avg_value':1e9,'close':1.0,'sector':'Information Technology'}],
   'breakout':[{'ticker':'KO','below_hi_pct':2.0,'score':50,'years':6.0,'range_hi':70,'range_lo':40}],'breakout_qualified':1}
A={'NVDA':{'upside_pct':30.0,'n':40,'target':200.0,'key':'buy','mean':1.5},'MSFT':{'upside_pct':10.0,'n':40,'target':500.0,'key':'buy','mean':1.6}}

def test_guest_hides_holdings_and_renumbers():
    g=SV.rows(S,A,'US',True,{'NVDA'}); o=SV.rows(S,A,'US',False,{'NVDA'})
    assert [(r['ticker'],r['rank']) for r in g['mt']]==[('MSFT',1)] and [r['ticker'] for r in g['au']]==['MSFT']
    assert [r['ticker'] for r in o['mt']]==['NVDA','MSFT']
    page="".join(h for _,_,h in SV.tabs(S,A,'US',True,{'NVDA'},tbl))+SV.summary({'US':S},A,True,{'US':{'NVDA'}},tbl,{})
    assert 'NVDA' not in page and 'Watchlist, not a signal' in page and 'Open full Breakout watch tab' in page

def test_summary_shows_top5_and_buttons_for_both_markets():
    big={'n':9,'traded':[{'ticker':f'T{i}','avg_vol':100-i,'last_vol':1,'avg_value':1.0,'close':1.0} for i in range(9)],'breakout':[]}
    h=SV.summary({'US':big,'IN':None},{},False,{},tbl,{})
    assert 'T4' in h and 'T5' not in h and "t_mt" in h and 'No screen data yet' in h
    assert "ti_au" in SV.summary({'IN':big},{},False,{},tbl,{})

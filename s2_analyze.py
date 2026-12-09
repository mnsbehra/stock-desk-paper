"""Analysis for the swing desk: traffic light, the rules' entry signals (RULES.md), sizing in EUR with portfolio caps
that count current holdings, holdings exits (ATR trail, profit booking, 50-day, time stop), the NVDA long-term rule
(separate, never mixed with swing logic), sector views, cycles, why cards and alerts.
Writes results.json and alerts.json. Sending alerts is a separate CI step; nothing here places orders."""
import pandas as pd, numpy as np, json, os, time, glob, requests, io, xml.etree.ElementTree as ET, warnings, zipfile
import yfinance as yf, pandas_market_calendars as mcal, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from scipy.signal import detrend
from common import log, now, ROOT, label, name
import news as NW
import rules as RL
warnings.filterwarnings("ignore"); t0=time.time(); D=f"{ROOT}/data"; os.makedirs(f"{ROOT}/dashboard",exist_ok=True)
log("analyze start"); P=yaml.safe_load(open(f"{ROOT}/portfolio.yml")); CFG=RL.Cfg.from_yaml(P); ACCT=CFG.account_eur
SW=[h for h in P['holdings'] if h.get('rule','swing')=='swing']; LT=[h for h in P['holdings'] if h.get('rule')=='long_term_200dma']
holds=[h['ticker'] for h in P['holdings']]; watch=[w['ticker'] for w in P.get('watchlist',[])]
uni=pd.read_csv(f"{D}/universe.csv"); sector=dict(zip(uni.Symbol,uni.Sector.fillna('n/a')))
px={}
for f in glob.glob(f"{D}/*.parquet"):
    s=os.path.basename(f)[:-8].replace('_','^'); d=pd.read_parquet(f)
    d.index=pd.to_datetime(d.index).tz_localize(None).normalize(); px[s]=d[~d.index.duplicated(keep='last')]
qi=px['QQQ'].Close.dropna().index
def frame(col,ff): x=pd.DataFrame({s:d[col] for s,d in px.items()}).reindex(qi); return x.ffill(limit=3) if ff else x
C=frame('Close',True); O=frame('Open',False); H=frame('High',False); L=frame('Low',False); V=frame('Volume',False)
data_date=qi[-1]
stocks=[s for s in uni.Symbol if s in C.columns and s not in ('QQQ','SPY','^VIX')]
NOW=pd.Timestamp(os.environ['STOCKDESK_NOW_UTC'],tz='UTC') if os.environ.get('STOCKDESK_NOW_UTC') else pd.Timestamp.now(tz='UTC')   # override only for testing the intraday path
nyse=mcal.get_calendar('NYSE'); ss=nyse.schedule(start_date=data_date,end_date=data_date)
FINAL=RL.bar_is_final(data_date,NOW,ss.market_close.iloc[0] if len(ss) else None)
R={'run_at':now(),'data_date':str(data_date.date()),'bar_final':FINAL,'slot':os.environ.get('RUN_SLOT','local'),
   'bar_note':('Prices are the finished US close of %s.'%data_date.date()) if FINAL else ('The %s bar is still trading (intraday run): every new signal and exit is PENDING until the real close.'%data_date.date())}
log(f"data {data_date.date()} final={FINAL}")
# ---- traffic light
sma=RL.sma
q,sp=C.QQQ.dropna(),C.SPY.dropna()
LS=RL.market_light(q,sp.reindex(q.index).ffill()); light=LS.iloc[-1]; prev_light=LS.iloc[-2]
vix_now=float(C['^VIX'].dropna().iloc[-1]) if '^VIX' in C else None
R['light']={'today':light,'prev_session':prev_light,'QQQ':round(q.iloc[-1],2),'QQQ_sma50':round(sma(q,50).iloc[-1],2),'QQQ_sma20':round(sma(q,20).iloc[-1],2),
 'SPY':round(sp.iloc[-1],2),'SPY_sma50':round(sma(sp,50).iloc[-1],2),'QQQ_1d_pct':round((q.iloc[-1]/q.iloc[-2]-1)*100,2),'VIX':round(vix_now,2) if vix_now else None,'pending':not FINAL}
log(f"traffic light {light}")
# ---- indicators and signals (last 400 sessions is enough for every rule)
# the universe for signals and cross-sectional ranks is the index members only (RULES.md 2), as in the backtest; a ticker
# that is only in portfolio.yml (e.g. a fresh IPO) is still analysed as a holding or watchlist name, never as a setup
IDX_ONLY=pd.Series(uni.Index.astype(str).ne('Portfolio').values,index=uni.Symbol).groupby(level=0).any()
W=400; MEM=pd.DataFrame(True,index=C.index[-W:],columns=stocks)&IDX_ONLY.reindex(stocks,fill_value=False).to_numpy(dtype=bool)
I=RL.indicators(*(x[stocks].iloc[-W:] for x in (O,H,L,C,V)),member=MEM,cfg=CFG)
S,PARTS=RL.entry_signals(I,CFG)
R52=lambda c: RL.range_52w(float(c.iloc[-1]),c.iloc[-252:].max(),c.iloc[-252:].min())   # display: 52-week closing high/low (or since listing)
E_LIVE=CFG.entry; E_DIP=CFG.dip_entry
la=lambda k: I[k].iloc[-1]
tab=pd.DataFrame({'close':la('C').round(2),'factor':la('factor').round(1),'rsi':la('rsi14').round(1),'rsi2':la('rsi2').round(1),'atr':la('atr'),
  'sma20':la('s20'),'sma50':la('s50'),'sma200':la('s200'),'hi52':la('hi52'),'m6rank':la('m6rank'),'liquid':la('liquid'),'dvol_m':(la('dvol')/1e6).round(1),
  'm6_pct':((I['C'].iloc[-1]/I['C'].iloc[-127]-1)*100).round(1),'sector':pd.Series(sector)}).reindex(stocks)
for k,v in S.items(): tab['sig_'+k]=v.iloc[-1].fillna(False).astype(bool)
for k,v in PARTS.items(): tab['p_'+k]=v.iloc[-1].fillna(False).astype(bool)
tab['factor_pct']=tab.factor.rank(pct=True); tab['factor_top20']=tab.factor_pct>=RL.STRONG_FACTOR_PCT
tab=tab.dropna(subset=['close'])
log(f"screened {len(tab)} ({int(tab.liquid.sum())} liquid): "+", ".join(f"{k} {int(tab['sig_'+k].sum())}" for k in S))
R['rule_counts']={k:{'today':int(v.iloc[-1].sum()),'last_5_sessions':int(v.iloc[-5:].values.sum()),'per_week_last_20':round(float(v.iloc[-20:].values.sum())/4,1)} for k,v in S.items()}
# ---- earnings (trading days ahead) for candidates, holdings and watchlist
sched=nyse.schedule(start_date=data_date,end_date=data_date+pd.Timedelta(days=30)); tdays=list(sched.index.normalize())
E={}; EF=f"{D}/earnings.json"   # earnings dates cached per ticker, re-pulled from Yahoo at most once a day
try: EC=json.load(open(EF))
except Exception: EC={}
TODAY=str(pd.Timestamp.now().date())
def earn(s):
    if s in E: return E[s]
    c=EC.get(s)
    if not (c and c.get('fetched')==TODAY):
        d=None
        try:
            cal=yf.Ticker(s).calendar; e=cal.get('Earnings Date') if isinstance(cal,dict) else None
            if e: d=str(pd.Timestamp(e[0]).date())
            c=EC[s]={'date':d,'fetched':TODAY}
            json.dump(EC,open(EF,'w'),indent=0,sort_keys=True)
        except Exception:
            c=c or {'date':None}
    d=c.get('date'); r=(None,None)
    if d:
        e=pd.Timestamp(d); r=(d,sum(1 for t in tdays if data_date<t<=e))
    E[s]=r; return r
def earn_soon(s): n=earn(s)[1]; return n is not None and n<=CFG.earnings_block_tdays
# ---- cycles (ranking context only)
def regimes(s):
    s=s.dropna(); peak=s.iloc[0]; pdate=s.index[0]; inbear=False; out=[]; trough=None
    for t,x in s.items():
        if not inbear:
            if x>peak: peak,pdate=x,t
            elif x<=0.8*peak: inbear=True; trough,tdate=x,t
        else:
            if x<trough: trough,tdate=x,t
            if x>=peak: out.append({'peak':str(pdate.date()),'trough':str(tdate.date()),'depth_pct':round((trough/peak-1)*100,1),'down_days':(tdate-pdate).days,'recovered':str(t.date()),'recovery_days':(t-tdate).days}); inbear=False; peak,pdate=x,t
    cur={'from_peak_pct':round((s.iloc[-1]/s.cummax().iloc[-1]-1)*100,1),'in_bear':inbear}
    if inbear: out.append({'peak':str(pdate.date()),'trough':str(tdate.date()),'depth_pct':round((trough/peak-1)*100,1),'down_days':(tdate-pdate).days,'recovered':None,'recovery_days':None})
    bulls=[]; prev=s.index[0]
    for r in out:
        bulls.append((pd.Timestamp(r['peak'])-prev).days)
        if r['recovered']: prev=pd.Timestamp(r['recovered'])
    cur['days_since_last_bear_end']=(s.index[-1]-prev).days
    return {'bears':out,'avg_bear_days':int(np.mean([r['down_days'] for r in out])) if out else None,'avg_bull_days':int(np.mean(bulls)) if bulls else None,'current':cur}
R['regimes']={k:regimes(px[k].Close) for k in ['SPY','QQQ']}
def fft_cycle(s,years=10):
    s=np.log(s.dropna()); s=(s-s.rolling(252).mean()).dropna().iloc[-252*years:]
    if len(s)<300: return None
    y=detrend(s.values); y=y*np.hanning(len(y)); N=8*len(y); Pw=np.abs(np.fft.rfft(y,n=N))**2; f=np.fft.rfftfreq(N)
    per=np.where(f>0,1/np.where(f>0,f,1),np.inf); m=(per>=20)&(per<=min(500,len(y)/3))
    return int(round(per[m][np.argmax(Pw[m])]))
def phase(s):
    s=s.dropna()
    if len(s)<260: return {'phase':'too little history','days':len(s)}
    a50,a200=sma(s,50),sma(s,200); x=s.iloc[-1]; rising=a200.iloc[-1]>a200.iloc[-22]
    above=(a50>a200).astype(int); cross=above.diff().fillna(0)!=0; idx=np.where(cross.values)[0]
    days=len(s)-1-idx[-1] if len(idx) else len(s); runs=np.diff(idx); med=int(np.median(runs)) if len(runs) else None
    if above.iloc[-1]: p='topping' if (x<a50.iloc[-1] and a50.iloc[-1]<a50.iloc[-10]) else ('early up' if days<120 else 'late up')
    else: p='bottoming' if (x>a50.iloc[-1] or rising) else 'down'
    return {'phase':p,'days':int(days),'median_regime_days':med}
def seas(s):
    m=px[s].Close.dropna().resample('ME').last().pct_change().dropna(); g=m.groupby(m.index.month)
    return pd.DataFrame({'avg_pct':(g.mean()*100).round(2),'pos_pct':(g.apply(lambda x:(x>0).mean())*100).round(0)})
SE={s:seas(s) for s in ['SPY','QQQ','NVDA','AMD'] if s in px}
R['seasonality']={s:{int(k):v for k,v in df.to_dict('index').items()} for s,df in SE.items()}
yr=px['SPY'].Close.resample('YE').last().pct_change().dropna()
ec=pd.Series(yr.values,index=[['election','post-election','midterm','pre-election'][(t.year-2024)%4] for t in yr.index])
R['election_cycle_SPY']={k:{'avg_pct':round(g.mean()*100,1),'n':len(g)} for k,g in ec.groupby(level=0)}
# ---- FX (ECB reference rate)
try:
    x=requests.get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",timeout=30).text; root=ET.fromstring(x)
    rates={e.get('currency'):float(e.get('rate')) for e in root.iter() if e.get('currency')}; fxdate=[e.get('time') for e in root.iter() if e.get('time')][0]
    usd_eur=1/rates['USD']; usd_inr=rates['INR']/rates['USD']
except Exception as e: log(f"ECB fail {e}"); usd_eur=usd_inr=None; fxdate=None
R['fx']={'ecb_date':fxdate,'USD_EUR':round(usd_eur,4) if usd_eur else None,'USD_INR':round(usd_inr,2) if usd_inr else None,'EUR_USD':round(1/usd_eur,4) if usd_eur else None}
U2E=usd_eur or 1/1.08   # fallback only used for sizing if the ECB is down (flagged in fx)
_ECBH={}
def ecb_hist(date):
    """ECB USD rate on a past date, from data/ecb_usd_hist.csv; the ECB history is downloaded (at most once per run) only
    when the cache is missing or does not reach the date."""
    cf=f"{D}/ecb_usd_hist.csv"
    if 'df' not in _ECBH and os.path.exists(cf):
        try:
            c_=pd.read_csv(cf,index_col=0,parse_dates=True)
            if len(c_) and c_.index.max()>=pd.Timestamp(date): _ECBH['df']=c_
        except Exception: pass
    if 'df' not in _ECBH:
        try:
            z=requests.get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip",timeout=60).content
            df=pd.read_csv(zipfile.ZipFile(io.BytesIO(z)).open('eurofxref-hist.csv'),parse_dates=['Date']).set_index('Date').sort_index()[['USD']]; df.to_csv(cf)
        except Exception as e:
            log(f"ECB hist download failed ({e}); using cache if present")
            df=pd.read_csv(cf,index_col=0,parse_dates=True) if os.path.exists(cf) else None
        _ECBH['df']=df
    df=_ECBH['df']
    if df is None: return None,None
    r=df['USD'].loc[:pd.Timestamp(date)].dropna(); return float(r.iloc[-1]), str(r.index[-1].date())
# ---- holdings: swing (the rules) and long-term (separate)
full={}   # full-history indicators for one ticker (holdings only)
def hist_ind(s):
    if s in full: return full[s]
    d=px[s].reindex(qi); c=d.Close.ffill(limit=3)
    full[s]={'C':c,'atr':RL.atr(d.High,d.Low,c),'rsi14':RL.rsi(c,14),'s20':sma(c,20),'s50':sma(c,50),'s200':sma(c,200)}; return full[s]
lights_all=LS.reindex(qi).ffill(); vix_all=C['^VIX'].reindex(qi).ffill() if '^VIX' in C else pd.Series(np.nan,index=qi)
def cost_usd_of(h):
    cost=float(h['cost'])
    if h.get('cost_currency','USD')=='EUR':
        r,dte=ecb_hist(h.get('purchase_date') or data_date)
        cu=cost*r if r else cost/U2E; return cu,f"EUR {cost} x ECB {r} ({dte}) = USD {cu:.2f}"
    return cost,None
hv={}; swing_caps=[]
for h in SW:
    s=h['ticker']
    if s not in px: hv[s]={'ticker':s,'rule':'swing','note':'no data','status':'no price data'}; continue
    X=hist_ind(s); cu,fxnote=cost_usd_of(h); c_now=float(X['C'].iloc[-1]); sh=h['shares']
    pdte=h.get('purchase_date'); events=[]; known=bool(pdte)
    if known:
        i0=int(np.searchsorted(qi.values,np.datetime64(pd.Timestamp(pdte)))); i0=min(i0,len(qi)-1)
        sl=slice(i0,None); n=len(qi)-i0
        earns=[False]*(n-1)+[earn_soon(s)]
        p,ev=RL.replay(X['C'].values[sl],X['atr'].values[sl],X['rsi14'].values[sl],X['s20'].values[sl],X['s50'].values[sl],list(lights_all.values[sl]),vix_all.values[sl],earns,cu,CFG,
                       init_atr=float(X['atr'].iloc[i0]) if np.isfinite(X['atr'].iloc[i0]) else None,keep_after_exit=True)
        events=[{'date':str(qi[i0+i].date()),'sell_fraction':round(f,3),'why':w,'pending':(i0+i==len(qi)-1 and not FINAL)} for i,f,w in ev]
        days=p.days   # trading days held, the purchase day included (as the backtest counts)
    else:
        st=RL.entry_stop(cu,float(X['atr'].iloc[-1]),CFG); p=RL.Position(entry=cu,init_stop=st,stop=st,high=max(cu,c_now)); days=None
    k=RL.trail_k(light,float(X['rsi14'].iloc[-1]),c_now,float(X['s20'].iloc[-1]),earn_soon(s),vix_now,CFG)
    trail=RL.trail_level(p,float(X['atr'].iloc[-1]),k,CFG)
    nxt=RL.next_profit_level(p,CFG); exits=[e for e in events if not e['why'].startswith('book')]; books=[e for e in events if e['why'].startswith('book')]
    ts_due=known and RL.time_stop_due(days,c_now/cu-1,CFG)
    if exits and exits[-1]['date']==R['data_date']:
        e=exits[-1]; status=('PENDING close: ' if e['pending'] else 'EXIT signal: ')+f"{e['why']} ({e['date']})"
    elif exits:
        e=exits[-1]; status=f"hold · earlier exit signal not taken: {e['why']} on {e['date']} (update portfolio.yml if you sold)"
    elif not known: status='hold (purchase_date missing in portfolio.yml: trail high and time stop cannot be checked)'
    else: status='hold'
    if books: status+=' · profit level reached: '+', '.join(f"{b['why'][12:]} on {b['date']} (sell {b['sell_fraction']*100:.0f}%)" for b in books)
    pnl=c_now/cu-1; val_usd=sh*c_now
    hv[s]={**R52(X['C'].dropna()),'ticker':s,'rule':'swing','shares':sh,'cost_usd':round(cu,2),'close':round(c_now,2),'pnl_pct':round(pnl*100,1),'value_usd':round(val_usd),'value_eur':round(val_usd*U2E),
      'value_inr':round(val_usd*usd_inr) if usd_inr else None,'pnl_usd':round(sh*(c_now-cu)),'pnl_eur':round(sh*(c_now-cu)*U2E),
      'stop':round(p.stop,2),'to_stop_pct':round((p.stop/c_now-1)*100,1),'initial_stop':round(p.init_stop,2),'trail':round(trail,2) if trail else None,'trail_k':k if CFG.exit_style!='baseline' else None,
      'high_since_buy':round(p.high,2),'next_profit':nxt,'target':nxt['price'] if nxt else None,'to_target_pct':round((nxt['price']/c_now-1)*100,1) if nxt else None,
      'days_held':days,'time_stop_day':CFG.time_stop_days,'time_stop_due':bool(ts_due),'stop_mode':f"{'initial' if p.stop==p.init_stop else ('break-even' if p.stop==p.entry else 'trailing')} stop"+(f"; trail = high {p.high:.2f} - {k} x ATR" if CFG.exit_style!='baseline' else (f"; trail 10% below high {p.high:.2f}" if p.booked else '')),
      'status':status,'events':events,'fx_note':fxnote,'earnings':earn(s)[0],'earn_tdays':earn(s)[1],'history_days':int(X['C'].notna().sum()),'pending':not FINAL}
    swing_caps.append({'ticker':s,'sector':sector.get(s,'n/a'),'value_eur':val_usd*U2E,'risk_eur':max(0.0,cu-p.stop)*sh*U2E})
lv={}
for h in LT:
    s=h['ticker']
    if s not in px: lv[s]={'ticker':s,'note':'no data'}; continue
    X=hist_ind(s); c_now=float(X['C'].iloc[-1]); m200=float(X['s200'].iloc[-1]); cu,fxnote=cost_usd_of(h); sh=h['shares']
    pos='below' if c_now<m200 else 'above'
    lv[s]={'ticker':s,'rule':'long_term_200dma','shares':sh,'cost_usd':round(cu,2),'close':round(c_now,2),'sma200':round(m200,2),'vs_200d_pct':round((c_now/m200-1)*100,1),'lt200':pos,
      'value_usd':round(sh*c_now),'value_eur':round(sh*c_now*U2E),'value_inr':round(sh*c_now*usd_inr) if usd_inr else None,'pnl_pct':round((c_now/cu-1)*100,1),'pnl_usd':round(sh*(c_now-cu)),
      'pnl_eur_pct':round(((c_now*U2E)/float(h['cost'])-1)*100,1) if h.get('cost_currency')=='EUR' else None,'fx_note':fxnote,'earnings':earn(s)[0],'pending':not FINAL,
      'status':f"long-term hold: close {c_now:.2f} is {(c_now/m200-1)*100:+.1f}% vs 200-day {m200:.2f}; alert only on a close crossing below"+('' if FINAL else ' (intraday, pending close)')}
R['holdings']=hv; R['long_term']=lv
sw_val=sum(x['value_eur'] for x in swing_caps); sw_risk=sum(x['risk_eur'] for x in swing_caps)
R['swing_book']={'account_eur':ACCT,'invested_eur':round(sw_val),'invested_pct':round(sw_val/ACCT*100,1),'open_risk_eur':round(sw_risk),'open_risk_pct':round(sw_risk/ACCT*100,2),
  'positions':len(swing_caps),'max_positions':RL.max_positions(light,CFG),'invest_cap_pct':RL.invest_cap_pct(light,CFG),'cash_room_eur':round(max(0,RL.invest_cap_pct(light,CFG)/100*ACCT-sw_val)),'risk_room_eur':round(max(0,CFG.max_open_risk_pct/100*ACCT-sw_risk))}
# ---- new setups: the live entry rule (+ the dip rule under RED); STRONG flag (RULES.md 5.1)
cyc={}
def agree(s):
    r=tab.loc[s]; out=[k for k in ('A','B','C') if r['sig_'+k]]
    if r.factor_top20: out.append('factor top 20%')
    if cyc.get(s,{}).get('phase') in ('early up','late up'): out.append('cycle up')
    if r.rsi2<10 or r['p_RSI(2)<10 yesterday']: out.append('RSI(2) oversold')
    if r['p_RSI(14)<40 yesterday']: out.append('RSI(14) oversold')
    return out
# REPEAT history, filters and ranking (RULES.md 4.1, 4.2) for every signal today; the best 25 by rank are shown
sig_all=tab[(tab['sig_'+E_LIVE])|((light=='RED')&tab['sig_'+E_DIP])]
hi20_=I['C'].shift(1).rolling(20,min_periods=20).max(); dts=I['C'].index; REP={}; RK=[]
NPX=RL.news_proxy(I['O'],I['C'],I['V'],CFG).iloc[-1]   # gap down >5% or 3x-volume down day in the last 5 sessions (RULES.md 4.3)
for s in sig_all.index:
    r=tab.loc[s]; rl=E_LIVE if tab.loc[s,'sig_'+E_LIVE] else E_DIP; sg=S[rl][s].fillna(False).to_numpy(dtype=bool); tl=len(sg)-1
    res_,wk_=RL.setup_outcomes(sg,I['O'][s].to_numpy(float),I['H'][s].to_numpy(float),I['L'][s].to_numpy(float),hi20_[s].to_numpy(float),I['atr'][s].to_numpy(float),CFG)
    tot,nw,lst=RL.repeat_stats(sg,res_,wk_,tl,CFG)
    strong_=RL.is_strong(bool(r['sig_'+E_LIVE]),agree(s),False,CFG) and not earn_soon(s)   # the live rule must fire; earnings looked up only for would-be STRONG names
    nh_=RL.near_high(float(r.close),float(r.hi52),CFG); fb=None
    if CFG.repeat_filter and not RL.passes_repeat(nw,CFG): fb=f"repeat filter ({nw} of {tot} earlier setups worked, need {CFG.repeat_min_worked})"
    elif CFG.near_high_exclude and nh_: fb=f"within {CFG.near_high_pct:g}% of the 52-week high"
    elif CFG.news_proxy_filter and bool(NPX.get(s,False)): fb=f"news-driven drop (gap down >{CFG.news_proxy_gap_pct:g}% or {CFG.news_proxy_vol_mult:g}x volume down day in the last {CFG.news_proxy_days} sessions)"
    REP[s]={'strong':strong_,'news_proxy':bool(NPX.get(s,False)),'repeat_total':tot,'repeat_worked':nw,'repeat_dates':[f"{dts[i].date()} {'worked' if w else 'failed'}" for i,w in lst],'near_high':nh_,'filter_block':fb,
            'score':round(RL.rank_score(strong_,nw,tot,float(r.factor),float(r.close),float(r.hi52)),1)}
    RK.append({'ticker':s,'score':REP[s]['score'],'filter_block':fb,'strong':strong_})
RK=RL.rank_order(RK)
# ---- news check (RULES.md 4.3): only the top candidates; 'bad' blocks, negative -penalty, positive +bonus, then re-rank
NEWS={}; MKT={'warning':False}; NCUT=None
if CFG.news_filter:
    try:
        sess=nyse.valid_days(start_date=data_date-pd.Timedelta(days=20),end_date=data_date)
        NCUT=pd.Timestamp(sess[-CFG.news_lookback_tdays].date()).tz_localize('America/New_York').tz_convert('UTC').to_pydatetime()
        top=[x['ticker'] for x in RK[:CFG.news_check_top]]
        try: cik=NW.cik_map(ROOT)
        except Exception: cik={}
        got=NW.cached_fetch(top+['SPY','QQQ'],f"{D}/news_cache.json",TODAY,cik)
        als={t:NW.aliases(t,name(t)) for t in top}
        for t in top:
            it,ok=got[t]
            NEWS[t]=dict(NW.summarize(it,t,als[t],NCUT,[(o,als[o]) for o in top if o!=t]) if ok else {'tag':'unchecked','reason':'news feeds unavailable'},sources=ok)
        spy1=float((C.SPY.dropna().iloc[-1]/C.SPY.dropna().iloc[-2]-1)*100)
        MKT=NW.market_check(got['SPY'][0]+got['QQQ'][0],NW.market_cutoff(),R['light']['QQQ_1d_pct'],spy1,vix_now)
        n_=len(top); RKc=RL.rank_order([RL.apply_news(x,NEWS.get(x['ticker']),CFG) for x in RK[:n_]]); rest=RK[n_:]
        for i,x in enumerate(rest): x['rank']=n_+i+1
        RK=RKc+rest
        for x in RKc: REP[x['ticker']].update(score=x['score'],filter_block=x.get('filter_block'))
        log(f"news: {sum(v['tag']=='bad' for v in NEWS.values())} bad, {sum(v['tag']=='negative' for v in NEWS.values())} negative, {sum(v['tag']=='positive' for v in NEWS.values())} positive, {sum(v['tag']=='unchecked' for v in NEWS.values())} unchecked of {n_}; market warning {MKT.get('warning')}")
    except Exception as ex: log(f"news check skipped: {ex}")
R['news']={'enabled':CFG.news_filter,'since_utc':NCUT.strftime('%Y-%m-%d %H:%M UTC') if NCUT else None,'lookback_tdays':CFG.news_lookback_tdays,'penalty':CFG.news_penalty,'bonus':CFG.news_bonus,
           'sources':'Yahoo Finance and Nasdaq ticker RSS (allow-listed publishers only), SEC EDGAR 8-K items','market':MKT,'tickers':NEWS,'proxy_filter':CFG.news_proxy_filter}
for x in RK: REP[x['ticker']]['rank']=x['rank']
cand=tab.loc[[x['ticker'] for x in RK[:25]]]
R['ranking']={'repeat_text':RL.repeat_text(CFG),'formula':RL.RANK_FORMULA+(f" News (last {CFG.news_lookback_tdays} trading days, top {CFG.news_check_top} only): bad news blocks, negative -{CFG.news_penalty:g}, positive +{CFG.news_bonus:g}." if CFG.news_filter else ''),'signals_today':len(RK),'shown':len(cand),'repeat_filter':CFG.repeat_filter,'near_high_exclude':CFG.near_high_exclude}
for s in list(dict.fromkeys(list(cand.index[:15])+holds+watch+['SPY','QQQ'])):
    if s in px: cyc[s]={'fft_days':fft_cycle(px[s].Close),**phase(px[s].Close),'history_since':str(px[s].index[0].date())}
R['cycles']=cyc
sec_m1=tab[tab.liquid].assign(m1=(I['C'].iloc[-1]/I['C'].iloc[-22]-1).reindex(tab[tab.liquid].index)).groupby('sector').m1.median()
sec_rank=sec_m1.rank(pct=True)
def bull_bear(s):
    r=tab.loc[s]; c=r.close; atrp=r.atr/c*100; dip=(1-I['C'][s].iloc[-4:-1].min()/I['C'][s].iloc[-21:-1].max())*100
    bull=[f"Uptrend: {(c/r.sma200-1)*100:+.0f}% vs the 200-day, 50-day above 200-day",f"6-month return in the top {max(1,round((1-r.m6rank)*100))}% of the universe",
          f"{dip:.0f}% dip from the 20-day high, then a bounce day" if dip>=3 else "Pullback to the 20-day average with an up close",
          f"Sector {r.sector} momentum is in the top third" if sec_rank.get(r.sector,0)>=0.67 else f"Factor score {r.factor:.0f}/100"]
    bear=[]
    n=earn(s)[1]
    if n is not None and n<=10: bear.append(f"Earnings in {n} trading days")
    if atrp>4: bear.append(f"Volatile: daily range (ATR) {atrp:.1f}% of price, so the stop is wide")
    if c<r.sma50: bear.append("Still below its 50-day average")
    if r.rsi>70: bear.append(f"Stretched: RSI(14) {r.rsi:.0f}")
    if light!='GREEN': bear.append(f"Market light is {light}")
    if (vix_now or 0)>25: bear.append(f"VIX {vix_now:.0f}: wide swings")
    if c<0.8*r.hi52: bear.append(f"{(1-c/r.hi52)*100:.0f}% below its 52-week high")
    if sec_rank.get(r.sector,1)<=0.33: bear.append(f"Sector {r.sector} momentum is in the bottom third")
    if not bear: bear.append("A dip can keep falling: about half of swing trades lose, the stop caps the loss")
    return bull[:3],bear[:3]
cands=[]
for s,r in cand.iterrows():
    st=RL.entry_stop(r.close,r.atr,CFG); dip_=bool(tab.loc[s,'sig_'+E_DIP]); eb=earn_soon(s)
    cands.append({'ticker':s,'sector':r.sector,'entry':float(r.close),'stop':st,'dip':dip_ if light=='RED' else (E_LIVE in RL.DIP_ENTRIES),'strong':REP[s]['strong'],'earn_block':eb,'pending':not FINAL,
                  'rank':REP[s]['rank'],'score':REP[s]['score'],'filter_block':REP[s]['filter_block']})
alloc_l=RL.allocate(cands,swing_caps,light,ACCT,CFG); alloc={a['ticker']:a for a in alloc_l}
cands=sorted(cands,key=lambda c:c['rank'])   # best first everywhere (STRONG always ranks above non-STRONG)
rows=[]
for c_ in cands:
    s=c_['ticker']; r=tab.loc[s]; a=alloc[s]; e=c_['entry']; st=c_['stop']; b,br=bull_bear(s)
    eur=a['size_eur'] or RL.base_size_eur(ACCT,e,st,light,CFG); sh_=RL.shares_for(eur,U2E,e,CFG)
    rows.append({**R52(I['C'][s].dropna()),'flag':'STRONG' if c_['strong'] else None,'ticker':s,'sector':r.sector,'entry':round(e,2),'stop':round(st,2),'stop_pct':round((st/e-1)*100,1),'atr':round(r.atr,2),'first_profit':(lambda x:round(x,2) if x else None)(RL.first_profit(e,st,CFG)),
      'shares':sh_,'eur':round(sh_*e*U2E),'size_note':None if a['size_eur'] else 'normal size (blocked)','usd':round(sh_*e),'inr':round(sh_*e*usd_inr) if usd_inr else None,'risk_eur':round(sh_*(e-st)*U2E),'factor':float(r.factor),'factor_pct':round(float(r.factor_pct)*100,1),'rsi':float(r.rsi),
      'earnings':earn(s)[0],'status':a['status'],'agree':agree(s),'bull':b,'bear':br,'rule':E_LIVE if r['sig_'+E_LIVE] else E_DIP,
      'rank':REP[s]['rank'],'score':REP[s]['score'],'repeat_total':REP[s]['repeat_total'],'repeat_worked':REP[s]['repeat_worked'],'repeat_dates':REP[s]['repeat_dates'],
      'repeats':f"{REP[s]['repeat_worked']}/{REP[s]['repeat_total']}"+(': '+', '.join(REP[s]['repeat_dates']) if REP[s]['repeat_dates'] else ''),
      'near_high':REP[s]['near_high'],'news_proxy':REP[s]['news_proxy'],'news_tag':NEWS.get(s,{}).get('tag','unchecked'),'news_reason':NEWS.get(s,{}).get('reason'),
      'news_headline':NEWS.get(s,{}).get('headline'),'news_url':NEWS.get(s,{}).get('url'),'news_source':NEWS.get(s,{}).get('source'),'news_published':NEWS.get(s,{}).get('published')})
R['setups']=rows
R['sizing']={'account_eur':ACCT,'risk_per_trade_eur':round(CFG.risk_pct/100*ACCT),'max_position_eur':round(CFG.max_position_pct/100*ACCT),'max_invested_eur':round(CFG.max_invested_pct/100*ACCT),
  'max_open_risk_eur':round(CFG.max_open_risk_pct/100*ACCT),'light_multiplier':RL.LIGHT_SIZE[light],'max_positions':RL.max_positions(light,CFG),
  'invest_cap_pct':RL.invest_cap_pct(light,CFG),'invest_cap_eur':round(RL.invest_cap_pct(light,CFG)/100*ACCT),'red_invested_pct':CFG.red_invested_pct,'red_mode':CFG.red_mode,'red_rule_text':RL.red_rule_text(CFG),'share_decimals':CFG.share_decimals,
  'strong':[r['ticker'] for r in rows if r['flag']],'entry_rule':E_LIVE,'dip_rule':E_DIP,
  'exit_style':CFG.exit_style,'breakeven_pct':CFG.breakeven_pct,'time_stop_days':CFG.time_stop_days,'exits_text':RL.describe_exits(CFG)}
# ---- sectors: heat map and top names per sector (all 11)
lq=tab[tab.liquid].copy(); cc_=I['C'][lq.index]
lq['w1']=(cc_.iloc[-1]/cc_.iloc[-6]-1)*100; lq['m1']=(cc_.iloc[-1]/cc_.iloc[-22]-1)*100; lq['above50']=lq.close>lq.sma50
lq['relaxed']=lq['p_relaxed trend']; lq['setup']=lq['sig_'+E_LIVE]
wk=S[E_LIVE].iloc[-5:].sum()
secs=[]
for sname,g in lq.groupby('sector'):
    if sname=='n/a': continue
    secs.append({'sector':sname,'names':len(g),'w1_pct':round(g.w1.median(),1),'m1_pct':round(g.m1.median(),1),'above_50d_pct':round(g.above50.mean()*100),
                 'in_uptrend_pct':round(g.relaxed.mean()*100),'setups_today':int(g.setup.sum()),'setups_5d':int(wk.reindex(g.index).fillna(0).sum())})
R['sectors']=sorted(secs,key=lambda x:-x['m1_pct'])
sw={}
for sname,g in lq[lq.relaxed].groupby('sector'):
    if sname=='n/a': continue
    sw[sname]=[{'ticker':s,'close':float(r.close),'factor':float(r.factor),'rsi':float(r.rsi),'m6_pct':float(r.m6_pct),'setup':bool(r.setup),'w1_pct':round(float(r.w1),1)} for s,r in g.sort_values('factor',ascending=False).head(3).iterrows()]
R['sector_watch']=sw
# ---- watchlist (portfolio.yml)
wv={}
for w in P.get('watchlist',[]):
    s=w['ticker']
    if s not in tab.index: wv[s]={'ticker':s,'note':'no data'}; continue
    t=tab.loc[s]; eb=earn_soon(s); sig=bool(t['sig_'+E_LIVE] or (light=='RED' and t['sig_'+E_DIP]))
    valid=bool(sig and not eb and FINAL); st=RL.entry_stop(float(t.close),float(t.atr),CFG)
    why=[k for k,v in [('no entry signal today',not sig),(f'earnings <={CFG.earnings_block_tdays} trading days',eb),('intraday: pending close',not FINAL)] if v]
    eur=RL.base_size_eur(ACCT,float(t.close),st,light,CFG)
    wv[s]={**R52(I['C'][s].dropna()),'ticker':s,'close':float(t.close),'valid_entry':valid,'blocked_by':', '.join(why) or None,'entry':float(t.close),'stop':round(st,2),'eur':round(eur),'shares':RL.shares_for(eur,U2E,float(t.close),CFG),
           'factor':float(t.factor),'rsi':float(t.rsi),'earnings':earn(s)[0],'phase':cyc.get(s,{}).get('phase'),'note':w.get('note'),'in_uptrend':bool(t['p_relaxed trend'])}
R['watchlist']=wv
# ---- trade tracker, tax set-aside, mistakes log (trades.yml)
TR=yaml.safe_load(open(f"{ROOT}/trades.yml")) if os.path.exists(f"{ROOT}/trades.yml") else {}
closed=TR.get('closed') or []; yr_=str(data_date.year); gains=0.0; tl=[]
for t in closed:
    pnl=float(t['sell_eur'])-float(t['buy_eur'])-float(t.get('fees_eur',0)); tl.append({**t,'pnl_eur':round(pnl,2)})
    if str(t.get('sell_date',''))[:4]==yr_: gains+=pnl
carry=float(TR.get('loss_carry_forward_eur',0) or 0); taxable=max(0.0,gains-carry)
tax=0.30*min(taxable,30000)+0.34*max(0,taxable-30000)
R['tracker']={'year':yr_,'closed_trades':tl,'realised_eur':round(gains,2),'loss_carry_forward_eur':carry,'tax_set_aside_eur':round(tax,2),'mistakes':TR.get('mistakes') or []}
# ---- backtest summary (computed offline by backtest/backtest.py; not re-run here to keep runs cheap)
BTF=f"{ROOT}/results/backtest.json"; BT=json.load(open(BTF)) if os.path.exists(BTF) else {}
# chosen_metrics = the live rules as set in portfolio.yml (fixed EUR 10,000 sizing); grid_pick = the walk-forward grid winner
R['backtest']={k:BT.get(k) for k in ('chosen','periods','benchmarks','chosen_metrics','grid_pick','passes','fails','caveats','generated','sizing')} if BT else None
# ---- alerts (built here; sending is a separate CI step, never from this script)
state_f=f"{ROOT}/data/state.json"; st0=json.load(open(state_f)) if os.path.exists(state_f) else {}
today=R['data_date']; sent=st0.get('alerted',{}); sent={k:v for k,v in sent.items() if v>=str((data_date-pd.Timedelta(days=10)).date())}
al=[]
def add(key,msg,prio,once='day'):
    if once=='day' and sent.get(key)==today: return
    if once=='ever' and key in sent: return
    al.append({'key':key,'msg':msg,'priority':prio}); sent[key]=today
pl=st0.get('light')
if FINAL and pl and pl!=light and light in ('RED','GREEN'): add(f'light:{light}',f'Traffic light {pl} -> {light}','high')
for s,h in hv.items():
    for e in h.get('events',[]):
        if e['date']!=today: continue
        if e['why'].startswith('book'):
            if FINAL: add(f"book:{s}:{e['why']}",f"{label(s)} {e['why']}: consider selling {e['sell_fraction']*100:.0f}% (close {h['close']}); stop now {h['stop']}",'normal',once='ever')
        elif e['pending']: add(f"pend:{s}",f"{label(s)} intraday {h['close']} would trigger {e['why']} - pending the close, check after 23:00",'high')
        else: add(f"exit:{s}",f"{label(s)} closed {h['close']}: {e['why']} - review the exit in IBKR",'critical')
    if h.get('earn_tdays') is not None and h['earn_tdays']<=CFG.earnings_block_tdays: add(f'earn:{s}',f"{label(s)} earnings {h['earnings']} in {h['earn_tdays']} trading days"+(f" (trail tightened to {CFG.tight_k} ATR)" if CFG.exit_style!='baseline' else ''),'normal')
lt_prev=st0.get('lt200',{}); lt_now={}
for s,h in lv.items():
    if h.get('lt200') is None: continue
    if not FINAL: continue          # never judge the long-term rule on an unfinished bar
    lt_now[s]=h['lt200']; p_=lt_prev.get(s)
    if p_=='above' and h['lt200']=='below': add(f'lt200dn:{s}',f"{label(s)} closed {h['close']} below its 200-day average {h['sma200']:.2f} (long-term rule) - review in IBKR",'critical',once='none')
    elif p_=='below' and h['lt200']=='above': add(f'lt200up:{s}',f"{label(s)} closed {h['close']} back above its 200-day average {h['sma200']:.2f} (info)",'normal',once='none')
for s,w in wv.items():
    if w.get('valid_entry'): add(f'watch:{s}',f"Watchlist {label(s)} entry signal ~{w['entry']:.2f}, ATR stop {w['stop']}, size ~EUR {w['eur']}",'high')
def ntag(r):
    if r.get('news_tag') in (None,'unchecked'): return ' · news unchecked'
    return f" · news {r['news_tag']}"+(f": {r['news_headline']} ({r['news_source']}) {r['news_url']}" if r.get('news_headline') else '')
if MKT.get('warning'): add('market:news',"Market warning: "+'; '.join(MKT.get('reasons') or [])+(f" {MKT['headline']} ({MKT['source']}) {MKT['url']}" if MKT.get('headline') else ''),'high')
for r in rows:
    if r['status'].startswith('BLOCKED: bad news') and r['flag']=='STRONG': add(f"badnews:{r['ticker']}",f"#{r['rank']} {label(r['ticker'])} STRONG setup blocked: {r['status'][9:]}{ntag(r)}",'normal')
    if r['flag']=='STRONG' and r['status'] in ('OK','PENDING close'):
        add(f"strong:{r['ticker']}",f"#{r['rank']} STRONG {light}: {label(r['ticker'])} ({r['rule']}) entry ~{r['entry']} stop {r['stop']} size EUR {r['eur']} = {r['shares']:g} sh"+(' (PENDING close)' if r['status']!='OK' else '')+f" ({', '.join(r['agree'])}; repeats worked {r['repeats'].split(':')[0]}){ntag(r)}",'high')
    elif r['status']=='OK' and len(r['agree'])>=2: add(f"setup:{r['ticker']}",f"#{r['rank']} Setup {label(r['ticker'])} ({r['rule']}) entry ~{r['entry']} stop {r['stop']} size EUR {r['eur']} = {r['shares']:g} sh ({', '.join(r['agree'])}){ntag(r)}",'normal')
if R['light']['QQQ_1d_pct']<=-3: add('bigmove:qqq',f"{label('QQQ')} {R['light']['QQQ_1d_pct']}% today",'high')
if (vix_now or 0)>30: add('bigmove:vix',f"VIX {vix_now:.1f}"+(f": trails tightened to {CFG.tight_k} ATR" if CFG.exit_style!='baseline' else ': wide swings, gaps can jump the stop'),'high')
hel_hour=pd.Timestamp.now(tz='Europe/Helsinki').hour; quiet=hel_hour>=23 or hel_hour<7
send=[a for a in al if (not quiet) or a['priority']=='critical']
order={'critical':0,'high':1,'normal':2}; send=sorted(send,key=lambda a:(order[a['priority']],not a['key'].startswith('strong:')))
merged=" | ".join(a['msg'] for a in send[:3])
R['alerts']={'generated':now(),'slot':R['slot'],'bar_final':FINAL,'quiet_hours_now':quiet,'merged_message':merged or None,'priority':send[0]['priority'] if send else None,
  'held_for_quiet_hours':[a['msg'] for a in al if a not in send],'dropped_over_cap':[a['msg'] for a in send[3:]],'items':al}
json.dump(R['alerts'],open(f"{ROOT}/alerts.json","w"),indent=1)
json.dump({'light':light if FINAL else st0.get('light',light),'date':today,'alerted':sent,'lt200':{**lt_prev,**lt_now}},open(state_f,"w"))
# ---- why cards (computed data only)
BT_T=BT.get('per_ticker',{}) if BT else {}
def f2(x): return None if x is None or (isinstance(x,float) and np.isnan(x)) else round(float(x),2)
def conditions(t):
    if t not in tab.index: return None
    r=tab.loc[t]; c=f2(r.close); a200=f2(r.sma200); a50=f2(r.sma50); h52=f2(r.hi52); rk=f2(r.m6rank)
    cn=lambda name,val,ok:{'name':name,'value':val,'pass':None if ok is None else bool(ok)}
    hi20=f2(I['C'][t].iloc[-21:-1].max()); low3=f2(I['C'][t].iloc[-4:-1].min()); dip=None if not (hi20 and low3) else round((1-low3/hi20)*100,1)
    hh,ll=f2(I['H'][t].iloc[-1]),f2(I['L'][t].iloc[-1]); pos=None if not (hh and ll and hh>ll) else round((c-ll)/(hh-ll)*100)
    T=[cn('Price above 200-day',f"{c} vs {a200}",None if a200 is None else c>a200),cn('50-day above 200-day',f"{a50} vs {a200}",None if a200 is None else a50>a200),
       cn(f'Within {CFG.trend_max_below_high_pct:g}% of 52-week high' if CFG.trend_max_below_high_pct is not None else '52-week high (condition off, shown only)',f"{(c/h52-1)*100:+.1f}% from {h52}" if h52 else None,
          None if (not h52 or CFG.trend_max_below_high_pct is None) else c>=(1-CFG.trend_max_below_high_pct/100)*h52),
       cn('6-month return in top 50% of universe',f"percentile {rk*100:.0f}" if rk is not None else None,None if rk is None else rk>=0.5),
       cn(f'Liquid (> ${CFG.min_price:g}, > ${CFG.min_dollar_volume/1e6:g}M/day)',f"${c}, ${r.dvol_m}M/day",bool(r.liquid))]
    En=[cn('Dip from 20-day high (B: 3-8%, C: 8-15%)',f"{dip}% (low of last 3 closes vs 20-day high {hi20})" if dip is not None else None,None if dip is None else 3<=dip<=15),
        cn('Bounce day: up close in the upper half of the range',f"close {c}, range {ll}-{hh}, at {pos}%" if pos is not None else None,bool(r['p_bounce day'])),
        cn('B also needs: low touched the 20/50-day and close above 50-day',f"{c} vs 50-day {a50}",bool(r['p_mild dip 3-8%'] and c>a50)),
        cn('RSI(2) < 10 yesterday (filter variant)',None,bool(r['p_RSI(2)<10 yesterday'])),cn('RSI(14) < 40 yesterday (filter variant)',None,bool(r['p_RSI(14)<40 yesterday']))]
    info=[{'name':'Baseline strict template + 20-day pullback (rule A)','value':'signal today' if r.sig_A else 'no signal'},{'name':'ATR(14)','value':f"{r.atr:.2f} ({r.atr/c*100:.1f}% of price)"},
          {'name':'RSI(14)','value':f"{r.rsi:.0f}"}]
    return {'trend':T,'entry':En,'info':info}
mon=data_date.month
def month_seas(t):
    try:
        m=px[t].Close.dropna().resample('ME').last().pct_change().dropna(); m=m[m.index.month==mon]
        if len(m)<3: return None
        return {'avg_pct':round(m.mean()*100,2),'hit_pct':round((m>0).mean()*100,0),'years':len(m)}
    except Exception: return None
def tag_light(): return {'GREEN':'supports','YELLOW':'neutral','RED':'against'}[light]
def tag_seas(s_):
    if not s_: return 'neutral'
    return 'supports' if s_['avg_pct']>0 and s_['hit_pct']>=55 else ('against' if s_['avg_pct']<0 and s_['hit_pct']<45 else 'neutral')
def tag_phase(p): return 'supports' if p in ('early up','late up') else ('against' if p in ('topping','down') else 'neutral')
def lt200_history(t):
    x=px[t].Close.dropna(); m=x.rolling(200).mean(); below=(x<m)&m.notna()
    cross=np.where((below & ~below.shift(1,fill_value=False)).values)[0]; xv=x.values; bv=below.values; out=[]
    for i in cross[:-1] if len(cross) and bv[-1] else cross:
        j=next((k for k in range(i+1,len(bv)) if not bv[k]),None); r60=xv[i+60]/xv[i]-1 if i+60<len(xv) else None
        out.append(((j-i) if j else None, r60))
    if len(out)<5: return {'n':len(out),'enough':False,'since':str(x.index[0].date())}
    d_=[a for a,_ in out if a is not None]; r_=[b for _,b in out if b is not None]
    return {'n':len(out),'enough':True,'median_days_below':int(np.median(d_)) if d_ else None,'avg_60d_return_pct':round(np.mean(r_)*100,1) if r_ else None,
            'pct_60d_positive':round(np.mean(np.array(r_)>0)*100,0) if r_ else None,'since':str(x.index[0].date())}
WHY={}; SETUP_STRONG={r['ticker']:bool(r['flag']) for r in rows}
for t in list(dict.fromkeys([r['ticker'] for r in rows]+list(wv)+list(hv)+list(lv))):
    if t not in px: continue
    ph=cyc.get(t) or phase(px[t].Close); cyc.setdefault(t,{**ph,'fft_days':fft_cycle(px[t].Close)})
    ms=month_seas(t); kind='holding' if t in hv else ('long_term' if t in lv else ('watchlist' if t in wv else 'setup'))
    w={'ticker':t,'kind':kind,'conditions':conditions(t),'track_ticker':BT_T.get(t,{'n':0,'enough':False}),'track_universe':(BT.get('chosen_metrics') or {}).get('full') if BT else None,
       'context':[{'factor':f'Market traffic light {light}','tag':tag_light()},
                  {'factor':(f"{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][mon-1]} seasonality: avg {ms['avg_pct']:+.2f}%, up {ms['hit_pct']:.0f}% of {ms['years']} years") if ms else 'Month seasonality: not enough history','tag':tag_seas(ms)},
                  {'factor':f"Cycle phase: {ph.get('phase','n/a')} ({ph.get('days','?')} days; FFT ~{cyc[t].get('fft_days') or 'n/a'} trading days)",'tag':tag_phase(ph.get('phase'))}]}
    if t in hv: w['holding']={k:hv[t].get(k) for k in ('rule','close','cost_usd','pnl_pct','stop','trail','target','stop_mode','status','to_stop_pct','to_target_pct','days_held','next_profit')}
    if t in lv: w['holding']={k:lv[t].get(k) for k in ('rule','close','sma200','vs_200d_pct','status')}; w['track_rule']=lt200_history(t)
    ttp=t in tab.index and bool(tab.loc[t,'liquid'] and tab.loc[t,'p_relaxed trend']); sig=t in tab.index and bool(tab.loc[t,'sig_'+E_LIVE])   # the rule's own trend result (an 'off' condition shows n/a)
    tr=w['track_ticker']; trs=(f"the rules traded {label(t)} {tr['n']} times in the 10-year backtest, winning {tr['win_rate_pct']}% (avg {tr['avg_return_pct']:+.1f}%)" if tr.get('enough') else f"{label(t)} has too few backtest trades ({tr.get('n',0)}) to judge")
    if kind=='holding': summ=f"{label(t)} is {hv[t]['pnl_pct']:+.1f}% vs cost; stop {hv[t]['stop']} ({hv[t]['stop_mode']}); status: {hv[t]['status']}."
    elif kind=='long_term': summ=f"{label(t)} is held under the long-term rule ({lv[t]['vs_200d_pct']:+.1f}% vs its 200-day); no swing stop applies."
    else:
        gate=(RL.red_rule_text(CFG).replace('RED:','the RED light allows',1)+(' and this one is STRONG' if SETUP_STRONG.get(t) else '')) if light=='RED' else f"the {light} light allows entries"
        summ=f"{label(t)} {'passes' if ttp else 'fails'} the trend filter and {'has' if sig else 'has no'} entry signal ({E_LIVE}) today{'' if FINAL else ' (pending close)'}; {gate}; {trs}."
    w['summary']=summ; WHY[t]=w
R['why']=WHY
# ---- charts
plt.rcParams.update({'figure.dpi':110,'font.size':9})
fig,ax=plt.subplots(2,1,figsize=(7,6),sharex=True)
for a,s in zip(ax,['QQQ','SPY']):
    x=C[s].iloc[-250:]; a.plot(x,label=label(s),color='k',lw=1.2); a.plot(sma(C[s],50).iloc[-250:],label='50d',color='tab:orange'); a.plot(sma(C[s],20).iloc[-250:],label='20d',color='tab:blue',lw=.8); a.plot(sma(C[s],200).iloc[-250:],label='200d',color='tab:red',lw=.8); a.legend(loc='upper left'); a.grid(alpha=.3)
ax[0].set_title(f"Traffic light: {light}  (data {R['data_date']}{'' if FINAL else ', intraday'})",color={'GREEN':'green','YELLOW':'#b8860b','RED':'red'}[light],fontweight='bold')
fig.tight_layout(); fig.savefig(f"{ROOT}/dashboard/market.png"); plt.close(fig)
fig,a=plt.subplots(figsize=(7,3)); w_=.4; m=np.arange(1,13)
a.bar(m-w_/2,SE['SPY'].avg_pct.reindex(m),w_,label=label('SPY')); a.bar(m+w_/2,SE['QQQ'].avg_pct.reindex(m),w_,label=label('QQQ')); a.set_xticks(m); a.set_xticklabels(list('JFMAMJJASOND')); a.axhline(0,color='k',lw=.5)
a.set_title('Average return by month, full history (%)'); a.legend(); fig.tight_layout(); fig.savefig(f"{ROOT}/dashboard/seasonality.png"); plt.close(fig)
import matplotlib.dates as _md
def chart(tks,fn):
    tks=[t for t in tks if t in C][:4]
    if not tks: return
    fig,axs=plt.subplots(len(tks),1,figsize=(7,2.4*len(tks)),squeeze=False)
    for a,s in zip(axs.flat,tks):
        x=C[s].dropna().iloc[-250:]; a.plot(x,color='k',lw=1)
        if len(x)>=50: a.plot(sma(C[s].dropna(),50).iloc[-250:],color='tab:orange',lw=.8)
        if len(x)>=200: a.plot(sma(C[s].dropna(),200).iloc[-250:],color='tab:red',lw=.8)
        h=hv.get(s)
        if h and h.get('stop'): a.axhline(h['stop'],color='tab:red',ls='--',lw=.8); 
        if h and h.get('target'): a.axhline(h['target'],color='tab:green',ls='--',lw=.8)
        a.set_title(label(s),fontsize=9); a.tick_params(labelsize=7); a.xaxis.set_major_locator(_md.AutoDateLocator(minticks=2,maxticks=4)); a.xaxis.set_major_formatter(_md.ConciseDateFormatter(a.xaxis.get_major_locator())); a.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(f"{ROOT}/dashboard/{fn}"); plt.close(fig)
chart(list(hv)+watch,'holdings.png'); chart(list(lv),'longterm.png')
# ---- heartbeat: last run and when the next one is due (the dashboard warns if it is missed)
def next_run(after):
    sch=nyse.schedule(start_date=after.tz_convert('America/New_York').date(),end_date=(after+pd.Timedelta(days=10)).date())
    for _,row in sch.iterrows():
        for nm,t in (('premarket',row.market_open-pd.Timedelta(minutes=60)),('intraday',min(row.market_open+pd.Timedelta(minutes=180),row.market_close-pd.Timedelta(minutes=30)))):
            if t>after+pd.Timedelta(minutes=20): return nm,t
    return None,None
nm,nt=next_run(NOW)
R['runtime_s']=round(time.time()-t0)
hb={'last_run':now(),'last_run_utc':NOW.isoformat(),'slot':R['slot'],'status':'ok','data_date':R['data_date'],'bar_final':FINAL,'next_slot':nm,'next_run_utc':nt.isoformat() if nt is not None else None}
R['heartbeat']=hb
json.dump(R,open(f"{ROOT}/results.json","w"),indent=1,default=str)
for f in (f"{ROOT}/data/heartbeat.json",f"{ROOT}/dashboard/heartbeat.json"): json.dump(hb,open(f,"w"))
log(f"analyze done in {R['runtime_s']}s")

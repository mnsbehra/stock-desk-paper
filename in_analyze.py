"""India market analysis (RULES.md 10): the same swing rules as s2_analyze.py on the Nifty universe (india.py), with the
market light from the Nifty 50 index, sizes from the fixed EUR 10,000 converted to INR at the ECB rate (whole shares),
the news check on Indian financial publishers, and India holdings (portfolio.yml > india.holdings) on the same exits.
WATCH ONLY while india.watch_only is true: setups are ranked and sized for reference, never alerted.
Writes data/in/results.json and dashboard/market_in.png. Nothing here places orders."""
import glob, json, os, time, warnings, xml.etree.ElementTree as ET
import numpy as np, pandas as pd, requests, yaml, yfinance as yf, pandas_market_calendars as mcal
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from common import log, now, ROOT
import india as IN, news as NW, rules as RL
warnings.filterwarnings("ignore"); t0=time.time(); D=f"{ROOT}/data/in"; os.makedirs(f"{ROOT}/dashboard",exist_ok=True)
P=yaml.safe_load(open(f"{ROOT}/portfolio.yml")); ICF=IN.cfg(P)
if not ICF.get('enabled',True): log('india: off'); raise SystemExit
def india_cfg(P,icf):
    """The live swing settings with the India-only differences: liquidity in INR and whole shares (RULES.md 10)."""
    c=RL.Cfg.from_yaml(P); c.min_price=float(icf['min_price_inr']); c.min_dollar_volume=float(icf['min_traded_value_inr']); c.share_decimals=int(icf['share_decimals']); return c
CFG=india_cfg(P,ICF); ACCT=CFG.account_eur; WATCH=bool(ICF.get('watch_only',True))
log("india analyze start")
uni=pd.read_csv(f"{D}/universe.csv"); sector=dict(zip(uni.Symbol,uni.Sector.fillna('n/a')))
NM=json.load(open(f"{D}/names.json")) if os.path.exists(f"{D}/names.json") else {}
nm=lambda t: NM.get(t) or IN.nse(t)
lab=lambda t: f"{IN.nse(t)} ({NM[t]})" if t in NM else IN.nse(t)
px={}
for f in glob.glob(f"{D}/*.parquet"):
    s=os.path.basename(f)[:-8].replace('_','^'); d=pd.read_parquet(f); d.index=pd.to_datetime(d.index).tz_localize(None).normalize(); px[s]=d[~d.index.duplicated(keep='last')]
qi=px[IN.BENCH].Close.dropna().index[-600:]
def frame(col,ff): x=pd.DataFrame({s:d[col] for s,d in px.items()}).reindex(qi); return x.ffill(limit=3) if ff else x
C=frame('Close',True); O=frame('Open',False); H=frame('High',False); L=frame('Low',False); V=frame('Volume',False)
data_date=qi[-1]
NOW=pd.Timestamp(os.environ['STOCKDESK_NOW_UTC'],tz='UTC') if os.environ.get('STOCKDESK_NOW_UTC') else pd.Timestamp.now(tz='UTC')
cal=mcal.get_calendar(IN.CAL); ss=cal.schedule(start_date=data_date,end_date=data_date)
FINAL=RL.bar_is_final(data_date,NOW,ss.market_close.iloc[0] if len(ss) else None)
R={'market':'IN','run_at':now(),'data_date':str(data_date.date()),'bar_final':FINAL,'slot':os.environ.get('RUN_SLOT','local'),'watch_only':WATCH,
   'universe':IN.describe(ICF['indices'],int((uni.Index!='Portfolio').sum())),'indices':ICF['indices'],
   'bar_note':(f'Prices are the finished NSE close of {data_date.date()}.') if FINAL else (f'The {data_date.date()} NSE bar is still trading: every new signal and exit is PENDING until the close (15:30 IST).')}
# ---- market light: Nifty 50 in both roles of the US light (RULES.md 10)
n=C[IN.BENCH].dropna(); sma=RL.sma
LS=RL.market_light(n,n); light=LS.iloc[-1]
vix=float(C[IN.VIX].dropna().iloc[-1]) if IN.VIX in C and C[IN.VIX].notna().any() else None
R['light']={'today':light,'prev_session':LS.iloc[-2],'NIFTY':round(n.iloc[-1],2),'NIFTY_sma50':round(sma(n,50).iloc[-1],2),'NIFTY_sma20':round(sma(n,20).iloc[-1],2),
            'NIFTY_1d_pct':round((n.iloc[-1]/n.iloc[-2]-1)*100,2),'INDIAVIX':round(vix,2) if vix else None,'pending':not FINAL}
log(f"india light {light}")
# ---- FX: ECB reference rate, INR per EUR
try:
    root=ET.fromstring(requests.get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",timeout=30).text)
    rates={e.get('currency'):float(e.get('rate')) for e in root.iter() if e.get('currency')}; fxdate=[e.get('time') for e in root.iter() if e.get('time')][0]; EURINR=rates['INR']
    json.dump({'EURINR':EURINR,'date':fxdate},open(f"{D}/fx.json","w"))
except Exception as ex:
    log(f"india ECB fail {ex}"); c_=json.load(open(f"{D}/fx.json")) if os.path.exists(f"{D}/fx.json") else {}; EURINR=c_.get('EURINR'); fxdate=c_.get('date')
R['fx']={'ecb_date':fxdate,'EUR_INR':round(EURINR,2) if EURINR else None,'account_inr':round(ACCT*EURINR) if EURINR else None}
E2I=1/EURINR if EURINR else None   # EUR per INR (RL.shares_for convention)
# ---- indicators and signals (index members only)
stocks=[s for s in uni.Symbol if s in C.columns and s not in (IN.BENCH,IN.VIX)]
IDX=pd.Series(uni.Index.astype(str).ne('Portfolio').values,index=uni.Symbol).groupby(level=0).any()
W=400; MEM=pd.DataFrame(True,index=C.index[-W:],columns=stocks)&IDX.reindex(stocks,fill_value=False).to_numpy(dtype=bool)
I=RL.indicators(*(x[stocks].iloc[-W:] for x in (O,H,L,C,V)),member=MEM,cfg=CFG)
S,PARTS=RL.entry_signals(I,CFG); E_LIVE=CFG.entry; E_DIP=CFG.dip_entry
la=lambda k: I[k].iloc[-1]
tab=pd.DataFrame({'close':la('C').round(2),'factor':la('factor').round(1),'rsi':la('rsi14').round(1),'rsi2':la('rsi2').round(1),'atr':la('atr'),'sma50':la('s50'),'sma200':la('s200'),
  'hi52':la('hi52'),'liquid':la('liquid'),'sector':pd.Series(sector)}).reindex(stocks)
for k,v in S.items(): tab['sig_'+k]=v.iloc[-1].fillna(False).astype(bool)
for k,v in PARTS.items(): tab['p_'+k]=v.iloc[-1].fillna(False).astype(bool)
tab['factor_pct']=tab.factor.rank(pct=True); tab['factor_top20']=tab.factor_pct>=RL.STRONG_FACTOR_PCT
tab=tab.dropna(subset=['close'])
log(f"india screened {len(tab)} ({int(tab.liquid.sum())} liquid): "+", ".join(f"{k} {int(tab['sig_'+k].sum())}" for k in ('A','B','C','D')))
R['rule_counts']={k:{'today':int(S[k].iloc[-1].sum()),'last_5_sessions':int(S[k].iloc[-5:].values.sum())} for k in ('A','B','C','D')}
R52=lambda c: RL.range_52w(float(c.iloc[-1]),c.iloc[-252:].max(),c.iloc[-252:].min())
# ---- earnings (Yahoo calendar, cached per day)
tdays=list(cal.schedule(start_date=data_date,end_date=data_date+pd.Timedelta(days=30)).index.normalize())
EF=f"{D}/earnings.json"; TODAY=str(pd.Timestamp.now().date()); EA={}
try: EC=json.load(open(EF))
except Exception: EC={}
def earn(s):
    if s in EA: return EA[s]
    c=EC.get(s)
    if not (c and c.get('fetched')==TODAY):
        try:
            k=yf.Ticker(s).calendar; e=k.get('Earnings Date') if isinstance(k,dict) else None
            c=EC[s]={'date':str(pd.Timestamp(e[0]).date()) if e else None,'fetched':TODAY}; json.dump(EC,open(EF,'w'),indent=0,sort_keys=True)
        except Exception: c=c or {'date':None}
    d=c.get('date'); r=(d,sum(1 for t in tdays if data_date<t<=pd.Timestamp(d))) if d else (None,None)
    EA[s]=r; return r
def earn_soon(s): k=earn(s)[1]; return k is not None and k<=CFG.earnings_block_tdays
def agree(s):
    r=tab.loc[s]; out=[k for k in ('A','B','C') if r['sig_'+k]]
    if r.factor_top20: out.append('factor top 20%')
    if r.rsi2<10 or r['p_RSI(2)<10 yesterday']: out.append('RSI(2) oversold')
    if r['p_RSI(14)<40 yesterday']: out.append('RSI(14) oversold')
    return out
# ---- India holdings (portfolio.yml > india.holdings; cost in INR): the same swing exits as the US book
lights_all=LS.reindex(qi).ffill(); vix_all=C[IN.VIX].reindex(qi).ffill() if IN.VIX in C else pd.Series(np.nan,index=qi)
hv={}; caps=[]
for h in ICF.get('holdings') or []:
    s=IN.yahoo(h['ticker'])
    if s not in px: hv[s]={'ticker':s,'status':'no price data'}; continue
    d=px[s].reindex(qi); c=d.Close.ffill(limit=3); atr=RL.atr(d.High,d.Low,c); r14=RL.rsi(c,14); cu=float(h['cost']); sh=float(h['shares']); c_now=float(c.iloc[-1]); pdte=h.get('purchase_date')
    if pdte:
        i0=min(int(np.searchsorted(qi.values,np.datetime64(pd.Timestamp(pdte)))),len(qi)-1); sl=slice(i0,None)
        p,ev=RL.replay(c.values[sl],atr.values[sl],r14.values[sl],sma(c,20).values[sl],sma(c,50).values[sl],list(lights_all.values[sl]),vix_all.values[sl],[False]*(len(qi)-i0-1)+[earn_soon(s)],cu,CFG,
                       init_atr=float(atr.iloc[i0]) if np.isfinite(atr.iloc[i0]) else None,keep_after_exit=True)
        days=p.days; exits=[(str(qi[i0+i].date()),w) for i,f,w in ev if not w.startswith('book')]
        status=(('PENDING close: ' if not FINAL else 'EXIT signal: ')+f"{exits[-1][1]} ({exits[-1][0]})") if exits and exits[-1][0]==R['data_date'] else (f"hold · earlier exit signal not taken: {exits[-1][1]} on {exits[-1][0]}" if exits else 'hold')
    else:
        st=RL.entry_stop(cu,float(atr.iloc[-1]),CFG); p=RL.Position(entry=cu,init_stop=st,stop=st,high=max(cu,c_now)); days=None; status='hold (purchase_date missing: trail high and time stop cannot be checked)'
    nxt=RL.next_profit_level(p,CFG)
    hv[s]={**R52(c.dropna()),'ticker':s,'shares':sh,'cost_inr':round(cu,2),'close':round(c_now,2),'pnl_pct':round((c_now/cu-1)*100,1),'value_inr':round(sh*c_now),'value_eur':round(sh*c_now*E2I) if E2I else None,
           'stop':round(p.stop,2),'to_stop_pct':round((p.stop/c_now-1)*100,1),'next_profit':nxt,'days_held':days,'status':status,'earnings':earn(s)[0]}
    if E2I: caps.append({'ticker':s,'sector':sector.get(s,'n/a'),'value_eur':sh*c_now*E2I,'risk_eur':max(0.0,cu-p.stop)*sh*E2I})
R['holdings']=hv
# ---- REPEAT history, filters, ranking (RULES.md 4.1, 4.2)
sig_all=tab[(tab['sig_'+E_LIVE])|((light=='RED')&tab['sig_'+E_DIP])]
hi20_=I['C'].shift(1).rolling(20,min_periods=20).max(); dts=I['C'].index; REP={}; RK=[]
for s in sig_all.index:
    r=tab.loc[s]; rl=E_LIVE if r['sig_'+E_LIVE] else E_DIP; sg=S[rl][s].fillna(False).to_numpy(dtype=bool); tl=len(sg)-1
    res_,wk_=RL.setup_outcomes(sg,I['O'][s].to_numpy(float),I['H'][s].to_numpy(float),I['L'][s].to_numpy(float),hi20_[s].to_numpy(float),I['atr'][s].to_numpy(float),CFG)
    tot,nw,lst=RL.repeat_stats(sg,res_,wk_,tl,CFG)
    strong_=RL.is_strong(bool(r['sig_'+E_LIVE]),agree(s),False,CFG) and not earn_soon(s)
    fb=f"repeat filter ({nw} of {tot} earlier setups worked, need {CFG.repeat_min_worked})" if CFG.repeat_filter and not RL.passes_repeat(nw,CFG) else None
    REP[s]={'strong':strong_,'repeat_total':tot,'repeat_worked':nw,'repeat_dates':[f"{dts[i].date()} {'worked' if w else 'failed'}" for i,w in lst],'filter_block':fb,
            'score':round(RL.rank_score(strong_,nw,tot,float(r.factor),float(r.close),float(r.hi52)),1)}
    RK.append({'ticker':s,'score':REP[s]['score'],'filter_block':fb,'strong':strong_})
RK=RL.rank_order(RK)
# ---- news check (RULES.md 4.3 classifier; Indian publishers, RULES.md 10)
NEWS={}; MKT={'warning':False}; NCUT=None
if CFG.news_filter and RK:
    try:
        sess=cal.valid_days(start_date=data_date-pd.Timedelta(days=20),end_date=data_date)
        NCUT=pd.Timestamp(sess[-CFG.news_lookback_tdays].date()).tz_localize(IN.TZ).tz_convert('UTC').to_pydatetime()
        top=[x['ticker'] for x in RK[:CFG.news_check_top]]
        got=NW.cached_fetch(top+['NIFTY'],f"{D}/news_cache.json",TODAY,workers=3,fetch=lambda t:NW.fetch_ticker_in(t,'Nifty' if t=='NIFTY' else nm(t),days=7))
        als={t:NW.aliases(IN.nse(t),nm(t)) for t in top}
        for t in top:
            it,ok=got[t]
            NEWS[t]=dict(NW.summarize(it,IN.nse(t),als[t],NCUT,[(IN.nse(o),als[o]) for o in top if o!=t]) if ok else {'tag':'unchecked','reason':'news feed unavailable'},sources=ok)
        MKT=NW.market_check(got['NIFTY'][0],NW.market_cutoff(),R['light']['NIFTY_1d_pct'],None,vix)
        k_=len(top); RKc=RL.rank_order([RL.apply_news(x,NEWS.get(x['ticker']),CFG) for x in RK[:k_]]); rest=RK[k_:]
        for i,x in enumerate(rest): x['rank']=k_+i+1
        RK=RKc+rest
        for x in RKc: REP[x['ticker']].update(score=x['score'],filter_block=x.get('filter_block'))
        log(f"india news: {sum(v['tag']=='bad' for v in NEWS.values())} bad, {sum(v['tag']=='negative' for v in NEWS.values())} negative, {sum(v['tag']=='positive' for v in NEWS.values())} positive, {sum(v['tag']=='unchecked' for v in NEWS.values())} unchecked of {k_}")
    except Exception as ex: log(f"india news check skipped: {ex}")
R['news']={'enabled':CFG.news_filter,'since_utc':NCUT.strftime('%Y-%m-%d %H:%M UTC') if NCUT else None,'lookback_tdays':CFG.news_lookback_tdays,'penalty':CFG.news_penalty,'bonus':CFG.news_bonus,
           'sources':'Google News RSS search, kept only for '+', '.join(NW.IN_DOMAINS),'market':MKT}
for x in RK: REP[x['ticker']]['rank']=x['rank']
# ---- sizing in EUR -> INR, whole shares; allocation against the India holdings only (the US book is separate)
cand=tab.loc[[x['ticker'] for x in RK[:25]]]
cands=[]
for s,r in cand.iterrows():
    st=RL.entry_stop(r.close,r.atr,CFG)
    cands.append({'ticker':s,'sector':r.sector,'entry':float(r.close),'stop':st,'dip':bool(tab.loc[s,'sig_'+E_DIP]) if light=='RED' else (E_LIVE in RL.DIP_ENTRIES),'strong':REP[s]['strong'],
                  'earn_block':earn_soon(s),'pending':not FINAL,'rank':REP[s]['rank'],'score':REP[s]['score'],'filter_block':REP[s]['filter_block']})
alloc={a['ticker']:a for a in RL.allocate(cands,caps,light,ACCT,CFG)}
rows=[]
for c_ in sorted(cands,key=lambda c:c['rank']):
    s=c_['ticker']; r=tab.loc[s]; a=alloc[s]; e=c_['entry']; st=c_['stop']
    eur=a['size_eur'] or RL.base_size_eur(ACCT,e,st,light,CFG); sh=RL.shares_for(eur,E2I,e,CFG) if E2I else 0.0; nws=NEWS.get(s,{})
    status=a['status']
    if WATCH: status='WATCH ONLY'+('' if status=='OK' else f" · {status}")
    if sh==0 and E2I and a['status'] in ('OK','PENDING close'): status+=' · 0 whole shares at this size'
    rows.append({**R52(I['C'][s].dropna()),'flag':'STRONG' if c_['strong'] else None,'ticker':s,'name':nm(s),'sector':r.sector,'rule':E_LIVE if r['sig_'+E_LIVE] else E_DIP,'entry':round(e,2),'stop':round(st,2),
      'stop_pct':round((st/e-1)*100,1),'first_profit':(lambda x:round(x,2) if x else None)(RL.first_profit(e,st,CFG)),'shares':sh,'inr':round(sh*e),'eur':round(sh*e*E2I) if E2I else None,
      'risk_eur':round(sh*(e-st)*E2I) if E2I else None,'factor':float(r.factor),'earnings':earn(s)[0],'status':status,'agree':agree(s),'rank':REP[s]['rank'],'score':REP[s]['score'],
      'repeats':f"{REP[s]['repeat_worked']}/{REP[s]['repeat_total']}",'news_tag':nws.get('tag','unchecked'),'news_reason':nws.get('reason'),'news_headline':nws.get('headline'),
      'news_url':nws.get('url'),'news_source':nws.get('source'),'news_published':nws.get('published')})
R['setups']=rows; R['signals_today']=len(RK)
R['sizing']={'account_eur':ACCT,'account_inr':R['fx']['account_inr'],'light_multiplier':RL.LIGHT_SIZE[light],'max_positions':RL.max_positions(light,CFG),'invest_cap_pct':RL.invest_cap_pct(light,CFG),
             'red_rule_text':RL.red_rule_text(CFG),'share_decimals':CFG.share_decimals,'exits_text':RL.describe_exits(CFG),'min_price_inr':CFG.min_price,'min_traded_value_inr':CFG.min_dollar_volume,
             'formula':RL.RANK_FORMULA,'repeat_text':RL.repeat_text(CFG)}
# ---- sectors
lq=tab[tab.liquid].copy(); cc=I['C'][lq.index]
lq['w1']=(cc.iloc[-1]/cc.iloc[-6]-1)*100; lq['m1']=(cc.iloc[-1]/cc.iloc[-22]-1)*100
wk=S[E_LIVE].iloc[-5:].sum()
R['sectors']=sorted([{'sector':k,'names':len(g),'w1_pct':round(g.w1.median(),1),'m1_pct':round(g.m1.median(),1),'above_50d_pct':round((g.close>g.sma50).mean()*100),
                      'in_uptrend_pct':round(g['p_relaxed trend'].mean()*100),'setups_today':int(g['sig_'+E_LIVE].sum()),'setups_5d':int(wk.reindex(g.index).fillna(0).sum())} for k,g in lq.groupby('sector')],key=lambda x:-x['m1_pct'])
# ---- chart
plt.rcParams.update({'figure.dpi':110,'font.size':9})
fig,a=plt.subplots(figsize=(7,3.4)); x=n.iloc[-250:]
a.plot(x,color='k',lw=1.2,label='Nifty 50'); a.plot(sma(n,50).iloc[-250:],color='tab:orange',label='50d'); a.plot(sma(n,20).iloc[-250:],color='tab:blue',lw=.8,label='20d'); a.plot(sma(n,200).iloc[-250:],color='tab:red',lw=.8,label='200d')
a.legend(loc='upper left'); a.grid(alpha=.3); a.set_title(f"India light: {light}  (data {R['data_date']}{'' if FINAL else ', intraday'})",color={'GREEN':'green','YELLOW':'#b8860b','RED':'red'}[light],fontweight='bold')
fig.tight_layout(); fig.savefig(f"{ROOT}/dashboard/market_in.png"); plt.close(fig)
R['runtime_s']=round(time.time()-t0)
R['heartbeat']={'last_run':now(),'last_run_utc':NOW.isoformat(),'slot':R['slot'],'data_date':R['data_date'],'bar_final':FINAL}
json.dump(R,open(f"{D}/results.json","w"),indent=1,default=str)
log(f"india analyze done in {R['runtime_s']}s: light {light}, {len(RK)} signals, top: "+", ".join(f"#{r['rank']} {IN.nse(r['ticker'])}" for r in rows[:5]))

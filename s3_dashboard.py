"""Static mobile dashboard: dashboard/index.html (owner) and dashboard/guest/index.html (no holdings, share counts,
cost basis, P&L or sizes). Tabs: Swing, Long-term (owner only; the guest page shows no holding at all), Recovery (watch only, recovery.py; guest without held names), Most traded / Analyst upside / Breakout watch (screens_view.py, guest without held names), Backtest, Market. Guest page is leak-checked before writing."""
import json, html, os, shutil
from common import log, ROOT, label, name, tlink, to_end, after, sector_code, sector_legend
import guest_view as GV
import recovery as RC
import india_view as IV
import analysts as AN
import screens_view as SV
import india as INM
R=json.load(open(f"{ROOT}/results.json")); A=json.load(open(f"{ROOT}/alerts.json"))
NE=json.load(open(f"{ROOT}/data/edgar.json")) if os.path.exists(f"{ROOT}/data/edgar.json") else {}
DL=json.load(open(f"{ROOT}/data/download.json")) if os.path.exists(f"{ROOT}/data/download.json") else {'ok':0,'fail':[]}
RCV=json.load(open(f"{ROOT}/data/recovery.json")) if os.path.exists(f"{ROOT}/data/recovery.json") else None   # recovery.py (watch only)
AV=AN.load(ROOT)   # analyst consensus, display only (analysts.py)
SCR=json.load(open(f"{ROOT}/data/screens.json")) if os.path.exists(f"{ROOT}/data/screens.json") else {}   # screens.py (display only)
RI,RCI,BTI=IV.load(ROOT)   # India (RULES.md 10): in_analyze.py, recovery.py --market IN, backtest/india_bt.py
hb=R.get('heartbeat') or json.load(open(f"{ROOT}/data/heartbeat.json"))
e=html.escape; L=R['light']; col={'GREEN':'#1a7f37','YELLOW':'#b8860b','RED':'#c62828'}[L['today']]; FINAL=R.get('bar_final',True)
SZ=R['sizing']; fx=R['fx']
def fmt(v):
    if v is None: return '–'
    if isinstance(v,bool): return 'yes' if v else 'no'
    if isinstance(v,float): return f"{v:,.2f}"
    if isinstance(v,int): return f"{v:,}"
    if isinstance(v,list): return ', '.join(map(str,v))
    if isinstance(v,dict): return v.get('name','') and f"{v['name']} @ {v['price']}"
    return str(v)
def table(rows,cols,hdr=None,cellstyle=None,market=None):
    if not rows: return "<p class=note>None.</p>"
    h="".join(f"<th{' class=stk' if c=='ticker' else ''}>{e(hdr[i] if hdr else c)}</th>" for i,c in enumerate(cols))   # stk: sticky ticker column
    def td(c,r):
        v=r.get(c); st=cellstyle(c,v) if cellstyle else ''
        txt='–' if v is None else (label(v) if c=='ticker' else (f"{v:g}" if c=='shares' and isinstance(v,(int,float)) else fmt(v)))
        if c=='sector' and v: return f"<td{st} title='{e(str(v))}'>{e(sector_code(v))}</td>"   # 2-letter code, full name on hover
        if c=='ticker': return f"<td class=stk{st}>{tlink(v,txt,market) if v is not None else e(txt)}</td>"
        return f"<td{st}>{e(txt)}</td>"
    b="".join("<tr>"+"".join(td(c,r) for c in cols)+"</tr>" for r in rows)
    lg=f"<div class=note>Sectors: {e(sector_legend(r.get('sector') for r in rows))}</div>" if 'sector' in cols else ''
    return f"<div class=tw><table><tr>{h}</tr>{b}</table></div>{lg}"
def heat(c,v):
    if c not in ('w1_pct','m1_pct','above_50d_pct','in_uptrend_pct') or v is None: return ''
    x=(v-50)/50 if c in ('above_50d_pct','in_uptrend_pct') else v/(4 if c=='w1_pct' else 10)
    x=max(-1,min(1,x)); return f" style='background:{'rgba(26,127,55,%.2f)'%(abs(x)*.55) if x>0 else 'rgba(198,40,40,%.2f)'%(abs(x)*.55)}'"
TAGC={'supports':'ok','against':'no','neutral':'nt'}
def news_for(t):
    li=[f"<li><a href='{e(i['url'])}'>{e(i['form'])}: {e(i['title'])}</a> <span class=src>SEC EDGAR · {e(i['date'])}</span></li>" for i in NE.get('items',{}).get(t,[])]
    return "<ul>"+"".join(li)+"</ul>" if li else "<p class=note>No recent SEC filings found (headlines for ranked setups are in the news list above).</p>"
def trk(s_,what):
    if not s_: return ''
    if not s_.get('enough'): return f"<li>{e(what)}: not enough history ({s_.get('n',0)} trades)</li>"
    return f"<li>{e(what)}: {s_['n']} trades, win rate {s_['win_rate_pct']}%, avg {s_['avg_return_pct']:+.1f}% per trade</li>"
SETUP={r['ticker']:r for r in R['setups']}
def card(t,guest):
    w=R.get('why',{}).get(t)
    if not w: return ''
    rows=""; cd=w.get('conditions')
    if cd:
        for sec,title in (('trend','Trend filter'),('entry','Entry: dip and bounce')):
            rows+=f"<tr><th colspan=3>{title}</th></tr>"+"".join(f"<tr><td>{e(x['name'])}</td><td>{e(str(x['value'])) if x['value'] is not None else 'n/a'}</td><td class={'ok' if x['pass'] else ('no' if x['pass'] is False else 'nt')}>{'pass' if x['pass'] else ('fail' if x['pass'] is False else 'n/a')}</td></tr>" for x in cd[sec])
        rows+="".join(f"<tr><td>{e(x['name'])}</td><td colspan=2>{e(str(x['value'])) if x['value'] is not None else 'n/a'}</td></tr>" for x in cd['info'])
    hold=""
    if w.get('holding') and not guest:
        h=w['holding']
        if h['rule']=='long_term_200dma': hold=f"<p><b>Rule:</b> long-term, alert only when the close crosses below the 200-day. Close {h['close']}, 200-day {h['sma200']} ({h['vs_200d_pct']:+.1f}%). {e(h['status'])}.</p>"
        else: hold=f"<p><b>Rule:</b> swing. Cost {h['cost_usd']}, close {h['close']} ({h['pnl_pct']:+.1f}%), stop {h['stop']} ({e(h['stop_mode'])}), next profit level {e(fmt(h.get('next_profit')) or '–')}, day {h.get('days_held') if h.get('days_held') is not None else '?'} of the time stop. Status: {e(h['status'])}.</p>"
    bb=""
    s=SETUP.get(t)
    if s: bb=f"<p><b>Bull:</b> {e('; '.join(s['bull']))}<br><b>Bear:</b> {e('; '.join(s['bear']))}<br><b>Rules that agree:</b> {e(', '.join(s['agree']) or 'only the entry rule')}</p>"
    tr="<ul>"+trk(w.get('track_ticker'),f"The rules on {label(t)} in the 10-year backtest")+("".join([f"<li>The live rules across the universe (10 years): {w['track_universe']['trades']} trades, win rate {w['track_universe']['win_rate']:.1f}%, expectancy {w['track_universe']['expectancy']:+.2f}% per trade</li>"]) if w.get('track_universe') else '')
    if w.get('track_rule') and not guest:
        r=w['track_rule']
        tr+=(f"<li>Closes below the 200-day on {e(label(t))} (since {r['since']}): {r['n']} crosses, median {r['median_days_below']} trading days below, 60 days later avg {r['avg_60d_return_pct']:+.1f}% and positive {r['pct_60d_positive']:.0f}% of the time</li>" if r.get('enough') else f"<li>200-day crosses: not enough history ({r['n']})</li>")
    tr+="</ul>"
    ctx="<ul>"+"".join(f"<li>{e(x['factor'])} <span class='tag {TAGC[x['tag']]}'>{x['tag']}</span></li>" for x in w['context'])+"</ul>"
    return f"""<details class=why><summary>Why: {e(label(t))}</summary>
<h4>1. Rule</h4>{hold}{bb}{('<div class=tw><table>'+rows+'</table></div>') if rows else ''}
<h4>2. Track record</h4>{tr}<p class=note>From the backtest (results/backtest.md): daily closes, next-day open fills, costs included; survivorship caveats apply.</p>
<h4>3. Context</h4>{ctx}
<h4>4. News</h4>{news_for(t)}
<p><b>{e(w['summary'])}</b> Guidance only, not advice.</p></details>"""
GUEST_STATUS=lambda s: s if s.startswith(('PENDING','BLOCKED: earnings','BLOCKED: RED light','BLOCKED: repeat filter','BLOCKED: within','BLOCKED: bad news','BLOCKED: news-driven')) else 'signal'   # caps and limits depend on holdings: hidden
# Owner page only: "Refresh now" starts a stock-desk run through functions/api/refresh.js and reloads when it is deployed.
LOGOUT="""<a class=lo href=/logout onclick="try{var x=new XMLHttpRequest();x.open('GET','/logout',true,'logout','logout');x.onloadend=function(){location.href='/logout'};x.send();return false}catch(_){return true}">Log out</a>"""
GUEST_LOGIN="""<a class=lo href=/login rel=nofollow>Owner login</a>"""   # public guest page (no login); /login asks for the owner password
REFRESH="""<button id=rf class=lo style="margin-right:6px;cursor:pointer">Refresh now</button><div class=note id=rfs style="display:none;float:right;clear:right;margin:4px 0"></div>
<script>(function(){var b=document.getElementById('rf'),s=document.getElementById('rfs'),t0=0,id=null,tm=null;
function say(m,err){s.style.display='block';s.style.color=err?'#c62828':'#555';s.innerHTML=m}
function el(){var x=Math.max(0,Math.round((Date.now()-t0)/1000));return Math.floor(x/60)+'m '+('0'+x%60).slice(-2)+'s'}
function done(m,err){clearInterval(tm);b.disabled=false;b.textContent='Refresh now';say(m,err)}
function poll(){fetch('/api/refresh'+(id?'?id='+id:''),{cache:'no-store'}).then(function(r){return r.json()}).then(function(j){var r=j.run;
 if(!r){say('Waiting for GitHub to start the run... '+el());return}
 if(!id){if(Date.parse(r.created_at)<t0-60000){say('Waiting for GitHub to start the run... '+el());return}id=r.id}
 if(r.status!=='completed'){say('Running ('+r.status.replace('_',' ')+')... '+el());return}
 if(r.conclusion==='success'){done('Done in '+el()+'. Reloading...');setTimeout(function(){location.href='/?r='+Date.now()},8000)}
 else done('Run '+r.conclusion+'. <a href="'+r.html_url+'" target=_blank rel=noopener>Open the log</a>',true)}).catch(function(){say('Running... '+el()+' (status check failed, retrying)')})}
function track(i,t){t0=t||Date.now();id=i||null;b.disabled=true;b.textContent='Running...';say('Starting...');poll();tm=setInterval(poll,15000)}
b.onclick=function(){b.disabled=true;fetch('/api/refresh',{method:'POST',headers:{'X-Refresh':'1'}}).then(function(r){return r.json().then(function(j){return[r.status,j]})}).then(function(a){var c=a[0],j=a[1];
 if(c===202)track(j.id);else if(c===409&&j.run)track(j.run.id,Date.parse(j.run.created_at));
 else{b.disabled=false;say(j.message||('Error '+c),true)}}).catch(function(){b.disabled=false;say('Could not reach the refresh service.',true)})};})();</script>"""

GUEST_REFRESH="""<button id=rf class=lo style="margin-right:6px;cursor:pointer">Refresh now</button><div class=note id=rfs style="display:none;float:right;clear:right;margin:4px 0"></div>
<script>(function(){var b=document.getElementById('rf'),s=document.getElementById('rfs');
function say(m,err){s.style.display='block';s.style.color=err?'#c62828':'#555';s.textContent=m}
b.onclick=function(){b.disabled=true;say('Starting...');fetch('/api/refresh',{method:'POST',headers:{'X-Refresh':'1'},credentials:'same-origin'}).then(function(r){return r.json().then(function(j){return[r.status,j]})}).then(function(a){var c=a[0],j=a[1];
 if(c===202){b.textContent='Started';say(j.message||'Started, the page updates in about 4 minutes.');setTimeout(function(){location.href='/guest/?r='+Date.now()},270000)}
 else{b.disabled=false;say(j.message||('Error '+c),c!==409)}}).catch(function(){b.disabled=false;say('Could not reach the refresh service.',true)})};})();</script>"""   # public page: POST only, 15-minute shared cooldown (functions/api/refresh.js)
TABIN_CSS=("input[name=tabin]{display:none} input[name=tabin]+label{display:inline-block;padding:8px 14px;margin:0 4px 0 0;border:1px solid #ccc;border-bottom:none;"
           "border-radius:10px 10px 0 0;background:#eee;cursor:pointer;font-weight:600} input[name=tabin]:checked+label{background:#fff} ")
def build(guest):
    """The page with the US | India switch at the top: US (default) = every existing tab unchanged; India = india_view.py."""
    p=_build(guest); i,j=p.index('<!--US-START-->'),p.index('<!--US-END-->')
    in_held={INM.yahoo(t) for t in ((RI or {}).get('holdings') or {})}
    india=IV.render(RI,RCI,BTI,guest,table,os.path.exists(f"{ROOT}/dashboard/market_in.png"),an=AV,
                    screens=SV.tabs(SCR.get('IN'),AV,'IN',guest,in_held,table,disp=INM.nse))
    p=p[:i]+IV.market_switch(p[i+len('<!--US-START-->'):j],india)+p[j+len('<!--US-END-->'):]
    return p.replace('</style></head>',IV.SWITCH_CSS+TABIN_CSS+'</style></head>',1)
def _build(guest):
    HOLD=set(R['holdings'])|set(R.get('long_term',{})) if guest else set()
    setups=GV.ranked([dict(r,agree=', '.join(r['agree'])) for r in R['setups'] if r['ticker'] not in HOLD])   # guest: renumbered after removing held names
    if guest: setups=[dict(r,status=GUEST_STATUS(r['status'])) for r in setups]
    setups=[dict(r,news=GV.news_cell(r),analysts=AN.cell(AV,r['ticker'])) for r in setups]
    scol=["ticker","sector","rule","entry","stop","stop_pct","first_profit","agree","earnings","status"] if guest else ["ticker","sector","rule","entry","stop","stop_pct","eur","shares","risk_eur","first_profit","agree","earnings","status"]
    shdr=["ticker","sector","rule","entry","stop","stop %","first profit","rules agreeing","earnings","status"] if guest else ["ticker","sector","rule","entry","stop","stop %","size €","shares","risk €","first profit","rules agreeing","earnings","status"]
    scol=['rank_label','flag']+scol[:3]+['repeats']+scol[3:-1]+['news','status']; shdr=['rank','']+shdr[:3]+['repeats worked/counted (6 months)']+shdr[3:-1]+['news (last %d trading days)'%R.get('news',{}).get('lookback_tdays',3),'status']
    i=scol.index('first_profit')+1; scol[i:i]=['hi52','lo52','below_hi_pct','above_lo_pct','analysts']; shdr[i:i]=['52-wk high','52-wk low','% below high','% above low','analysts']   # 52-week range beside the first profit target
    scol,shdr=to_end(scol,shdr)   # rule, then repeats, last (owner, 9 Dec 2026)
    scol,shdr=after(scol,shdr,'sector',('analysts','news'))   # analysts and news next to the sector (owner, 9 Dec 2026)
    NWS=R.get('news',{}); HOLDS=(R['holdings'],R.get('long_term',{}))
    news_html=(f"<h3>News on the ranked setups</h3><div class=note>Sources: {e(NWS.get('sources',''))}; opinion and promo headlines ignored. "
               f"Bad news (guidance cut, downgrade, probe, restatement, CEO/CFO exit, share offering, FDA rejection, recall, bankruptcy, customer loss, hack, delisting) blocks the setup and the capital goes to the next rank; "
               f"negative news -{NWS.get('penalty',30):g} points, positive +{NWS.get('bonus',10):g}. Window since {e(str(NWS.get('since_utc')))}. Keyword rules, so read the headline yourself.</div>"
               +GV.news_list(setups,guest,*HOLDS,name,label,link=lambda t:tlink(t,label(t)))) if NWS.get('enabled') else ''
    mkt_banner=GV.market_banner(NWS.get('market'),guest,*HOLDS,name)
    rank_note=f"<div class=note><b>Ranked best first</b> (#1 = best buy; capital goes in this order). {e(R.get('ranking',{}).get('formula',''))} {e(R.get('ranking',{}).get('repeat_text',''))}</div>"
    watch=[dict(w,analysts=AN.cell(AV,w['ticker'])) for w in R.get('watchlist',{}).values() if w['ticker'] not in HOLD]
    wcol=["ticker","close","hi52","lo52","below_hi_pct","above_lo_pct","analysts","in_uptrend","valid_entry","blocked_by","stop","factor","rsi","earnings","phase"]+([] if guest else ["eur","shares"])
    secw=[{'sector':s,**x,'analysts':AN.cell(AV,x['ticker'])} for s,lst in R.get('sector_watch',{}).items() for x in lst if x['ticker'] not in HOLD]
    rc=[{'rule':k,**v} for k,v in R.get('rule_counts',{}).items()]
    sw_cards="".join(card(r['ticker'],guest) for r in setups)+"".join(card(w['ticker'],guest) for w in watch)
    banner="" if FINAL else f"<div class=pend><b>Intraday run.</b> {e(R['bar_note'])} Entries and exits below are marked PENDING and are confirmed by the next run after the US close.</div>"
    verdict={'RED':f"<b>{e(SZ.get('red_rule_text','RED: only STRONG setups, half size, up to 50% of the fund invested'))}</b> (€{SZ.get('invest_cap_eur',5000):,}, holdings count).",'YELLOW':f"<b>Up to {SZ.get('max_positions')} positions at half size.</b>",'GREEN':f"<b>Up to {SZ.get('max_positions')} positions.</b>"}[L['today']]
    acct=f"<div class=note>Swing account €{SZ['account_eur']:,.0f} · risk €{SZ['risk_per_trade_eur']}/trade · max €{SZ['max_position_eur']:,}/position · max €{SZ['max_invested_eur']:,} invested · max €{SZ['max_open_risk_eur']} open risk · ECB {e(str(fx['ecb_date']))}: €1 = ${fx.get('EUR_USD')} · rules (RULES.md): entry {e(SZ['entry_rule'])}, RED mode {e(SZ.get('red_mode','strong'))}, exits {e(SZ['exit_style'])}. {e(SZ.get('exits_text',''))}</div>"
    book=""
    if not guest:
        b=R['swing_book']
        book=f"<div class=note>Swing book now: {b['positions']}{'/'+str(b['max_positions']) if b.get('max_positions') else ''} positions (cap now {b.get('invest_cap_pct',70):g}% invested), €{b['invested_eur']:,} invested ({b['invested_pct']}%), €{b['open_risk_eur']} open risk ({b['open_risk_pct']}%); room €{b['cash_room_eur']:,} and €{b['risk_room_eur']} risk. Caps count these holdings.</div>"
    hold_html=""
    if not guest:
        hr=[{**h,'next_profit':fmt(h.get('next_profit')) if h.get('next_profit') else None,'time':f"{h['days_held']}/{h['time_stop_day']}" if h.get('days_held') is not None else '?','analysts':AN.cell(AV,h['ticker'])} for h in R['holdings'].values()]
        hold_html=f"""<h2>Your swing holdings</h2>{table(hr,['ticker','shares','cost_usd','close','pnl_pct','pnl_eur','value_eur','stop','to_stop_pct','trail','next_profit','to_target_pct','hi52','lo52','below_hi_pct','above_lo_pct','analysts','time','earnings','status'],
          ['ticker','shares','cost $','close','P&L %','P&L €','value €','stop','to stop %','trail','next profit booking','to it %','52-wk high','52-wk low','% below high','% above low','analysts','days / time stop','earnings','status'])}
<div class=note>{e(SZ.get('exits_text',''))} {e(' '.join(h['fx_note'] for h in R['holdings'].values() if h.get('fx_note')))}</div>
{"".join(card(t,False) for t in R['holdings'])}<img src=holdings.png alt="holdings chart">"""
        T=R.get('tracker',{})
        hold_html+=f"""<h2>Trade tracker {e(T.get('year',''))}</h2><div class=note>Realised €{T.get('realised_eur',0):,.2f} · loss carry-forward €{T.get('loss_carry_forward_eur',0):,.0f} · <b>set aside for tax €{T.get('tax_set_aside_eur',0):,.2f}</b> (30%, 34% above €30k). Edit trades.yml.</div>
{table(T.get('closed_trades',[]),['ticker','buy_date','sell_date','buy_eur','sell_eur','fees_eur','pnl_eur','rule','note'])}<h3>Mistakes log</h3>{table(T.get('mistakes',[]),['date','ticker','what','lesson'])}"""
    ali="".join(f"<li>{e(a['msg'])} <span class=src>({e(a['priority'])})</span></li>" for a in A['items'])
    alerts_html="" if guest else f"<h2>Alerts this run</h2><div class=note>Merged message: {e(A.get('merged_message') or 'nothing to send')} · quiet hours: {A['quiet_hours_now']} · sent only by CI when NTFY_TOPIC is set</div><ul>{ali}</ul>"
    swing=f"""{banner}<div class=light><b>{L['today']}</b>{' (pending close)' if not FINAL else ''} — {e(label('QQQ'))} {L['QQQ']} vs 50-day {L['QQQ_sma50']} (20-day {L['QQQ_sma20']}); {e(label('SPY'))} {L['SPY']} vs 50-day {L['SPY_sma50']}; VIX {L['VIX']}.<br>Verdict: {verdict}</div>
{mkt_banner}{GV.strong_banner(setups,L['today'],guest,label,SZ.get('red_rule_text'),link=lambda t:tlink(t,label(t)))}<h2>Setups today, ranked</h2>{rank_note}{acct}{book}{table(setups,scol,shdr)}<div class=note>{e(AN.NOTE)}</div>{news_html}{'' if guest else '<div class=note>Shares are fractional (IBKR), rounded down to %d decimals.</div>'%SZ.get('share_decimals',3)}{sw_cards}
<h2>Sector heat map</h2>{table(R.get('sectors',[]),['sector','names','w1_pct','m1_pct','above_50d_pct','in_uptrend_pct','setups_today','setups_5d'],['sector','liquid names','1-week median %','1-month median %','% above 50-day','% in uptrend','setups today','setups last 5 days'],heat)}
<h2>Top names per sector (in uptrend, by factor score)</h2>{table(secw,['sector','ticker','analysts','close','factor','rsi','m6_pct','w1_pct','setup'],['sector','ticker','analysts','close','factor','RSI','6-month %','1-week %','setup today'])}<div class=note>{e(AN.NOTE)}</div>
<h2>Candidates per rule</h2>{table(rc,['rule','today','last_5_sessions','per_week_last_20'],['rule','today','last 5 sessions','per week (last 20 sessions)'])}<div class=note>A = baseline strict rules; B mild dip; C medium dip; D = B or C; _rsi2 / _rsi14 = with the oversold filter. Live: {e(SZ['entry_rule'])}.</div>
{hold_html}
<h2>Watchlist</h2>{table(watch,wcol,[{'hi52':'52-wk high','lo52':'52-wk low','below_hi_pct':'% below high','above_lo_pct':'% above low'}.get(c,c) for c in wcol])}{alerts_html}"""
    swing+=SV.summary(SCR,AV,guest,{'US':HOLD,'IN':{INM.yahoo(t) for t in ((RI or {}).get('holdings') or {})}},table,{'IN':INM.nse})   # top 5 per screen, near the bottom
    lt=""   # guest: no Long-term tab at all (owner, 9 Dec 2026)
    if not guest:
        lr=[dict(h,analysts=AN.cell(AV,h['ticker'])) for h in R.get('long_term',{}).values()]
        lt=f"""<h2>Long-term holdings</h2><div class=note>Separate from swing: no stops, targets or caps. Alert once on a close below the 200-day average (info once when back above). Judged on finished closes only.</div>
{table(lr,['ticker','shares','cost_usd','close','sma200','vs_200d_pct','analysts','value_eur','pnl_pct','pnl_eur_pct','earnings','status'],['ticker','shares','cost $','close','200-day','vs 200-day %','analysts','value €','P&L % (USD)','P&L % (EUR)','earnings','status'])}
{"".join(card(t,False) for t in R.get('long_term',{}))}<img src=longterm.png alt="long-term chart"><div class=note>{e(' '.join(h['fx_note'] for h in lr if h.get('fx_note')))}</div>"""
    bt=R.get('backtest') or {}
    if bt:
        ch=bt['chosen']; cm=bt['chosen_metrics']; bm=bt['benchmarks']
        gp=bt.get('grid_pick') or {}; gm=gp.get('metrics') or {}; MK=('cagr','max_dd','ret_dd','expectancy','win_rate','trades_per_month')
        rows=[{'what':f"live rules {p}",**{k:cm[p].get(k) for k in MK}} for p in ('in_sample','out_of_sample','full')]
        rows+=[{'what':f"grid pick {gp.get('entry')}/{gp.get('exit')}, old RED rule {p}",**{k:gm[p].get(k) for k in MK}} for p in ('in_sample','out_of_sample','full') if p in gm]
        rows+=[{'what':f"{k} {p}",**{x:bm[p][k].get(x) for x in ('cagr','max_dd','ret_dd')}} for p in ('in_sample','out_of_sample','full') for k in ('SPY','QQQ','VWCE')]
        rows=[{k:(round(v,2) if isinstance(v,float) else v) for k,v in r.items()} for r in rows]
        btab=f"""<h2>Backtest of the rules</h2><div class=note>Live rules: entry {e(ch['entry'])}, exits {e(ch['exit'])}, break-even +{ch['be']}%, time stop {ch['tstop']} days, ranking order{', repeat filter' if ch.get('repeat_filter') else ''}{', 52-week-high exclusion' if ch.get('near_high_exclude') else ''}{', news proxy' if ch.get('news_proxy_filter') else ''}; {e(SZ.get('red_rule_text','RED: only STRONG setups'))}; {e(bt.get('sizing') or 'fixed EUR 10,000 sizing')}. Passes all checks: <b>{'yes' if bt.get('passes') else 'no'}</b>. In-sample {e(' to '.join(bt['periods']['in_sample']))}, out-of-sample {e(' to '.join(bt['periods']['out_of_sample']))}. All in EUR.</div>
<div class=note>"Live rules" = what runs now; the equity chart shows them. "Grid pick, old RED rule" = the walk-forward grid winner with factor order and the old 2-dip-trade RED rule, for comparison.</div>
<img src=backtest.png alt="backtest equity">{table(rows,['what','cagr','max_dd','ret_dd','expectancy','win_rate','trades_per_month'],['','CAGR %','max DD %','CAGR / DD','expectancy %/trade','win %','trades/month'])}<div class=note>{e(bt.get('caveats',''))} Full table: results/backtest.md in the repo.</div>"""
    else: btab="<p class=note>No backtest results yet.</p>"
    _H=HOLD
    reg=[{'index':k,**b} for k in ['SPY','QQQ'] for b in R['regimes'][k]['bears']]
    cyc=[{'ticker':k,**v} for k,v in R['cycles'].items() if k not in _H]
    edg="".join(f"<li><a href='{e(i['url'])}'>{e(label(t))} {e(i['form'])}: {e(i['title'])}</a> <span class=src>SEC EDGAR · {e(i['date'])}</span></li>" for t,lst in NE.get('items',{}).items() if t not in _H for i in lst)
    mo={int(k):v for k,v in R['seasonality']['SPY'].items()}; dec=mo[12]
    market=f"""<img src=market.png alt="QQQ and SPY charts">{('<h2>Latest SEC filings</h2><ul>'+edg+'</ul>') if edg else ''}
<h2>Cycles</h2><div class=note>{e(label('SPY'))} now {R['regimes']['SPY']['current']['from_peak_pct']}% from its peak, {e(label('QQQ'))} {R['regimes']['QQQ']['current']['from_peak_pct']}%. Average bear (≥20% drop) took {R['regimes']['SPY']['avg_bear_days']} days on SPY and {R['regimes']['QQQ']['avg_bear_days']} on QQQ. December: SPY average {dec['avg_pct']}%, up in {int(dec['pos_pct'])}% of years. Midterm years average {R['election_cycle_SPY']['midterm']['avg_pct']}%, pre-election years {R['election_cycle_SPY']['pre-election']['avg_pct']}%. Cycles are used for ranking context only.</div>
{table(reg,['index','peak','trough','depth_pct','down_days','recovered','recovery_days'])}<img src=seasonality.png alt=seasonality>
{table(cyc,['ticker','phase','days','median_regime_days','fft_days','history_since'],['ticker','phase','days in phase','median phase length','FFT cycle (trading days)','history since'])}
<h2>Run stats</h2><div class=note>Slot {e(R.get('slot',''))}. Prices updated for {DL['ok']} tickers, failed: {e(', '.join(DL['fail'][:30])) or 'none'}. Analysis {R['runtime_s']}s.</div>"""
    held=set(R['holdings'])|set(R.get('long_term',{}))
    rcv=RC.render(RCV,guest,held,lambda h:GV.safe_text(h,R['holdings'],R.get('long_term',{}),name),an=AV)
    tabs=[('swing','Swing',swing)]+([] if guest else [('lt','Long-term',lt)])+[('rc','Recovery',rcv)]+SV.tabs(SCR.get('US'),AV,'US',guest,held,table)+[('bt','Backtest',btab),('mk','Market',market)]
    radios="".join(f"<input type=radio name=tab id=t_{k}{' checked' if i==0 else ''}><label for=t_{k}>{n}</label>" for i,(k,n,_) in enumerate(tabs))
    panes="".join(f"<section class=pane id=p_{k}>{c}</section>" for k,_,c in tabs)
    css_show=" ".join(f"#t_{k}:checked~#p_{k}{{display:block}}" for k,_,_ in tabs)
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<meta name=apple-mobile-web-app-capable content=yes><title>Stock desk{" (guest)" if guest else ""}</title><style>
body{{font:15px/1.45 -apple-system,system-ui,sans-serif;margin:0;padding:12px;max-width:960px;margin:auto;color:#222;background:#fafafa}}
a.tk{{color:#0b57d0;font-weight:600;text-decoration:none;white-space:nowrap}}a.tk:hover{{text-decoration:underline}}
.light{{background:{col};color:#fff;border-radius:12px;padding:14px;margin:8px 0}} .light b{{font-size:22px}} .pend{{background:#fff4ce;border:1px solid #e0c060;border-radius:10px;padding:10px;margin:8px 0}}
.strong{{background:#fff8e1;border:3px solid #f9a825;border-radius:12px;padding:12px;margin:10px 0;font-size:16px}} .strong>b{{font-size:20px;color:#e65100}}
.miss{{display:none;background:#fde2e1;border:1px solid #c62828;border-radius:10px;padding:10px;margin:8px 0}}
h2{{margin:22px 0 6px;font-size:18px;border-bottom:1px solid #ddd}} img{{width:100%;height:auto;border:1px solid #eee;border-radius:8px;background:#fff}}
.tw{{overflow:auto;max-height:80vh}} th{{position:sticky;top:0;z-index:2}} td.stk,th.stk{{position:sticky;left:0;z-index:1;background:#fff;box-shadow:inset -1px 0 #ccc}} th.stk{{z-index:3;background:#f0f0f0}} table{{border-collapse:collapse;font-size:13px;width:100%;background:#fff}} td,th{{border:1px solid #e3e3e3;padding:4px 6px;white-space:nowrap;text-align:left}} th{{background:#f0f0f0}}
.src{{color:#777;font-size:12px}} .tag{{font-size:11px;padding:1px 5px;border-radius:6px}} .ok{{background:#d7f5dd}} .no{{background:#fde2e1}} .note{{color:#555;font-size:13px}}
details.why{{background:#fff;border:1px solid #e3e3e3;border-radius:10px;margin:6px 0;padding:6px 10px}} details.why summary{{cursor:pointer;font-weight:600;padding:4px 0}} details.why h4{{margin:10px 0 4px;font-size:14px}} td.ok{{background:#d7f5dd}} td.no{{background:#fde2e1}} td.nt,.nt{{background:#eee}} details.why ul{{padding-left:18px;margin:4px 0}}
.lo{{float:right;margin-top:4px;padding:6px 12px;border:1px solid #ccc;border-radius:8px;background:#fff;color:#333;text-decoration:none;font-weight:600}} input[name=tab]{{display:none}} input[name=tab]+label{{display:inline-block;padding:8px 14px;margin:0 4px 0 0;border:1px solid #ccc;border-bottom:none;border-radius:10px 10px 0 0;background:#eee;cursor:pointer;font-weight:600}}
input[name=tab]:checked+label{{background:#fff}} .pane{{display:none;border-top:1px solid #ccc;padding-top:6px}} {css_show}
</style></head><body>
{GUEST_LOGIN if guest else LOGOUT}<h1 style="font-size:20px">Stock desk{" · guest view" if guest else ""}</h1>{GUEST_REFRESH if guest else REFRESH}
<!--US-START--><div class=note>Last run {e(hb['last_run'])} ({e(hb.get('slot',''))}) · prices to {e(R['data_date'])}{' (intraday)' if not FINAL else ' US close'} · next run due <span id=nr>{e(str(hb.get('next_run_utc')))}</span> · general guidance only, no orders</div>
<div class=miss id=miss><b>Run missed.</b> The scheduled run due <span id=due></span> has not updated this page. Start one from GitHub Actions (stock-desk, Run workflow) or check the Actions log.</div>
<script>(function(){{var n="{e(str(hb.get('next_run_utc') or ''))}";if(!n)return;var t=Date.parse(n);if(isNaN(t))return;var f=function(d){{return new Date(d).toLocaleString('en-GB',{{timeZone:'Europe/Helsinki',weekday:'short',hour:'2-digit',minute:'2-digit'}})+' Helsinki'}};
document.getElementById('nr').textContent=f(t);if(Date.now()>t+90*60000){{document.getElementById('due').textContent=f(t);document.getElementById('miss').style.display='block'}}}})();</script>
{radios}{panes}<!--US-END-->
</body></html>"""
open(f"{ROOT}/dashboard/index.html","w").write(build(False))
if os.path.exists(f"{ROOT}/results/equity.png"): shutil.copy(f"{ROOT}/results/equity.png",f"{ROOT}/dashboard/backtest.png")
G=f"{ROOT}/dashboard/guest"; shutil.rmtree(G,ignore_errors=True); os.makedirs(G)
for f in ("market.png","backtest.png","seasonality.png","market_in.png"):
    if os.path.exists(f"{ROOT}/dashboard/{f}"): shutil.copy(f"{ROOT}/dashboard/{f}",f"{G}/{f}")
gp=build(True)
_IH={IV.IN.nse(t):h for t,h in ((RI or {}).get('holdings') or {}).items()}; _INN={IV.IN.nse(t):h.get('name') for t,h in ((RI or {}).get('holdings') or {}).items()}
leaks=GV.leak_check(gp,{**R['holdings'],**_IH},R.get('long_term',{}),lambda t:name(t) or _INN.get(t))
if leaks: raise SystemExit(f"guest page leak check failed: {leaks}")
open(f"{G}/index.html","w").write(gp); log("dashboard written (full + guest), guest leak check passed"+(f"; recovery tab rows: {len(RCV['full'])} pass all 7, {len(RCV['near'])} near misses" if RCV else "; recovery tab: no data"))

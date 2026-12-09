"""India section of the dashboard (RULES.md 10): its own Swing / Holdings / Recovery / Backtest / Market tabs, shown when
the US | India switch is on India. Owner and guest; the guest form drops sizes, shares, risk and India holdings.
Pure rendering: s3_dashboard.py passes the data and its table() helper. Nothing here places orders."""
import html, json, os
import guest_view as GV
import india as IN
import recovery as RC
from common import tlink, to_end, after
import analysts as AN
e=html.escape
GUEST_OK=('PENDING','BLOCKED: earnings','BLOCKED: RED light','BLOCKED: repeat filter','BLOCKED: within','BLOCKED: bad news','BLOCKED: news-driven')
def guest_status(s):
    """'WATCH ONLY · <status>': keep only the parts that do not depend on holdings (caps and limits are hidden, as in the US view)."""
    parts=[p for p in str(s).split(' · ') if p]
    keep=[p for p in parts if p=='WATCH ONLY' or p.startswith(GUEST_OK)]
    return ' · '.join(keep) or 'signal'
def market_switch(us_html,in_html):
    """US | India switch (CSS radios, no script needed; the last choice is remembered in localStorage). US is the default."""
    return ("<input type=radio name=mkt id=m_us checked><label for=m_us>US</label><input type=radio name=mkt id=m_in><label for=m_in>India</label>"
            f"<div class=mkt id=mk_us>{us_html}</div><div class=mkt id=mk_in>{in_html}</div>"
            "<script>(function(){try{var k='stockdesk-mkt',v=localStorage.getItem(k);if(v==='in')document.getElementById('m_in').checked=true;"
            "['m_us','m_in'].forEach(function(i){document.getElementById(i).addEventListener('change',function(){localStorage.setItem(k,i.slice(2))})})}catch(_){}})();</script>")
SWITCH_CSS=("input[name=mkt]{display:none} input[name=mkt]+label{display:inline-block;padding:6px 16px;margin:6px 4px 8px 0;border:1px solid #333;border-radius:16px;"
            "cursor:pointer;font-weight:700;background:#fff} input[name=mkt]:checked+label{background:#222;color:#fff} .mkt{display:none} "
            "#m_us:checked~#mk_us,#m_in:checked~#mk_in{display:block} ")
def lab(t,names): n=names.get(t); return f"{IN.nse(t)} ({n})" if n else IN.nse(t)
def render(RI,RCI,BTI,guest,table,has_chart=True,an=None,screens=()):
    """RI: data/in/results.json; RCI: data/in/recovery.json; BTI: results/india_backtest.json (any may be None)."""
    if not RI: return "<h2>India</h2><p class=note>No India run yet. The next run fills this view.</p>"
    names={}; nsym=lambda t:IN.nse(t)
    L=RI['light']; S=RI['sizing']; fx=RI.get('fx',{}); hb=RI.get('heartbeat',{})
    col={'GREEN':'#1a7f37','YELLOW':'#b8860b','RED':'#c62828'}[L['today']]
    held={IN.nse(t) for t in RI.get('holdings',{})}
    rows=[]
    for r in RI['setups']:
        if guest and IN.nse(r['ticker']) in held: continue
        x=dict(r,ticker=nsym(r['ticker']),agree=', '.join(r['agree']),news=GV.news_cell(r),analysts=AN.cell(an,r['ticker'],'INR'))
        if guest: x['status']=guest_status(r['status'])
        rows.append(x)
    rows=GV.ranked(rows)
    cols=['rank_label','flag','ticker','name','sector','rule','repeats','entry','stop','stop_pct']+([] if guest else ['inr','eur','shares','risk_eur'])+['first_profit','hi52','lo52','below_hi_pct','above_lo_pct','analysts','agree','earnings','news','status']
    hdr=['rank','','ticker','company','sector','rule','repeats worked/counted (6 months)','entry ₹','stop ₹','stop %']+([] if guest else ['size ₹','size €','shares (whole)','risk €'])+['first profit ₹','52-wk high','52-wk low','% below high','% above low','analysts','rules agreeing','earnings','news (last %d trading days)'%RI['news'].get('lookback_tdays',3),'status']
    cols,hdr=to_end(cols,hdr)   # rule, then repeats, last
    cols,hdr=after(cols,hdr,'sector',('analysts','news'))   # analysts and news next to the sector
    watch=("<div class=pend><b>India is WATCH ONLY.</b> India stays watch only by the owner's decision (backtest: results/backtest.md, India market), so these setups are ranked and "
           "sized for reference only: no alerts, and they never count against the US book. "+("" if guest else "Check that your broker offers NSE stocks before acting on any of them. ")+"</div>") if RI.get('watch_only') else ''
    pend="" if RI['bar_final'] else f"<div class=pend><b>Intraday run.</b> {e(RI['bar_note'])}</div>"
    verdict={'RED':e(S['red_rule_text']),'YELLOW':f"Up to {S['max_positions']} positions at half size",'GREEN':f"Up to {S['max_positions']} positions"}[L['today']]
    acct=(f"<div class=note>Sized like the US book on the fixed €{S['account_eur']:,.0f} (= ₹{S['account_inr'] or 0:,} at the ECB rate of {e(str(fx.get('ecb_date')))}: €1 = ₹{fx.get('EUR_INR')}), "
          f"whole shares only (NSE has no fractions), liquidity: close above ₹{S['min_price_inr']:,.0f} and 20-day traded value above ₹{S['min_traded_value_inr']/1e7:,.0f} crore. "
          f"{e(S['formula'])} {e(S['repeat_text'])}</div>") if not guest else f"<div class=note>{e(S['formula'])} {e(S['repeat_text'])}</div>"
    NWS=RI['news']; HO=({IN.nse(t):v for t,v in RI.get('holdings',{}).items()},{})
    nm_of=lambda t:next((r.get('name') for r in RI['setups'] if IN.nse(r['ticker'])==t),None)
    news_html=(f"<h3>News on the ranked setups</h3><div class=note>Sources: {e(NWS.get('sources',''))}; opinion and promo headlines ignored. Bad news blocks the setup; negative -{NWS.get('penalty',30):g}, positive +{NWS.get('bonus',10):g}. Window since {e(str(NWS.get('since_utc')))}. Keyword rules, so read the headline yourself.</div>"
               +GV.news_list(rows,guest,*HO,nm_of,link=lambda t:tlink(t,market='IN'))) if NWS.get('enabled') else ''
    swing=(f"{watch}{pend}<div class=light style='background:{col}'><b>{L['today']}</b>{' (pending close)' if L.get('pending') else ''} — Nifty 50 {L['NIFTY']:,} vs 50-day {L['NIFTY_sma50']:,} (20-day {L['NIFTY_sma20']:,}); India VIX {L.get('INDIAVIX')}.<br>Verdict: <b>{verdict}</b></div>"
           f"{GV.market_banner(NWS.get('market'),guest,*HO,nm_of)}{GV.strong_banner(rows,L['today'],guest,lambda t:t,S['red_rule_text'],link=lambda t:tlink(t,market='IN')) if not RI.get('watch_only') else ''}"
           f"<h2>India setups today, ranked</h2>{acct}{table(rows,cols,hdr,market='IN')}<div class=note>{e(AN.NOTE)}</div><div class=note>{RI.get('signals_today',0)} rule signals today; the best 25 are shown. Exits: {e(S['exits_text'])}</div>{news_html}"
           f"<h2>Sector heat map</h2>{table(RI.get('sectors',[]),['sector','names','w1_pct','m1_pct','above_50d_pct','in_uptrend_pct','setups_today','setups_5d'],['sector','liquid names','1-week median %','1-month median %','% above 50-day','% in uptrend','setups today','setups last 5 days'])}")
    tabs=[('sw','Swing',swing)]
    if not guest:
        hr=[dict(h,ticker=IN.nse(t),analysts=AN.cell(an,t,'INR'),next_profit=(f"{h['next_profit']['name']} @ {h['next_profit']['price']}" if h.get('next_profit') else None)) for t,h in RI.get('holdings',{}).items()]
        tabs.append(('ho','Holdings',"<h2>India swing holdings</h2>"+(table(hr,['ticker','shares','cost_inr','close','pnl_pct','value_inr','value_eur','stop','to_stop_pct','next_profit','analysts','days_held','earnings','status'],
                     ['ticker','shares','cost ₹','close ₹','P&L %','value ₹','value €','stop ₹','to stop %','next profit booking','analysts','days held','earnings','status'],market='IN') if hr else
                     "<p class=note>No India holdings. Add them in portfolio.yml under india > holdings (ticker as the NSE symbol, shares, cost in ₹, purchase_date) to get the same stops and exits as the US book.</p>")))
    tabs.append(('rc','Recovery',RC.render(RCI,guest,set(RI.get('holdings',{})),an=an)))
    tabs+=list(screens or ())   # Most traded / Analyst upside / Breakout watch (screens_view.py)
    if BTI:
        PN={'in_sample':'First 7 years','out_of_sample':'Last 3 years','full':'Full 10 years'}
        br=[]
        for p in ('in_sample','out_of_sample','full'):
            a,b=BTI['periods'][p]; r=BTI['live'][p]; br.append({'what':f"India live rules, {PN[p]} ({a} to {b})",**{k:round(r[k],2) for k in ('cagr','max_dd','ret_dd','win_rate')},'trades':r['trades']})
            lm=((BTI.get('largemid250') or {}).get('live') or {}).get(p)
            if lm: br.append({'what':f"India, first 250-stock version (no smallcaps), {PN[p]}",**{k:round(lm[k],2) for k in ('cagr','max_dd','ret_dd','win_rate')},'trades':lm['trades']})
            u=(BTI.get('us_live') or {}).get(p)
            if u: br.append({'what':f"US live rules, {PN[p]}",**{k:round(u[k],2) for k in ('cagr','max_dd','ret_dd','win_rate')},'trades':u['trades']})
            nb=(BTI.get('bench') or {}).get(p,{}).get('^NSEI')
            if nb: br.append({'what':f"Nifty 50 in EUR (price only), {PN[p]}",**{k:round(nb[k],2) for k in ('cagr','max_dd','ret_dd')}})
        bt=(f"<h2>India backtest</h2><div class=note>The live rules, unchanged, on today's {e(RI.get('universe',''))}; fixed €10,000 in ₹ at the ECB rate, whole shares, costs 0.2% per order + 0.1% FX, the same periods as the US test. "
            f"Verdict: <b>WATCH ONLY</b> (owner's decision, whatever the backtest says){'; it beats the US live rules in both test periods' if BTI.get('beats_us_both') else ''}. Survivorship bias: only today's index members (no free point-in-time Nifty membership), so this flatters India.</div>"
            +table(br,['what','cagr','max_dd','ret_dd','trades','win_rate'],['','CAGR %','max DD %','CAGR / DD','trades','win %'])+"<div class=note>Full table and caveats: results/backtest.md (India market).</div>")
    else: bt="<p class=note>No India backtest results yet (python backtest/bt_data_in.py && python backtest/india_bt.py).</p>"
    tabs.append(('bt','Backtest',bt))
    tabs.append(('mk','Market',(f"<img src=market_in.png alt='Nifty 50 chart'>" if has_chart else '')+f"<div class=note>Light: RED when the Nifty 50 closes below its 50-day; GREEN when it is above its 50-day and its 20-day is above its 50-day; YELLOW otherwise (RULES.md 10).</div>"))
    radios="".join(f"<input type=radio name=tabin id=ti_{k}{' checked' if i==0 else ''}><label for=ti_{k}>{n}</label>" for i,(k,n,_) in enumerate(tabs))
    panes="".join(f"<section class=pane id=pi_{k}>{c}</section>" for k,_,c in tabs)
    css="<style>"+" ".join(f"#ti_{k}:checked~#pi_{k}{{display:block}}" for k,_,_ in tabs)+"</style>"
    head=(f"<div class=note>India (NSE) · {e(RI.get('universe',''))} · last run {e(hb.get('last_run',''))} ({e(hb.get('slot',''))}) · prices to {e(RI['data_date'])}{'' if RI['bar_final'] else ' (intraday)'} · "
          "runs ~10:15, ~13:15 and after the 15:30 close IST on NSE trading days, plus every US run · prices in ₹ · general guidance only, no orders</div>")
    return css+head+radios+panes
def load(root):
    j=lambda f:json.load(open(f)) if os.path.exists(f) else None
    return j(f"{root}/data/in/results.json"),j(f"{root}/data/in/recovery.json"),j(f"{root}/results/india_backtest.json")

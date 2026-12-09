"""News check (RULES.md 4.3): keyword classifier, company matching, window, block flowing through allocation, proxy, guest safety."""
import datetime as dt
import pandas as pd, pytest
import news as NW, rules as RL, guest_view as GV
CFG=RL.Cfg(); U=dt.timezone.utc
G=NW.aliases('GILD','Gilead Sciences'); A=NW.aliases('AMGN','Amgen')
def tag(h,t='GILD',n=G,others=()): r=NW.classify_headline(h,t,n,others); return r and r[0]

@pytest.mark.parametrize('h,want',[
    ("Gilead cuts full-year forecast as HIV sales slow",'bad'),
    ("Gilead downgraded to Neutral at JPMorgan",'bad'),
    ("Sell Gilead Stock, Says Deutsche Bank",'bad'),
    ("SEC opens probe into Gilead accounting",'bad'),
    ("Gilead to restate three years of results",'bad'),
    ("Gilead CEO steps down abruptly",'bad'),
    ("Gilead prices $2 billion public offering of common stock",'bad'),
    ("FDA rejects Gilead's lupus drug",'bad'),
    ("Gilead late-stage trial fails primary endpoint",'bad'),
    ("Gilead recalls batches of HIV pill",'bad'),
    ("Gilead hit by ransomware attack",'bad'),
    ("Gilead gets Nasdaq deficiency notice",'bad'),
    ("Gilead shares fall after earnings miss",'negative'),
    ("Barclays cuts Gilead price target",'negative'),
    ("Gilead upgraded to Buy at Goldman",'positive'),
    ("Gilead raises 2026 guidance",'positive'),
    ("Gilead announces $5 billion share repurchase program",'positive'),
    ("Gilead Wins Priority Review For HIV Treatment",'positive'),
    ("Gilead Maps Out 2027 Pipeline Milestones",'neutral'),
    ("Gilead issues non-dilutive notes",'neutral'),
    ("Gilead stock jumps 4% on heavy volume",'neutral'),       # a price jump alone earns no bonus
])
def test_classifier_cases(h,want): assert tag(h)==want

def test_only_the_company_clause_counts():
    h="Wells Fargo lifts Amgen, cuts Gilead: Here's why"
    assert tag(h)=='negative' and tag(h,'AMGN',A)=='positive'
    h="Target downgraded, Amgen upgraded: Wall Street's top analyst calls"
    assert tag(h,'AMGN',A)=='positive' and tag(h,'TGT',NW.aliases('TGT','Target Corporation'))=='bad'

def test_not_about_the_company_or_promo_is_ignored():
    assert tag("Merck downgraded to Sell")is None                       # another company
    assert tag("Is Gilead Sciences Stock Outperforming the Nasdaq?") is None
    assert tag("Rosen Law Firm announces investigation on behalf of Gilead investors") is None
    assert tag("Should You Buy Gilead Before Earnings") is None
    assert NW.mentions("GILD Gets FDA Priority Review",'GILD',G) and not NW.mentions("ALL STOCKS FALL",'ALL',[])

def test_8k_items():
    assert NW.classify_8k('4.02,9.01')[0]=='bad' and NW.classify_8k('2.06')[0]=='negative' and NW.classify_8k('2.02,9.01') is None

def test_summarize_window_and_worst_wins():
    now=dt.datetime(2026,12,4,20,tzinfo=U); cut=dt.datetime(2026,12,2,5,tzinfo=U)
    it=lambda t,_,h: {'title':t,'url':'https://finance.yahoo.com/x','source':'finance.yahoo.com','published':now-dt.timedelta(hours=h)}
    s=NW.summarize([it("Gilead upgraded to Buy",'',1),it("Gilead downgraded to Sell",'',100)],'GILD',G,cut)   # downgrade is older than the window
    assert s['tag']=='positive'
    s=NW.summarize([it("Gilead upgraded to Buy",'',1),it("Gilead downgraded to Sell",'',20)],'GILD',G,cut)
    assert s['tag']=='bad' and s['reason']=='analyst downgrade' and s['url'] and s['source']=='finance.yahoo.com'
    assert NW.summarize([],'GILD',G,cut)['tag']=='neutral'

def test_source_allow_list():
    xml="""<rss><channel><item><title>Gilead downgraded</title><link>https://www.tikr.com/blog/x</link><pubDate>Fri, 04 Dec 2026 18:50:32 +0000</pubDate></item>
    <item><title>Gilead downgraded</title><link>https://www.nasdaq.com/articles/x</link><pubDate>Fri, 04 Dec 2026 18:50:32 +0000</pubDate>
    <dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">Zacks Equity Research</dc:creator></item>
    <item><title>Gilead upgraded</title><link>https://www.reuters.com/x</link><pubDate>Fri, 04 Dec 2026 18:50:32 +0000</pubDate></item></channel></rss>"""
    r=NW.parse_rss(xml); assert [x['source'] for x in r]==['reuters.com']

def test_bad_news_blocks_and_capital_moves_to_next_rank():
    base=[{'ticker':'X','score':150.0,'strong':True},{'ticker':'Y','score':140.0,'strong':True},{'ticker':'Z','score':130.0,'strong':True}]
    news={'X':{'tag':'bad','reason':'analyst downgrade'},'Y':{'tag':'negative','reason':'shares fall'},'Z':{'tag':'positive','reason':'buyback'}}
    rk=RL.rank_order([RL.apply_news(c,news[c['ticker']],CFG) for c in base])
    assert [c['ticker'] for c in rk]==['Z','Y','X'] and rk[1]['score']==110.0 and rk[0]['score']==140.0
    cands=[dict(c,sector=s,entry=100.0,stop=94.0,dip=True) for c,s in zip(rk,('A','B','C'))]
    res={r['ticker']:r for r in RL.allocate(cands,[],'RED',10000,CFG)}
    assert res['X']['status']=='BLOCKED: bad news: analyst downgrade' and res['X']['size_eur']==0
    assert res['Z']['status']=='OK' and res['Y']['status']=='OK'

def test_news_off_or_unchecked_changes_nothing():
    c={'ticker':'X','score':150.0}
    assert RL.apply_news(c,{'tag':'unchecked'},CFG)['score']==150.0 and not RL.apply_news(c,{'tag':'unchecked'},CFG).get('filter_block')
    off=RL.Cfg(news_filter=False); assert not RL.apply_news(c,{'tag':'bad','reason':'x'},off).get('filter_block')

def test_market_check():
    cut=dt.datetime(2026,12,2,tzinfo=U); p=dt.datetime(2026,12,4,tzinfo=U)
    it=lambda t:{'title':t,'url':'https://www.cnbc.com/x','source':'cnbc.com','published':p}
    assert NW.market_check([it("Fed announces emergency rate cut")],cut)['warning']
    assert NW.market_check([it("Stocks tumble as tech sell-off deepens")],cut)['warning']
    assert not NW.market_check([it("Stocks edge higher before payrolls")],cut)['warning']
    assert NW.market_check([],cut,q1d=-3.0)['warning'] and not NW.market_check([],cut,q1d=-1.0,vix=20)['warning']

def test_news_proxy_flags_gap_or_volume_in_prior_days():
    idx=pd.RangeIndex(70); C=pd.DataFrame({'a':100.0,'b':100.0},index=idx); O=C.copy(); V=pd.DataFrame({'a':1e6,'b':1e6},index=idx)
    O.loc[60,'a']=94.0                                  # 6% gap down on day 60
    C.loc[62,'b']=99.0; V.loc[62,'b']=4e6               # down day on 4x volume on day 62
    f=RL.news_proxy(O,C,V,CFG)
    assert not f.loc[60,'a'] and f.loc[61,'a'] and f.loc[65,'a'] and not f.loc[66,'a']
    assert f.loc[63,'b'] and not f.loc[62,'b'] and not f.loc[59,'a']

def test_guest_hides_headlines_naming_a_holding():
    name=lambda t:{'NVDA':'Nvidia','ARM':'Arm Holdings'}.get(t)
    assert GV.safe_text("Nvidia falls as chips slide",{'ARM':{}},{'NVDA':{}},name) is None
    assert GV.safe_text("Gilead upgraded",{'ARM':{}},{'NVDA':{}},name)=="Gilead upgraded"
    rows=[{'ticker':'GILD','rank_label':'#1','news_tag':'negative','news_reason':'shares fall','news_headline':'Gilead slides with Nvidia','news_url':'https://x','news_source':'nasdaq.com'}]
    html=GV.news_list(rows,True,{'ARM':{}},{'NVDA':{}},name)
    assert 'Nvidia' not in html and 'hidden' in html
    m={'warning':True,'reasons':['QQQ -3.0% on the day'],'headline':'Nvidia leads tech rout','url':'https://x','source':'cnbc.com'}
    assert 'Nvidia' not in GV.market_banner(m,True,{'ARM':{}},{'NVDA':{}},name) and 'Nvidia' in GV.market_banner(m,False,{},{},name)

def test_market_warning_only_uses_the_last_24_hours():
    run=dt.datetime(2026,12,9,14,25,tzinfo=U); cut=NW.market_cutoff(run)
    assert cut==dt.datetime(2026,12,8,14,25,tzinfo=U)
    old={'title':'Stocks Slump as the Rout in Tech and Bitcoin Deepens','url':'https://www.nasdaq.com/x','source':'nasdaq.com','published':dt.datetime(2026,12,5,0,24,tzinfo=U)}
    assert not NW.market_check([old],cut)['warning']                       # 5 Dec headline no longer shown on 8-9 Dec
    assert NW.market_check([dict(old,published=run-dt.timedelta(hours=3))],cut)['warning']

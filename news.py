"""News check for setup candidates and the market (RULES.md 4.3). Free, allow-listed sources only, no keys:
Yahoo Finance and Nasdaq ticker RSS (kept only when the link is on an allow-listed publisher domain), and SEC EDGAR
8-K item codes (official). The classifier is a transparent keyword list (no paid model): every tag names the rule
and the headline that caused it. Fetching is best-effort: a feed that fails gives 'unchecked', never a block.
Nothing here places orders."""
import re, json, os, time, datetime as dt, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

# ------------------------------------------------------------ sources
ALLOWED_DOMAINS=('finance.yahoo.com','nasdaq.com','reuters.com','apnews.com','cnbc.com','marketwatch.com','wsj.com','barrons.com',
                 'bloomberg.com','ft.com','businesswire.com','prnewswire.com','globenewswire.com','sec.gov','investors.com')
DENY_CREATORS=('zacks','motley fool','investorplace','marketbeat','benzinga','tipranks','insidermonkey','insider monkey','simply wall st')
SEC_PUB='SEC EDGAR'
def source_of(url):
    h=(urlparse(url or '').hostname or '').lower()
    for d in ALLOWED_DOMAINS:
        if h==d or h.endswith('.'+d): return d
    return None
# opinion, listicle and promo headlines are not news (ignored, never scored)
PROMO=re.compile(r"\?\s*$|should you|\bstocks? to buy|\bto buy (?:now|today|before|in|for)\b|buy now|\bbuy,? sell,? or hold|stocks? to watch|if you (?:had )?invested|^here['’]?s (?:why|what|how)|what to know|trending stock|"
                 r"is it time|millionaire|pay \$[\d,]+ a month|\b\d+ (?:best|top) |forecast and price target|price, news, quote|stock price, news|"
                 r"class action|investors? (?:who|with) (?:lost|losses)|shareholder alert|law firm|on behalf of (?:investors|shareholders)|deadline alert|"
                 r"global market for|top research reports|cagr|market (?:size|report)|outperforming the|might change the case|could be a game changer|game changer for|fair value|undervalued|"
                 r"will impact .{0,40}investors|explained$|the case for|what .{0,40} means for|investors should|is .{0,30} a buy",re.I)

# ------------------------------------------------------------ classifier (one clause or headline at a time)
_TO_WEAK=r"(?:sell|underperform|underweight|neutral|hold|market perform|equal[- ]weight|in[- ]line|sector perform|reduce|peer perform)"
BLOCK=[  # (category, pattern): material negatives that hard-block a setup
 ('guidance cut / profit warning',r"\b(?:cuts?|lowers?|lowered|slash(?:es|ed)?|reduc(?:es|ed)|trims?|withdraw(?:s|n)?|pulls?|suspends?)\b[^.]{0,40}\b(?:guidance|outlook|forecast|full-year (?:view|target))|"
   r"profit warning|\bwarns?\b[^.]{0,30}\b(?:profit|sales|revenue|earnings|demand|outlook)|(?:guidance|outlook|forecast) (?:cut|lowered|slashed|withdrawn)"),
 ('analyst downgrade',rf"\bdowngrad(?:e|es|ed|ing)\b|^\s*sell\b[^.]{{0,40}}\bstock\b|\b(?:initiat\w*|starts?|rated?|resumes?)\b[^.]{{0,30}}\bat (?:sell|underperform|underweight)\b|\b(?:cut|lowered|moved) to {_TO_WEAK}\b"),
 ('regulator probe or major lawsuit',r"\b(?:SEC|DOJ|FTC|CFTC|Justice Department|Department of Justice|antitrust|attorneys? general|EU Commission|European Commission)\b[^.]{0,40}\b(?:probe|investigat\w*|subpoena\w*|charges?|charged|sues?|sued|lawsuit|raid\w*)|"
   r"\b(?:probe|investigation|subpoena)\b[^.]{0,30}\b(?:SEC|DOJ|FTC|Justice Department)\b|\b(?:verdict|jury|ordered to pay)\b[^.]{0,40}\b(?:billion|bn)\b|\bbillion\b[^.]{0,20}\b(?:lawsuit|verdict|fine)\b"),
 ('accounting issue / restatement',r"\brestat(?:e|es|ed|ement)\b|accounting (?:irregularit\w*|issues?|problems?|errors?|probe|review)|material weakness|"
   r"\bdelay(?:s|ed)? (?:its |the )?(?:10-[KQ]|annual report|quarterly report|filing)|auditor (?:resign\w*|quits?)|short[- ]seller report"),
 ('CEO/CFO sudden exit',r"\b(?:CEO|CFO|chief executive|chief financial officer)\b[^.]{0,40}\b(?:resign\w*|steps? down|stepping down|ousted|fired|departs?|departure|exits?|leaves|terminated|abruptly)|\b(?:ousts?|fires?)\b[^.]{0,20}\b(?:CEO|CFO|chief executive)"),
 ('dilutive share offering',r"\b(?:stock|share|equity|common stock)s? offering|\boffering of (?:[\w$.,]+ ){0,3}(?:common )?(?:stock|shares)\b|\b(?:public|follow-on) offering\b(?! of (?:notes|bonds|debt|senior))|\bsecondary offering|at-the-market offering|(?<!non-)(?<!anti-)\bdilut\w*"),
 ('FDA rejection / failed trial',r"complete response letter|\bCRL\b|\bFDA\b[^.]{0,20}\b(?:rejects?|declines?|refuses?|denies?)|\b(?:trial|study)\b[^.]{0,30}\b(?:fails?|failed|misses|missed|halted|stopped|discontinued)|\bfail(?:s|ed)? (?:to meet )?(?:its |the )?(?:primary )?endpoint|clinical hold"),
 ('recall',r"\brecall(?:s|ed|ing)?\b"),
 ('bankruptcy / credit downgrade',r"\bbankrupt\w*|chapter 11|insolven\w*|going concern|\bdefault(?:s|ed)? on\b|\b(?:moody'?s|fitch|s&p global ratings)\b[^.]{0,30}\b(?:cuts?|lowers?)|junk status|credit rating (?:cut|lowered)"),
 ('big customer loss',r"\b(?:loses?|lost|losing) (?:a |its |the )?(?:major |key |biggest |largest |top )?(?:customer|client|contract)|\b(?:customer|client)\b[^.]{0,20}\b(?:drops?|dumps?|terminates?|cancels?)\b|\b(?:terminat\w*|cancel\w*) (?:of )?(?:a |its |the )?(?:major |key )?contract"),
 ('hack / outage',r"\b(?:hack(?:ed|ers?)?|cyber ?attack\w*|ransomware|data breach|security breach|outage|systems? (?:down|failure))\b"),
 ('delisting',r"\bdelist\w*|non-?compliance (?:notice|with (?:nasdaq|nyse))|deficiency notice"),
]
NEGATIVE=[  # mildly negative: score penalty
 ('price target cut',r"\bprice target (?:cut|lowered|reduced|trimmed)|\b(?:cuts?|lowers?|trims?|reduces?)\b[^.]{0,25}\b(?:price )?target\b"),
 ('analyst cut',r"\bcuts\b"),
 ('shares fall',r"\b(?:falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|slumps?|tumbles?|tumbled|plunges?|plunged|plummets?|tanks?|sell-?off|skids?|retreats?)\b"),
 ('miss',r"\bmiss(?:es|ed)?\b|\bfalls? short\b|below (?:estimates|expectations)"),
 ('weakness or concern',r"\b(?:weak(?:er|ness)?|disappoint\w*|concerns?|worries|headwinds?|warn(?:s|ing)?|layoffs?|job cuts|lawsuit|sued|sues|investigat\w*|probe|loss widens|pricing hit|tariffs? hit)\b"),
 ('insider selling',r"\b(?:insiders?|CEO|CFO|director|executives?)\b[^.]{0,30}\b(?:sells?|sold|cashed out|dumps?)\b"),
]
POSITIVE=[  # clearly positive: small bonus
 ('analyst upgrade',r"\bupgrad(?:e|es|ed|ing)\b|\b(?:raised|moved) to (?:buy|outperform|overweight|strong buy)\b"),
 ('guidance raise',r"\b(?:raises?|raised|lifts?|lifted|boosts?|hikes?|ups)\b[^.]{0,30}\b(?:guidance|outlook|forecast)"),
 ('buyback',r"\b(?:buyback|share repurchase|repurchase program|repurchase authori[sz]ation)\b"),
 ('price target raise',r"\b(?:raises?|lifts?|boosts?)\b[^.]{0,25}\b(?:price )?target\b|\bprice target (?:raised|lifted|boosted)\b"),
 ('beat',r"\bbeats?\b[^.]{0,25}\b(?:estimates|expectations|forecasts?|views?)|\btops (?:estimates|expectations)"),
 ('analyst lift',r"\blifts\b"),
 ('shares rise',r"\b(?:jumps?|jumped|surges?|surged|soars?|soared|rall(?:y|ies|ied)|climbs?|climbed|rises?|rose|gains?|spikes?|pops?)\b"),
 ('approval or win',r"\bFDA (?:approv\w*|grants?)|\bpriority review|\bwins?\b[^.]{0,30}\b(?:approval|contract|deal)|\bdividend (?:hike|increase|raised)|\b(?:raises|hikes) (?:its |quarterly )?dividend"),
]
_C=lambda L:[(n,re.compile(p,re.I)) for n,p in L]
BLOCK_RE,NEG_RE,POS_RE=_C(BLOCK),_C(NEGATIVE),_C(POSITIVE)
RANK={'bad':3,'negative':2,'positive':1,'neutral':0}

def classify_text(text):
    """Classify one clause: ('bad'|'negative'|'positive'|'neutral', reason). Bad beats negative beats positive."""
    for n,r in BLOCK_RE:
        if r.search(text): return 'bad',n
    neg=next((n for n,r in NEG_RE if r.search(text)),None); pos=next((n for n,r in POS_RE if r.search(text)),None)
    # the price move decides between soft words ('Stock rises as warning keeps security in focus' is positive)
    if neg=='weakness or concern' and pos=='shares rise': return 'neutral',None
    if pos=='shares rise': pos=next((n for n,r in POS_RE if n!='shares rise' and r.search(text)),None)   # a price jump alone earns no bonus
    if neg and not (pos and neg in ('shares fall','analyst cut') and pos in ('analyst upgrade','guidance raise','beat')): return 'negative',neg
    if pos: return 'positive',pos
    return 'neutral',None

# ------------------------------------------------------------ is the headline about this company?
SUFFIX=re.compile(r"[,.]?\s+(?:inc\.?|incorporated|corp\.?|corporation|co\.?|company|companies|holdings?|group|plc|ltd\.?|limited|n\.?v\.?|s\.?a\.?|& co\.?|the|class [a-c])$",re.I)
COMMON_FIRST={'american','general','united','first','national','international','global','advanced','applied','southern','northern','western','eastern',
              'public','digital','universal','royal','texas','pacific','bank','new','old','central','federal','energy','health','home',
              'world','premier','big','best','great','dollar','realty','regional','east','west','north','south','air','life','meta','arch','targa','core'}
TICKER_WORDS={'A','ALL','NOW','KEY','CAT','ARE','LOW','CAR','WELL','FAST','BIG','ON','IT','ANY','ONE','MAN','PEAK','OUT','HAS','EAT','GO','AI','BE','SO','DAY',
              'TECH','NICE','FIVE','HOLX','EXPE','SAFE','PLAY','TRUE','MAIN','CASH','BILL','RUN','FUN','OPEN','LIFE','POOL','HOOD','GOOD','PEN','HAL','EG','ES','ED','AN'}
def aliases(ticker,name):
    """Names a headline may use for the company: the full name, the name without Inc/Corp/etc., and a distinctive first word."""
    out=set()
    if name:
        n=name.strip(); out.add(n)
        while True:
            m=SUFFIX.sub('',n).strip()
            if m==n: break
            n=m
        if len(n)>=3: out.add(n)
        w=re.split(r"[\s,]+",n)[0].strip("'’.")
        if len(w)>=4 and w.lower() not in COMMON_FIRST and len(n.split())>1: out.add(w)
    return sorted(out,key=len,reverse=True)
def mentions(text,ticker,names):
    """True if the text names the company: an alias as a whole word, or the ticker as $TICK, (TICK), EXCH:TICK or a standalone
    upper-case word (skipped for tickers that are common words; all-caps headlines never match on the bare ticker)."""
    t=re.escape(ticker.replace('-','.'))
    if re.search(rf"\$\b{t}\b|\(\s*(?:(?:NYSE|NASDAQ|Nasdaq|NYSEARCA|AMEX)\s*:\s*)?{t}\s*\)|\b(?:NYSE|NASDAQ|Nasdaq)\s*:\s*{t}\b",text): return True
    if ticker not in TICKER_WORDS and len(ticker)>=2 and text!=text.upper() and re.search(rf"(?<![A-Za-z0-9$]){t}(?![A-Za-z0-9])",text): return True
    for a in names:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(a)}(?:'s|’s)?(?![A-Za-z0-9])",text,re.I if len(a)>4 else 0): return True
    return False
CLAUSE=re.compile(r"\s*[,;:|]\s+|\s+[-–—]\s+")
def classify_headline(title,ticker,names,others=()):
    """Tag a headline for one company. Only clauses that name the company are scored ('Wells Fargo lifts Amgen, cuts Gilead':
    Amgen positive, Gilead negative). If the naming clause is neutral, the whole headline is used only when it names no other
    tracked company. Returns (tag, reason) or None if the headline is not about the company or is opinion/promo."""
    if not mentions(title,ticker,names) or PROMO.search(title): return None
    parts=[p for p in CLAUSE.split(title) if p.strip()]
    own=[p for p in parts if mentions(p,ticker,names)] or [title]
    best=('neutral',None)
    for p in own:
        tg=classify_text(p)
        if RANK[tg[0]]>RANK[best[0]]: best=tg
    if best[0]=='neutral' and len(parts)>1 and not any(mentions(title,t,n) for t,n in others):
        best=classify_text(title)
    return best

# ------------------------------------------------------------ SEC 8-K item codes (official, structured)
ITEMS_BAD={'1.03':'bankruptcy / credit downgrade','1.05':'hack / outage','3.01':'delisting','4.02':'accounting issue / restatement'}
ITEMS_NEG={'1.02':'material agreement terminated','2.06':'material impairment','4.01':'auditor change'}
def classify_8k(items):
    codes=[c.strip() for c in str(items or '').split(',') if c.strip()]
    for c in codes:
        if c in ITEMS_BAD: return 'bad',ITEMS_BAD[c]+f' (8-K item {c})'
    for c in codes:
        if c in ITEMS_NEG: return 'negative',ITEMS_NEG[c]+f' (8-K item {c})'
    return None

# ------------------------------------------------------------ combine one ticker's items
def summarize(items,ticker,names,cutoff_utc,others=()):
    """items: dicts title, url, source, published (aware datetime), optional items8k. Keep the window and the company's
    own headlines, tag each, and return the worst: {'tag','reason','headline','url','source','published','n'}."""
    rows=[]
    for it in items:
        pub=it.get('published')
        if pub is None or pub<cutoff_utc: continue
        if it.get('source')==SEC_PUB:
            r=classify_8k(it.get('items8k'))
            if r: rows.append((r,it))
            continue
        r=classify_headline(it['title'],ticker,names,others)
        if r: rows.append((r,it))
    out={'tag':'neutral','reason':None,'headline':None,'url':None,'source':None,'published':None,'n':len(rows)}
    if not rows: return out
    (tg,why),it=max(rows,key=lambda x:(RANK[x[0][0]],x[1]['published']))
    if tg=='neutral': it=max((x[1] for x in rows),key=lambda i:i['published'])
    out.update(tag=tg,reason=why,headline=it['title'],url=it['url'],source=it['source'],published=it['published'].astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))
    return out
# ------------------------------------------------------------ market-wide check (warning banner only, never blocks)
MACRO_BAD=re.compile(r"emergency (?:rate )?(?:cut|hike|meeting|move|action)|circuit breaker|(?:market|trading)[- ]wide halt|\bmarket crash|black (?:monday|friday)|"
                     r"\b(?:stocks|wall street|s&p(?: ?500)?|nasdaq|dow|markets?|equities)\b[^.]{0,40}\b(?:plunge\w*|plummet\w*|tumbl\w*|rout|crash\w*|sell-?off|worst (?:day|week|month))|"
                     r"\bbank (?:run|failure|collapse)|\b(?:us|u\.s\.) (?:debt )?default\b",re.I)
MARKET_NEWS_HOURS=24   # market warning: macro headlines from the last 24 hours before the run only (per-ticker news keeps news_lookback_tdays)
def market_cutoff(now_utc=None):
    """Cutoff for the market news warning: run time minus MARKET_NEWS_HOURS, so the banner refreshes every day."""
    return (now_utc or dt.datetime.now(dt.timezone.utc))-dt.timedelta(hours=MARKET_NEWS_HOURS)
def market_check(items,cutoff_utc,q1d=None,s1d=None,vix=None,big_drop=2.5):
    """Market banner: a macro headline from an allowed source in the window, or a big index drop / VIX over 30 in the data."""
    hits=[it for it in items if it.get('published') and it['published']>=cutoff_utc and MACRO_BAD.search(it['title']) and not PROMO.search(it['title'])]
    hits=sorted(hits,key=lambda i:i['published'],reverse=True)
    why=[]
    if q1d is not None and q1d<=-big_drop: why.append(f"QQQ {q1d:+.1f}% on the day")
    if s1d is not None and s1d<=-big_drop*0.8: why.append(f"SPY {s1d:+.1f}% on the day")
    if vix is not None and vix>30: why.append(f"VIX {vix:.1f}")
    if not hits and not why: return {'warning':False}
    h=hits[0] if hits else None
    return {'warning':True,'reasons':why,'headline':h['title'] if h else None,'url':h['url'] if h else None,'source':h['source'] if h else None,
            'published':h['published'].astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if h else None,'n_headlines':len(hits)}

# ------------------------------------------------------------ fetching (I/O; best-effort)
UA_WEB={"User-Agent":"Mozilla/5.0"}   # Nasdaq times out on non-browser user agents
UA_SEC={"User-Agent":"StockDesk elaxmis@users.noreply.github.com","Accept-Encoding":"gzip, deflate"}
NS_DC='{http://purl.org/dc/elements/1.1/}creator'
def parse_rss(xml_text):
    out=[]
    root=ET.fromstring(xml_text)
    for i in root.iter('item'):
        title=(i.findtext('title') or '').strip(); url=(i.findtext('link') or '').strip(); pd_=i.findtext('pubDate')
        cr=(i.findtext(NS_DC) or '').strip().lower(); src=source_of(url)
        if not title or not src or any(d in cr for d in DENY_CREATORS): continue
        try: pub=parsedate_to_datetime(pd_).astimezone(dt.timezone.utc)
        except Exception: continue
        out.append({'title':title,'url':url,'source':src,'published':pub})
    return out
def fetch_ticker(ticker,cik=None,get=None):
    """Headlines for one ticker from Yahoo Finance RSS, Nasdaq RSS and SEC 8-K item codes. Returns (items, sources_ok)."""
    import requests
    get=get or requests.get; t=ticker.replace('.','-'); items=[]; ok=[]
    for nm,url in (('Yahoo Finance',f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US"),('Nasdaq',f"https://www.nasdaq.com/feed/rssoutbound?symbol={t}")):
        try:
            r=get(url,headers=UA_WEB,timeout=10)
            if r.status_code==200: items+=parse_rss(r.text); ok.append(nm)
        except Exception: pass
    if cik:
        try:
            sub=get(f"https://data.sec.gov/submissions/CIK{cik}.json",headers=UA_SEC,timeout=15).json()['filings']['recent']
            for f,d,acc,doc,its in zip(sub['form'],sub['filingDate'],sub['accessionNumber'],sub['primaryDocument'],sub.get('items',['']*len(sub['form']))):
                if d<(dt.date.today()-dt.timedelta(days=10)).isoformat(): break
                if f=='8-K':
                    items.append({'title':f"8-K items {its}",'url':f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{doc}",'source':SEC_PUB,
                                  'published':dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc)+dt.timedelta(hours=21),'items8k':its})
            ok.append(SEC_PUB)
        except Exception: pass
    seen=set(); uniq=[]
    for it in items:
        k=re.sub(r'\W+','',it['title'].lower())
        if k in seen: continue
        seen.add(k); uniq.append(it)
    return uniq,ok
# ------------------------------------------------------------ India (RULES.md 10): Google News RSS search, allow-listed publishers only
# Yahoo's ticker RSS is empty for NSE (.NS) tickers and NSE's own announcement API refuses scripts, so India headlines come from
# the free Google News RSS search for the company name, kept only when the publisher is a genuine financial news outlet.
IN_DOMAINS=('economictimes.indiatimes.com','livemint.com','business-standard.com','moneycontrol.com','thehindubusinessline.com',
            'financialexpress.com','cnbctv18.com','ndtvprofit.com','businesstoday.in','thehindu.com','reuters.com','bloomberg.com','ft.com','wsj.com','cnbc.com')
def source_in(url):
    h=(urlparse(url or '').hostname or '').lower()
    for d in IN_DOMAINS:
        if h==d or h.endswith('.'+d): return d
    return None
def parse_gnews(xml_text):
    """Google News RSS -> items from allow-listed publishers (publisher = the <source url>), ' - Publisher' cut from the title."""
    out=[]
    for i in ET.fromstring(xml_text).iter('item'):
        s=i.find('source'); src=source_in(s.get('url') if s is not None else '')
        title=(i.findtext('title') or '').strip(); url=(i.findtext('link') or '').strip()
        if not src or not title: continue
        pub_name=(s.text or '').strip() if s is not None else ''
        if pub_name and title.endswith(' - '+pub_name): title=title[:-len(pub_name)-3].strip()
        try: pub=parsedate_to_datetime(i.findtext('pubDate')).astimezone(dt.timezone.utc)
        except Exception: continue
        out.append({'title':title,'url':url,'source':src,'published':pub})
    return out
def in_query_name(name):
    n=(name or '').strip()
    while True:
        m=SUFFIX.sub('',n).strip()
        if m==n: break
        n=m
    return n
def fetch_ticker_in(ticker,name,days=14,get=None):
    """Headlines for one NSE stock (Google News RSS search for the company name, last `days` days). Returns (items, sources_ok)."""
    import requests
    from urllib.parse import quote
    get=get or requests.get; q=in_query_name(name) or ticker
    url=f"https://news.google.com/rss/search?q={quote(chr(34)+q+chr(34))}+when:{int(days)}d&hl=en-IN&gl=IN&ceid=IN:en"
    for k in range(2):   # one retry: Google answers bursts with an occasional error
        try:
            r=get(url,headers=UA_WEB,timeout=10)
            if r.status_code==200: return parse_gnews(r.text),['Google News (allow-listed Indian publishers)']
        except Exception: pass
        if k==0: time.sleep(2)
    return [],[]
def _ser(items): return [dict(i,published=i['published'].isoformat()) for i in items]
def _de(items): return [dict(i,published=dt.datetime.fromisoformat(i['published'])) for i in items]
CACHE_MAX_AGE_S=3*3600   # the premarket and intraday runs are ~4 h apart: each run sees fresh headlines, a re-run soon after reuses them
def cached_fetch(tickers,cache_file,today,cik=None,workers=6,get=None,now=None,max_age_s=CACHE_MAX_AGE_S,fetch=None):
    """Fetch each ticker at most once per max_age_s (cache in data/, replaced each new day), a few tickers in parallel.
    fetch: optional one-ticker fetcher (India: lambda t: fetch_ticker_in(t, name)); default = the US sources."""
    from concurrent.futures import ThreadPoolExecutor
    now=time.time() if now is None else now; c={}
    if os.path.exists(cache_file):
        try: c=json.load(open(cache_file))
        except Exception: c={}
    if c.get('date')!=today: c={'date':today,'tickers':{}}
    need=[t for t in dict.fromkeys(tickers) if t not in c['tickers'] or now-c['tickers'][t].get('at',0)>max_age_s]
    with ThreadPoolExecutor(workers) as ex:
        one=fetch or (lambda t:fetch_ticker(t,(cik or {}).get(t.replace('-','.')) or (cik or {}).get(t),get))
        for t,(it,ok) in zip(need,ex.map(one,need)):
            c['tickers'][t]={'items':_ser(it),'sources':ok,'at':now}
    out={t:(_de(c['tickers'][t]['items']),c['tickers'][t]['sources']) for t in tickers}
    json.dump(c,open(cache_file,'w'))
    return out
def cik_map(root,get=None):
    """SEC ticker -> CIK map, re-pulled at most weekly (shared with s_edgar.py)."""
    import requests
    cf=f"{root}/data/sec_tickers.json"
    if os.path.exists(cf) and time.time()-os.path.getmtime(cf)<7*86400: return json.load(open(cf))
    cik={v['ticker']:str(v['cik_str']).zfill(10) for v in (get or requests.get)("https://www.sec.gov/files/company_tickers.json",headers=UA_SEC,timeout=20).json().values()}
    json.dump(cik,open(cf,"w")); return cik

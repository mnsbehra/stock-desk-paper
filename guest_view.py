"""Guest page helpers and the guest leak guard (pure functions, unit-tested in tests/test_guest_view.py).
The guest page has no Long-term tab and shows no owner holding anywhere (owner, 9 Dec 2026)."""
import html, re
from common import sector_code
e=html.escape
PAGE_WORDS=('your holdings','your swing holdings','holdings.png','longterm.png','rule200.png','long-term holdings','long-term rule','trade tracker','swing book',
            '<th>shares</th>','<th>cost $</th>','p&amp;l','<th>size €</th>','<th>risk €</th>','already held','incl.')
def _hits(text,tickers,names):
    hits=[t for t in tickers if re.search(rf'(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])',text)]
    return hits+[n for n in names if n and n.lower() in text.lower()]
def leak_check(page,holdings,long_term,name):
    """The guest page must not show any owner holding (swing or long-term, e.g. NVDA) anywhere: no ticker (also not inside
    a link), no company name, no holdings wording. Returns the hits ([] = clean)."""
    held=list(holdings)+list(long_term)
    leaks=_hits(page,held,[name(t) for t in held])
    low=page.lower(); leaks+=[w for w in PAGE_WORDS if w in low]
    if re.search(r'€\s?[\d,.]+\s*=\s*[\d.]+\s*sh\b',page): leaks.append('position size')   # owner sizing ('€667 = 22.359 sh')
    return leaks
STRONG_PUBLIC=('rank','ticker','rule','entry','stop','agree')
def ranked(setups):
    """Number setups #1, #2, ... in the order given (already best first by the ranking score, RULES.md 4.2).
    Used after the guest view removes held names, so the guest numbering has no gaps that would hint at a holding."""
    return [dict(r,rank=i+1,rank_label=f"#{i+1}") for i,r in enumerate(sorted(setups,key=lambda r:r.get('rank',10**6)))]
def strong_banner(setups,light,guest,label=lambda t:t,red_text=None,link=None):
    """Prominent STRONG-opportunity box (RULES.md 5.1). setups: rows already filtered for the viewer (guest: held tickers removed).
    Guest form shows only public signal facts (ticker, rule, entry, stop, agreeing signals): never size, shares, risk or status."""
    st=[r for r in setups if r.get('flag')=='STRONG']
    if not st: return ''
    def sec(r):   # 2-letter sector code, full name on hover
        s=r.get('sector'); return f" · <span title='{e(str(s))}'>{e(sector_code(s))}</span>" if s else ''
    def one(r):
        ag=r['agree'] if isinstance(r['agree'],str) else ', '.join(r['agree'])
        base=f"<li>{'#'+str(r['rank'])+' ' if r.get('rank') else ''}<b>{link(r['ticker']) if link else e(label(r['ticker']))}</b>{sec(r)} · rule {e(str(r['rule']))} · entry ~{r['entry']} · stop {r['stop']} · {e(ag)}"+(f" · news {e(news_cell(r))}" if r.get('news_tag') else '')
        if guest: return base+"</li>"
        return base+f" · <b>€{r['eur']:,} = {r['shares']:g} sh</b> · {e(r['status'])}</li>"
    head=(f"STRONG opportunity under a {e(light)} light" if light!='GREEN' else "STRONG opportunity")
    sub=("Passes the full GREEN entry rules plus a top-20% factor score, an extra confirmation (rule A or RSI oversold) and no earnings block, so it is allowed even in RED ("+e(red_text or 'RED: only STRONG setups, half size, up to 50% of the fund invested')+"). Act at the next open if you agree; nothing is ordered."
         if not guest else "Passes the full GREEN entry rules plus a top-20% factor score, an extra confirmation (rule A or RSI oversold) and no earnings block. Signal only, guidance not advice.")
    return f"<div class=strong><b>{head}</b><ul>{''.join(one(r) for r in st)}</ul><div class=note>{sub}</div></div>"

NEWS_TAG={'bad':'BAD','negative':'negative','neutral':'neutral','positive':'positive','unchecked':'unchecked'}
def safe_text(text,holdings,long_term,name):
    """A headline may be shown on the guest page only if it names no held ticker or company and has no holdings wording."""
    if not text: return None
    held=list(holdings)+list(long_term)
    if _hits(text,held,[name(t) for t in held]) or any(w in text.lower() for w in PAGE_WORDS): return None
    return text
def news_cell(r):
    """Short news column text: tag plus the block/penalty reason (the headline itself is listed with its link below the table)."""
    t=r.get('news_tag') or 'unchecked'
    return NEWS_TAG.get(t,t)+(f": {r['news_reason']}" if r.get('news_reason') and t!='neutral' else '')
def news_list(setups,guest,holdings,long_term,name,label=lambda t:t,link=None):
    """One headline per ranked setup with its source link (guest: headlines naming a holding are hidden)."""
    e_=html.escape; li=[]
    for r in setups:
        h=r.get('news_headline')
        if not h: continue
        if guest and not safe_text(h,holdings,long_term,name): h='(headline hidden on the guest page)'; url=None
        else: url=r.get('news_url')
        a=f"<a href='{e_(url)}'>{e_(h)}</a>" if url else e_(h)
        li.append(f"<li>{e_(r.get('rank_label') or '')} <b>{link(r['ticker']) if link else e_(label(r['ticker']))}</b> <span class='tag nt'>{e_(news_cell(r))}</span> {a} <span class=src>{e_(r.get('news_source') or '')} · {e_(r.get('news_published') or '')}</span></li>")
    return "<ul>"+"".join(li)+"</ul>" if li else "<p class=note>No company headlines from the allowed sources in the window.</p>"
def market_banner(m,guest,holdings,long_term,name):
    """Market-wide news warning (RULES.md 4.3): shown on both pages; never blocks a trade by itself."""
    if not m or not m.get('warning'): return ''
    e_=html.escape; h=m.get('headline')
    if h and guest and not safe_text(h,holdings,long_term,name): h=None
    why='; '.join(m.get('reasons') or [])
    link=(f" <a href='{e_(m['url'])}'>{e_(h)}</a> <span class=src>{e_(m.get('source') or '')} · {e_(m.get('published') or '')}</span>") if h else ''
    return f"<div class=pend><b>Market news warning.</b> {e_(why)}{link} Headline from the last 24 hours. Big macro news can drag every dip lower: consider waiting a day or using smaller size. Signal only.</div>"

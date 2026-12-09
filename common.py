import datetime as dt, html, json, os, urllib.parse, zoneinfo
HEL=zoneinfo.ZoneInfo("Europe/Helsinki")
ROOT=os.path.dirname(os.path.abspath(__file__))
def now(): return dt.datetime.now(HEL).strftime("%Y-%m-%d %H:%M:%S %Z")
def log(msg):
    line=f"[{now()}] {msg}"; print(line,flush=True)
    open(os.path.join(ROOT,"run.log"),"a").write(line+"\n")

_NAMES=None
def name(t):
    global _NAMES
    if _NAMES is None:
        f=os.path.join(ROOT,"data","names.json"); _NAMES=json.load(open(f)) if os.path.exists(f) else {}
    import re
    n=_NAMES.get(t) or _NAMES.get(str(t).replace('-','.'))
    if not n: return None
    n=re.sub(r'\s*\(The\)$','',n).strip()
    m=re.match(r'^([A-Z][\w.&-]*) \(([A-Z][a-z.]+)\)$',n)   # 'Lilly (Eli)' -> 'Eli Lilly'
    return f"{m.group(2)} {m.group(1)}" if m else n
def gurl(t,market=None):
    """Clean Google search URL for a ticker's price and history (no tracking params). India (market='IN' or '.NS'): NSE:<SYMBOL> share price."""
    t=str(t); q=f"NSE:{t.removesuffix('.NS')} share price" if market=='IN' or t.endswith('.NS') else f"{t} stock price"
    return "https://www.google.com/search?q="+urllib.parse.quote_plus(q)
def tlink(t,text=None,market=None):
    """HTML link for a ticker (text defaults to the ticker), opening Google in a new tab."""
    return f'<a class=tk href="{html.escape(gurl(t,market))}" target=_blank rel=noopener>{html.escape(str(t if text is None else text))}</a>'
SECTOR_CODES={   # 2-letter sector codes (owner, 9 Dec 2026). US GICS sectors, then NSE (India) sectors; same meaning = same code
    'Communication Services':'CM','Consumer Discretionary':'CD','Consumer Staples':'CS','Energy':'EN','Financials':'FN',
    'Health Care':'HC','Industrials':'IN','Information Technology':'IT','Materials':'MT','Real Estate':'RE','Utilities':'UT',
    'Automobile and Auto Components':'AU','Capital Goods':'CG','Chemicals':'CH','Construction':'CO','Construction Materials':'BM',
    'Consumer Durables':'DU','Consumer Services':'CR','Diversified':'DV','Fast Moving Consumer Goods':'FM','Financial Services':'FS',
    'Forest Materials':'FO','Healthcare':'HC','Media Entertainment & Publication':'ME','Metals & Mining':'MM',
    'Oil Gas & Consumable Fuels':'OG','Power':'PW','Realty':'RE','Services':'SE','Telecommunication':'TC','Textiles':'TX'}
def sector_code(s):
    """2-letter code for a sector name (unknown: initials of the first two words, or the first two letters)."""
    if not s: return s
    s=str(s); c=SECTOR_CODES.get(s)
    if c: return c
    w=[x for x in s.replace('&',' ').split() if x[:1].isalpha()]
    return ((w[0][0]+w[1][0]) if len(w)>1 else s[:2]).upper()
def sector_legend(names):
    """One-line legend for the sectors shown: 'HC Health Care · IT Information Technology'."""
    seen={}
    for n in names:
        if n and sector_code(n) not in seen: seen[sector_code(n)]=n
    return ' · '.join(f"{c} {seen[c]}" for c in sorted(seen))
def after(cols,hdr,anchor,keys):
    """Move the columns in keys (with headers) right after anchor, in that order; the rest keep their order."""
    if anchor not in cols: return cols,hdr
    rest=[i for i,c in enumerate(cols) if c not in keys]; mv=[cols.index(k) for k in keys if k in cols]
    a=rest.index(cols.index(anchor))+1; idx=rest[:a]+mv+rest[a:]
    return [cols[i] for i in idx],[hdr[i] for i in idx]
def to_end(cols,hdr,keys=('rule','repeats')):
    """Move the columns in keys (with their headers) to the end, in that order; every other column keeps its order."""
    idx=[i for i,c in enumerate(cols) if c not in keys]+[cols.index(k) for k in keys if k in cols]
    return [cols[i] for i in idx],[hdr[i] for i in idx]
def label(t):
    n=name(t); return f"{t} ({n})" if n and n!=t else str(t)

def replace_section(f,tag,md):
    """Replace the markdown section whose heading starts with tag (up to the next '## ' heading) in file f, or append it.
    Every other section is kept (the backtest scripts each own one section of results/backtest.md)."""
    old=open(f).read() if os.path.exists(f) else ''
    i=old.find(tag)
    if i<0: new=old.rstrip()+"\n\n"+md.strip()+"\n"
    else:
        j=old.find("\n## ",i+len(tag)); tail=old[j:] if j>=0 else ''
        new=old[:i].rstrip()+"\n\n"+md.strip()+"\n"+tail
    open(f,"w").write(new.lstrip())

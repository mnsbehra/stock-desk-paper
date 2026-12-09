import os, sys
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import gurl, tlink

def test_us_ticker_gets_a_clean_google_stock_price_url():
    assert gurl('MTD')=='https://www.google.com/search?q=MTD+stock+price'
    assert gurl('BRK.B')=='https://www.google.com/search?q=BRK.B+stock+price'

def test_india_ticker_drops_ns_and_uses_the_nse_prefix():
    assert gurl('RELIANCE.NS')=='https://www.google.com/search?q=NSE%3ARELIANCE+share+price'
    assert gurl('M&M',market='IN')=='https://www.google.com/search?q=NSE%3AM%26M+share+price'

def test_link_opens_in_a_new_tab_and_escapes_text():
    h=tlink('M&M','M&M (Mahindra)',market='IN')
    assert 'target=_blank rel=noopener' in h and '&amp;' in h and 'M&M (' not in h and '%26M' in h

def test_rule_and_repeats_move_to_the_end_in_that_order():
    from common import to_end
    c,h=to_end(['rank','ticker','rule','repeats','entry','status'],['#','t','rule','rep','e','s'])
    assert c==['rank','ticker','entry','status','rule','repeats'] and h==['#','t','e','s','rule','rep']

def test_sector_codes_are_two_letters_and_unique_per_meaning():
    from common import SECTOR_CODES, sector_code, sector_legend, after
    assert all(len(c)==2 for c in SECTOR_CODES.values())
    by={}
    for n,c in SECTOR_CODES.items(): by.setdefault(c,set()).add(n)
    assert all(len(v)==1 or v<= {'Health Care','Healthcare'} or v<={'Real Estate','Realty'} or v=={'Information Technology'} for v in by.values())
    assert sector_code('Health Care')=='HC' and sector_code('Information Technology')=='IT' and sector_code('Brand New Sector')=='BN'
    assert sector_legend(['Utilities','Energy','Energy'])=='EN Energy · UT Utilities'
    c,h=after(['rank','ticker','sector','entry','analysts','news','status'],list('rtseanS'),'sector',('analysts','news'))
    assert c==['rank','ticker','sector','analysts','news','entry','status'] and h==list('rtsaneS')

def test_ticker_column_is_sticky():
    import os, re
    src=open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'s3_dashboard.py')).read()
    assert re.search(r"td\.stk,th\.stk\{\{position:sticky;left:0;z-index:1;background:#fff",src) and "th{{position:sticky;top:0" in src
    assert "<td class=stk{st}>" in src and "' class=stk' if c=='ticker'" in src

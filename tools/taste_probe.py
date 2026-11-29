"""Probe 2: any star ratings anywhere? (temporary)"""
import json, re
from curl_cffi import requests as cffi
s = cffi.Session(impersonate='chrome')
s.get('https://www.woolworths.com.au/', timeout=20)
tot = nz = 0
for term in ['tim tam', 'chips', 'ice cream', 'chocolate', 'coffee', 'yoghurt']:
    body = {'Filters': [], 'IsSpecial': False, 'Location': f'/shop/search/products?searchTerm={term}', 'PageNumber': 1,
            'PageSize': 36, 'SearchTerm': term, 'SortType': 'TraderRelevance'}
    r = s.post('https://www.woolworths.com.au/apis/ui/Search/products', json=body, timeout=20)
    try: d = r.json()
    except Exception: print(term, r.status_code); continue
    for b in d.get('Products') or []:
        for p in b.get('Products') or []:
            tot += 1
            rt = p.get('Rating') or {}
            if rt.get('RatingCount'):
                nz += 1; print('W', p.get('Name'), rt.get('Average'), rt.get('RatingCount'))
print('woolies rated', nz, 'of', tot)
c = cffi.Session(impersonate='chrome')
for url in ['https://www.coles.com.au/product/twisties-tangy-pickle-140g-1000195',
            'https://www.coles.com.au/product/arnott\'s-tim-tam-original-chocolate-biscuits-200g-2994076']:
    r = c.get(url, timeout=20)
    t = r.text or ''
    print('coles page', r.status_code, len(t))
    for m in re.finditer(r'.{80}(?:rating|review|bazaarvoice|bvseo).{120}', t, re.I):
        print('  ', m.group(0)[:200]); 
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
    if m:
        txt = m.group(1)
        for k in re.findall(r'"([a-zA-Z]*(?:[Rr]ating|[Rr]eview)[a-zA-Z]*)"\s*:\s*([^,}]{0,40})', txt)[:20]: print('  key', k)
for url in ['https://www.reddit.com/r/AussieFrugal/search.json?q=coles+tasty&restrict_sr=1&limit=5',
            'https://www.reddit.com/r/australia/.rss', 'https://www.productreview.com.au/c/chocolate']:
    try:
        r = c.get(url, timeout=20); print(url, r.status_code, (r.text or '')[:150].replace('\n', ' '))
    except Exception as e: print(url, e)

"""Probe: do the supermarkets' own JSON lists carry customer star ratings? (temporary)"""
import json, re
from curl_cffi import requests as cffi

def show(label, obj):
    print('=====', label)
    print(json.dumps(obj, ensure_ascii=False)[:1500])

s = cffi.Session(impersonate='chrome')
s.get('https://www.woolworths.com.au/', timeout=20)
body = {'categoryId': 'specialsgroup.3676', 'pageNumber': 1, 'pageSize': 36, 'sortType': 'TraderRelevance',
        'url': '/shop/browse/specials/half-price', 'location': '/shop/browse/specials/half-price',
        'formatObject': '{"name":"Half Price"}', 'isSpecial': True, 'isBundle': False, 'isMobile': False,
        'filters': [], 'token': '', 'gpBoost': 0, 'isHideUnavailableProducts': False,
        'isRegisteredRewardCardPromotion': False, 'enableAdReRanking': False, 'groupEdmVariants': False,
        'categoryVersion': 'v2', 'flags': {'EnableProductBoostExperiment': False}}
r = s.post('https://www.woolworths.com.au/apis/ui/browse/category', json=body, timeout=20)
print('woolies browse', r.status_code)
d = r.json()
prods = [p for b in d.get('Bundles') or [] for p in b.get('Products') or []]
print('products', len(prods))
if prods:
    print('keys', sorted(prods[0].keys()))
    rated = 0
    for p in prods:
        rt = p.get('Rating') or {}
        if rt: rated += 1
        print(p.get('Name'), '|', json.dumps(rt)[:300])
    code = prods[0].get('Stockcode')
    r2 = s.get(f'https://www.woolworths.com.au/apis/ui/product/detail/{code}', timeout=20)
    print('detail', r2.status_code)
    try:
        dd = r2.json(); show('detail keys', sorted(dd.keys()))
        for k in dd:
            if 'rat' in k.lower() or 'review' in k.lower(): show(k, dd[k])
        pr = dd.get('Product') or {}
        for k in pr:
            if 'rat' in k.lower() or 'review' in k.lower(): show('Product.'+k, pr[k])
    except Exception as e: print('detail json fail', e)

c = cffi.Session(impersonate='chrome')
r = c.get('https://www.coles.com.au/on-special?filter_Special=halfprice&sortBy=salesDescending&page=1', timeout=20)
print('coles', r.status_code)
m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text or '', re.S)
if m:
    sr = json.loads(m.group(1))['props']['pageProps'].get('searchResults') or {}
    res = [x for x in sr.get('results') or [] if x.get('_type') == 'PRODUCT']
    if res:
        print('coles keys', sorted(res[0].keys()))
        for x in res[:15]:
            print(x.get('name'), '|', {k: v for k, v in x.items() if 'rat' in k.lower() or 'review' in k.lower()})
else:
    print('coles: no next data')

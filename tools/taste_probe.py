"""Probe 6 (temporary)"""
import re, urllib.request
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'
def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': UA, 'Referer': 'https://www.canstarblue.com.au/'})
    with urllib.request.urlopen(req, timeout=30) as r: return r.read().decode('utf-8', 'replace')
js = get('https://widgets.canstar.com.au/widgets/assets/js/widgets/search/search-prod.js')
print('js len', len(js))
for m in re.finditer(r'.{120}(?:https?://|/api/|collection|\.json).{160}', js):
    print('  ', m.group(0)[:300])
t = get('https://www.canstarblue.com.au/groceries/ice-cream-tubs/')
i = t.find('Connoisseur')
txt = re.sub(r'<[^>]+>', ' ', t[i-3000:i+6000]); print(re.sub(r'\s+', ' ', txt))

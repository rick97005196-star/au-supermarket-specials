"""Probe 5 (temporary)"""
import re, urllib.request
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'
def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r: return r.geturl(), r.read().decode('utf-8', 'replace')
u, t = get('https://www.canstarblue.com.au/groceries/ice-cream-tubs/')
print('final url', u, len(t))
for kw in ['Connoisseur', 'Streets', 'Peters', 'widget', 'ratings-table', 'rating-table', 'data-rating', 'Taste']:
    print('##', kw, [m.start() for m in re.finditer(kw, t)][:12])
i = t.find('Overall satisfaction')
print(re.sub(r'\s+', ' ', t[max(0, i-9000):i+500]))
print(re.findall(r'<script[^>]+src="([^"]*(?:widget|rating)[^"]*)"', t))
print(re.findall(r'https://[a-z.]*canstar[a-z.]*/[^"\' ]*(?:api|json|rating)[^"\' ]*', t)[:20])

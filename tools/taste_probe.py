"""Probe 3: Canstar Blue grocery ratings pages (temporary)"""
import re, os, urllib.request
os.makedirs('out', exist_ok=True)
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'
def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r: return r.status, r.read().decode('utf-8', 'replace')
st, t = get('https://www.canstarblue.com.au/robots.txt'); print(st); print(t[:1500])
for slug in ['chips', 'chocolate-blocks', 'ice-cream-tubs', 'biscuits-cookies']:
    try:
        st, t = get(f'https://www.canstarblue.com.au/groceries/{slug}/')
        open(f'out/{slug}.html', 'w').write(t)
        print('=====', slug, st, len(t))
        for m in re.finditer(r'.{0,200}(?:Taste|Overall [Ss]atisfaction).{0,300}', t):
            print('  ', re.sub(r'\s+', ' ', m.group(0))[:500]); 
    except Exception as e: print(slug, e)
st, t = get('https://www.canstarblue.com.au/groceries/')
links = sorted(set(re.findall(r'href="(https://www\.canstarblue\.com\.au/groceries/[a-z0-9-]+/?)"', t)))
print('grocery links', len(links)); print('\n'.join(links))

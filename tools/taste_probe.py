"""Probe 4: Canstar Blue table structure (temporary)"""
import re, urllib.request, html as H
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36'
def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r: return r.read().decode('utf-8', 'replace')
t = get('https://www.canstarblue.com.au/groceries/chips/')
print('tables', [m.start() for m in re.finditer('<table', t)], 'len', len(t))
for kw in ['Smith', 'Red Rock', 'Kettle', 'rating', 'star']:
    print('##', kw, [m.start() for m in re.finditer(kw, t)][:15])
i = t.find('Red Rock')
print(re.sub(r'\s+', ' ', t[max(0, i-6000):i+3000]))
print('######## JSON-LD / data attrs')
for m in re.finditer(r'<script[^>]*application/(?:ld\+)?json[^>]*>(.*?)</script>', t, re.S):
    print(m.group(1)[:1500])
print('######## title/date')
print(re.findall(r'<title>(.*?)</title>', t)); print(re.findall(r'(?:dateModified|datePublished)"\s*:\s*"([^"]+)', t)[:4])
print(re.findall(r'.{100}(?:surveyed|respondents|research).{200}', t)[:4])

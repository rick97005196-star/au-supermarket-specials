"""
Saves Canstar Blue's latest grocery brand ratings (Australian consumers' satisfaction surveys, flavour/taste
is one of the rated criteria) to data/taste.json, for taste.py (好吃推薦 in the default order).

  * reads each grocery ratings page once a week at most (Canstar Blue publishes each survey once a year),
    two seconds apart; robots.txt allows these pages;
  * keeps only what the page itself states: the survey's category, year, and the rated brands "in order of
    best overall satisfaction" (only surveys with at least 4 brands);
  * a page that cannot be read or no longer has the list keeps last saved result; the update carries on.

    python scripts/fetch_taste.py [--force] [--print]
"""
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'taste.json')
BASE = 'https://www.canstarblue.com.au/groceries/{}/'
REFRESH_DAYS = 7
UA = 'Mozilla/5.0 (compatible; au-supermarket-specials/1.0; weekly read of public brand ratings)'
sys.path.insert(0, ROOT)
from taste import CATEGORIES  # noqa: E402


def note(msg):
    print(f"::notice::{msg}" if os.environ.get('GITHUB_ACTIONS') else msg)


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.geturl(), r.read().decode('utf-8', 'replace')


def _text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def parse(page):
    """{'name', 'year', 'brands': [...best first]} or None when the page has no ordered brand list."""
    m = re.search(r'in order of (?:best )?overall satisfaction\.?(.*?)(?:Find more detailed|<h[1-4])', page, re.S | re.I)
    if not m:
        return None
    brands = [_text(li) for li in re.findall(r'<li[^>]*>(.*?)</li>', m.group(1), re.S)]
    brands = [b for b in brands if b and len(b) <= 60]
    if len(brands) < 4:
        return None
    y = re.search(r'collection:\s*"[a-z_]*?(20\d\d)"', page)
    name = re.search(r'faceted_search\s*=\s*\{[^}]*?category:\s*"([^"]+)"', page, re.S)
    h1 = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
    return {'name': name.group(1) if name else (_text(h1.group(1)) if h1 else ''),
            'year': int(y.group(1)) if y else None, 'brands': brands}


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    prev = {}
    try:
        with open(OUT, encoding='utf-8') as f:
            old = json.load(f)
        prev = old.get('categories') or {}
        age = now - datetime.datetime.fromisoformat(old['fetched_at'])
        if age < datetime.timedelta(days=REFRESH_DAYS) and '--force' not in sys.argv:
            print(f"brand ratings downloaded {age.days} days ago - kept")
            return 0
    except Exception:
        pass
    cats, failed = {}, []
    for slug in CATEGORIES:
        url = BASE.format(slug)
        try:
            final, page = fetch(url)
            got = parse(page) if final.rstrip('/') == url.rstrip('/') else None
        except Exception as e:
            got = None
            print(f"{slug}: {str(e)[:60]}")
        if got:
            cats[slug] = {**got, 'url': url}
        else:
            failed.append(slug)
            if slug in prev:
                cats[slug] = prev[slug]
        time.sleep(2)
    if not cats:
        note('品牌口碑資料暫時無法下載，沿用上次的資料')
        return 0
    out = {'fetched_at': now.isoformat(timespec='seconds'), 'source': 'Canstar Blue', 'categories': cats}
    if '--print' in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    os.replace(tmp, OUT)
    note(f"品牌口碑：{len(cats)} 類" + (f"（{len(failed)} 類沒讀到新資料：{', '.join(failed)[:150]}）" if failed else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())

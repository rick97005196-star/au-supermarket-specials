# -*- coding: utf-8 -*-
"""
小黃屋（Chemist Warehouse）商品照片自動檢查 — run by scripts/check_data.py pre on every automatic update.

On 13 Dec 2026 the catalogue feed changed the shape of its photo field and every product lost its photo,
with no error anywhere. This check makes that kind of change send the owner an email (the run is marked
failed) instead of going unnoticed:
  1. the catalogue on now has 20+ products but fewer than 80% of them have a photo address, or
  2. most of a small sample of photo addresses do not load -> only a warning in the log, never an email:
     the image host can refuse GitHub's servers while visitors' browsers load the photos fine (seen 13 Dec 2026).
It never stops the update: the site goes up as usual (cards with no photo show the category icon instead).

  python scripts/chemist_photo_check.py        -> prints the result for static/data/specials.json
"""
import json
import os
import urllib.request

STORE = 'Chemist Warehouse'
MIN_ITEMS = 20       # fewer than this: too few products to judge
MIN_SHARE = 0.8      # at least this share of the catalogue should have a photo address
SAMPLE = 5           # photo addresses actually downloaded
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'


def share_problem(items):
    """Alert text when too few catalogue products have a photo address, else ''."""
    cw = [it for it in items if it.get('store') == STORE]
    if len(cw) < MIN_ITEMS:
        return ''
    with_photo = sum(1 for it in cw if (it.get('image_url') or '').startswith('https://'))
    if with_photo / len(cw) >= MIN_SHARE:
        return ''
    return (f"小黃屋商品照片異常：{len(cw)} 件只有 {with_photo} 件有照片網址（{with_photo * 100 // len(cw)}%），"
            f"可能是型錄資料格式改了（scrapers/chemist_scraper.py 的 _first_uri）")


def loads(url, timeout=20):
    try:
        # no Referer, like the site's own <img referrerpolicy="no-referrer">
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'image/avif,image/webp,image/png,image/*,*/*;q=0.8'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200 and (r.headers.get('Content-Type') or '').startswith('image/')
    except Exception:
        return False


def load_problem(items, fetch=loads):
    """Alert text when most sampled photo addresses do not load, else ''."""
    urls = [it['image_url'] for it in items if it.get('store') == STORE and (it.get('image_url') or '').startswith('https://')]
    if len(urls) < MIN_ITEMS:
        return ''
    step = max(1, len(urls) // SAMPLE)
    sample = urls[::step][:SAMPLE]
    bad = [u for u in sample if not fetch(u)]
    if len(bad) * 2 <= len(sample):
        return ''
    return f"小黃屋商品照片打不開：抽查 {len(sample)} 張有 {len(bad)} 張載入失敗（例：{bad[0]}），可能是圖片網址改了或被擋"


def check(items, fetch=loads):
    """Problems that email the owner: photo addresses missing. Photos that do not load from here are printed
    as a warning only."""
    warn = load_problem(items, fetch)
    if warn:
        print(f"::warning::{warn}（只記錄不寄信：GitHub 伺服器可能被圖片主機擋，瀏覽器通常正常）")
    return [p for p in (share_problem(items),) if p]


if __name__ == '__main__':
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data = json.load(open(os.path.join(root, 'static', 'data', 'specials.json'), encoding='utf-8'))
    items = data['items'] if isinstance(data, dict) else data
    found = check(items)
    print('\n'.join(found) or '小黃屋商品照片正常')

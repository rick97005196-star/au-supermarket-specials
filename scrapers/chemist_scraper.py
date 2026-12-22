"""
Chemist Warehouse (小黃屋): the printed catalogue (in store, about two weeks).

chemistwarehouse.com.au/catalogue shows its catalogue with the Red Pepper / Nexus viewer. The viewer reads
public JSON files; we read the same ones (2 requests per catalogue):
  1. node.nexuspublications.com.au/client/3476/catalogues/json   -> the catalogues on show, with start / finish
  2. node.nexuspublications.com.au/catalogue/<id>/page/1/regions/json -> every product on every page
     (name, catalogue price, "$X OFF RRP" / "$X OFF EDLP", picture, link to the product on chemistwarehouse.com.au)

Rules (in-store catalogue only, exact numbers only):
  * every product in the catalogue is listed at its printed price
  * a "was" price and saving are shown only when the catalogue prints the exact saving for that one product:
    "$X OFF RRP", "$X OFF EDLP" (Chemist Warehouse's own everyday low price) or "1/2 PRICE OFF RRP"
  * everything else is listed as "特價" with no was price: no saving printed, "UP TO ...", "N% OFF" without an
    amount, cashback, a whole range ("Assorted Range"), "From $X" (the cheapest of several) and
    "2 for $X" (shown as "2 for $X", never turned into a price for one)
  * anything that says online only / web only is left out
"""
import json
import os
import re
import sys
import datetime as _dt
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scrapers.regions import SPECIAL_DESC  # noqa: E402

STORE = 'Chemist Warehouse'
CLIENT_ID = '3476'
API = 'https://node.nexuspublications.com.au'
CATALOGUE_PAGE = 'https://www.chemistwarehouse.com.au/catalogue'
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Referer': 'https://app.nexuspublications.com.au/',
    'Origin': 'https://app.nexuspublications.com.au',
}
MAX_PRICE = 1000.0

_ONLINE = re.compile(r'\bonline\b|\bweb\s*only\b|\bapp\s*only\b|\bapp\s*exclusive\b', re.I)
_MONEY = r'\$\s*(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)'


def _get_json(url):
    import requests
    from scrapers.polite import request
    r = request('chemistwarehouse', lambda: requests.get(url, headers=HEADERS, timeout=40))
    if r is None or r.status_code != 200:
        print(f" Chemist Warehouse: could not read {url} ({getattr(r, 'status_code', 'no answer')})")
        return None
    try:
        return r.json()
    except ValueError:
        print(f" Chemist Warehouse: not JSON from {url}")
        return None


def _today():
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo('Australia/Sydney')).date()
    except Exception:
        return (_dt.datetime.utcnow() + _dt.timedelta(hours=10)).date()


def _date(s) -> Optional[_dt.date]:
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s or '')
    if not m:
        return None
    try:
        return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def date_range_text(start: _dt.date, end: _dt.date) -> str:
    """'Thu 12 Nov 2026 - Wed 25 Nov 2026' (the same form as the Coles / Woolworths weeks)."""
    f = lambda d: f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"
    return f"{f(start)} - {f(end)}"


def pick_catalogues(catalogues, today=None) -> Tuple[Optional[dict], Optional[dict]]:
    """(the catalogue on now, the next one already published). By the catalogue's own dates."""
    today = today or _today()
    dated = []
    for c in catalogues or []:
        s, e = _date(c.get('start')), _date(c.get('finish'))
        if s and e and s <= e and c.get('nid_1'):
            dated.append((s, e, c))
    now = [x for x in dated if x[0] <= today <= x[1]]
    later = sorted([x for x in dated if x[0] > today], key=lambda x: x[0])
    cur = max(now, key=lambda x: x[0]) if now else None
    nxt = later[0] if later else None
    return cur, nxt


def catalogues_on_now(catalogues, today=None) -> List[tuple]:
    """Every catalogue that is on today, the one that started last first (the same one pick_catalogues gives).
    Two can be on at once (a short extra catalogue beside the main one); all of them are read, so the
    products of the older one do not leave the site while it is still on in the shops."""
    today = today or _today()
    now = []
    for c in catalogues or []:
        s, e = _date(c.get('start')), _date(c.get('finish'))
        if s and e and s <= today <= e and c.get('nid_1'):
            now.append((s, e, c))
    return sorted(now, key=lambda x: x[0], reverse=True)


def _money(s) -> float:
    return float(s.replace(',', ''))


def saving_of(price: float, desc: str) -> Tuple[float, str]:
    """(saving, description) from the catalogue's saving text, or (0, '') when there is no exact saving.
    The description says what the saving is measured against (RRP or Chemist Warehouse's everyday price)."""
    text = ' '.join((desc or '').split())
    up = text.upper()
    if not text or 'CASHBACK' in up:
        return 0.0, ''
    m = re.search(_MONEY + r'\s*OFF\s*(RRP|EDLP|EVERYDAY\s+LOW\s+PRICE)', text, re.I)
    if m and not re.search(r'UP\s*TO\s*' + _MONEY + r'\s*OFF', text, re.I):
        save = round(_money(m.group(1)), 2)
        basis = 'RRP' if m.group(2).upper() == 'RRP' else 'EDLP'
    elif re.search(r'(?<!UP TO )(?<!BETTER THAN )\b1/2\s*PRICE\s*OFF\s*RRP', up) and 'UP TO' not in up:
        save, basis = round(price, 2), 'RRP'
    else:
        return 0.0, ''
    if save <= 0 or save > MAX_PRICE:
        return 0.0, ''
    label = f"Save ${save:.2f} off RRP" if basis == 'RRP' else f"Save ${save:.2f} off everyday price"
    if round(price + save, 2) > 0 and save / (price + save) >= 0.495:
        label += ' (1/2 price)'
    return save, label


def _first_uri(v) -> str:
    """The first link in a Nexus field. The feed has used several shapes for the same field:
    '[{"uri": "https://..."}]' (a JSON text), [{"uri": ...}], ["https://..."] (since the 14 Dec 2026 catalogue)
    and a bare "https://..." text. All of them are read, so a change of shape never empties the pictures again."""
    if isinstance(v, str):
        t = v.strip()
        if t.startswith('[') or t.startswith('{'):
            try:
                v = json.loads(t)
            except ValueError:
                return ''
        else:
            return _fix_link(t)
    if isinstance(v, dict):
        v = [v]
    if isinstance(v, list) and v:
        first = v[0]
        if isinstance(first, dict):
            first = first.get('uri') or first.get('url') or ''
        if isinstance(first, str):
            return _fix_link(first.strip())
    return ''


def _fix_link(u: str) -> str:
    # the 14 Dec 2026 feed writes "https://www.www.chemistwarehouse.com.au/buy/..." (a typo in the feed)
    return re.sub(r'^(https?://)(?:www\.)+', r'\1www.', u) if 'chemistwarehouse' in u else u


def items_from_regions(regions) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Catalogue products -> site items. Also returns how many were left out and why."""
    out, skipped, seen = [], {}, set()
    skip = lambda why: skipped.__setitem__(why, skipped.get(why, 0) + 1)
    for r in regions or []:
        if not isinstance(r, dict) or r.get('field_region_type') != 'product':
            continue
        title = ' '.join((r.get('field_product_title') or '').split())
        desc = r.get('field_product_description') or ''
        try:
            price = round(float(str(r.get('field_product_price') or '').replace(',', '').replace('$', '')), 2)
        except ValueError:
            price = 0.0
        if not title or not (0 < price <= MAX_PRICE):
            skip('no name or price'); continue
        if _ONLINE.search(title) or _ONLINE.search(desc):
            skip('online only'); continue
        sym = ' '.join(str(r.get('field_currency_symbol') or '$').split()).lower()
        multi = re.match(r'^(\d+)\s*for\b', sym)            # "2 for $36.99": the price is for 2 items
        from_price = sym.startswith('from')                     # "From $9.99": the cheapest item of several
        whole_range = re.search(r'\b(?:assorted|selected|range)\b', title, re.I)
        save, label = saving_of(price, desc)
        if save <= 0 or multi or from_price or whole_range:
            # in the catalogue, but no exact saving for this one product: listed at its printed price as
            # "特價" (SPECIAL_DESC), with no was price -- nothing is worked out or guessed
            save, label = 0.0, SPECIAL_DESC
            skip('listed with no saving (none printed, or not exact)')
        if multi:
            price_display = f"{multi.group(1)} for ${price:.2f}"
        elif from_price:
            price_display = f"From ${price:.2f}"
        else:
            price_display = f"${price:.2f}"
        url = _first_uri(r.get('field_product_buynow'))
        if not re.match(r'^https://(?:www\.)?chemistwarehouse\.com\.au/(?:buy/\d+/|search\?|shop-online/)', url):
            url = 'https://www.chemistwarehouse.com.au/search?query=' + quote_plus(title)
        img = _first_uri(r.get('field_product_image')) or _first_uri(r.get('field_product_image_url'))
        if not img.startswith('https://'):
            img = ''
        key = title.lower()
        if key in seen:
            skip('same product twice'); continue
        seen.add(key)
        out.append({
            'title': title,
            'price': price,
            'price_display': price_display,
            'was_price': round(price + save, 2) if save > 0 else 0.0,
            'save_amount': save,
            'discount_desc': label,
            'unit_price': '',
            'image_url': img,
            'category': '',
            'product_url': url,
            'store_category': '',
        })
    return out, skipped


def read_catalogue(cat: dict) -> Tuple[List[Dict[str, Any]], str]:
    s, e = _date(cat.get('start')), _date(cat.get('finish'))
    regions = _get_json(f"{API}/catalogue/{cat['nid_1']}/page/1/regions/json?_format=json")
    if regions is None:
        return [], ''
    items, skipped = items_from_regions(regions)
    rng = date_range_text(s, e)
    why = '、'.join(f"{k} {v}" for k, v in skipped.items()) or 'none'
    print(f" Chemist Warehouse '{cat.get('title')}' ({rng}): {len(items)} products listed; notes: {why}")
    return items, rng


def scrape_chemist_warehouse() -> Dict[str, Dict[str, Any]]:
    """{'listed': the official catalogue list was read, 'current' / 'next': {'items', 'date_range', 'read_failed'}}"""
    out = {'listed': False, 'current': {'items': [], 'date_range': ''}, 'next': {'items': [], 'date_range': ''}}
    cats = _get_json(f"{API}/client/{CLIENT_ID}/catalogues/json?_format=json")
    if not isinstance(cats, list):
        return out
    out['listed'] = True
    cur, nxt = pick_catalogues(cats)
    on_now = catalogues_on_now(cats)
    listed = '；'.join(f"{c.get('title')} {c.get('start')}～{c.get('finish')}" for c in cats if isinstance(c, dict))
    print(f"::notice::Chemist Warehouse 官方型錄清單共 {len(cats)} 本（{listed or '無'}），今天有效 {len(on_now)} 本")
    if not cur:
        print(" Chemist Warehouse: no current catalogue listed")
    else:
        items, rng, failed, seen = [], '', False, set()
        for i, picked in enumerate(on_now):
            got, r = read_catalogue(picked[2])
            if i == 0:
                rng = r            # the newest catalogue gives the dates shown
            failed = failed or not got
            for it in got:         # the same product in two catalogues: the newer catalogue's price
                if it['title'].lower() not in seen:
                    seen.add(it['title'].lower())
                    items.append(it)
        if len(on_now) > 1:
            print(f" Chemist Warehouse: {len(on_now)} catalogues are on today, {len(items)} products together")
        # one of several unread: nothing is saved this time (the saved catalogue stays), read again next update
        out['current'] = {'items': [] if failed else items, 'date_range': rng, 'read_failed': failed}
    if not nxt:
        print(" Chemist Warehouse: no next catalogue listed")
    else:
        items, rng = read_catalogue(nxt[2])
        out['next'] = {'items': items, 'date_range': rng, 'read_failed': not items}
    return out


if __name__ == '__main__':
    r = scrape_chemist_warehouse()
    for k, v in r.items():
        print(k, v['date_range'], len(v['items']))
        for it in v['items'][:10]:
            print('  ', it['price'], it['was_price'], it['discount_desc'], '|', it['title'])

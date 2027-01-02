import sqlite3
import datetime
import json
import os

from scrapers.regions import EVERYDAY_DESC, SPECIAL_DESC, REGULAR_DESC, is_everyday, is_regular

os.makedirs('static/data', exist_ok=True)

conn = sqlite3.connect('data/specials.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()

# the supermarket's own aisle and indicative-state pricing fields (older databases do not have them yet)
_cols = {r[1] for r in c.execute("PRAGMA table_info(specials)").fetchall()}
_aisle_col = "store_category" if 'store_category' in _cols else "'' AS store_category"
_basis_col = "price_basis" if 'price_basis' in _cols else "'' AS price_basis"
_state_col = "price_state" if 'price_state' in _cols else "'' AS price_state"
_pupd_col = "price_updated_at" if 'price_updated_at' in _cols else "'' AS price_updated_at"
c.execute(f"""
    SELECT id, store, period, date_range, category, title, price, price_display,
           unit_price, was_price, save_amount, discount_desc, image_url, product_url,
           regions, region_prices, sale_from, {_aisle_col}, {_basis_col}, {_state_col}, {_pupd_col}
    FROM specials
    WHERE price > 0 AND ((save_amount > 0 OR was_price > price) OR store = 'ALDI' OR discount_desc LIKE ? OR discount_desc IN (?, ?))
    ORDER BY id ASC
""", (EVERYDAY_DESC + '%', SPECIAL_DESC, REGULAR_DESC))
rows = c.fetchall()
items = [dict(r) for r in rows]

# State availability (compact keys, only when needed): rg = states where it is on special,
# rp = {state: prices} where that state's price differs. No rg = every state.
from scrapers.regions import clean_desc
for it in items:
    it['discount_desc'] = clean_desc(it.get('discount_desc'), it.get('save_amount'))
    sf = it.pop('sale_from', '') or ''
    if sf:
        it['sf'] = sf          # ALDI: on sale from this date (YYYY-MM-DD)
    for _pk in ('price_basis', 'price_state', 'price_updated_at'):
        _pv = (it.pop(_pk, '') or '').strip()
        if _pv:
            it[_pk] = _pv
    rg = it.pop('regions', '') or ''
    rp = it.pop('region_prices', '') or ''
    if rg:
        it['rg'] = rg.split(',')
    if rp:
        try:
            it['rp'] = json.loads(rp)
            for v in it['rp'].values():
                if isinstance(v, dict) and v.get('discount_desc'):
                    v['discount_desc'] = clean_desc(v['discount_desc'], v.get('save_amount'))
        except Exception:
            pass

# ---- One offer = one card ----
# 1) the same product written slightly differently (footnote marks, Nando's / Nando’s)
from scrapers.regions import clean_title
import re as _re2
_seen = {}
_dedup = []
for it in items:
    it['title'] = clean_title(it['title'])
    k = (it['store'], it['period'], it['title'].lower(), round(it['price'] or 0, 2))
    if k in _seen:
        if it.get('store_category') and not _seen[k].get('store_category'):
            _seen[k]['store_category'] = it['store_category']     # keep the aisle from either copy
        continue
    _seen[k] = it
    _dedup.append(it)
# 2) Woolworths / Coles: the catalogue lists a whole range ("Pringles Potato Chips 134g") while the website
#    lists each flavour at the same price -> keep the website's individual products, drop the range line
_STOP = {'from', 'the', 'dept', 'deli', 'fridge', 'freezer', 'bakery', 'aisle', 'health', 'food', 'varieties',
         'variety', 'range', 'or', 'and', 'pk', 'pack', 'each', 'selected', 'bottle', 'bottles', 'cans', 'can', 'x',
         'litre', 'litres', 'l', 'ml', 'g', 'kg', 'with'}
def _toks(t):
    t = _re2.sub(r'\s[–-]\s*from the .*$', '', t.lower())
    words = _re2.findall(r"[a-z0-9']+", t)
    return {w for w in words if w not in _STOP and not _re2.fullmatch(r'\d+(?:\.\d+)?(?:g|kg|ml|l|litre|pk)?', w)}
def _nums(t):
    return set(_re2.findall(r'\d+(?:\.\d+)?', t.lower()))
_WEB = {'Woolworths': 'woolworths.com.au', 'Coles': 'coles.com.au'}
_web = {}
for it in _dedup:
    if it['store'] in _WEB and _WEB[it['store']] in (it.get('product_url') or ''):
        _web.setdefault((it['store'], it['period'], round(it['price'] or 0, 2)), []).append(it)
items = []
_dropped = 0
for it in _dedup:
    if it['store'] in _WEB and 'salefinder' in (it.get('product_url') or '') and 'rg' not in it:
        ta, na = _toks(it['title']), _nums(it['title'])
        dup = False
        for w in _web.get((it['store'], it['period'], round(it['price'] or 0, 2)), []):
            tb, nb = _toks(w['title']), _nums(w['title'])
            if not ta or not tb:
                continue
            first_a = it['title'].lower().split()[0]
            first_b = w['title'].lower().split()[0]
            if first_a.rstrip("'s") != first_b.rstrip("'s"):
                continue                      # different brand
            if na and nb and not (na & nb):
                continue                      # different size / pack
            if len(ta & tb) / len(ta | tb) >= 0.6 or ta <= tb:
                dup = True
                if w.get('discount_desc') == SPECIAL_DESC and (it.get('was_price') or 0) > (it['price'] or 0):
                    # the website's "SPECIAL" shows no saving; the catalogue line for the same deal does
                    w.update(was_price=it['was_price'], discount_desc=it['discount_desc'],
                             save_amount=it.get('save_amount') or round(it['was_price'] - it['price'], 2))
        if dup:
            _dropped += 1
            continue
    items.append(it)
print(f"Duplicates removed: {len(_seen) and (len(rows) - len(_dedup))} same-name, {_dropped} catalogue ranges already listed by flavour")

# Load translations if available
trans_path = 'static/data/translations.json'
translations = {}
if os.path.exists(trans_path):
    with open(trans_path, 'r', encoding='utf-8') as f:
        try:
            translations = json.load(f)
        except Exception:
            translations = {}

import categories
from categories import classify_for_store, is_popular_product, calculate_popularity_score
categories.HINTED.clear()
categories.GUESSED.clear()

# translations are also found for slightly renamed products (footnote marks, quote style, spaces)
_tr_norm = {}
for _k, _v in translations.items():
    _tr_norm.setdefault(_re2.sub(r'\s+', ' ', clean_title(_k)).strip().lower(), _v)

for it in items:
    t = it.get('title', '')
    # rules first; products no rule knows: the AI's answer, then the supermarket's own aisle
    it['category'] = classify_for_store(it.get('store'), t, it.pop('store_category', '') or '', it.get('product_url') or '')
    it['is_popular'] = is_popular_product(t)
    it['popularity_score'] = calculate_popularity_score(it)
    tr = translations.get(t) or _tr_norm.get(_re2.sub(r'\s+', ' ', t).strip().lower())
    if tr:
        it['translations'] = {k: tr[k] for k in ('zh', 'ja', 'ko') if tr.get(k)}

# ---- What visitors really look at moves products up (anonymous counts, see interest.py) ----
from interest import apply_best_sellers, apply_interest, apply_retailer_rank, load_interest, load_retailer_ranks
_interest, _interest_total = load_interest()
_moved = apply_interest(items, _interest, _interest_total)
print(f"Visitor interest: {len(_interest)} products counted (weighted total {_interest_total:.0f}), {_moved} specials moved up")
# 超市推薦順序: where each special sits in Coles' / Woolworths' own website list (the "popular" sort shows that order)
_ranks = load_retailer_ranks()
print(f"Supermarket list order: {apply_retailer_rank(items, _ranks)} specials ranked")
# 熱門: what Australians buy most at Coles (its best-seller order) moves those products and brands up
print(f"Coles best sellers: {apply_best_sellers(items, _ranks)} specials moved up")
# 本週熱門: the specials discussed most on OzBargain this week come first on the website (strict matching, buzz.py)
from buzz import apply_buzz, load_deals
_deals = load_deals()
print(f"This week's discussions: {len(_deals)} OzBargain deals, {apply_buzz(items, _deals, skip=lambda it: is_everyday(it) or is_regular(it))} specials matched")
# 好吃推薦: brands Australians rate best in Canstar Blue's grocery surveys (strict matching, taste.py)
from taste import apply_taste, load_taste
_taste = load_taste()
print(f"Brand ratings: {len(_taste)} food surveys, {apply_taste(items, _taste)} specials of a top-3 brand")

# Everyday low prices and regular prices are not specials: never "熱門暢銷", never in the best-sellers at the top
# (-1, not 0: the website recomputes a score of 0 itself)
_everyday = _regular = 0
for it in items:
    if is_everyday(it) or is_regular(it):
        it['popularity_score'] = -1
        _everyday += is_everyday(it)
        _regular += is_regular(it)
print(f"Everyday low prices: {_everyday} items, regular prices: {_regular} items")

# ---- "熱門暢銷" badge: only the top ~10% per category, max 2 per brand, so the badge stays meaningful ----
import math, re as _re
HOUSE_BRANDS = {'coles', 'woolworths', 'macro', 'essentials'}
def _brand(title):
    words = _re.sub(r"[^a-z0-9&' ]", ' ', (title or '').lower()).split()
    if not words:
        return ''
    # two-word brands like "red rock", "tip top", "dairy farmers", "tim tam"
    return ' '.join(words[:2]) if words[0] in HOUSE_BRANDS or len(words[0]) <= 3 else words[0]

groups = {}
for it in items:
    it['is_popular'] = False
    if (it.get('popularity_score') or 0) > 0:
        groups.setdefault((it.get('period'), it.get('category')), []).append(it)
for (period, cat), members in groups.items():
    size = sum(1 for x in items if x.get('period') == period and x.get('category') == cat)
    quota = max(1, min(20, math.ceil(size * 0.10)))
    per_brand = {}
    picked = 0
    for it in sorted(members, key=lambda x: -(x.get('popularity_score') or 0)):
        b = _brand(it.get('title'))
        if per_brand.get(b, 0) >= 2:
            continue
        per_brand[b] = per_brand.get(b, 0) + 1
        it['is_popular'] = True
        picked += 1
        if picked >= quota:
            break
print(f"Popular badge: {sum(1 for x in items if x['is_popular'])} of {len(items)} items")

# 60 天最低價: record this update's prices and give each product its lowest price of the last 60 days (price_history.py)
from price_history import apply_history
_rec, _ph = apply_history(items)
print(f"Price history: {_rec} prices recorded, {_ph} products with a 60-day comparison")

# Two files: every visitor downloads this week's (mostly on mobile data); next week's only when it is
# looked at or starts. Compact JSON. specials-next.json is always written, also empty, so an old one never stays.
# Site-wide anti-wipeout guard on static/data/specials.json: never overwrite a supermarket's valid current-week
# data with 0 items or an abnormal >60% same-week collapse.
_current = [it for it in items if it.get('period') != 'next']
_next = [it for it in items if it.get('period') == 'next']
_prev_cur_path = 'static/data/specials.json'
if os.path.exists(_prev_cur_path):
    try:
        with open(_prev_cur_path, 'r', encoding='utf-8') as _pf:
            _prev_cur = json.load(_pf)
        if isinstance(_prev_cur, list) and _prev_cur:
            for _st in ('Woolworths', 'Coles', 'ALDI'):
                _old_s = [x for x in _prev_cur if isinstance(x, dict) and x.get('store') == _st]
                _new_s = [x for x in _current if x.get('store') == _st]
                if not _old_s:
                    continue
                _old_rng = next((x.get('date_range') for x in _old_s if x.get('date_range')), '')
                _new_rng = next((x.get('date_range') for x in _new_s if x.get('date_range')), '')
                _same_wk = bool(_old_rng and _new_rng and _old_rng == _new_rng)
                if len(_new_s) == 0 or (len(_old_s) >= 20 and _same_wk and len(_new_s) < len(_old_s) * 0.4):
                    print(f"::warning::Export anti-wipeout guard: {_st} kept {len(_old_s)} previous items (export had {len(_new_s)})")
                    _current = [x for x in _current if x.get('store') != _st] + _old_s
    except Exception as _e:
        print(f"[WARN] Export anti-wipeout check skipped: {_e}")
items = _current + _next
for _name, _part in (('specials.json', _current), ('specials-next.json', _next)):
    with open('static/data/' + _name, 'w', encoding='utf-8') as f:
        json.dump(_part, f, ensure_ascii=False, separators=(',', ':'))
    print(f"Exported {len(_part)} specials to static/data/{_name} (with translations)")

# How the products no rule recognised were placed (read by scripts/check_data.py; not published)
_report = {'ai': [], 'aisle': [], 'guessed': []}
for it in items:
    t = it.get('title', '')
    how = categories.HINTED.get(t) or ('guessed' if t in categories.GUESSED else '')
    if how:
        _report[how].append({'title': t, 'store': it.get('store'), 'period': it.get('period'), 'category': it.get('category')})
with open('data/category_report.json', 'w', encoding='utf-8') as f:
    json.dump(_report, f, ensure_ascii=False, indent=1)
print(f"Products no rule recognised: {len(_report['ai'])} placed by the AI, {len(_report['aisle'])} by the "
      f"supermarket's aisle, {len(_report['guessed'])} guessed")

# Also generate stats.json
import database
stats = database.get_stats()
# Numbers for every state (the website shows the visitor's own state): region_stats.py
from region_stats import apply_region_stats
# "Next week" must never show this week's dates (happens when only ALDI has published next week)
def _shift_week(rng, days=7):
    import re as _r
    m = _r.findall(r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*(\d{4})?', rng or '')
    if len(m) < 2:
        return ''
    try:
        y = m[1][2] or str(datetime.date.today().year)
        s0 = datetime.datetime.strptime(f"{m[0][0]} {m[0][1]} {m[0][2] or y}", "%d %b %Y").date() + datetime.timedelta(days=days)
        e0 = datetime.datetime.strptime(f"{m[1][0]} {m[1][1]} {y}", "%d %b %Y").date() + datetime.timedelta(days=days)
    except ValueError:
        return ''
    f = lambda d: f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"
    return f"{f(s0)} - {f(e0)}"
if stats['next'].get('total') and stats['next'].get('date_range') == stats['current'].get('date_range'):
    stats['next']['date_range'] = _shift_week(stats['current']['date_range']) or stats['next']['date_range']
apply_region_stats(stats, items)
# The weeks in specials-next.json: the site knows when next week starts without downloading it
stats['next_ranges'] = sorted({it['date_range'] for it in _next if it.get('date_range')})
# When the specials were last refreshed (UTC, ISO format) - shown on the site as "updated x hours ago"
# Notices for visitors (shown above the products, app.js renderStoreNotices):
#  * a supermarket website is down (scrapers/site_status.py) - e.g. Woolworths 8 Dec 2026, cyber incident:
#    only its printed catalogue can be read, so it has far fewer products than usual
#  * this week's Coles website lists are still being read (scripts/catch_up.py, written just before this),
#    or the Coles website has refused us for hours (only the catalogue and the pages read so far are shown)
stats['notices'] = []
stats['store_pricing'] = {}
try:
    from scrapers import site_status as _ss
    _since = _ss.outage('woolworths')
    _w_ind = [it for it in _current if it.get('store') == 'Woolworths' and it.get('price_basis') == 'indicative_state']
    if _w_ind:
        _w_state = _w_ind[0].get('price_state') or 'QLD'
        _w_upd = max((it.get('price_updated_at') or '' for it in _w_ind), default='')
        stats['store_pricing']['Woolworths'] = {
            'price_basis': 'indicative_state',
            'price_state': _w_state,
            'updated_at': _w_upd,
            'source': 'browse.woolworths.com.au',
        }
        stats['notices'].append({
            'store': 'Woolworths',
            'kind': 'indicative_state',
            'state': _w_state,
            'since': _since or '',
            'updated_at': _w_upd,
        })
    elif _since:
        stats['notices'].append({'store': 'Woolworths', 'kind': 'website_down', 'since': _since})
except Exception as _e:
    print(f"[WARN] website status not read: {_e}")
try:
    with open('data/catch_up.json', encoding='utf-8') as _f:
        _cu = json.load(_f)
    # refused for long (9-13 Dec 2026: days): "complete within a day" would not be true - say what is shown.
    # After 2 days of refusal catch-up mode is off (no extra updates), but the notice stays while it refuses us.
    _cref = _ss.failing_since('coles', 6)
    if (_cu.get('needed') or _cref) and any(w.startswith('Coles') for w in _cu.get('why') or []):
        stats['notices'].append({'store': 'Coles', 'kind': 'refused', 'since': _cref} if _cref
                                else {'store': 'Coles', 'kind': 'filling'})
except Exception:
    pass
stats['data_updated_at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
with open('static/data/stats.json', 'w', encoding='utf-8') as f:
    json.dump(stats, f, ensure_ascii=False, indent=2)

print("Exported stats to static/data/stats.json")
conn.close()

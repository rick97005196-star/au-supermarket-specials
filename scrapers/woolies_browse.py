# -*- coding: utf-8 -*-
"""
Woolworths temporary browse site (https://browse.woolworths.com.au/) scraper — QLD indicative state pricing.

Why: Woolworths' main website (www.woolworths.com.au) shut down online shopping and sign-in in Dec 2026
following a cyber incident. While main-site JSON APIs remain closed, Woolworths opened a no-login Shopify
browse site at https://browse.woolworths.com.au/ with state selection (we fix QLD) showing indicative
state pricing ("Prices shown are indicative based on the typical prices across your state or territory").

Endpoints (public Shopify Liquid views used by the site's own state-specials.js / gl-catalogue-read.js):
  * Specials:
      1) GET https://browse.woolworths.com.au/collections/specials
         -> reads <div data-offers-page data-qld-source="/collections/..." data-qld-size="...">
      2) GET https://browse.woolworths.com.au{qld_source}?view=promo-qld&page={page}
         -> ~236-250 QLD offer cards per page (half price, price cuts, fresh specials, lower shelf price,
            seasonal price, everyday low price), ~22 pages (~5,200+ items total).
  * Regular (non-special) prices:
      GET https://browse.woolworths.com.au/collections/{slug}/ww-range-qld?view=range-qld&page={page}
      -> ~250 QLD products per page across food departments; plain shelf items have data-saving="false"
         and data-program="false" (no special/everyday badge).

Every item keeps explicit state-reference metadata so the website can clearly label indicative state
pricing + update date, and cleanly switch back to store-accurate main-site pricing once www.woolworths.com.au
restores online shopping:
  price_basis      = 'indicative_state'
  price_state      = 'QLD'
  price_updated_at = 'YYYY-MM-DD' (Brisbane date)
  price_source     = 'browse.woolworths.com.au'
"""
import html
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from categories import classify_product  # noqa: E402
from scrapers.polite import request as polite_request  # noqa: E402
from scrapers.regions import (  # noqa: E402
    EVERYDAY_DESC,
    ItemList,
    REGULAR_DESC,
    SPECIAL_DESC,
    _brisbane_today,
)

BROWSE_BASE = 'https://browse.woolworths.com.au'
SPECIALS_URL = f'{BROWSE_BASE}/collections/specials'
DEFAULT_STATE = 'QLD'
PRICE_BASIS = 'indicative_state'
SOURCE_NAME = 'browse.woolworths.com.au'
FALLBACK_QLD_SPECIALS_SOURCE = '/collections/robis-test-qld'

# Food departments on browse.woolworths.com.au (verified live: 9 collections, ~9,000 QLD items, ~41 pages)
BROWSE_FOOD = [
    ('fruit-veg', 'Fruit & Veg'),
    ('meat-seafood', 'Poultry, Meat & Seafood'),
    ('deli-entertaining', 'Deli'),
    ('eggs-fridge', 'Dairy, Eggs & Fridge'),
    ('bakery', 'Bakery'),
    ('frozen-food', 'Freezer'),
    ('snacks-confectionery', 'Snacks & Confectionery'),
    ('pantry', 'Pantry'),
    ('drinks', 'Drinks'),
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-AU,en;q=0.9',
}

_STOCKCODE_RE = re.compile(r'-(\d+)$')
_PRICE_RE = re.compile(r'\$\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)')
_WAS_RE = re.compile(r'(?:range\s+)?was\s*\$\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)', re.I)
_MULTI_RE = re.compile(r'\b(\d+)\s*for\s*\$\s*(\d+(?:\.\d{1,2})?)', re.I)
_UNIT_PRICE_RE = re.compile(r'\$\s*(\d+(?:\.\d{1,2})?)\s*/\s*(.+)')
_ONLINE_RE = re.compile(r'online\s*only|online\s*exclusive|everyday\s*market|marketplace', re.I)


def make_session():
    """Browser-like HTTP session (curl_cffi preferred, requests fallback)."""
    try:
        from curl_cffi import requests as cffi_requests
        return cffi_requests.Session(impersonate='chrome')
    except Exception:
        import requests
        s = requests.Session()
        s.headers.update(HEADERS)
        return s


def _get(session, url, timeout=25, requester=None):
    req = requester or polite_request
    return req('woolworths_browse', lambda: session.get(url, timeout=timeout))


def _norm_img(src: str) -> str:
    src = (src or '').strip()
    if src.startswith('//'):
        return 'https:' + src
    if src.startswith('/'):
        return BROWSE_BASE + src
    return src


def _parse_money(text: str) -> float:
    m = _PRICE_RE.search(text or '')
    if not m:
        return 0.0
    try:
        return round(float(m.group(1).replace(',', '')), 2)
    except ValueError:
        return 0.0


def _stockcode_of(handle: str, offer_id: str) -> str:
    m = _STOCKCODE_RE.search(handle or '')
    if m:
        return m.group(1)
    return str(offer_id or '').strip()


def _aisle_text(aisles_attr: str, kind_attr: str, default_dept: str = '') -> str:
    parts = []
    for tok in (aisles_attr or '').split(','):
        tok = tok.strip()
        if not tok or tok.startswith('robis-test-') or tok.startswith('ww-range-'):
            continue
        parts.append(tok.replace('-', ' '))
    if kind_attr:
        parts.append(kind_attr.strip())
    if default_dept and not parts:
        parts.append(default_dept)
    return ' '.join(parts).strip()


def _extract_unit_price(inner: BeautifulSoup) -> Tuple[str, float, str]:
    """Return (unit_str, unit_value, unit_measure) from the first pricing .gl-tile__cup (ignoring 'Weight: ...')."""
    for el in inner.select('.gl-tile__cup'):
        txt = re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip()
        m = _UNIT_PRICE_RE.search(txt)
        if m:
            val = float(m.group(1))
            measure = m.group(2).strip()
            return f'${val:.2f} / {measure}', val, measure
    return '', 0.0, ''


def discover_specials_source(session, state: str = DEFAULT_STATE) -> Tuple[str, int]:
    """Read the live state specials collection path (e.g. /collections/robis-test-qld) from /collections/specials."""
    st = (state or DEFAULT_STATE).strip().lower()
    r = _get(session, SPECIALS_URL, timeout=25)
    if r is None or r.status_code != 200:
        return (FALLBACK_QLD_SPECIALS_SOURCE if st == 'qld' else ''), 0
    soup = BeautifulSoup(r.text or '', 'html.parser')
    root = soup.select_one('[data-offers-page]')
    if root:
        src = (root.get(f'data-{st}-source') or '').strip()
        size_raw = (root.get(f'data-{st}-size') or '').strip()
        try:
            size = int(size_raw)
        except ValueError:
            size = 0
        if src:
            return src, size
    return (FALLBACK_QLD_SPECIALS_SOURCE if st == 'qld' else ''), 0


def parse_offer_template(
    tpl,
    *,
    state: str = DEFAULT_STATE,
    updated_at: str = '',
    rank: int = 0,
    default_dept: str = '',
    mode: str = 'specials',
) -> Optional[Dict[str, Any]]:
    """Parse one <template data-offer> card from browse.woolworths.com.au into a specials or regular item dict."""
    if tpl is None:
        return None
    if tpl.get('data-outside-offer-state') is not None:
        return None
    if str(tpl.get('data-stock') or 'true').strip().lower() == 'false':
        return None

    title = html.unescape(str(tpl.get('data-name') or '')).strip()
    handle = str(tpl.get('data-handle') or '').strip()
    offer_id = str(tpl.get('data-offer') or '').strip()
    if not title or not handle or _ONLINE_RE.search(title):
        return None

    saving_flag = str(tpl.get('data-saving') or '').strip().lower() == 'true'
    program_flag = str(tpl.get('data-program') or '').strip().lower() == 'true'

    # Fast skip for regular mode before parsing inner HTML
    if mode == 'regular' and (saving_flag or program_flag):
        return None

    inner = BeautifulSoup(tpl.decode_contents(), 'html.parser')

    # Price (prefer exact integer cents in data-price, fallback to rendered .gl-tile__price)
    price = 0.0
    raw_cents = str(tpl.get('data-price') or '').strip()
    if raw_cents.isdigit():
        price = round(int(raw_cents) / 100.0, 2)
    if price <= 0:
        p_el = inner.select_one('.gl-tile__price')
        price = _parse_money(p_el.get_text(' ', strip=True) if p_el else '')
    if price <= 0:
        return None

    # Roundel & tags & was price
    rd_el = inner.select_one('[data-roundel]')
    roundel = (rd_el.get('data-roundel') or '').strip().lower() if rd_el else ''
    tag_texts = [re.sub(r'\s+', ' ', x.get_text(' ', strip=True)).strip() for x in inner.select('.gl-tag')]
    tag_texts = [t for t in tag_texts if t]
    joined_tags = ' '.join(tag_texts)
    if _ONLINE_RE.search(joined_tags):
        return None

    was_el = inner.select_one('.gl-tile__was')
    was_text = re.sub(r'\s+', ' ', was_el.get_text(' ', strip=True)).strip() if was_el else ''
    was_m = _WAS_RE.search(was_text)
    was_price = round(float(was_m.group(1).replace(',', '')), 2) if was_m else 0.0

    # Unit price & per-kg display
    unit_str, unit_val, unit_meas = _extract_unit_price(inner)
    per_kg = unit_meas.upper() == '1KG' and unit_val > 0 and abs(unit_val - price) < 0.01
    price_display = f'${price:.2f} kg' if per_kg else f'${price:.2f} ea'

    # Image & product URL
    img_el = inner.select_one('.gl-tile__image img') or inner.select_one('img:not(.gl-tile__roundel)')
    image_url = _norm_img(img_el.get('src') if img_el else '')
    link_el = inner.select_one('a[href*="/products/"]')
    href = (link_el.get('href') or '').strip() if link_el else ''
    product_url = (BROWSE_BASE + href) if href.startswith('/') else (href or f'{BROWSE_BASE}/products/{handle}')

    stockcode = _stockcode_of(handle, offer_id)
    aisle = _aisle_text(tpl.get('data-aisles') or '', tpl.get('data-kind') or '', default_dept)
    cat = classify_product(title, aisle or default_dept, product_url)
    st_upper = (state or DEFAULT_STATE).strip().upper()
    upd = updated_at or _brisbane_today().isoformat()

    meta = {
        'price_basis': PRICE_BASIS,
        'price_state': st_upper,
        'price_updated_at': upd,
        'price_source': SOURCE_NAME,
    }

    if mode == 'regular':
        # Plain shelf prices only: no special roundel, no was price above price, no offer tag
        if roundel or was_price > price + 0.004 or tag_texts:
            return None
        return {
            'id': 'w' + stockcode,
            'store': 'Woolworths',
            'title': title,
            'price': price,
            'price_display': price_display,
            'unit_price': unit_str,
            'was_price': 0.0,
            'save_amount': 0.0,
            'discount_desc': REGULAR_DESC,
            'image_url': image_url,
            'product_url': product_url,
            'category': cat,
            'store_category': aisle,
            **meta,
        }

    # --- Specials / Everyday Low Price / Lower Shelf Price / Seasonal Price mode ---
    lower_tags = [t.lower() for t in tag_texts]
    multi_m = _MULTI_RE.search(joined_tags)
    save_amount = 0.0
    discount_desc = ''

    if multi_m:
        n, deal = int(multi_m.group(1)), float(multi_m.group(2))
        if not (n >= 2 and 0 < deal < n * price - 0.009):
            return None
        was_price = round(n * price, 2)
        price = round(deal, 2)
        save_amount = round(was_price - price, 2)
        price_display = f'{n} for ${price:.2f}'
        discount_desc = price_display
    elif any('everyday low price' in lt for lt in lower_tags) and not (was_price > price + 0.004):
        was_price = 0.0
        save_amount = 0.0
        discount_desc = EVERYDAY_DESC
    elif any('lower shelf price' in lt for lt in lower_tags):
        if not (was_price > price + 0.004):
            return None
        save_amount = round(was_price - price, 2)
        discount_desc = 'Lower Shelf Price'
    elif any('seasonal price' in lt for lt in lower_tags):
        if not (was_price > price + 0.004):
            return None
        save_amount = round(was_price - price, 2)
        discount_desc = 'Seasonal Price'
    elif was_price > price + 0.004:
        save_amount = round(was_price - price, 2)
        if roundel in ('half-price', 'better-than-half-price') or price <= was_price * 0.55:
            # Guard against item_rules: only label 1/2 PRICE when math actually matches <= 55% of was_price
            discount_desc = '1/2 PRICE' if price <= was_price * 0.55 else f'Save ${save_amount:.2f}'
        else:
            discount_desc = f'Save ${save_amount:.2f}'
    elif saving_flag or roundel in ('fresh-special', 'special'):
        # Fresh produce / specials with no "was" price (e.g. Strawberries $2.50 fresh-special)
        was_price = 0.0
        save_amount = 0.0
        discount_desc = SPECIAL_DESC
    else:
        return None

    return {
        'store': 'Woolworths',
        'category': cat,
        'store_category': aisle,
        'title': title,
        'price': price,
        'price_display': price_display,
        'unit_price': unit_str,
        'was_price': was_price,
        'save_amount': save_amount,
        'discount_desc': discount_desc,
        'image_url': image_url,
        'product_url': product_url,
        'rank': rank,
        **meta,
    }


def parse_browse_page(
    html_text: str,
    *,
    state: str = DEFAULT_STATE,
    updated_at: str = '',
    rank_start: int = 1,
    default_dept: str = '',
    mode: str = 'specials',
) -> Tuple[List[Dict[str, Any]], int, int, str]:
    """Parse one browse view HTML page.
    Returns (items, total_pages, source_total, range_view_state)."""
    soup = BeautifulSoup(html_text or '', 'html.parser')
    grp = soup.select_one('[data-offer-pages]')
    total_pages = 0
    source_total = 0
    range_view = ''
    if grp:
        try:
            total_pages = int(grp.get('data-offer-pages') or 0)
        except ValueError:
            total_pages = 0
        try:
            source_total = int(grp.get('data-source-total') or 0)
        except ValueError:
            source_total = 0
        range_view = str(grp.get('data-range-view') or '').strip().upper()

    templates = soup.select('template[data-offer]')
    items = []
    for idx, tpl in enumerate(templates):
        it = parse_offer_template(
            tpl,
            state=state,
            updated_at=updated_at,
            rank=rank_start + idx,
            default_dept=default_dept,
            mode=mode,
        )
        if it:
            items.append(it)
    return items, total_pages, source_total, range_view


def scrape_woolies_browse_specials(
    state: str = DEFAULT_STATE,
    max_pages: Optional[int] = None,
    session=None,
) -> ItemList:
    """Fetch Woolworths specials & offers for `state` (default QLD) from browse.woolworths.com.au."""
    st = (state or DEFAULT_STATE).strip().upper()
    st_low = st.lower()
    updated_at = _brisbane_today().isoformat()
    products = ItemList()
    products.state = st
    products.updated_at = updated_at
    products.source = SOURCE_NAME
    products.pages_read = 0
    products.total_pages = 0
    products.source_total = 0

    s = session or make_session()
    source_path, expected_total = discover_specials_source(s, st)
    if not source_path:
        print(f"::warning::Woolworths browse ({st}): could not discover specials source on {SPECIALS_URL}")
        return products

    seen_titles = set()
    page = 1
    limit = max_pages if max_pages is not None else 50
    rank_cursor = 1

    while page <= limit:
        url = f'{BROWSE_BASE}{source_path}?view=promo-{st_low}&page={page}'
        r = _get(s, url, timeout=30)
        if r is None or r.status_code != 200:
            code = 'refused/unreachable' if r is None else r.status_code
            print(f"::warning::Woolworths browse ({st}) specials stopped at page {page} ({code})")
            break

        page_items, total_pages, source_total, range_view = parse_browse_page(
            r.text,
            state=st,
            updated_at=updated_at,
            rank_start=rank_cursor,
            mode='specials',
        )
        if range_view and range_view != st:
            print(f"::warning::Woolworths browse expected state {st}, got {range_view} at page {page} - stopping")
            break
        if total_pages:
            products.total_pages = total_pages
        if source_total:
            products.source_total = source_total
        elif expected_total and not products.source_total:
            products.source_total = expected_total

        products.pages_read += 1
        rank_cursor += 250

        added = 0
        for it in page_items:
            k = it['title'].lower()
            if k in seen_titles:
                continue
            seen_titles.add(k)
            products.append(it)
            added += 1

        if page == 1 or page % 5 == 0 or (total_pages and page >= total_pages):
            print(
                f"Woolworths browse ({st}) specials page {page}/{total_pages or '?'}: "
                f"+{added} items (total {len(products)}, indicative state pricing as of {updated_at})",
                flush=True,
            )

        if not page_items and (not total_pages or page >= total_pages):
            products.complete = True
            break
        if total_pages and page >= total_pages:
            products.complete = True
            break
        page += 1

    return products


def browse_regular_page(
    session,
    dep_slug: str,
    dep_name: str,
    page: int,
    *,
    state: str = DEFAULT_STATE,
    updated_at: str = '',
    row_fields: Tuple[str, ...] = ('id', 'title', 'price', 'price_display', 'unit_price', 'image_url', 'product_url', 'category'),
    requester=None,
) -> Optional[Tuple[List[List[Any]], bool]]:
    """Read one page of QLD regular (non-special) prices for a food department on browse.woolworths.com.au.
    Returns (rows, more_pages) or None on network/block error — matching woolies_regular.browse()."""
    st = (state or DEFAULT_STATE).strip().upper()
    st_low = st.lower()
    upd = updated_at or _brisbane_today().isoformat()
    url = f'{BROWSE_BASE}/collections/{dep_slug}/ww-range-{st_low}?view=range-{st_low}&page={page}'
    r = _get(session, url, timeout=30, requester=requester)
    if r is None or r.status_code != 200:
        code = 'refused/unreachable' if r is None else r.status_code
        print(f"::warning::Woolworths browse ({st}) regular stopped ({code}) at {dep_name} ({dep_slug}) page {page}")
        return None
    items, total_pages, _source_total, range_view = parse_browse_page(
        r.text,
        state=st,
        updated_at=upd,
        default_dept=dep_name,
        mode='regular',
    )
    if range_view and range_view != st:
        print(f"::warning::Woolworths browse regular expected state {st}, got {range_view} at {dep_slug} page {page}")
        return None
    rows = [[it[k] for k in row_fields] for it in items]
    more = bool(total_pages) and page < total_pages
    return rows, more


def _cli(argv):
    dry = '--dry-run' in argv
    max_pages = 2 if dry else None
    for i, a in enumerate(argv):
        if a == '--max-pages' and i + 1 < len(argv) and argv[i + 1].isdigit():
            max_pages = int(argv[i + 1])
    state = DEFAULT_STATE
    for i, a in enumerate(argv):
        if a == '--state' and i + 1 < len(argv):
            state = argv[i + 1].upper()
    s = make_session()
    print(f"=== Woolworths Browse Dry-Run (state={state}, max_pages={max_pages}) ===")
    items = scrape_woolies_browse_specials(state=state, max_pages=max_pages, session=s)
    half = sum(1 for x in items if '1/2' in (x.get('discount_desc') or ''))
    cuts = sum(1 for x in items if (x.get('save_amount') or 0) > 0 and '1/2' not in (x.get('discount_desc') or ''))
    edlp = sum(1 for x in items if x.get('discount_desc') == EVERYDAY_DESC)
    plain = sum(1 for x in items if x.get('discount_desc') == SPECIAL_DESC)
    print(
        f"Specials summary: {len(items)} items ({items.pages_read}/{items.total_pages} pages, "
        f"half={half}, cuts/was={cuts}, everyday={edlp}, fresh/plain={plain}, "
        f"state={items.state}, updated_at={items.updated_at}, basis={PRICE_BASIS})"
    )
    for sample in items[:3]:
        print("  special sample:", {k: sample[k] for k in ('title', 'price', 'was_price', 'discount_desc', 'price_basis', 'price_state', 'price_updated_at', 'product_url')})

    reg_rows, more = browse_regular_page(s, 'bakery', 'Bakery', 1, state=state, updated_at=items.updated_at) or ([], False)
    print(f"Regular sample (bakery p1, more={more}): {len(reg_rows)} plain regular items")
    for row in reg_rows[:3]:
        print("  regular sample:", row[:4], row[6])
    return 0 if items and reg_rows else 1


if __name__ == '__main__':
    sys.exit(_cli(sys.argv[1:]))

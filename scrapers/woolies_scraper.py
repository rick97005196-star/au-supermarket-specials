import requests
from bs4 import BeautifulSoup
import re
import html
import os
import sys
from typing import List, Dict, Any

# Ensure project root is in sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from categories import classify_product

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-AU,en;q=0.9',
}

BASE_URL = 'https://www.salefinder.com.au'

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'scripts'))
from item_rules import looks_online_market as _looks_online_market  # noqa: E402

# ---- Robust HTTP: behave like a real Chrome browser and retry, so a busy/blocked moment
#      on the catalogue site doesn't make a whole weekly update fail ----
import threading as _threading
_LOCAL = _threading.local()

def _session():
    # one browser-like session per thread (several states' catalogues are read in parallel)
    s = getattr(_LOCAL, 'session', None)
    if s is None:
        try:
            from curl_cffi import requests as _cffi_requests
            s = _cffi_requests.Session(impersonate='chrome')
        except Exception:
            s = requests.Session()
            s.headers.update(HEADERS)
        _LOCAL.session = s
    return s

def _get(url, timeout=20, **kwargs):
    """Polite GET on the catalogue site (paced, one browser identity, stops when refused).
    Returns the response, or None when the site is refusing us / unreachable."""
    from scrapers.polite import request
    return request('salefinder', lambda: _session().get(url, timeout=timeout, **kwargs))

def pick_current_and_next(catalogues, today=None):
    """Choose this week's and next week's catalogue by their dates (Australian time),
    not by catalogue number, so the Wednesday switch-over is never late.
    Falls back to catalogue-number order when dates can't be read."""
    import datetime as _dt
    if today is None:
        try:
            from zoneinfo import ZoneInfo
            today = _dt.datetime.now(ZoneInfo('Australia/Sydney')).date()
        except Exception:
            today = (_dt.datetime.utcnow() + _dt.timedelta(hours=10)).date()

    def parse(rng):
        m = re.findall(r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*(\d{4})?', rng or '')
        if len(m) < 2:
            return None
        year_end = int(m[1][2]) if m[1][2] else today.year
        year_start = int(m[0][2]) if m[0][2] else year_end
        try:
            s = _dt.datetime.strptime(f"{m[0][0]} {m[0][1]} {year_start}", "%d %b %Y").date()
            e = _dt.datetime.strptime(f"{m[1][0]} {m[1][1]} {year_end}", "%d %b %Y").date()
            if s > e:  # e.g. "30 Dec - 5 Jan 2027"
                s = s.replace(year=s.year - 1)
            return s, e
        except ValueError:
            return None

    dated = [(parse(c.get('date_range')), c) for c in catalogues]
    if not dated or any(d is None for d, _ in dated):
        by_id = sorted(catalogues, key=lambda x: x['id'])
        return (by_id[0] if by_id else None), (by_id[1] if len(by_id) > 1 else None)

    current = [c for (s, e), c in dated if s <= today <= e]
    upcoming = sorted([(s, c) for (s, e), c in dated if s > today], key=lambda x: x[0])
    cur = max(current, key=lambda c: c['id']) if current else None
    nxt = upcoming[0][1] if upcoming else None
    if cur is None:
        # nothing covers today (e.g. site still lists only last week) -> newest one that has started
        started = sorted([(s, c) for (s, e), c in dated if s <= today], key=lambda x: x[0])
        cur = started[-1][1] if started else (upcoming.pop(0)[1] if upcoming else None)
        if nxt is cur:
            nxt = None
    return cur, nxt

def parse_price(text: str) -> float:
    match = re.search(r'\$(\d+(?:\.\d{2})?)', text)
    return float(match.group(1)) if match else 0.0

def clean_date_range(text: str) -> str:
    """Extract clean date range like '16 Sep 2026 - 22 Sep 2026'"""
    m = re.search(r'(\d{1,2}\s+[A-Za-z]{3}(?:\s+\d{4})?\s*-\s*\d{1,2}\s+[A-Za-z]{3}\s+\d{4})', text)
    if m:
        return m.group(1)
    return text.replace('Offer valid', '').strip()

def discover_woolies_catalogues(postcode_id=None, region=None, known_dates=None) -> List[Dict[str, Any]]:
    """Discovers available Woolworths catalogues (this week and next week preview)."""
    catalogues = []
    try:
        if postcode_id:
            from scrapers.regions import fetch_region_page
            page = fetch_region_page(f"{BASE_URL}/Woolworths-catalogue", postcode_id, region)
            if page is None:
                return []
        else:
            r0 = _get(f"{BASE_URL}/Woolworths-catalogue")
            if r0 is None or r0.status_code != 200:
                return []
            page = r0.text
        soup = BeautifulSoup(page, 'html.parser')
        
        links = soup.find_all('a', href=re.compile(r'/woolworths-catalogue/.+/\d+/catalogue2'))
        if region:
            # only this state's own catalogue (not Liquorland, not regional-town versions)
            from scrapers.regions import filter_region_links
            pairs = []
            for l in links:
                m = re.search(r'-catalogue/([^/]+)/\d+/catalogue2', l.get('href', ''))
                if m:
                    pairs.append((m.group(1), l))
            keep = {id(l) for _, l in filter_region_links(pairs, region, exact_prefix='weekly-catalogue')}
            links = [l for l in links if id(l) in keep]
        seen_ids = set()
        
        for link in links:
            href = link.get('href', '')
            cat_id_match = re.search(r'/(\d+)/catalogue2', href)
            if not cat_id_match:
                continue
            cat_id = cat_id_match.group(1)
            if cat_id in seen_ids:
                continue
            seen_ids.add(cat_id)

            list_url = f"{BASE_URL}{href}".replace('/catalogue2', '/list')
            # a catalogue seen before: its dates are already known, no need to open it again
            if known_dates and str(cat_id) in known_dates:
                catalogues.append({'id': int(cat_id), 'url': list_url, 'date_range': known_dates[str(cat_id)], 'soup': None})
                continue
            cat_r = _get(list_url)
            if cat_r is None or cat_r.status_code != 200:
                continue
            cat_soup = BeautifulSoup(cat_r.text, 'html.parser')
            
            date_el = cat_soup.select_one('.sf-catalogue-dates, .sale-dates')
            date_str = clean_date_range(date_el.get_text(strip=True)) if date_el else ""

            catalogues.append({
                'id': int(cat_id),
                'url': list_url,
                'date_range': date_str,
                'soup': cat_soup
            })

        catalogues.sort(key=lambda x: x['id'])
    except Exception as e:
        print(f"::warning::Woolworths catalogue discovery failed: {e}")

    return catalogues

def scrape_woolies_catalogue_items(base_list_url: str, initial_soup: BeautifulSoup, max_pages: int = 50) -> List[Dict[str, Any]]:
    """Scrapes products from a specific Woolworths catalogue list URL across pages."""
    from scrapers.regions import ItemList, is_everyday_price, everyday_desc
    products = ItemList()
    seen_ids = set()

    for page in range(1, max_pages + 1):
        try:
            if page == 1 and initial_soup:
                soup = initial_soup
            else:
                page_url = f"{base_list_url}?qs={page},,,,"
                r = _get(page_url)
                if r is None or r.status_code != 200:
                    break                       # refused / failed: NOT complete, read again next time
                soup = BeautifulSoup(r.text, 'html.parser')

            items = soup.select('.item-landscape')
            if not items:
                products.complete = True        # past the last page: the whole catalogue was read
                break

            for item in items:
                img_tag = item.select_one('.item-image')
                item_id = img_tag.get('data-itemid') if img_tag else None
                if item_id and item_id in seen_ids:
                    continue
                if item_id:
                    seen_ids.add(item_id)

                name_elem = item.select_one('.item-name')
                title = ""
                if img_tag and img_tag.get('data-itemname'):
                    title = img_tag.get('data-itemname')
                elif name_elem:
                    title = name_elem.get_text(strip=True)

                if not title:
                    continue

                desc_elem = item.select_one('.item-description')
                discount_desc = desc_elem.get_text(strip=True) if desc_elem else ""

                # Strictly exclude online only items
                if 'online only' in title.lower() or 'online only' in discount_desc.lower() or 'everyday market' in title.lower():
                    continue

                href = name_elem.get('href', '') if name_elem else ''
                product_url = f"{BASE_URL}{href}" if href.startswith('/') else href
                category = "Groceries"
                if href:
                    parts = [p.replace('-', ' ') for p in href.split('/') if p]
                    category = " ".join(parts[1:4])

                img = item.select_one('.item-image img')
                image_url = img.get('src', '') if img else ''
                if image_url and not image_url.startswith('http'):
                    image_url = f"https:{image_url}" if image_url.startswith('//') else f"{BASE_URL}{image_url}"

                price_box = item.select_one('.price-options')
                price_text = ""
                was_price = 0.0
                save_amount = 0.0
                price = 0.0
                everyday = False

                if price_box:
                    full_text = price_box.get_text(separator=' ', strip=True)
                    everyday = is_everyday_price(full_text)
                    price_elem = price_box.select_one('.price')
                    price_text = price_elem.get_text(strip=True) if price_elem else ""
                    price = parse_price(price_text) if price_text else parse_price(full_text)
                    now_m = re.search(r'\bNow\s+\$(\d+(?:\.\d{2})?)', full_text, re.IGNORECASE)
                    if now_m:   # "Price Drop, Was on 22/09 $50.00 Now $42.00"
                        price = float(now_m.group(1))
                    
                    was_match = re.search(r'Was(?:\s+on\s+[\d/]+)?\s+\$(\d+(?:\.\d{2})?)', full_text, re.IGNORECASE)  # also "Price Drop, Was on 22/09 $50.00 Now $42.00"
                    if was_match:
                        was_price = float(was_match.group(1))

                    save_match = re.search(r'Save\s+(?:from\s+|up\s+to\s+)?\$(\d+(?:\.\d{2})?)', full_text, re.IGNORECASE)
                    if save_match:
                        save_amount = float(save_match.group(1))

                if was_price > price > 0 and save_amount == 0.0:
                    save_amount = round(was_price - price, 2)
                elif save_amount > 0 and was_price == 0.0 and price > 0:
                    was_price = round(price + save_amount, 2)

                lower_desc = discount_desc.lower()
                if lower_desc.startswith('offers apply') or 'while stocks last' in lower_desc or 'specials not available' in lower_desc:
                    discount_desc = f"Save ${save_amount:.2f}" if save_amount > 0 else ""
                elif not discount_desc and save_amount > 0:
                    discount_desc = f"Save ${save_amount:.2f}"

                if was_price == 0 and ('1/2' in discount_desc or 'half' in discount_desc.lower()) and price > 0:
                    was_price = round(price * 2, 2)
                    save_amount = price

                # Only include products with real discounts, plus the "Everyday Low Price" items
                # - other non-discounted catalogue items are left out
                if save_amount <= 0 and (was_price <= price or was_price == 0):
                    if not (everyday and price > 0):
                        continue
                    discount_desc = everyday_desc(discount_desc)

                # Everyday Market products advertised in the catalogue are online only (scripts/item_rules.py)
                if _looks_online_market('Woolworths', product_url, html.unescape(title), price):
                    continue

                products.append({
                    'store': 'Woolworths',
                    'title': html.unescape(title),
                    'price': price,
                    'price_display': price_text or f"${price:.2f}",
                    'was_price': was_price,
                    'save_amount': save_amount,
                    'discount_desc': discount_desc,
                    'unit_price': '',
                    'image_url': image_url,
                    'category': category,
                    'product_url': product_url
                })

        except Exception as e:
            print(f"Error scraping Woolworths catalogue page {page}: {e}")
            break

    return products

# The Woolworths website closed after its December 2026 cyber incident: since about 15 Dec 2026 every
# address (the data API too) answers "200 OK" with one HTML page ("Woolworths stores are open and trading
# for Christmas ... online services are temporarily shut down"), and Woolworths said on 16 Dec 2026 that
# online services return only in 2027. The old reader took that for a normal answer: the website was
# recorded as working, no notice was shown, and every update still sent ~38 requests to it.
# Now an HTML page where data (JSON) should be = the website is closed: we stop asking it for the rest
# of this update (like a 503), and site_status records an outage, so the site shows its notice.
CLOSED_REASON = 'website closed (HTTP 200 notice page instead of data)'


def closed_page(r):
    """True when Woolworths answered a data request with an ordinary web page instead of data."""
    if r is None or getattr(r, 'status_code', 0) != 200:
        return False
    ctype = str((getattr(r, 'headers', None) or {}).get('content-type', '') or '').lower()
    if 'json' in ctype:
        return False
    try:
        head = (r.text or '')[:2000].lstrip().lower()
    except Exception:
        return False
    return head.startswith('<!doctype html') or head.startswith('<html') or 'text/html' in ctype


def _mark_closed():
    from scrapers import polite
    polite.mark_blocked('woolworths', CLOSED_REASON)


def scrape_woolies_online_half_price(max_pages: int = 100) -> List[Dict[str, Any]]:
    """Fetches ALL real in-store Half Price specials from Woolworths official API, strictly excluding online-only/marketplace."""
    import time
    from scrapers.regions import ItemList
    products = ItemList()
    seen_names = set()
    raw_seen = set()
    url = 'https://www.woolworths.com.au/apis/ui/Search/products'
    page = 1
    excluded_online_count = 0

    # Woolworths blocks plain python-requests (403) from cloud servers such as GitHub Actions.
    # curl_cffi mimics a real Chrome browser, which the site accepts, so the update is fully automatic.
    try:
        from curl_cffi import requests as cffi_requests
        session = cffi_requests.Session(impersonate='chrome')
        print("Woolies API: using curl_cffi (Chrome impersonation)")
    except Exception:
        session = requests.Session()
        session.headers.update(HEADERS)
        print("Woolies API: curl_cffi not installed, falling back to requests")
    try:
        from scrapers.polite import request as _polite
        _polite('woolworths', lambda: session.get('https://www.woolworths.com.au/', timeout=20))  # session cookies first
    except Exception as e:
        print(f"Woolies homepage warm-up failed: {e}")
    
    # The official "Half Price" specials page (shop/browse/specials/half-price) is the complete list.
    # The old "half price" text search missed ~20 products a week, so it is only the fallback now.
    use_category = True
    while page <= max_pages:
        try:
            if use_category:
                body = {
                    'categoryId': 'specialsgroup.3676', 'pageNumber': page, 'pageSize': 36,
                    'sortType': 'TraderRelevance', 'url': '/shop/browse/specials/half-price',
                    'location': '/shop/browse/specials/half-price', 'formatObject': '{"name":"Half Price"}',
                    'isSpecial': True, 'isBundle': False, 'isMobile': False, 'filters': [], 'token': '',
                    'gpBoost': 0, 'isHideUnavailableProducts': False, 'isRegisteredRewardCardPromotion': False,
                    'enableAdReRanking': False, 'groupEdmVariants': False, 'categoryVersion': 'v2',
                    'flags': {'EnableProductBoostExperiment': False},
                }
                r = _polite('woolworths', lambda: session.post('https://www.woolworths.com.au/apis/ui/browse/category', json=body, timeout=20))
                if r is None:
                    print('Woolies half-price list: website refused us - stopping (saved list is used)')
                    break
                if closed_page(r):
                    _mark_closed()
                    print('Woolies half-price list: the website shows a "closed" notice page instead of data - stopping (saved list is used)')
                    break
                if r.status_code != 200 or not (r.json().get('Bundles') if r.status_code == 200 else None):
                    if page == 1:
                        print(f"Woolies half-price page unavailable (status {r.status_code}), using search instead")
                        use_category = False
                        continue
            else:
                params = {
                    'SearchTerm': 'half price',
                    'PageSize': 36,
                    'PageNumber': page
                }
                r = _polite('woolworths', lambda: session.get(url, params=params, timeout=20))
                if r is None:
                    print('Woolies search: website refused us - stopping (saved list is used)')
                    break
            if r.status_code != 200:
                print(f"Woolies API status {r.status_code} at page {page}, stopping.")
                break
            if closed_page(r):
                _mark_closed()
                print('Woolies search: the website shows a "closed" notice page instead of data - stopping (saved list is used)')
                break
            data = r.json()
            bundles = (data.get('Bundles') if use_category else data.get('Products')) or []
            if not bundles:
                print(f"Woolies reached end of Half Price specials at page {page - 1}.")
                products.complete = True
                break
            # The list API keeps answering after the last page (it repeats products), so the end is
            # where a page brings no product we have not seen yet, or the total count is reached.
            codes = {str(pr.get('Stockcode') or pr.get('Name') or '') for b0 in bundles for pr in (b0.get('Products') or [])}
            new_codes = codes - raw_seen
            raw_seen.update(codes)
            if codes and not new_codes:
                print(f"Woolies reached end of Half Price specials at page {page - 1} (page {page} repeats earlier products).")
                products.complete = True
                break
            total = data.get('TotalRecordCount') or 0
            last_page = bool(total) and page * 36 >= int(total)
                
            page_added = 0
            for bi, b in enumerate(bundles):
                for pr in b.get('Products', []):
                    # STRICT IN-STORE ONLY CHECK: Exclude online-only and marketplace products
                    if pr.get('IsOnlineOnly') is True or pr.get('IsMarketProduct') is True or pr.get('ThirdPartyProductInfo'):
                        excluded_online_count += 1
                        continue

                    code = str(pr.get('Stockcode', ''))
                    name = (pr.get('Name') or '').strip()
                    if not name or name.lower() in seen_names:
                        continue

                    # Check title for online-only indicators
                    if 'online only' in name.lower() or 'everyday market' in name.lower():
                        excluded_online_count += 1
                        continue

                    seen_names.add(name.lower())
                    
                    # IN-STORE prices only. Never fall back to the online Price/WasPrice:
                    # the site lists specials you can get in the shop, not online-only deals.
                    if pr.get('InstoreWasPrice') is None:
                        excluded_online_count += 1
                        continue
                    was_price = float(pr.get('InstoreWasPrice') or 0)
                    if pr.get('InstorePrice') is None:
                        # On the official Half Price page but sold out at the reference store today:
                        # still a half-price special in other stores (Woolworths runs these nationally)
                        if not use_category:
                            excluded_online_count += 1
                            continue
                        price = round(was_price / 2, 2)
                    else:
                        price = float(pr.get('InstorePrice') or 0)

                    # Strictly half price in store: in-store price <= 55% of in-store was price
                    # (the InstoreIsOnSpecial flag is sometimes false for catalogue half-price items,
                    #  so the in-store prices themselves are the source of truth)
                    if not (was_price > 0 and 0 < price <= was_price * 0.55):
                        continue
                        
                    pkg = (pr.get('PackageSize') or '').strip()
                    full_title = f"{name} {pkg}".strip() if pkg and pkg not in name else name
                    
                    save_amt = round(was_price - price, 2)
                    img = pr.get('LargeImageFile') or pr.get('MediumImageFile') or ''
                    
                    # Product link
                    slug = re.sub(r'[^a-zA-Z0-9]+', '-', name).strip('-').lower()
                    prod_url = f"https://www.woolworths.com.au/shop/productdetails/{code}/{slug}" if code else f"https://www.woolworths.com.au/shop/search/products?searchTerm={requests.utils.quote(name)}"

                    # Determine category with full department metadata
                    attrs = pr.get('AdditionalAttributes', {})
                    dept = attrs.get('piesdepartmentnamesjson', '')
                    cat_json = attrs.get('piescategorynamesjson', '')
                    sap = attrs.get('sapcategoryname', '')
                    raw_cat = f"{dept} {cat_json} {sap}".strip()
                    cat = classify_product(full_title, raw_cat, prod_url)
                    
                    # Unit price
                    unit_p = pr.get('CupPrice')
                    unit_m = pr.get('CupMeasure')
                    unit_str = f"${unit_p} / {unit_m}" if unit_p and unit_m else ""
                    
                    products.append({
                        'store': 'Woolworths',
                        'category': cat,
                        # Woolworths' own department / aisle: used when no category rule knows the product
                        'store_category': re.sub(r'[\[\]"]', ' ', raw_cat).strip(),
                        'title': full_title,
                        'price': price,
                        # deli / meat counter items are priced per kg (the unit price equals the price)
                        'price_display': f"${price:.2f} kg" if (str(unit_m or '').upper() == '1KG' and unit_p and abs(float(unit_p) - price) < 0.01) else f"${price:.2f} ea",
                        'unit_price': unit_str,
                        'was_price': was_price,
                        'save_amount': save_amt,
                        'discount_desc': '1/2 PRICE',
                        'image_url': img,
                        'product_url': prod_url,
                        'rank': (page - 1) * 36 + bi + 1,     # position in Woolworths' own list
                    })
                    page_added += 1
            
            if page % 5 == 0 or page_added == 0:
                print(f"Woolies Half Price page {page}: added {page_added} items (Total: {len(products)})")
            if last_page:
                print(f"Woolies reached the last Half Price page ({page}, {total} products listed).")
                products.complete = True
                break
            page += 1
        except Exception as e:
            print(f"Error fetching Woolies online half price page {page}: {e}")
            break
            
    print(f"Scraped {len(products)} online Half Price specials from Woolworths API across {page - 1} pages.")
    return products

def woolies_switching(now=None):
    """Wednesday midnight to 6am Brisbane: Woolworths' website still lists LAST week's specials for a
    few hours after the new week starts (seen 14 Oct 2026: at 1am the Half Price list was last week's,
    by 7am it was the new one). In these hours a list read from the website is only kept once it no
    longer matches last week's titles (still_last_week); until then the site keeps showing the new
    week's catalogue with the lasting prices prepared before Wednesday."""
    import datetime as _dt
    local = (now or _dt.datetime.utcnow()) + _dt.timedelta(hours=10)
    return local.weekday() == 2 and local.hour < 6


def woolies_week_start(now=None):
    """The Wednesday this Woolworths week started (Brisbane date). Unlike coles_week_start() there is
    no one-hour grace: a list accepted at Wednesday 00:30 must be filed under the NEW week."""
    import datetime as _dt
    local = (now or _dt.datetime.utcnow()) + _dt.timedelta(hours=10)
    return (local.date() - _dt.timedelta(days=(local.weekday() - 2) % 7)).isoformat()


def still_last_week(fresh, last_week_titles):
    """True when at least half of the titles just read were in last week's list: the website has not
    switched to the new week yet (at a real switch only ~32% of the titles stayed, seen 28 Oct 2026)."""
    titles = {it['title'].lower() for it in fresh}
    return not titles or len(titles & set(last_week_titles)) >= len(titles) / 2


WOOLIES_MEMORY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'woolies_web.json')
WOOLIES_REFRESH_HOURS = 6


def woolies_half_price_remembered():
    """The Woolworths half-price list for this week, read politely.
    A complete read is kept for the week and only refreshed every few hours; when a read is
    interrupted (site refused us), the items read are ADDED to the saved list, nothing is lost.
    Wednesday before 6am the list is read but only kept once it is no longer last week's."""
    import json, time as _time
    week = woolies_week_start()
    mem = {'week': week, 'items': {}, 'last_full': 0}
    try:
        with open(WOOLIES_MEMORY, encoding='utf-8') as f:
            old = json.load(f)
        if old.get('week') == week:
            mem = old
    except Exception:
        old = {}
    now = _time.time()
    if mem['items'] and now - float(mem.get('last_full') or 0) < WOOLIES_REFRESH_HOURS * 3600:
        print(f"Woolies half-price list: read completely {int((now - mem['last_full']) / 60)} min ago - using the saved list ({len(mem['items'])} specials)")
        return list(mem['items'].values())
    switching = woolies_switching() and not mem['items']
    last_titles = old.get('items') or {}
    # Wednesday before 6am: three pages first show whether the website has switched (every 10 min until it has)
    if switching and still_last_week(scrape_woolies_online_half_price(max_pages=3), last_titles):
        print("Woolies half-price list: Wednesday before 6am, the website still lists last week - not read this run")
        return []
    fresh = scrape_woolies_online_half_price(max_pages=300)
    complete = getattr(fresh, 'complete', False) and len(fresh) >= 50
    if switching and (not complete or still_last_week(fresh, last_titles)):
        # the file is left as it is: last week's titles stay the reference for the next run
        # shortcut: with no saved list from last week a complete read is accepted as the new week, fine while
        # auto_update.yml commits the memory file every run; revisit if that step is ever removed
        print(f"Woolies half-price list: Wednesday before 6am, {len(fresh)} read - still last week's list or incomplete, not kept")
        return []
    if complete:
        mem['items'] = {it['title'].lower(): it for it in fresh}       # full list: replaces the old one
        mem['last_full'] = now
        print(f"Woolies half-price list: read completely ({len(fresh)} specials) and saved")
    else:
        for it in fresh:
            mem['items'][it['title'].lower()] = it
        print(f"Woolies half-price list: read interrupted ({len(fresh)} read) - {len(mem['items'])} specials kept for this week")
    os.makedirs(os.path.dirname(WOOLIES_MEMORY), exist_ok=True)
    with open(WOOLIES_MEMORY, 'w', encoding='utf-8') as f:
        json.dump(mem, f, ensure_ascii=False, indent=0, sort_keys=True)
    return list(mem['items'].values())


# ---- The other Woolworths specials lists (beyond Half Price) ----
# Woolworths' own specials page has more lists than Half Price. These add fresh food, multi-buys and
# everyday low prices, which the half-price list and the printed catalogue mostly miss:
#   slug on woolworths.com.au, list id, list name, kind
WOOLIES_GROUPS = [
    ('seasonal-price', 'specialsgroup.3721', 'Seasonal Price', 'was'),          # e.g. fruit & veg in season ("Was $4")
    ('lower-shelf-price', 'specialsgroup.3694', 'Lower Shelf Price', 'was'),    # lasting price cuts ("Was $3.30 - 25/08")
    ('buy-more-save-more', 'specialsgroup.3668', 'Buy More Save More', 'multi'),  # "2 for $12.00"
    ('everyday-low-price', 'specialsgroup.3673', 'Everyday Low Price', 'everyday'),
] + [
    # Plain price cuts ("Save $0.80", was $2.55 now $1.75) are in no list above: Woolworths shows them only in each
    # department's specials list (checked from GitHub on 21 Nov 2026: about 1,100 in the first 3 pages of 14
    # departments, none of them read before). Half price and multi-buys there are left to their own lists ('cut').
    (f'{d}/{d}-specials', f'{nid}_SPECIALS', 'Specials', 'cut') for d, nid in [
        ('fruit-veg', '1-E5BEE36E'), ('poultry-meat-seafood', '1_D5A2236'), ('deli', '1_3151F6F'),
        ('dairy-eggs-fridge', '1_6E4F4E4'), ('bakery', '1_DEB537E'), ('freezer', '1_ACA2FC2'),
        ('snacks-confectionery', '1_717445A'), ('pantry', '1_39FD49C'), ('international-foods', '1_F229FBE'),
        ('drinks', '1_5AF3A0A'), ('beer-wine-spirits', '1_8E4DA6F'), ('health-wellness', '1_9851658'),
        ('baby', '1_717A94B'), ('pet', '1_61D6FEB')]
    # not beauty, personal care, cleaning: 3,000-6,300 products each, mostly Everyday Market sellers (online only),
    # which would add about 40 minutes to every full read. 14 lists = about 8,800 products, about 18 minutes.
]
WOOLIES_GROUP_REFRESH_HOURS = 12      # these lists change slowly: read each one at most twice a day
WOOLIES_CUT_REFRESH_HOURS = 24        # the department lists are long (about 18 minutes): once a day

_WAS_TAG = re.compile(r'was\s*\$\s*(\d+(?:\.\d{1,2})?)', re.I)
_MULTI_TAG = re.compile(r'\b(\d+)\s*for\s*\$\s*(\d+(?:\.\d{1,2})?)', re.I)


def _cut_offer(price, was, tag):
    """A plain price cut from a department's specials list -> (was, "Save $X"), or None: no saving, half price
    (the Half Price list has it, with its own rules) or a multi-buy (the Buy More Save More list has it)."""
    try:
        price, was = float(price or 0), float(was or 0)
    except (TypeError, ValueError):
        return None
    if not (price > 0 and was > price + 0.004) or price <= was * 0.55 or _MULTI_TAG.search(tag or ''):
        return None
    return was, f'Save ${was - price:.2f}'


def _woolies_tag_text(pr):
    """The offer text Woolworths prints on a product ("Was $3.30 - 25/08/2026", "2 for $12.00")."""
    parts = []
    for key in ('CentreTag', 'HeaderTag', 'FooterTag'):
        tag = pr.get(key)
        if isinstance(tag, dict):
            parts += [str(tag.get('TagContent') or ''), str(tag.get('Content') or '')]
    text = html.unescape(' '.join(parts))
    m = re.search(r'title="([^"]+)"', text)           # multi-buys keep the offer in a link title
    return (m.group(1) + ' ' if m else '') + re.sub(r'<[^>]+>', ' ', text)


def scrape_woolies_specials_group(slug, group_id, name, kind, max_pages=150):
    """One Woolworths specials list, in-store prices only (same rules as the Half Price list)."""
    from scrapers.regions import ItemList, EVERYDAY_DESC
    from scrapers.polite import request as _polite
    products = ItemList()
    seen_names, raw_seen = set(), set()
    try:
        from curl_cffi import requests as cffi_requests
        session = cffi_requests.Session(impersonate='chrome')
    except Exception:
        session = requests.Session()
        session.headers.update(HEADERS)
    _polite('woolworths', lambda: session.get('https://www.woolworths.com.au/', timeout=20))  # session cookies first

    path = f'/shop/browse/{slug}' if '/' in slug else f'/shop/browse/specials/{slug}'   # department lists: own path
    page = 1
    while page <= max_pages:
        body = {
            'categoryId': group_id, 'pageNumber': page, 'pageSize': 36,
            'sortType': 'TraderRelevance', 'url': path, 'location': path, 'formatObject': '{"name":"%s"}' % name,
            'isSpecial': True, 'isBundle': False, 'isMobile': False, 'filters': [], 'token': '',
            'gpBoost': 0, 'isHideUnavailableProducts': False, 'isRegisteredRewardCardPromotion': False,
            'enableAdReRanking': False, 'groupEdmVariants': False, 'categoryVersion': 'v2',
            'flags': {'EnableProductBoostExperiment': False},
        }
        r = _polite('woolworths', lambda: session.post('https://www.woolworths.com.au/apis/ui/browse/category', json=body, timeout=20))
        if r is None or r.status_code != 200:
            print(f"Woolies {name}: stopped at page {page} ({'refused' if r is None else r.status_code}) - saved list is used")
            break
        if closed_page(r):
            _mark_closed()
            print(f"Woolies {name}: the website shows a 'closed' notice page instead of data - stopping (saved list is used)")
            break
        try:
            data = r.json()
        except Exception:
            print(f"Woolies {name}: unreadable answer at page {page} - stopping")
            break
        bundles = data.get('Bundles') or []
        codes = {str(pr.get('Stockcode') or pr.get('Name') or '') for b0 in bundles for pr in (b0.get('Products') or [])}
        if not bundles or (codes and not (codes - raw_seen)):
            products.complete = True                      # the end (the API repeats products after the last page)
            break
        raw_seen.update(codes)
        total = int(data.get('TotalRecordCount') or 0)
        if page == 1 and kind == 'cut':
            print(f"Woolies {slug}: {total} products listed", flush=True)

        for bi, b in enumerate(bundles):
            for pr in b.get('Products', []):
                if pr.get('IsOnlineOnly') is True or pr.get('IsMarketProduct') is True or pr.get('ThirdPartyProductInfo'):
                    continue
                name_ = (pr.get('Name') or '').strip()
                if not name_ or name_.lower() in seen_names or 'online only' in name_.lower() or 'everyday market' in name_.lower():
                    continue
                if pr.get('InstorePrice') is None:            # not sold in the reference store today
                    continue
                price = float(pr.get('InstorePrice') or 0)
                if price <= 0:
                    continue
                tag = _woolies_tag_text(pr)
                pkg = (pr.get('PackageSize') or '').strip()
                full_title = f"{name_} {pkg}".strip() if pkg and pkg not in name_ else name_
                unit_p, unit_m = pr.get('CupPrice'), pr.get('CupMeasure')
                per_kg = str(unit_m or '').upper() == '1KG' and unit_p and abs(float(unit_p) - price) < 0.01
                price_display = f"${price:.2f} kg" if per_kg else f"${price:.2f} ea"

                if kind == 'was':
                    was = float(pr.get('InstoreWasPrice') or 0)
                    if not was > price:
                        m = _WAS_TAG.search(tag)
                        was = float(m.group(1)) if m else 0.0
                    if not was > price:
                        continue                              # no real saving: not a special
                    desc = name
                elif kind == 'cut':
                    # in the shop only: Woolworths marks the in-store special itself (every price cut checked on
                    # 21 Nov 2026 had it; none of 231 online-only specials would pass these rules)
                    if pr.get('InstoreIsOnSpecial') is False:
                        continue
                    got = _cut_offer(price, pr.get('InstoreWasPrice'), tag)
                    if not got:
                        continue
                    was, desc = got
                elif kind == 'multi':
                    m = _MULTI_TAG.search(tag)
                    if not m:
                        continue
                    n, deal = int(m.group(1)), float(m.group(2))
                    if not (n >= 2 and 0 < deal < n * price - 0.009):
                        continue
                    # a multi-buy is priced as the deal: "$12.00 for 2", was = 2 x the single price
                    was, price, price_display, desc = round(n * price, 2), deal, f"{n} for ${deal:.2f}", f"{n} for ${deal:.2f}"
                else:
                    was, desc = 0.0, EVERYDAY_DESC

                seen_names.add(name_.lower())
                code = str(pr.get('Stockcode', ''))
                slug_ = re.sub(r'[^a-zA-Z0-9]+', '-', name_).strip('-').lower()
                prod_url = f"https://www.woolworths.com.au/shop/productdetails/{code}/{slug_}" if code else f"https://www.woolworths.com.au/shop/search/products?searchTerm={requests.utils.quote(name_)}"
                attrs = pr.get('AdditionalAttributes', {}) or {}
                raw_cat = f"{attrs.get('piesdepartmentnamesjson', '')} {attrs.get('piescategorynamesjson', '')} {attrs.get('sapcategoryname', '')}".strip()
                products.append({
                    'store': 'Woolworths',
                    'category': classify_product(full_title, raw_cat, prod_url),
                    'store_category': re.sub(r'[\[\]"]', ' ', raw_cat).strip(),
                    'title': full_title,
                    'price': price,
                    'price_display': price_display,
                    'unit_price': f"${unit_p} / {unit_m}" if unit_p and unit_m else "",
                    'was_price': was,
                    'save_amount': round(was - price, 2) if was else 0.0,
                    'discount_desc': desc,
                    'image_url': pr.get('LargeImageFile') or pr.get('MediumImageFile') or '',
                    'product_url': prod_url,
                    'rank': (page - 1) * 36 + bi + 1,         # position in Woolworths' own list
                })
        if total and page * 36 >= total:
            products.complete = True
            break
        page += 1
    print(f"Woolies {name}: {len(products)} in-store specials from {min(page, max_pages)} pages{'' if getattr(products, 'complete', False) else ' (incomplete)'}")
    return products


def woolies_groups_remembered():
    """Every extra Woolworths specials list for this week, read politely and kept between updates
    (same memory file as the Half Price list). Each list is re-read at most every 12 hours; an
    interrupted read is added to what was kept, nothing is lost."""
    import json, time as _time
    week = woolies_week_start()
    try:
        with open(WOOLIES_MEMORY, encoding='utf-8') as f:
            mem = json.load(f)
    except Exception:
        mem = {}
    if woolies_switching() and not (mem.get('week') == week and mem.get('items')):
        print("Woolies specials lists: Wednesday before 6am, the Half Price list is still last week's - not read this run")
        return []
    groups = mem.get('groups') if mem.get('week') == week else None
    groups = groups if isinstance(groups, dict) else {}
    now = _time.time()
    out = []
    for slug, gid, name, kind in WOOLIES_GROUPS:
        g = groups.setdefault(slug, {'items': {}, 'last_full': 0})
        hours = WOOLIES_CUT_REFRESH_HOURS if kind == 'cut' else WOOLIES_GROUP_REFRESH_HOURS
        if not (g['items'] and now - float(g.get('last_full') or 0) < hours * 3600):
            fresh = scrape_woolies_specials_group(slug, gid, name, kind)
            if getattr(fresh, 'complete', False) and len(fresh) >= (1 if kind == 'cut' else 20):   # a department may have few cuts
                g['items'] = {it['title'].lower(): it for it in fresh}
                g['last_full'] = now
            else:
                for it in fresh:
                    g['items'][it['title'].lower()] = it
        out += list(g['items'].values())
    # re-read the file: the Half Price reader may have written it meanwhile
    try:
        with open(WOOLIES_MEMORY, encoding='utf-8') as f:
            mem = json.load(f)
    except Exception:
        mem = {}
    if mem.get('week') != week:
        mem = {'week': week, 'items': {}, 'last_full': 0}
    mem['groups'] = groups
    os.makedirs(os.path.dirname(WOOLIES_MEMORY), exist_ok=True)
    with open(WOOLIES_MEMORY, 'w', encoding='utf-8') as f:
        json.dump(mem, f, ensure_ascii=False, indent=0, sort_keys=True)
    return out


def woolies_browse_remembered(state=None, max_pages=None):
    """Temporary fallback when www.woolworths.com.au online shopping is closed:
    reads QLD indicative state pricing specials & offers from https://browse.woolworths.com.au/collections/specials
    and caches them in data/woolies_web.json under 'browse' (separate from main-site 'items'/'groups', so
    restoring main-site store-accurate pricing later is automatic)."""
    import json, time as _time
    from scrapers.woolies_browse import DEFAULT_STATE, PRICE_BASIS, SOURCE_NAME, scrape_woolies_browse_specials
    from scrapers.regions import _brisbane_today

    st = (state or os.environ.get('WOOLIES_BROWSE_STATE') or DEFAULT_STATE).strip().upper()
    week = woolies_week_start()
    try:
        with open(WOOLIES_MEMORY, encoding='utf-8') as f:
            mem = json.load(f)
    except Exception:
        mem = {}
    if not isinstance(mem, dict) or mem.get('week') != week:
        prev_browse = (mem.get('browse') or {}).get('items') or {} if isinstance(mem, dict) else {}
        mem = {'week': week, 'items': {}, 'last_full': 0}
    else:
        prev_browse = (mem.get('browse') or {}).get('items') or {}

    browse = mem.get('browse') if isinstance(mem.get('browse'), dict) else {}
    if browse.get('state') != st:
        browse = {'state': st, 'source': SOURCE_NAME, 'price_basis': PRICE_BASIS, 'items': {}, 'last_full': 0}

    now = _time.time()
    if browse.get('items') and now - float(browse.get('last_full') or 0) < WOOLIES_REFRESH_HOURS * 3600:
        print(f"Woolies browse ({st}): read completely {int((now - browse['last_full']) / 60)} min ago - "
              f"using saved list ({len(browse['items'])} specials, indicative state pricing {browse.get('updated_at') or ''})")
        return list(browse['items'].values())

    switching = woolies_switching() and not browse.get('items')
    if switching and prev_browse:
        probe = scrape_woolies_browse_specials(state=st, max_pages=1)
        if still_last_week(probe, prev_browse):
            print(f"Woolies browse ({st}): Wednesday before 6am, browse site still lists last week - not kept this run")
            return []

    fresh = scrape_woolies_browse_specials(state=st, max_pages=max_pages)
    complete = getattr(fresh, 'complete', False) and len(fresh) >= 50
    if switching and prev_browse and (not complete or still_last_week(fresh, prev_browse)):
        print(f"Woolies browse ({st}): Wednesday before 6am, {len(fresh)} read - still last week or incomplete, not kept")
        return []

    updated = getattr(fresh, 'updated_at', '') or _brisbane_today().isoformat()
    old_items = browse.get('items') or {}
    if complete:
        # Anti-wipeout: if browse suddenly drops below 40% of this week's saved browse list, keep previous
        if len(old_items) >= 100 and len(fresh) < len(old_items) * 0.4:
            print(f"::warning::Woolies browse ({st}): abnormal drop ({len(fresh)} vs {len(old_items)} saved) - keeping previous list")
        else:
            browse['items'] = {it['title'].lower(): it for it in fresh}
            browse['last_full'] = now
            browse['updated_at'] = updated
            browse['state'] = st
            browse['source'] = SOURCE_NAME
            browse['price_basis'] = PRICE_BASIS
            print(f"Woolies browse ({st}): read completely ({len(fresh)} specials, indicative state pricing {updated}) and saved")
    elif fresh:
        for it in fresh:
            browse.setdefault('items', {})[it['title'].lower()] = it
        browse['updated_at'] = updated
        browse['state'] = st
        browse['source'] = SOURCE_NAME
        browse['price_basis'] = PRICE_BASIS
        print(f"Woolies browse ({st}): partial read ({len(fresh)} read) - {len(browse['items'])} specials kept for this week")
    else:
        print(f"::warning::Woolies browse ({st}): 0 items read - keeping {len(old_items)} previously saved items")

    mem['browse'] = browse
    os.makedirs(os.path.dirname(WOOLIES_MEMORY), exist_ok=True)
    with open(WOOLIES_MEMORY, 'w', encoding='utf-8') as f:
        json.dump(mem, f, ensure_ascii=False, indent=0, sort_keys=True)
    return list((browse.get('items') or {}).values())


def _current_week_date_range():
    """Fallback Wed-Tue date range string when Salefinder catalogue is unavailable but browse.woolworths.com.au succeeded."""
    import datetime as _dt
    from scrapers.regions import _brisbane_today
    today = _brisbane_today()
    wed = today - _dt.timedelta(days=(today.weekday() - 2) % 7)
    tue = wed + _dt.timedelta(days=6)
    f = lambda d: f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"
    return f"{f(wed)} - {f(tue)}"


def scrape_woolies_all_weeks(max_pages: int = 50) -> Dict[str, Dict[str, Any]]:
    """Scrapes Woolworths specials for both current week and next week (if available).
    Source mode controlled by WOOLIES_SOURCE env var:
      * 'auto' (default): try www.woolworths.com.au; while online shopping is closed/unavailable,
        automatically fall back to https://browse.woolworths.com.au/ (QLD indicative state pricing)
        and automatically return to exact store prices once www.woolworths.com.au recovers.
      * 'browse': always use browse.woolworths.com.au (QLD indicative state pricing).
      * 'main':   only use www.woolworths.com.au (legacy behavior).
    """
    from scrapers.regions import scrape_all_regions
    from scrapers import polite, site_status
    source_mode = os.environ.get('WOOLIES_SOURCE', 'auto').strip().lower()
    browse_state = os.environ.get('WOOLIES_BROWSE_STATE', 'QLD').strip().upper()

    print("Scraping Woolworths (Current & Next Week, all states)...")
    res = scrape_all_regions('Woolworths', discover_woolies_catalogues, scrape_woolies_catalogue_items,
                             pick_current_and_next, max_pages=max_pages)

    main_added = 0
    if source_mode != 'browse':
        # Merge online Half Price specials from main www.woolworths.com.au
        try:
            online_half = woolies_half_price_remembered()
            existing_titles = {it['title'].lower() for it in res['current']['items']}
            added = 0
            by_title = {it['title'].lower(): it for it in res['current']['items']}
            for oh in online_half:
                if oh['title'].lower() not in existing_titles:
                    res['current']['items'].append(oh)
                    existing_titles.add(oh['title'].lower())
                    added += 1
                elif oh.get('store_category') and not by_title.get(oh['title'].lower(), {}).get('store_category'):
                    by_title[oh['title'].lower()]['store_category'] = oh['store_category']   # catalogue copy learns the aisle
            main_added += added
            print(f"Merged {added} online Half Price specials into Woolworths current week specials.")
        except Exception as e:
            print(f"Error merging online half price specials: {e}")

        # Then the other specials lists (seasonal, lower shelf price, multi-buys, everyday low prices):
        # a product already listed (catalogue or Half Price) keeps that entry
        try:
            existing_titles = {it['title'].lower() for it in res['current']['items']}
            added = 0
            for it in woolies_groups_remembered():
                if it['title'].lower() not in existing_titles:
                    res['current']['items'].append(it)
                    existing_titles.add(it['title'].lower())
                    added += 1
            main_added += added
            print(f"Merged {added} more Woolworths specials (seasonal, lower shelf price, multi-buys, everyday low prices, price cuts).")
        except Exception as e:
            print(f"Error merging the other Woolworths specials lists: {e}")

    # Temporary browse.woolworths.com.au (QLD indicative state pricing) when main site is closed/unavailable
    use_browse = (
        source_mode == 'browse'
        or (source_mode == 'auto' and main_added == 0 and (polite.is_blocked('woolworths') or bool(site_status.outage('woolworths'))))
    )
    if use_browse:
        try:
            browse_items = woolies_browse_remembered(state=browse_state)
            existing_titles = {it['title'].lower() for it in res['current']['items']}
            by_title = {it['title'].lower(): it for it in res['current']['items']}
            added = 0
            for bi in browse_items:
                k = bi['title'].lower()
                if k not in existing_titles:
                    res['current']['items'].append(dict(bi))
                    existing_titles.add(k)
                    added += 1
                elif bi.get('store_category') and not by_title.get(k, {}).get('store_category'):
                    by_title[k]['store_category'] = bi['store_category']
            if browse_items and not res['current'].get('date_range'):
                res['current']['date_range'] = _current_week_date_range()
            print(f"Merged {added} Woolworths browse ({browse_state}, indicative state pricing) specials into current week.")
        except Exception as e:
            print(f"Error merging Woolworths browse ({browse_state}) specials: {e}")

    # Did the Woolworths websites answer this update? (scrapers/site_status.py)
    try:
        asked, blocked = polite.summary()
        if 'woolworths' in blocked:
            kind = site_status.reason_of(blocked['woolworths'])
            site_status.record('woolworths', False, f"{kind} ({blocked['woolworths']})",
                               since=site_status.known_start('woolworths', blocked['woolworths']))
        elif asked.get('woolworths'):
            site_status.record('woolworths', True)
        if 'woolworths_browse' in blocked:
            kind = site_status.reason_of(blocked['woolworths_browse'])
            site_status.record('woolworths_browse', False, f"{kind} ({blocked['woolworths_browse']})")
        elif asked.get('woolworths_browse'):
            site_status.record('woolworths_browse', True)
    except Exception as e:
        print(f"Woolworths website status not saved: {e}")

    return res

if __name__ == '__main__':
    data = scrape_woolies_all_weeks(max_pages=2)
    print(f"Current: {len(data['current']['items'])} items ({data['current']['date_range']})")
    print(f"Next: {len(data['next']['items'])} items ({data['next']['date_range']})")

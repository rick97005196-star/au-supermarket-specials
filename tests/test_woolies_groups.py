"""Checks for reading the extra Woolworths specials lists (seasonal, lower shelf price, multi-buys):
the offer text printed on a product is understood, and a multi-buy is never taken for half price.

    python tests/test_woolies_groups.py      (needs requests and beautifulsoup4, like the scrapers)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scrapers.woolies_scraper import _woolies_tag_text, _WAS_TAG, _MULTI_TAG  # noqa: E402
import database  # noqa: E402

bad = []
total = 0


def check(cond, msg):
    global total
    total += 1
    if not cond:
        bad.append(msg)


# --- the offer text, as the Woolworths list gives it (copied from the website's answer) ---
lower = {'CentreTag': {'TagContent': '<span>Was $3.30 - 25/08/2026</span>'},
         'HeaderTag': {'Content': '<span class="u-semibold">Lower shelf price</span>'}}
m = _WAS_TAG.search(_woolies_tag_text(lower))
check(m and m.group(1) == '3.30', 'lower shelf price: "Was $3.30" is read')

rng = {'CentreTag': {'TagContent': '<span>Range was $3.20 - 25/08/2026</span>'}}
m = _WAS_TAG.search(_woolies_tag_text(rng))
check(m and m.group(1) == '3.20', '"Range was $3.20" is read')

multi = {'CentreTag': {'TagContent': '<a title="2 for $20.00" href="/Shop/OfferGroup/24132625"><span>2 for $20</span></a>'}}
m = _MULTI_TAG.search(_woolies_tag_text(multi))
check(m and (m.group(1), m.group(2)) == ('2', '20.00'), 'multi-buy: "2 for $20.00" is read from the link title')

check(_WAS_TAG.search(_woolies_tag_text({'CentreTag': None, 'HeaderTag': None})) is None, 'no tag: nothing is read')
check(_MULTI_TAG.search(_woolies_tag_text(lower)) is None, 'a "was" price is not a multi-buy')

# --- the Woolworths website closed (Dec 2026): a notice web page comes back where data should be ---
from scrapers.woolies_scraper import closed_page  # noqa: E402


class _Resp:
    def __init__(self, code, ctype, text):
        self.status_code, self.headers, self.text = code, {'content-type': ctype}, text


notice = _Resp(200, 'text/html; charset=utf-8',
               '<!DOCTYPE html><html><head><title>Woolworths - The fresh food people</title></head>'
               '<body><h1>Woolworths stores are open and trading for Christmas</h1></body></html>')
check(closed_page(notice), 'a notice web page answered instead of data = website closed')
check(not closed_page(_Resp(200, 'application/json; charset=utf-8', '{"Bundles": []}')), 'real data is not a closed page')
check(not closed_page(_Resp(403, 'text/html', '<html>Access denied</html>')), 'a 403 refusal is handled as a refusal, not as closed')
check(not closed_page(None), 'no answer is not a closed page')
check(closed_page(_Resp(200, '', '  <html><body>closed</body></html>')), 'a web page without a content type is still a web page')

# --- department specials lists: only plain price cuts are taken (real answers from 21 Nov 2026) ---
from scrapers.woolies_scraper import _cut_offer, WOOLIES_GROUPS  # noqa: E402
check(_cut_offer(1.75, 2.55, 'Save $0.80') == (2.55, 'Save $0.80'), 'a price cut: Save $0.80')
check(_cut_offer(4.2, 4.7, 'Buy 1 get a bonus Container credit') == (4.7, 'Save $0.50'), 'a cut with a bonus offer is still a cut')
check(_cut_offer(2.75, 5.5, '1/2 Price') is None, 'half price is left to the Half Price list')
check(_cut_offer(10.0, 12.0, '<a title="2 for $10.00">2 for $10</a>') is None, 'a multi-buy is left to its own list')
check(_cut_offer(3.0, 0, '') is None and _cut_offer(3.0, 3.0, '') is None, 'no saving: not a special')
dep = [g for g in WOOLIES_GROUPS if g[3] == 'cut']
check(len(dep) >= 12 and all(g[0].endswith('-specials') and g[1].endswith('_SPECIALS') for g in dep),
      f'department lists: {len(dep)}')

# --- a multi-buy (buy one, get one free) is only cheaper when buying two: never "half price" ---
check(not database.is_half_price(32.0, 64.0, 32.0, '2 for $32.00'), 'buy-one-get-one-free is not half price')
check(database.is_half_price(2.75, 5.5, 2.75, '1/2 PRICE'), 'a real half price still is')
check(database.is_half_price(5.0, 10.0, 5.0, 'Seasonal Price'), 'a 50% seasonal cut still is')

# --- before Wednesday: lasting prices are added to next week's preview, only once it exists ---
from scrapers.updater import with_lasting_prices  # noqa: E402
cur = [{'title': 'Bread 650g', 'discount_desc': 'Everyday Low Price'},
       {'title': 'Sour Cream 300mL', 'discount_desc': 'Lower Shelf Price'},
       {'title': 'Chips 170g', 'discount_desc': '1/2 PRICE'},
       {'title': 'Milk 2L', 'discount_desc': 'Everyday Low Price'}]
nxt = [{'title': 'Milk 2L', 'discount_desc': 'Save $1.00'}]
got = {it['title']: it['discount_desc'] for it in with_lasting_prices(nxt, cur)}
check(got == {'Milk 2L': 'Save $1.00', 'Bread 650g': 'Everyday Low Price', 'Sour Cream 300mL': 'Lower Shelf Price'},
      f'lasting prices join the preview, the weekly half price does not, the preview entry wins: {got}')
check(with_lasting_prices([], cur) == [], 'no preview published yet: nothing is added')

# --- Wednesday before 6am Brisbane: the Woolworths website lists may still be last week's (woolies_switching) ---
import datetime  # noqa: E402
from scrapers.woolies_scraper import woolies_switching  # noqa: E402
utc = lambda s: datetime.datetime.strptime(s, '%Y-%m-%d %H:%M')
check(woolies_switching(utc('2026-10-13 14:05')), 'Wednesday 00:05 Brisbane: not read')
check(woolies_switching(utc('2026-10-13 19:59')), 'Wednesday 05:59 Brisbane: not read')
check(not woolies_switching(utc('2026-10-13 20:00')), 'Wednesday 06:00 Brisbane: read again')
check(not woolies_switching(utc('2026-10-13 13:55')), 'Tuesday 23:55 Brisbane: read as usual')
check(not woolies_switching(utc('2026-10-14 15:00')), 'Thursday 01:00 Brisbane: read as usual')

# --- the Woolworths week starts on the Brisbane date's Wednesday, with no one-hour grace ---
from scrapers.woolies_scraper import woolies_week_start, still_last_week  # noqa: E402
check(woolies_week_start(utc('2026-11-03 14:30')) == '2026-11-04', 'Wednesday 00:30 Brisbane: the new week')
check(woolies_week_start(utc('2026-11-03 13:30')) == '2026-10-28', 'Tuesday 23:30 Brisbane: still last week')
check(woolies_week_start(utc('2026-11-04 15:00')) == '2026-11-04', 'Thursday 01:00 Brisbane: this week')

# --- a list read in those hours is only kept once most of its titles are new ---
last = {f'old {i}': {} for i in range(10)}
fresh = lambda same: [{'title': f'Old {i}'} for i in range(same)] + [{'title': f'New {i}'} for i in range(10 - same)]
check(still_last_week(fresh(7), last), '7 of 10 titles seen last week: still last week')
check(still_last_week(fresh(5), last), '5 of 10 titles seen last week: still last week')
check(not still_last_week(fresh(3), last), '3 of 10 titles seen last week: the new week')
check(still_last_week([], last), 'nothing read: treated as last week (not kept)')

# --- save_specials(allow_fewer=True): the anti-wipeout guard compares with the non-half-price rows only ---
import tempfile  # noqa: E402
database.DB_PATH = os.path.join(tempfile.mkdtemp(), 'specials.db')
database.init_db()
_items = lambda n, half=0: [{'title': f'Product {i}', 'price': 5.0, 'was_price': 10.0 if i < half else 6.0,
                             'save_amount': 5.0 if i < half else 1.0} for i in range(n)]
rng = 'Wed 4 Nov 2026 - Tue 10 Nov 2026'
check(database.save_specials('Woolworths', _items(100, half=50), date_range=rng) == 100, 'full set saved: 100 rows')
check(database.save_specials('Woolworths', _items(40), date_range=rng) == 100, 'same week, 40 of 100: guard keeps the 100')
check(database.save_specials('Woolworths', _items(40), date_range=rng, allow_fewer=True) == 40, 'allow_fewer: 40 vs 50 non-half-price rows -> saved')
check(database.save_specials('Woolworths', _items(20), date_range=rng, allow_fewer=True) == 40, 'allow_fewer: 20 vs 40 non-half-price rows -> guard keeps the 40')

for b in bad:
    print('FAIL', b)
print(f'{total - len(bad)}/{total} Woolworths list checks passed')
sys.exit(1 if bad else 0)

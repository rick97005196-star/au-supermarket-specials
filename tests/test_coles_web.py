"""Checks for reading the Coles website lists (Half Price and All specials): each kind of price is
understood, a half price product is never counted twice, and an interrupted read continues from the
page it stopped at. No request is sent to coles.com.au.

    python tests/test_coles_web.py
"""
import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scrapers import coles_web  # noqa: E402
from scrapers import site_status  # noqa: E402
site_status.PATH = os.path.join(tempfile.mkdtemp(), 'site_status.json')   # never touch the real data/site_status.json
from scrapers.coles_web import product_to_item, special_to_item  # noqa: E402
from scrapers.regions import SPECIAL_DESC  # noqa: E402
from scrapers.updater import _is_lasting  # noqa: E402
import database  # noqa: E402

bad = []
total = 0


def check(cond, msg):
    global total
    total += 1
    if not cond:
        bad.append(msg)


def product(pid, now, was=0, **pricing):
    """A product in the shape coles.com.au gives it (fields copied from the website's answer)."""
    return {'_type': 'PRODUCT', 'id': pid, 'brand': 'Coles', 'name': f'Test Product {pid}', 'size': '500g',
            'availability': True, 'imageUris': [{'uri': f'/{pid}.jpg'}],
            'merchandiseHeir': {'category': 'BISCUITS', 'subCategory': 'SWEET'},
            'pricing': dict({'now': now, 'was': was, 'promotionType': 'SPECIAL', 'onlineSpecial': False,
                             'comparable': '$1.00/ 100g'}, **pricing)}


# --- half price: only in the Half Price list ---
half = product(9628571, 3, 6, specialType='PERCENT_OFF', priceDescription='1/2 Price', saveAmount=3)
it = product_to_item(half)
check(it and it['discount_desc'] == '1/2 PRICE' and it['save_amount'] == 3, 'half price is read by the Half Price list')
check(special_to_item(half) is None, 'half price is never repeated by the All specials list')

# --- multi-buys: priced as the deal, like Woolworths ---
pick = product(1497888, 6, specialType='MULTI_SAVE', offerDescription='Pick any 2 for $9',
               multiBuyPromotion={'type': 'MultibuyMultiSku', 'minQuantity': 2, 'reward': 4.5})
it = special_to_item(pick)
check(it and (it['price'], it['was_price'], it['save_amount'], it['discount_desc'], it['price_display'])
      == (9.0, 12.0, 3.0, '2 for $9.00', '2 for $9.00'), f'"Pick any 2 for $9" is read: {it}')
check(it and not database.is_half_price(it['price'], it['was_price'], it['save_amount'], it['discount_desc']),
      'a multi-buy is not half price')
check(product_to_item(pick) is None, 'a multi-buy is not in the Half Price list')

buy = special_to_item(product(5191256, 4, specialType='MULTI_SAVE', offerDescription='Buy 2 for $7'))
check(buy and (buy['price'], buy['was_price']) == (7.0, 8.0), f'"Buy 2 for $7" is read: {buy}')

bogo = special_to_item(product(1998726, 30, specialType='MULTI_SAVE', offerDescription='Pick any 2 for $30'))
check(bogo and bogo['save_amount'] == 30 and not database.is_half_price(
    bogo['price'], bogo['was_price'], bogo['save_amount'], bogo['discount_desc']),
    'buy one get one free is kept, and is not half price')

check(special_to_item(product(1, 5, specialType='MULTI_SAVE', offerDescription='Pick any 2 for $10')) is None,
      'a "multi-buy" that saves nothing is skipped')

# --- price cuts ---
cut = special_to_item(product(2710131, 75, 86, saveAmount=11, saveStatement='save $11.00'))
check(cut and (cut['price'], cut['was_price'], cut['save_amount'], cut['discount_desc']) == (75.0, 86.0, 11.0, 'Save $11.00'),
      f'a price cut is read: {cut}')
off = special_to_item(product(1831040, 6, 10, specialType='PERCENT_OFF', priceDescription='40% Off'))
check(off and off['discount_desc'] == 'Save $4.00' and not database.is_half_price(
    off['price'], off['was_price'], off['save_amount'], off['discount_desc']), '40% off is a price cut, not half price')

# --- "SPECIAL" with no "was" price (mostly Coles fresh produce): kept at its price, no saving ---
plain = special_to_item(product(5111654, 0.98))
check(plain and (plain['price'], plain['was_price'], plain['save_amount'], plain['discount_desc'])
      == (0.98, 0, 0, SPECIAL_DESC), f'a "SPECIAL" with no "was" price is kept, marked Special: {plain}')
check(plain and not database.is_half_price(plain['price'], plain['was_price'], plain['save_amount'], plain['discount_desc']),
      'a "SPECIAL" with no "was" price is not half price')
check(plain and not _is_lasting(plain), 'a "SPECIAL" is this week only: not copied to next week')
check(special_to_item(product(6, 5, specialType='MULTI_SAVE', offerDescription='Buy 3 save 10%')) is None,
      'a multi-buy whose deal cannot be read is skipped, not shown as a plain special')
check(special_to_item(dict(product(7, 2), availability=False)) is None, 'an unavailable "SPECIAL" is skipped')

# --- not specials here ---
check(special_to_item(product(2, 6, 10, onlineSpecial=True)) is None, 'online-only special is skipped')
check(special_to_item(dict(product(3, 6, 10), availability=False)) is None, 'unavailable product is skipped')
check(special_to_item({'_type': 'SINGLE_TILE', 'id': 4}) is None, 'an advert tile is skipped')

# --- an interrupted read continues from the same page; a complete read starts over ---
pages = {1: [product(10, 6, 10), product(11, 3, 6)], 2: [product(12, 2, 4, onlineSpecial=True), pick]}
answers = []
coles_web._get = lambda url: answers.pop(0) if answers else None
sr = lambda n: {'noOfResults': 60, 'pageSize': 48, 'results': pages[n]}

mem = {'cursor': 1, 'pages': 0, 'items': {}}
answers[:] = [sr(1)]                                     # page 2 is refused (bot check)
read, added, start = coles_web._read_pages(mem, '{page}', special_to_item, 60)
check((read, added, start, mem['cursor'], mem['pages'], mem.get('last_full')) == (1, 1, 1, 2, 2, None),
      f'refused at page 2: remembered page 1, next update starts at page 2: {read, added, start, mem}')
answers[:] = [sr(2)]
read, added, start = coles_web._read_pages(mem, '{page}', special_to_item, 60)
check((read, added, start, mem['cursor'], mem['pages_done']) == (1, 1, 2, 1, 0) and mem.get('last_full'),
      f'every page read: list complete, next read starts at page 1: {mem}')
check(sorted(mem['items']) == ['10', '1497888'], f'only the price cut and the multi-buy are kept: {sorted(mem["items"])}')

# --- sponsored tiles (adId) are skipped: they would shift every best-seller position ---
answers[:] = [{'noOfResults': 2, 'pageSize': 48, 'results': [dict(product(30, 3, 6), adId='ad1'), product(31, 3, 6), product(32, 2, 4)]}]
ads = {'cursor': 1, 'pages': 0, 'items': {}}
coles_web._read_pages(ads, '{page}', product_to_item, 60)
check({k: v['rank'] for k, v in ads['items'].items()} == {'31': 1, '32': 2},
      f'the advert is skipped and the first real product is number 1: {ads["items"]}')

# --- the database keeps a "SPECIAL" (like an everyday price) but still drops a product with no deal at all ---
work = tempfile.mkdtemp()
database.DB_DIR = os.path.join(work, 'data')             # where export_static_data.py reads it from
os.makedirs(database.DB_DIR)
database.DB_PATH = os.path.join(database.DB_DIR, 'specials.db')
database.init_db()
database.save_specials('Coles', [plain, dict(plain, id='8', title='Coles No Deal 1kg', discount_desc='')],
                       period='current', date_range='Wed 14 Oct 2026 - Tue 20 Oct 2026')
got = database.get_specials(period='current', store='Coles')
titles = [it['title'] for it in got.get('items', got.get('specials', []))]
check(titles == [plain['title']], f'the database keeps the "SPECIAL" and drops the product with no deal: {titles}')

# --- the catalogue line for the same deal lends its saving to the website "SPECIAL"s that replace it ---
salads = [dict(plain, id=f'9{n}', title=f'Coles Kitchen Classic {n} Salad 400g', price=5.0, price_display='$5.00',
               product_url=f'https://www.coles.com.au/product/{n}') for n in ('Coleslaw', 'Pasta')]
catalogue = dict(plain, id='99', title='Coles Kitchen Classic Coleslaw or Pasta Salad 400g', price=5.0,
                 price_display='$5.00', was_price=5.8, save_amount=0.8, discount_desc='Save $0.80',
                 product_url='https://www.salefinder.com.au/1/coles-kitchen-classic-salad/2/')
database.save_specials('Coles', salads + [catalogue], period='current', date_range='Wed 14 Oct 2026 - Tue 20 Oct 2026')
os.chdir(work)
with contextlib.redirect_stdout(io.StringIO()):
    runpy.run_path(os.path.join(ROOT, 'export_static_data.py'), run_name='__main__')
os.chdir(ROOT)
out = {it['title']: it for it in json.load(open(os.path.join(work, 'static', 'data', 'specials.json'), encoding='utf-8'))}
check(catalogue['title'] not in out and all((out.get(s_['title']) or {}).get('save_amount') == 0.8 for s_ in salads),
      f'the website "SPECIAL"s take the catalogue saving and the range line is not listed twice: '
      f'{[(t, i.get("save_amount")) for t, i in out.items()]}')

# --- what the All specials list hands over never repeats the Half Price list ---
coles_web.MEMORY_FILE = os.path.join(tempfile.mkdtemp(), 'coles_web.json')
coles_web._switching = lambda: False
twice = special_to_item(product(20, 6, 10))
coles_web._save_memory({'week': coles_web.coles_week_start(), 'cursor': 1, 'pages': 1, 'last_full': time.time(),
                        'items': {'20': dict(twice, discount_desc='1/2 PRICE')},   # in both lists (price changed)
                        'more': {'cursor': 1, 'pages': 1, 'last_full': time.time(),
                                 'items': {'20': twice, '10': mem['items']['10']}}})
got = [it['id'] for it in coles_web.scrape_coles_web_more()]
check(got == ['10'], f'a product in the Half Price list is not handed over again: {got}')

# --- Wednesday: the website still lists last week's Half Price products (2 Dec 2026) ---
now = time.time()
thin = {'listed': 1872, 'pages': 39, 'last_full': now - 2 * 3600, 'items': {str(i): {} for i in range(299)}}
good = {'listed': 1392, 'pages': 29, 'last_full': now - 2 * 3600, 'items': {str(i): {} for i in range(1331)}}
check(coles_web.is_thin(thin) and not coles_web.is_thin(good),
      'a complete read with few products still half price is a stale list; 1,331 of 1,392 is a good one')
check(not coles_web.is_thin({'pages': 0, 'items': {}}), 'nothing read yet is not a stale list')
check(coles_web.more_is_stale({'good_since': now - 3600, 'more': {'full_started': now - 20 * 3600, 'last_full': now - 7 * 3600}}),
      'All specials read before the Half Price list was good is read again')
check(not coles_web.more_is_stale({'good_since': now - 9 * 3600, 'more': {'full_started': now - 3600, 'last_full': now - 60}}),
      'All specials read after the Half Price list was good is kept')
check(not coles_web.more_is_stale({'more': {'last_full': now - 3600}}), 'no good Half Price read yet: nothing to compare')

# a stale complete read is read again after 1 hour, a good one is kept for 6 hours
coles_web.MEMORY_FILE = os.path.join(tempfile.mkdtemp(), 'coles_web.json')
coles_web._switching = lambda: False
calls = []
real_read, real_curl = coles_web._read_pages, coles_web._has_curl_cffi
coles_web._has_curl_cffi = lambda: True
coles_web._read_pages = lambda m, *a: calls.append(1) or (0, 0, 1)
coles_web._save_memory(dict(thin, week=coles_web.coles_week_start(), cursor=1))
coles_web.scrape_coles_web_half_price()
coles_web._save_memory(dict(good, week=coles_web.coles_week_start(), cursor=1))
coles_web.scrape_coles_web_half_price()
check(calls == [1], f'stale list read again after 2 h, good list kept: {calls}')

# the first good complete read marks the moment; All specials read before it is read again
def finish(m, *a):
    m.update(last_full=time.time(), full_started=now - 600, items={str(i): {} for i in range(1331)}, listed=1392)
    return 29, 1032, 1
coles_web._read_pages = finish
coles_web._save_memory(dict(thin, week=coles_web.coles_week_start(), cursor=1,
                            more={'cursor': 1, 'pages': 175, 'pages_done': 0, 'last_full': now - 7 * 3600,
                                  'full_started': now - 13 * 3600, 'items': {'9': {'discount_desc': 'Save $1.00'}}}))
coles_web.scrape_coles_web_half_price()
saved = coles_web._load_memory(coles_web.coles_week_start())
check(saved.get('good_since') == now - 600, f'first good read is remembered: {saved.get("good_since")}')
calls.clear()
coles_web._read_pages = lambda m, *a: calls.append(1) or (0, 0, 1)
with contextlib.redirect_stdout(io.StringIO()):
    coles_web.scrape_coles_web_more()
check(calls == [1], 'All specials read during the stale list is read again at once (not 12 hours later)')

# --- Dec 2026: re-reading Half Price every 6 hours used all ~5 pages each update allows, so All specials stopped at
# page 33 of 149. After a good Half Price read, All specials goes first until complete. ---
calls.clear()
coles_web._read_pages = lambda m, *a: calls.append(m.get('listed')) or (0, 0, 1)
half_old = dict(good, week=coles_web.coles_week_start(), cursor=1, good_since=now - 4 * 86400, last_full=now - 30 * 3600)
coles_web._save_memory(dict(half_old, more={'cursor': 33, 'pages': 149, 'pages_done': 32, 'listed': 7125,
                                            'full_started': now - 5 * 86400, 'items': {}}))
with contextlib.redirect_stdout(io.StringIO()):
    coles_web.scrape_coles_web_half_price()
    coles_web.scrape_coles_web_more()
check(calls == [7125], f'All specials half way through: Half Price waits, All specials is read: {calls}')
check(coles_web.more_pending({'good_since': now - 3600, 'more': {'last_full': now - 7 * 3600}}),
      'All specials not read since the good Half Price read is pending')
check(not coles_web.more_pending({'good_since': now - 9 * 3600, 'more': {'full_started': now - 3600, 'pages_done': 0}}),
      'All specials complete after the good read is not pending')
calls.clear()
coles_web._save_memory(dict(half_old, more={'cursor': 1, 'pages': 149, 'pages_done': 0, 'listed': 7125,
                                            'full_started': now - 3 * 3600, 'last_full': now - 3600, 'items': {'9': {}}}))
with contextlib.redirect_stdout(io.StringIO()):
    coles_web.scrape_coles_web_half_price()
    coles_web.scrape_coles_web_more()
check(calls == [1392], f'All specials complete: Half Price (read 30 h ago) is read again, All specials waits: {calls}')
calls.clear()
coles_web._save_memory(dict(half_old, last_full=now - 7 * 3600, more={'cursor': 1, 'pages': 149, 'pages_done': 0,
                       'full_started': now - 3 * 3600, 'last_full': now - 3600, 'items': {'9': {}}}))
with contextlib.redirect_stdout(io.StringIO()):
    coles_web.scrape_coles_web_half_price()
check(calls == [], f'a good Half Price list is kept for 24 hours, not 6: {calls}')
# the All specials read also keeps the half price products up to date
coles_web._read_pages = real_read
answers[:] = [{'noOfResults': 2, 'pageSize': 48, 'results': [product(40, 3, 6), product(41, 6, 10)]}]
coles_web._save_memory({'week': coles_web.coles_week_start(), 'cursor': 1, 'pages': 1, 'good_since': now - 3600,
                        'last_full': now - 3600, 'items': {},
                        'more': {'cursor': 1, 'pages': 1, 'pages_done': 0, 'items': {}}})
with contextlib.redirect_stdout(io.StringIO()):
    got = [it['id'] for it in coles_web.scrape_coles_web_more()]
saved = coles_web._load_memory(coles_web.coles_week_start())
check(got == ['41'] and list(saved['items']) == ['40'] and saved['items']['40']['discount_desc'] == '1/2 PRICE',
      f'a half price product met in All specials goes to the Half Price list: {got}, {list(saved["items"])}')
coles_web._read_pages, coles_web._has_curl_cffi = real_read, real_curl

if bad:
    for b in bad:
        print('FAIL', b)
print(f"{total - len(bad)}/{total} Coles website checks passed")
sys.exit(1 if bad else 0)

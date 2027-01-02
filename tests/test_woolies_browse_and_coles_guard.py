# -*- coding: utf-8 -*-
"""Tests for:
  1. Woolworths browse.woolworths.com.au (QLD indicative state pricing) specials & regular parser + item_rules
  2. Coles Error 16 / HTTP 403 / bot-check detection (no false positive on valid __NEXT_DATA__)
  3. Coles regular-price checkpoint resume (e.g. dairy-eggs-fridge page 42) & --max-pages / --dry-run
  4. Site-wide anti-wipeout protection (database.py post-validation, woolies_regular, coles_recent)
  5. Catch-up & site_health compatibility for Woolworths indicative_state pricing

No network calls.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

sys.modules.setdefault('curl_cffi', types.SimpleNamespace(requests=types.SimpleNamespace(Session=lambda **k: None)))

import database  # noqa: E402
import catch_up  # noqa: E402
import item_rules  # noqa: E402
import site_health  # noqa: E402
from scrapers import coles_recent, coles_regular, coles_web, site_status, woolies_browse, woolies_regular  # noqa: E402


SAMPLE_PROMO_HTML = """
<div data-offer-pages="22" data-page="1" data-range-view="QLD" data-source-total="5263">
  <template data-offer="1" data-price="1000" data-saving="true" data-program="false"
            data-handle="pepsi-max-cans-375ml-x-10-pack-111111"
            data-aisles="drinks,robis-test-qld,drinks-soft-drinks" data-kind="SOFT DRINKS"
            data-name="Pepsi Max No Sugar Soft Drink Cans 375mL x 10 pack" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <img data-roundel="half-price" src="//browse.woolworths.com.au/cdn/shop/files/roundel.png" />
        <a class="gl-tile__image" href="/products/pepsi-max-cans-375ml-x-10-pack-111111">
          <img src="//browse.woolworths.com.au/cdn/shop/files/111111.jpg?width=280" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"><span class="gl-tag gl-tag--special">Save $10.00</span></div>
        <p class="gl-tile__price">$10.00</p>
        <p class="gl-tile__cup">$2.67 / 1L</p>
        <p class="gl-tile__was">Was <s>$20.00</s></p>
      </div>
    </article>
  </template>

  <template data-offer="2" data-price="250" data-saving="true" data-program="false"
            data-handle="strawberries-punnet-250g-144607"
            data-aisles="fruit-veg,robis-test-qld" data-kind="STRAWBERRIES"
            data-name="Strawberries Punnet 250g" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <img data-roundel="fresh-special" />
        <a class="gl-tile__image" href="/products/strawberries-punnet-250g-144607">
          <img src="//browse.woolworths.com.au/cdn/shop/files/144607.jpg" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"></div>
        <p class="gl-tile__price">$2.50</p>
        <p class="gl-tile__cup">$10.00 / 1kg</p>
      </div>
    </article>
  </template>

  <template data-offer="3" data-price="1300" data-saving="true" data-program="false"
            data-handle="woolworths-lamb-leg-roast-222222"
            data-aisles="meat-seafood,robis-test-qld" data-kind="LAMB"
            data-name="Woolworths Lamb Leg Roast 750g - 1.7kg" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <img data-roundel="25-off" />
        <a class="gl-tile__image" href="/products/woolworths-lamb-leg-roast-222222">
          <img src="//browse.woolworths.com.au/cdn/shop/files/222222.jpg" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"><span class="gl-tag gl-tag--special">Save $5.00</span></div>
        <p class="gl-tile__price">$13.00</p>
        <p class="gl-tile__cup">$13.00 / 1kg</p>
        <p class="gl-tile__cup">Weight: 750.0g – 2.2kg</p>
        <p class="gl-tile__was">Was <s>$18.00</s></p>
      </div>
    </article>
  </template>

  <template data-offer="4" data-price="3200" data-saving="false" data-program="true"
            data-handle="coca-cola-30-pack-84552"
            data-aisles="drinks,robis-test-qld" data-kind="CANS"
            data-name="Coca-Cola Classic Soft Drink Cans 375mL x 30 pack" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <a class="gl-tile__image" href="/products/coca-cola-30-pack-84552">
          <img src="//browse.woolworths.com.au/cdn/shop/files/84552.jpg" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"><span class="gl-tag gl-tag--outline">Lower Shelf Price</span></div>
        <p class="gl-tile__price">$32.00</p>
        <p class="gl-tile__cup">$2.84 / 1L</p>
        <p class="gl-tile__was">Range was $40.00 – 23/06/2026</p>
      </div>
    </article>
  </template>

  <template data-offer="5" data-price="940" data-saving="false" data-program="true"
            data-handle="woolworths-spring-water-24pk-116784"
            data-aisles="drinks,robis-test-qld" data-kind="WATER"
            data-name="Woolworths Spring Water Bottles 600mL x 24 pack" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <a class="gl-tile__image" href="/products/woolworths-spring-water-24pk-116784">
          <img src="//browse.woolworths.com.au/cdn/shop/files/116784.jpg" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"><span class="gl-tag gl-tag--sale">Everyday Low Price</span></div>
        <p class="gl-tile__price">$9.40</p>
        <p class="gl-tile__cup">$0.65 / 1L</p>
      </div>
    </article>
  </template>

  <template data-offer="6" data-price="500" data-saving="true" data-program="false"
            data-outside-offer-state="" data-handle="nsw-only-item-999999"
            data-name="NSW Only Item 500g" data-stock="true">
    <article class="gl-tile"><div class="gl-tile__pricing"><p class="gl-tile__price">$5.00</p></div></article>
  </template>

  <template data-offer="7" data-price="400" data-saving="false" data-program="false"
            data-handle="cavendish-bananas-each-133211"
            data-aisles="fruit-veg" data-kind="BANANAS"
            data-name="Cavendish Bananas each" data-stock="true">
    <article class="gl-tile">
      <div class="gl-tile__media">
        <a class="gl-tile__image" href="/products/cavendish-bananas-each-133211">
          <img src="//browse.woolworths.com.au/cdn/shop/files/133211.jpg" />
        </a>
      </div>
      <div class="gl-tile__pricing">
        <div class="gl-tile__tags"></div>
        <p class="gl-tile__price">$4.00</p>
        <p class="gl-tile__cup">$4.00 / 1kg</p>
      </div>
    </article>
  </template>
</div>
"""


class WooliesBrowseTests(unittest.TestCase):
    def test_parse_specials_page_and_item_rules(self):
        items, pages, total, state = woolies_browse.parse_browse_page(
            SAMPLE_PROMO_HTML, state='QLD', updated_at='2027-01-02', mode='specials'
        )
        self.assertEqual((pages, total, state), (22, 5263, 'QLD'))
        by_title = {it['title']: it for it in items}
        self.assertEqual(len(by_title), 5)
        self.assertNotIn('NSW Only Item 500g', by_title)
        self.assertNotIn('Cavendish Bananas each', by_title)

        pepsi = by_title['Pepsi Max No Sugar Soft Drink Cans 375mL x 10 pack']
        self.assertEqual((pepsi['price'], pepsi['was_price'], pepsi['save_amount'], pepsi['discount_desc']),
                         (10.0, 20.0, 10.0, '1/2 PRICE'))
        self.assertEqual((pepsi['price_basis'], pepsi['price_state'], pepsi['price_updated_at']),
                         ('indicative_state', 'QLD', '2027-01-02'))
        self.assertEqual(pepsi['product_url'], 'https://browse.woolworths.com.au/products/pepsi-max-cans-375ml-x-10-pack-111111')
        self.assertEqual(pepsi['image_url'], 'https://browse.woolworths.com.au/cdn/shop/files/111111.jpg?width=280')

        straw = by_title['Strawberries Punnet 250g']
        self.assertEqual((straw['price'], straw['was_price'], straw['discount_desc']), (2.5, 0.0, 'Special'))

        lamb = by_title['Woolworths Lamb Leg Roast 750g - 1.7kg']
        self.assertEqual((lamb['price_display'], lamb['unit_price'], lamb['discount_desc']),
                         ('$13.00 kg', '$13.00 / 1kg', 'Save $5.00'))

        coke = by_title['Coca-Cola Classic Soft Drink Cans 375mL x 30 pack']
        self.assertEqual((coke['was_price'], coke['save_amount'], coke['discount_desc']),
                         (40.0, 8.0, 'Lower Shelf Price'))

        water = by_title['Woolworths Spring Water Bottles 600mL x 24 pack']
        self.assertEqual((water['was_price'], water['save_amount'], water['discount_desc']),
                         (0.0, 0.0, 'Everyday Low Price'))

        # Every parsed special must pass scripts/item_rules.py
        for it in items:
            row = dict(it, period='current', date_range='Wed 30 Dec 2026 - Tue 5 Jan 2027')
            self.assertEqual(item_rules.problems(row, dt.date(2027, 1, 2)), [], f"item_rules failed for {it['title']}")

    def test_parse_regular_page(self):
        items, pages, total, state = woolies_browse.parse_browse_page(
            SAMPLE_PROMO_HTML, state='QLD', updated_at='2027-01-02', default_dept='Fruit & Veg', mode='regular'
        )
        self.assertEqual(len(items), 1)
        b = items[0]
        self.assertEqual(b['id'], 'w133211')
        self.assertEqual(b['price'], 4.0)
        self.assertEqual(b['price_display'], '$4.00 kg')
        self.assertEqual(b['discount_desc'], 'Regular Price')
        self.assertEqual((b['price_basis'], b['price_state'], b['price_updated_at']),
                         ('indicative_state', 'QLD', '2027-01-02'))


class ColesBlockAndResumeTests(unittest.TestCase):
    def test_detect_coles_block_error16_403_and_valid_next_data(self):
        # Error 16 on 403 or 200
        err16_html = '<html><head><title>Error 16</title></head><body>This request was blocked by our security service. Incident ID: 999-abc</body></html>'
        r1 = coles_web.detect_coles_block(403, err16_html)
        self.assertIn('Error 16', r1)
        self.assertIn('999-abc', r1)
        r2 = coles_web.detect_coles_block(200, err16_html)
        self.assertIn('Error 16', r2)

        # Plain 403
        self.assertIn('HTTP 403', coles_web.detect_coles_block(403, '<html>Forbidden</html>'))

        # Pardon Our Interruption bot-check
        self.assertIn('bot-check', coles_web.detect_coles_block(200, '<html><title>Pardon Our Interruption</title></html>'))

        # Valid 200 Next.js page containing __NEXT_DATA__ must NOT false-positive even if "incapsula" appears in JS
        valid_html = '<html><script>var x="_Incapsula_Resource";</script><script id="__NEXT_DATA__" type="application/json">{"props":{}}</script></html>'
        self.assertIsNone(coles_web.detect_coles_block(200, valid_html))

    def test_coles_regular_resumes_dairy_page_42_under_local_and_batches(self):
        tmp = tempfile.mkdtemp()
        old_paths = (coles_regular.LIST, coles_regular.PROGRESS, coles_regular.SHELF,
                     coles_regular.FOOD, coles_regular._get, coles_regular._brisbane_today,
                     coles_regular.MIN_ROWS, site_status.PATH)
        try:
            coles_regular.LIST = os.path.join(tmp, 'regular-coles.json')
            coles_regular.PROGRESS = os.path.join(tmp, 'progress.json')
            coles_regular.SHELF = os.path.join(tmp, 'shelf.json')
            site_status.PATH = os.path.join(tmp, 'site_status.json')
            coles_regular.FOOD = ['meat-seafood', 'fruit-vegetables', 'dairy-eggs-fridge', 'bakery']
            coles_regular.MIN_ROWS = 1
            coles_regular._brisbane_today = lambda: dt.date(2027, 1, 2)

            # Seed exact unfinished checkpoint from 2026-12-04 (dairy-eggs-fridge page 42)
            with open(coles_regular.PROGRESS, 'w', encoding='utf-8') as f:
                json.dump({'started': '2026-12-04', 'dep': 'dairy-eggs-fridge', 'page': 42,
                           'carried': True, 'rows': [], 'done': False}, f)

            calls = []
            def fake_get(url):
                calls.append(url)
                return {
                    'noOfResults': 2275, 'pageSize': 48,
                    'results': [{'_type': 'PRODUCT', 'id': 1000 + len(calls), 'brand': 'Coles',
                                 'name': f'Milk {len(calls)}', 'size': '2L', 'availability': True,
                                 'pricing': {'now': 3.5, 'was': 0}, 'imageUris': [], 'merchandiseHeir': {}}]
                }
            coles_regular._get = fake_get

            # Dry-run: must start at dairy-eggs-fridge page 42, read 2 pages, and NOT overwrite progress file
            with open(coles_regular.PROGRESS, 'rb') as f:
                before = f.read()
            rc = coles_regular.main(['--dry-run', '--max-pages', '2'])
            self.assertEqual(rc, 0)
            self.assertEqual(calls, [
                'https://www.coles.com.au/browse/dairy-eggs-fridge?page=42',
                'https://www.coles.com.au/browse/dairy-eggs-fridge?page=43',
            ])
            with open(coles_regular.PROGRESS, 'rb') as f:
                self.assertEqual(f.read(), before)

            # Local batched run: must ALSO resume from page 42 (not restart from meat-seafood page 1!)
            calls.clear()
            rc = coles_regular.main(['--local', '--max-pages', '2'])
            self.assertEqual(rc, 0)
            self.assertEqual(calls, [
                'https://www.coles.com.au/browse/dairy-eggs-fridge?page=42',
                'https://www.coles.com.au/browse/dairy-eggs-fridge?page=43',
            ])
            with open(coles_regular.PROGRESS, encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['dep'], 'dairy-eggs-fridge')
            self.assertEqual(saved['page'], 44)
            self.assertEqual(saved['last_completed_page'], 43)
            self.assertEqual(saved['by'], 'local')
            self.assertFalse(saved['done'])
        finally:
            (coles_regular.LIST, coles_regular.PROGRESS, coles_regular.SHELF,
             coles_regular.FOOD, coles_regular._get, coles_regular._brisbane_today,
             coles_regular.MIN_ROWS, site_status.PATH) = old_paths


class AntiWipeoutTests(unittest.TestCase):
    def test_database_anti_wipeout_empty_and_post_validation(self):
        old_db = database.DB_PATH
        try:
            database.DB_PATH = os.path.join(tempfile.mkdtemp(), 'specials.db')
            database.init_db()
            rng = 'Wed 30 Dec 2026 - Tue 5 Jan 2027'
            valid = [{'title': f'Item {i}', 'price': 3.0, 'was_price': 6.0, 'save_amount': 3.0,
                      'discount_desc': '1/2 PRICE', 'price_basis': 'indicative_state',
                      'price_state': 'QLD', 'price_updated_at': '2027-01-02'} for i in range(10)]
            self.assertEqual(database.save_specials('Woolworths', valid, date_range=rng), 10)
            with database.get_db() as conn:
                orig_ts = conn.execute("SELECT value FROM metadata WHERE key='last_updated_woolworths_current'").fetchone()[0]

            # 0 items must NEVER wipe even when existing_count < 20
            self.assertEqual(database.save_specials('Woolworths', [], date_range=rng), 10)
            # 10 broken ($0) items must fail post-validation guard BEFORE DELETE and keep original rows + timestamp
            broken = [{'title': f'Bad {i}', 'price': 0.0, 'was_price': 6.0, 'save_amount': 0.0} for i in range(10)]
            self.assertEqual(database.save_specials('Woolworths', broken, date_range=rng), 10)

            with database.get_db() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM specials WHERE store='Woolworths'").fetchone()[0]
                ts = conn.execute("SELECT value FROM metadata WHERE key='last_updated_woolworths_current'").fetchone()[0]
                basis = conn.execute("SELECT price_basis, price_state, price_updated_at FROM specials WHERE store='Woolworths' LIMIT 1").fetchone()
            self.assertEqual(cnt, 10)
            self.assertEqual(ts, orig_ts)
            self.assertEqual(tuple(basis), ('indicative_state', 'QLD', '2027-01-02'))
        finally:
            database.DB_PATH = old_db

    def test_coles_recent_anti_wipeout_preserves_old_list_and_date(self):
        tmp = tempfile.mkdtemp()
        old_paths = (coles_recent.SPECIALS, coles_recent.MEMORY, coles_recent.LIST,
                     coles_recent.PROGRESS, coles_recent.SHELF)
        try:
            coles_recent.SPECIALS = os.path.join(tmp, 'specials.json')
            coles_recent.MEMORY = os.path.join(tmp, 'mem.json')
            coles_recent.LIST = os.path.join(tmp, 'recent.json')
            coles_recent.PROGRESS = os.path.join(tmp, 'prog.json')
            coles_recent.SHELF = os.path.join(tmp, 'shelf.json')

            old_payload = {'updated_at': '2026-12-20', 'store': 'Coles', 'kind': 'recent',
                           'items': [[str(i), f'P{i}', 4.0, '$4.00', '', '', '', 'pantry', '2026-12-15'] for i in range(60)]}
            with open(coles_recent.LIST, 'w', encoding='utf-8') as f:
                json.dump(old_payload, f)
            # specials.json has only non-Coles items -> recent_rows returns []
            with open(coles_recent.SPECIALS, 'w', encoding='utf-8') as f:
                json.dump([{'store': 'ALDI', 'title': 'Butter', 'price': 5.0}], f)

            self.assertEqual(coles_recent.main([], dt.date(2027, 1, 2)), 0)
            with open(coles_recent.LIST, encoding='utf-8') as f:
                after = json.load(f)
            self.assertEqual(after['updated_at'], '2026-12-20')
            self.assertEqual(len(after['items']), 60)
        finally:
            (coles_recent.SPECIALS, coles_recent.MEMORY, coles_recent.LIST,
             coles_recent.PROGRESS, coles_recent.SHELF) = old_paths

    def test_catch_up_and_site_health_recognize_woolies_browse_indicative_state(self):
        week = '2026-12-30'
        mem = {'week': week, 'items': {}, 'last_full': 0,
               'browse': {'items': {'a': {'title': 'A'}}, 'last_full': 100, 'state': 'QLD', 'updated_at': '2027-01-02'}}
        self.assertEqual(catch_up.woolies_reasons(mem, week), [])

        now = dt.datetime(2027, 1, 2, 10, 0, tzinfo=dt.timezone.utc)
        stats = {
            'current': {'by_store': {'ALDI': 78, 'Coles': 303, 'Woolworths': 5200},
                        'date_range': 'Wed 30 Dec 2026 - Tue 5 Jan 2027'},
            'notices': [{'store': 'Woolworths', 'kind': 'indicative_state', 'state': 'QLD',
                         'since': '2026-12-08T07:39:00Z', 'updated_at': '2027-01-02'}],
            'data_updated_at': '2027-01-02T09:30:00Z',
        }
        probs, info, _detail = site_health.check_super(stats, {'closed': False}, 1.0, now)
        self.assertEqual(probs, [])
        self.assertTrue(any('QLD 州參考價' in line and '2027-01-02' in line for line in info), info)


if __name__ == '__main__':
    unittest.main()

"""Two catalogues on at once, the save guard, and the weekly regular-price readers when a website is down.

Why (22 Dec 2026): on 21 Dec Coles put a 4-day Christmas catalogue (21-24 Dec, 109 specials) beside its weekly one
(16-24 Dec, 260 specials). Only the newest was read and the save guard took the other start date for a new week,
so Coles fell from 225 to 103 specials (Queensland) while the weekly catalogue was still on in the shops.
"""
import datetime as dt
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import database  # noqa: E402
import catch_up  # noqa: E402
from scrapers import regions, site_status, chemist_scraper  # noqa: E402

UTC = dt.timezone.utc
WEEKLY = {'id': 69417, 'url': 'w', 'date_range': 'Wed 16 Dec 2026 - Thu 24 Dec 2026'}
XMAS = {'id': 69514, 'url': 'x', 'date_range': 'Mon 21 Dec 2026 - Thu 24 Dec 2026'}
LAST = {'id': 69306, 'url': 'l', 'date_range': 'Wed 9 Dec 2026 - Tue 15 Dec 2026'}
NEXT = {'id': 69600, 'url': 'n', 'date_range': 'Fri 25 Dec 2026 - Tue 29 Dec 2026'}


def item(title, price=1.0):
    return {'title': title, 'price': price, 'price_display': f'${price:.2f}', 'was_price': 0.0, 'save_amount': 0.0,
            'discount_desc': 'Special', 'unit_price': '', 'image_url': '', 'category': 'pantry', 'product_url': ''}


class CurrentSet(unittest.TestCase):
    def test_both_catalogues_on_today_weekly_one_gives_the_dates(self):
        got = regions.current_set([WEEKLY, XMAS, LAST], XMAS, today=dt.date(2026, 12, 22))
        self.assertEqual([c['id'] for c in got], [69417, 69514])

    def test_before_the_extra_catalogue_starts_only_the_weekly_one(self):
        got = regions.current_set([WEEKLY, XMAS, LAST], WEEKLY, today=dt.date(2026, 12, 18))
        self.assertEqual([c['id'] for c in got], [69417])

    def test_long_seasonal_catalogue_never_hides_the_new_week(self):
        season = {'id': 1, 'url': 's', 'date_range': 'Wed 2 Dec 2026 - Thu 24 Dec 2026'}
        got = regions.current_set([season, WEEKLY], WEEKLY, today=dt.date(2026, 12, 17))
        self.assertEqual([c['id'] for c in got], [69417, 1])

    def test_ended_and_coming_catalogues_are_not_merged(self):
        got = regions.current_set([WEEKLY, LAST, NEXT], WEEKLY, today=dt.date(2026, 12, 22))
        self.assertEqual([c['id'] for c in got], [69417])

    def test_no_readable_dates_keeps_the_scrapers_choice(self):
        a = {'id': 5, 'url': 'a', 'date_range': ''}
        self.assertEqual(regions.current_set([a], a, today=dt.date(2026, 12, 22)), [a])
        self.assertEqual(regions.current_set([], None, today=dt.date(2026, 12, 22)), [])

    def test_union_first_list_wins(self):
        got = regions._union([[item('Ham', 5.0), item('Pavlova', 9.0)], [item('ham', 6.0), item('Cherries', 12.0)]])
        self.assertEqual([(x['title'], x['price']) for x in got], [('Ham', 5.0), ('Pavlova', 9.0), ('Cherries', 12.0)])


class SaveGuard(unittest.TestCase):
    def setUp(self):
        self._old = database.DB_PATH
        database.DB_PATH = os.path.join(tempfile.mkdtemp(), 'specials.db')
        database.init_db()
        database.save_specials('Coles', [item(f'Weekly {i}') for i in range(225)], date_range=WEEKLY['date_range'])

    def tearDown(self):
        database.DB_PATH = self._old

    def count(self):
        with database.get_db() as conn:
            return conn.execute("SELECT COUNT(*), MIN(date_range) FROM specials WHERE store = 'Coles'").fetchone()

    def test_smaller_catalogue_does_not_replace_a_week_that_is_still_on(self):
        n = database.save_specials('Coles', [item(f'Xmas {i}') for i in range(103)], date_range=XMAS['date_range'],
                                   today=dt.date(2026, 12, 21))
        self.assertEqual(n, 225)
        self.assertEqual(tuple(self.count()), (225, WEEKLY['date_range']))

    def test_a_real_new_week_still_replaces_the_old_one(self):
        # the saved week ended yesterday: even a small new week goes in (expired specials never stay)
        database.save_specials('Coles', [item(f'New {i}') for i in range(60)], date_range=NEXT['date_range'],
                               today=dt.date(2026, 12, 25))
        self.assertEqual(tuple(self.count()), (60, NEXT['date_range']))

    def test_a_bigger_list_for_other_dates_goes_in(self):
        database.save_specials('Coles', [item(f'Both {i}') for i in range(266)], date_range=XMAS['date_range'],
                               today=dt.date(2026, 12, 21))
        self.assertEqual(self.count()[0], 266)

    def test_empty_or_tiny_read_in_the_same_week_keeps_the_saved_one(self):
        self.assertEqual(database.save_specials('Coles', [], date_range=''), 225)
        self.assertEqual(database.save_specials('Coles', [item('One')], date_range=WEEKLY['date_range']), 225)


class Chemist(unittest.TestCase):
    CATS = [{'title': 'Main', 'start': '2026-12-03T00:00', 'finish': '2026-12-24T23:59', 'nid_1': '1'},
            {'title': 'Gift', 'start': '2026-12-14T00:00', 'finish': '2026-12-24T23:59', 'nid_1': '2'},
            {'title': 'New Year', 'start': '2026-12-26T00:00', 'finish': '2027-01-06T23:59', 'nid_1': '3'}]

    def test_every_catalogue_on_today_newest_first(self):
        on = chemist_scraper.catalogues_on_now(self.CATS, dt.date(2026, 12, 22))
        self.assertEqual([c[2]['nid_1'] for c in on], ['2', '1'])
        self.assertEqual(chemist_scraper.catalogues_on_now(self.CATS, dt.date(2026, 12, 25)), [])

    def _scrape(self, pages):
        old = chemist_scraper._get_json, chemist_scraper._today
        chemist_scraper._today = lambda: dt.date(2026, 12, 22)
        chemist_scraper._get_json = lambda url: self.CATS if '/client/' in url else pages.get(url.split('/catalogue/')[1].split('/')[0])
        try:
            return chemist_scraper.scrape_chemist_warehouse()
        finally:
            chemist_scraper._get_json, chemist_scraper._today = old

    @staticmethod
    def product(title, price):
        return {'field_region_type': 'product', 'field_product_title': title, 'field_product_price': str(price)}

    def test_two_catalogues_are_read_together_newer_price_wins(self):
        r = self._scrape({'1': [self.product('Vitamin C 100', 12), self.product('Sunscreen 200mL', 15)],
                          '2': [self.product('Vitamin C 100', 10), self.product('Perfume 50mL', 30)]})
        got = {i['title']: i['price'] for i in r['current']['items']}
        self.assertEqual(got, {'Vitamin C 100': 10.0, 'Perfume 50mL': 30.0, 'Sunscreen 200mL': 15.0})
        self.assertEqual(r['current']['date_range'], 'Mon 14 Dec 2026 - Thu 24 Dec 2026')

    def test_one_catalogue_unread_saves_nothing_so_the_saved_one_stays(self):
        r = self._scrape({'2': [self.product('Perfume 50mL', 30)]})          # catalogue 1 could not be read
        self.assertEqual(r['current']['items'], [])
        self.assertTrue(r['current']['read_failed'])


class RegularReaders(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'site_status.json')
        self.t0 = dt.datetime(2026, 12, 8, 7, 39, tzinfo=UTC)

    def test_known_outage_is_skipped_only_while_someone_keeps_looking(self):
        site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0, path=self.path)
        self.assertEqual(site_status.skip_reading('woolworths', now=self.t0 + dt.timedelta(hours=2), path=self.path), '')
        later = self.t0 + dt.timedelta(days=14)
        site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=later, path=self.path)
        self.assertEqual(site_status.skip_reading('woolworths', now=later + dt.timedelta(hours=1), path=self.path),
                         '2026-12-08T07:39:00Z')
        # nobody looked for 7 hours: the reader tries by itself instead of trusting an old record
        self.assertEqual(site_status.skip_reading('woolworths', now=later + dt.timedelta(hours=7), path=self.path), '')

    def test_first_normal_answer_lets_the_reader_go_on(self):
        site_status.record('coles', False, 'refused (HTTP 403)', now=self.t0, path=self.path)
        later = self.t0 + dt.timedelta(days=3)
        site_status.record('coles', False, 'refused (HTTP 403)', now=later, path=self.path)
        self.assertTrue(site_status.skip_reading('coles', now=later, path=self.path))
        site_status.record('coles', True, now=later + dt.timedelta(hours=1), path=self.path)
        self.assertEqual(site_status.skip_reading('coles', now=later + dt.timedelta(hours=1), path=self.path), '')

    def test_woolworths_reader_skips_without_a_request_and_without_failing(self):
        from scrapers import woolies_regular as wr
        old = (site_status.skip_reading, wr.load_json, wr.save_json)
        saved = []
        site_status.skip_reading = lambda site, **k: '2026-12-08T07:39:00Z'
        wr.load_json = lambda p: {'updated_at': '2026-12-05'} if p == wr.LIST else {}
        wr.save_json = lambda p, d: saved.append(p)
        try:
            self.assertEqual(wr.main(), 0)
        finally:
            site_status.skip_reading, wr.load_json, wr.save_json = old
        self.assertEqual(saved, [])                     # the 5 Dec list and the progress file are not touched


class CatchUpPace(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 22, 6, 0)

    def test_both_closed_for_days_no_extra_updates(self):
        needed, pace, why = catch_up.decide({}, {}, True, now=self.NOW, coles_refused=True,
                                            coles_long=True, woolies_long=True)
        self.assertFalse(needed)
        self.assertEqual(pace, '')
        self.assertTrue(why and why[0].startswith('Coles'))      # the site notice still finds its Coles line

    def test_one_of_them_recently_closed_still_hourly(self):
        needed, pace, _ = catch_up.decide({}, {}, True, now=self.NOW, coles_refused=True,
                                          coles_long=True, woolies_long=False)
        self.assertEqual((needed, pace), (True, 'hourly'))

    def test_coles_answering_again_is_fast(self):
        needed, pace, _ = catch_up.decide({}, {}, True, now=self.NOW, coles_refused=False,
                                          coles_long=False, woolies_long=True)
        self.assertEqual((needed, pace), (True, 'fast'))


if __name__ == '__main__':
    unittest.main()

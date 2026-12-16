"""Website outage memory (scrapers/site_status.py) and catch-up mode (scripts/catch_up.py)."""
import datetime as dt
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from scrapers import site_status  # noqa: E402
import catch_up  # noqa: E402

UTC = dt.timezone.utc


class SiteStatus(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'site_status.json')
        self.t0 = dt.datetime(2026, 12, 8, 22, 27, tzinfo=UTC)

    def test_outage_needs_an_hour_and_keeps_its_start(self):
        site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0, path=self.path)
        self.assertEqual(site_status.outage('woolworths', now=self.t0 + dt.timedelta(minutes=30), path=self.path), '')
        site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0 + dt.timedelta(hours=2), path=self.path)
        self.assertEqual(site_status.outage('woolworths', now=self.t0 + dt.timedelta(hours=2), path=self.path),
                         '2026-12-08T22:27:00Z')

    def test_back_to_normal_clears_it(self):
        site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0, path=self.path)
        site_status.record('woolworths', True, now=self.t0 + dt.timedelta(hours=3), path=self.path)
        self.assertEqual(site_status.outage('woolworths', now=self.t0 + dt.timedelta(hours=3), path=self.path), '')

    def test_a_refusal_is_not_an_outage(self):
        site_status.record('woolworths', False, 'refused (HTTP 403)', now=self.t0, path=self.path)
        self.assertEqual(site_status.outage('woolworths', now=self.t0 + dt.timedelta(hours=5), path=self.path), '')

    def test_alerted_kept_during_the_same_outage_only(self):
        d = site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0, path=self.path)
        st = site_status.load(self.path); st['woolworths']['alerted'] = True
        import json
        with open(self.path, 'w') as f:
            json.dump(st, f)
        d = site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0 + dt.timedelta(hours=1), path=self.path)
        self.assertTrue(d['alerted'])
        site_status.record('woolworths', True, now=self.t0 + dt.timedelta(hours=2), path=self.path)
        d = site_status.record('woolworths', False, 'unavailable (HTTP 503)', now=self.t0 + dt.timedelta(hours=3), path=self.path)
        self.assertFalse(d['alerted'])

    def test_failing_since_counts_refusals_too(self):
        site_status.record('coles', False, 'refused (HTTP 403)', now=self.t0, path=self.path)
        self.assertEqual(site_status.failing_since('coles', 6, now=self.t0 + dt.timedelta(hours=5), path=self.path), '')
        self.assertEqual(site_status.failing_since('coles', 6, now=self.t0 + dt.timedelta(hours=7), path=self.path),
                         '2026-12-08T22:27:00Z')
        site_status.record('coles', True, now=self.t0 + dt.timedelta(hours=8), path=self.path)
        self.assertEqual(site_status.failing_since('coles', 6, now=self.t0 + dt.timedelta(hours=9), path=self.path), '')

    def test_reason_of(self):
        self.assertEqual(site_status.reason_of('HTTP 503'), 'unavailable')
        self.assertEqual(site_status.reason_of('unreachable'), 'unavailable')
        self.assertEqual(site_status.reason_of('HTTP 403'), 'refused')
        self.assertEqual(site_status.reason_of('bot-check page'), 'refused')


GROUPS_DONE = None


def woolies_done(week):
    from scrapers.woolies_scraper import WOOLIES_GROUPS
    return {'week': week, 'items': {'a': {}}, 'last_full': 1,
            'groups': {slug: {'items': {'x': {}}, 'last_full': 1} for slug, *_ in WOOLIES_GROUPS}}

    def test_coles_refusal_alerts_once(self):
        t = self.t0
        site_status.record('coles', False, 'refused (HTTP 403)', now=t, path=self.path)
        self.assertEqual(site_status.alert_once('coles', 6, now=t + dt.timedelta(hours=1), path=self.path), '')
        site_status.record('coles', False, 'refused (HTTP 403)', now=t + dt.timedelta(hours=7), path=self.path)
        self.assertEqual(site_status.alert_once('coles', 6, now=t + dt.timedelta(hours=7), path=self.path), 'send')
        site_status.record('coles', False, 'refused (HTTP 403)', now=t + dt.timedelta(hours=8), path=self.path)
        self.assertEqual(site_status.alert_once('coles', 6, now=t + dt.timedelta(hours=8), path=self.path), 'quiet')
        site_status.record('coles', True, now=t + dt.timedelta(hours=9), path=self.path)
        self.assertEqual(site_status.alert_once('coles', 6, now=t + dt.timedelta(hours=9), path=self.path), '')
        site_status.record('coles', False, 'refused (HTTP 403)', now=t + dt.timedelta(hours=10), path=self.path)
        self.assertEqual(site_status.alert_once('coles', 6, now=t + dt.timedelta(hours=17), path=self.path), 'send')


class CatchUp(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 10, 3, 0)          # Thursday 13:00 Brisbane (naive UTC)
    WEEK = '2026-12-09'

    def coles(self, **kw):
        m = {'week': self.WEEK, 'items': {str(i): {} for i in range(1300)}, 'listed': 1350, 'pages': 29,
             'pages_done': 0, 'cursor': 1, 'last_full': 100, 'full_started': 90, 'good_since': 90,
             'more': {'cursor': 1, 'pages': 150, 'pages_done': 0, 'last_full': 200, 'full_started': 150, 'items': {}}}
        m.update(kw)
        return m

    def test_everything_complete_no_catch_up(self):
        needed, pace, why = catch_up.decide(self.coles(), woolies_done(self.WEEK), False, now=self.NOW)
        self.assertEqual((needed, why), (False, []))

    def test_coles_half_price_mid_read(self):
        needed, pace, why = catch_up.decide(self.coles(pages_done=10, cursor=11), woolies_done(self.WEEK), False, now=self.NOW)
        self.assertTrue(needed); self.assertEqual(pace, 'fast'); self.assertIn('半價', why[0])

    def test_coles_all_specials_pending(self):
        more = {'cursor': 40, 'pages': 150, 'pages_done': 39, 'full_started': 0, 'items': {}}
        needed, pace, why = catch_up.decide(self.coles(more=more), woolies_done(self.WEEK), False, now=self.NOW)
        self.assertTrue(needed); self.assertEqual(pace, 'fast'); self.assertIn('其他特價', why[0])

    def test_coles_new_week_not_started(self):
        needed, pace, why = catch_up.decide(self.coles(week='2026-12-02'), woolies_done(self.WEEK), False, now=self.NOW)
        self.assertTrue(needed); self.assertEqual(pace, 'fast')

    def test_woolies_missing_fast_but_hourly_while_down(self):
        empty = {'week': self.WEEK, 'items': {}, 'last_full': 0, 'groups': {}}
        self.assertEqual(catch_up.decide(self.coles(), empty, False, now=self.NOW)[1], 'fast')
        needed, pace, why = catch_up.decide(self.coles(), empty, True, now=self.NOW)
        self.assertTrue(needed); self.assertEqual(pace, 'hourly'); self.assertIn('無法使用', why[0])

    def test_coles_missing_stays_fast_even_when_woolies_down(self):
        empty = {'week': self.WEEK, 'items': {}, 'last_full': 0, 'groups': {}}
        self.assertEqual(catch_up.decide(self.coles(pages_done=3), empty, True, now=self.NOW)[1], 'fast')

    def test_coles_refused_for_long_slows_to_hourly(self):
        needed, pace, why = catch_up.decide(self.coles(pages_done=3), woolies_done(self.WEEK), False, now=self.NOW,
                                            coles_refused=True)
        self.assertTrue(needed); self.assertEqual(pace, 'hourly'); self.assertIn('每小時', why[0])

    def test_coles_refused_but_woolies_missing_and_up_stays_fast(self):
        empty = {'week': self.WEEK, 'items': {}, 'last_full': 0, 'groups': {}}
        self.assertEqual(catch_up.decide(self.coles(pages_done=3), empty, False, now=self.NOW, coles_refused=True)[1], 'fast')


if __name__ == '__main__':
    unittest.main()

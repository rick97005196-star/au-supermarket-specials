"""全站資料健康檢查 (scripts/site_health.py): every check, the "seen twice before telling" rule, the alert issue."""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import site_health as sh  # noqa: E402

UTC = dt.timezone.utc
# Thursday 17 Dec 2026 10:00 Brisbane
NOW = dt.datetime(2026, 12, 17, 0, 0, tzinfo=UTC)


def keys(result):
    return [k for k, _ in result[0]]


def stats(aldi=120, rng='Wed 16 Dec 2026 - Tue 22 Dec 2026', notices=()):
    return {'current': {'by_store': {'ALDI': aldi, 'Coles': 225, 'Woolworths': 171}, 'date_range': rng},
            'data_updated_at': '2026-12-16T12:34:29Z', 'notices': list(notices)}


class Times(unittest.TestCase):
    def test_dates_and_ranges(self):
        self.assertEqual(sh.days_behind('2026-12-17', NOW), 0)
        self.assertEqual(sh.days_behind('2026-12-15', NOW), 2)
        # 23:30 UTC on the 16th is already the 17th in Brisbane
        self.assertEqual(sh.days_behind('2026-12-16T23:30:00Z', NOW), 0)
        self.assertAlmostEqual(sh.hours_old('2026-12-16T12:00:00+00:00', NOW), 12)
        self.assertIsNone(sh.hours_old('', NOW))
        self.assertIsNone(sh.parse_time('not a time'))
        self.assertEqual(sh.parse_range('Wed 16 Dec 2026 - Tue 22 Dec 2026'),
                         (dt.date(2026, 12, 16), dt.date(2026, 12, 22)))
        self.assertEqual(sh.parse_range('Wed 30 December 2026 - Tue 5 January 2027'),
                         (dt.date(2026, 12, 30), dt.date(2027, 1, 5)))
        self.assertEqual(sh.parse_range(''), (None, None))
        self.assertEqual(sh.ago(0.3), '不到 1 小時前')      # never '0 小時前'
        self.assertEqual(sh.ago(13.6), '14 小時前')


class Supermarket(unittest.TestCase):
    def test_normal_week_with_known_outages_is_not_a_problem(self):
        notices = [{'store': 'Woolworths', 'kind': 'website_down', 'since': '2026-12-08T07:39:00Z'},
                   {'store': 'Coles', 'kind': 'refused', 'since': '2026-12-09T03:09:31Z'}]
        r = sh.check_super(stats(notices=notices), {'closed': True, 'since': '2026-12-16'}, 3.0, NOW)
        self.assertEqual(keys(r), [])
        self.assertEqual(len(r[1]), 3)          # Woolworths, Coles, the closed site: "know about it" only
        self.assertIn('Woolworths', r[1][0])
        self.assertIn('暫停服務', r[1][2])

    def test_last_weeks_specials_still_shown(self):
        r = sh.check_super(stats(rng='Wed 9 Dec 2026 - Tue 15 Dec 2026'), {}, 3.0, NOW)
        self.assertEqual(keys(r), ['super:week'])
        self.assertIn('上週', r[0][0][1])

    def test_wednesday_morning_switch_over_has_grace(self):
        wed_0800 = dt.datetime(2026, 12, 15, 22, 0, tzinfo=UTC)      # Wed 16 Dec 08:00 Brisbane
        old = stats(rng='Wed 9 Dec 2026 - Tue 15 Dec 2026', aldi=0)
        self.assertEqual(keys(sh.check_super(old, {}, 1.0, wed_0800)), [])
        wed_1300 = dt.datetime(2026, 12, 16, 3, 0, tzinfo=UTC)       # Wed 16 Dec 13:00 Brisbane
        self.assertEqual(keys(sh.check_super(old, {}, 1.0, wed_1300)), ['super:week', 'super:aldi'])

    def test_updates_not_running_and_few_aldi(self):
        r = sh.check_super(stats(aldi=12), {}, 20.0, NOW)
        self.assertEqual(keys(r), ['super:runs', 'super:aldi'])
        # GitHub's run list unreadable: that check is skipped, not reported
        self.assertEqual(keys(sh.check_super(stats(), {}, None, NOW)), [])


class OtherSites(unittest.TestCase):
    def test_pharmacy(self):
        ok = {'updated': '2026-12-16T09:40:00Z', 'products': [[1, 'a', 0]] * 26000, 'specials': [{}] * 400, 'last': []}
        self.assertEqual(keys(sh.check_pharmacy(ok, NOW)), [])
        old = dict(ok, updated='2026-12-15T09:40:00Z', products=[[1, 'a', 0]] * 100, specials=[])
        self.assertEqual(keys(sh.check_pharmacy(old, NOW)), ['pharmacy:stale', 'pharmacy:products', 'pharmacy:specials'])
        # between two catalogues the ended one is shown: not a problem
        self.assertNotIn('pharmacy:specials', keys(sh.check_pharmacy(dict(ok, specials=[], last=[{}] * 300), NOW)))

    def test_birthday(self):
        deals = [{'brand': 'Boost Juice', 'verified_date': '2026-11-21'}] * 116
        self.assertEqual(keys(sh.check_birthday({'deals': deals}, NOW)), [])
        bad = deals[:50] + [{'brand': 'Old', 'verified_date': '2025-11-01'}]
        r = sh.check_birthday({'deals': bad}, NOW)
        self.assertEqual(keys(r), ['birthday:count', 'birthday:verify'])
        self.assertIn('Old', r[0][1][1])

    def test_deals_map(self):
        items = [{}] * 229
        self.assertEqual(keys(sh.check_deals({'updated': '2026-12-16', 'items': items}, NOW)), [])   # yesterday: fine
        self.assertEqual(keys(sh.check_deals({'updated': '2026-12-15', 'items': items[:10]}, NOW)),
                         ['deals:stale', 'deals:count'])
        self.assertEqual(keys(sh.check_deals({'items': items}, NOW)), ['deals:updated'])

    def test_jobs_and_threads(self):
        threads = {'checked_at': '2026-12-16T06:42:18.179767+00:00', 'posts': {f'u{i}': {} for i in range(130)}}
        self.assertEqual(keys(sh.check_jobs({'updated': '2026-12-17', 'jobs': []}, threads, NOW)), [])
        old = {'checked_at': '2026-12-15T06:00:00+00:00', 'posts': {}}
        self.assertEqual(keys(sh.check_jobs({'updated': '2026-12-14', 'jobs': []}, old, NOW)),
                         ['jobs:stale', 'threads:stale', 'threads:count'])

    def test_sim_carrier_not_updated(self):
        provs = [{'id': p, 'name': p.title(), 'checked': '2026-12-16'} for p in ('telstra', 'boost', 'aldi', 'vodafone', 'lebara')]
        provs.append({'id': 'optus', 'name': 'Optus', 'checked': '2026-11-29'})
        r = sh.check_sim({'providers': provs}, NOW)
        # hidden by the page for long (Optus since 29 Nov 2026): the page explains it, "know about it" only
        self.assertEqual(keys(r), [])
        self.assertIn('18 天', r[1][0])
        self.assertIn('已先隱藏', r[1][0])
        self.assertIn('沒更新：Optus', r[2])
        provs[-1]['checked'] = '2026-12-14'            # 3 days: told before the page hides it
        r = sh.check_sim({'providers': provs}, NOW)
        self.assertEqual(keys(r), ['sim:stale:optus'])
        self.assertIn('再過 2 天', r[0][0][1])
        provs[-1]['checked'] = '2026-12-13'            # 4 days: still shown, last day
        self.assertIn('再過 1 天', sh.check_sim({'providers': provs}, NOW)[0][0][1])
        provs[-1]['checked'] = '2026-12-12'            # 5 days: hidden now
        self.assertEqual(keys(sh.check_sim({'providers': provs}, NOW)), [])
        provs[-1]['checked'] = '2026-12-15'
        r = sh.check_sim({'providers': provs}, NOW)
        self.assertEqual((keys(r), r[1]), ([], []))

    def test_official_watch_ran(self):
        ok = OFFICIAL_OK(None)
        r = sh.check_official(ok, NOW)
        self.assertEqual(keys(r), [])
        self.assertIn('官方網址 119 個（比對內容 83、只看連結 36）；讀不到 2', r[2])
        self.assertEqual(keys(sh.check_official(dict(ok, checked_at='2026-12-15T17:00:00Z'), NOW)), ['official:stale'])   # 31 hours
        self.assertEqual(keys(sh.check_official(None, NOW)), ['official:none'])
        r = sh.check_official(dict(ok, summary=dict(ok['summary'], last_change='2026-12-16T20:17:00Z')), NOW)
        self.assertIn('最近一次內容有變 2026-12-16', r[2])
        r = sh.check_official(dict(ok, summary=dict(ok['summary'], unreadable=85, refused=75)), NOW)
        self.assertIn('讀不到 85（其中 75 個是網站不讓自動程式讀，照規矩不繞過）、不見了 0', r[2])
        self.assertEqual(keys(r), [])                     # blocked sites are known, not a problem to fix


OFFICIAL_OK = lambda path: {'checked_at': '2026-12-16T20:17:00Z', 'summary': {'pages': 119, 'watch': 83, 'link': 36, 'unreadable': 2, 'gone': 0}}   # noqa: E731


class RunChecks(unittest.TestCase):
    def fake(self, broken=()):
        files = {
            f'{sh.SUPER}/maintenance.json': {'closed': True, 'since': '2026-12-16'},
            f'{sh.SUPER}/data/stats.json': stats(),
            f'{sh.PHARMACY}/data/products.json': {'updated': '2026-12-16T19:40:00Z', 'products': [[1]] * 26000,
                                                  'specials': [{}] * 400, 'last': []},
            f'{sh.BIRTHDAY}/deals.json': {'deals': [{'verified_date': '2026-11-21'}] * 116},
            f'{sh.DEALS}/items.json': {'updated': '2026-12-17', 'items': [{}] * 229},
            f'{sh.JOBS}/api/jobs': {'updated': '2026-12-17', 'jobs': [{}] * 30},
            f'{sh.JOBS}/threads.json': {'checked_at': '2026-12-16T20:00:00Z', 'posts': {str(i): {} for i in range(130)}},
            f'{sh.HUB}/sim/data.json': {'providers': [{'id': str(i), 'checked': '2026-12-16'} for i in range(6)]},
        }

        def fetcher(url, want_json=True):
            if url in broken:
                return 0, None, 'URLError: timed out'
            if not want_json:
                return 200, '<html><head><title>x</title></head></html>', ''
            return 200, files[url], ''
        return fetcher

    def test_all_fine(self):
        problems, infos, sites = sh.run_checks(NOW, fetcher=self.fake(), runs=lambda wf, now: 2.0, local=OFFICIAL_OK)
        self.assertEqual(problems, [])
        self.assertEqual(len(sites), 7 + len(sh.PAGES))
        self.assertTrue(all(s['ok'] for s in sites))
        self.assertEqual(infos, ['超市網站暫停服務中（2026-12-16 起；件數恢復正常會自動重新開放）'])

    def test_a_file_or_page_that_does_not_open(self):
        broken = (f'{sh.JOBS}/threads.json', f'{sh.HUB}/policy/')
        problems, _, sites = sh.run_checks(NOW, fetcher=self.fake(broken), runs=lambda wf, now: 2.0, local=OFFICIAL_OK)
        self.assertEqual([k for k, _ in problems], ['fetch:全澳打工職缺', 'page:打工度假指南'])
        self.assertEqual(sum(not s['ok'] for s in sites), 2)

    def test_a_check_that_breaks_is_reported_not_raised(self):
        fetcher = self.fake()

        def odd(url, want_json=True):
            if url.endswith('/deals.json'):
                return 200, {'deals': 'not a list'}, ''
            return fetcher(url, want_json)
        problems, _, _ = sh.run_checks(NOW, fetcher=odd, runs=lambda wf, now: 2.0, local=OFFICIAL_OK)
        self.assertEqual([k for k, _ in problems], ['check:生日優惠'])


class Telling(unittest.TestCase):
    def test_only_problems_seen_twice_are_told(self):
        probs = [('a', 'A'), ('b', 'B')]
        self.assertEqual(sh.confirmed(probs, None), [])
        self.assertEqual(sh.confirmed(probs, ['b', 'c']), [('b', 'B')])

    def test_saving_only_when_something_changed_or_once_a_day(self):
        old = {'saved_at': '2026-12-16T22:00:00Z', 'problems': [], 'pending': ['x'], 'info': ['i'],
               'sites': [{'name': 'S', 'ok': True, 'detail': '100 筆'}]}
        same = dict(old, saved_at='2026-12-17T00:00:00Z', sites=[{'name': 'S', 'ok': True, 'detail': '101 筆'}])
        self.assertFalse(sh.should_save(same, old, NOW))
        self.assertTrue(sh.should_save(dict(same, pending=[]), old, NOW))
        self.assertTrue(sh.should_save(same, dict(old, saved_at='2026-12-15T23:00:00Z'), NOW))
        self.assertTrue(sh.should_save(same, {}, NOW))

    def issue_api(self, open_issues):
        calls = []

        def api(method, path, body=None):
            calls.append((method, path, body))
            return open_issues if method == 'GET' else {}
        return api, calls

    def test_opens_one_issue(self):
        api, calls = self.issue_api([])
        self.assertEqual(sh.notify([('deals:stale', '找優惠地圖：2 天沒更新')], ['知道'], NOW, api=api), 'opened')
        method, path, body = calls[-1]
        self.assertEqual((method, path, body['title']), ('POST', '/issues', sh.ISSUE_TITLE))
        self.assertIn('<!-- health-keys: deals:stale -->', body['body'])
        self.assertIn('知道就好', body['body'])

    def test_same_problems_stay_quiet_new_ones_get_one_comment(self):
        issue = {'number': 7, 'title': sh.ISSUE_TITLE, 'body': 'x\n<!-- health-keys: deals:stale -->'}
        api, calls = self.issue_api([issue])
        self.assertEqual(sh.notify([('deals:stale', 'D')], [], NOW, api=api), 'updated quietly')
        self.assertEqual([c[0] for c in calls], ['GET', 'PATCH'])
        api, calls = self.issue_api([issue])
        self.assertEqual(sh.notify([('deals:stale', 'D'), ('sim:stale:optus', 'Optus')], [], NOW, api=api), 'commented')
        self.assertEqual(calls[-1][1], '/issues/7/comments')
        self.assertIn('Optus', calls[-1][2]['body'])
        self.assertNotIn('- D', calls[-1][2]['body'])

    def test_closes_when_all_is_well_and_ignores_other_issues(self):
        other = {'number': 3, 'title': '超市網站已自動重新開放', 'body': ''}
        mine = {'number': 7, 'title': sh.ISSUE_TITLE, 'body': '<!-- health-keys: a -->'}
        api, calls = self.issue_api([other, mine])
        self.assertEqual(sh.notify([], ['Optus 已先隱藏'], NOW, api=api), 'closed')
        self.assertEqual(calls[-1], ('PATCH', '/issues/7', {'state': 'closed', 'state_reason': 'completed'}))
        closing = calls[-2][2]['body']
        self.assertIn('需要處理的問題都沒有了', closing)
        self.assertIn('- Optus 已先隱藏', closing)          # what still goes on is said, not "all back to normal"
        api, calls = self.issue_api([other])
        self.assertEqual(sh.notify([], [], NOW, api=api), 'nothing to tell')
        self.assertEqual(len(calls), 1)

    def test_github_trouble_never_raises(self):
        def broken(method, path, body=None):
            raise OSError('network down')
        self.assertEqual(sh.notify([('a', 'A')], [], NOW, api=broken), 'issue api failed')


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""官方頁面變動監看 (scripts/official_watch.py): which addresses, reading a page's own words, and when to tell."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import official_watch as ow  # noqa: E402

UTC = dt.timezone.utc
DAY1 = dt.datetime(2026, 12, 17, 20, 17, tzinfo=UTC)     # 06:17 Brisbane on the 18th
LONG = ('Working holiday makers pay 15% tax on income up to $45,000. Employers must register with the ATO. '
        'Rates from 1 July 2026 are shown in the table below for each income band and year. ')


def page(title, body, extra=''):
    return (f'<html><head><title>{title}</title></head><body><nav>Home Menu</nav><div class="breadcrumb">Home &gt; Tax</div>'
            f'<main><h1>{title}</h1><p>{body}</p>{extra}<p>Last updated 1 July 2025</p><div class="page-feedback">Was this page helpful?</div>'
            f'</main><footer>Copyright</footer><script>var x = 1;</script></body></html>')


def resp(status, url, text='', ctype='text/html; charset=utf-8', final=None, error=''):
    return ow.Resp(status, final or url, text, ctype, error)


class FakeWeb:
    def __init__(self, pages, robots=None):
        self.pages, self.robots, self.calls = pages, robots or {}, []

    def get(self, url, body=True, tries=2):
        self.calls.append(url)
        r = self.pages.get(url)
        return r if r is not None else resp(404, url, 'not here')

    def allowed(self, url):
        return self.robots.get(url, True)


class Addresses(unittest.TestCase):
    def test_official_and_clean(self):
        self.assertTrue(ow.is_official('https://www.ato.gov.au/x'))
        self.assertTrue(ow.is_official('https://www.nhi.gov.tw/a.pdf'))
        self.assertTrue(ow.is_official('https://www.npa.go.jp/x.html'))
        self.assertFalse(ow.is_official('https://www.commbank.com.au/x'))
        self.assertFalse(ow.is_official('https://notgov.au.example.com/'))
        self.assertEqual(ow.clean_url('https://www.abf.gov.au/x/incoming-passenger-card-(ipc)'),
                         'https://www.abf.gov.au/x/incoming-passenger-card-(ipc)')
        self.assertEqual(ow.clean_url('https://www.ato.gov.au/a/b).'), 'https://www.ato.gov.au/a/b')
        self.assertEqual(ow.clean_url('https://www.ato.gov.au/a/b#top'), 'https://www.ato.gov.au/a/b')

    def test_content_or_link(self):
        watch = ['https://www.ato.gov.au/tax-rates-and-codes/tax-rates-working-holiday-makers',
                 'https://www.fairwork.gov.au/pay-and-wages/minimum-wages',
                 'https://www.servicesaustralia.gov.au/when-reciprocal-health-care-agreements-apply-and-you-visit-australia']
        link = ['https://www.ato.gov.au/', 'https://www.ppsr.gov.au', 'https://my.gov.au/', 'https://online.immi.gov.au/lusc/login',
                'https://www.abf.gov.au/files/ipc-sample-english.pdf', 'https://www.nhi.gov.tw/ch/dl-80328-abc-1.pdf',
                'https://www.thb.gov.tw/News_Download.aspx?n=561', 'https://www.nsw.gov.au/driving-boating-and-transport',
                'https://minister.infrastructure.gov.au/c-king/media-release/x',
                'https://www.service.nsw.gov.au/transaction/check-a-vehicle-registration']
        for u in watch:
            self.assertEqual(ow.mode_of(u), 'watch', u)
        for u in link:
            self.assertEqual(ow.mode_of(u), 'link', u)

    def test_same_place_and_names(self):
        self.assertTrue(ow.same_place('https://www.ato.gov.au/a/b', 'https://ato.gov.au/A/b/'))
        self.assertTrue(ow.same_place('https://www.ato.gov.au/a/b', 'https://www.ato.gov.au/a/b?ref=nav'))   # site added a query
        self.assertFalse(ow.same_place('https://www.ato.gov.au/a/b', 'https://www.ato.gov.au/a/c'))
        self.assertFalse(ow.same_place('https://x.gov.au/p?id=1', 'https://x.gov.au/p?id=2'))
        a, b = ow.slug('https://www.ato.gov.au/a/b'), ow.slug('https://www.ato.gov.au/a/b?x=1')
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith('www-ato-gov-au-a-b-'))

    def test_extract_from_guide_data_and_bundles(self):
        js = ("urls: { whmRates: 'https://www.ato.gov.au/tax-rates-and-codes/tax-rates-working-holiday-makers',\n"
              " bank: 'https://www.commbank.com.au/x', ipc: 'https://www.abf.gov.au/a/card-(ipc)' }\n"
              '{name:"QLD",url:"https://www.qld.gov.au/transport/safety/signs/hazard"} `https://www.ato.gov.au/${p}`')
        got = dict(ow.extract(js))
        self.assertEqual(got['https://www.ato.gov.au/tax-rates-and-codes/tax-rates-working-holiday-makers'], 'whmRates')
        self.assertEqual(got['https://www.abf.gov.au/a/card-(ipc)'], 'ipc')
        self.assertIsNone(got['https://www.qld.gov.au/transport/safety/signs/hazard'])     # 'url' is not a name
        self.assertNotIn('https://www.commbank.com.au/x', got)
        self.assertFalse(any('${' in u for u in got))
        html = '<script src="content/data.js?v=3"></script><script src="https://cdn.example.com/a.js"></script><script type="module" src="/assets/i.js"></script>'
        self.assertEqual(ow.script_urls(html, 'https://hub.test/policy/'),
                         ['https://hub.test/policy/content/data.js?v=3', 'https://hub.test/assets/i.js'])


class Reading(unittest.TestCase):
    def test_main_text_keeps_only_the_pages_own_words(self):
        html = page('Tax rates', LONG, '<p>瀏覽人次：12345</p><p>QC 12345</p><ul><li>15% up to $45,000</li></ul>')
        text = ow.main_text(html)
        self.assertIn('15% up to $45,000', text)
        self.assertIn('Working holiday makers pay 15% tax', text)
        for gone in ('Home Menu', 'Home > Tax', 'Last updated', 'Was this page helpful', 'Copyright', 'var x', '瀏覽人次', 'QC 12345'):
            self.assertNotIn(gone, text)
        # the same page on another day with a new date and visit count reads the same
        again = page('Tax rates', LONG, '<p>瀏覽人次：99999</p><p>QC 12345</p><ul><li>15% up to $45,000</li></ul>').replace('1 July 2025', '3 March 2026')
        self.assertEqual(ow.main_text(again), text)

    def test_look_kinds(self):
        u = 'https://www.ato.gov.au/a/b'
        cases = [
            (resp(200, u, page('Tax rates', LONG)), 'ok'),
            (resp(404, u), 'gone'),
            (resp(200, u, page('Page not found', 'Sorry')), 'gone'),
            (resp(403, u, 'Access Denied'), 'unreadable'),
            (resp(0, u, error='ConnectTimeout'), 'unreadable'),
            (resp(200, u, '<html><title>Just a moment...</title><body>Just a moment... enable JavaScript and cookies</body></html>'), 'unreadable'),
            (resp(200, u, '<html><title>Tax rates</title><body><div id="root"></div></body></html>'), 'ok'),   # script-only page
        ]
        for r, kind in cases:
            got = ow.look(FakeWeb({u: r}), u, 'watch')
            self.assertEqual(got['kind'], kind, r.status)
        self.assertTrue(ow.look(FakeWeb({u: resp(0, u, error='ReadTimeout')}), u, 'watch')['net'])
        ok = ow.look(FakeWeb({u: resp(200, u, page('Tax rates', LONG))}), u, 'watch')
        self.assertEqual(ok['title'], 'Tax rates')
        self.assertIn('15% tax', ok['text'])
        blocked = ow.look(FakeWeb({}, robots={u: False}), u, 'watch')
        self.assertEqual((blocked['kind'], blocked['why']), ('unreadable', 'robots.txt 不允許自動程式讀這頁'))
        self.assertTrue(blocked['refused'])
        self.assertTrue(ow.look(FakeWeb({u: resp(403, u, 'Access Denied')}), u, 'watch')['refused'])
        self.assertFalse(ow.look(FakeWeb({u: resp(0, u, error='ConnectTimeout')}), u, 'watch')['refused'])
        thin = ow.look(FakeWeb({u: resp(200, u, '<html><title>Tax rates</title><body><div id="root"></div></body></html>')}), u, 'watch')
        self.assertEqual((thin['kind'], thin['text'], thin['thin']), ('ok', '', True))
        self.assertEqual(ow.look(FakeWeb({u: resp(200, u, '')}), u, 'link')['kind'], 'ok')

    def test_robots_txt_is_respected(self):
        class Session:
            def __init__(self, answers):
                self.answers, self.asked = answers, []

            def get(self, url, **kw):
                self.asked.append((url, kw['headers']['User-Agent']))
                status, text, ctype = self.answers.get(url, (200, '<html>page</html>', 'text/html'))

                class R:
                    pass
                r = R()
                r.status_code, r.url, r.text, r.headers, r.encoding, r.apparent_encoding = status, url, text, {'content-type': ctype}, 'utf-8', 'utf-8'
                r.close = lambda: None
                return r
        s = Session({'https://a.gov.au/robots.txt': (200, 'User-agent: *\nDisallow: /private\n', 'text/plain'),
                     'https://b.gov.au/robots.txt': (404, 'no', 'text/html'),
                     'https://c.gov.au/robots.txt': (503, 'busy', 'text/html'),
                     'https://d.gov.au/robots.txt': (200, '<html>home</html>', 'text/html')})
        web = ow.Web(session=s, sleep=lambda x: None, clock=lambda: 0)
        self.assertFalse(web.allowed('https://a.gov.au/private/x'))
        self.assertTrue(web.allowed('https://a.gov.au/open/x'))
        self.assertTrue(web.allowed('https://b.gov.au/x'))
        self.assertIsNone(web.allowed('https://c.gov.au/x'))
        self.assertTrue(web.allowed('https://d.gov.au/x'))
        self.assertEqual(sum(1 for url, _ in s.asked if url == 'https://a.gov.au/robots.txt'), 1)   # asked once per site
        self.assertTrue(all(ow.BOT in ua for _, ua in s.asked))                                      # honest name, every time

    def test_same_site_requests_are_spaced(self):
        waits, now = [], [0.0]

        class Session:
            def get(self, url, **kw):
                class R:
                    status_code, text, headers, encoding, apparent_encoding = 200, 'x', {'content-type': 'text/plain; charset=utf-8'}, 'utf-8', 'utf-8'

                    def close(self):
                        pass
                r = R()
                r.url = url
                return r
        web = ow.Web(session=Session(), sleep=lambda x: (waits.append(x), now.__setitem__(0, now[0] + x)), clock=lambda: now[0])
        web.get('https://a.gov.au/1')
        web.get('https://a.gov.au/2')
        web.get('https://b.gov.au/1')
        self.assertEqual(waits, [ow.SAME_HOST_GAP])


class Flow(unittest.TestCase):
    """Several days in a row, with a fake web."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.state = os.path.join(self.dir, 'official_watch.json')
        self.dates = os.path.join(self.dir, 'official_dates.json')
        self.text = os.path.join(self.dir, 'official')
        with open(self.dates, 'w', encoding='utf-8') as f:
            json.dump({'reminders': []}, f)
        self.sources = ow.SOURCES
        ow.SOURCES = [('打工度假指南', 'https://hub.test/policy/')]
        self.comments = []

    def tearDown(self):
        ow.SOURCES = self.sources

    A = 'https://www.ato.gov.au/tax-rates-and-codes/tax-rates-working-holiday-makers'
    B = 'https://www.fairwork.gov.au/pay-and-wages/minimum-wages'
    C = 'https://my.gov.au/'
    D = 'https://immi.homeaffairs.gov.au/visas/getting-a-visa/visa-listing/work-holiday-462'

    def web(self, cited=None, **pages):
        cited = cited if cited is not None else {'whmRates': self.A, 'minWage': self.B, 'mygov': self.C, 'v462': self.D}
        js = 'urls: {' + ', '.join(f"{k}: '{u}'" for k, u in cited.items()) + '}'
        base = {'https://hub.test/policy/': resp(200, 'https://hub.test/policy/', '<html><script src="content/data.js"></script></html>'),
                'https://hub.test/policy/content/data.js': resp(200, 'https://hub.test/policy/content/data.js', js, 'text/javascript'),
                self.A: resp(200, self.A, page('Tax rates – working holiday makers', LONG)),
                self.B: resp(200, self.B, page('Minimum wages', LONG + ' The national minimum wage is $24.95 per hour.')),
                self.C: resp(200, self.C, ''),
                self.D: resp(403, self.D, 'Access Denied')}
        base.update(pages)
        return FakeWeb(base)

    def api(self, method, path, body=None):
        if method == 'GET':
            return [{'number': 7, 'title': ow.ISSUE_TITLE}] if self.comments else []
        self.comments.append((path, body))
        return {}

    def day(self, n, web, api=None):
        return ow.run(now=DAY1 + dt.timedelta(days=n), web=web, api=api or self.api, state_path=self.state,
                      dates_path=self.dates, text_dir=self.text, clock=lambda: 0)

    def test_days(self):
        # day 1: first look = remember only, nothing to tell
        state, ev, added, removed, done = self.day(0, self.web())
        self.assertEqual(done, 'nothing to tell')
        self.assertEqual(len(added), 4)
        self.assertEqual(state['pages'][self.A]['mode'], 'watch')
        self.assertEqual(state['pages'][self.C]['mode'], 'link')
        self.assertEqual(state['pages'][self.A]['key'], 'whmRates')
        self.assertEqual(state['pages'][self.A]['title'], 'Tax rates – working holiday makers')
        self.assertTrue(os.path.exists(os.path.join(self.text, state['pages'][self.A]['file'])))
        self.assertEqual(state['summary']['unreadable'], 1)
        self.assertEqual(state['summary']['refused'], 1)
        self.assertTrue(state['pages'][self.D]['refused'])

        # day 2: tax page changed; minimum wage page 404 (once is not enough); D still refused (2 days)
        changed = page('Tax rates – working holiday makers', LONG.replace('$45,000', '$46,000'))
        state, ev, *_, done = self.day(1, self.web(**{self.A: resp(200, self.A, changed), self.B: resp(404, self.B)}))
        self.assertEqual(done, 'opened')
        body = self.comments[-1][1]['body']
        self.assertIn('內容有變（1 頁）', body)
        self.assertIn('＋ Working holiday makers pay 15% tax on income up to $46,000', body)
        self.assertIn('－ Working holiday makers pay 15% tax on income up to $45,000', body)
        self.assertIn('打工度假指南・whmRates', body)
        self.assertNotIn('頁面不見了', body)
        self.assertIn('新增 1 行、刪除 1 行', body)
        self.assertIn('怎麼處理', body)                     # the first comment opens the issue with how to act on it

        # day 3: 404 again = gone; tax page as yesterday = nothing new; D has refused the robot from the very first day:
        # counted in the summary, never emailed (nothing can be done about it here)
        state, ev, *_, done = self.day(2, self.web(**{self.A: resp(200, self.A, changed), self.B: resp(404, self.B)}))
        self.assertEqual(done, 'commented')
        body = self.comments[-1][1]['body']
        self.assertIn('頁面不見了', body)
        self.assertNotIn('連續 3 天讀不到', body)
        self.assertNotIn('內容有變', body)
        self.assertEqual(ev['unreadable'], [])
        self.assertEqual(state['pages'][self.D]['fail_days'], 3)

        # day 4: the same again = nothing new to tell (no repeated emails)
        n = len(self.comments)
        state, ev, *_, done = self.day(3, self.web(**{self.A: resp(200, self.A, changed), self.B: resp(404, self.B)}))
        self.assertEqual((done, len(self.comments)), ('nothing to tell', n))

        # days 5-6: D readable again; my.gov.au now sends people to a new address two days in a row = moved
        moved = {self.A: resp(200, self.A, changed), self.B: resp(404, self.B),
                 self.C: resp(200, self.C, '', final='https://my.gov.au/en/home'),
                 self.D: resp(200, self.D, page('Work and Holiday visa (subclass 462)', LONG))}
        state, ev, *_ = self.day(4, self.web(**moved))
        self.assertEqual(ev['recovered'], [])          # never told, so nothing to take back
        self.assertNotIn('refused', state['pages'][self.D])
        self.assertEqual(ev['moved'], [])
        state, ev, *_, done = self.day(5, self.web(**moved))
        self.assertEqual(ev['moved'], [self.C])
        self.assertIn('→ https://my.gov.au/en/home', self.comments[-1][1]['body'])
        self.assertNotIn('unreadable', state['pages'][self.D]['told'])

        # days 7-8: the guide stopped citing the minimum wage page: forgotten after two runs, its text file removed
        cited = {'whmRates': self.A, 'mygov': self.C, 'v462': self.D}
        b_file = os.path.join(self.text, state['pages'][self.B].get('file') or 'none')
        state, *_ = self.day(6, self.web(cited=cited, **moved))
        self.assertIn(self.B, state['pages'])
        state, ev, added, removed, _ = self.day(7, self.web(cited=cited, **moved))
        self.assertEqual(removed, [self.B])
        self.assertNotIn(self.B, state['pages'])
        self.assertFalse(os.path.exists(b_file))


    def test_blocked_after_readable_is_told_once(self):
        ok = {self.D: resp(200, self.D, page('Work and Holiday visa (subclass 462)', LONG))}
        refused = {self.D: resp(403, self.D, 'Access Denied')}
        state, ev, *_ = self.day(0, self.web(**ok))
        self.assertEqual(state['pages'][self.D]['status'], 'ok')
        for n in (1, 2):                                   # two days refused: not yet
            state, ev, *_ = self.day(n, self.web(**refused))
            self.assertEqual(ev['unreadable'], [])
        state, ev, *_, done = self.day(3, self.web(**refused))   # third day in a row: tell once
        self.assertEqual(ev['unreadable'], [self.D])
        self.assertIn('連續 3 天讀不到', self.comments[-1][1]['body'])
        n = len(self.comments)
        state, ev, *_, done = self.day(4, self.web(**refused))   # no repeats
        self.assertEqual((ev['unreadable'], len(self.comments)), ([], n))
        state, ev, *_ = self.day(5, self.web(**ok))              # readable again
        self.assertEqual(ev['recovered'], [self.D])
        self.assertNotIn('unreadable', state['pages'][self.D]['told'])
    def test_guide_not_readable_keeps_the_list(self):
        self.day(0, self.web())
        broken = self.web(**{'https://hub.test/policy/': resp(503, 'https://hub.test/policy/')})
        state, *_ = self.day(1, broken)
        state, *_ = self.day(2, broken)
        self.assertEqual(len(state['pages']), 4)

    def test_github_down_tells_the_change_next_time(self):
        self.day(0, self.web())
        changed = page('Tax rates – working holiday makers', LONG + ' New rule from 2027.')

        def down(method, path, body=None):
            raise OSError('GitHub down')
        state, ev, *_, done = self.day(1, self.web(**{self.A: resp(200, self.A, changed)}), api=down)
        self.assertEqual(done, 'issue api failed')
        self.assertEqual(len(state['untold']), 1)
        state, ev, *_, done = self.day(2, self.web(**{self.A: resp(200, self.A, changed)}))
        self.assertEqual(done, 'opened')
        self.assertIn('New rule from 2027.', self.comments[-1][1]['body'])
        self.assertEqual(state['untold'], [])

    def test_time_budget(self):
        self.day(0, self.web())
        with open(self.state, encoding='utf-8') as f:
            before = json.load(f)['pages'][self.A]['checked_at']
        state, ev, *_ = ow.run(now=DAY1 + dt.timedelta(days=1), web=self.web(), api=self.api, state_path=self.state,
                               dates_path=self.dates, text_dir=self.text, clock=iter([0] + [10 ** 6] * 50).__next__)
        self.assertEqual(ev['skipped'], 4)
        self.assertEqual(state['pages'][self.A]['checked_at'], before)


class Reminders(unittest.TestCase):
    DATES = {'reminders': [{'date': '2027-03-01', 'text': 'new rules'}, {'every': '07-02', 'text': 'new year'}]}

    def test_due_once(self):
        at = lambda d: dt.datetime.combine(d, dt.time(6, 17), tzinfo=ow.BNE)   # noqa: E731
        self.assertEqual(ow.due_reminders(self.DATES, [], at(dt.date(2027, 2, 28))), [])
        self.assertEqual([t for t, _ in ow.due_reminders(self.DATES, [], at(dt.date(2027, 3, 1)))], ['2027-03-01'])
        self.assertEqual([t for t, _ in ow.due_reminders(self.DATES, [], at(dt.date(2027, 3, 5)))], ['2027-03-01'])
        self.assertEqual(ow.due_reminders(self.DATES, ['2027-03-01'], at(dt.date(2027, 3, 2))), [])
        self.assertEqual(ow.due_reminders(self.DATES, [], at(dt.date(2027, 3, 20))), [])        # too long ago
        self.assertEqual([t for t, _ in ow.due_reminders(self.DATES, [], at(dt.date(2027, 7, 2)))], ['07-02@2027'])
        self.assertEqual(ow.due_reminders(self.DATES, ['07-02@2027'], at(dt.date(2027, 7, 3))), [])
        self.assertEqual([t for t, _ in ow.due_reminders(self.DATES, ['07-02@2027'], at(dt.date(2028, 7, 2)))], ['07-02@2028'])

    def test_shipped_dates_file_reads(self):
        with open(os.path.join(ROOT, 'data', 'official_dates.json'), encoding='utf-8') as f:
            d = json.load(f)
        self.assertTrue(d['reminders'])
        for item in d['reminders']:
            self.assertTrue(item.get('date') or item.get('every'))
            self.assertTrue(item['text'])
        at = dt.datetime(2027, 3, 1, 7, 0, tzinfo=ow.BNE)
        self.assertTrue(ow.due_reminders(d, [], at))


if __name__ == '__main__':
    unittest.main()

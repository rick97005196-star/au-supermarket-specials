"""超市網站暫停開關：scripts/maintenance_check.py 只在 Coles 與 Woolworths 都達門檻時才重新開放。"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import maintenance_check as mc  # noqa: E402

CFG = {'closed': True, 'reopen_when': {'Coles': 4500, 'Woolworths': 5000}}


def stats(coles, woolies):
    return {'current': {'by_store': {'Coles': coles, 'Woolworths': woolies, 'ALDI': 100}}}


class Decide(unittest.TestCase):
    def test_both_low(self):
        self.assertFalse(mc.decide(CFG, stats(225, 171))[1])

    def test_one_store_still_low(self):
        self.assertFalse(mc.decide(CFG, stats(932, 7200))[1])
        self.assertFalse(mc.decide(CFG, stats(5600, 1170))[1])

    def test_both_normal(self):
        counts, ok = mc.decide(CFG, stats(4500, 5000))
        self.assertTrue(ok)
        self.assertEqual(counts, {'Coles': 4500, 'Woolworths': 5000})

    def test_missing_store_or_stats(self):
        self.assertFalse(mc.decide(CFG, {'current': {'by_store': {'Coles': 6000}}})[1])
        self.assertFalse(mc.decide(CFG, {})[1])
        self.assertFalse(mc.decide({'closed': True}, stats(9000, 9000))[1])   # no thresholds: never open


class Main(unittest.TestCase):
    def run_with(self, cfg, st):
        d = tempfile.mkdtemp()
        mc.FLAG, mc.STATS = os.path.join(d, 'm.json'), os.path.join(d, 's.json')
        for p, v in ((mc.FLAG, cfg), (mc.STATS, st)):
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(v, f)
        os.environ.pop('GH_TOKEN', None)
        os.environ.pop('GITHUB_OUTPUT', None)
        mc.main()
        with open(mc.FLAG, encoding='utf-8') as f:
            return json.load(f)

    def test_stays_closed(self):
        out = self.run_with(dict(CFG), stats(225, 171))
        self.assertTrue(out['closed'])
        self.assertEqual(out['last_counts'], {'Coles': 225, 'Woolworths': 171})

    def test_reopens(self):
        out = self.run_with(dict(CFG), stats(5800, 7100))
        self.assertFalse(out['closed'])
        self.assertTrue(out['reopened_at'])

    def test_open_site_is_never_closed(self):
        out = self.run_with({'closed': False, 'reopen_when': CFG['reopen_when']}, stats(10, 10))
        self.assertFalse(out['closed'])

    def test_repo_flag_is_valid(self):
        with open(os.path.join(ROOT, 'static', 'maintenance.json'), encoding='utf-8') as f:
            cfg = json.load(f)
        self.assertIsInstance(cfg['closed'], bool)
        self.assertEqual(set(cfg['reopen_when']), {'Coles', 'Woolworths'})


if __name__ == '__main__':
    unittest.main()

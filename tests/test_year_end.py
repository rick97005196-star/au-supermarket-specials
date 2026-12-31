"""跨年檔期與「同一個問題只通知一次」的測試。

2026-12-30：ALDI 檔期寫成沒有年份的「(12/30 - 01/05)」，檢查程式把 01/05 當成今年 1 月 5 日（已過期），
把 ALDI 2,584 件全部下架、判定資料壞掉而停止上線，而且每次更新都寄一封失敗信（一天 37 封）。
"""
import datetime as dt
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_data  # noqa: E402
from check_data import range_end, alerts_to_send, alert_key  # noqa: E402
from item_rules import problems  # noqa: E402

D = dt.date
ALDI = 'Super Savers & Special Buys (12/30 - 01/05)'

# ---- 沒有年份的日期＝離今天最近的那一個 ----
assert range_end(ALDI, D(2026, 12, 30)) == D(2027, 1, 5)
assert range_end(ALDI, D(2026, 12, 31)) == D(2027, 1, 5)        # 出事當天
assert range_end(ALDI, D(2027, 1, 1)) == D(2027, 1, 5)
assert range_end(ALDI, D(2027, 1, 5)) == D(2027, 1, 5)
assert range_end(ALDI, D(2027, 1, 8)) == D(2027, 1, 5)          # 真的過期了還是認得出來
assert range_end('Special Buys 預告 (01/06 - 01/12)', D(2026, 12, 31)) == D(2027, 1, 12)
assert range_end('本週特價 (12/23 - 12/29)', D(2027, 1, 2)) == D(2026, 12, 29)    # 年初看去年底的舊檔期
assert range_end('本週特價 (09/23 - 09/29)', D(2026, 9, 25)) == D(2026, 9, 29)    # 平常日子不變
assert range_end('本週特價 (09/23 - 09/29)', D(2026, 10, 5)) == D(2026, 9, 29)
assert range_end('(02/24 - 02/29)', D(2028, 2, 26)) == D(2028, 2, 29)             # 閏年
# 有寫年份的照年份
assert range_end('Wed 30 Dec 2026 - Tue 5 Jan 2027', D(2026, 12, 31)) == D(2027, 1, 5)
assert range_end('Wed 18 Nov 2026 - Tue 24 Nov 2026', D(2027, 3, 1)) == D(2026, 11, 24)
# 月份名稱但沒寫年份
assert range_end('Wed 30 Dec - Tue 5 Jan', D(2026, 12, 31)) == D(2027, 1, 5)
assert range_end('Wed 30 Dec - Tue 5 Jan', D(2027, 1, 2)) == D(2027, 1, 5)
assert range_end('', D(2026, 12, 31)) is None and range_end('no dates', D(2026, 12, 31)) is None

# ---- 逐筆檢查：跨年那一週的 ALDI 商品不能被當成過期 ----
item = {'store': 'ALDI', 'period': 'current', 'title': 'BROAD OAK FARMS RSPCA Approved Chicken', 'price': 6.99,
        'price_display': '$6.99', 'product_url': 'https://www.aldi.com.au/product/x', 'date_range': ALDI}
for day in (D(2026, 12, 30), D(2026, 12, 31), D(2027, 1, 1), D(2027, 1, 5), D(2027, 1, 6)):
    why = problems(item, day, lambda r, day=day: range_end(r, day))
    assert why == [], (day, why)
why = problems(item, D(2027, 1, 8), lambda r: range_end(r, D(2027, 1, 8)))
assert any('過期' in w for w in why), why                       # 過期 2 天以上照樣下架

# ---- 同一個問題只通知一次 ----
assert alert_key('ALDI 有 2584 件（49%）資料不合理') == alert_key('ALDI 有 2590 件（50%）資料不合理')
assert alert_key('ALDI 有 5 件資料不合理') != alert_key('Coles 有 5 件資料不合理')
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, 'alert_state.json')
    t0 = dt.datetime(2026, 12, 30, 0, 0, tzinfo=dt.timezone.utc)
    h = lambda n: t0 + dt.timedelta(hours=n)
    a, b = 'ALDI 本週特價變成 0 件（原本 2564 件），已停止上線', 'Coles 本週只有 319 件'
    assert alerts_to_send([a], True, h(0), path) == ([a], [])                 # 第一次：寄
    a2 = a.replace('2564', '2570')
    assert alerts_to_send([a2], True, h(0.3), path) == ([], [a2])             # 之後每次更新：不寄
    assert alerts_to_send([a2, b], True, h(1), path) == ([b], [a2])           # 新的問題只寄新的那個
    for n in range(2, 72):
        assert alerts_to_send([a, b], True, h(n), path)[0] == [], n
    assert alerts_to_send([a, b], True, h(73), path) == ([a, b], [])          # 擋住上線滿 3 天：再提醒一次
    assert alerts_to_send([a, b], True, h(74), path) == ([], [a, b])
    assert alerts_to_send([b], False, h(75), path) == ([], [b])
    assert alerts_to_send([b], False, h(75 + 24 * 10), path) == ([b], [])     # 中間 6 小時以上沒出現＝新的一次
    for n in range(1, 30):                                                    # 沒擋上線的問題持續出現：不再寄
        assert alerts_to_send([b], False, h(75 + 240 + n * 5), path)[0] == [], n
    assert alerts_to_send([], False, h(600), path) == ([], [])
    assert alerts_to_send([a], True, h(601), path) == ([a], [])               # 好了以後再壞：再寄一次
    assert alerts_to_send([a, a], True, h(601.5), path) == ([], [a])          # 同一則重複只算一次
    open(path, 'w').write('not json')                                         # 記錄檔壞掉：照樣寄，不漏報
    assert alerts_to_send([a], True, h(602), path) == ([a], [])

# ---- 網站上的檔期判斷（static/app.js parseWeekRange）也用同一個原則 ----
JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const body = src.slice(src.indexOf('function parseWeekRange('), src.indexOf('// Weekly switch-over for the shopping list'));
let today = '';
const parse = new Function('_brisbaneToday', body + '; return parseWeekRange;')(() => today);
const eq = (day, text, start, end) => { today = day; const r = parse(text);
  if (!r || r.start !== start || r.end !== end) { console.error('FAIL', day, text, JSON.stringify(r)); process.exit(1); } };
eq('2026-12-31', '(12/30 - 01/05)', '2026-12-30', '2027-01-05');
eq('2027-01-01', '(12/30 - 01/05)', '2026-12-30', '2027-01-05');
eq('2027-01-05', '(12/30 - 01/05)', '2026-12-30', '2027-01-05');
eq('2026-12-31', '(01/06 - 01/12)', '2027-01-06', '2027-01-12');
eq('2026-12-29', '(12/30 - 01/05)', '2026-12-30', '2027-01-05');
eq('2027-01-02', '(12/23 - 12/29)', '2026-12-23', '2026-12-29');
eq('2026-10-08', '(10/07 - 10/13)', '2026-10-07', '2026-10-13');
eq('2026-10-01', '(10/07 - 10/13)', '2026-10-07', '2026-10-13');
eq('2026-12-31', 'Wed 30 Dec 2026 - Tue 5 Jan 2027', '2026-12-30', '2027-01-05');
"""
subprocess.run(['node', '-e', JS, os.path.join(ROOT, 'static', 'app.js')], check=True)
print('test_year_end: OK')

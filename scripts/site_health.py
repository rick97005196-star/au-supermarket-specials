"""
全站資料健康檢查（2026-12-16，使用者要「防錯誤機制」）。

每 3 小時（Cloudflare 定時器準時啟動 .github/workflows/site_health.yml）打開平台每個網站「網站本身正在用的
資料檔」，檢查三件事：
  1. 資料有沒有停止更新（例：找優惠地圖的 items.json 兩天沒換日期、超市網站還是上週的特價）；
  2. 件數有沒有突然變少（例：生日優惠少於 90 筆）；
  3. 網站打不打得開。
結果寫在 data/health.json，有問題就開一則 GitHub Issue「全站資料健康警報」（GitHub 會寄信），
有新的問題在同一則留言，全部恢復就自動留言並關閉。

防誤報：
  * 同一個問題要「連續兩次檢查」都看到才通知（一次網路不穩不算）；同一個問題不重複寄信。
  * 已經知道、網站上也已經自己說明的狀況（Coles 官網拒絕讀取、Woolworths 官網停擺、超市網站暫停服務中）
    寫在「知道就好」，不算問題。
  * 只讀公開網址（GitHub 的執行紀錄除外），不改任何網站資料；檢查本身出錯也不讓工作失敗
    （工作失敗 GitHub 也會寄信，那又是另一種誤報）。
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'health.json')
OFFICIAL = os.path.join(ROOT, 'data', 'official_watch.json')   # scripts/official_watch.py, this repository
UA = 'Mozilla/5.0 (compatible; au-sites-health-check)'
ISSUE_TITLE = '全站資料健康警報'
BNE = dt.timezone(dt.timedelta(hours=10))          # Queensland: UTC+10 all year, no daylight saving

SUPER = 'https://au-supermarket-specials.pages.dev'
PHARMACY = 'https://au-pharmacy-specials.pages.dev'
BIRTHDAY = 'https://au-birthday-deals.pages.dev'
DEALS = 'https://au-deals-map.pages.dev'
JOBS = 'https://workingholiday-qld.pages.dev'
HUB = 'https://au-working-holiday.pages.dev'
ROAD = 'https://au-road-guide.pages.dev'

# Normal on 16 Dec 2026: ALDI 97-135 specials a week (QLD), Chemist Warehouse ~26,000 products, birthday 116,
# deals map 229, Threads 130 posts, 6 prepaid SIM carriers. A count below these lower limits = something broke.
MIN_COUNTS = {
    'aldi': 40,
    'pharmacy_products': 15000,
    'birthday': 90,
    'deals': 140,
    'threads': 60,
    'sim_providers': 5,
}
SUPER_RUN_HOURS = 14      # the supermarket update runs at least every 12 hours (Thu-Sun 10:17 and 22:17)
PHARMACY_HOURS = 30       # the Chemist Warehouse site is rebuilt twice a day (03:37 and 19:37)
THREADS_HOURS = 30        # Threads posts: GitHub's schedule, measured gaps up to ~20 hours (6-16 Dec 2026)
SIM_WARN_DAYS = 3         # the SIM page hides a carrier after 4 days without a successful check
SIM_HIDE_DAYS = 4
HEARTBEAT_HOURS = 24      # data/health.json is saved when something changes, else once a day
OFFICIAL_HOURS = 30       # the official-page watch runs once a day (06:17)


# ---------- time helpers ----------

def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def parse_time(s):
    """ISO time (with or without Z / offset) or YYYY-MM-DD (taken as Brisbane midnight) -> aware datetime."""
    if not s or not isinstance(s, str):
        return None
    s = s.strip()
    try:
        if len(s) == 10:
            return dt.datetime.strptime(s, '%Y-%m-%d').replace(tzinfo=BNE)
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        t = dt.datetime.fromisoformat(s.replace(' ', 'T'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def ago(hours):
    """'不到 1 小時前' rather than '0 小時前'."""
    return '不到 1 小時前' if hours < 1 else f'{hours:.0f} 小時前'


def hours_old(s, now):
    t = parse_time(s)
    return None if t is None else (now - t).total_seconds() / 3600


def days_behind(date_str, now):
    """How many Brisbane days a date is behind today (0 = today)."""
    t = parse_time(date_str)
    return None if t is None else (now.astimezone(BNE).date() - t.astimezone(BNE).date()).days


def parse_range(rng):
    """'Wed 16 Dec 2026 - Tue 22 Dec 2026' -> (date(2026,12,16), date(2026,12,22)); (None, None) if unreadable."""
    m = re.findall(r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})', rng or '')
    if len(m) < 2:
        return None, None
    try:
        return tuple(dt.datetime.strptime(' '.join(x), '%d %b %Y').date() for x in (m[0], m[1]))
    except ValueError:
        return None, None


def wednesday_morning(now):
    """The weekly switch-over (Wednesday 00:01 Brisbane) is still filling the new week."""
    b = now.astimezone(BNE)
    return b.weekday() == 2 and b.hour < 12


# ---------- checks: each returns (problems, infos, detail) ----------
# A problem is (key, text). The key stays the same while it is the same problem, so it is told only once.

def check_super(stats, flag, run_hours, now):
    probs, info = [], []
    cur = (stats or {}).get('current') or {}
    by = cur.get('by_store') or {}
    rng = cur.get('date_range') or ''
    start, end = parse_range(rng)
    today = now.astimezone(BNE).date()
    if end is None:
        probs.append(('super:week', '超市特價：讀不到網站上的本週檔期'))
    elif today > end and not (wednesday_morning(now) and (today - end).days == 1):
        probs.append(('super:week', f'超市特價：網站上還是上週的特價（{rng}），每週三的換週可能沒有完成'))
    if run_hours is not None and run_hours > SUPER_RUN_HOURS:
        probs.append(('super:runs', f'超市特價：自動更新已經 {run_hours:.0f} 小時沒有跑完（正常最多 12 小時一次）'))
    aldi = int(by.get('ALDI') or 0)
    if aldi < MIN_COUNTS['aldi'] and not wednesday_morning(now):
        probs.append(('super:aldi', f'超市特價：ALDI 本週只有 {aldi} 件（平常約 100 件以上）'))
    for n in (stats or {}).get('notices') or []:
        since = str(n.get('since') or '')[:10]
        if n.get('store') == 'Woolworths' and n.get('kind') == 'website_down':
            info.append(f'Woolworths 官網停擺中（{since} 起），超市網站只能列型錄特價，網站上已有說明')
        elif n.get('store') == 'Woolworths' and n.get('kind') == 'indicative_state':
            st_code = n.get('state') or 'QLD'
            upd = n.get('updated_at') or ''
            info.append(f'Woolworths 官網網購暫停（{since} 起），目前改用瀏覽頁 {st_code} 州參考價'
                        + (f'（更新：{upd}）' if upd else '') + '，網站上已有說明')
        elif n.get('store') == 'Coles' and n.get('kind') == 'refused':
            info.append(f'Coles 官網拒絕本站讀取中（{since} 起），超市網站只能列型錄特價，網站上已有說明')
        elif n.get('store') == 'Coles' and n.get('kind') == 'filling':
            info.append('Coles 本週的官網清單還在讀，網站上已有說明')
    if (flag or {}).get('closed') is True:
        info.append(f"超市網站暫停服務中（{flag.get('since') or '?'} 起；件數恢復正常會自動重新開放）")
    age = hours_old((stats or {}).get('data_updated_at'), now)
    detail = (f"ALDI {aldi:,}、Coles {int(by.get('Coles') or 0):,}、Woolworths {int(by.get('Woolworths') or 0):,} 件"
              + (f'；資料變動：{ago(age)}' if age is not None else '')
              + (f'；自動更新跑完：{ago(run_hours)}' if run_hours is not None else ''))
    return probs, info, detail


def check_pharmacy(data, now):
    probs = []
    age = hours_old((data or {}).get('updated'), now)
    products = len((data or {}).get('products') or [])
    specials = len((data or {}).get('specials') or [])
    last = len((data or {}).get('last') or [])
    if age is None:
        probs.append(('pharmacy:updated', 'Chemist Warehouse：讀不到網站資料的更新時間'))
    elif age > PHARMACY_HOURS:
        probs.append(('pharmacy:stale', f'Chemist Warehouse：網站資料已經 {age:.0f} 小時沒更新（正常每天 2 次）'))
    if products < MIN_COUNTS['pharmacy_products']:
        probs.append(('pharmacy:products', f'Chemist Warehouse：全部商品只剩 {products:,} 件（平常約 26,000 件）'))
    if specials == 0 and last == 0:
        probs.append(('pharmacy:specials', 'Chemist Warehouse：本期和上期型錄特價都是 0 件'))
    return probs, [], f'型錄特價 {specials:,} 件（上期 {last:,}）、全部商品 {products:,} 件'


def check_birthday(data, now):
    probs = []
    deals = (data or {}).get('deals') or []
    if len(deals) < MIN_COUNTS['birthday']:
        probs.append(('birthday:count', f'生日優惠：只剩 {len(deals)} 筆（平常 110 筆以上）'))
    old = [d for d in deals if (days_behind(d.get('verified_date'), now) or 0) > 365]
    if old:
        probs.append(('birthday:verify', f'生日優惠：{len(old)} 筆超過一年沒查證（例：{old[0].get("brand") or "?"}）'))
    return probs, [], f'{len(deals)} 筆'


def check_deals(data, now):
    probs = []
    items = (data or {}).get('items') or []
    behind = days_behind((data or {}).get('updated'), now)
    if behind is None:
        probs.append(('deals:updated', '找優惠地圖：讀不到資料日期'))
    elif behind > 1:
        probs.append(('deals:stale', f"找優惠地圖：資料已經 {behind} 天沒更新（最後 {data.get('updated')}；每天清晨的雲端更新可能沒跑）"))
    if len(items) < MIN_COUNTS['deals']:
        probs.append(('deals:count', f'找優惠地圖：只剩 {len(items)} 筆（平常 200 筆以上）'))
    return probs, [], f"{len(items)} 筆；資料日期 {(data or {}).get('updated') or '?'}"


def check_jobs(api, threads, now):
    probs = []
    behind = days_behind((api or {}).get('updated'), now)
    if behind is None:
        probs.append(('jobs:updated', '全澳打工職缺：讀不到職缺的更新日期'))
    elif behind > 1:
        probs.append(('jobs:stale', f"全澳打工職缺：職缺已經 {behind} 天沒更新（最後 {api.get('updated')}；每天清晨的雲端更新可能沒跑）"))
    age = hours_old((threads or {}).get('checked_at') or (threads or {}).get('updated_at'), now)
    posts = len((threads or {}).get('posts') or [])
    if age is None:
        probs.append(('threads:updated', '全澳打工職缺：讀不到 Threads 徵人貼文的更新時間'))
    elif age > THREADS_HOURS:
        probs.append(('threads:stale', f'全澳打工職缺：Threads 徵人貼文已經 {age:.0f} 小時沒更新'))
    if posts < MIN_COUNTS['threads']:
        probs.append(('threads:count', f'全澳打工職缺：Threads 徵人貼文只剩 {posts} 則（平常 100 則以上）'))
    jobs = len((api or {}).get('jobs') or [])
    return probs, [], f"職缺 {jobs} 筆（{(api or {}).get('updated') or '?'}）、Threads 貼文 {posts} 則"


def check_sim(data, now):
    """A carrier not updated for 3-4 days is a problem (told before the page hides it). After that the page has
    hidden it and shows a note with the official link by itself: "know about it" only, so the alert is not kept
    open for weeks (Optus: refused by its website since 29 Nov 2026, nothing to do but wait)."""
    probs, info = [], []
    provs = (data or {}).get('providers') or []
    if len(provs) < MIN_COUNTS['sim_providers']:
        probs.append(('sim:count', f'預付卡比較：只剩 {len(provs)} 家電信（平常 6 家）'))
    stale = []
    for p in provs:
        name = p.get('name') or p.get('id') or '?'
        days = days_behind(p.get('checked'), now)
        if days is not None and days < SIM_WARN_DAYS:
            continue
        stale.append(name)
        if days is None or days > SIM_HIDE_DAYS:
            info.append(f"預付卡比較：{name} 已經 {days if days is not None else '?'} 天沒有更新成功"
                        f"（最後 {p.get('checked') or '?'}），網站已先隱藏這家並附官網連結")
        else:
            probs.append((f"sim:stale:{p.get('id') or name}",
                          f"預付卡比較：{name} 已經 {days} 天沒有更新成功（最後 {p.get('checked')}；"
                          f"再過 {SIM_HIDE_DAYS + 1 - days} 天網站會先隱藏這家）"))
    return probs, info, f'{len(provs)} 家' + (f'，沒更新：{"、".join(stale)}' if stale else '，全部是最新')


PAGES = (('平台首頁', f'{HUB}/'), ('打工度假指南', f'{HUB}/policy/'), ('交通法規', f'{ROAD}/'),
         ('生日優惠首頁', f'{BIRTHDAY}/'), ('找優惠首頁', f'{DEALS}/'), ('職缺首頁', f'{JOBS}/'),
         ('Chemist Warehouse 首頁', f'{PHARMACY}/'))
# (the supermarket home page is left out: it may be closed on purpose, static/maintenance.json)


def check_official(state, now):
    """官方頁面變動監看 (scripts/official_watch.py): it ran in the last 30 hours. Its own news (a page changed,
    a page gone ...) is told in its own issue「官方頁面變動提醒」, not here."""
    if not state:
        return [('official:none', '官方頁面監看：還沒有結果（scripts/official_watch.py 沒有跑過）')], [], '還沒有結果'
    age = hours_old(state.get('checked_at'), now)
    s = state.get('summary') or {}
    probs = []
    if age is None or age > OFFICIAL_HOURS:
        probs.append(('official:stale', f'官方頁面監看已經 {age:.0f} 小時沒有跑（正常每天一次）' if age is not None
                      else '官方頁面監看：讀不到上次檢查的時間'))
    detail = (f"官方網址 {s.get('pages', 0)} 個（比對內容 {s.get('watch', 0)}、只看連結 {s.get('link', 0)}）；"
              f"讀不到 {s.get('unreadable', 0)}")
    if s.get('refused'):
        detail += f"（其中 {s['refused']} 個是網站不讓自動程式讀，照規矩不繞過）"
    detail += f"、不見了 {s.get('gone', 0)}"
    if s.get('last_change'):
        detail += f"；最近一次內容有變 {str(s['last_change'])[:10]}"
    return probs, [], detail


# ---------- fetching ----------

def fetch(url, want_json=True, tries=2):
    """(status, data, error) for a public address: data is the parsed JSON (want_json) or the page text.
    data is None when it could not be read. Never raises."""
    last = ''
    for i in range(tries):
        try:
            sep = '&' if '?' in url else '?'
            req = urllib.request.Request(f'{url}{sep}hc={int(time.time() // 600)}',   # past any cache
                                         headers={'User-Agent': UA, 'Accept': 'application/json, text/html'})
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read()
                if want_json:
                    return r.status, json.loads(body.decode('utf-8')), ''
                return r.status, body[:30000].decode('utf-8', 'replace'), ''
        except urllib.error.HTTPError as e:
            last = f'HTTP {e.code}'
        except Exception as e:                          # network problem, or not JSON
            last = type(e).__name__ + (f': {e}' if str(e) else '')
        if i + 1 < tries:
            time.sleep(10)
    return 0, None, last[:120]


def gh(method, path, body=None):
    """GitHub REST call for this repository (GH_TOKEN, GITHUB_REPOSITORY in Actions). None when not in Actions."""
    token, repo = os.environ.get('GH_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if not token or not repo:
        return None
    req = urllib.request.Request(f'https://api.github.com/repos/{repo}{path}',
                                 data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'au-sites-health-check'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b'null')


def read_local(path):
    """A JSON file of this repository, None when missing or broken."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def last_run_hours(workflow, now):
    """Hours since the last finished run of a workflow in this repository, None if unknown. Never raises."""
    try:
        runs = (gh('GET', f'/actions/workflows/{workflow}/runs?status=completed&per_page=1') or {}).get('workflow_runs') or []
        return hours_old(runs[0].get('updated_at'), now) if runs else None
    except Exception as e:
        print(f'::warning::GitHub 執行紀錄讀不到（{e}），這次不看更新有沒有在跑')
        return None


def run_checks(now, fetcher=fetch, runs=last_run_hours, local=read_local):
    """All checks. Returns (problems [(key, text)], infos [text], sites [{name, ok, detail}])."""
    problems, infos, sites = [], [], []

    def site(name, urls, fn, *extra):
        got = []
        for url in urls:
            st, data, err = fetcher(url)
            if data is None:
                problems.append((f'fetch:{name}', f'{name}：資料檔打不開（{err or st}）{url}'))
                sites.append({'name': name, 'ok': False, 'detail': f'資料檔打不開（{err or st}）'})
                return
            got.append(data)
        try:
            p, i, detail = fn(*got, *extra, now)
        except Exception as e:
            p, i, detail = [(f'check:{name}', f'{name}：資料格式看不懂（{type(e).__name__}）')], [], '資料格式看不懂'
        problems.extend(p)
        infos.extend(i)
        sites.append({'name': name, 'ok': not p, 'detail': detail})

    _, flag, _ = fetcher(f'{SUPER}/maintenance.json')
    site('超市特價', [f'{SUPER}/data/stats.json'], check_super,
         flag if isinstance(flag, dict) else {}, runs('auto_update.yml', now))
    site('Chemist Warehouse', [f'{PHARMACY}/data/products.json'], check_pharmacy)
    site('生日優惠', [f'{BIRTHDAY}/deals.json'], check_birthday)
    site('找優惠地圖', [f'{DEALS}/items.json'], check_deals)
    site('全澳打工職缺', [f'{JOBS}/api/jobs', f'{JOBS}/threads.json'], check_jobs)
    site('預付卡比較', [f'{HUB}/sim/data.json'], check_sim)
    try:
        p, i, detail = check_official(local(OFFICIAL), now)
    except Exception as e:
        p, i, detail = [('check:官方頁面監看', f'官方頁面監看：結果檔看不懂（{type(e).__name__}）')], [], '結果檔看不懂'
    problems.extend(p)
    infos.extend(i)
    sites.append({'name': '官方頁面監看', 'ok': not p, 'detail': detail})

    for name, url in PAGES:
        st, text, err = fetcher(url, want_json=False)
        ok = st == 200 and isinstance(text, str) and '<title' in text.lower()
        if not ok:
            problems.append((f'page:{name}', f'{name}打不開（{err or st}）{url}'))
        sites.append({'name': name, 'ok': ok, 'detail': '正常' if ok else f'打不開（{err or st}）'})
    return problems, infos, sites


# ---------- remembering, deciding whom to tell ----------

def confirmed(problems, previous_pending):
    """Only problems seen in this check AND the one before are told (one network hiccup is not)."""
    before = set(previous_pending or [])
    return [(k, t) for k, t in problems if k in before]


def state_of(health):
    """What matters for saving: the problems and their kinds, not counts or times."""
    keep = {k: health.get(k) for k in ('problems', 'pending', 'info')}
    keep['sites'] = [(s.get('name'), s.get('ok')) for s in health.get('sites') or []]
    return hashlib.sha256(json.dumps(keep, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def should_save(new, old, now):
    """Save when the state changed, or once a day so the file shows the check is alive."""
    if not old or state_of(new) != state_of(old):
        return True
    age = hours_old(old.get('saved_at'), now)
    return age is None or age >= HEARTBEAT_HOURS


def issue_keys(body):
    m = re.search(r'<!--\s*health-keys:\s*([^>]*?)\s*-->', body or '')
    return [k for k in (m.group(1).split(',') if m else []) if k]


def issue_text(conf, infos, now):
    run = ''
    if os.environ.get('GITHUB_RUN_ID'):
        run = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY')}"
               f"/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    lines = [f'檢查時間：{now.astimezone(BNE):%Y-%m-%d %H:%M}（布里斯本）', '', '**需要處理**']
    lines += [f'- {t}' for _, t in conf]
    if infos:
        lines += ['', '**知道就好（網站上已有說明，不用處理）**'] + [f'- {t}' for t in infos]
    lines += ['', '這則是自動檢查開的（scripts/site_health.py，每 3 小時一次；同一個問題連續兩次檢查都看到才通知）。'
              '需要處理的問題都沒有了就會自動關閉。' + (f'[這次檢查的紀錄]({run})' if run else ''),
              f"<!-- health-keys: {','.join(sorted(k for k, _ in conf))} -->"]
    return '\n'.join(lines)


def notify(conf, infos, now, api=gh):
    """Open / update / close the one alert issue. Returns what was done. Never raises."""
    try:
        issues = api('GET', '/issues?state=open&per_page=100') or []
    except Exception as e:
        print(f'::warning::GitHub Issue 讀不到（{e}），這次不通知')
        return 'issue api failed'
    mine = [i for i in issues if i.get('title') == ISSUE_TITLE and not i.get('pull_request')]
    try:
        if conf and not mine:
            api('POST', '/issues', {'title': ISSUE_TITLE, 'body': issue_text(conf, infos, now)})
            return 'opened'
        if conf:
            num = mine[0]['number']
            had = set(issue_keys(mine[0].get('body')))
            new = [(k, t) for k, t in conf if k not in had]
            api('PATCH', f'/issues/{num}', {'body': issue_text(conf, infos, now)})   # editing does not email
            if new:
                api('POST', f'/issues/{num}/comments', {'body': '新的問題：\n' + '\n'.join(f'- {t}' for _, t in new)})
                return 'commented'
            return 'updated quietly'
        if mine:
            num = mine[0]['number']
            body = f'{now.astimezone(BNE):%Y-%m-%d %H:%M}（布里斯本）檢查：需要處理的問題都沒有了，自動關閉。'
            if infos:       # say what still goes on, so "closed" is not read as "everything is back"
                body += '\n\n仍在持續、但網站上已有說明的狀況（不用處理）：\n' + '\n'.join(f'- {t}' for t in infos)
            api('POST', f'/issues/{num}/comments', {'body': body})
            api('PATCH', f'/issues/{num}', {'state': 'closed', 'state_reason': 'completed'})
            return 'closed'
    except Exception as e:
        print(f'::warning::GitHub Issue 沒更新到（{e}）')
        return 'issue api failed'
    return 'nothing to tell'


def main():
    now = now_utc()
    try:
        with open(OUT, encoding='utf-8') as f:
            before = json.load(f)
    except (OSError, ValueError):
        before = {}
    problems, infos, sites = run_checks(now)
    conf = confirmed(problems, before.get('pending'))
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    health = {
        '_說明': '全站資料健康檢查（scripts/site_health.py，每 3 小時）。problems＝連續兩次檢查都看到、已通知的問題；'
                 'pending＝這次看到的問題代號（下次還在才通知）；info＝已知、網站上已有說明的狀況。'
                 '狀態有變才存檔，沒變每天存一次。',
        'checked_at': stamp,
        'saved_at': stamp,
        'problems': [t for _, t in conf],
        'pending': sorted(k for k, _ in problems),
        'info': infos,
        'sites': sites,
    }
    if should_save(health, before, now):
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(health, f, ensure_ascii=False, indent=1)
            f.write('\n')
    done = notify(conf, infos, now)

    summary = [f'## 全站資料健康檢查 {now.astimezone(BNE):%Y-%m-%d %H:%M}（布里斯本）', '',
               '| 網站 | 狀態 | 說明 |', '|---|---|---|']
    summary += [f"| {s['name']} | {'正常' if s['ok'] else '⚠️ 有問題'} | {s['detail']} |" for s in sites]
    if problems:
        summary += ['', '**這次看到的問題**（連續兩次檢查都看到才通知）'] + [f'- {t}' for _, t in problems]
    if infos:
        summary += ['', '**知道就好**'] + [f'- {t}' for t in infos]
    summary += ['', f'通知：{done}']
    text = '\n'.join(summary)
    print(text)
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if path:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(text + '\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:                  # never fail the job: a failed job emails too (a false alarm)
        print(f'::warning::健康檢查本身出錯：{type(e).__name__}: {e}')
    sys.exit(0)

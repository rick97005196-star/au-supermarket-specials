"""
官方頁面變動監看（2026-12-16，全站資料蒐集升級計畫第 8 項）。

每天一次（Cloudflare 定時器準時啟動 .github/workflows/official_watch.yml）：
  1. 打開平台上引用官方資料的頁面（打工度假指南各頁、商店對照、免責聲明、平台首頁、交通法規），
     連同它們載入的程式檔，找出裡面所有官方網址（.gov.au、.gov.tw、.go.jp、.go.kr）。
     指南以後新增或拿掉的連結會自動跟著更新，不用另外維護清單。
  2. 逐一打開這些官方頁面：
       * 內容頁：取出正文（去掉選單、頁尾、「最後更新日期」、瀏覽人次這類每次都會變的字），
         存在 data/official/<名稱>.txt，跟上次比；有變就通知，並附上新增／刪除的句子。
       * 登入頁、PDF、首頁、查詢工具、新聞稿：只看連結還在不在。
  3. 有下面的事就在 GitHub Issue「官方頁面變動提醒」留言一次（GitHub 會寄信）：
       * 內容有變（交給 Claude 逐條核對指南）；
       * 頁面不見了（404，連續兩天）或網址換了（連續兩天轉到同一個新網址）→ 指南的連結要換；
       * 連續三天讀不到（例如官網擋自動程式）→ 只能人工看；
       * data/official_dates.json 的固定日期提醒（新財年 7/1、二簽新制 2027-03-01 …）。
規矩：誠實的 User-Agent、遵守各網站 robots.txt、一次只開一頁且同一網站至少間隔 2 秒；
被拒絕的頁面只列為「讀不到」，絕不換方法繞過（不用代理、不偽裝瀏覽器）。
"""
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import sys
import time
import urllib.robotparser
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_health import BNE, gh, now_utc, parse_time  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'data', 'official_watch.json')
DATES = os.path.join(ROOT, 'data', 'official_dates.json')
TEXT_DIR = os.path.join(ROOT, 'data', 'official')
ISSUE_TITLE = '官方頁面變動提醒'
BOT = 'au-guides-official-watch'
UA = f'Mozilla/5.0 (compatible; {BOT}/1.0; +https://au-working-holiday.pages.dev/policy/)'

HUB = 'https://au-working-holiday.pages.dev'
ROAD = 'https://au-road-guide.pages.dev'
# Pages of our own sites that cite official sources. Their scripts on the same site are read too
# (the guide keeps its official addresses in policy/content/data.js; the road guide is one bundled script).
SOURCES = [
    ('打工度假指南', f'{HUB}/policy/'),
    ('打工度假指南', f'{HUB}/policy/start.html'),
    ('打工度假指南', f'{HUB}/policy/tax.html'),
    ('打工度假指南', f'{HUB}/policy/work.html'),
    ('打工度假指南', f'{HUB}/policy/leaving.html'),
    ('打工度假指南', f'{HUB}/policy/packing.html'),
    ('打工度假指南', f'{HUB}/policy/faq.html'),
    ('商店對照', f'{HUB}/stores/'),
    ('免責聲明', f'{HUB}/disclaimer/'),
    ('平台首頁', f'{HUB}/'),
    ('交通法規', f'{ROAD}/'),
]
OFFICIAL_HOST = re.compile(r'(^|\.)(gov\.au|gov\.tw|go\.jp|go\.kr)$')
URL_RE = re.compile(r'https?://[^\s"\'<>\\`]+')
KEYED_RE = re.compile(r'([A-Za-z_][\w]*)\s*:\s*[\'"](https?://[^\'"\s]+)[\'"]')   # data.js:  whmRates: 'https://…'
SCRIPT_RE = re.compile(r'<script[^>]+src=["\']([^"\']+)["\']', re.I)
GENERIC_KEYS = {'href', 'url', 'link', 'src', 'site', 'web', 'website', 'official', 'source', 'u', 'to', 'path'}

TIMEOUT = 30
SAME_HOST_GAP = 2.0          # seconds between two requests to the same website
TIME_BUDGET = 15 * 60        # stop opening pages after 15 minutes; the rest wait for tomorrow
MAX_HTML = 3_000_000
MAX_TEXT = 120_000
THIN_TEXT = 150              # a content page with less text than this was not really read (script-only page, block page)
GONE_DAYS = 2                # 404 two days in a row = gone
MOVED_DAYS = 2               # sent to the same new address two days in a row = moved
UNREADABLE_DAYS = 3          # unreadable three days in a row = tell once
MISSING_RUNS = 2             # no longer cited by any page two runs in a row = stop watching
BIG_CHANGE = 0.6             # more than 60 % of lines changed = probably the website's new design
SHOW_LINES = 4

LOGIN_HOSTS = {'online.immi.gov.au', 'my.gov.au', 'applicant.tr.super.ato.gov.au'}
LINK_ONLY_PATH = re.compile(r'(\.pdf$|/dl-|download|/login|checkrego|rego-check|rego-status|registration-enquiry'
                            r'|check-registration|check-a-vehicle|/transaction/|/search\b|public-register)', re.I)

DROP_TAGS = ['script', 'style', 'noscript', 'template', 'svg', 'iframe', 'nav', 'header', 'footer', 'aside',
             'form', 'button', 'select', 'input', 'textarea', 'dialog']
NOISE = re.compile(r'(^|[-_])(breadcrumbs?|skip(-?link)?|cookies?|feedback|helpful|survey|share|sharing|social|print'
                   r'|toolbar|sidebar|related|menu|back-?to-?top|rating|alert-?banner|site-?alert|global-?alert)([-_]|$)', re.I)
VOLATILE = [
    re.compile(r'\blast (updated|modified|reviewed|changed)\b', re.I),
    re.compile(r'^(page |content )?(updated|modified|reviewed|published)( on)?\s*[:：]?\s*\d', re.I),
    re.compile(r'^QC\s?\d+$'),
    re.compile(r'^(print|share|share this page|copy link|back to top|top|print this page|email|facebook|x|linkedin'
               r'|twitter|yes|no|on this page|in this section|contents|was this page helpful\??)$', re.I),
    re.compile(r'(更新日期|最後更新|最近更新|發布日期|發佈日期|上版日期|更新時間|最終更新|更新日|수정일|최종 ?수정|등록일)'),
    re.compile(r'(瀏覽人次|點閱(次數|率|數)|瀏覽次數|訪客人數|조회수|조회 ?수|閲覧数|アクセス数)'),
]
NOT_FOUND = re.compile(r'(page not found|404|not found|cannot be found|could not be found|找不到|頁面不存在|ページが見つかりません|페이지를 찾을 수 없)', re.I)
BLOCKED = re.compile(r'(access denied|request unsuccessful|incapsula|just a moment|enable javascript and cookies|'
                     r'are you a robot|captcha|attention required|request blocked|you have been blocked)', re.I)


# ---------- addresses ----------

def is_official(url):
    host = (urlsplit(url).hostname or '').lower()
    return bool(OFFICIAL_HOST.search(host))


def clean_url(url):
    url = url.strip().rstrip('.,;:')
    while url.endswith(')') and url.count('(') < url.count(')'):
        url = url[:-1]
    return url.split('#')[0]


def mode_of(url):
    """'watch' = compare the page's content every day; 'link' = only check that the address still works."""
    p = urlsplit(url)
    host, path = (p.hostname or '').lower(), p.path or '/'
    if host in LOGIN_HOSTS or host.startswith('minister.') or LINK_ONLY_PATH.search(path + ('?' + p.query if p.query else '')):
        return 'link'
    parts = [x for x in path.split('/') if x]
    # a home page or a section's front page (news there changes daily) is a link; some sites (Services Australia)
    # keep real content pages one level deep, with long names: those are watched
    if not parts or (len(parts) == 1 and len(re.split(r'[-_]', parts[0])) < 6):
        return 'link'
    return 'watch'


def slug(url):
    p = urlsplit(url)
    base = re.sub(r'[^A-Za-z0-9]+', '-', f'{p.hostname}{p.path}').strip('-').lower()[:80]
    return f"{base}-{hashlib.sha1(url.encode()).hexdigest()[:6]}"


def same_place(a, b):
    """True when two addresses are the same page (http/https, www., letter case, a final /, and a query the site
    adds by itself do not count)."""
    def norm(u, query):
        p = urlsplit(u)
        return ((p.hostname or '').lower().removeprefix('www.'), (p.path or '/').rstrip('/').lower() or '/',
                p.query if query else '')
    keep_query = bool(urlsplit(a).query)
    return norm(a, keep_query) == norm(b, keep_query)


def extract(text):
    """[(url, key or None)] official addresses in a page or script (key = its name in the guide's data.js)."""
    found = {}
    for key, url in KEYED_RE.findall(text):
        url = clean_url(url)
        if is_official(url):
            found.setdefault(url, None if key.lower() in GENERIC_KEYS else key)
    for raw in URL_RE.findall(text):
        url = clean_url(raw)
        if '${' in url or '{' in url or not is_official(url):
            continue
        found.setdefault(url, None)
    return list(found.items())


def script_urls(html, page_url):
    host = urlsplit(page_url).hostname
    out = []
    for src in SCRIPT_RE.findall(html):
        u = urljoin(page_url, src)
        if urlsplit(u).hostname == host and u not in out:
            out.append(u)
    return out


# ---------- reading pages ----------

class Resp:
    def __init__(self, status, url, text='', ctype='', error=''):
        self.status, self.url, self.text, self.ctype, self.error = status, url, text, ctype, error


class Web:
    """One request at a time, honest User-Agent, robots.txt respected, 2 seconds between requests to one site."""

    def __init__(self, session=None, sleep=time.sleep, clock=time.monotonic):
        self.s = session or requests.Session()
        self.sleep, self.clock = sleep, clock
        self.last = {}
        self.robots = {}

    def _wait(self, host):
        gap = SAME_HOST_GAP - (self.clock() - self.last.get(host, -1e9))
        if gap > 0:
            self.sleep(gap)
        self.last[host] = self.clock()

    def get(self, url, body=True, tries=2):
        host = urlsplit(url).hostname or ''
        r = Resp(0, url, error='not tried')
        for i in range(tries):
            self._wait(host)
            try:
                resp = self.s.get(url, timeout=TIMEOUT, allow_redirects=True, stream=not body,
                                  headers={'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                                           'Accept-Language': 'en-AU,en;q=0.9,zh-TW;q=0.8'})
                ctype = resp.headers.get('content-type', '')
                text = ''
                if body:
                    if 'charset' not in ctype.lower():
                        resp.encoding = resp.apparent_encoding or 'utf-8'
                    text = resp.text[:MAX_HTML]
                resp.close()
                r = Resp(resp.status_code, resp.url, text, ctype)
                if resp.status_code < 500:
                    return r
            except requests.RequestException as e:
                r = Resp(0, url, error=type(e).__name__)
            if i + 1 < tries:
                self.sleep(5)
        return r

    def allowed(self, url):
        """robots.txt: True = may read, False = asked not to, None = robots.txt could not be read this time."""
        p = urlsplit(url)
        origin = f'{p.scheme}://{p.netloc}'
        if origin not in self.robots:
            r = self.get(origin + '/robots.txt', tries=1)
            if r.status == 200 and 'html' not in r.ctype.lower():
                rp = urllib.robotparser.RobotFileParser()
                rp.parse(r.text.splitlines())
                self.robots[origin] = rp
            elif 400 <= r.status < 500 or (r.status == 200 and 'html' in r.ctype.lower()):
                self.robots[origin] = True       # no robots.txt (RFC 9309: 4xx = no rules)
            else:
                self.robots[origin] = None       # server error / no answer: do not read this site today
        rp = self.robots[origin]
        if rp is True or rp is None:
            return rp
        return rp.can_fetch(BOT, url)


def page_title(html):
    m = re.search(r'<title[^>]*>(.*?)</title>', html or '', re.I | re.S)
    t = re.sub(r'\s+', ' ', BeautifulSoup(m.group(1), 'html.parser').get_text()).strip() if m else ''
    return t[:150]


def main_text(html):
    """The page's own words, one line per block, without menus, footers, dates of last update or visit counters."""
    soup = BeautifulSoup(html, 'html.parser')
    root = (soup.find('main') or soup.find(attrs={'role': 'main'})
            or soup.find(id=re.compile(r'^(main-?content|maincontent|main|content)$', re.I))
            or soup.find('article') or soup.body or soup)
    for t in root.find_all(DROP_TAGS):
        if not t.decomposed:
            t.decompose()
    noisy = []
    for t in root.find_all(True):
        if t.name in ('main', 'article', 'body'):
            continue
        marks = ' '.join(t.get('class') or []) + ' ' + str(t.get('id') or '')
        if any(NOISE.search(m) for m in marks.split()):
            noisy.append(t)
    for t in noisy:
        if not t.decomposed:
            t.decompose()
    lines = []
    for ln in root.get_text('\n').split('\n'):
        ln = re.sub(r'\s+', ' ', ln).strip()
        if len(ln) < 2 or any(v.search(ln) for v in VOLATILE if len(ln) < 120 or v.pattern.startswith('(瀏覽')):
            continue
        if not lines or lines[-1] != ln:
            lines.append(ln)
    return '\n'.join(lines)[:MAX_TEXT]


def look(web, url, mode):
    """Open one official page. Returns dict(kind, http, final, title, text, why)."""
    ok = web.allowed(url)
    if ok is False:
        return {'kind': 'unreadable', 'http': 0, 'final': url, 'why': 'robots.txt 不允許自動程式讀這頁', 'refused': True}
    if ok is None:
        return {'kind': 'unreadable', 'http': 0, 'final': url, 'why': '這個網站今天沒有回應'}
    r = web.get(url, body=(mode == 'watch'))
    res = {'http': r.status, 'final': r.url or url, 'net': r.status == 0}
    if r.status in (404, 410):
        return {**res, 'kind': 'gone', 'why': f'HTTP {r.status}'}
    if r.status != 200:
        return {**res, 'kind': 'unreadable', 'why': f'HTTP {r.status}' if r.status else (r.error or '沒有回應'),
                'refused': r.status in (401, 403)}
    if mode == 'link':
        return {**res, 'kind': 'ok'}
    if 'html' not in r.ctype.lower() and r.ctype:
        return {**res, 'kind': 'ok', 'title': '', 'text': ''}
    title = page_title(r.text)
    text = main_text(r.text)
    if NOT_FOUND.search(title) and len(text) < 3000:
        return {**res, 'kind': 'gone', 'title': title, 'why': '網站顯示「找不到這頁」'}
    if len(text) < THIN_TEXT:
        if BLOCKED.search(r.text[:20000]):
            return {**res, 'kind': 'unreadable', 'title': title, 'why': '網站顯示驗證頁或拒絕頁', 'refused': True}
        # the address answers, but the words only appear after the browser runs the page's programs:
        # we can still tell the page is there (like a link), just not compare its words
        return {**res, 'kind': 'ok', 'title': title, 'text': '', 'thin': True}
    return {**res, 'kind': 'ok', 'title': title, 'text': text}


# ---------- which pages to watch ----------

def collect_sources(web):
    """{url: {'sites': set, 'key': str|None}}, {site: True if every page of it was read}."""
    found, read_ok, seen_scripts = {}, {}, set()
    for site, page in SOURCES:
        r = web.get(page)
        good = r.status == 200 and '<' in r.text
        read_ok[site] = read_ok.get(site, True) and good
        if not good:
            print(f'::warning::{site} {page} 打不開（{r.status or r.error}），這次沿用上次的官方網址清單')
            continue
        texts = [r.text]
        for s in script_urls(r.text, page):
            if s in seen_scripts:
                continue
            seen_scripts.add(s)
            sr = web.get(s)
            if sr.status == 200:
                texts.append(sr.text)
            else:
                read_ok[site] = False
        for text in texts:
            for url, key in extract(text):
                d = found.setdefault(url, {'sites': set(), 'key': None})
                d['sites'].add(site)
                d['key'] = d['key'] or key
    return found, read_ok


def merge_list(state_pages, found, read_ok, now_s):
    """Add newly cited addresses, forget ones no longer cited (after MISSING_RUNS runs). Returns (added, removed)."""
    added, removed = [], []
    for url, d in found.items():
        p = state_pages.get(url)
        if p is None:
            state_pages[url] = p = {'mode': mode_of(url), 'first_seen': now_s, 'file': None}
            added.append(url)
        p['sites'] = sorted(d['sites'])
        if d['key']:
            p['key'] = d['key']
        p['missing'] = 0
    for url in list(state_pages):
        if url in found:
            continue
        p = state_pages[url]
        if not all(read_ok.get(s, True) for s in p.get('sites') or []):
            continue                      # a page citing it could not be read: keep it
        p['missing'] = p.get('missing', 0) + 1
        if p['missing'] >= MISSING_RUNS:
            removed.append(url)
            del state_pages[url]
    return added, removed


# ---------- comparing, remembering ----------

def diff_lines(old, new):
    o, n = (old or '').splitlines(), (new or '').splitlines()
    plus, minus = [], []
    for ln in difflib.unified_diff(o, n, lineterm='', n=0):
        if ln.startswith(('+++', '---', '@@')):
            continue
        (plus if ln.startswith('+') else minus).append(ln[1:])
    ratio = (len(plus) + len(minus)) / max(1, len(o) + len(n))
    return plus, minus, ratio


def read_text(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return None


def check_pages(web, state_pages, now_s, deadline, text_dir=TEXT_DIR, clock=time.monotonic):
    """Open every page once. Returns events: {'changed': [...], 'gone': [...], 'moved': [...], 'unreadable': [...],
    'recovered': [...]} and counts."""
    ev = {'changed': [], 'gone': [], 'moved': [], 'unreadable': [], 'recovered': [], 'skipped': 0}
    host_fail = {}
    os.makedirs(text_dir, exist_ok=True)
    for url in sorted(state_pages, key=lambda u: (state_pages[u].get('mode') != 'watch', u)):
        p = state_pages[url]
        host = urlsplit(url).hostname
        if clock() > deadline or host_fail.get(host, 0) >= 3:
            ev['skipped'] += 1
            continue
        res = look(web, url, p['mode'])
        told = set(p.get('told') or [])
        p['http'], p['checked_at'] = res.get('http'), now_s
        if res.get('title'):
            p['title'] = res['title']
        kind = res['kind']
        if kind == 'unreadable':
            if res.get('net'):
                host_fail[host] = host_fail.get(host, 0) + 1
            p['status'], p['why'] = 'unreadable', res['why']
            if res.get('refused'):
                p['refused'] = True
            else:
                p.pop('refused', None)
            p['fail_days'] = p.get('fail_days', 0) + 1
            p['gone_days'] = 0
            # Tell only about pages that could be read before. A site that never let the robot in (ATO, Home Affairs,
            # ABF … answer 403 to GitHub's computers) is counted in the summary instead: it cannot be fixed here
            # (no getting around a site's block), so an email about it would only be noise.
            if p.get('ok_at') and p['fail_days'] >= UNREADABLE_DAYS and 'unreadable' not in told:
                ev['unreadable'].append(url)
                told.add('unreadable')
            p['told'] = sorted(told)
            continue
        if 'unreadable' in told:
            ev['recovered'].append(url)
            told.discard('unreadable')
        p['fail_days'] = 0
        if kind == 'gone':
            p['status'], p['why'] = 'gone', res['why']
            p['gone_days'] = p.get('gone_days', 0) + 1
            if p['gone_days'] >= GONE_DAYS and 'gone' not in told:
                ev['gone'].append(url)
                told.add('gone')
            p['told'] = sorted(told)
            continue
        p['gone_days'] = 0
        told.discard('gone')
        p['status'], p['why'] = 'ok', ''
        p['ok_at'] = now_s
        p.pop('refused', None)
        if res.get('thin'):
            p['thin'] = True
        else:
            p.pop('thin', None)
        final = res.get('final') or url
        if not same_place(url, final):
            p['moved_days'] = p.get('moved_days', 0) + 1 if p.get('moved_to') == final else 1
            p['moved_to'] = final
            if p['moved_days'] >= MOVED_DAYS and f'moved:{final}' not in told:
                ev['moved'].append(url)
                told = {t for t in told if not t.startswith('moved:')} | {f'moved:{final}'}
        else:
            p.pop('moved_to', None)
            p['moved_days'] = 0
            told = {t for t in told if not t.startswith('moved:')}
        p['told'] = sorted(told)
        if p['mode'] != 'watch' or not res.get('text'):
            continue
        name = slug(url) + '.txt'
        path = os.path.join(text_dir, name)
        old = read_text(path) if p.get('file') else None
        new = res['text']
        digest = hashlib.sha256(new.encode()).hexdigest()[:16]
        if old is not None and p.get('hash') and p['hash'] != digest:
            plus, minus, ratio = diff_lines(old, new)
            if plus or minus:
                ev['changed'].append({'url': url, 'plus': plus, 'minus': minus, 'ratio': ratio, 'file': name})
                p['changed_at'] = now_s
        if p.get('hash') != digest or not os.path.exists(path):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new + '\n')
        p['hash'], p['file'] = digest, name
    return ev


def due_reminders(dates, reminded, now):
    """Dated reminders due today (or in the last 7 days and not yet sent). Returns [(tag, item)]."""
    today = now.astimezone(BNE).date()
    out = []
    for item in dates.get('reminders') or []:
        if item.get('date'):
            day, tag = dt.date.fromisoformat(item['date']), item['date']
        elif item.get('every'):
            mm, dd = (int(x) for x in item['every'].split('-'))
            day, tag = dt.date(today.year, mm, dd), f"{item['every']}@{today.year}"
        else:
            continue
        if day <= today <= day + dt.timedelta(days=7) and tag not in reminded:
            out.append((tag, item))
    return out


# ---------- telling ----------

def label(url, p):
    name = (p.get('title') or url).replace('[', '(').replace(']', ')')
    where = '、'.join(p.get('sites') or [])
    key = f"（{where}{'・' + p['key'] if p.get('key') else ''}）" if where or p.get('key') else ''
    return f'[{name}]({url}){key}'


def short(s, n=140):
    s = s.strip()
    return s if len(s) <= n else s[:n - 1] + '…'


def focus(line, other, n=160):
    """The part of a long line where it differs from `other`: in a long paragraph where one number changed,
    that number is what is shown."""
    if len(line) <= n or not other:
        return short(line, n)
    p = 0
    while p < min(len(line), len(other)) and line[p] == other[p]:
        p += 1
    start = max(0, p - 60)
    end = min(len(line), start + n)
    return ('…' if start else '') + line[start:end].strip() + ('…' if end < len(line) else '')


def comment_text(ev, pages, reminders, now, repo):
    lines = [f'**{now.astimezone(BNE):%Y-%m-%d %H:%M}（布里斯本）檢查**', '']
    if reminders:
        lines.append('**固定日期提醒**')
        for _, item in reminders:
            links = [f'[{k}]({u})' for k in item.get('keys') or [] for u, p in pages.items() if p.get('key') == k][:8]
            lines.append(f"- {item['text']}" + (f"（相關官方頁面：{'、'.join(links)}）" if links else ''))
        lines.append('')
    if ev['changed']:
        lines.append(f"**內容有變（{len(ev['changed'])} 頁）**：請 Claude 逐條對照指南，有影響就更新並改「最後查核」日期")
        for c in ev['changed']:
            p = pages[c['url']]
            big = '（大幅改版，可能只是網站換了版面）' if c['ratio'] > BIG_CHANGE else ''
            hist = f"https://github.com/{repo}/commits/main/data/official/{c['file']}" if repo else ''
            lines.append(f"- {label(c['url'], p)}：新增 {c.get('n_plus', len(c['plus']))} 行、刪除 {c.get('n_minus', len(c['minus']))} 行{big}"
                         + (f'（[完整變動]({hist})）' if hist else ''))
            pairs = min(len(c['plus']), len(c['minus']))          # an edited line shows up once on each side
            lines += [f"  - ＋ {focus(x, c['minus'][k] if k < pairs else '')}" for k, x in enumerate(c['plus'][:SHOW_LINES])]
            lines += [f"  - － {focus(x, c['plus'][k] if k < pairs else '')}" for k, x in enumerate(c['minus'][:SHOW_LINES])]
        lines.append('')
    if ev['gone']:
        lines.append(f"**頁面不見了（連續 {GONE_DAYS} 天）**：指南的連結要換")
        lines += [f"- {label(u, pages[u])}：{pages[u].get('why')}" for u in ev['gone']]
        lines.append('')
    if ev['moved']:
        lines.append(f"**網址換了（連續 {MOVED_DAYS} 天轉到同一個新網址）**：建議指南改用新網址")
        lines += [f"- {label(u, pages[u])} → {pages[u].get('moved_to')}" for u in ev['moved']]
        lines.append('')
    if ev['unreadable']:
        lines.append(f"**連續 {UNREADABLE_DAYS} 天讀不到**（照規矩不繞過，這幾頁只能人工看）")
        lines += [f"- {label(u, pages[u])}：{pages[u].get('why')}" for u in ev['unreadable']]
        lines.append('')
    return '\n'.join(lines).rstrip()


def has_news(ev, reminders):
    return bool(reminders or ev['changed'] or ev['gone'] or ev['moved'] or ev['unreadable'])


ISSUE_INTRO = ('這則是自動監看開的（scripts/official_watch.py，每天一次）：平台指南、交通法規、商店對照引用的官方頁面'
               '有變動、不見了、換網址、一直讀不到，或到了固定的核對日期，都會在這裡留言。\n\n'
               '**怎麼處理**：在 Claude 專案裡說「核對官方頁面變動」，Claude 會逐條對照指南；核對完把這則關掉即可，'
               '之後有新的變動會再開一則。\n\n')


def notify(text, api=gh):
    """Comment on the open issue, or open one. Returns what was done. Never raises."""
    try:
        issues = api('GET', '/issues?state=open&per_page=100') or []
        mine = [i for i in issues if i.get('title') == ISSUE_TITLE and not i.get('pull_request')]
        if mine:
            api('POST', f"/issues/{mine[0]['number']}/comments", {'body': text})
            return 'commented'
        api('POST', '/issues', {'title': ISSUE_TITLE, 'body': ISSUE_INTRO + text})
        return 'opened'
    except Exception as e:
        print(f'::warning::GitHub Issue 沒更新到（{e}）')
        return 'issue api failed'


# ---------- one run ----------

def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def run(now=None, web=None, api=gh, state_path=STATE, dates_path=DATES, text_dir=TEXT_DIR, clock=time.monotonic):
    now = now or now_utc()
    now_s = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    web = web or Web()
    state = load(state_path, {})
    pages = state.get('pages') or {}
    found, read_ok = collect_sources(web)
    added, removed = merge_list(pages, found, read_ok, now_s) if found else ([], [])
    for url in removed:
        print(f'不再被引用，停止監看：{url}')
    ev = check_pages(web, pages, now_s, clock() + TIME_BUDGET, text_dir=text_dir, clock=clock)
    # changes that could not be told last time (GitHub did not answer) are told now
    seen = {c['url'] for c in ev['changed']}
    ev['changed'] = [c for c in state.get('untold') or [] if c.get('url') in pages and c['url'] not in seen] + ev['changed']
    keep = {p.get('file') for p in pages.values() if p.get('file')}
    for name in os.listdir(text_dir):
        if name.endswith('.txt') and name not in keep:
            os.remove(os.path.join(text_dir, name))
    reminded = list(state.get('reminded') or [])
    reminders = due_reminders(load(dates_path, {}), reminded, now)
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    done, untold = 'nothing to tell', []
    if has_news(ev, reminders):
        done = notify(comment_text(ev, pages, reminders, now, repo), api=api)
        if done != 'issue api failed':
            reminded += [tag for tag, _ in reminders]
        else:                                   # not told: try these again tomorrow
            untold = [{**c, 'n_plus': c.get('n_plus', len(c['plus'])), 'n_minus': c.get('n_minus', len(c['minus'])),
                       'plus': c['plus'][:SHOW_LINES], 'minus': c['minus'][:SHOW_LINES]} for c in ev['changed']]
            for kind in ('gone', 'unreadable'):
                for u in ev[kind]:
                    pages[u]['told'] = [t for t in pages[u].get('told') or [] if t != kind]
            for u in ev['moved']:
                pages[u]['told'] = [t for t in pages[u].get('told') or [] if not t.startswith('moved:')]
    watch = [p for p in pages.values() if p.get('mode') == 'watch']
    summary = {
        'pages': len(pages), 'watch': len(watch), 'link': len(pages) - len(watch),
        'ok': sum(1 for p in pages.values() if p.get('status') == 'ok'),
        'unreadable': sum(1 for p in pages.values() if p.get('status') == 'unreadable'),
        'refused': sum(1 for p in pages.values() if p.get('status') == 'unreadable' and p.get('refused')),
        'thin': sum(1 for p in pages.values() if p.get('status') == 'ok' and p.get('thin')),
        'gone': sum(1 for p in pages.values() if p.get('status') == 'gone'),
        'changed_today': len(ev['changed']), 'skipped': ev['skipped'],
        'last_change': max((p.get('changed_at') or '' for p in pages.values()), default='') or None,
        'sources_ok': all(read_ok.values()) if read_ok else False,
    }
    new_state = {
        '_說明': '官方頁面變動監看（scripts/official_watch.py，每天一次）。pages＝指南、交通法規、商店對照引用的官方網址；'
                 'mode watch＝比對內容（正文存在 data/official/），link＝只看連結還在不在。status：ok／unreadable（讀不到）／gone（不見了）。'
                 'refused＝網站不讓自動程式讀（HTTP 403、robots.txt 或驗證頁；照規矩不繞過，只計數不寄信，'
                 '以前讀得到、後來連續 3 天讀不到才通知）；thin＝網址還在但內容要瀏覽器執行程式才看得到，無法比對。',
        'checked_at': now_s,
        'summary': summary,
        'reminded': reminded[-40:],
        'untold': untold,
        'pages': dict(sorted(pages.items())),
    }
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, 'w', encoding='utf-8') as f:
        json.dump(new_state, f, ensure_ascii=False, indent=1)
        f.write('\n')
    return new_state, ev, added, removed, done


def main():
    state, ev, added, removed, done = run()
    s = state['summary']
    out = [f"## 官方頁面變動監看 {parse_time(state['checked_at']).astimezone(BNE):%Y-%m-%d %H:%M}（布里斯本）", '',
           f"監看 {s['pages']} 個官方網址（比對內容 {s['watch']}、只看連結 {s['link']}）：正常 {s['ok']}、"
           f"讀不到 {s['unreadable']}（其中網站不讓自動程式讀 {s['refused']}）、不見了 {s['gone']}；"
           f"只確認網址還在（內容無法比對）{s['thin']}；今天內容有變 {s['changed_today']} 頁；這次沒輪到 {s['skipped']}。",
           f"新加入監看 {len(added)}、不再引用 {len(removed)}；通知：{done}", '']
    bad = [(u, p) for u, p in state['pages'].items() if p.get('status') in ('unreadable', 'gone')]
    if bad:
        out += ['| 讀不到／不見了 | 原因 |', '|---|---|'] + [f"| {u} | {p.get('why')} |" for u, p in bad]
    text = '\n'.join(out)
    print(text)
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if path:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(text + '\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:      # never fail the job (that emails too); the health check notices a watcher that stopped
        print(f'::warning::官方頁面監看本身出錯：{type(e).__name__}: {e}')
    sys.exit(0)

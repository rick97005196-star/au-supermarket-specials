# -*- coding: utf-8 -*-
"""
Safety checks for the automatic update (run by GitHub Actions).

  python scripts/check_data.py pre     -> before saving/deploying the new data
  python scripts/check_data.py post    -> after deploying: is the live site really updated?

pre  writes these outputs for the workflow:
  changed=true|false   the specials really changed (otherwise: no commit, no deploy)
  block=true|false     the new data looks broken -> keep the site as it is
  alert=<text>         something needs the owner's attention (the run is marked failed -> email)
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'static', 'data')
LIVE = 'https://au-supermarket-specials.pages.dev'
STORES = ('Woolworths', 'Coles', 'ALDI', 'Chemist Warehouse')
# Chemist Warehouse (小黃屋) has its own site and its own catalogue dates: a problem there is reported, but never
# holds back the supermarket site. When its catalogue ends before the next one is listed it has 0 products: expected.
NO_BLOCK_STORES = ('Chemist Warehouse',)


def out(key, value):
    path = os.environ.get('GITHUB_OUTPUT')
    line = f"{key}={value}"
    if path:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line.replace('\n', ' ') + '\n')
    print(f"[output] {line}")


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def previous(rel):
    """The version that is currently live (last commit), or None."""
    try:
        raw = subprocess.run(['git', 'show', f'HEAD:{rel}'], cwd=ROOT, capture_output=True, check=True).stdout
        return json.loads(raw.decode('utf-8'))
    except Exception:
        return None


def counts(items):
    c = {}
    for it in items or []:
        if it.get('store') != 'ALDI' and not (it.get('save_amount') or 0) > 0:
            continue
        key = (it.get('store'), it.get('period'))
        c[key] = c.get(key, 0) + 1
    return c


def ranges(items):
    r = {}
    for it in items or []:
        r.setdefault((it.get('store'), it.get('period')), it.get('date_range') or '')
    return r


def fingerprint(items, stats, translations):
    """Content hash that ignores values which change on every run (ids, timestamps) and the visitor-interest
    popularity score and popular badge, so a few more page views alone do not put the site online again."""
    rows = sorted(
        json.dumps({k: v for k, v in it.items() if k not in ('id', 'popularity_score', 'is_popular')}, ensure_ascii=False, sort_keys=True)
        for it in items or []
    )
    st = {k: v for k, v in (stats or {}).items() if k not in ('last_updated', 'data_updated_at')}
    h = hashlib.sha256()
    h.update('\n'.join(rows).encode('utf-8'))
    h.update(json.dumps(st, ensure_ascii=False, sort_keys=True).encode('utf-8'))
    h.update(json.dumps(translations or {}, ensure_ascii=False, sort_keys=True).encode('utf-8'))
    return h.hexdigest()


def _nearest_year(month, day, today):
    """A date written without its year ('01/05', '5 Jan') is the one closest to today: on 31 Dec 2026, '01/05'
    is 5 Jan 2027 - not 5 Jan 2026 (that mistake took every ALDI product off the site on 30 Dec 2026)."""
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = dt.date(y, month, day)
        except ValueError:      # 29 Feb in a year that has none
            continue
        if best is None or abs((d - today).days) < abs((best - today).days):
            best = d
    return best


def range_end(date_range, today=None):
    """Last day of 'Wed 30 Dec 2026 - Tue 5 Jan 2027' or of ALDI's '(12/30 - 01/05)'; None when unreadable.
    A date without a year is taken as the one closest to today (see _nearest_year)."""
    today = today or today_au()
    m = re.findall(r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*(\d{4})?', date_range or '')
    if len(m) >= 2:
        d, mon, yr = m[1]
        try:
            if yr:
                return dt.datetime.strptime(f"{d} {mon} {yr}", "%d %b %Y").date()
            return _nearest_year(dt.datetime.strptime(f"1 {mon} 2000", "%d %b %Y").month, int(d), today)
        except ValueError:
            return None
    m = re.findall(r'(\d{1,2})/(\d{1,2})', date_range or '')  # ALDI "(09/23 - 09/29)"
    if len(m) >= 2:
        try:
            return _nearest_year(int(m[1][0]), int(m[1][1]), today)
        except ValueError:
            return None
    return None


ALERT_STATE = os.path.join(ROOT, 'data', 'alert_state.json')
ALERT_REMIND_HOURS = 72    # a problem that keeps the site from updating is told again after 3 days
ALERT_FORGET_HOURS = 6     # a problem not seen for this long is over: if it comes back it is told again


def alert_key(text):
    """The same problem keeps the same key while only its numbers change ('2584 件' -> '2590 件')."""
    return re.sub(r'\d+(?:[.,:/-]\d+)*', '#', text or '')[:160]


def alerts_to_send(problems, block=False, now=None, path=None):
    """Each problem is told to the owner ONCE while it lasts (the run is marked failed -> one email), instead of
    on every update (30 Dec 2026: one ALDI problem sent 37 emails in a day). Later updates with the same problem
    only write a notice on the run page. Told again: when it went away for 6 hours and came back, or - only when
    the site is being held back - every 3 days. Returns (to send now, already told); saves data/alert_state.json."""
    path = path or ALERT_STATE
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        state = load(path)
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}

    def age(iso):
        try:
            return (now - dt.datetime.fromisoformat(iso)).total_seconds() / 3600
        except (TypeError, ValueError):
            return 1e9

    stamp = now.isoformat(timespec='seconds')
    send, quiet, seen = [], [], set()
    for p in problems:
        k = alert_key(p)
        if k in seen:
            continue
        seen.add(k)
        e = state.get(k)
        if e and age(e.get('seen')) > ALERT_FORGET_HOURS:
            e = None            # it was over; this is a new occurrence
        if e is None or (block and age(e.get('sent')) >= ALERT_REMIND_HOURS):
            e = {'first': (e or {}).get('first') or stamp, 'sent': stamp}
            send.append(p)
        else:
            quiet.append(p)
        e['seen'], e['text'] = stamp, p[:200]
        state[k] = e
    state = {k: e for k, e in state.items() if k in seen or age(e.get('seen')) <= ALERT_FORGET_HOURS}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
    return send, quiet


def today_au():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo('Australia/Sydney')).date()
    except Exception:
        return (dt.datetime.utcnow() + dt.timedelta(hours=10)).date()


GUESS_ALERT = 25        # more guessed products than this in one week -> email the owner
TRANSLATION_ALERT = 30  # more products with translation problems than this -> email the owner


ITEM_BLOCK_SHARE = 0.03   # more than 3% of one store's products break the rules -> scraper broken: hold the update


def item_check():
    """Layer 1: every product must pass scripts/item_rules.py. Products that break a rule are taken off
    the site (the files are rewritten without them). Returns (problems for the owner, block?)."""
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    from item_rules import problems as item_problems
    today = today_au()
    alerts, block, removed = [], False, []
    totals, bad_by_store = {}, {}
    for name in ('specials.json', 'specials-next.json'):
        path = os.path.join(DATA, name)
        if not os.path.exists(path):
            continue
        items = load(path)
        keep = []
        for it in items:
            st = it.get('store')
            totals[st] = totals.get(st, 0) + 1
            why = item_problems(it, today, lambda r: range_end(r, today))
            if why:
                # Everyday Market products from the saved catalogue are expected (the scraper skips them from now
                # on): they are removed but do not count as "the data looks broken"
                if not all('Everyday Market' in w for w in why):
                    bad_by_store[st] = bad_by_store.get(st, 0) + 1
                removed.append({'store': st, 'title': it.get('title'), 'url': it.get('product_url'), 'why': why})
            else:
                keep.append(it)
        if len(keep) != len(items):
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(keep, f, ensure_ascii=False, separators=(',', ':'))
    if removed:
        # 上方統計（stats.json）是下架前算的：重算一次，數字才和清單一致
        sys.path.insert(0, ROOT)
        from region_stats import apply_region_stats
        left = []
        for name in ('specials.json', 'specials-next.json'):
            if os.path.exists(os.path.join(DATA, name)):
                left += load(os.path.join(DATA, name))
        stats_path = os.path.join(DATA, 'stats.json')
        if os.path.exists(stats_path):
            stats = apply_region_stats(load(stats_path), left)
            with open(stats_path, 'w', encoding='utf-8') as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)
    with open(os.path.join(ROOT, 'data', 'item_check.json'), 'w', encoding='utf-8') as f:
        json.dump({'checked': sum(totals.values()), 'removed': removed}, f, ensure_ascii=False, indent=1)
    print(f"::notice::逐筆檢查：{sum(totals.values())} 件中 {len(removed)} 件不符規則，已下架"
          + ('，例如：' + '；'.join(f"{r['store']} {(r['title'] or '')[:30]}→{r['why'][0]}" for r in removed[:6]) if removed else ''))
    for st, n in bad_by_store.items():
        if totals.get(st) and n / totals[st] > ITEM_BLOCK_SHARE and n >= 20 and st in NO_BLOCK_STORES:
            alerts.append(f"{st} 有 {n} 件資料不合理，已自動下架（不影響超市網站上線）")
        elif totals.get(st) and n / totals[st] > ITEM_BLOCK_SHARE and n >= 20:
            block = True
            alerts.append(f"{st} 有 {n} 件（{n * 100 // totals[st]}%）資料不合理，可能是超市網站改版，已停止上線，網站維持原本資料")
        elif n >= 5:
            alerts.append(f"{st} 有 {n} 件資料不合理，已自動下架（詳見 data/item_check.json）")
    return alerts, block


def pre():
    item_alerts, item_block = item_check()
    items = load(os.path.join(DATA, 'specials.json'))
    if os.path.exists(os.path.join(DATA, 'specials-next.json')):   # next week has its own file
        items += load(os.path.join(DATA, 'specials-next.json'))
    stats = load(os.path.join(DATA, 'stats.json'))
    trans = load(os.path.join(DATA, 'translations.json'))
    prev_items = previous('static/data/specials.json')
    if prev_items is not None:
        prev_items += previous('static/data/specials-next.json') or []
    prev_stats = previous('static/data/stats.json')
    prev_trans = previous('static/data/translations.json')

    now_c, prev_c = counts(items), counts(prev_items)
    now_r, prev_r = ranges(items), ranges(prev_items)
    problems, block = list(item_alerts), item_block
    try:
        from zoneinfo import ZoneInfo
        bne = dt.datetime.now(ZoneInfo('Australia/Brisbane'))
    except Exception:
        bne = dt.datetime.utcnow() + dt.timedelta(hours=10)
    # Wednesday before 6am Brisbane (woolies_switching in scrapers/woolies_scraper.py): the Woolworths website
    # lists are still last week's, so a smaller Woolworths set is expected and must not hold back the whole site
    woolies_window = bne.weekday() == 2 and bne.hour < 6

    # Layer 2: never publish data that looks broken
    today = today_au()
    for store in STORES:
        key = (store, 'current')
        n, p = now_c.get(key, 0), prev_c.get(key, 0)
        if store in NO_BLOCK_STORES:
            prev_end = range_end(prev_r.get(key), today)
            if p >= 20 and n == 0 and prev_end and prev_end < today:
                print(f"::notice::{store} 這一檔型錄已結束（{prev_r.get(key)}），下一檔還沒公布，暫時 0 件")
            elif p >= 20 and (n == 0 or (now_r.get(key) == prev_r.get(key) and n < p * 0.5)):
                problems.append(f"{store} 本期從 {p} 件變成 {n} 件（不影響超市網站上線）")
            continue
        if p >= 20 and n == 0:
            block = True
            problems.append(f"{store} 本週特價變成 0 件（原本 {p} 件），已停止上線，網站維持原本資料")
        elif store == 'ALDI' and prev_items and not any(x.get('sf') for x in prev_items if x.get('store') == 'ALDI'):
            pass   # one-time switch to ALDI's own sale dates (older Special Buys no longer listed by ALDI drop out)
        elif p >= 20 and now_r.get(key) == prev_r.get(key) and n < p * 0.5 and not (store == 'Woolworths' and woolies_window):
            block = True
            problems.append(f"{store} 本週特價從 {p} 件驟減到 {n} 件（同一檔期），已停止上線")

    # Layer 3: data that is getting old = the scraper is probably broken
    for store in STORES:
        rng = now_r.get((store, 'current'))
        end = range_end(rng, today)
        if end and (today - end).days >= 2:   # a day of grace for the Wednesday switch-over
            problems.append(f"{store} 本週特價的檔期已過期（{rng}），可能是超市網站改版導致抓不到新資料")
    # Coles website half-price list: after the Wednesday reset it should be refilled by noon.
    # Fewer than 800 Coles specials outside that window = the website list is not coming back
    # (blocked, or the updates are not running) -> email the owner. Never blocks the update.
    refill_window = (bne.weekday() == 2 and bne.hour < 12) or (bne.weekday() == 1 and bne.hour >= 23)
    coles_now = now_c.get(('Coles', 'current'), 0)
    if not refill_window and 0 < coles_now < 800:
        low = f"Coles 本週只有 {coles_now} 件（正常約 1,300 件），Coles 官網半價清單可能被擋或沒有更新"
        # Coles has refused the GitHub servers for days (HTTP 403 since 9 Dec 2026): that alert failed every
        # update (~50 emails a day) although nothing can be done but wait. While the same refusal lasts
        # (>= 6 hours), email once; the first normal answer from Coles resets it.
        try:
            sys.path.insert(0, ROOT)
            from scrapers import site_status
            once = site_status.alert_once('coles', 6)
        except Exception as e:
            print(f"[WARN] Coles refusal check skipped: {e}")
            once = ''
        if once == 'send':
            since = (site_status.load().get('coles') or {}).get('down_since', '')
            problems.append(f"{low}；Coles 官網從 {since}（UTC）起拒絕讀取，只能等它放行，網站已自動顯示說明"
                            f"（這封在同一次拒絕期間只寄一次，Coles 恢復後會自動補上）")
        elif once == 'quiet':
            print(f"::notice::{low}（Coles 官網仍拒絕讀取，已寄過通知，這次不再寄信）")
        else:
            problems.append(low)

    # A supermarket website that has been down for a while (scrapers/site_status.py): the site shows a notice
    # by itself; the owner is told ONCE per outage (not on every update while it lasts). Never blocks.
    try:
        sys.path.insert(0, ROOT)
        from scrapers import site_status
        st = site_status.load()
        w = st.get('woolworths') or {}
        if site_status.outage('woolworths', data=st) and not w.get('alerted'):
            problems.append(f"Woolworths 官網從 {w.get('down_since')}（UTC）起無法使用（{w.get('reason')}），"
                            f"網站只能顯示型錄特價並已自動顯示說明；官網恢復後會自動補上，不需要處理（這封只寄一次）")
            w['alerted'] = True
            with open(site_status.PATH, 'w', encoding='utf-8') as f:
                json.dump(st, f, ensure_ascii=False, indent=1, sort_keys=True)
    except Exception as e:
        print(f"[WARN] website status check skipped: {e}")

    if not any(now_c.get((s, 'current')) for s in STORES):
        block = True
        problems.append("三家超市都沒有本週特價資料")

    # Category health. Products no rule recognises are placed by the AI's answer or the supermarket's
    # own aisle (written by export_static_data.py to data/category_report.json). Only products that
    # had to be GUESSED (no rule, no AI answer, no aisle) can be misplaced: many of them email the owner.
    # Never blocks the update.
    try:
        rep = load(os.path.join(ROOT, 'data', 'category_report.json'))
        if isinstance(rep, dict):
            # both weeks are on the site (this week and the next-week preview)
            n_ai, n_aisle = len(rep.get('ai') or []), len(rep.get('aisle') or [])
            guessed = rep.get('guessed') or []
            msg = f"規則認不出的商品（本週＋下週）：AI 判斷 {n_ai} 件、依超市分區 {n_aisle} 件、只能用猜的 {len(guessed)} 件"
            if guessed:
                msg += '，例如：' + '；'.join(f"{r['title'][:35]}→{r['category']}" for r in guessed[:8])
            print(f"::notice::{msg}")
            if len(guessed) > GUESS_ALERT:
                problems.append(f"{len(guessed)} 件新商品的分類只能用猜的（AI 和超市分區都無法判斷），可能放錯分類；"
                                f"通常是 AI 暫時無法使用，下次更新會自動重試")
    except Exception as e:
        print(f"[WARN] category check skipped: {e}")

    # Translation health: every product on the site should have a clean zh / ja / ko name. A few
    # leftovers are normal (the AI retries each one twice); many at once means translating broke.
    try:
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        from translation_check import problems as tr_problems
        cur_items = [it for it in items if it.get('period') == 'current']
        # A product new on the site this run whose only problem is "not translated yet" is waiting for the
        # translator (it does about 700 a run; a new week brings thousands): not counted. It is counted from the
        # next run on if it is still not translated, and a wrong translation always counts.
        live = {x.get('title') for x in (prev_items or [])}
        waiting = lambda it, why: it.get('title') not in live and prev_items is not None and \
            all(w.endswith('沒有翻譯') for w in why)
        bad_tr, new_wait = [], 0
        for it in cur_items:
            why = tr_problems(it.get('title') or '', it.get('translations'))
            if not why:
                continue
            if waiting(it, why):
                new_wait += 1
            else:
                bad_tr.append(it['title'])
        print(f"::notice::翻譯檢查：本週 {len(cur_items)} 件中 {len(bad_tr)} 件有問題"
              + (f"（另有 {new_wait} 件新商品等待翻譯，下次更新補上）" if new_wait else '')
              + ('，例如：' + '；'.join(t[:35] for t in bad_tr[:5]) if bad_tr else ''))
        if len(bad_tr) > TRANSLATION_ALERT:
            problems.append(f"{len(bad_tr)} 件商品（本週共 {len(cur_items)} 件）的翻譯沒通過檢查，AI 重試 2 次仍不行，需要人工看一下")
    except Exception as e:
        print(f"[WARN] translation check skipped: {e}")

    # Quick searches (熱門搜尋): how many products each one shows this week, with a few examples,
    # so an odd result can be spotted on the run page. Never blocks the update.
    # 小黃屋商品照片：大量消失或打不開時寄信通知（不擋上線）
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from chemist_photo_check import check as photo_check
        problems += photo_check([it for it in items if it.get('period') == 'current'])
    except Exception as e:
        print(f"[WARN] 小黃屋 photo check skipped: {e}")
    try:
        js = ("const r=require(process.argv[1]);const a=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "const o={};for(const k in r.QUICK_SEARCH){const m=a.filter(i=>r.quickSearchMatch(i,k));"
              "o[k]=[m.length,m.slice(0,3).map(i=>i.title.slice(0,30))]}process.stdout.write(JSON.stringify(o))")
        cur = [{'title': it.get('title') or '', 'category': it.get('category') or ''} for it in items
               if it.get('period') == 'current' and (it.get('store') == 'ALDI' or (it.get('save_amount') or 0) > 0)]
        res = subprocess.run(['node', '-e', js, os.path.join(ROOT, 'static', 'category-rules.js')],
                             input=json.dumps(cur), capture_output=True, text=True, timeout=60, check=True)
        summary = json.loads(res.stdout)
        print("::notice::熱門搜尋本週結果：" + '，'.join(f"{k} {v[0]} 件" for k, v in summary.items()))
        for k, (n, ex) in summary.items():
            print(f"  {k}: {n} -> {' / '.join(ex)}")
    except Exception as e:
        print(f"[WARN] quick-search summary skipped: {e}")

    changed = prev_items is None or fingerprint(items, stats, trans) != fingerprint(prev_items, prev_stats, prev_trans)
    print("本週件數:", {f"{s}/{p}": n for (s, p), n in sorted(now_c.items())})
    out('changed', 'true' if changed and not block else 'false')
    out('block', 'true' if block else 'false')
    try:
        send, told = alerts_to_send(problems, block)
    except Exception as e:      # the reminder memory must never hide a problem
        print(f"[WARN] alert memory skipped: {e}")
        send, told = problems, []
    out('alert', ' | '.join(send))
    for p in send:
        print(f"::warning::{p}")
    for p in told:
        print(f"::notice::（同一個問題已通知過，這次不再寄信）{p}")


def post():
    """Layer 4: the live site must now serve exactly what we just deployed."""
    local = load(os.path.join(DATA, 'stats.json'))
    want = (local.get('current', {}).get('total'), local.get('data_updated_at') or local.get('last_updated'))
    got = None
    for attempt in range(8):
        try:
            req = urllib.request.Request(f"{LIVE}/data/stats.json?check={int(time.time())}",
                                         headers={'Cache-Control': 'no-cache', 'User-Agent': 'update-check'})
            with urllib.request.urlopen(req, timeout=20) as r:
                live = json.loads(r.read().decode('utf-8'))
            got = (live.get('current', {}).get('total'), live.get('data_updated_at') or live.get('last_updated'))
            if got == want:
                print(f"網站已更新：本週 {want[0]} 件，更新時間 {want[1]}")
                return 0
        except Exception as e:
            got = str(e)
        time.sleep(15)
    print(f"::error::部署後網站資料不一致：預期 {want}，網站上是 {got}")
    return 1


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'pre'
    sys.exit(post() if mode == 'post' else (pre() or 0))

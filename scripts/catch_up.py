"""
Catch-up mode: should the update run more often than the normal plan right now?

Why: Coles' website lets the GitHub servers read only ~5 pages per update before its bot check, and
its lists are ~24 + ~150 pages a week. On the normal plan (Thu-Sun only twice a day) the new week's
Coles specials took until Sunday or Monday to be complete, so for days the site showed far fewer
products than it could (9 Dec 2026: Coles 932 instead of ~6,000 on the morning of the new week).
Woolworths' website lists are read in one update, but when one fails (website down) they wait for
the next planned time.

This script looks at what the scrapers remember (data/coles_web.json, data/woolies_web.json) and writes
data/catch_up.json:
    {"needed": true, "pace": "fast" | "hourly", "why": [...], "updated": "...Z"}
The Cloudflare update timer (cloudflare/update-timer) reads it and, while "needed", starts an extra
update every 20 minutes ("fast") or every hour ("hourly", e.g. while the Woolworths website is down,
so we do not keep knocking on a closed door) on top of the normal plan. Once every list of the week
has been read completely it writes needed=false and the normal plan applies again.

Run by auto_update.yml after the scrapers; never fails the update.
"""
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA = os.path.join(ROOT, 'data')


def _load(name):
    try:
        with open(os.path.join(DATA, name), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def coles_reasons(mem, week):
    """What is still missing from this week's Coles website lists."""
    from scrapers.coles_web import is_thin, more_pending
    if mem.get('week') != week or not mem.get('items'):
        return ['Coles 半價清單還沒開始讀']
    out = []
    if int(mem.get('pages_done') or 0) or not mem.get('last_full'):
        out.append(f"Coles 半價清單讀到第 {mem.get('cursor')} / {mem.get('pages')} 頁")
    elif is_thin(mem):
        out.append('Coles 半價清單還是上週的，等官網換新')
    elif not mem.get('good_since'):
        out.append('Coles 半價清單還沒有完整讀過')
    elif more_pending(mem):
        more = mem.get('more') or {}
        out.append(f"Coles 其他特價讀到第 {more.get('cursor')} / {more.get('pages') or '?'} 頁")
    return out


def woolies_reasons(mem, week):
    """What is still missing from this week's Woolworths website lists."""
    from scrapers.woolies_scraper import WOOLIES_GROUPS
    if mem.get('week') != week:
        return ['Woolworths 半價清單這週還沒讀完']
    browse = mem.get('browse') or {}
    if browse.get('items') and browse.get('last_full'):
        return []   # temporary browse.woolworths.com.au (QLD indicative state pricing) read completely this week
    if not mem.get('items') or not mem.get('last_full'):
        return ['Woolworths 半價清單這週還沒讀完']
    groups = mem.get('groups') or {}
    missing = [name for slug, gid, name, kind in WOOLIES_GROUPS
               if not (groups.get(slug) or {}).get('last_full')]
    return [f"Woolworths 其他特價還有 {len(missing)} 個清單沒讀完"] if missing else []


COLES_SLOW_AFTER_HOURS = 6     # Coles refusing us for this long: knock once an hour, not every 20 minutes


LONG_AFTER_HOURS = 48          # a website down / refusing us for this long: no extra updates at all for it


def decide(coles_mem, woolies_mem, woolies_down, now=None, coles_refused=False, coles_long=False, woolies_long=False):
    """(needed, pace, why).
    coles_long / woolies_long: that website has been refusing us / down for LONG_AFTER_HOURS or more. Extra
    hourly updates then only knock on a closed door (22 Dec 2026: Coles refused for 13 days, Woolworths down
    for 14, and ~24 extra updates a day changed nothing). When nothing else is waiting, catch-up mode is off:
    the normal plan still looks several times a day, and the first normal answer turns catch-up on again."""
    from scrapers.coles_web import coles_week_start
    from scrapers.woolies_scraper import woolies_week_start, woolies_switching
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    coles = coles_reasons(coles_mem, coles_week_start(now))
    woolies = [] if woolies_switching(now) else woolies_reasons(woolies_mem, woolies_week_start(now))
    if coles and coles_refused:
        coles = [f"{coles[0]}（Coles 官網拒絕讀取超過 {COLES_SLOW_AFTER_HOURS} 小時，每小時試一次）"] + coles[1:]
    if woolies and woolies_down:
        woolies = [f"{woolies[0]}（官網目前無法使用，每小時看一次是否恢復）"] + woolies[1:]
    why = coles + woolies
    waiting = (coles and not (coles_refused and coles_long)) or (woolies and not (woolies_down and woolies_long))
    if why and not waiting:
        return False, '', [w.replace('每小時試一次', '已超過 2 天，改照一般排程每天試幾次')
                            .replace('每小時看一次是否恢復', '已超過 2 天，改照一般排程每天看幾次') for w in why]
    pace = 'fast' if ((coles and not coles_refused) or (woolies and not woolies_down)) else 'hourly'
    return bool(why), pace, why


def main():
    from scrapers import site_status
    down = bool(site_status.outage('woolworths'))
    refused = bool(site_status.failing_since('coles', COLES_SLOW_AFTER_HOURS))
    needed, pace, why = decide(_load('coles_web.json'), _load('woolies_web.json'), down, coles_refused=refused,
                               coles_long=bool(site_status.failing_since('coles', LONG_AFTER_HOURS)),
                               woolies_long=bool(site_status.failing_since('woolworths', LONG_AFTER_HOURS)))
    now = datetime.datetime.now(datetime.timezone.utc)
    out = {'needed': needed, 'pace': pace if needed else '', 'why': why, 'updated': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
    # the same answer as last time: keep its time (no new commit just for the clock), unless it is getting old
    # (the timer ignores a file older than 12 hours)
    old = _load('catch_up.json')
    try:
        age = (now - datetime.datetime.strptime(old.get('updated', ''), '%Y-%m-%dT%H:%M:%SZ')
               .replace(tzinfo=datetime.timezone.utc)).total_seconds()
    except ValueError:
        age = None
    if age is not None and age < 4 * 3600 and all(old.get(k) == out[k] for k in ('needed', 'pace', 'why')):
        out['updated'] = old['updated']
    with open(os.path.join(DATA, 'catch_up.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"::notice::補讀模式：{'開啟（' + ('每 20 分鐘' if pace == 'fast' else '每小時') + '）' if needed else '關閉'}"
          + (f" - {'；'.join(why)}" if why else ''))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f"::warning::catch-up check skipped: {e}")

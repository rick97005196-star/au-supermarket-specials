"""
Is a supermarket's own website answering? Kept between updates in data/site_status.json.

Why: on 8 Dec 2026 Woolworths shut its whole website after a cyber incident (every page answered
"503 Service Unavailable"). Only the printed catalogue could be read, so the site showed ~1,200
Woolworths specials instead of ~7,000 and visitors could not tell why. Now:
  * every update writes down whether the website answered (record());
  * after DOWN_AFTER_HOURS of "server unavailable" answers the website shows a short notice
    (export_static_data.py -> stats.json "notices"), and the owner gets one alert (check_data.py);
  * the first normal answer clears it again.
A 403 / bot check is NOT an outage (the site works, it only refused us): no public notice for that.
A "website closed" notice page answered where data should be (Woolworths from ~15 Dec 2026) IS an outage.
"""
import datetime
import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'site_status.json')
DOWN_AFTER_HOURS = 1.0      # one failed update can be a hiccup; failures for an hour are an outage


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse(s):
    try:
        return datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def load(path=None):
    try:
        with open(path or PATH, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# Outages whose real start is known from the news, used when our own record lost it.
# Woolworths shut its whole website on 8 Dec 2026 (cyber incident, ABC News 8 Dec 2026). From about
# 15 Dec it answered every address with a "200 OK" notice page, which the reader then mistook for a
# working website (that reset our record). Woolworths said on 16 Dec 2026 that online services return
# only in 2027. The hint is used only for that kind of answer and only until it expires.
KNOWN_OUTAGES = {
    'woolworths': {'since': '2026-12-08T07:39:00Z', 'until': '2027-03-01T00:00:00Z', 'when': 'closed'},
}


def known_start(site, blocked_reason, now=None):
    """The known real start of this outage (ISO, UTC), or None."""
    k = KNOWN_OUTAGES.get(site)
    if not k or k['when'] not in (blocked_reason or ''):
        return None
    until = _parse(k['until'])
    if until and (now or _now()) >= until:
        return None
    return k['since']


def record(site, ok, reason='', now=None, path=None, since=None):
    """ok=True: the website answered normally this update. ok=False: it was unavailable (reason).
    since: the real start of this outage when it is known (see KNOWN_OUTAGES); else the first failure."""
    now = now or _now()
    path = path or PATH          # read at call time: tests point PATH at a scratch file
    data = load(path)
    s = data.get(site) or {}
    if ok:
        s = {'ok': True, 'checked': _iso(now)}
    else:
        still = not s.get('ok', True) and s.get('down_since')       # the same outage goes on
        start = s['down_since'] if still else _iso(now)
        if since and _parse(since) and _parse(since) < (_parse(start) or now):
            start = since
        s = {'ok': False, 'checked': _iso(now), 'reason': reason,
             'down_since': start,
             'alerted': bool(still and s.get('alerted'))}          # check_data.py emails once per outage
    data[site] = s
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    return s


def outage(site, now=None, path=None, data=None):
    """The start time (ISO, UTC) when the website has been unavailable for DOWN_AFTER_HOURS or more, else ''."""
    s = (data if data is not None else load(path)).get(site) or {}
    if s.get('ok', True) or 'unavailable' not in (s.get('reason') or ''):
        return ''
    since = _parse(s.get('down_since') or '')
    if not since or ((now or _now()) - since).total_seconds() < DOWN_AFTER_HOURS * 3600:
        return ''
    return s['down_since']


def reason_of(blocked_reason):
    """polite.py's block reason -> 'unavailable' (outage) or 'refused' (the site works but refused us)."""
    r = blocked_reason or ''
    return 'unavailable' if ('503' in r or '502' in r or '504' in r or 'unreachable' in r or 'closed' in r) else 'refused'


def failing_since(site, hours, now=None, path=None, data=None):
    """The start time (ISO, UTC) when the website has refused us or been down for `hours` or more
    without a single normal answer in between, else ''. Used for Coles, whose website has refused the
    GitHub servers for days at a time (9-13 Dec 2026: HTTP 403 / bot check on every first page)."""
    s = (data if data is not None else load(path)).get(site) or {}
    if s.get('ok', True):
        return ''
    since = _parse(s.get('down_since') or '')
    if not since or ((now or _now()) - since).total_seconds() < hours * 3600:
        return ''
    return s['down_since']


def alert_once(site, hours, now=None, path=None, data=None):
    """For a low-count alert caused by a website that keeps refusing us (Coles, 9 Dec 2026 onward):
    returns 'send'  -> the website has refused us for `hours` or more and the owner has not been told yet
                       (the caller emails once; this marks it as told and saves),
            'quiet' -> already told during this same refusal: do not email again on every update,
            ''      -> the website is not refusing us for that long: the caller alerts as usual.
    The flag is cleared by the first normal answer (record(ok=True)), so a new refusal emails again."""
    path = path or PATH
    d = data if data is not None else load(path)
    if not failing_since(site, hours, now=now, data=d):
        return ''
    s = d.get(site) or {}
    if s.get('alerted'):
        return 'quiet'
    s['alerted'] = True
    d[site] = s
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1, sort_keys=True)
    return 'send'


def skip_reading(site, hours=6, fresh_hours=6, now=None, path=None, data=None):
    """For the weekly regular-price readers: the start time (ISO, UTC) when the specials update has found this
    website down or refusing us for `hours` or more AND looked again within the last `fresh_hours`; else ''.
    Then the reader does not knock at all this run: the saved list stays, nothing fails, and the first normal
    answer the specials update gets (it looks at least every few hours) lets the reader go on by itself."""
    d = data if data is not None else load(path)
    since = failing_since(site, hours, now=now, data=d)
    checked = _parse((d.get(site) or {}).get('checked') or '')
    if not since or not checked or ((now or _now()) - checked).total_seconds() > fresh_hours * 3600:
        return ''
    return since

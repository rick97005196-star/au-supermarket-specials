import os
import sys
import time
from typing import Dict, Any

# Ensure project root is in sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import init_db, save_specials, get_stats, clear_stale_next
from scrapers.coles_scraper import scrape_coles_all_weeks
from scrapers.woolies_scraper import scrape_woolies_all_weeks, woolies_switching
from scrapers.aldi_scraper import scrape_aldi_specials

class _Skip(Exception):
    pass


def _aldi_recent(hours=3):
    """ALDI was read successfully within the last few hours, in the same Wednesday-to-Tuesday week
    (ALDI's own deal dates decide this week / next week, so a new week always reads ALDI again)."""
    import datetime as _dt
    try:
        from database import get_db
        with get_db() as conn:
            row = conn.execute("SELECT value FROM metadata WHERE key = 'last_updated_aldi_current'").fetchone()
        if not row:
            return False
        last = _dt.datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')          # written in UTC on the runner
        now = _dt.datetime.now()
        if (now - last).total_seconds() > hours * 3600:
            return False
        bne = lambda d: (d + _dt.timedelta(hours=10)).date()
        wk = lambda day: day - _dt.timedelta(days=(day.weekday() - 2) % 7)
        return wk(bne(last)) == wk(bne(now))
    except Exception:
        return False


LASTING_DESCS = ('Lower Shelf Price',)      # Woolworths' lasting price cuts (besides the everyday low prices)


def _is_lasting(item):
    """A price that does not end with the week: everyday low prices, regular prices, Woolworths' lower shelf prices."""
    from scrapers.regions import EVERYDAY_DESC, REGULAR_DESC
    desc = item.get('discount_desc') or ''
    return desc.startswith(EVERYDAY_DESC) or desc == REGULAR_DESC or desc in LASTING_DESCS


def with_lasting_prices(next_items, current_items):
    """Next week's preview gets this week's lasting prices too (only once the supermarket has published
    next week's catalogue), so the site already shows them before Wednesday instead of dropping to the
    catalogue preview at the switch-over. Wednesday's read then checks them: a price that changed or
    ended is replaced by what the website lists. A product already in the preview keeps that entry."""
    if not next_items:
        return next_items
    have = {it['title'].lower() for it in next_items}
    lasting = [dict(it) for it in current_items if _is_lasting(it) and it['title'].lower() not in have]
    if lasting:
        print(f" Next week's preview: {len(lasting)} lasting prices from this week added (checked again on Wednesday).")
    return list(next_items) + lasting


def _saved_items(store, period):
    """The specials already saved for a store and period, in the form the scrapers return."""
    import json
    from database import get_db
    with get_db() as conn:
        have_cols = {r[1] for r in conn.execute("PRAGMA table_info(specials)").fetchall()}
        cols = ['title', 'price', 'price_display', 'was_price', 'save_amount', 'discount_desc', 'unit_price', 'image_url',
                'category', 'product_url', 'regions', 'region_prices', 'sale_from', 'store_category']
        for opt in ('price_basis', 'price_state', 'price_updated_at'):
            if opt in have_cols:
                cols.append(opt)
        out = []
        for r in conn.execute(f"SELECT {', '.join(cols)} FROM specials WHERE store = ? AND period = ?", (store, period)):
            d = dict(r)
            d['regions'] = [x for x in (d.get('regions') or '').split(',') if x]
            d['region_prices'] = json.loads(d['region_prices']) if d.get('region_prices') else None
            out.append(d)
    return out


def _aldi_special_buys_kept(new_items):
    """ALDI takes a Special Buys day off its website a few days after it starts, while the products stay
    on sale until sold out. Keeps this week's earlier Special Buys that the website no longer lists
    (a day that is still listed is taken as the website shows it)."""
    from scrapers.aldi_scraper import get_australian_supermarket_cycle
    from database import get_db
    week_start = get_australian_supermarket_cycle()[0].isoformat()
    have = {it['title'].lower() for it in new_items}
    listed_days = {it.get('sale_from') for it in new_items if it.get('discount_desc') == 'Special Buys'}
    try:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT title, price, price_display, was_price, save_amount, discount_desc, unit_price, image_url, "
                "category, product_url, sale_from, store_category FROM specials "
                "WHERE store = 'ALDI' AND period = 'current' AND discount_desc = 'Special Buys' AND sale_from >= ?",
                (week_start,)).fetchall()
    except Exception as e:
        print(f" Could not read the saved ALDI Special Buys: {e}")
        return []
    return [dict(r) for r in rows if r['title'].lower() not in have and r['sale_from'] not in listed_days]


def _aldi_range_kept(new_items):
    """A read that stopped part-way through ALDI's range (Lower Prices and the regular aisles: the website refused
    us, a network error) keeps the saved range prices it did not reach, rather than dropping them (the data check would then hold
    back the whole update); the next full read replaces them. When the deals failed too, keeps nothing, so the
    save guard keeps the old ALDI data as it is."""
    # shortcut: if ALDI drops over 20% of its range for good, the old prices stay (warned on every update) until fixed by hand
    from scrapers.regions import is_everyday, is_regular
    from database import get_db
    try:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT title, price, price_display, was_price, save_amount, discount_desc, unit_price, image_url, "
                "category, product_url, sale_from, store_category FROM specials "
                "WHERE store = 'ALDI' AND period = 'current'").fetchall()
    except Exception as e:
        print(f" Could not read the saved ALDI range prices: {e}")
        return []
    in_range = lambda d: is_everyday(d) or is_regular(d)
    saved = [d for d in map(dict, rows) if in_range(d)]
    new_range = sum(1 for it in new_items if in_range(it))
    new_deals = len(new_items) - new_range
    if new_range >= len(saved) * 0.8 or new_deals < (len(rows) - len(saved)) * 0.6:
        return []
    have = {it['title'].lower() for it in new_items}
    return [it for it in saved if it['title'].lower() not in have]


CW = 'Chemist Warehouse'
CW_EVERY_HOURS = 6


def _meta(key, value=None):
    from database import get_db
    with get_db() as conn:
        if value is None:
            row = conn.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
            return row[0] if row else None
        conn.execute("INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)", (key, value))
        conn.commit()


def _cw_saved_range_over(today):
    """The saved Chemist Warehouse catalogue has ended (or nothing is saved)."""
    from database import get_db, _range_dates
    with get_db() as conn:
        rngs = [r[0] for r in conn.execute("SELECT DISTINCT date_range FROM specials WHERE store = ? AND period = 'current'", (CW,))]
    ends = [_range_dates(r)[1] for r in rngs if _range_dates(r)]
    return not ends or max(ends) < today


def _cw_saved_no_photos():
    """The saved catalogue (20+ products) has no photo addresses at all: it was read by an older reader that
    did not understand the feed (13 Dec 2026), so it is read again now instead of waiting 6 hours."""
    from database import get_db
    with get_db() as conn:
        n, with_photo = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN image_url LIKE 'https://%' THEN 1 ELSE 0 END) FROM specials WHERE store = ?",
            (CW,)).fetchone()
    return (n or 0) >= 20 and not with_photo


def update_chemist_warehouse(now=None):
    import datetime as _dt
    from scrapers.chemist_scraper import scrape_chemist_warehouse, _today
    from database import clear_store_period
    now = now or _dt.datetime.utcnow()
    today = _today()
    last = _meta('cw_last_read')
    if last and not _cw_saved_range_over(today) and not _cw_saved_no_photos():
        try:
            if (now - _dt.datetime.strptime(last, '%Y-%m-%d %H:%M:%S')).total_seconds() < CW_EVERY_HOURS * 3600:
                print(f" Chemist Warehouse was read less than {CW_EVERY_HOURS} hours ago - keeping the saved catalogue")
                return {'status': 'kept'}
        except ValueError:
            pass
    data = scrape_chemist_warehouse()
    if not data.get('listed'):
        return {'status': 'error: catalogue list not readable (saved catalogue kept)'}
    res = {'status': 'success'}
    for period in ('current', 'next'):
        items, rng = data[period]['items'], data[period]['date_range']
        if items:
            res[period] = save_specials(CW, items, period=period, date_range=rng)
            print(f" Saved {res[period]} Chemist Warehouse {period} specials ({rng}).")
        else:
            # nothing read for this period: an old (expired) catalogue may never stay on the site
            res[period] = 0
            if period == 'next' or _cw_saved_range_over(today):
                clear_store_period(CW, period)
    _meta('cw_last_read', now.strftime('%Y-%m-%d %H:%M:%S'))
    return res


def update_all_stores(max_catalogue_pages: int = 50) -> Dict[str, Any]:
    """Runs all supermarket scrapers for both current week and next week preview."""
    print("=" * 65)
    print(f"Starting Full Supermarket Specials Update at {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 65)
    
    init_db()
    results = {}

    # Wednesday safety net: yesterday's "next week" becomes "this week" before anything is scraped
    from database import promote_next_week
    for _store in ('Coles', 'Woolworths', 'Chemist Warehouse'):
        try:
            promote_next_week(_store)
        except Exception as e:
            print(f" Could not move {_store} next week to this week: {e}")

    # 1. Coles (Current & Next Week)
    try:
        coles_data = scrape_coles_all_weeks(max_pages=max_catalogue_pages)
        
        # Save current week
        curr_items = coles_data['current']['items']
        curr_date = coles_data['current']['date_range']
        saved_c_curr = save_specials('Coles', curr_items, period='current', date_range=curr_date)
        print(f" Saved {saved_c_curr} Coles current week specials ({curr_date}).")

        # Save next week (if available)
        next_items = with_lasting_prices(coles_data['next']['items'], curr_items)
        next_date = coles_data['next']['date_range']
        saved_c_next = 0
        if next_items:
            saved_c_next = save_specials('Coles', next_items, period='next', date_range=next_date)
            print(f" Saved {saved_c_next} Coles NEXT week specials ({next_date}).")
        else:
            clear_stale_next('Coles', curr_date)

        results['Coles'] = {
            'current': saved_c_curr,
            'next': saved_c_next,
            'current_date': curr_date,
            'next_date': next_date,
            'status': 'success'
        }
    except Exception as e:
        print(f" Coles update error: {e}")
        results['Coles'] = {'status': f'error: {e}'}

    # 2. Woolworths (Current & Next Week)
    try:
        woolies_data = scrape_woolies_all_weeks(max_pages=max_catalogue_pages)
        
        # Save current week
        w_curr_items = woolies_data['current']['items']
        w_curr_date = woolies_data['current']['date_range']
        switching = woolies_switching() and bool(w_curr_items)
        if switching:
            # Wednesday before 6am: the website lists may not be in yet, keep the lasting prices moved in at midnight
            w_curr_items = with_lasting_prices(w_curr_items, _saved_items('Woolworths', 'current'))
        # allow_fewer: without the website lists the set is smaller than last week's full one, save it anyway
        saved_w_curr = save_specials('Woolworths', w_curr_items, period='current', date_range=w_curr_date, allow_fewer=switching)
        print(f" Saved {saved_w_curr} Woolworths current week specials ({w_curr_date}).")

        # Save next week (if available)
        w_next_items = with_lasting_prices(woolies_data['next']['items'], w_curr_items)
        w_next_date = woolies_data['next']['date_range']
        saved_w_next = 0
        if w_next_items:
            saved_w_next = save_specials('Woolworths', w_next_items, period='next', date_range=w_next_date)
            print(f" Saved {saved_w_next} Woolworths NEXT week specials ({w_next_date}).")
        else:
            clear_stale_next('Woolworths', w_curr_date)

        results['Woolworths'] = {
            'current': saved_w_curr,
            'next': saved_w_next,
            'current_date': w_curr_date,
            'next_date': w_next_date,
            'status': 'success'
        }
    except Exception as e:
        print(f" Woolworths update error: {e}")
        results['Woolworths'] = {'status': f'error: {e}'}

    # 3. ALDI (Current & Next Week)
    try:
        if _aldi_recent():
            raise _Skip('ALDI was read less than 3 hours ago - keeping the saved ALDI specials')
        from scrapers.aldi_scraper import scrape_aldi_all_weeks
        aldi_data = scrape_aldi_all_weeks()

        a_curr_items = aldi_data['current']['items']
        kept = _aldi_special_buys_kept(a_curr_items)
        if kept:
            a_curr_items = a_curr_items + kept
            print(f" Kept {len(kept)} ALDI Special Buys from earlier this week (no longer listed on the website, still on sale while stocks last).")
        kept_range = _aldi_range_kept(a_curr_items)
        if kept_range:
            a_curr_items = a_curr_items + kept_range
            print(f"::warning::ALDI range read only part-way - kept {len(kept_range)} saved range prices until the next full read.")
        a_curr_date = aldi_data['current']['date_range']
        saved_a_curr = save_specials('ALDI', a_curr_items, period='current', date_range=a_curr_date)
        print(f" Saved {saved_a_curr} ALDI current week specials ({a_curr_date}).")

        # ALDI's range is read for this week only: carry it into next week's preview like Coles and Woolworths
        a_next_items = with_lasting_prices(aldi_data['next']['items'], a_curr_items)
        a_next_date = aldi_data['next']['date_range']
        saved_a_next = 0
        if a_next_items:
            saved_a_next = save_specials('ALDI', a_next_items, period='next', date_range=a_next_date)
            print(f" Saved {saved_a_next} ALDI NEXT week specials ({a_next_date}).")
        else:
            clear_stale_next('ALDI', a_curr_date)

        results['ALDI'] = {
            'current': saved_a_curr,
            'next': saved_a_next,
            'current_date': a_curr_date,
            'next_date': a_next_date,
            'status': 'success'
        }
    except _Skip as e:
        print(f" {e}")
        results['ALDI'] = {'status': 'kept'}
    except Exception as e:
        print(f" ALDI update error: {e}")
        results['ALDI'] = {'status': f'error: {e}'}

    # 4. Chemist Warehouse (小黃屋): its printed catalogue, about two weeks long, read at most every 6 hours
    try:
        results['Chemist Warehouse'] = update_chemist_warehouse()
    except Exception as e:
        print(f" Chemist Warehouse update error: {e}")
        results['Chemist Warehouse'] = {'status': f'error: {e}'}

    try:
        from scrapers.polite import summary
        counts, blocked = summary()
        names = {'salefinder': '型錄網站', 'woolworths': 'Woolworths', 'woolworths_browse': 'Woolworths 瀏覽頁(QLD)',
                 'coles': 'Coles 官網', 'aldi': 'ALDI', 'chemistwarehouse': 'Chemist Warehouse 型錄'}
        txt = '、'.join(f"{names.get(k, k)} {v} 次" for k, v in counts.items()) or '0 次'
        print(f"::notice::本次更新對各網站的請求：{txt}" + (f"（被拒絕而停止：{'、'.join(names.get(k, k) for k in blocked)}）" if blocked else ''))
    except Exception:
        pass

    stats = get_stats()
    print("=" * 65)
    print("Update complete! Database stats:")
    print("本週 (Current):", stats['current'])
    print("下週 (Next):", stats['next'])
    print("=" * 65)

    # Auto-export static JSON and update translations (GitHub Actions runs these as separate steps)
    if os.environ.get('GITHUB_ACTIONS'):
        return {'results': results, 'stats': stats}

    try:
        from scripts.auto_translate import run_auto_translate
        run_auto_translate()
    except Exception as e:
        print(f"Notice: Auto translate skipped or failed: {e}")

    try:
        import subprocess
        exp_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'export_static_data.py')
        subprocess.run([sys.executable, exp_script], check=False)
    except Exception as e:
        print(f"Notice: Static export skipped or failed: {e}")

    return {
        'results': results,
        'stats': stats
    }

if __name__ == '__main__':
    pages = 50
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        pages = int(sys.argv[1])
    update_all_stores(max_catalogue_pages=pages)

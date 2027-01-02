"""
Coles regular (not on special) prices, read once a week in parts.

Every week the food categories of coles.com.au are read page by page (48 products a page, the same browse pages
the website shows), and every product sold at its plain shelf price is kept. Output:
    static/data/regular-coles.json   {"updated_at", "store": "Coles", "items": [[<ROW fields>], ...]}
        every regular price; the website loads it only when someone asks for regular prices or searches

    python scrapers/coles_regular.py

Reads only Thursday to Sunday (Brisbane): Monday to Wednesday the specials update reads the Coles website
often, and the two are kept apart. One run reads for at most TIME_BUDGET and keeps its place in
data/coles_regular_progress.json, so the next run goes on where it stopped. The list is written only when every
category is read; until then last week's stays (the website drops lists older than 15 days). When Coles stops
answering or shows its bot check, what was read is kept and the run only warns (exit 0): the bot check is
common and a failure email each time is noise; the daily site report shows how far the week got. Delete the
progress file to read the whole week again. Requests go through scrapers/polite.py: several seconds apart, never around a refusal.

On GitHub's servers Coles shows its bot check after 5 pages, so a week is never finished there. Rick's own computer
can read it instead (tools/coles_local.py, which runs this with --local and puts the result on GitHub):
    python scrapers/coles_regular.py --local   any day, the whole week in one sitting (about 50 minutes)
    python scrapers/coles_regular.py --test    can this computer read Coles? 10 pages, nothing saved
On GitHub the place where a week stopped is carried into the next week (instead of starting again at the first
category), so week after week the cloud gets further through the shop, and every shelf price it reads is kept in
data/coles_shelf_prices.json for 6 weeks with the day it was read; scrapers/coles_recent.py lists them.

A week begun on Rick's computer is left to it ("by": "local" in the progress file), so the two never write the
same file at once. Either way the reader stops at Coles' first bot check; it never tries to get past it.
"""
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from categories import classify_product  # noqa: E402
from scrapers.coles_web import _get, _product, last_block_reason  # noqa: E402
from scrapers.polite import summary  # noqa: E402
from scrapers.regions import _brisbane_today, REGULAR_DESC  # noqa: E402
from scrapers.woolies_regular import ROW, is_fresh, load_json, read_pages, save_json  # noqa: E402

LIST = os.path.join(ROOT, 'static', 'data', 'regular-coles.json')
PROGRESS = os.path.join(ROOT, 'data', 'coles_regular_progress.json')
SHELF = os.path.join(ROOT, 'data', 'coles_shelf_prices.json')   # {"updated_at", "items": {id: [<ROW fields>, day read]}}
SHELF_DAYS = 6 * 7           # a shelf price read in the cloud is kept this long
BROWSE = 'https://www.coles.com.au/browse/{}?page={}'
FOOD = ['meat-seafood', 'fruit-vegetables', 'dairy-eggs-fridge', 'bakery', 'deli', 'pantry',
        'chips-chocolates-snacks', 'international-foods', 'health-dietary', 'drinks', 'frozen']
READ_DAYS = (3, 4, 5, 6)     # Thursday to Sunday
TIME_BUDGET = 30 * 60        # seconds a run reads; the whole week is about 390 pages, 50 minutes
MIN_ROWS = 5000              # a full week has about 10,000; fewer means the pages changed - keep last week's
DROP_FLOOR = 0.4             # anti-wipeout: refuse >60% abnormal drop vs previous valid regular-coles.json
LOCAL_BUDGET = 80 * 60       # on Rick's computer: the whole week in one sitting
CHECKPOINT_EVERY = 5         # persist progress every N pages so crashes/blocks never restart from page 1
TEST_PAGES = 10


def to_item(p):
    """One Coles product as a website item, or None unless it is sold at its plain shelf price."""
    base = _product(p)
    if not base:
        return None
    pr = p.get('pricing') or {}
    now, was = float(pr.get('now') or 0), float(pr.get('was') or 0)
    if now <= 0 or was > now + 0.004 or pr.get('promotionType') or pr.get('specialType') or pr.get('offerDescription'):
        return None                                       # on special: the specials lists carry it, with its saving
    return dict(base, price=now, price_display=f'${now:.2f}', was_price=0.0, save_amount=0.0,
                discount_desc=REGULAR_DESC)


def read_page(token, n):
    """Page n of one category as (rows, more pages?), or None when Coles stops answering."""
    data = _get(BROWSE.format(token, n))
    if data is None:
        why = last_block_reason() or 'bot check / 403'
        print(f"::warning::Coles 在分類 {token} 第 {n} 頁觸發封鎖或停止回應（{why}）- 已立即停止，下次從此斷點接續")
        return None
    results = data.get('results') or []
    rows = []
    for it in filter(None, map(to_item, results)):
        it['category'] = classify_product(it['title'], it.get('store_category') or token, it['product_url'])
        rows.append([it[k] for k in ROW])
    last = math.ceil(int(data.get('noOfResults') or 0) / max(int(data.get('pageSize') or 48), 1))
    return rows, bool(results) and n < last


def remember_shelf(rows, today):
    """Keep every shelf price read in the cloud with the day it was read; forget those older than SHELF_DAYS."""
    import datetime
    items = load_json(SHELF).get('items') or {}
    for row in rows:
        if isinstance(row, list) and len(row) >= len(ROW) and row[0]:
            items[str(row[0])] = list(row[:len(ROW)]) + [today.isoformat()]
    since = (today - datetime.timedelta(days=SHELF_DAYS)).isoformat()
    items = {k: v for k, v in items.items() if isinstance(v, list) and str(v[-1]) >= since}
    save_json(SHELF, {'updated_at': today.isoformat(), 'items': items})
    return len(items)


def try_pages():
    """--test: the first pages of one category, to see whether Coles answers this computer. Saves nothing."""
    ok = 0
    while ok < TEST_PAGES and read_page('pantry', ok + 1) is not None:
        ok += 1
    if ok == TEST_PAGES:
        print(f"Coles answered all {TEST_PAGES} test pages on this computer - the weekly read can run here")
        return 0
    print(f"Coles answered {ok} of {TEST_PAGES} test pages on this computer, then showed its bot check -"
          " a week cannot be read here either")
    return 1


def _anti_wipeout_ok(rows):
    """Never overwrite an existing valid regular-coles.json with 0 or an abnormal >60% collapse."""
    if not rows or len(rows) < MIN_ROWS:
        return False, f"only {len(rows)} regular prices (minimum {MIN_ROWS})"
    old = load_json(LIST)
    old_items = old.get('items') if isinstance(old, dict) else None
    if isinstance(old_items, list) and len(old_items) >= MIN_ROWS and len(rows) < len(old_items) * DROP_FLOOR:
        return False, f"abnormal drop from {len(old_items)} to {len(rows)}"
    return True, ''


def _parse_int_arg(argv, flag, default=None):
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv) and str(argv[i + 1]).isdigit():
            return int(argv[i + 1])
    return default


def _parse_str_arg(argv, flag, default=None):
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            return str(argv[i + 1])
    return default


def main(argv=()):
    args = list(argv)
    local = '--local' in args           # on Rick's AU computer: any day, resumes from checkpoint
    dry_run = '--dry-run' in args
    reset = '--reset' in args
    if '--test' in args:
        return try_pages()

    env_batch = os.environ.get('COLES_BATCH_PAGES', '').strip()
    max_pages = _parse_int_arg(args, '--max-pages', int(env_batch) if env_batch.isdigit() else None)
    only_cat = _parse_str_arg(args, '--category')
    start_page = _parse_int_arg(args, '--start-page')
    if dry_run and max_pages is None:
        max_pages = 2

    today = _brisbane_today()
    if not local and not dry_run and today.weekday() not in READ_DAYS:
        print("Coles regular prices are read Thursday to Sunday - nothing to do today")
        return 0
    prog = {} if reset else load_json(PROGRESS)
    if not is_fresh(prog.get('started'), today):        # a new week (specials change on Wednesday): start over
        last = prog
        prog = {'started': today.isoformat()}
        # Carry unfinished checkpoint (e.g. dairy-eggs-fridge page 42) into the next week so neither cloud nor
        # local AU batches ever throw away partial progress and restart from page 1!
        carry_ok = not last.get('done') and last.get('dep') in FOOD and (local or last.get('by') != 'local')
        if carry_ok:
            prog.update(dep=last['dep'], page=last.get('page') or 1, carried=True)
            if last.get('last_completed_page') is not None:
                prog['last_completed_dep'] = last.get('last_completed_dep') or last['dep']
                prog['last_completed_page'] = last['last_completed_page']
    if prog.get('done') and not dry_run:
        print("This week's Coles regular prices are already read - nothing to do")
        return 0
    if prog.get('by') == 'local' and not local and not dry_run:
        print("This week's Coles regular prices are being read on Rick's computer - nothing to do here")
        return 0

    if not local and not dry_run:
        # Coles has refused the cloud for hours (9 Dec 2026 onward: HTTP 403 on every first page): do not knock,
        # the progress (category and page) stays, and the run goes on from there once the specials update gets
        # a normal answer again. Never around the refusal.
        from scrapers import site_status
        since = site_status.skip_reading('coles')
        if since:
            print(f"::notice::Coles 官網從 {since}（UTC）起拒絕讀取：這次不讀，進度保留在 "
                  f"{prog.get('dep') or FOOD[0]} 第 {prog.get('page') or 1} 頁，官網放行後自動接著讀")
            return 0

    # Dry-run or targeted single-category resume
    categories = FOOD
    if only_cat:
        if only_cat not in FOOD:
            print(f"::error::Unknown Coles category {only_cat!r} (valid: {', '.join(FOOD)})")
            return 1
        categories = [only_cat]
        prog = dict(prog, dep=only_cat, page=start_page or (prog.get('page') if prog.get('dep') == only_cat else 1))
    elif start_page is not None:
        prog = dict(prog, page=start_page)

    resume_dep = prog.get('dep') or categories[0]
    resume_page = prog.get('page') or 1
    env_label = 'dry-run' if dry_run else ('local' if local else 'cloud')
    print(f"Coles regular ({env_label}): starting at {resume_dep} page {resume_page}"
          + (f" (max {max_pages} pages)" if max_pages else ''))

    def _checkpoint(p):
        if not dry_run:
            if local:
                p['by'] = 'local'
            save_json(PROGRESS, p)

    pages, refused = read_pages(
        prog,
        categories,
        read_page,
        LOCAL_BUDGET if local else TIME_BUDGET,
        max_pages=max_pages,
        on_checkpoint=_checkpoint,
        checkpoint_every=CHECKPOINT_EVERY,
    )
    if refused and not dry_run:
        prog['last_blocked'] = {
            'at': today.isoformat(),
            'dep': prog.get('dep') or resume_dep,
            'page': prog.get('page') or resume_page,
            'reason': last_block_reason() or 'blocked',
        }
    elif pages and 'last_blocked' in prog:
        prog.pop('last_blocked', None)

    if dry_run:
        blocked_why = last_block_reason() if refused else 'none'
        print(f"[dry-run] Coles regular: read {pages} pages from {resume_dep} page {resume_page}, "
              f"collected {len(prog.get('rows') or [])} regular items "
              f"(next: {prog.get('dep')} page {prog.get('page')}, blocked={refused} [{blocked_why}]); nothing written")
        return 0 if pages else 1

    if not pages:
        print("::warning::Coles answered no page - nothing changed")
        return 0
    if local:
        prog['by'] = 'local'                            # only once Coles answered: a refused computer takes nothing over
    else:
        kept = remember_shelf(prog['rows'], today)
        print(f"{kept} Coles shelf prices read in the cloud in the last 6 weeks are kept")
    if not prog['done']:
        save_json(PROGRESS, prog)
        print(f"Read {pages} pages, {len(prog['rows'])} regular prices so far; next run starts at "
              f"{prog['dep']} page {prog['page']} - requests {summary()}")
        return 0

    rows = sorted(prog['rows'], key=lambda row: row[0])
    if prog.get('carried') and len(rows) < MIN_ROWS:
        # reached the last category in a week that began part-way: wrap around to the first category
        prog.update(done=False, dep=FOOD[0], page=1)
        save_json(PROGRESS, prog)
        print(f"Reached the end of the shop after resuming mid-way - the next run continues from {FOOD[0]} page 1")
        return 0
    ok, why = _anti_wipeout_ok(rows)
    if not ok:
        print(f"::error::Anti-wipeout guard (Coles regular): {why} - Coles may have changed its pages; last week's list is kept")
        return 1
    save_json(LIST, {'updated_at': today.isoformat(), 'store': 'Coles', 'items': rows})
    save_json(PROGRESS, {'started': prog['started'], 'done': True, **({'by': 'local'} if local else {})})
    print(f"Saved {len(rows)} Coles regular prices - requests {summary()}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

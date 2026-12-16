"""
超市網站暫停開關的自動檢查（2026-12-16 使用者要求：商品數量恢復正常再開放）。

static/maintenance.json 的 closed 為 true 時，首頁顯示維護公告頁（functions/_middleware.js）。
每次雲端更新（auto_update.yml，資料檢查之後、存檔之前）執行本程式：
讀這次要上線的 static/data/stats.json，本週特價（QLD）Coles 與 Woolworths 的件數
都達到 reopen_when 門檻時，把 closed 改成 false（網站跟著這次更新一起重新開放），
並開一則 GitHub Issue 通知站長（GitHub 會寄信）。

只會自動「開放」，不會自動關閉：平常每週三換檔期時件數也會暫時變少，不該因此關站。
任何錯誤都不讓更新失敗，網站維持原狀。
"""
import datetime
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAG = os.path.join(ROOT, 'static', 'maintenance.json')
STATS = os.path.join(ROOT, 'static', 'data', 'stats.json')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def decide(cfg, stats):
    """Returns (counts, reopen?) for this week's specials of the stores in reopen_when."""
    by_store = ((stats or {}).get('current') or {}).get('by_store') or {}
    need = cfg.get('reopen_when') or {}
    counts = {s: int(by_store.get(s) or 0) for s in need}
    ok = bool(need) and all(counts[s] >= int(n) for s, n in need.items())
    return counts, ok


def notify(counts):
    token, repo = os.environ.get('GH_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if not token or not repo:
        return
    text = '、'.join(f'{s} {n:,} 件' for s, n in counts.items())
    body = {
        'title': '超市網站已自動重新開放（商品數量恢復正常）',
        'body': f'本週特價件數已恢復：{text}（QLD）。維護公告頁已關閉，網站跟著這次更新重新上線。\n\n'
                '開關在 static/maintenance.json（closed）。',
    }
    req = urllib.request.Request(
        f'https://api.github.com/repos/{repo}/issues', data=json.dumps(body).encode(),
        headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json'}, method='POST')
    urllib.request.urlopen(req, timeout=30).read()


def main():
    try:
        cfg = load(FLAG)
    except Exception:
        return
    if cfg.get('closed') is not True:
        return
    try:
        counts, ok = decide(cfg, load(STATS))
    except Exception as e:
        print(f'::warning::維護開關沒檢查到（{e}），網站維持暫停')
        return
    cfg['last_counts'] = counts
    if ok:
        cfg['closed'] = False
        cfg['reopened_at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        print(f'超市網站重新開放：{counts}')
    else:
        print(f'超市網站維持暫停：{counts}，門檻 {cfg.get("reopen_when")}')
    with open(FLAG, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write('\n')
    if ok:
        out = os.environ.get('GITHUB_OUTPUT')
        if out:
            with open(out, 'a', encoding='utf-8') as f:
                f.write('reopened=true\n')
        try:
            notify(counts)
        except Exception as e:
            print(f'::warning::重新開放的通知沒寄出（{e}）')


if __name__ == '__main__':
    main()

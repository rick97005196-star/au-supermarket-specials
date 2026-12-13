/**
 * Cloudflare Pages Function: /api/feedback
 * Anonymous feedback box - backup copy in Cloudflare D1 (binding: FEEDBACK_DB), so no message is
 * lost even when the email service (Web3Forms) is over its monthly limit.
 *
 *   POST   /api/feedback            visitor sends a message (anonymous)
 *   GET    /api/feedback            owner reads messages          (Authorization: Bearer <password>)
 *   PUT    /api/feedback?id=&read=1 owner marks read / unread     (Authorization)
 *   DELETE /api/feedback?id=        owner deletes a message       (Authorization)
 *
 * Nothing that identifies a visitor is stored: no name, email or IP address. For the anti-flood
 * limit only a one-way daily hash of the IP is kept (it cannot be turned back into the IP).
 */
import { checkOwner, authError } from '../_lib/auth.js';
const TYPES = ['suggestion', 'data_error', 'bug', 'other'];
const SITE = 'au-supermarket-specials.pages.dev';
// 全站共用一個意見箱（2026-12-13 整合）：主網站的意見表單、各網站左下角「意見回饋」按鈕（feedback-widget.js）、
// 打工度假指南 Q&A 提問都送到這裡，站長在 /admin.html 一起看。訊息開頭加【意見回饋｜網站名】分辨來源。
const PARTNERS = ['au-working-holiday.pages.dev', 'workingholiday-qld.pages.dev', 'au-pharmacy-specials.pages.dev',
    'au-deals-map.pages.dev', 'au-road-guide.pages.dev', 'au-birthday-deals.pages.dev', 'au-store-guide.pages.dev'];
const SITE_NAMES = { hub: '平台主網站', qld: '全澳打工職缺', postcode: '集簽郵遞區號查詢', pharmacy: 'Chemist Warehouse 特價',
    deals: '活動優惠地圖', road: '交通法規', birthday: '生日優惠', stores: '商店對照', sim: '預付卡比較', policy: '打工度假指南' };

const json = (obj, status = 200, headers = {}) => new Response(JSON.stringify(obj), {
    status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers }
});

// Which site sent the request: '' = not allowed; for the hub, CORS headers let its page read the reply
function sender(request) {
    const origin = request.headers.get('Origin') || request.headers.get('Referer') || '';
    let host = '';
    try { host = new URL(origin).hostname; } catch (e) {}
    if (host === SITE || host.endsWith('.' + SITE) || host === 'localhost' || host === '127.0.0.1') return { ok: true, cors: host === SITE || host.endsWith('.' + SITE) ? {} : { 'Access-Control-Allow-Origin': new URL(origin).origin, Vary: 'Origin' } };
    if (PARTNERS.some(h => host === h || host.endsWith('.' + h))) return { ok: true, cors: { 'Access-Control-Allow-Origin': new URL(origin).origin, Vary: 'Origin' } };
    return { ok: false, cors: {} };
}

export function onRequestOptions({ request }) {
    const s = sender(request);
    if (!s.ok || !s.cors['Access-Control-Allow-Origin']) return new Response(null, { status: 403 });
    return new Response(null, { status: 204, headers: { ...s.cors, 'Access-Control-Allow-Methods': 'POST', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400' } });
}

async function sha256(text) {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function ensureTable(db) {
    await db.prepare(`CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        type TEXT, message TEXT NOT NULL, lang TEXT, region TEXT, device TEXT,
        is_read INTEGER DEFAULT 0, ip_hash TEXT)`).run();
}


export async function onRequestPost({ request, env }) {
    const s = sender(request), h = s.cors;
    if (!s.ok) return json({ ok: false, error: 'Forbidden' }, 403, h);
    if (!env.FEEDBACK_DB) return json({ ok: false, error: 'no_db' }, 200, h);
    const raw = await request.text();
    if (raw.length > 8000) return json({ ok: false, error: 'too_long' }, 413, h);
    let d;
    try { d = JSON.parse(raw); } catch (e) { return json({ ok: false, error: 'bad_json' }, 400, h); }
    if (!d || typeof d !== 'object' || Array.isArray(d)) return json({ ok: false, error: 'bad_json' }, 400, h);
    if (d.botcheck) return json({ ok: true }, 200, h);                       // robot: pretend success
    let message = String(d.message || '').trim().slice(0, 1000);
    if (message.length < 2) return json({ ok: false, error: 'empty' }, 400, h);
    // 其他網站送來的：開頭一律標出網站名，站長後台的「地區」欄也顯示網站名。
    // 指南 Q&A 提問自己已標好【打工度假政策・Q&A 建議｜類別】，不再加（2026-12-13 實測：訪客自己用【】開頭時原本會漏標）
    const site = String(d.site || '');
    const siteName = SITE_NAMES[site];
    if (siteName && site !== 'policy') message = `【意見回饋｜${siteName}】` + message;
    if (siteName && !d.region) d.region = siteName;
    const type = TYPES.includes(d.type) ? d.type : 'other';
    const short = (v) => String(v || '').slice(0, 16);

    const db = env.FEEDBACK_DB;
    await ensureTable(db);
    const day = new Date().toISOString().slice(0, 10);
    const ipHash = (await sha256((request.headers.get('CF-Connecting-IP') || 'x') + '|' + day + '|au-specials')).slice(0, 16);
    const since = new Date(Date.now() - 3600 * 1000).toISOString();
    const recent = await db.prepare('SELECT COUNT(*) AS n FROM feedback WHERE ip_hash = ? AND created_at > ?').bind(ipHash, since).first();
    if (recent && recent.n >= 5) return json({ ok: false, error: 'too_many' }, 429, h);

    const res = await db.prepare('INSERT INTO feedback (created_at, type, message, lang, region, device, ip_hash) VALUES (?, ?, ?, ?, ?, ?, ?)')
        .bind(new Date().toISOString(), type, message, short(d.lang), short(d.region), short(d.device), ipHash).run();
    return json({ ok: true, id: res.meta && res.meta.last_row_id }, 200, h);
}

export async function onRequestGet({ request, env }) {
    const auth = await checkOwner(request, env);
    if (auth !== 'ok') return authError(auth);
    if (!env.FEEDBACK_DB) return json({ ok: false, error: 'no_db' });
    const db = env.FEEDBACK_DB;
    await ensureTable(db);
    const rows = await db.prepare('SELECT id, created_at, type, message, lang, region, device, is_read FROM feedback ORDER BY id DESC LIMIT 500').all();
    const month = new Date().toISOString().slice(0, 7);
    const stats = await db.prepare("SELECT COUNT(*) AS total, SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) AS unread, SUM(CASE WHEN substr(created_at, 1, 7) = ? THEN 1 ELSE 0 END) AS this_month FROM feedback").bind(month).first();
    return json({ ok: true, items: rows.results || [], stats });
}

export async function onRequestPut({ request, env }) {
    const auth = await checkOwner(request, env);
    if (auth !== 'ok') return authError(auth);
    const url = new URL(request.url);
    const id = parseInt(url.searchParams.get('id'), 10);
    const read = url.searchParams.get('read') === '1' ? 1 : 0;
    if (!id || !env.FEEDBACK_DB) return json({ ok: false }, 400);
    await env.FEEDBACK_DB.prepare('UPDATE feedback SET is_read = ? WHERE id = ?').bind(read, id).run();
    return json({ ok: true });
}

export async function onRequestDelete({ request, env }) {
    const auth = await checkOwner(request, env);
    if (auth !== 'ok') return authError(auth);
    const id = parseInt(new URL(request.url).searchParams.get('id'), 10);
    if (!id || !env.FEEDBACK_DB) return json({ ok: false }, 400);
    await env.FEEDBACK_DB.prepare('DELETE FROM feedback WHERE id = ?').bind(id).run();
    return json({ ok: true });
}

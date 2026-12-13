/**
 * Cloudflare Pages Function: /api/sites  - browsing statistics of all 10 sites (11 rows: 預付卡、報稅 and 郵遞區號 are pages inside other sites), for the owner page
 *
 *   GET /api/sites   owner reads the statistics   (Authorization: Bearer <password>)
 *
 * The numbers come from Cloudflare Web Analytics (already on for every site) through the GraphQL API,
 * so the other sites need no code change and nothing new is collected or stored here.
 * Needs the Pages secret CF_ANALYTICS_TOKEN (permission: Account Analytics: Read). CF_ACCOUNT_ID is
 * optional; without it the account is looked up with the token. Neither is ever sent to the browser.
 */
import { checkOwner, authError } from '../_lib/auth.js';
const SITES = [
    { code: 'hub', name: '澳洲打工度假資訊平台', host: 'au-working-holiday.pages.dev' },
    { code: 'sim', name: '澳洲預付卡方案比較', host: 'au-working-holiday.pages.dev', path: '/sim', since: '2026-11-29' },
    // 回國前（原 /leaving/）2026-12-13 併進打工度假指南 /policy/leaving.html，舊網址自動轉過去，所以合成一列
    { code: 'policy', name: '澳洲打工度假指南', host: 'au-working-holiday.pages.dev', path: '/policy', since: '2026-12-13' },
    { code: 'supermarket', name: '澳洲超市特價資訊', host: 'au-supermarket-specials.pages.dev' },
    { code: 'pharmacy', name: 'Chemist Warehouse 特價查詢', host: 'au-pharmacy-specials.pages.dev', since: '2026-11-29' },
    { code: 'qld', name: '澳洲打工度假職缺', host: 'workingholiday-qld.pages.dev' },
    { code: 'postcode', name: '指定工作郵遞區號查詢', host: 'workingholiday-qld.pages.dev', path: '/postcode', since: '2026-11-29' },
    { code: 'deals', name: '澳洲活動與優惠地圖', host: 'au-deals-map.pages.dev' },
    { code: 'road', name: '澳洲道路交通規則指南', host: 'au-road-guide.pages.dev' },
    { code: 'birthday', name: '澳洲生日優惠指南', host: 'au-birthday-deals.pages.dev' },
    // 商店對照 2026-12-13 搬進主網站 /stores/（舊網址 au-store-guide 自動轉過去）；之前的數字留在 Cloudflare 舊網站
    { code: 'stores', name: '澳洲商店對照指南', host: 'au-working-holiday.pages.dev', path: '/stores', since: '2026-12-13' }
];
// since: the day its statistics began (a new page, or Web Analytics switched on later; Brisbane date). The owner page
// marks the row and does not compare weeks before it. A new site or page added here should get one too.
// A site with a path lives inside another site's address (主網站 /sim/, /policy/ and /stores/, 集簽 /postcode/).
// It gets its own row; its visits are left out of the parent site's row so nothing is counted twice.
const MAIN = SITES.filter(s => !s.path);
const SUB = SITES.filter(s => s.path);
const hostsOf = (list) => [...new Set(list.map(s => s.host))];
const ALL = { code: 'all', name: '全部網站', host: '' };
const API = 'https://api.cloudflare.com/client/v4';

const json = (obj, status = 200) => new Response(JSON.stringify(obj), {
    status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }
});

// Brisbane date (the owner's time zone, no daylight saving), e.g. 2026-10-01
function brisbaneDay(offsetDays = 0) {
    const d = new Date(Date.now() + 10 * 3600 * 1000 - offsetDays * 86400 * 1000);
    return d.toISOString().slice(0, 10);
}
const dayOf = (iso) => new Date(Date.parse(iso) + 10 * 3600 * 1000).toISOString().slice(0, 10);
const noMs = (d) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');

// exact host match, so preview copies like abc123.au-deals-map.pages.dev are not counted
const FILTER = `{ AND: [{ datetime_geq: $start, datetime_leq: $end }, { bot: 0 }, { requestHost_in: ${JSON.stringify(hostsOf(SITES))} }] }`;
// the same, for one page group inside a site (its path, with or without the trailing slash)
const subFilter = (s) => `{ AND: [{ datetime_geq: $start, datetime_leq: $end }, { bot: 0 }, { requestHost: ${JSON.stringify(s.host)} }, { requestPath_like: ${JSON.stringify(s.path + '%')} }] }`;
const SUBQ = SUB.map(s => `
    ${s.code}_hours: rumPageloadEventsAdaptiveGroups(filter: ${subFilter(s)}, limit: 5000) { count sum { visits } dimensions { datetimeHour } }
    ${s.code}_device: rumPageloadEventsAdaptiveGroups(filter: ${subFilter(s)}, limit: 100) { count sum { visits } dimensions { deviceType } }
    ${s.code}_country: rumPageloadEventsAdaptiveGroups(filter: ${subFilter(s)}, limit: 2000, orderBy: [sum_visits_DESC]) { count sum { visits } dimensions { countryName } }`).join('');
const makeQuery = (extra) => `query ($tag: string!, $start: Time!, $end: Time!) {
  viewer { accounts(filter: { accountTag: $tag }) {
    hours: rumPageloadEventsAdaptiveGroups(filter: ${FILTER}, limit: 5000) { count sum { visits } dimensions { datetimeHour requestHost } }
    device: rumPageloadEventsAdaptiveGroups(filter: ${FILTER}, limit: 100) { count sum { visits } dimensions { requestHost deviceType } }
    country: rumPageloadEventsAdaptiveGroups(filter: ${FILTER}, limit: 2000, orderBy: [sum_visits_DESC]) { count sum { visits } dimensions { requestHost countryName } }
    pages: rumPageloadEventsAdaptiveGroups(filter: ${FILTER}, limit: 2000, orderBy: [count_DESC]) { count sum { visits } dimensions { requestHost requestPath } }${extra}
  } }
}`;
// which row a page belongs to: a page group inside the site if its path matches, else the site itself
function siteOf(host, path) {
    const p = String(path || '/');
    return SUB.find(s => s.host === host && p.startsWith(s.path)) || MAIN.find(s => s.host === host) || null;
}

// [{k, n}] biggest first; everything after the first n rows becomes one 'other' row
function top(map, n) {
    const rows = Object.entries(map).map(([k, v]) => ({ k, n: v })).sort((a, b) => b.n - a.n);
    if (rows.length <= n + 1) return rows;
    return [...rows.slice(0, n), { k: 'other', n: rows.slice(n).reduce((s, r) => s + r.n, 0) }];
}
const deviceOf = (t) => (['desktop', 'mobile', 'tablet'].includes(String(t).toLowerCase()) ? String(t).toLowerCase() : 'other');

export async function onRequestGet({ request, env }) {
    const auth = await checkOwner(request, env);
    if (auth !== 'ok') return authError(auth);
    if (!env.CF_ANALYTICS_TOKEN) return json({ ok: false, error: 'no_token' });
    const cf = (path, body) => fetch(API + path, {
        method: body ? 'POST' : 'GET',
        headers: { Authorization: 'Bearer ' + env.CF_ANALYTICS_TOKEN, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined
    }).then(r => r.json());
    try {
        let tag = /^[0-9a-f]{32}$/.test(env.CF_ACCOUNT_ID || '') ? env.CF_ACCOUNT_ID : '';
        if (!tag) {
            const a = await cf('/accounts?per_page=5');
            if (!a.success) return json({ ok: false, error: 'api', message: (a.errors && a.errors[0] && a.errors[0].message) || 'accounts lookup failed' });
            tag = String((a.result && a.result[0] && a.result[0].id) || '');
        }
        if (!/^[0-9a-f]{32}$/.test(tag)) return json({ ok: false, error: 'no_account' });

        const start = new Date(brisbaneDay(29) + 'T00:00:00+10:00');
        const vars = { tag, start: noMs(start), end: noMs(new Date()) };
        let d = await cf('/graphql', { query: makeQuery(SUBQ), variables: vars });
        let split = true;
        if (d.errors && d.errors.length) {     // safety net: if the per-page part is refused, show the whole sites as before
            split = false;
            d = await cf('/graphql', { query: makeQuery(''), variables: vars });
        }
        if (d.errors && d.errors.length) return json({ ok: false, error: 'api', message: String(d.errors[0].message || 'graphql error').slice(0, 300) });
        const acc = d.data && d.data.viewer && d.data.viewer.accounts && d.data.viewer.accounts[0];
        if (!acc) return json({ ok: false, error: 'api', message: 'no data for this account' });

        const byHost = Object.fromEntries(MAIN.map(s => [s.host, s]));
        const stats = Object.fromEntries([ALL, ...SITES].map(s => [s.code, { visits: {}, views: {}, device: {}, country: {}, deviceViews: {}, countryViews: {}, pages: {} }]));
        const add = (obj, k, n) => { obj[k] = (obj[k] || 0) + (Number(n) || 0); };
        const each = (rows, fn) => {
            for (const r of rows || []) {
                const site = byHost[r.dimensions && r.dimensions.requestHost];
                if (!site) continue;
                fn(stats[site.code], r, '', 1);
                fn(stats.all, r, site.name + ' ', 1);
            }
        };
        const visitsOf = (r) => (r.sum && r.sum.visits) || 0;
        const fHours = (t, r, _p, k) => { const day = dayOf(r.dimensions.datetimeHour); add(t.visits, day, k * visitsOf(r)); add(t.views, day, k * r.count); };
        // by visits and by page views (a page inside another site is mostly reached by page views, not visits)
        const fDevice = (t, r, _p, k) => { const d = deviceOf(r.dimensions.deviceType); add(t.device, d, k * visitsOf(r)); add(t.deviceViews, d, k * r.count); };
        const fCountry = (t, r, _p, k) => { const c = r.dimensions.countryName || 'unknown'; add(t.country, c, k * visitsOf(r)); add(t.countryViews, c, k * r.count); };
        each(acc.hours, fHours);
        each(acc.device, fDevice);
        each(acc.country, fCountry);
        // page groups inside a site: their own numbers, taken back out of the parent site's row
        for (const s of split ? SUB : []) {
            const parent = stats[byHost[s.host].code];
            for (const [key, fn] of [['hours', fHours], ['device', fDevice], ['country', fCountry]]) {
                for (const r of acc[s.code + '_' + key] || []) { fn(stats[s.code], r, '', 1); fn(parent, r, '', -1); }
            }
        }
        for (const t of Object.values(stats)) for (const o of [t.visits, t.views, t.device, t.country, t.deviceViews, t.countryViews]) for (const k in o) if (o[k] < 0) o[k] = 0;
        for (const r of acc.pages || []) {
            const site = split ? siteOf(r.dimensions && r.dimensions.requestHost, r.dimensions && r.dimensions.requestPath) : byHost[r.dimensions && r.dimensions.requestHost];
            if (!site) continue;
            const path = r.dimensions.requestPath || '/';
            add(stats[site.code].pages, path, r.count);
            add(stats.all.pages, site.name + ' ' + path, r.count);
        }

        const days30 = [];
        for (let i = 29; i >= 0; i--) days30.push(brisbaneDay(i));
        const sum = (rows, k) => rows.reduce((s, x) => s + x[k], 0);
        const sites = [ALL, ...(split ? SITES : MAIN)].map(s => {
            const t = stats[s.code];
            const days = days30.map(day => ({ day, visits: t.visits[day] || 0, views: t.views[day] || 0 }));
            return {
                ...s, days,
                totals: { today: days[29].visits, todayViews: days[29].views, week: sum(days.slice(23), 'visits'), month: sum(days, 'visits'), monthViews: sum(days, 'views') },
                device: top(t.device, 4), country: top(t.country, 8), pages: top(t.pages, 10),
                deviceViews: top(t.deviceViews, 4), countryViews: top(t.countryViews, 8)
            };
        });
        return json({ ok: true, sites });
    } catch (e) {
        return json({ ok: false, error: 'api', message: String((e && e.message) || e).slice(0, 300) });
    }
}

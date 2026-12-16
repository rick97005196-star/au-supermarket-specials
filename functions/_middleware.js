// 2026-12-16 超市網站暫停開關：static/maintenance.json 的 closed 為 true 時，首頁改顯示維護公告頁（/maintenance）。
// 只擋首頁（/、/index.html）；站長後台 admin.html、/api/*、/data/*、圖示等照常，資料收集與後台不受影響。
// 站長要看原本網站：網址加 ?preview=1。
// 回傳 503＋no-store：瀏覽器、Service Worker（sw.js 只存 ok 的回應）都不會把維護頁存起來，開放後立即恢復。
const PAGES = new Set(['/', '/index.html', '/index']);

export async function onRequest(context) {
    const { request, env, next } = context;
    const url = new URL(request.url);
    if (request.method !== 'GET' && request.method !== 'HEAD') return next();
    if (!PAGES.has(url.pathname) || url.searchParams.get('preview') === '1') return next();
    try {
        const flag = await env.ASSETS.fetch(new URL('/maintenance.json', url));
        if (!flag.ok) return next();
        const cfg = await flag.json();
        if (!cfg || cfg.closed !== true) return next();
        const page = await env.ASSETS.fetch(new URL('/maintenance', url));
        if (!page.ok) return next();
        return new Response(await page.text(), {
            status: 503,
            headers: {
                'Content-Type': 'text/html; charset=utf-8',
                'Cache-Control': 'no-store',
                'Retry-After': '3600',
            },
        });
    } catch (e) {
        return next();   // 開關讀不到時照常顯示網站，不要整站壞掉
    }
}

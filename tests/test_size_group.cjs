// 同款不同容量比價 (2026-12-07): a 1.25 L bottle, 10 / 24 / 30 cans of the same drink compared per 100 mL
//   node tests/test_size_group.cjs
// Loads the real page code (static/compare.js + app.js) with made-up products and checks:
//  - only the same brand AND the same flavour are compared (Coke Classic never meets Coke Zero or Diet);
//  - the cheapest per 100 mL is found, and a pack whose count is not clear is left out (no wrong figure);
//  - "2 for $4.50" counts as $2.25 each.
const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..');
const stub = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : stub), apply: () => stub, construct: () => stub });
const ctx = { console, setTimeout, clearTimeout, URLSearchParams, Date, Math, JSON, Intl, Promise,
    document: stub, navigator: stub, localStorage: stub, sessionStorage: stub, history: stub, fetch: () => Promise.reject(new Error('no network')),
    location: { search: '', hostname: 'localhost', pathname: '/', href: 'http://localhost/' } };
ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
ctx.addEventListener = () => {}; ctx.matchMedia = () => ({ matches: false, addEventListener() {} }); ctx.innerWidth = 1200;
vm.createContext(ctx);
for (const f of ['i18n.js', 'category-rules.js', 'compare.js', 'app.js']) {
    try { vm.runInContext(fs.readFileSync(path.join(ROOT, 'static', f), 'utf8'), ctx, { filename: f }); }
    catch (e) { if (f !== 'app.js') throw e; /* page start-up code needs a real browser; the functions are defined by then */ }
}
const P = (store, title, price, price_display, unit_price, was_price) => ({ store, title, price, price_display, unit_price, was_price, category: 'drinks', period: 'current' });
const bottle = P('Coles', 'Coca-Cola Classic Soft Drink Bottle 1.25L', 4.5, '2 for $4.50', '$2.88/ 1L', 7.2);
const bottleW = P('Woolworths', 'Coca-Cola Classic Soft Drink Bottle 1.25L', 4.5, '2 for $4.50', '$2.88 / 1L', 7.2);
const c30 = P('Woolworths', 'Coca-Cola Classic Soft Drink Cans 375mL x 30 pack', 32, '$32.00 ea', '$2.84 / 1L');
const c24 = P('Woolworths', 'Coca-Cola Classic Soft Drink Cans 375mL x 24 pack', 27, '$27.00 ea', '$3.00 / 1L');
const c10 = P('Coles', 'Coca-Cola Classic Soft Drink Multipack Cans 375ml 10 Pack', 11.5, '$11.50', '$3.07/ 1L');
const nocount = P('Coles', 'Coca-Cola Classic Soft Drink Multipack Cans 375ml', 11.5, '$11.50', '$3.07/ 1L');
const zero = P('Woolworths', 'Coca-Cola Zero Sugar Soft Drink Cans 375mL x 24 pack', 18, '$18.00 ea', '$2.00 / 1L');
const diet = P('Woolworths', 'Coca-Cola Diet Soft Drink Cans 375mL x 30 pack', 24, '$24.00 ea', '$2.13 / 1L');
const dietB = P('Coles', 'Coca-Cola Diet Soft Drink Bottle 1.25L', 4.5, '2 for $4.50', '$2.88/ 1L', 7.2);
const tetra = P('Coles', 'Golden Circle Tetra Drink Apple 6 Pack 1.5L', 4.25, '$4.25', '$2.83/ 1L');
const tetra2 = P('Coles', 'Golden Circle Tetra Drink Apple 1L', 3, '$3.00', '$3.00/ 1L');
const beer = P('Woolworths', 'Asahi Super Dry Lager Cans 500mL x 6 pack', 27, '$27.00 ea', '$54.00 / 1L');   // the shop priced ONE can
const beer24 = P('Woolworths', 'Asahi Super Dry Lager Bottles 330mL x 24 case', 60, '$60.00 ea', '$181.82 / 1L');
beer.category = beer24.category = 'liquor';
const all = [bottle, bottleW, c30, c24, c10, nocount, zero, diet, dietB, tetra, tetra2, beer, beer24];
vm.runInContext('staticSpecials = __s', Object.assign(ctx, { __s: all }));
const g = it => ctx.sizeGroupOf(it);
const near = (a, b) => Math.abs(a - b) < 0.006;
const checks = [
    ['classic: 1.25L bottle (2 for $4.50) is the cheapest per 100mL', !!g(c24) && g(c24).best.title === bottle.title && near(g(c24).low, 0.18)],
    ['classic: the bottle card says it is the best', !!g(bottle) && g(bottle).isBest && g(bottleW).isBest],
    ['classic: the 24 pack is not the best', !!g(c24) && !g(c24).isBest && near(g(c24).me.per100, 0.30)],
    ['classic: 30 pack ($0.28) cheaper than 24 pack ($0.30)', near(ctx.sizeInfoOf(c30).per100, 0.28) && ctx.sizeInfoOf(c30).per100 < ctx.sizeInfoOf(c24).per100],
    ['classic group has bottles, 30, 24, 10 cans only', g(c24).rows.length === 5],
    ['Coke Zero never in the classic group', !g(c24).rows.includes(zero) && !g(zero)],
    ['Diet compared only with Diet', !!g(diet) && g(diet).rows.length === 2 && g(diet).rows.includes(dietB) && !g(diet).rows.includes(c30)],
    ['a multipack without a count is left out', ctx.sizeInfoOf(nocount) === null],
    ['"6 Pack 1.5L" that the shop prices as 1.5 L in all is left out', ctx.sizeInfoOf(tetra) === null],
    ['"500mL x 6" priced per one can by the shop still reads 6 cans', !!ctx.sizeInfoOf(beer) && near(ctx.sizeInfoOf(beer).per100, 0.90)],
    ['beer: 24 bottles cheaper per 100mL than 6 cans', !!g(beer) && g(beer).best === beer24],
];
const bad = checks.filter(c => !c[1]);
console.log(`${checks.length - bad.length}/${checks.length} size-compare checks passed`);
bad.forEach(c => console.log('  WRONG: ' + c[0]));
process.exit(bad.length ? 1 : 0);

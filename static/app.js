// State
// 網址加 ?lang=en|ja|ko|zh 可直接指定語言並記住（從平台其他網站點過來時會帶上，選一次語言各站都一樣）
function urlLang() { try { const l = new URLSearchParams(location.search).get('lang'); if (!/^(zh|en|ja|ko)$/.test(l || '')) return ''; safeStore.setItem('lang', l); return l; } catch (e) { return ''; } }
var currentLang = urlLang() || (typeof window !== 'undefined' && window.currentLang) || safeStore.getItem('lang') || 'zh';
let currentPeriod = 'current'; // 'current' or 'next'
let currentStore = 'All';
let currentCategory = 'all';
let currentSearch = '';
let searchTimeout = null;
let isUpdating = false;
let globalStats = null;
let isStaticMode = false;
let staticSpecials = [];
let staticRegular = [];      // Woolworths regular prices, only for the price compare (regularPrices)
let weekRoll = null;          // set when the page moved next week's specials into this week itself (rollWeek)
let regularLists = null;     // the full Woolworths / Coles regular price lists, loaded only for the regular-price tab or a search (ensureRegularList)
const DEFAULT_FALLBACK_IMG = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 300' width='300' height='300'%3E%3Crect width='300' height='300' fill='%23f8fafc'/%3E%3Cpath d='M100 110 h100 v12 h-100 z M90 135 h120 v90 c0 10 -8 18 -18 18 h-84 c-10 0 -18 -8 -18 -18 z' fill='%23e2e8f0'/%3E%3Cpath d='M130 110 v-20 c0 -11 9 -20 20 -20 s20 9 20 20 v20' fill='none' stroke='%2394a3b8' stroke-width='8' stroke-linecap='round'/%3E%3Ctext x='150' y='270' font-family='system-ui, -apple-system, sans-serif' font-size='13' font-weight='600' fill='%2394a3b8' text-anchor='middle'%3EAU Specials%3C/text%3E%3C/svg%3E";

// Categories definition (Aligned with Australian Supermarket Departments)
const CATEGORY_KEYS = [
    'all',
    'produce',
    'meat',
    'seafood',
    'dairy_eggs',
    'bakery',
    'frozen',
    'pantry',
    'snacks',
    'drinks',
    'liquor',
    'health_vitamins',
    'household',
    'pet'
];

// Scroll & Back to Top Management
function initScrollListeners() {
    const backToTopBtn = document.getElementById('backToTopBtn');
    if (!backToTopBtn) return;

    const siteHeader = document.getElementById('siteHeader');
    window.addEventListener('scroll', () => {
        if (siteHeader) siteHeader.classList.toggle('is-scrolled', window.scrollY > 8);
        if (window.scrollY > 300) {
            backToTopBtn.classList.remove('translate-y-16', 'opacity-0', 'pointer-events-none');
            backToTopBtn.classList.add('translate-y-0', 'opacity-100', 'pointer-events-auto');
        } else {
            backToTopBtn.classList.add('translate-y-16', 'opacity-0', 'pointer-events-none');
            backToTopBtn.classList.remove('translate-y-0', 'opacity-100', 'pointer-events-auto');
        }
    }, { passive: true });
}

function scrollToTop() {
    window.scrollTo({
        top: 0,
        behavior: 'smooth'
    });
}

// Language Management
function initLanguage() {
    currentLang = urlLang() || safeStore.getItem('lang') || 'zh';
    applyLanguage(currentLang);
}

function setLanguage(lang) {
    if (currentLang === lang) return;
    currentLang = lang;
    safeStore.setItem('lang', lang);
    applyLanguage(lang);
    renderCategoryBar();
    updateStatsDisplay();
    renderAnnouncement();
    renderProductsCurrent();
    loadShoppingList();
    if (currentModalItem) {
        openProductModal(currentModalItem);
    }
}

function applyLanguage(lang) {
    // Update language switcher active styles
    document.querySelectorAll('.lang-btn').forEach(btn => {
        btn.classList.toggle('is-active', btn.dataset.lang === lang);
    });
    const langSelect = document.getElementById('langSelect');
    if (langSelect) langSelect.value = lang;
    const langPill = document.getElementById('langPillText');
    if (langPill) langPill.textContent = ({ zh: '中文', en: 'EN', ja: '日本語', ko: '한국어' })[lang] || lang;
    document.documentElement.lang = ({ zh: 'zh-TW', en: 'en', ja: 'ja', ko: 'ko' })[lang] || 'zh-TW';

    // Update text content of all elements with data-i18n
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.dataset.i18n;
        const text = t(key);
        el.textContent = el.hasAttribute('data-strip-colon') ? String(text).replace(/[:：]\s*$/, '') : text;
    });
    // Labels read out by screen readers (icon-only buttons) follow the language too
    document.querySelectorAll('[data-i18n-aria]').forEach(el => el.setAttribute('aria-label', t(el.dataset.i18nAria)));

    // Update placeholders
    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        // 手機窄畫面用短版提示字，不會被切成「…(e.g. milk, eggs」
        searchInput.placeholder = t(window.innerWidth < 520 ? 'search_placeholder_short' : 'search_placeholder');
    }
    const emailInput = document.getElementById('shoppingEmailInput');
    if (emailInput) {
        emailInput.placeholder = t('email_placeholder');
    }

    // Update dynamic tooltips & period badges
    const backToTopBtn = document.getElementById('backToTopBtn');
    if (backToTopBtn) {
        backToTopBtn.title = t('back_to_top');
    }
    const drawerClearBtn = document.querySelector('button[onclick="clearShoppingList()"]');
    if (drawerClearBtn) {
        drawerClearBtn.title = t('clear_manifest');
    }

    updatePeriodBadges();
    renderSearchSuggestions();
    try { renderFavPanel(); renderFavSearchButton(); } catch (e) {}
    renderRegionSelect();
}

function updatePeriodBadges() {
    const key = currentPeriod === 'current' ? 'current_cycle' : 'next_cycle';
    const headerBadge = document.getElementById('headerPeriodBadge');
    if (headerBadge) {
        headerBadge.textContent = t(key);
    }
    const periodIndicator = document.getElementById('periodIndicatorBadge');
    if (periodIndicator) {
        const activeInfo = globalStats ? (currentPeriod === 'current' ? globalStats.current : globalStats.next) : null;
        const activeRangeText = (activeInfo && activeInfo.date_range) ? activeInfo.date_range : '';
        periodIndicator.textContent = activeRangeText ? `${t(key)} (${activeRangeText})` : t(key);
    }
}

const CATEGORY_STYLES = {
    'all': {
        emoji: '✨',
        iconBg: 'bg-emerald-50 dark:bg-emerald-950/80 border-emerald-200/80 dark:border-emerald-800/80 text-emerald-700 dark:text-emerald-300'
    },
    'produce': {
        emoji: '🥦',
        iconBg: 'bg-emerald-50 dark:bg-emerald-950/80 border-emerald-200/80 dark:border-emerald-800/80 text-emerald-700 dark:text-emerald-300'
    },
    'meat': {
        emoji: '🥩',
        iconBg: 'bg-rose-50 dark:bg-rose-950/80 border-rose-200/80 dark:border-rose-800/80 text-rose-700 dark:text-rose-300'
    },
    'seafood': {
        emoji: '🦐',
        iconBg: 'bg-cyan-50 dark:bg-cyan-950/80 border-cyan-200/80 dark:border-cyan-800/80 text-cyan-700 dark:text-cyan-300'
    },
    'dairy_eggs': {
        emoji: '🥛',
        iconBg: 'bg-amber-50 dark:bg-amber-950/80 border-amber-200/80 dark:border-amber-800/80 text-amber-700 dark:text-amber-300'
    },
    'bakery': {
        emoji: '🥖',
        iconBg: 'bg-amber-50 dark:bg-amber-950/80 border-amber-200/80 dark:border-amber-800/80 text-amber-800 dark:text-amber-300'
    },
    'frozen': {
        emoji: '🧊',
        iconBg: 'bg-blue-50 dark:bg-blue-950/80 border-blue-200/80 dark:border-blue-800/80 text-blue-700 dark:text-blue-300'
    },
    'pantry': {
        emoji: '🍚',
        iconBg: 'bg-orange-50 dark:bg-orange-950/80 border-orange-200/80 dark:border-orange-800/80 text-orange-700 dark:text-orange-300'
    },
    'snacks': {
        emoji: '🍪',
        iconBg: 'bg-purple-50 dark:bg-purple-950/80 border-purple-200/80 dark:border-purple-800/80 text-purple-700 dark:text-purple-300'
    },
    'drinks': {
        emoji: '🥤',
        iconBg: 'bg-teal-50 dark:bg-teal-950/80 border-teal-200/80 dark:border-teal-800/80 text-teal-700 dark:text-teal-300'
    },
    'liquor': {
        emoji: '🍺',
        iconBg: 'bg-yellow-50 dark:bg-yellow-950/80 border-yellow-200/80 dark:border-yellow-800/80 text-yellow-800 dark:text-yellow-300'
    },
    'health_vitamins': {
        emoji: '🧴',
        iconBg: 'bg-pink-50 dark:bg-pink-950/80 border-pink-200/80 dark:border-pink-800/80 text-pink-700 dark:text-pink-300'
    },
    'household': {
        emoji: '🧺',
        iconBg: 'bg-indigo-50 dark:bg-indigo-950/80 border-indigo-200/80 dark:border-indigo-800/80 text-indigo-700 dark:text-indigo-300'
    },
    'pet': {
        emoji: '🐾',
        iconBg: 'bg-lime-50 dark:bg-lime-950/80 border-lime-200/80 dark:border-lime-800/80 text-lime-800 dark:text-lime-300'
    },
    // Tags (one per product, see category-rules.js). The emoji only shows if a drawn icon is missing.
    'sub_icecream': { emoji: '🍦' }, 'sub_chocolate': { emoji: '🍫' }, 'sub_chips': { emoji: '🥔' },
    'sub_coffee': { emoji: '☕' }, 'sub_noodles': { emoji: '🍜' }, 'sub_quickmeals': { emoji: '🍛' },
    'sub_soda': { emoji: '🫧' }, 'sub_laundry': { emoji: '🧼' }, 'sub_vitamins': { emoji: '💊' },
    'sub_pasta': { emoji: '🍝' }, 'sub_frozen': { emoji: '🧊' }, 'sub_biscuits': { emoji: '🍪' },
    'sub_lollies': { emoji: '🍬' }, 'sub_snacks': { emoji: '🥜' }, 'sub_tea': { emoji: '🍵' },
    'sub_energy': { emoji: '⚡' }, 'sub_drinks': { emoji: '🧃' }, 'sub_milk': { emoji: '🥛' },
    'sub_dairy': { emoji: '🧀' }, 'sub_rice': { emoji: '🍚' }, 'sub_pantry': { emoji: '🧂' },
    'sub_canned': { emoji: '🥫' }, 'sub_breakfast': { emoji: '🥣' }, 'sub_cleaning': { emoji: '🧽' },
    'sub_paper': { emoji: '🧻' }, 'sub_mobile': { emoji: '📱' }, 'sub_home': { emoji: '🏠' },
    'sub_hair': { emoji: '💇' }, 'sub_body': { emoji: '🛁' }, 'sub_oral': { emoji: '🪥' },
    'sub_skincare': { emoji: '🧴' }, 'sub_makeup': { emoji: '💄' }, 'sub_feminine': { emoji: '🌸' },
    'sub_baby': { emoji: '🍼' }
};
// Every product has exactly ONE tag (category-rules.js: tagOf), so nothing is listed twice.
// What the product card shows as its category: "汽水" for a cola rather than "飲料"
function displayCategoryKey(it) {
    return tagOf(it);
}
// cat = 'all' | a browse group ('g_drinks') | a tag ('sub_soda', 'meat'…)
function itemInCategory(it, cat) {
    if (!cat || cat === 'all') return true;
    if (cat.startsWith('g_')) return TAG_GROUP_OF[tagOf(it)] === cat;
    if (TAG_GROUP_OF[cat]) return tagOf(it) === cat;
    return it.category === cat;          // a plain department key (old links)
}
// The group whose tags are shown on the second row ('' = all tags)
function activeGroupKey() {
    if (!currentCategory || currentCategory === 'all') return '';
    if (currentCategory.startsWith('g_')) return currentCategory;
    return TAG_GROUP_OF[currentCategory] || '';
}

function getCleanCategoryLabel(catKey) {
    const raw = getCategoryName(catKey);
    return raw.replace(/^[\p{Emoji}\p{Extended_Pictographic}‍️\s]+/u, '').trim() || raw;
}

// Category menu, two levels:
//   row 1 = browse groups (全部 / 快速料理 / 零食甜點 / 飲料 / 生鮮冷藏 / 料理食材 / 居家日用 / 個人保養 / 寵物)
//   row 2 = the tags of the chosen group (every tag when 全部 is chosen)
function renderCategoryBar() {
    const bar = document.getElementById('categoryBar');
    const groupsEl = document.getElementById('categoryGroups');
    if (!bar) return;
    const group = activeGroupKey();

    if (groupsEl) {
        groupsEl.innerHTML = '';
        ['all', ...TAG_GROUPS.map(g => g.key)].forEach(k => {
            const btn = document.createElement('button');
            btn.type = 'button';
            const isActive = k === 'all' ? !group : k === group;
            btn.className = 'cat-group' + (isActive ? ' is-active' : '');
            btn.dataset.group = k;
            btn.textContent = getCleanCategoryLabel(k);
            btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
            btn.onclick = () => selectCategory(k);
            groupsEl.appendChild(btn);
        });
    }

    const renderBtnContent = (btn, catKey, isActive) => {
        const style = CATEGORY_STYLES[catKey] || { emoji: '🏷️' };
        const label = getCleanCategoryLabel(catKey);
        const icon = (typeof CATEGORY_ICONS !== 'undefined' && CATEGORY_ICONS[catKey])
            ? `<span class="chip-icon chip-svg" aria-hidden="true">${CATEGORY_ICONS[catKey]}</span>`
            : `<span class="chip-icon ${style.iconBg || ''}" aria-hidden="true">${style.emoji}</span>`;
        btn.innerHTML = `${icon}<span>${label}</span>`;
        btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    };

    // Every tag: two rows that scroll sideways. The grid fills column by column, so interleave the
    // two halves (groups in order: quick meals and snacks first). One group: its few tags on one row.
    let keys;
    if (group) {
        keys = (TAG_GROUPS.find(g => g.key === group) || { tags: [] }).tags;
    } else {
        const tags = TAG_GROUPS.flatMap(g => g.tags);
        const half = Math.ceil(tags.length / 2);
        keys = [];
        for (let i = 0; i < half; i++) {
            keys.push(tags[i]);
            if (tags[half + i]) keys.push(tags[half + i]);
        }
    }
    bar.classList.toggle('is-single', !!group);
    bar.hidden = !!group && keys.length <= 1;     // 寵物 has one tag: the group row says it all
    bar.innerHTML = '';
    keys.forEach(catKey => {
        const btn = document.createElement('button');
        btn.type = 'button';
        const isActive = currentCategory === catKey;
        btn.dataset.cat = catKey;
        btn.className = isActive ? 'chip is-active' : 'chip';
        renderBtnContent(btn, catKey, isActive);
        // tapping the chosen tag again goes back to its whole group
        btn.onclick = () => selectCategory(isActive ? (TAG_GROUP_OF[catKey] || 'all') : catKey);
        bar.appendChild(btn);
    });
    if (typeof updateCategoryArrows === 'function') setTimeout(updateCategoryArrows, 0);
}

function selectCategory(catKey) {
    currentCategory = catKey;
    renderCategoryBar();

    // Smooth scroll the categoryBar HORIZONTALLY only - NEVER scroll the page window!
    const bar = document.getElementById('categoryBar');
    const groupsEl = document.getElementById('categoryGroups');
    const activeGroup = groupsEl && groupsEl.querySelector('.cat-group.is-active');
    if (activeGroup) groupsEl.scrollTo({ left: activeGroup.offsetLeft - (groupsEl.clientWidth / 2) + (activeGroup.clientWidth / 2), behavior: 'smooth' });
    if (bar) {
        const activeBtn = bar.querySelector(`[data-cat="${catKey}"]`);
        if (!activeBtn) bar.scrollTo({ left: 0 });
        if (activeBtn) {
            const scrollLeft = activeBtn.offsetLeft - (bar.clientWidth / 2) + (activeBtn.clientWidth / 2);
            bar.scrollTo({ left: scrollLeft, behavior: 'smooth' });
        }
    }

    loadSpecials();
}

// ---------- Category row arrows ----------
function updateCategoryArrows() {
    const bar = document.getElementById('categoryBar');
    const prev = document.getElementById('catPrev');
    const next = document.getElementById('catNext');
    if (!bar || !prev || !next) return;
    const max = bar.scrollWidth - bar.clientWidth;
    prev.classList.toggle('is-hidden', bar.scrollLeft <= 4);
    next.classList.toggle('is-hidden', bar.scrollLeft >= max - 4 || max <= 4);
}

function scrollCategories(dir) {
    const bar = document.getElementById('categoryBar');
    if (!bar) return;
    bar.scrollBy({ left: dir * Math.max(160, bar.clientWidth * 0.7), behavior: 'smooth' });
}

function initCategoryArrows() {
    const bar = document.getElementById('categoryBar');
    if (!bar) return;
    bar.addEventListener('scroll', updateCategoryArrows, { passive: true });
    window.addEventListener('resize', updateCategoryArrows, { passive: true });
    updateCategoryArrows();
    // One gentle peek on first load so people notice the row can be swiped
    try {
        if (!sessionStorage.getItem('catPeek') && bar.scrollWidth > bar.clientWidth + 8) {
            sessionStorage.setItem('catPeek', '1');
            setTimeout(() => {
                bar.scrollTo({ left: 70, behavior: 'smooth' });
                setTimeout(() => bar.scrollTo({ left: 0, behavior: 'smooth' }), 650);
            }, 900);
        }
    } catch (e) {}
}

// Theme: set before the page shows by the script in index.html (ozwh-theme, otherwise the device setting).
// Clears the dark-mode choice older versions saved, so it never comes back.
function initTheme() {
    try { localStorage.removeItem('theme'); localStorage.removeItem('themeChoice'); } catch (e) {}
}

// Toast notification
function showToast(message, icon = 'fa-circle-check', isError = false) {
    const toast = document.getElementById('toast');
    const toastMsg = document.getElementById('toastMessage');
    const toastIcon = document.getElementById('toastIcon');

    toastMsg.textContent = message;
    toastIcon.className = `fa-solid ${icon} ${isError ? 'text-rose-400' : 'text-emerald-400 dark:text-emerald-500'}`;
    
    toast.classList.remove('hidden');
    toast.classList.add('flex');
    toast.setAttribute('role', 'status');

    clearTimeout(showToast._timer);           // a new message always gets its full time on screen
    showToast._timer = setTimeout(() => {
        toast.classList.add('hidden');
        toast.classList.remove('flex');
    }, 2500);
}

// Client-side Multilingual Dictionary for Cloudflare Pages Static Mode
// ---------------- Multilingual smart search ----------------
// Each group: every term (Chinese / Japanese / Korean / English / common variants) finds the same products.
// "en" = English words matched against the product's English name (word start, so "rice" won't match "price").
const SEARCH_SYNONYMS = [
    { terms: ['米', '白米', '大米', '米飯', 'お米', 'ご飯', '쌀', '밥', 'rice'], en: ['rice'], not: ['玉米'], cat: ['pantry', 'snacks', 'frozen'], onlyCat: true },
    { terms: ['麵', '麵條', '面条', '義大利麵', '意大利面', 'パスタ', '파스타', 'pasta', 'spaghetti'], en: ['pasta', 'spaghetti', 'penne', 'fettuccine', 'noodle'], cat: ['pantry', 'frozen'], onlyCat: true },
    { terms: ['泡麵', '泡面', '即食麵', '方便麵', '拉麵', 'ラーメン', '라면', 'noodles', 'ramen'], en: ['noodle', 'ramen', 'mi goreng'], cat: ['pantry', 'frozen'], rel: ['indomie', 'shin', 'nongshim', 'fantastic', 'cup noodle*', 'udon', 'pho', 'laksa', 'samyang', 'nissin', 'mama', 'trident'], relZh: ['杯麵', '烏龍麵', '拉麵', '湯麵', '炒麵'], relCat: ['pantry', 'frozen'], onlyCat: true },
    { terms: ['洋芋片', '薯片', '馬鈴薯片', 'ポテトチップス', 'ポテチ', '감자칩', 'chips', 'crisps'], en: ['potato chips', 'potato crisps', 'chips', 'crisps', 'pringles'], not: ['squid chips', 'chocolate chips', 'choc chips'], cat: ['snacks', 'frozen'], rel: ['corn chips', 'tortilla', 'doritos', 'twisties', 'cheezels', 'burger rings', 'smith*', 'kettle', 'thins', 'red rock deli', 'grain waves', 'grainwaves', 'sunbites', 'popcorners', 'nacho', "cc's", 'samboy', 'jumpy', 'vege chips', 'rice crackers', 'popcorn', 'pretzel*', 'shapes', 'cheese snacks'], relZh: ['玉米片', '玉米脆片', '爆米花', '米餅', '脆片'], relCat: ['snacks'], onlyCat: true },
    { terms: ['餅乾', '饼干', '曲奇', 'ビスケット', 'クッキー', '비스킷', '쿠키', 'biscuit', 'cookie'], en: ['biscuit', 'cookie', 'cracker', 'tim tam', 'oreo'], cat: ['snacks', 'bakery'], rel: ['cracker*', 'shapes', 'wafer*', 'crispbread*', 'rice cakes', 'tim tam', 'scotch finger', 'arnott*', 'mcvitie*', 'oreo', 'kingston', 'monte carlo', 'shortbread'], relZh: ['薄餅', '脆餅', '威化'], relCat: ['snacks', 'bakery'], onlyCat: true },
    { terms: ['巧克力', '朱古力', 'チョコ', 'チョコレート', '초콜릿', 'chocolate'], en: ['chocolate', 'cadbury', 'lindt', 'kitkat'], cat: ['snacks', 'drinks', 'frozen', 'bakery', 'dairy_eggs'], rel: ['m&m*', 'maltesers', 'snickers', 'mars', 'twix', 'kinder', 'ferrero', 'toblerone', 'freddo', 'caramilk', 'cherry ripe', 'crunchie', 'picnic', 'kit kat', 'aero', 'milky way', 'whittaker*', 'moser roth', 'nutella'], relZh: ['可可', '松露', '金莎'], relCat: ['snacks'], onlyCat: true },
    { terms: ['糖果', '軟糖', '糖', 'キャンディ', 'グミ', '사탕', '젤리', 'lollies', 'candy'], en: ['lollies', 'lolly', 'candy', 'gummy', 'jelly'], cat: ['snacks'], rel: ["allen's", 'natural confectionery', 'skittles', 'mentos', 'chupa', 'marshmallow*', 'licorice', 'liquorice', 'jelly beans', 'sour straps', 'warheads', 'mints', 'gum', 'pascall', 'starburst', 'fruit pastilles'], relZh: ['棉花糖', '口香糖', '薄荷糖', '甘草'], relCat: ['snacks'], onlyCat: true },
    { terms: ['牛奶', '鮮奶', '奶', '牛乳', 'ミルク', '우유', 'milk'], en: ['milk'], not: ['milk chocolate', 'milk choc', 'milk bottles', 'milk thistle', 'dairy milk', 'デーリーミルク', 'ミルクシスル', '데어리 밀크', '밀크 시슬', '奶薊', '牛奶巧克力', 'ミルクチョコ', '밀크 초콜릿', '밀크초콜릿'], cat: ['dairy_eggs', 'drinks', 'pantry'], rel: ['up&go', 'up & go', 'a2', 'oak', 'norco', 'devondale', 'barista milk', 'oat', 'almond', 'soy', 'lactose free'], relZh: ['調味乳', '燕麥奶', '杏仁奶', '豆漿', '保久乳'], relCat: ['dairy_eggs', 'drinks'], onlyCat: true },
    { terms: ['優格', '優酪乳', '酸奶', '酸乳', 'ヨーグルト', '요거트', '요구르트', 'yoghurt', 'yogurt'], en: ['yoghurt', 'yogurt'], cat: ['dairy_eggs', 'frozen', 'snacks'], rel: ['chobani', 'yoplait', 'danone', 'jalna', 'gippsland', 'yopro', 'vaalia', 'activia', 'farmers union', 'yakult'], relZh: ['乳酸', '養樂多'], relCat: ['dairy_eggs'], onlyCat: true },
    { terms: ['起司', '乳酪', '芝士', '奶酪', 'チーズ', '치즈', 'cheese'], en: ['cheese', 'cheddar', 'brie', 'camembert', 'mozzarella', 'parmesan', 'feta', 'haloumi'], cat: ['dairy_eggs', 'snacks', 'frozen'], rel: ['babybel', 'bega', 'mainland', 'perfect italiano', 'kraft', 'cream cheese', 'philadelphia', 'tasmanian heritage', 'south cape', 'castello', 'ricotta'], relZh: ['奶油乳酪', '乳酪'], relCat: ['dairy_eggs'], onlyCat: true },
    { terms: ['奶油', '牛油', '黃油', 'バター', '버터', 'butter'], en: ['butter'], not: ['butter chicken', 'peanut butter', 'garlic butter', 'herb butter', 'steak & butter', '奶油雞', 'バターチキン', '버터 치킨', '버터치킨', '花生醬', '奶油乳酪', '酸奶油', 'cream cheese', 'sour cream'], cat: ['dairy_eggs', 'pantry'], onlyCat: true },
    { terms: ['蛋', '雞蛋', '鸡蛋', '卵', 'たまご', '玉子', '계란', '달걀', 'egg', 'eggs'], en: ['egg'], not: ['雞蛋花', '蛋白', '蛋糕'], cat: ['dairy_eggs'], onlyCat: true },
    { terms: ['雞肉', '雞', '鸡肉', '鶏肉', 'チキン', '닭고기', '닭', '치킨', 'chicken'], en: ['chicken'], cat: ['meat', 'frozen'], rel: ['nugget*', 'tender*', 'schnitzel', 'kiev', 'wings', 'drumstick*', 'thigh*', 'breast', 'ingham*', 'steggles', 'lilydale'], relZh: ['雞塊', '雞翅', '雞腿', '雞排'], relCat: ['meat', 'frozen'], onlyCat: true },
    { terms: ['牛肉', '牛排', 'ビーフ', 'ステーキ', '소고기', '스테이크', 'beef', 'steak'], en: ['beef', 'steak', 'mince', 'brisket'], cat: ['meat', 'frozen'], onlyCat: true },
    { terms: ['豬肉', '猪肉', '豚肉', 'ポーク', '돼지고기', 'pork'], en: ['pork'], cat: ['meat', 'frozen'], onlyCat: true },
    { terms: ['培根', 'ベーコン', '베이컨', 'bacon'], en: ['bacon'], cat: ['meat'], onlyCat: true },
    { terms: ['火腿', 'ハム', '햄', 'ham'], en: ['ham'], cat: ['meat'], onlyCat: true },
    { terms: ['香腸', '热狗', '熱狗', 'ソーセージ', '소시지', 'sausage'], en: ['sausage', 'frank', 'kransky', 'chorizo'], cat: ['meat', 'frozen'], onlyCat: true },
    { terms: ['羊肉', 'ラム', '양고기', 'lamb'], en: ['lamb'], cat: ['meat', 'frozen'], onlyCat: true },
    { terms: ['魚', '鱼', '魚肉', '魚片', 'さかな', '생선', 'fish'], en: ['fish', 'salmon', 'tuna', 'barramundi', 'basa', 'cod'], cat: ['seafood', 'frozen', 'pantry'], onlyCat: true },
    { terms: ['鮭魚', '三文魚', '三文鱼', 'サーモン', '연어', 'salmon'], en: ['salmon'], cat: ['seafood', 'frozen', 'pantry'], onlyCat: true },
    { terms: ['鮪魚', '金槍魚', 'ツナ', '참치', 'tuna'], en: ['tuna'], cat: ['seafood', 'pantry'], onlyCat: true },
    { terms: ['蝦', '虾', '蝦子', 'えび', 'エビ', '새우', 'prawn', 'shrimp'], en: ['prawn', 'shrimp'], cat: ['seafood', 'frozen'], onlyCat: true },
    { terms: ['水果', 'フルーツ', '과일', 'fruit'], en: ['fruit', 'apple', 'banana', 'berries', 'grape', 'mandarin', 'orange'], cat: ['produce'], onlyCat: true },
    { terms: ['蘋果', '苹果', 'りんご', '사과', 'apple'], en: ['apple'], cat: ['produce'], onlyCat: true },
    { terms: ['香蕉', 'バナナ', '바나나', 'banana'], en: ['banana'], cat: ['produce'], onlyCat: true },
    { terms: ['草莓', 'いちご', '딸기', 'strawberry'], en: ['strawberr*'], cat: ['produce'], onlyCat: true },
    { terms: ['藍莓', 'ブルーベリー', '블루베리', 'blueberry'], en: ['blueberr*'], cat: ['produce'], onlyCat: true },
    { terms: ['蔬菜', '青菜', '野菜', '채소', '야채', 'vegetable'], en: ['vegetable', 'veggie', 'salad', 'broccoli', 'carrot', 'potato', 'tomato', 'cucumber'], cat: ['produce', 'frozen'], onlyCat: true },
    { terms: ['沙拉', '生菜', 'サラダ', '샐러드', 'salad'], en: ['salad', 'lettuce', 'coleslaw'], cat: ['produce', 'dairy_eggs'], onlyCat: true },
    { terms: ['番茄', '西紅柿', 'トマト', '토마토', 'tomato'], en: ['tomato'], cat: ['produce', 'pantry'], onlyCat: true },
    { terms: ['馬鈴薯', '土豆', 'じゃがいも', '감자', 'potato'], en: ['potato'], cat: ['produce', 'frozen'], onlyCat: true },
    { terms: ['酪梨', '牛油果', 'アボカド', '아보카도', 'avocado'], en: ['avocado'], cat: ['produce'], onlyCat: true },
    { terms: ['麵包', '面包', '吐司', 'パン', '食パン', '빵', '식빵', 'bread'], en: ['bread', 'bread rolls', 'hot dog rolls', 'burger buns', 'buns', 'bagel', 'sourdough', 'english muffins', 'crumpets', 'brioche', 'baguette', 'pane di casa', 'wraps', 'tear & share', 'garlic bread', 'loaf'], not: ['麵包粉', 'パン粉', '빵가루', 'breadcrumbs', 'crumbed'], cat: ['bakery', 'frozen'], onlyCat: true },
    { terms: ['蛋糕', '甜點', 'ケーキ', '케이크', 'cake'], en: ['cake', 'brownie', 'donut', 'dessert', 'pudding'], cat: ['bakery', 'frozen'], onlyCat: true },
    { terms: ['咖啡', 'コーヒー', '커피', 'coffee'], en: ['coffee', 'espresso', 'latte', 'cappuccino', 'nescafe', 'moccona'], cat: ['drinks'], rel: ['iced coffee', 'dare', 'pods', 'capsule*', 'nespresso', 'vittoria', 'lavazza', "jed's", 'cold brew', 'mocha', 'barista'], relZh: ['膠囊', '拿鐵', '摩卡', '冰咖啡'], relCat: ['drinks'], onlyCat: true },
    { terms: ['茶', '茶包', 'お茶', '紅茶', '차', 'tea'], en: ['tea'], cat: ['drinks'], onlyCat: true },
    { terms: ['果汁', 'ジュース', '주스', 'juice'], en: ['juice'], cat: ['drinks'], rel: ['nudie', 'golden circle', 'cordial', 'daily juice', 'sunraysia', 'mother earth', 'smoothie', 'nectar', 'v8'], relZh: ['果昔'], relCat: ['drinks'], onlyCat: true },
    { terms: ['可樂', '可乐', '可口可樂', 'コーラ', 'コカコーラ', '콜라', '코카콜라', 'coke', 'cola', 'coca cola', 'coca-cola', 'pepsi'], en: ['coca-cola', 'coca cola', 'coke', 'cola', 'pepsi'], cat: ['drinks'], onlyCat: true },
    { terms: ['汽水', '碳酸飲料', 'ソーダ', '탄산', 'soda', 'soft drink'], en: ['soft drink', 'cola', 'coke', 'pepsi', 'sprite', 'fanta', 'solo', 'schweppes'], cat: ['drinks'], rel: ['kirks', 'bundaberg', 'pepsi max', 'mountain dew', 'lemonade', 'ginger beer', 'mixer*', 'tonic', 'soda water', 'sparkling', 'kombucha', 'creaming soda', 'lemon squash'], relZh: ['氣泡', '蘇打', '檸檬水', '薑汁'], relCat: ['drinks'], onlyCat: true },
    { terms: ['水', '礦泉水', '矿泉水', 'ミネラルウォーター', '생수', 'water'], en: ['water'], not: ['水果', '汽水', '香水', '水煮', '防水', '卸妝水', '化妝水', '漱口水'], cat: ['drinks'], onlyCat: true },
    { terms: ['啤酒', 'ビール', '맥주', 'beer'], en: ['beer', 'lager', 'ale'], cat: ['liquor'], onlyCat: true },
    { terms: ['葡萄酒', '紅酒', '白酒', 'ワイン', '와인', 'wine'], en: ['wine', 'shiraz', 'sauvignon', 'chardonnay', 'prosecco', 'merlot', 'pinot'], cat: ['liquor'], onlyCat: true },
    { terms: ['冰淇淋', '雪糕', 'アイス', 'アイスクリーム', '아이스크림', 'ice cream'], en: ['ice cream', 'gelato', 'magnum', 'drumstick', 'sorbet'], cat: ['frozen'], rel: ['streets', 'bulla', 'connoisseur', 'peters', 'cornetto', 'paddle pop', 'weis', 'golden gaytime', 'splice', 'frozen dessert', 'sundae'], relZh: ['雪糕', '冰棒', '甜筒', '冰品'], relCat: ['frozen'], onlyCat: true },
    { terms: ['麥片', '燕麥', '早餐穀片', 'シリアル', 'オートミール', '시리얼', '오트밀', 'cereal', 'oats'], en: ['cereal', 'oats', 'muesli', 'granola', 'weet-bix', 'corn flakes'], cat: ['pantry', 'snacks'], onlyCat: true },
    { terms: ['油', '食用油', '橄欖油', 'オイル', '오일', 'oil'], en: ['oil'], not: ['醬油', '奶油', '牛油', '油漬', '髮油', '精油', '魚油', '油性'], cat: ['pantry'], onlyCat: true },
    { terms: ['醬', '醬料', '酱', 'ソース', '소스', 'sauce'], en: ['sauce', 'ketchup', 'mayo', 'dressing', 'pesto', 'relish'], cat: ['pantry'], onlyCat: true },
    { terms: ['醬油', '酱油', 'しょうゆ', '간장', 'soy sauce'], en: ['soy sauce', 'kecap', 'tamari'], cat: ['pantry'], onlyCat: true },
    { terms: ['衛生紙', '卫生纸', '廁紙', 'トイレットペーパー', '화장지', 'toilet paper'], en: ['toilet paper', 'toilet tissue', 'toilet roll', 'quilton', 'sorbent'], cat: ['household'], onlyCat: true },
    { terms: ['廚房紙巾', '纸巾', '紙巾', 'キッチンペーパー', '키친타월', 'paper towel'], en: ['paper towel'], cat: ['household'], onlyCat: true },
    { terms: ['面紙', '面纸', 'ティッシュ', '티슈', 'tissue'], en: ['tissue'], cat: ['household'], onlyCat: true },
    { terms: ['洗衣精', '洗衣粉', '洗衣液', '洗衣球', '洗剤', '세탁세제', 'laundry', 'detergent'], en: ['laundry', 'omo', 'cold power', 'dynamo', 'biozet'], cat: ['household'], rel: ['fabric softener', 'softener', 'fabric rinse', 'laundry sanitiser', 'vanish', 'napisan', 'sard', 'fluffy', 'comfort fabric', 'persil', 'dryer sheets'], relZh: ['柔軟精', '衣物'], relCat: ['household'], onlyCat: true },
    { terms: ['洗碗精', '洗碗錠', '洗潔精', '食器用洗剤', '주방세제', 'dishwashing'], en: ['dishwash', 'finish', 'fairy', 'morning fresh'], cat: ['household'], onlyCat: true },
    { terms: ['洗髮精', '洗发水', 'シャンプー', '샴푸', 'shampoo'], en: ['shampoo'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['潤髮乳', '护发素', 'コンディショナー', '린스', 'conditioner'], en: ['conditioner'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['沐浴乳', '沐浴露', 'ボディソープ', '바디워시', 'body wash'], en: ['body wash', 'shower gel', 'shower'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['牙膏', '歯磨き粉', '치약', 'toothpaste'], en: ['toothpaste'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['牙刷', '歯ブラシ', '칫솔', 'toothbrush'], en: ['toothbrush'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['尿布', '紙尿褲', 'おむつ', '기저귀', 'nappy', 'diaper'], en: ['nappies', 'nappy', 'nappy pants'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['維他命', '维生素', '保健', 'ビタミン', '비타민', 'vitamin'], en: ['vitamin', 'multivitamin', 'supplement', 'magnesium', 'fish oil'], cat: ['health_vitamins'], onlyCat: true },
    { terms: ['狗', '狗糧', '狗食', 'ドッグフード', '강아지', '개', 'dog'], en: ['dog'], not: ['熱狗', 'hot dog'], cat: ['pet'], onlyCat: true },
    { terms: ['貓', '猫', '貓糧', 'キャットフード', '고양이', 'cat'], en: ['cat', 'kitten'], cat: ['pet'], onlyCat: true },
];

const _termIndex = new Map();   // term -> group
SEARCH_SYNONYMS.forEach(g => g.terms.forEach(t => _termIndex.set(t.toLowerCase(), g)));

function normalizeSearchText(text) {
    return String(text || '')
        .normalize('NFKC')               // full-width -> half-width, etc.
        .toLowerCase()
        .replace(/[’`]/g, "'")
        .replace(/\s+/g, ' ')
        .trim();
}

// Everything a product can be found by: its English name + zh/ja/ko names (+ category names, weighted low)
function getSearchHaystack(item) {
    if (item._hay !== undefined) return item._hay;
    let tr = item.translations;
    if (typeof tr === 'string') { try { tr = JSON.parse(tr); } catch (e) { tr = null; } }
    if (!tr && typeof productTranslations === 'object' && productTranslations[item.title]) tr = productTranslations[item.title];
    item._title = normalizeSearchText(item.title);
    item._zh = normalizeSearchText(tr && tr.zh);
    item._hay = normalizeSearchText([item.title, tr && tr.zh, tr && tr.ja, tr && tr.ko].filter(Boolean).join(' | '));
    const cats = [];
    if (item.category && typeof I18N !== 'undefined') {
        // department + tag + group names, so typing 微波 / 零食 / snacks finds those products
        const tag = typeof tagOf === 'function' ? tagOf(item) : '';
        const keys = [item.category, tag, tag && TAG_GROUP_OF[tag]].filter(Boolean);
        ['zh', 'en', 'ja', 'ko'].forEach(l => {
            keys.forEach(k => {
                const c = I18N[l] && I18N[l].categories && I18N[l].categories[k];
                if (c) cats.push(normalizeSearchText(c.replace(/^[^\p{L}]+/u, '')));
            });
        });
    }
    item._cat = cats.join(' | ');
    return item._hay;
}

const _isCJK = (t) => /[぀-ヿ㐀-鿿가-힯]/.test(t);

// 同一個字的不同寫法也要找得到 (2026-11-28：「咖喱」找不到「咖哩」)：
//  - 簡體字、港式／舊式寫法 -> 商品名稱用的繁體字 (鸡->雞, 面->麵, 喱->哩, 麪->麵)。"发發髮" = typing 发 finds 發 or 髮.
//    Only the characters the product names use (made from the OpenCC tables), so it stays small.
//  - Japanese: hiragana and katakana are the same word (はちみつ = ハチミツ).
// Only the typed word is widened; product names are compared as they are, so 髮 never finds 發.
const _CJK_ALT = new Map('万萬;与與;专專;业業;丛叢;东東;丝絲;丢丟;两兩;严嚴;个個;丰豐;临臨;为為;丽麗;举舉;义義;乌烏;乐樂;乔喬;习習;乡鄉;书書;买買;乱亂;于於;云雲;亚亞;产產;亲親;亿億;仅僅;从從;仑侖;仪儀;们們;价價;优優;会會;伞傘;伟偉;传傳;伤傷;伦倫;伪偽;体體;余餘;侠俠;侣侶;侧側;侨僑;倾傾;储儲;僞偽;僵殭;儿兒;克剋;兰蘭;关關;兴興;兹茲;养養;兽獸;内內;冈岡;册冊;写寫;军軍;农農;冲沖衝;况況;冻凍;净淨;准準;凉涼;减減;几幾;凤鳳;凯凱;击擊;刘劉;则則;刚剛;创創;删刪;别別;制製;剂劑;剑劍;剥剝;剧劇;办辦;务務;动動;励勵;劲勁;劳勞;势勢;匀勻;区區;医醫;千韆;华華;协協;单單;卖賣;卜蔔;卢盧;卧臥;卫衛;却卻;卷捲;厅廳;历曆歷;压壓;厕廁;厘釐;厢廂;厨廚;参參蔘;參蔘;双雙;发發髮;变變;叠疊;只隻;台檯;叶葉;号號;后後;吕呂;吗嗎;听聽;启啟;呕嘔;员員;周週;咙嚨;咸鹹;响響;哑啞;唇脣;唤喚;啓啟;喂餵;喱哩;喷噴;噜嚕;回迴;团團糰;园園;围圍;国國;图圖;圆圓;圣聖;场場;坏壞;块塊;坚堅;坞塢;垫墊;墙牆;声聲;壳殼;壶壺;处處;备備;复復複覆;头頭;夸誇;夹夾;奖獎;奥奧;妆妝;妇婦;妈媽;姜薑;娇嬌;娘孃;婴嬰;学學;宁寧;宝寶;实實;宠寵;宫宮;宽寬;宾賓;对對;寻尋;导導;寿壽;将將;尔爾;尘塵;尝嚐;尸屍;尽盡;层層;屉屜;属屬;屿嶼;岁歲;岗崗;岛島;岳嶽;峯峰;币幣;师師;帐帳;帘簾;带帶;帮幫;干乾幹;并並併;广廣;庄莊;庆慶;库庫;应應;庞龐;废廢;开開;异異;弃棄;张張;弯彎;弹彈;强強;归歸;当當;录錄;彻徹;径徑;御禦;忆憶;志誌;忧憂;怀懷;态態;总總;恋戀;恒恆;恶惡;悦悅;悬懸;惊驚;惧懼;愈癒;懒懶;戏戲;战戰;户戶;扎紮;扑撲;扩擴;扫掃;扬揚;折摺;抚撫;抛拋;抢搶;护護;报報;担擔;拟擬;拥擁;拧擰;拨撥;择擇;挂掛;挚摯;挛攣;挡擋;挤擠;挥揮;捞撈;损損;捡撿;换換;捣搗;据據;掷擲;搅攪;携攜;摄攝;摆擺;摇搖;摊攤;撑撐;擡抬;敌敵;数數;斗鬥;断斷;旋鏇;无無;旧舊;时時;旷曠;显顯;晒曬;晕暈;暂暫;术術;机機;杀殺;杂雜;权權;杆桿;杠槓;条條;来來;杨楊;杯盃;杰傑;松鬆;板闆;极極;构構;枣棗;枪槍;枫楓;枱檯;柜櫃;柠檸;栀梔;栅柵;标標;栉櫛;栏欄;树樹;样樣;档檔;桥橋;桦樺;桨槳;梦夢;检檢;椭橢;楼樓;榄欖;榈櫚;榉櫸;槟檳;樱櫻;橱櫥;欢歡;欧歐;欲慾;残殘;毡氈;气氣;氢氫;汇匯彙;汉漢;汙污;汤湯;沟溝;没沒;沥瀝;注註;泪淚;泻瀉;泼潑;泽澤;洁潔;洒灑;浅淺;浆漿;浇澆;浊濁;测測;济濟;浏瀏;浑渾;浓濃;涂塗;涡渦;涤滌;润潤;淀澱;渊淵;渍漬;渐漸;渔漁;渗滲;温溫;游遊;湾灣;湿濕;溃潰;溼濕;滚滾;滞滯;满滿;滤濾;滩灘;潜潛;灭滅;灯燈;灵靈;灿燦;炉爐;炖燉;点點;炼煉鍊;烁爍;烛燭;烟煙菸;烧燒;烩燴;烫燙;烬燼;热熱;焕煥;煙菸;熏燻;爱愛;爲為;牀床;牵牽;状狀;犹猶;独獨;狮獅;猎獵;猪豬;猫貓;猬蝟;玛瑪;环環;现現;珐琺;琼瓊;电電;画畫;畅暢;疖癤;疗療;疡瘍;疮瘡;疯瘋;疱皰;痉痙;痒癢;痫癇;痹痺;癣癬;癫癲;皁皂;皱皺;盏盞;盐鹽;监監;盖蓋;盗盜;盘盤;着著;睑瞼;睾睪;矫矯;矶磯;矿礦;码碼;砖磚;砾礫;础礎;确確;碱鹼;礼禮;祕秘;禄祿;禅禪;离離;秋鞦;种種;秘祕;积積;稳穩;窑窯;窝窩;窦竇;竞競;笋筍;笔筆;笼籠;筑築;筛篩;签簽籤;简簡;篮籃;篱籬;类類;粧妝;粪糞;粮糧;系係繫;紧緊;纔才;纠糾;红紅;纤纖;约約;级級;纪紀;纫紉;纯純;纱紗;纳納;纵縱;纷紛;纸紙;纹紋;纺紡;纽紐;纾紓;线線;练練;组組;绅紳;细細;织織;终終;经經;绑綁;绒絨;结結;绕繞;绗絎;绘繪;给給;绚絢;络絡;绝絕;绞絞;统統;绣繡;绪緒;续續;绮綺;绯緋;绳繩;维維;绵綿;绷繃;绸綢;综綜;绿綠;缆纜;缇緹;缎緞;缐線;缓緩;缕縷;编編;缘緣;缝縫;缠纏;缤繽;缩縮;缬纈;罂罌;网網;罗羅;羟羥;羣群;翘翹;职職;联聯;聪聰;肠腸;肤膚;肴餚;肾腎;肿腫;胀脹;胆膽;胜勝;胡鬍;胧朧;胶膠;脉脈;脏臟髒;脐臍;脑腦;脚腳;脣唇;脱脫;脸臉;腊臘;腌醃;腾騰;致緻;臺台;舰艦;艳艷豔;艺藝;节節;芦蘆;苋莧;苍蒼;苎苧;苏甦蘇;苹蘋;茎莖;茧繭;荐薦;荚莢;荞蕎;荟薈;荠薺;荨蕁;荫蔭;药藥;莱萊;莲蓮;莳蒔;莴萵;莹瑩;菸煙;萝蘿;萤螢;营營;萨薩;葱蔥;蓝藍;蓟薊;蔘參;蕴蘊;藴蘊;虑慮;虫蟲;虱蝨;虾蝦;蚁蟻;蚂螞;蚕蠶;蚝蠔;蛎蠣;蛲蟯;蜗蝸;蜡蠟;蝇蠅;蝎蠍;螨蟎;衞衛;补補;表錶;衬襯;衹只;袜襪;装裝;裏裡;裤褲;覈核;见見;观觀;规規;视視;览覽;觉覺;触觸;説說;计計;订訂;认認;讨討;训訓;议議;讯訊;记記;许許;论論;设設;访訪;证證;诉訴;诊診;试試;诗詩;诘詰;话話;诞誕;询詢;该該;详詳;语語;误誤;诱誘;说說;请請;诺諾;读讀;调調;谊誼;谋謀;谐諧;谜謎;谢謝;谬謬;谱譜;谷穀;贝貝;负負;责責;败敗;货貨;质質;贩販;购購;贴貼;贵貴;贸貿;费費;贺賀;贻貽;贾賈;资資;赋賦;赘贅;赛賽;赞讚;赠贈;跖蹠;踪蹤;车車;轧軋;轨軌;转轉;轮輪;软軟;轴軸;轻輕;载載;较較;辅輔;辉輝;输輸;辫辮;边邊;达達;过過;运運;还還;这這;进進;远遠;违違;连連;迹跡蹟;适適;选選;逊遜;遥遙;邮郵;邻鄰;郁鬱;酦醱;酱醬;酸痠;酿釀;采採;释釋;里裡;鈎鉤;鋭銳;鍼針;针針;钉釘;钒釩;钙鈣;钛鈦;钝鈍;钟鐘;钠鈉;钢鋼;钥鑰;钩鉤;钮鈕;钳鉗;钴鈷;钻鑽;钾鉀;铁鐵;铃鈴;铅鉛;铛鐺;铜銅;铝鋁;铬鉻;铰鉸;铲鏟;铵銨;银銀;铸鑄;铺鋪;链鍊鏈;销銷;锁鎖;锂鋰;锅鍋;锈鏽;锉銼;锋鋒;锌鋅;锐銳;错錯;锡錫;锥錐;锦錦;锭錠;键鍵;锯鋸;锰錳;镀鍍;镁鎂;镇鎮;镊鑷;镖鏢;镜鏡;镟鏇;镰鐮;镶鑲;长長;閱閲;閲閱;门門;闪閃;闭閉;问問;闲閒;间間;闷悶;阀閥;阁閣;阅閱閲;队隊;阳陽;阴陰;阶階;际際;陆陸;陈陳;险險;随隨;隐隱;雏雛;雳靂;雾霧;霉黴;静靜;面麵;韧韌;韩韓;页頁;顶頂;项項;顺順;须須鬚;顽頑;顾顧;顿頓;颂頌;预預;领領;颈頸;颊頰;频頻;颗顆;题題;颜顏;额額;颤顫;风風;飙飆;飞飛;飨饗;饨飩;饪飪;饭飯;饮飲;饰飾;饱飽;饲飼;饵餌;饺餃;饼餅;馀餘;馄餛;馅餡;馆館;馈饋;馏餾;馒饅;馕饢;马馬;驯馴;驱驅;驻駐;骄驕;验驗;骑騎;骤驟;髅髏;髋髖;髌髕;鬓鬢;鱼魚;鱿魷;鲁魯;鲈鱸;鲍鮑;鲑鮭;鲔鮪;鲜鮮;鲣鰹;鲨鯊;鲬鯒;鲭鯖;鲱鯡;鲷鯛;鳀鯷;鳄鱷;鳍鰭;鳕鱈;鳟鱒;鸟鳥;鸡雞;鸢鳶;鸣鳴;鸥鷗;鸦鴉;鸭鴨;鸸鴯;鸽鴿;鹅鵝;鹉鵡;鹋鶓;鹌鵪;鹑鶉;鹦鸚;鹰鷹;麦麥;麪麵;麸麩;麺麵;黄黃;齐齊;齿齒;龄齡;龈齦;龙龍;龟龜;𢧐戰;𧹒買;𫊻蟳;𫔀鍊;𫔭開;𫔮閒;𫗭餵;𬞟蘋;𬶮鱚'.split(';').map(e => [e[0], e.slice(1)]));
const _cjkReCache = new Map();
function _cjkSource(term) {
    let src = '';
    for (const ch of term) {
        const c = ch.codePointAt(0);
        let alts = _CJK_ALT.get(ch) || '';
        if (c >= 0x3041 && c <= 0x3096) alts += String.fromCodePoint(c + 0x60);          // hiragana -> katakana
        else if (c >= 0x30a1 && c <= 0x30f6) alts += String.fromCodePoint(c - 0x60);     // katakana -> hiragana
        const esc = ch.replace(/[.*+?^${}()|[\]\\\/]/g, '\\$&');
        src += alts ? '[' + esc + alts + ']' : esc;       // only letters have other writings, so the [ ] never holds a symbol
    }
    return src;
}
function _cjkRe(term) {
    let re = _cjkReCache.get(term);
    if (!re) { try { re = new RegExp(_cjkSource(term), 'u'); } catch (e) { re = /(?!)/; } if (_cjkReCache.size > 500) _cjkReCache.clear(); _cjkReCache.set(term, re); }
    return re;
}

function _enWordMatch(title, word) {
    // whole word (plural ok): "rice" matches "Rice"/"Rices" but not "Price"; "strawberr*" = prefix
    const prefix = word.endsWith('*');
    const esc = word.replace(/\*$/, '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re = prefix ? new RegExp('(^|[^a-z])' + esc, 'i') : new RegExp('(^|[^a-z])' + esc + '(e?s)?([^a-z]|$)', 'i');
    return re.test(title);
}

// CJK text: plain "contains"; latin text: must start at a word boundary ("egg" ≠ "Leggo's", "rice" ≠ "Liquorice")
function _hayHas(hay, t) {
    if (!t) return false;
    if (_isCJK(t)) return hay.includes(t) || _cjkRe(t).test(hay);
    const esc = t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp('(^|[^a-z0-9])' + esc, 'i').test(hay);
}

// Korean is written with spaces, so a word found only in the middle of another word is usually a different
// word: 커리 (curry) is inside 베이커리 (bakery). Those still show, but after the real matches.
const _isHangul = (t) => /^[가-힣]+$/.test(t);
function _midWordOnly(hay, t) {
    return _isHangul(t) && !new RegExp('(^|[^가-힣])' + t).test(hay);
}

// ---- Products with no Chinese / Japanese / Korean name yet (most of the regular-price lists) ----
// Their names are English only, so 「咖哩」 could not find them while "curry" did. The website learns the English
// word from the products that DO have translated names: of the products whose name has 咖哩, most say "curry",
// and nearly every "curry" product is a 咖哩 one -> an English-only product with "curry" is shown for 咖哩 too.
// Works for any word in Chinese, Japanese or Korean without a hand-made dictionary.
function _enTokens(title) {
    const words = String(title || '').toLowerCase().split(/[^a-z'&]+/)
        .map(w => w.replace(/^'+|'+$/g, '').replace(/'s$/, ''))
        .filter(w => w.length >= 3)
        .map(w => w.length > 3 ? w.replace(/ies$/, 'y').replace(/([^s])s$/, '$1') : w);
    const out = new Set(words);
    for (let i = 0; i + 1 < words.length; i++) out.add(words[i] + ' ' + words[i + 1]);
    return out;
}
const _itemTokens = (item) => item._toks || (item._toks = _enTokens(item.title));
let _learnBase = null;          // { src: the specials list it was built from, items, df: token -> how many products }
const _learned = new Map();     // typed word -> English tokens
function learnedEnglish(term) {
    const src = (typeof staticSpecials !== 'undefined' && staticSpecials) || [];
    if (!_learnBase || _learnBase.src !== src || _learnBase.n !== src.length) {
        const items = [], df = new Map(), seen = new Set();
        for (const it of src) {
            getSearchHaystack(it);
            if (!it._zh || seen.has(it.title)) continue;      // each product name once (it is in several shops' lists)
            seen.add(it.title);
            items.push(it);
            for (const tk of _itemTokens(it)) df.set(tk, (df.get(tk) || 0) + 1);
        }
        _learnBase = { src, n: src.length, items, df };
        _learned.clear();
    }
    if (_learned.has(term)) return _learned.get(term).words;
    const hits = _learnBase.items.filter(it => _hayHas(it._hay, term) && !_midWordOnly(it._hay, term));
    const count = new Map();
    for (const it of hits) for (const tk of _itemTokens(it)) count.set(tk, (count.get(tk) || 0) + 1);
    const picked = [];
    for (const [tk, c] of count) {
        if (c < 3) continue;
        const cover = c / hits.length, sure = c / _learnBase.df.get(tk);
        // "sure": of the products with this English word, how many have the typed word in their name
        if (sure >= 0.4 && cover >= 0.25) picked.push([tk, sure * cover]);
    }
    // the clear winners only: 洋蔥 -> "onion", not "sour cream" (from sour cream & onion chips)
    picked.sort((a, b) => b[1] - a[1]);
    let words = picked.filter(p => p[1] >= picked[0][1] * 0.5).slice(0, 4).map(p => p[0]);
    // 無糖 -> "sugar free", not also "sugar" on its own
    words = words.filter((w, i) => w.includes(' ') || !words.slice(0, i).some(b => b.split(' ').includes(w)));
    _learned.set(term, { words, hits: hits.length });
    return words;
}
// how many translated product names have this word
function nameHits(term) { learnedEnglish(term); return _learned.get(term).hits; }

function _strip(text, words) {
    if (!words || !text) return text;
    let t = text;
    words.forEach(w => { t = t.split(w.toLowerCase()).join(' '); });
    return t;
}

function parseSearchTerms(query) {
    const q = normalizeSearchText(query);
    if (!q) return [];
    if (_termIndex.has(q)) return [q];          // dictionary phrases like "toilet paper" stay one term
    return q.split(' ').filter(Boolean);
}

// Popular searches shown under the search box (one tap to search)
const SEARCH_SUGGESTIONS = {
    zh: ['米', '洋芋片', '牛奶', '咖啡', '巧克力', '泡麵', '衛生紙', '洗衣精'],
    en: ['Rice', 'Chips', 'Milk', 'Coffee', 'Chocolate', 'Noodles', 'Toilet paper', 'Laundry'],
    ja: ['お米', 'ポテトチップス', '牛乳', 'コーヒー', 'チョコ', 'ラーメン', 'トイレットペーパー', '洗剤'],
    ko: ['쌀', '감자칩', '우유', '커피', '초콜릿', '라면', '화장지', '세탁세제']
};

function renderSearchSuggestions() {
    const box = document.getElementById('searchSuggest');
    if (!box) return;
    const words = SEARCH_SUGGESTIONS[currentLang] || SEARCH_SUGGESTIONS.zh;
    const label = { zh: '熱門搜尋', en: 'Popular', ja: '人気検索', ko: '인기 검색' }[currentLang] || '熱門搜尋';
    box.innerHTML = `<span class="suggest-label">${label}</span>` +
        words.map(w => `<button type="button" class="suggest-chip${currentSearch === w ? ' is-active' : ''}">${w}</button>`).join('');
    box.querySelectorAll('.suggest-chip').forEach(btn => {
        btn.onclick = () => {
            const w = btn.textContent;
            if (currentSearch === w) { clearSearch(); } else { setSearch(w); }
            renderSearchSuggestions();
        };
    });
}

function _findGroup(term) {
    if (_termIndex.has(term)) return _termIndex.get(term);
    if (_isCJK(term)) {
        // the same dictionary word in another writing: 蓝莓 = 藍莓, みるく = ミルク
        let re = null;
        try { re = new RegExp('^' + _cjkSource(term) + '$', 'u'); } catch (e) {}
        if (re) for (const [k, g] of _termIndex) if (re.test(k)) return g;
    }
    let best = null;
    for (const [k, g] of _termIndex) {
        if (k.length >= 2 && term.includes(k) && (!best || k.length > best.len)) best = { g, len: k.length };
    }
    // A longer word that only CONTAINS a dictionary word is its own word when products are really called that:
    // 鮮奶油 (cream) is not 鮮奶 (milk), 酸奶油 (sour cream) is not 酸奶 (yoghurt).
    if (best && _isCJK(term) && nameHits(term) >= 3) return null;
    return best ? best.g : null;
}
const _groupCache = new Map();
function _groupOf(term) {
    const n = (typeof staticSpecials !== 'undefined' && staticSpecials && staticSpecials.length) || 0;
    if (_groupCache.n !== n) { _groupCache.clear(); _groupCache.n = n; }
    if (!_groupCache.has(term)) _groupCache.set(term, _findGroup(term));
    return _groupCache.get(term);
}

// Relevance score for one product (0 = not a match). Every term must match.
function scoreSearchMatch(item, query) {
    // 熱門搜尋 words (and the same words typed in any language): strict product rules, not name matching
    const qk = (typeof quickSearchKey === 'function') ? quickSearchKey(query) : '';
    if (qk) return quickSearchMatch(item, qk) ? 10 + (isItemPopular(item) ? 2 : 0) : 0;
    const terms = parseSearchTerms(query);
    if (!terms.length) return 1;
    getSearchHaystack(item);
    let score = 0;
    for (const term of terms) {
        const group = _groupOf(term);
        // e.g. "牛奶" means milk to drink: not shampoo with coconut milk or milk chocolate
        if (group && group.onlyCat && !group.cat.includes(item.category)) return 0;
        const nameHay = group ? _strip(item._hay, group.not) : item._hay;
        const titleClean = group ? _strip(item._title, group.not) : item._title;
        let best = 0;
        // 1) direct hit in the product name (any language). A single CJK character on its own
        //    (米 / 水 / 油…) is too ambiguous, so for dictionary words we rely on the dictionary instead.
        if (!(group && term.length === 1 && _isCJK(term)) && _hayHas(nameHay, term)) best = _midWordOnly(nameHay, term) ? 4 : 10;
        // 2) dictionary: same thing in other languages
        if (group) {
            if (group.en.some(w => _enWordMatch(titleClean, w))) best = Math.max(best, 9);
            if (group.terms.some(t => t.length >= 2 && _isCJK(t) && nameHay.includes(t.toLowerCase()))) best = Math.max(best, 8);
            // the group's main department first ("米": rice before rice-crispy chocolate bars)
            if (best && group.cat && group.cat.includes(item.category)) best += (item.category === group.cat[0] ? 4 : 2);
        }
        // 2b) related products (looser): e.g. 洋芋片 also shows corn chips, Twisties, Doritos, popcorn.
        //     They score lower, so real matches always stay on top.
        if (!best && group && (group.rel || group.relZh) && (!group.relCat || group.relCat.includes(item.category))) {
            const relHit = (group.rel || []).some(w => _enWordMatch(titleClean, w)) ||
                           (group.relZh || []).some(t => nameHay.includes(t.toLowerCase()));
            if (relHit) best = 3;
        }
        // 3) the user typed a category name (e.g. "零食", "寵物", "snacks"): items IN that category come first
        if (!group && term.length >= 2 && _hayHas(item._cat, term) && !_midWordOnly(item._cat, term)) best = Math.max(best, 11);
        // 4) no translated name (regular-price lists): the English word learned from the translated products
        if (!best && !group && !item._zh && _isCJK(term)) {
            const toks = _itemTokens(item);
            if (learnedEnglish(term).some(w => toks.has(w))) best = 6;
        }
        if (!best) return 0;
        score += best;
    }
    if (terms.length === 1 && terms[0].length >= 2 && item._zh && item._zh.replace(/^[a-z0-9'’&.\- ]+/i, '').startsWith(terms[0])) score += 2;
    return score;
}

// Kept for backward compatibility with older code paths
function translateQueryClient(q) {
    return normalizeSearchText(q);
}

// On the static site (Cloudflare Pages) there is no Python backend: skip those calls instantly
// instead of waiting for a 404 on every page load / list change (noticeably faster on mobile data).
async function apiFetch(url, options) {
    if (isStaticMode) throw new Error('static mode: no backend API');
    return fetch(url, options);
}

// In-memory high-speed cache for static JSON files (a download still running is kept too, so callers at the same time share one request)
const staticJsonCache = new Map();

// Helper to fetch static JSON that works seamlessly on both local server and Cloudflare Pages
function fetchStaticJson(filename) {
    if (!staticJsonCache.has(filename)) {
        const loading = downloadStaticJson(filename);
        staticJsonCache.set(filename, loading);
        // a failed download is tried again next time
        loading.then(data => { if (data === null && staticJsonCache.get(filename) === loading) staticJsonCache.delete(filename); });
    }
    return Promise.resolve(staticJsonCache.get(filename));
}
async function downloadStaticJson(filename) {
    const candidates = [
        `/data/${filename}`,
        `/static/data/${filename}`,
        `data/${filename}`
    ];
    for (const url of candidates) {
        try {
            const res = await fetch(url);
            const contentType = res.headers.get('content-type') || '';
            // Prevent parsing HTML 404 fallback as JSON
            if (res.ok && !contentType.includes('text/html')) {
                return await res.json();
            }
        } catch (e) {}
    }
    return null;
}

// =====================================================================
//  地區 (state): Coles & Woolworths catalogues differ a little per state.
//  specials.json stores every special once; rg = states where it is on special
//  (no rg = everywhere), rp = {state: prices} where that state's price differs.
// =====================================================================
const REGION_CODES = ['QLD', 'NSW', 'ACT', 'VIC', 'SA', 'WA', 'TAS', 'NT'];
const REGION_NAMES = {
    zh: { QLD: '昆士蘭', NSW: '新南威爾斯', ACT: '坎培拉', VIC: '維多利亞', SA: '南澳', WA: '西澳', TAS: '塔斯馬尼亞', NT: '北領地' },
    en: { QLD: 'Queensland', NSW: 'New South Wales', ACT: 'Canberra (ACT)', VIC: 'Victoria', SA: 'South Australia', WA: 'Western Australia', TAS: 'Tasmania', NT: 'Northern Territory' },
    ja: { QLD: 'クイーンズランド', NSW: 'ニューサウスウェールズ', ACT: 'キャンベラ', VIC: 'ビクトリア', SA: '南オーストラリア', WA: '西オーストラリア', TAS: 'タスマニア', NT: 'ノーザンテリトリー' },
    ko: { QLD: '퀸즐랜드', NSW: '뉴사우스웨일스', ACT: '캔버라', VIC: '빅토리아', SA: '남호주', WA: '서호주', TAS: '태즈메이니아', NT: '노던 준주' }
};
const DEFAULT_REGION = 'QLD';
let currentRegion = (() => {
    try { const r = safeStore.getItem('region'); if (REGION_CODES.includes(r)) return r; } catch (e) {}
    return DEFAULT_REGION;
})();
let rawSpecials = null;
let rawHasNext = false;   // next week's specials (specials-next.json) are in rawSpecials

// Next week's specials are a separate file, loaded only when needed: the next-week tab, the favourites
// panel, or once next week has started (rollWeek then moves them into this week)
function nextWeekDue(st) {
    st = st || globalStats || {};
    const ranges = st.next_ranges || (st.next && st.next.date_range ? [st.next.date_range] : []);
    const today = _brisbaneToday();
    return ranges.some(r => { const w = parseWeekRange(r); return w && w.start <= today; });
}

function regionize(list) {
    const r = currentRegion;
    const out = [];
    for (const it of list || []) {
        if (it.rg && !it.rg.includes(r)) continue;
        const o = it.rp && it.rp[r];
        out.push(o ? Object.assign({}, it, o) : it);
    }
    out._region = r;
    return out;
}

// ---------- Stores ----------
// Chemist Warehouse (小黃屋): since 2026-11-24 it has its own site (chemist/, au-pharmacy-specials.pages.dev).
// specials.json still carries its catalogue (the same update reads it), but this site leaves it out when loading.
const CW_STORE = 'Chemist Warehouse';
const STORE_LIST = ['Woolworths', 'Coles', 'ALDI'];
function storeDotClass(s) { return s === 'Coles' ? 'dot-coles' : s === 'ALDI' ? 'dot-aldi' : s === CW_STORE ? 'dot-cw' : 'dot-woolies'; }
function storeColorVar(s) { return s === 'Coles' ? 'var(--coles)' : s === 'ALDI' ? 'var(--aldi)' : s === CW_STORE ? 'var(--cw)' : 'var(--woolies)'; }
function storeLabel(s) { return s === CW_STORE ? t('store_cw') : s; }
// Chemist Warehouse prints its saving against the RRP (supplier's recommended price) or its own everyday price
function wasLabel(it) { return it && it.store === CW_STORE && /off RRP/i.test(it.discount_desc || '') ? t('rrp_price') : t('was_price'); }

// ---------- Safety: product text comes from scraped websites + machine translation ----------
// Every text field is cleaned once when loaded, so no "<…>" from a shop's website can ever run as
// code on this site, and only real https links/images are used.
const _ALLOWED_LINK = /^https:\/\/(?:(?:www\.)?(?:coles\.com\.au|woolworths\.com\.au|aldi\.com\.au|salefinder\.com\.au|chemistwarehouse\.com\.au)|browse\.woolworths\.com\.au)\//i;
function escHTML(v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function _cleanText(v) { return typeof v === 'string' ? v.replace(/[<>]/g, '') : v; }
function sanitizeProduct(it) {
    if (!it || typeof it !== 'object') return null;
    for (const k of ['title', 'price_display', 'unit_price', 'discount_desc', 'date_range', 'store', 'category', 'period', 'sf']) {
        if (k in it) it[k] = _cleanText(it[k]);
    }
    if (it.translations && typeof it.translations === 'object') {
        for (const l in it.translations) it.translations[l] = _cleanText(it.translations[l]);
    }
    if (it.image_url && !/^https:\/\//i.test(it.image_url)) it.image_url = '';
    if (it.image_url) it.image_url = it.image_url.replace(/["'\s<>]/g, encodeURIComponent);
    if (it.product_url && !_ALLOWED_LINK.test(it.product_url)) it.product_url = '';
    if (it.product_url) it.product_url = it.product_url.replace(/["'\s<>]/g, encodeURIComponent);
    return it;
}

// Woolworths regular prices (static/data/regular.json, read each week from Wednesday by scrapers/woolies_regular.py) for
// Coles / ALDI products Woolworths has no special for. Only for the price compare (the full lists that are listed as
// products come from ensureRegularList); a file not refreshed for over two weeks is ignored.
// Exception (22 Dec 2026): while that supermarket's own website is down (stats.json notices: website_down, e.g.
// Woolworths from 8 Dec 2026 until 2027) its last list cannot be refreshed. It is then kept for up to
// OLD_LIST_DAYS and every price from it is shown with the day it was read (it._recent), never as today's price.
const OLD_LIST_DAYS = 75;
function siteDown(store, stats) {
    const s = stats || globalStats;
    return !!(s && Array.isArray(s.notices) && s.notices.some(n => n && (n.kind === 'website_down' || n.kind === 'indicative_state') && n.store === store));
}
function isIndicativeStatePrice(it) {
    return !!(it && (it.price_basis === 'indicative_state' || /browse\.woolworths\.com\.au/i.test(it.product_url || '')));
}
function indicativeMeta(it) {
    if (!isIndicativeStatePrice(it)) return null;
    const sp = globalStats && globalStats.store_pricing && globalStats.store_pricing[it.store];
    const state = it.price_state || (sp && sp.price_state) || 'QLD';
    const updated = it.price_updated_at || (sp && sp.updated_at) || '';
    return { state, updated };
}
// 'fresh' (read in the last 15 days), 'old' (older, kept only because the website is down) or '' (not used)
function listAge(f, store, stats) {
    if (!f || !Array.isArray(f.items)) return '';
    const age = Date.now() - Date.parse(f.updated_at);
    if (age < 15 * 864e5) return 'fresh';
    return age < OLD_LIST_DAYS * 864e5 && /^\d{4}-\d{2}-\d{2}$/.test(f.updated_at) && siteDown(store, stats) ? 'old' : '';
}
function regularPrices(reg, stats) {
    const age = listAge(reg, 'Woolworths', stats);
    if (!age) return [];
    const indMeta = reg.price_basis === 'indicative_state'
        ? { price_basis: reg.price_basis, price_state: reg.price_state || 'QLD', price_updated_at: reg.updated_at || '' }
        : null;
    return reg.items.map(sanitizeProduct).filter(it => it && it.price > 0)
        .map(it => Object.assign(it, { period: 'current', _regular: true }, indMeta, age === 'old' ? { _recent: reg.updated_at } : null));
}

async function getStaticSpecials(force) {
    const stats = globalStats || await fetchStaticJson('stats.json');
    const withNext = force || currentPeriod === 'next' || nextWeekDue(stats);
    if (!rawSpecials || (withNext && !rawHasNext)) {
        const [data, reg, next] = await Promise.all([fetchStaticJson('specials.json'), fetchStaticJson('regular.json'),
                                                     withNext ? fetchStaticJson('specials-next.json') : null]);
        const ok = Array.isArray(data) && data.length;
        if (!ok && !rawSpecials) return [];   // failed load: try again next time instead of remembering "no specials"
        if (ok && (!rawSpecials || Array.isArray(next))) {   // next week's file missing: keep what is shown
            // an older specials.json still carries next week itself (the two files may go online a moment apart)
            const all = Array.isArray(next) ? data.filter(x => x && x.period !== 'next').concat(next) : data;
            rawHasNext = Array.isArray(next) || data.some(x => x && x.period === 'next');
            rawSpecials = all.map(sanitizeProduct).filter(x => x && x.store !== CW_STORE);   // 小黃屋: own site
            staticRegular = regularPrices(reg, stats);
            weekRoll = null;
            rawSpecials = rollWeek(rawSpecials);
            if (weekRoll && globalStats) updateStatsDisplay();
            staticSpecials = regionize(rawSpecials);
        }
    }
    if (!staticSpecials || staticSpecials._region !== currentRegion || !staticSpecials.length) {
        staticSpecials = regionize(rawSpecials);
    }
    return staticSpecials;
}

// The favourites panel also counts next week's specials: fetch them after the page is shown
let nextLoading = null;
function loadNextInBackground() {
    if (rawHasNext || nextLoading) return;
    nextLoading = getStaticSpecials(true).then(() => { if (rawHasNext) renderFavPanel(); })
        .catch(() => {}).finally(() => { nextLoading = null; });
}

// The full Woolworths / Coles regular price lists (static/data/regular-woolworths.json and regular-coles.json, read
// each week by scrapers/woolies_regular.py and coles_regular.py): about 1-2 MB, so loaded only when someone opens the
// regular-price tab or searches. A product on special this week is left out (its special card already shows it):
// by the shop's product number, or, for a catalogue special (no product number, often a whole range such as
// "Samyang Buldak Ramen 650-700g Pk 5"), when compare.js catalogueCovered is sure it is the same product.
// A list not refreshed for over two weeks is ignored. Coles: when no real list of a whole week is fresh (Coles' bot
// check stops the cloud reader; Rick's computer may read one), regular-coles-recent.json (scrapers/coles_recent.py):
// each product's shelf price just before its latest special, shown as 最近原價 with that week (it._recent).
const REGULAR_ROW = ['id', 'title', 'price', 'price_display', 'unit_price', 'image_url', 'product_url', 'category'];
const isFreshList = f => !!f && Array.isArray(f.items) && Date.now() - Date.parse(f.updated_at) < 15 * 864e5;
async function ensureRegularList() {
    if (regularLists) return regularLists;
    const files = await Promise.all(['regular-woolworths.json', 'regular-coles.json', 'regular-coles-recent.json']
        .map(f => fetchStaticJson(f)));
    if (!files.some(Boolean)) return [];        // failed load: try again next time
    const onSpecial = new Set();                 // shop product numbers on special this week ('w123' / 'c123')
    const catalogue = [];                        // this week's catalogue specials (SaleFinder, no product number)
    for (const it of rawSpecials || []) {
        if (it.period !== 'current') continue;
        const w = /woolworths\.com\.au\/shop\/productdetails\/(\d+)/i.exec(it.product_url || '')
            || /browse\.woolworths\.com\.au\/products\/[^?#]*-(\d+)(?:[?#]|$)/i.exec(it.product_url || '');
        const c = /coles\.com\.au\/product\/[^?#]*-(\d+)(?:[?#]|$)/i.exec(it.product_url || '');
        if (w) onSpecial.add('w' + w[1]); else if (c) onSpecial.add('c' + c[1]);
        else if (/salefinder\.com\.au/i.test(it.product_url || '')) catalogue.push(it);
    }
    const catIdx = typeof catalogueIndex === 'function' ? catalogueIndex(catalogue) : new Map();
    regularLists = [];
    const stats = globalStats || await fetchStaticJson('stats.json');
    [[files[0], 'Woolworths'], [isFreshList(files[1]) ? files[1] : files[2], 'Coles']].forEach(([f, store]) => {
        const age = listAge(f, store, stats);
        if (!age) return;
        const recent = f.kind === 'recent';
        const indMeta = f.price_basis === 'indicative_state'
            ? { price_basis: f.price_basis, price_state: f.price_state || 'QLD', price_updated_at: f.updated_at || '' }
            : null;
        for (const row of f.items) {
            if (!Array.isArray(row)) continue;
            const it = sanitizeProduct(Object.assign(Object.fromEntries(REGULAR_ROW.map((k, j) => [k, row[j]])),
                { store, was_price: 0, save_amount: 0, discount_desc: 'Regular Price', period: 'current' }, indMeta));
            if (!it) continue;
            // "shelf": a Coles shelf price read this week (shown as 一般價), otherwise the week of its last special
            if (recent && row[8] !== 'shelf') it._recent = /^\d{4}-\d{2}-\d{2}$/.test(row[8]) ? row[8] : '-';
            if (age === 'old') it._recent = f.updated_at;      // the website is down: the day this list was read
            if (store === 'Coles') it.id = 'c' + it.id;
            if (it.price > 0 && !onSpecial.has(String(it.id)) && !(catIdx.size && catalogueCovered(catIdx, it))) regularLists.push(it);
        }
    });
    return regularLists;
}

function renderRegionSelect() {
    const sel = document.getElementById('regionSelect');
    if (!sel) return;
    const names = REGION_NAMES[currentLang] || REGION_NAMES.en;
    sel.innerHTML = REGION_CODES.map(c => `<option value="${c}">${names[c]} ${c}</option>`).join('');
    sel.value = currentRegion;
    const chip = document.getElementById('regionChip');
    if (chip) chip.title = t('region_hint');
}

function setRegion(code) {
    if (!REGION_CODES.includes(code) || code === currentRegion) return;
    currentRegion = code;
    try { safeStore.setItem('region', code); } catch (e) {}
    const sel = document.getElementById('regionSelect');
    if (sel && sel.value !== code) sel.value = code;
    if (rawSpecials) staticSpecials = regionize(rawSpecials);
    updateStatsDisplay();
    loadSpecials();
    try { renderFavPanel(); } catch (e) {}
    showToast(t('region_changed', { name: (REGION_NAMES[currentLang] || REGION_NAMES.en)[code] }));
}

// Translations Management
let productTranslations = {};

async function loadTranslations() {
    try {
        if (isStaticMode) {
            // specials.json already carries each product's translations; build the lookup from it
            const items = await getStaticSpecials();
            const map = {};
            for (const it of items) {
                if (it && it.title && it.translations) map[it.title] = it.translations;
            }
            productTranslations = map;
            return;
        }
        const data = await fetchStaticJson('translations.json');
        if (data) {
            productTranslations = data;
        }
    } catch (e) {
        console.log('Failed to load translations.json', e);
    }
}

function getProductTranslation(item, lang) {
    if (!item || !lang || lang === 'en') return null;
    let t = item.translations;
    if (typeof t === 'string') {
        try { t = JSON.parse(t); } catch (e) {}
    }
    if (t && typeof t === 'object' && t[lang]) {
        return t[lang];
    }
    if (productTranslations && productTranslations[item.title]) {
        return productTranslations[item.title][lang] || null;
    }
    return null;
}

// Stats & Metadata
async function loadStats() {
    try {
        const res = await apiFetch('/api/stats');
        if (!res.ok) throw new Error('API not available');
        globalStats = await res.json();
        updateStatsDisplay();
    } catch (e) {
        console.log('API /api/stats unavailable, falling back to static stats.json');
        isStaticMode = true;
        try {
            const data = await fetchStaticJson('stats.json');
            if (data) {
                globalStats = data;
                updateStatsDisplay();
            }
        } catch (err) {
            console.error('Failed to load static stats', err);
        }
    }
}

function updateStatsDisplay() {
    if (!globalStats) return;
    applyWeekRollToStats();

    const currentData = globalStats.current || {};
    const nextData = globalStats.next || {};

    const currDateStr = currentData.date_range || '';
    const nextDateStr = nextData.date_range || '';

    if (currDateStr) {
        document.getElementById('periodDateCurrentBadge').textContent = `(${currDateStr.replace(/\s20\d\d\b/g, '')})`;
    }
    const nextBadgeEl = document.getElementById('periodDateNextBadge');
    if (nextBadgeEl) {
        if (nextData.total > 0 && nextDateStr && !nextDateStr.includes('尚未')) {
            nextBadgeEl.textContent = `(${nextDateStr.replace(/\s20\d\d\b/g, '')})`;
        } else {
            nextBadgeEl.textContent = t('not_released_yet');
        }
    }

    let activeInfo = currentPeriod === 'current' ? currentData : nextData;
    // numbers of the visitor's own state
    const regionInfo = globalStats.regions && globalStats.regions[currentRegion] && globalStats.regions[currentRegion][currentPeriod];
    if (regionInfo) activeInfo = Object.assign({}, activeInfo, regionInfo);
    let activeRangeText = activeInfo.date_range || (currentPeriod === 'current' ? t('current_cycle') : t('next_cycle'));
    if (currentPeriod === 'next' && (!activeInfo.total || activeInfo.total === 0)) {
        activeRangeText = currentLang === 'zh' ? '尚未公布（通常週一或週二公布）' : (currentLang === 'ja' ? '未公開（火曜公開予定）' : (currentLang === 'ko' ? '미공개 (화요일 공개 예정)' : 'Not Released Yet'));
    }
    document.getElementById('activeDateRange').textContent = formatHeroDateRange(activeRangeText);

    const headerBadge = document.getElementById('headerPeriodBadge');
    const headerChip = document.getElementById('headerPeriodChip');
    const periodIndicator = document.getElementById('periodIndicatorBadge');
    const isNext = currentPeriod !== 'current';
    const periodKey = isNext ? 'next_cycle' : 'current_cycle';
    if (headerChip) headerChip.classList.toggle('is-next', isNext);
    if (headerBadge) headerBadge.textContent = t(periodKey);
    if (periodIndicator) {
        periodIndicator.className = 'result-badge hidden sm:inline-block truncate' + (isNext ? ' is-next' : '');
        periodIndicator.textContent = t(periodKey);
    }

    renderLastUpdated();
    document.getElementById('statTotal').textContent = activeInfo.total || 0;
    document.getElementById('statHalfPrice').textContent = activeInfo.half_price_count || 0;
    
    const byStore = activeInfo.by_store || {};
    // big number = everything listed for the store, bar = the specials' share: ALDI is mostly everyday low prices
    const everyday = activeInfo.everyday_by_store;
    const regular = activeInfo.regular_by_store;
    const allOf = (store) => (byStore[store] || 0) + ((everyday && everyday[store]) || 0) + ((regular && regular[store]) || 0);
    const statMax = Math.max(1, ...STORE_LIST.map(allOf));
    [['Woolworths', 'Woolies'], ['Coles', 'Coles'], ['ALDI', 'Aldi'], [CW_STORE, 'Cw']].forEach(([store, id]) => {
        if (!document.getElementById('stat' + id)) return;
        const sp = byStore[store] || 0, all = sp + ((everyday && everyday[store]) || 0) + ((regular && regular[store]) || 0);
        document.getElementById('stat' + id).textContent = all;
        document.getElementById('statBar' + id).style.width = all ? (sp / all * 100) + '%' : '0';
        // phone: each store's bar is as long as its share of the biggest store (a small bar chart)
        document.getElementById('statBar' + id).parentNode.style.setProperty('--share', (all && statMax ? Math.max(8, all / statMax * 100) : 0) + '%');
        document.getElementById('statSub' + id).textContent = t('stat_store_specials', { n: sp });
    });
    document.getElementById('statsNote').hidden = !everyday;
    document.getElementById('statsNoteRg').hidden = !(regular && Object.values(regular).some(Boolean));
    renderStoreNotices();
}

// Short notices from stats.json "notices" (export_static_data.py), this week only:
//   website_down - a supermarket's website is down, only its catalogue can be read (Woolworths 8 Dec 2026)
//   filling      - this week's Coles website lists are still being read (catch-up mode)
//   refused      - the Coles website has refused us for hours: only the catalogue and pages read so far
function renderStoreNotices() {
    const box = document.getElementById('storeNotices');
    if (!box) return;
    const notes = (globalStats && Array.isArray(globalStats.notices) && currentPeriod === 'current') ? globalStats.notices : [];
    const fmtDate = (iso) => {
        const d = new Date(Date.parse(iso) + 10 * 3600 * 1000);     // Brisbane date
        if (isNaN(d)) return '';
        const m = d.getUTCMonth() + 1, day = d.getUTCDate();
        if (currentLang === 'en') return `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]}`;
        if (currentLang === 'ko') return `${m}월 ${day}일`;
        return `${m}月${day}日`;
    };
    const lines = [];
    notes.forEach(n => {
        if (n.kind === 'indicative_state' && n.store === 'Woolworths') {
            const upd = n.updated_at || (globalStats && globalStats.data_updated_at ? globalStats.data_updated_at.slice(0, 10) : '');
            lines.push(t('notice_woolies_indicative', {
                date: fmtDate(n.since) || '12月8日',
                state: n.state || 'QLD',
                updated: upd,
            }));
        }
        else if (n.kind === 'website_down' && n.store === 'Woolworths') lines.push(t('notice_woolies_down', { date: fmtDate(n.since) }));
        else if (n.kind === 'filling' && n.store === 'Coles') lines.push(t('notice_coles_filling'));
        else if (n.kind === 'refused' && n.store === 'Coles') lines.push(t('notice_coles_refused', { date: fmtDate(n.since) }));
    });
    box.replaceChildren(...lines.map(text => {
        const p = document.createElement('p');
        const icon = document.createElement('i');
        icon.className = 'fa-solid fa-circle-info';
        icon.setAttribute('aria-hidden', 'true');
        const span = document.createElement('span');
        span.textContent = text;
        p.append(icon, span);
        return p;
    }));
    box.hidden = !lines.length;
}

// "Wed 23 Sep 2026 - Tue 29 Sep 2026" -> "9月23日 – 9月29日" / "23 Sep – 29 Sep"
function formatHeroDateRange(text) {
    if (!text) return text;
    const MONTHS = ['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'];
    const re = /(\d{1,2})\s+([A-Za-z]{3})[a-z]*/g;
    const parts = [];
    let m;
    while ((m = re.exec(text)) !== null && parts.length < 2) {
        const mi = MONTHS.indexOf(m[2].toLowerCase());
        if (mi >= 0) parts.push({ d: parseInt(m[1], 10), m: mi + 1, mon: m[2] });
    }
    if (parts.length !== 2) return text;
    const fmt = (p) => {
        if (currentLang === 'zh' || currentLang === 'ja') return `${p.m}月${p.d}日`;
        if (currentLang === 'ko') return `${p.m}월 ${p.d}일`;
        return `${p.d} ${p.mon}`;
    };
    return `${fmt(parts[0])} – ${fmt(parts[1])}`;
}

// ---------- "Updated x hours ago" ----------
function renderLastUpdated() {
    const box = document.getElementById('lastUpdated');
    const txt = document.getElementById('lastUpdatedText');
    if (!box || !txt || !globalStats) return;
    let iso = globalStats.data_updated_at;
    if (!iso && globalStats.last_updated) iso = globalStats.last_updated.replace(' ', 'T') + 'Z'; // older files (UTC)
    const t0 = iso ? Date.parse(iso) : NaN;
    if (isNaN(t0)) { box.classList.add('hidden'); return; }
    const mins = Math.max(0, Math.floor((Date.now() - t0) / 60000));
    let label;
    if (mins < 2) label = t('updated_just_now');
    else if (mins < 60) label = t('updated_minutes', { n: mins });
    else if (mins < 48 * 60) label = t('updated_hours', { n: Math.floor(mins / 60) });
    else label = t('updated_days', { n: Math.floor(mins / 1440) });
    txt.textContent = label;
    box.title = new Date(t0).toLocaleString();
    box.classList.remove('hidden');
    box.classList.toggle('is-old', mins > 4 * 24 * 60);   // older than 4 days: shown in amber
}
setInterval(renderLastUpdated, 60000);

// =====================================================================
//  我的常買 (regular items): matched against every week's specials.
//  Saved with the 澳洲打工度假資訊平台 account service (window.OZWH, loaded from the hub):
//  sign-in is paused (2026-10-19), so the list stays in this browser. If the service cannot
//  load, this browser keeps the list as before (FAV_KEY).
// =====================================================================
const FAV_KEY = 'favorites_v1';
const FAV_MOVED_KEY = 'favorites_v1_moved';       // the old list has been handed to OZWH
const SITE_URL = 'https://au-supermarket-specials.pages.dev/';
let favOnly = false;
let _favCache = null;

function ozwh() {
    return (window.OZWH && typeof window.OZWH.list === 'function') ? window.OZWH : null;
}
function _localFavorites() {
    try {
        const v = JSON.parse(safeStore.getItem(FAV_KEY) || '[]');
        return Array.isArray(v) ? v.filter(f => f && typeof f === 'object') : [];
    } catch (e) { return []; }
}
// A stable id for the account service (letters, digits and -_.:/ only, at most 120 characters)
function _favHash(s) {
    let a = 0x811c9dc5, b = 0x01000193;
    for (let i = 0; i < s.length; i++) {
        const c = s.charCodeAt(i);
        a = Math.imul(a ^ c, 16777619) >>> 0;
        b = Math.imul(b ^ c, 2246822519) >>> 0;
    }
    return a.toString(36) + b.toString(36);
}
function favId(f) {
    if (f.type === 'product') {
        const slug = String(f.key || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
        return 'p:' + (slug.length <= 100 && slug === String(f.key).replace(/\s+/g, '-') ? slug : slug.slice(0, 80) + '.' + _favHash(String(f.key)));
    }
    return 'q:' + _favHash(normalizeSearchText(f.q || ''));
}
function favToItem(f) {
    const isProduct = f.type === 'product';
    const img = isProduct && /^https:\/\//.test(f.image || '') ? f.image : undefined;
    return {
        id: favId(f),
        title: isProduct ? (f.zh || f.title) : `搜尋「${f.q}」`,
        url: SITE_URL + '?q=' + encodeURIComponent(isProduct ? f.title : f.q),
        meta: { sub: isProduct ? `${f.store || '超市'}・常購商品` : '超市特價・收藏的搜尋', img, fav: f },
    };
}
function loadFavorites() {
    if (!_favCache) {
        const o = ozwh();
        _favCache = o ? o.list('save').map(it => it.meta && it.meta.fav).filter(f => f && typeof f === 'object')
                      : _localFavorites();
    }
    return _favCache.slice();
}
function saveFavorites(list) {
    _favCache = null;
    const o = ozwh();
    if (!o) { try { safeStore.setItem(FAV_KEY, JSON.stringify(list)); } catch (e) {} return; }
    const want = new Map(list.map(f => [favId(f), f]));
    const have = new Set(o.list('save').map(it => it.id));
    for (const id of have) if (!want.has(id)) o.remove('save', id);
    // added oldest first, so the newest ends up first in the list (the service lists newest first)
    [...want.entries()].reverse().forEach(([id, f]) => { if (!have.has(id)) o.add('save', favToItem(f)); });
    _favCache = null;
}
// First visit with the account service: the list this browser kept so far moves into it, once
function moveOldFavorites() {
    const o = ozwh();
    if (!o) return;
    try {
        if (safeStore.getItem(FAV_MOVED_KEY) === '1') return;
        const old = _localFavorites();
        old.slice().reverse().forEach(f => { const it = favToItem(f); if (!o.has('save', it.id)) o.add('save', it); });
        safeStore.setItem(FAV_MOVED_KEY, '1');
    } catch (e) {}
    _favCache = null;
}
// The list changed (also on another tab of this site): draw everything again
let _favRedrawTimer = null;
function onFavoritesChanged() {
    _favCache = null;
    clearTimeout(_favRedrawTimer);
    _favRedrawTimer = setTimeout(() => {
        const keys = new Set(loadFavorites().filter(f => f.type === 'product').map(f => f.key));
        document.querySelectorAll('.p-fav[data-fav-key]').forEach(b => setFavButton(b, keys.has(b.dataset.favKey)));
        updateModalFavButton();
        renderFavPanel();
        renderFavSearchButton();
        const box = document.getElementById('favManager');
        if (box && !box.classList.contains('hidden')) openFavManager();
        if (favOnly) loadSpecials();
    }, 50);
}
function initAccount() {
    const o = ozwh();
    if (!o) return;
    moveOldFavorites();
    o.onChange(onFavoritesChanged);
    if (o.ready && o.ready.then) o.ready.then(() => { moveOldFavorites(); onFavoritesChanged(); });
}
// Links from the hub's "我的收藏" page open the site with that search: ?q=...
function applyUrlSearch() {
    try {
        const q = (new URLSearchParams(location.search).get('q') || '').trim().slice(0, 100);
        if (q) setSearch(q);
    } catch (e) {}
}
function favProductKey(item) {
    return getCoreProductKey(item);
}
function isFavoriteProduct(item) {
    const key = favProductKey(item);
    return !!key && loadFavorites().some(f => f.type === 'product' && f.key === key);
}
function isFavoriteSearch(q) {
    const n = normalizeSearchText(q);
    return !!n && loadFavorites().some(f => f.type === 'keyword' && normalizeSearchText(f.q) === n);
}

function toggleFavoriteProduct(item, btn) {
    const key = favProductKey(item);
    if (!key) return;
    let list = loadFavorites();
    const exists = list.some(f => f.type === 'product' && f.key === key);
    if (exists) {
        list = list.filter(f => !(f.type === 'product' && f.key === key));
        showToast(t('fav_removed'), 'fa-heart-crack');
    } else {
        const tr = getProductTranslation(item, 'zh');
        list.unshift({ type: 'product', key, title: item.title, zh: tr || '', image: item.image_url || '', store: item.store, added: Date.now() });
        showToast(t('fav_added'), 'fa-heart');
        trackInterest(item, 'f');
    }
    saveFavorites(list);
    document.querySelectorAll(`.p-fav[data-fav-key="${CSS.escape(key)}"]`).forEach(b => setFavButton(b, !exists));
    if (btn && !btn.dataset.favKey) setFavButton(btn, !exists);
    updateModalFavButton();
    renderFavPanel();
    if (favOnly) loadSpecials();
}

function toggleFavoriteSearch() {
    const q = (currentSearch || '').trim();
    if (!q) return;
    let list = loadFavorites();
    const n = normalizeSearchText(q);
    if (isFavoriteSearch(q)) {
        list = list.filter(f => !(f.type === 'keyword' && normalizeSearchText(f.q) === n));
        showToast(t('fav_removed'), 'fa-heart-crack');
    } else {
        list.unshift({ type: 'keyword', q, added: Date.now() });
        showToast(t('fav_added'), 'fa-heart');
    }
    saveFavorites(list);
    renderFavSearchButton();
    renderFavPanel();
}

function setFavButton(btn, on) {
    btn.classList.toggle('is-on', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.title = t(on ? 'fav_remove' : 'fav_add');
    btn.setAttribute('aria-label', btn.title);
    const i = btn.querySelector('i');
    if (i) i.className = on ? 'fa-solid fa-heart' : 'fa-regular fa-heart';
}

// Which specials match the saved regulars?
let _favMatchCache = { key: '', list: null, result: [] };
function matchFavorites(items) {
    const favs = loadFavorites();
    if (!favs.length) return [];
    // same favourites + same product list = same answer (this runs on every filter change)
    const key = JSON.stringify(favs);
    if (_favMatchCache.list === items && _favMatchCache.key === key) return _favMatchCache.result;
    const result = _matchFavoritesNow(items, favs);
    _favMatchCache = { key, list: items, result };
    return result;
}
function _matchFavoritesNow(items, favs) {
    const productKeys = new Set(favs.filter(f => f.type === 'product').map(f => f.key));
    const keywords = favs.filter(f => f.type === 'keyword').map(f => f.q);
    return (items || []).filter(it => {
        if (isRegularPrice(it)) return false;
        if (it.store !== 'ALDI' && (!it.save_amount || it.save_amount <= 0) && !isPlainSpecial(it)) return false;
        if (productKeys.has(favProductKey(it))) return true;
        return keywords.some(q => favKeywordMatch(it, q));
    });
}

// A saved search like "牛奶" should only catch real milk (dairy/drinks), not milk chocolate
function favKeywordMatch(item, q) {
    if (scoreSearchMatch(item, q) <= 0) return false;
    const terms = parseSearchTerms(q);
    const group = terms.length === 1 ? _groupOf(terms[0]) : null;
    if (group && group.cat && group.cat.length) return group.cat.includes(item.category);
    return true;
}

function renderFavPanel() {
    const panel = document.getElementById('favPanel');
    if (!panel) return;
    const favs = loadFavorites();
    let hintDismissed = false;
    try { hintDismissed = safeStore.getItem('fav_hint_dismissed') === '1'; } catch (e) {}

    if (!favs.length) {
        if (hintDismissed) { panel.classList.add('hidden'); return; }
        panel.innerHTML = `
            <div class="fav-hint">
                <i class="fa-regular fa-heart"></i>
                <span>${t('fav_hint')}</span>
                <button type="button" class="icon-btn border-0" aria-label="${t('aria_close')}" onclick="try{safeStore.setItem('fav_hint_dismissed','1')}catch(e){}; renderFavPanel()"><i class="fa-solid fa-xmark text-[12px]"></i></button>
            </div>`;
        panel.classList.remove('hidden');
        return;
    }
    const all = staticSpecials || [];
    const cur = matchFavorites(all.filter(it => it.period === 'current'));
    const nxt = matchFavorites(all.filter(it => it.period === 'next'));
    const esc = (v) => String(v || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
    const sub = cur.length ? t('fav_this_week', { n: cur.length }) : t('fav_none_this_week');
    const nextTxt = nxt.length ? ` · ${t('fav_next_week', { n: nxt.length })}` : '';
    const minis = cur.slice(0, 20).map(it => {
        const p = parseSupermarketPrice(it.price_display, it.price);
        const name = getProductTranslation(it, currentLang) || it.title;
        const dot = storeDotClass(it.store);
        return `<button type="button" class="fav-mini" data-id="${esc(it.id)}">
                    <span class="fav-mini-img"><img src="${esc(it.image_url || DEFAULT_FALLBACK_IMG)}" alt="" loading="lazy" onerror="this.onerror=null;this.src=DEFAULT_FALLBACK_IMG"></span>
                    <span class="fav-mini-name">${esc(name)}</span>
                    <span class="fav-mini-price num"><i class="store-dot ${dot}"></i>$${p.dollars}.${p.cents}</span>
                </button>`;
    }).join('');
    panel.innerHTML = `
        <div class="fav-head">
            <div class="min-w-0">
                <div class="fav-title"><i class="fa-solid fa-heart"></i>${t('fav_title')}</div>
                <div class="fav-sub">${sub}${nextTxt}</div>
            </div>
            <div class="flex items-center gap-2 shrink-0">
                ${cur.length ? `<button type="button" class="toggle-pill ${favOnly ? 'is-on-accent' : ''}" onclick="toggleFavOnly()">${t('fav_view_all')}</button>` : ''}
                <button type="button" class="toggle-pill" onclick="openFavManager()">${t('fav_manage')}</button>
            </div>
        </div>
        ${cur.length ? `<div class="fav-row no-scrollbar">${minis}</div>` : ''}`;
    panel.querySelectorAll('.fav-mini').forEach(b => {
        b.onclick = () => {
            const it = all.find(x => String(x.id) === b.dataset.id);
            if (it) openProductModal(it);
        };
    });
    panel.classList.remove('hidden');
}

function toggleFavOnly() {
    favOnly = !favOnly;
    if (favOnly && currentPeriod !== 'current') selectPeriod('current');
    renderFavPanel();
    loadSpecials();
    if (favOnly) {
        const target = document.getElementById('resultsCountText');
        if (target) window.scrollTo({ top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - 140), behavior: 'smooth' });
    }
}

function renderFavSearchButton() {
    const btn = document.getElementById('favSearchBtn');
    if (!btn) return;
    const q = (currentSearch || '').trim();
    btn.classList.toggle('hidden', !q);
    if (!q) return;
    const on = isFavoriteSearch(q);
    btn.classList.toggle('is-on-accent', on);
    btn.innerHTML = `<i class="${on ? 'fa-solid' : 'fa-regular'} fa-heart"></i><span>${t(on ? 'fav_search_saved' : 'fav_save_search')}</span>`;
}

function updateModalFavButton() {
    const btn = document.getElementById('modalFavBtn');
    if (btn && currentModalItem) setFavButton(btn, isFavoriteProduct(currentModalItem));
}

function openFavManager() {
    const box = document.getElementById('favManager');
    const list = document.getElementById('favManagerList');
    if (!box || !list) return;
    const favs = loadFavorites();
    const esc = (v) => String(v || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
    list.innerHTML = favs.length ? favs.map((f, i) => `
        <div class="list-item justify-between">
            <div class="flex items-center gap-3 min-w-0">
                ${f.type === 'product'
                    ? `<span class="w-11 h-11 rounded-lg shrink-0 flex items-center justify-center overflow-hidden" style="background:#fff;border:1px solid var(--line)"><img src="${esc(f.image || DEFAULT_FALLBACK_IMG)}" alt="" class="max-w-full max-h-full object-contain" onerror="this.onerror=null;this.src=DEFAULT_FALLBACK_IMG"></span>`
                    : `<span class="w-11 h-11 rounded-lg shrink-0 flex items-center justify-center panel-2 t-ink-2"><i class="fa-solid fa-magnifying-glass"></i></span>`}
                <div class="min-w-0">
                    <div class="text-[14px] font-medium t-ink truncate">${f.type === 'product' ? esc((currentLang === 'zh' && f.zh) ? f.zh : f.title) : '「' + esc(f.q) + '」'}</div>
                    <div class="text-[12px] t-ink-3 truncate">${f.type === 'product' ? esc(f.store || '') : t('fav_keyword')}</div>
                </div>
            </div>
            <button type="button" class="icon-btn shrink-0" aria-label="${t('fav_remove')}" onclick="removeFavoriteAt(${i})"><i class="fa-regular fa-trash-can text-[13px]"></i></button>
        </div>`).join('') : `<p class="text-[14px] t-ink-3 text-center py-10">${t('fav_empty')}</p>`;
    const wasHidden = box.classList.contains('hidden');
    box.classList.remove('hidden');
    document.getElementById('favManagerBackdrop').classList.remove('hidden');
    lockPage();
    if (wasHidden) { try { history.pushState({ overlay: 'fav' }, ''); } catch (e) {} }
}
function closeFavManager() {
    const box = document.getElementById('favManager');
    const wasOpen = !box.classList.contains('hidden');
    box.classList.add('hidden');
    document.getElementById('favManagerBackdrop').classList.add('hidden');
    unlockPage();
    if (wasOpen && !_closingFromBack && history.state && history.state.overlay === 'fav') history.back();
}
function removeFavoriteAt(i) {
    const list = loadFavorites();
    list.splice(i, 1);
    saveFavorites(list);
    if (!list.length) favOnly = false;      // nothing left to filter by
    openFavManager();
    renderFavPanel();
    renderProductsCurrent();
    renderFavSearchButton();
    if (favOnly) loadSpecials();
}
function clearAllFavorites() {
    saveFavorites([]);
    favOnly = false;
    closeFavManager();
    renderFavPanel();
    renderProductsCurrent();
    renderFavSearchButton();
    loadSpecials();
}

// Period / Week Switcher
function selectPeriod(period) {
    if (currentPeriod === period) return;
    currentPeriod = period;

    const btnCurr = document.getElementById('tabPeriodCurrent');
    const btnNext = document.getElementById('tabPeriodNext');
    if (btnCurr) btnCurr.classList.toggle('is-active', period === 'current');
    if (btnNext) btnNext.classList.toggle('is-active', period !== 'current');

    updateStatsDisplay();
    loadSpecials();
}

// 1/2 Price Pill Toggle
function toggleHalfPricePill() {
    const checkbox = document.getElementById('halfPriceOnly');
    if (!checkbox) return;
    checkbox.checked = !checkbox.checked;
    updateHalfPricePillStyle();
    loadSpecials();
}

// 比價: only what at least one other supermarket has too (the same product, or the same kind per kg / litre / item)
let cmpOnly = false;
let cmpGroupOf = new Map();     // item -> its compare group {key, items, stores}, rebuilt on every load
let cmpHalfOn = false, lastCmpGroups = 0;
// turned on by the sort menu's 同款放一起比價 ("same"); the box above the list can turn it off again
function toggleCmpOnly() {
    const sel = document.getElementById('sortSelect');
    if (sel) sel.value = (sel.value === 'same') ? 'relevance' : 'same';
    loadSpecials();
}

// The 三家比價 box at the top of the page: turns comparing on and jumps to the grouped list (or turns it off)
function cmpBannerGo() {
    const turningOn = !cmpOnly;
    toggleCmpOnly();
    if (!turningOn) return;
    setTimeout(() => {
        const target = document.getElementById('cmpExplain') || document.getElementById('productsGrid');
        if (target) window.scrollTo({ top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - 150), behavior: 'smooth' });
    }, 350);
}

// First visit: a one-line tip under the search box; 知道了 (or the 4th visit) hides it for good
function dismissFirstTip() {
    const el = document.getElementById('firstTip');
    if (el) el.hidden = true;
    try { localStorage.setItem('firstTipDone', '1'); } catch (e) {}
}
(function initFirstTip() {
    const show = () => {
        const el = document.getElementById('firstTip');
        if (!el) return;
        try {
            if (localStorage.getItem('firstTipDone')) return;
            const n = +(localStorage.getItem('firstTipSeen') || 0) + 1;
            localStorage.setItem('firstTipSeen', String(n));
            if (n > 3) { localStorage.setItem('firstTipDone', '1'); return; }
        } catch (e) {}
        el.hidden = false;
    };
    document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', show) : show();
})();

// Phones: price type, 1/2 price and sort fold under one button (always shown on wider screens)
function toggleFilters() {
    const open = document.getElementById('moreFilters').classList.toggle('is-open');
    document.getElementById('filterToggle').setAttribute('aria-expanded', String(open));
}
function updateFilterCount() {
    const el = document.getElementById('filterCount');
    if (!el) return;
    const n = (priceType !== 'all') + document.getElementById('halfPriceOnly').checked + (document.getElementById('sortSelect').value !== 'relevance');
    el.textContent = n; el.hidden = !n;
    updateClearAllBtn();
}

// 清除全部: one tap puts every choice back to how the page opens (all supermarkets, all categories, no search,
// all price types, no half-price-only, 本週熱門 order, no favourites filter). Shown only when something is set.
function hasActiveChoices() {
    const half = document.getElementById('halfPriceOnly');
    const sort = document.getElementById('sortSelect');
    return currentStore !== 'All' || currentCategory !== 'all' || !!(currentSearch || '').trim() || priceType !== 'all' ||
        !!(half && half.checked) || !!(sort && sort.value !== 'relevance') || favOnly;
}
function updateClearAllBtn() {
    const btn = document.getElementById('clearAllBtn');
    if (btn) btn.hidden = !hasActiveChoices();
}
function clearAllFilters() {
    currentStore = 'All';
    document.querySelectorAll('.store-tab').forEach(tab => tab.classList.toggle('is-active', tab.dataset.store === 'All'));
    currentCategory = 'all';
    renderCategoryBar();
    const bar = document.getElementById('categoryBar');
    if (bar) bar.scrollTo({ left: 0 });
    const input = document.getElementById('searchInput');
    if (input) input.value = '';
    currentSearch = '';
    const clearBtn = document.getElementById('clearSearchBtn');
    if (clearBtn) clearBtn.classList.add('hidden');
    renderSearchSuggestions();
    priceType = 'all';
    document.querySelectorAll('.type-tab').forEach(tab => tab.classList.toggle('is-active', tab.dataset.type === 'all'));
    const half = document.getElementById('halfPriceOnly');
    if (half) half.checked = false;
    updateHalfPricePillStyle();
    const sort = document.getElementById('sortSelect');
    if (sort) sort.value = 'relevance';
    if (favOnly) { favOnly = false; renderFavPanel(); }
    // a link with ?q= would bring the search back on reload
    try {
        const u = new URL(location.href);
        if (u.searchParams.has('q')) { u.searchParams.delete('q'); history.replaceState(history.state, '', u.pathname + u.search + u.hash); }
    } catch (e) {}
    loadSpecials();
    showToast(t('clear_all_done'));
}

function updateHalfPricePillStyle() {
    const checkbox = document.getElementById('halfPriceOnly');
    const pill = document.getElementById('halfPricePill');
    if (!checkbox || !pill) return;
    pill.classList.toggle('is-on', checkbox.checked);
}

// Hardware / Kitchenware Appliance Guard (Strictly exclude from grocery bestsellers)
const APPLIANCE_HARDWARE_REGEX = /\b(kettle\s*\d|electric\s*toothbrush|toothbrush\s*handle|saucepan|frypan|cookware|knife\s*block|toaster|air\s*fryer|steam\s*iron|vacuum|pillow|quilt|bedsheet|blanket|storage\s*box|clothes\s*airer|pressure\s*cooker|slow\s*cooker|blender|mixer|armor\s*all|car\s*wash|motor\s*oil|windscreen|protectant\s*spray|tyre\s*shine)\b/i;

// Tier 1: Australia's #1 National Consumer Superstars (Highest weekly supermarket grocery unit volume)
const SUPERSTAR_REGEX = /\b(shapes|red\s*rock\s*deli|coca-cola|coke|doritos|smith'?s|tim\s*tam|cadbury|magnum|drumstick|connoisseur|moccona|omo|cold\s*power|weet-bix|milo|vegemite|chobani|bega|western\s*star|dare|up\s*&\s*go|quilton|sorbent|morning\s*fresh|primo\s*(?:rindless|bacon|ham)|heinz\s*(?:ketchup|baked|beans|soup)|natural\s*confectionery|sour\s*patch|birds\s*eye|mccain|twinings|la\s*famiglia|helga'?s|tip\s*top|barilla|cobram\s*estate)\b|\bfinish\s*(?:quantum|powerball|ultimate|all\s*in\s*1|dishwasher|rinse\s*aid|tablets?|capsules?)\b|\bfairy\s*(?:platinum|dish|clean|laundry|capsules?|tablets?|wash)\b/i;

// Comprehensive Australian Supermarket Best-Sellers & Consumer Favorites Index
const POPULAR_REGEX = /\b(tim\s*tam|arnott'?s|shapes|jatz|clix|teevee|wagon\s*wheels?|cadbury|favourites|roses|twirl|flake|marvellous|red\s*rock(\s*deli)?|smith'?s|doritos|kettle\s*(?:chips?|potato|brand|sea\s*salt|honey)|cheezels|grain\s*waves|twisties|burger\s*rings|pods|maltesers|m&m'?s|skittles|allen'?s|lindt|ferrero|kinder|nutella|biscoff|oreo|kit\s*kat|mars|snickers|twix|pringles|weet-bix|sanitarium|corn\s*flakes|nutri-grain|coco\s*pops|special\s*k|sultana\s*bran|froot\s*loops|milo|nesquik|vegemite|promite|moccona|nescafe|vittoria|lavazza|grinders|l'or|starbucks|twinings|lipton|dilmah|tetley|bushells|carman'?s|uncle\s*tobys|barilla|san\s*remo|leggo'?s|dolmio|heinz|masterfoods|praise|hellmann'?s|sirena|john\s*west|greenseas|cobram\s*estate|moro|bertolli|crisco|campbell'?s|spam|old\s*el\s*paso|coca-cola|coke|pepsi|solo|sunkist|mountain\s*dew|7up|sprite|fanta|schweppes|bundaberg|mount\s*franklin|pump|cool\s*ridge|san\s*pellegrino|kirks|golden\s*circle|daily\s*juice|v\s*energy|red\s*bull|monster|dare|farmers\s*union\s*iced\s*coffee|oak\s*milk|ice\s*break|up\s*&\s*go|bega|mainland|cheer|cracker\s*barrel|mersey\s*valley|chobani|gippsland|dairy\s*farmers|jalna|western\s*star|lurpak|devondale|flora|nuttelex|philadelphia|perfect\s*italiano|d'orsogna|primo|don|magnum|cornetto|golden\s*gaytime|paddle\s*pop|blue\s*ribbon|connoisseur|peters|drumstick|maxibon|ben\s*&\s*jerry'?s|h[aä]agen-dazs|bulla|weis|birds\s*eye|ingham'?s|steggles|four'?n\s*twenty|patties|sara\s*lee|mccain|tip\s*top|helga|abbott|la\s*famiglia|wonder\s*white|mighty\s*soft|mr\s*kipling|finish\s*(?:quantum|powerball|ultimate|all\s*in\s*1|dishwasher|rinse)|fairy\s*(?:platinum|dish|clean|laundry|capsules?|tablets?)|omo|dynamo|cold\s*power|radiant|biozet|comfort|fluffy|cuddly|morning\s*fresh|dawn|palmolive|pine\s*o\s*cleen|dettol|domestos|harpic|duck|bref|ajax|glen\s*20|quilton|sorbent|kleenex|viva|handee|glad|swisse|blackmores|nature'?s\s*own|cenovis|centrum|berocca|colgate|oral-b|sensodyne|listerine|rexona|nivea|dove|lynx|gillette|schick|head\s*&\s*shoulders|pantene|l'or[eé]al|garnier|sunsilk|tresemme|radox|aveeno|cetaphil|qv|cancer\s*council|banana\s*boat|huggies|babylove|curash|bananas?|hass\s*avocados?|pink\s*lady\s*apples?|strawberries|blueberries|carrots?|potatoes?|broccoli|chicken\s*breast|beef\s*mince|rump\s*steak|rib\s*eye|atlantic\s*salmon|tiger\s*prawns?)\b/i;

function isItemPopular(it) {
    if (!it) return false;
    const title = it.title || '';
    if (APPLIANCE_HARDWARE_REGEX.test(title)) return false;
    if (/fairy\s*floss/i.test(title)) return false;
    // The data file marks only the top ~10% per category (max 2 per brand) as popular.
    if (typeof it.is_popular === 'boolean') return it.is_popular;
    if (it.is_popular === 1 || it.is_popular === 0) return it.is_popular === 1;
    return POPULAR_REGEX.test(title);
}

function calculatePopularityScore(it) {
    if (!it) return -999;
    if (typeof it.popularity_score === 'number' && it.popularity_score !== 0) {
        return it.popularity_score;
    }
    const title = it.title || '';
    if (APPLIANCE_HARDWARE_REGEX.test(title)) return -999;
    const isFairyFloss = /fairy\s*floss/i.test(title);
    
    let score = 0;
    if (SUPERSTAR_REGEX.test(title) && !isFairyFloss) {
        score += 200;
    } else if (POPULAR_REGEX.test(title) && !isFairyFloss) {
        score += 120;
    } else if (it.is_popular && !isFairyFloss) {
        score += 60;
    } else {
        return 0;
    }

    const price = typeof it.price === 'number' ? it.price : parseFloat(it.price) || 0;
    const was = typeof it.was_price === 'number' ? it.was_price : parseFloat(it.was_price) || 0;
    const save = typeof it.save_amount === 'number' ? it.save_amount : parseFloat(it.save_amount) || 0;
    const isHalf = isItemHalfPrice(it);

    if (isHalf) {
        score += 60;
    } else if (save > 0 && was > 0 && (save / was) >= 0.3) {
        score += 30;
    }

    if (price >= 1 && price <= 6) {
        score += 50;
    } else if (price > 6 && price <= 15) {
        score += 35;
    } else if (price > 15 && price <= 30) {
        score += 15;
    } else if (price > 30) {
        score -= 20;
    }

    if (was > 0 && save > 0) {
        score += Math.round((save / was) * 10);
    }

    // Category weighting for balanced supermarket popularity
    const cat = it.category || '';
    if (['bakery', 'produce', 'meat', 'dairy_eggs', 'seafood'].includes(cat)) {
        score += 25;
    } else if (['snacks', 'drinks', 'frozen', 'pantry'].includes(cat)) {
        score += 15;
    } else if (['household', 'health_vitamins'].includes(cat)) {
        score -= 10;
    }

    return score;
}

const KNOWN_SUPERMARKET_BRANDS = [
    'cadbury', 'arnott', 'shapes', 'tim tam', 'smith', 'red rock deli', 'doritos', 'kettle',
    'coca-cola', 'coke', 'pepsi', 'up&go', 'dare', 'chobani', 'bega', 'western star',
    'connoisseur', 'magnum', 'drumstick', 'peters', 'bulla', 'weis', 'ben & jerry',
    'birds eye', 'mccain', 'lavazza', 'moccona', 'nescafe', 'starbucks', 'vittoria', "l'or",
    'twinings', 'dilmah', 'tetley', 'omo', 'cold power', 'finish', 'fairy', 'morning fresh',
    'quilton', 'sorbent', 'kleenex', 'viva', 'ajax', 'harpic', 'bref', 'duck', 'cuddly', 'fluffy',
    'comfort', 'radiant', 'palmolive', 'colgate', 'oral-b', 'sensodyne', 'gillette', 'schick',
    'dettol', 'rexona', 'lynx', 'nivea', 'dove', 'garnier', 'mcobeauty', 'swisse', 'blackmores',
    "nature's own", 'cenovis', 'berocca', 'primo', 'don', "d'orsogna", 'weet-bix', 'sanitarium',
    'milo', 'vegemite', 'barilla', 'san remo', 'leggo', 'dolmio', 'cobram estate', 'moro',
    'la famiglia', 'helga', 'tip top', 'abbott', 'wonder white', 'sirena', 'john west',
    'greenseas', "four'n twenty", 'patties', 'carman', 'uncle tobys', 'kellogg',
    'kraft', 'philadelphia', 'lurpak', 'devondale', 'mainland', 'meredith dairy',
    'jalna', 'gippsland', 'danone', 'yoplait', 'nudie', 'daily juice', 'bundaberg',
    'red bull', 'monster', 'v energy', 'gatorade', 'powerade', 'schweppes', 'kirks',
    'mount franklin', 'pump', 'armor all', 'pine o cleen', 'bushman', 'aerogard'
];

function getProductFamilyKey(title) {
    const t = (title || '').toLowerCase();
    for (const b of KNOWN_SUPERMARKET_BRANDS) {
        if (t.includes(b)) return b;
    }
    const words = t.replace(/[^a-z0-9\s]/g, ' ').split(/\s+/).filter(Boolean);
    return words[0] || 'generic';
}

function createDiverseBestSellers(items) {
    if (!items || items.length <= 1) return items;

    // Strictly filter to genuine popular items ("不熱門就不用列入")
    const popularOnly = items.filter(it => isItemPopular(it) && calculatePopularityScore(it) > 0);
    if (popularOnly.length <= 1) return popularOnly;

    const brandCounts = new Map();
    const result = [];
    const isMultiCategory = new Set(popularOnly.map(x => x.category)).size > 2;

    if (isMultiCategory) {
        const CATEGORY_TARGETS = {
            'snacks': 16,
            'drinks': 16,
            'pantry': 12,
            'dairy_eggs': 10,
            'frozen': 10,
            'household': 8,
            'meat': 8,
            'bakery': 6,
            'health_vitamins': 6,
            'produce': 5,
            'seafood': 3
        };

        const byCat = {};
        for (const it of popularOnly) {
            const cat = it.category || 'other';
            if (!byCat[cat]) byCat[cat] = [];
            byCat[cat].push(it);
        }

        // Pass 1: Select up to category targets with max 2 per brand
        for (const [cat, target] of Object.entries(CATEGORY_TARGETS)) {
            const catList = byCat[cat] || [];
            let picked = 0;
            for (const it of catList) {
                if (picked >= target) break;
                const fam = getProductFamilyKey(it.title);
                const count = brandCounts.get(fam) || 0;
                if (count < 2) {
                    result.push(it);
                    brandCounts.set(fam, count + 1);
                    picked++;
                }
            }
        }

        // Pass 2: Fill remaining popular items (strictly max 2 per brand)
        const pickedSet = new Set(result);
        for (const it of popularOnly) {
            if (pickedSet.has(it)) continue;
            const fam = getProductFamilyKey(it.title);
            const count = brandCounts.get(fam) || 0;
            if (count < 2) {
                result.push(it);
                brandCounts.set(fam, count + 1);
                pickedSet.add(it);
            }
        }

        // Strictly sort by popularity score descending! ("越熱門的越上面 以此類推")
        result.sort((a, b) => {
            const scoreA = calculatePopularityScore(a);
            const scoreB = calculatePopularityScore(b);
            if (scoreB !== scoreA) return scoreB - scoreA;
            return (b.save_amount || 0) - (a.save_amount || 0);
        });

        return result;
    } else {
        // Single category view: max 2 per brand family
        for (const it of popularOnly) {
            const fam = getProductFamilyKey(it.title);
            const count = brandCounts.get(fam) || 0;
            if (count < 2) {
                result.push(it);
                brandCounts.set(fam, count + 1);
            }
        }

        result.sort((a, b) => {
            const scoreA = calculatePopularityScore(a);
            const scoreB = calculatePopularityScore(b);
            if (scoreB !== scoreA) return scoreB - scoreA;
            return (b.save_amount || 0) - (a.save_amount || 0);
        });

        return result;
    }
}

// Product Series Clustering (Groups identical product lines with different flavors/variants together)
function getProductSeriesKey(item) {
    if (!item) return '';
    if (item._seriesKey !== undefined) return item._seriesKey;      // computed once per product
    return (item._seriesKey = _computeSeriesKey(item));
}
function _computeSeriesKey(item) {
    let title = (item.title || '').toLowerCase()
        .replace(/['’]/g, '')
        .replace(/\b\d+([.-]\d+)?\s*(g|kg|ml|l|litre|liter|pack|pk|s|pieces|tablets|capsules|sheets|wipes)\b/gi, ' ')
        .replace(/\b\d+\s*[-–]\s*\d+\s*(g|kg|ml|l|litre|liter|pack|pk|s)?\b/gi, ' ')
        .replace(/\bpk\s*\d+([.-]\d+)?\b/gi, ' ')
        .replace(/\b\d+\s*pk\b/gi, ' ')
        .replace(/[^\w\s]/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();

    if (title.includes('cadbury')) {
        if (title.includes('favourites')) return 'cadbury_favourites';
        if (title.includes('roses')) return 'cadbury_roses';
        if (title.includes('chocolate block') || title.includes('block')) return 'cadbury_blocks';
        if (title.includes('bar') || item.price <= 2.0) return 'cadbury_chocolate_bars';
        return 'cadbury_general';
    }
    if (title.includes('smith')) {
        if (title.includes('chips') || title.includes('crinkle')) return 'smiths_chips';
        return 'smiths_general';
    }
    if (title.includes('red rock deli')) {
        if (title.includes('chips')) return 'red_rock_deli_chips';
        if (title.includes('dip')) return 'red_rock_deli_dip';
        if (title.includes('crackers')) return 'red_rock_deli_crackers';
        return 'red_rock_deli_general';
    }
    if (title.includes('connoisseur')) return 'connoisseur_ice_cream';
    if (title.includes('magnum')) return 'magnum_ice_cream';
    if (title.includes('twinings')) return 'twinings_tea';
    if (title.includes('rexona')) return 'rexona_deodorant';
    if (title.includes('dove')) return 'dove_personal_care';
    if (title.includes('nivea')) return 'nivea_personal_care';
    if (title.includes('head & shoulders') || title.includes('head shoulders')) return 'head_shoulders_haircare';
    if (title.includes('pantene')) return 'pantene_haircare';
    if (title.includes('colgate')) return 'colgate_oralcare';
    if (title.includes('oral b') || title.includes('oral-b')) return 'oralb_oralcare';
    if (title.includes('morning fresh')) return 'morning_fresh_dish';
    if (title.includes('fairy')) return 'fairy_dish';
    if (title.includes('finish')) return 'finish_dish';
    if (title.includes('omo')) return 'omo_laundry';
    if (title.includes('cold power')) return 'cold_power_laundry';
    if (title.includes('dynamo')) return 'dynamo_laundry';
    if (title.includes('earthwise')) return 'earthwise_household';
    if (title.includes('quilton')) return 'quilton_paper';
    if (title.includes('sorbent')) return 'sorbent_paper';
    if (title.includes('kleenex')) return 'kleenex_paper';
    if (title.includes('gippsland')) return 'gippsland_dairy';
    if (title.includes('chobani')) return 'chobani_yoghurt';
    if (title.includes('dare')) return 'dare_iced_coffee';
    if (title.includes('ocean blue')) return 'ocean_blue_seafood';
    if (title.includes('doritos')) return 'doritos_chips';
    if (title.includes('tim tam')) return 'tim_tam';
    if (title.includes('shapes')) return 'arnotts_shapes';
    if (title.includes('vita gummies') || (title.includes('natures way') && title.includes('gummies'))) return 'natures_way_vita_gummies';
    if (title.includes('swisse')) return 'swisse_vitamins';
    if (title.includes('blackmores')) return 'blackmores_vitamins';
    if (title.includes('cenovis')) return 'cenovis_vitamins';
    if (title.includes('milo')) return 'milo_products';
    if (title.includes('moccona')) return 'moccona_coffee';
    if (title.includes('kewpie')) return 'kewpie_condiments';

    const variants = [
        'salt & vinegar', 'salt and vinegar', 'cheese & onion', 'cheese and onion',
        'sour cream & chives', 'sweet chilli & sour cream', 'sour cream', 'sweet chilli',
        'original', 'bbq', 'barbecue', 'lightly salted', 'sea salt', 'cracked pepper',
        'honey soy chicken', 'honey soy & chicken', 'supreme', 'cheese supreme', 'nacho cheese',
        'milk chocolate', 'dark chocolate', 'white chocolate', 'caramilk', 'hazelnut',
        'fruit & nut', 'roast almond', 'peppermint', 'caramello', 'caramel',
        'strawberry', 'vanilla', 'raspberry', 'cookies & cream', 'honeycomb', 'almond',
        'double dipped', 'classic clean', 'smooth & silky', 'apple fresh', 'citrus breeze',
        'lemon', 'lime', 'eucalyptus', 'antibacterial', 'sensitive', 'whitening',
        'deep clean', 'total clean', 'extra fresh', 'cool mint', 'fresh mint',
        'english breakfast', 'earl grey', 'green tea', 'peppermint tea', 'chamomile'
    ];
    let genericTitle = title;
    for (const v of variants) {
        genericTitle = genericTitle.replace(new RegExp('\\b' + v + '\\b', 'gi'), ' ');
    }
    const words = genericTitle.replace(/\s+/g, ' ').trim().split(' ').filter(w => w.length > 1);
    return words.slice(0, 3).join('_');
}

// Cluster items by product series (keeps same product with different types together)
function clusterItemsBySeries(items) {
    if (!items || items.length <= 1) return items;
    const groups = new Map();
    items.forEach(item => {
        const key = getProductSeriesKey(item);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(item);
    });

    for (const [k, groupItems] of groups.entries()) {
        groupItems.sort((a, b) => {
            const titleA = (a.title || '').toLowerCase();
            const titleB = (b.title || '').toLowerCase();
            if (titleA < titleB) return -1;
            if (titleA > titleB) return 1;
            return (a.store || '').localeCompare(b.store || '');
        });
    }

    const sortedGroupKeys = Array.from(groups.keys()).sort((k1, k2) => {
        const g1 = groups.get(k1);
        const g2 = groups.get(k2);
        const maxScore1 = Math.max(...g1.map(x => x.popularity_score || 0));
        const maxScore2 = Math.max(...g2.map(x => x.popularity_score || 0));
        if (maxScore2 !== maxScore1) return maxScore2 - maxScore1;
        const maxSave1 = Math.max(...g1.map(x => x.save_amount || 0));
        const maxSave2 = Math.max(...g2.map(x => x.save_amount || 0));
        return maxSave2 - maxSave1;
    });

    // Variety first: every product line shows its best 2 items first, the rest of long lines
    // (e.g. 15 Moccona coffees) follow later, so the first screen is not one single brand.
    const result = [];
    const rest = [];
    sortedGroupKeys.forEach(k => {
        const g = groups.get(k);
        result.push(...g.slice(0, 2));
        rest.push(...g.slice(2));
    });
    result.push(...rest);
    return result;
}

// 超市推薦順序: the supermarkets' own "Recommended" / relevance order (rank = position in Coles' and Woolworths'
// website lists, recorded by the scrapers); products without one (catalogue-only, ALDI) follow as before
function retailerOrder(items) {
    const ranked = items.filter(it => it.rank > 0).sort((a, b) => a.rank - b.rank || _STORE_RANK[a.store] - _STORE_RANK[b.store]);
    return [...ranked, ...popularWithAldi(items.filter(it => !(it.rank > 0)))];
}

// the best sellers only, plus ALDI, which has no specials to rank (its prices are its lowest),
// so it is listed after them instead of dropped
function popularWithAldi(items) {
    const top = createDiverseBestSellers(items.filter(it => isItemPopular(it) && calculatePopularityScore(it) > 0)) || [];
    const topSet = new Set(top);
    const aldi = items.filter(it => it.store === 'ALDI' && !topSet.has(it));
    return [...top, ...clusterItemsBySeries(aldi.filter(it => !isRegularPrice(it))), ...clusterItemsBySeries(aldi.filter(isRegularPrice))];
}

// Opening view: best sellers ("熱門暢銷", max 2 per brand) first, most popular at the top
// (createDiverseBestSellers already sorts them by popularity score); then the rest.
function popularFirst(items) {
    const top = createDiverseBestSellers(items) || [];
    if (!top.length) return [0, 1, 2].flatMap(tier => clusterItemsBySeries(items.filter(it => priceTier(it) === tier)));
    const topSet = new Set(top);
    const rest = items.filter(it => !topSet.has(it));
    // everyday low prices are not specials: after all the specials
    return [...top, ...[0, 1, 2].flatMap(tier => clusterItemsBySeries(rest.filter(it => priceTier(it) === tier)))];
}

// 本週熱門 (default order): the specials Australians discuss most this week (OzBargain votes + comments, matched
// strictly in buzz.py, field 'bz') come first, most discussed on top; everything else keeps the usual order after them
function buzzScore(it) { return (it && it.bz > 0 && !isEverydayPrice(it) && !isRegularPrice(it)) ? it.bz : 0; }
function buzzFirst(items, orderRest) {
    const hot = items.filter(it => buzzScore(it) > 0);
    const rest = hot.length ? items.filter(it => !(buzzScore(it) > 0)) : items;
    hot.sort((a, b) => buzzScore(b) - buzzScore(a) || calculatePopularityScore(b) - calculatePopularityScore(a));
    return [...hot, ...(orderRest ? orderRest(rest) : rest)];
}

// 好吃推薦 (default order, after 本週熱門): products of the brands Australians rate best in Canstar Blue's
// grocery surveys (taste.py: 'tr' = the brand's place 1-3 in that kind of food, 'tc' = the survey). Up to two
// per survey come next, best-rated first, so the first rows show many kinds of food; the rest keep the usual order.
function tasteRank(it) { return (it && it.tr >= 1 && it.tr <= 3 && it.tc && it.tc.s) ? it.tr : 0; }
function tasteFirst(items, orderRest) {
    const groups = new Map();
    for (const it of items) if (tasteRank(it)) {
        if (!groups.has(it.tc.s)) groups.set(it.tc.s, []);
        groups.get(it.tc.s).push(it);
    }
    if (!groups.size) return orderRest ? orderRest(items) : items;
    const top = [];
    for (const g of groups.values()) {
        g.sort((a, b) => tasteRank(a) - tasteRank(b) || calculatePopularityScore(b) - calculatePopularityScore(a));
        top.push(...g.slice(0, 2));
    }
    top.sort((a, b) => tasteRank(a) - tasteRank(b) || calculatePopularityScore(b) - calculatePopularityScore(a));
    const topSet = new Set(top);
    const rest = items.filter(it => !topSet.has(it));
    return [...top, ...(orderRest ? orderRest(rest) : rest)];
}

// 食物在前 (default order): what working-holiday makers come for, cooking first —
// 0 = food to cook and snacks (meat, seafood, fruit & veg, dairy & eggs, bread, rice, pantry, quick meals,
// sweets & snacks), 1 = drinks, 2 = household, health & beauty, pet; each part keeps its own order
const _FOOD_TIER = { g_fresh: 0, g_cook: 0, g_quick: 0, g_sweets: 0, g_drinks: 1 };
function foodTier(it) { const g = TAG_GROUP_OF[tagOf(it)]; return g in _FOOD_TIER ? _FOOD_TIER[g] : 2; }
function foodFirst(items) {
    const parts = [[], [], []];
    for (const it of items) parts[foodTier(it)].push(it);
    return parts.flat();
}

// Sort items by comparator while clustering identical product lines together
function strictSort(items, comparator) {
    return [...items].sort((a, b) => comparator(a, b) || (a.title || '').localeCompare(b.title || ''));
}

function sortAndClusterBySeries(items, comparator) {
    if (!items || items.length <= 1) return items;
    const groups = new Map();
    items.forEach(item => {
        const key = getProductSeriesKey(item);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(item);
    });

    for (const [k, groupItems] of groups.entries()) {
        groupItems.sort((a, b) => {
            const comp = comparator(a, b);
            if (comp !== 0) return comp;
            return (a.title || '').localeCompare(b.title || '');
        });
    }

    const sortedKeys = Array.from(groups.keys()).sort((k1, k2) => {
        const item1 = groups.get(k1)[0];
        const item2 = groups.get(k2)[0];
        return comparator(item1, item2);
    });

    const result = [];
    sortedKeys.forEach(k => result.push(...groups.get(k)));
    return result;
}

// Cross-Supermarket Comparison Core Key
function getCoreProductKey(item) {
    if (!item || !item.title) return '';
    if (item._coreKey !== undefined && item._coreKeyTitle === item.title) return item._coreKey;
    item._coreKeyTitle = item.title;
    return (item._coreKey = _computeCoreKey(item));
}
function _computeCoreKey(item) {
    return item.title.toLowerCase()
        .replace(/['’]/g, '')
        .replace(/\b\d+([.-]\d+)?\s*(g|kg|ml|l|litre|liter|pack|pk|s|pieces|tablets|capsules|sheets|wipes)\b/gi, ' ')
        .replace(/\b\d+\s*[-–]\s*\d+\s*(g|kg|ml|l|litre|liter|pack|pk|s)?\b/gi, ' ')
        .replace(/\bpk\s*\d+([.-]\d+)?\b/gi, ' ')
        .replace(/\b\d+\s*pk\b/gi, ' ')
        .replace(/\b(or|and|&)\b/gi, ' ')
        .replace(/[^\w\s]/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

// Same product at another supermarket: SAME week and SAME size/pack only
// ("Vita Gummies 110 Pack $21" is not compared with "50 pack $11"; this week never with next week)
function getCompareKey(item) {
    if (item._cmpKey !== undefined) return item._cmpKey;
    const t = (item.title || '').toLowerCase()
        .replace(/['’]/g, '')
        .replace(/\b(litres?|liters?)\b/g, 'l').replace(/\bmillilitres?\b/g, 'ml').replace(/\bgrams?\b/g, 'g')
        .replace(/\b(pack|pk|packs)\b/g, 'pk')
        .replace(/(\d+(?:\.\d+)?)\s*(kg|g|ml|l|pk)\b/g, '$1$2')
        .replace(/\bpk\s*(\d+)\b/g, '$1pk')
        .replace(/\b(or|and|&|the|from|varieties|selected)\b/g, ' ')
        .replace(/[^\w\s.]/g, ' ').replace(/\s+/g, ' ').trim();
    item._cmpKey = `${item.period || 'current'}|${t}`;
    return item._cmpKey;
}

// Enriches list with cross-store comparison metadata (once per loaded list): the same product at each other
// store, one per store, by its exact name first, else worded differently (compare.js findSameProducts).
// Prices are per item ("5 for $10.00" is $2.00).
function enrichCrossStoreComparisons(list) {
    if (!list || list.length === 0 || list._enriched) return;
    list._enriched = true;
    const keyMap = new Map();
    list.forEach(it => {
        const k = getCompareKey(it);
        if (!keyMap.has(k)) keyMap.set(k, []);
        keyMap.get(k).push(it);
    });

    list.forEach(it => {
        if (it.store === CW_STORE) { it.cross_store_matches = []; return; }
        const byStore = {}, loose = new Set();
        for (const o of keyMap.get(getCompareKey(it)) || []) {
            if (o.store !== it.store && o.store !== CW_STORE && (!byStore[o.store] || _perItemPrice(o) < _perItemPrice(byStore[o.store]))) byStore[o.store] = o;
        }
        const found = findSameProducts(it, list);
        for (const st in found) {
            if (st === CW_STORE) continue;
            // only when both products point at each other, so the two cards always agree
            if (!byStore[st] && findSameProducts(found[st], list)[it.store] === it) { byStore[st] = found[st]; loose.add(st); }
        }
        // no Woolworths special for it: the Woolworths regular price, by the same both-ways rule (this week only)
        if (!byStore.Woolworths && it.store !== 'Woolworths' && staticRegular.length) {
            const pool = list._regPool || (list._regPool = list.concat(staticRegular));
            const w = findSameProducts(it, pool).Woolworths;
            if (w && w._regular && findSameProducts(w, pool)[it.store] === it) { byStore.Woolworths = w; loose.add('Woolworths'); }
        }
        const matches = Object.values(byStore);
        if (matches.length > 0) {
            it.cross_store_matches = matches.map(other => ({
                ref: other,      // the full product, so tapping it opens the real item (week, dates, translations)
                id: other.id,
                store: other.store,
                title: other.title,
                loose: loose.has(other.store),      // worded differently from this one
                price: _perItemPrice(other),
                was_price: (typeof other.was_price === 'number') ? other.was_price : (parseFloat(other.was_price) || 0),
                save_amount: (typeof other.save_amount === 'number') ? other.save_amount : (parseFloat(other.save_amount) || 0),
                price_display: other.price_display || '',
                unit_price: other.unit_price || '',
                image_url: other.image_url || '',
                product_url: other.product_url || '',
                category: other.category || 'other'
            })).sort((a, b) => a.price - b.price);      // [0] = the cheapest other store
            const other = it.cross_store_matches[0];
            const priceDiff = Math.round((_perItemPrice(it) - other.price) * 100) / 100;
            if (priceDiff < -0.05) {
                it.cross_store_cheaper = true;
                it.cross_store_diff = Math.abs(priceDiff);
            } else if (priceDiff > 0.05) {
                it.cross_store_cheaper = false;
                it.cross_store_diff = priceDiff;
            } else {
                it.cross_store_cheaper = false;
                it.cross_store_diff = 0;
            }
        } else {
            it.cross_store_matches = [];
        }
    });
}

function getCrossStoreBadgeText(item) {
    if (!item.cross_store_matches || item.cross_store_matches.length === 0) return '';
    const other = item.cross_store_matches[0];
    if (item.cross_store_cheaper && item.cross_store_diff > 0) {
        // 「三家中最便宜」 only when all three supermarkets have a price for it
        if (item.cross_store_matches.length >= 2) return t('cmp3_cheapest_of3');
        return t('cross_store_badge_cheaper', { store: other.store, amount: item.cross_store_diff.toFixed(2) });
    } else if (item.cross_store_diff > 0) {
        return t('cross_store_badge_other', { store: other.store, price: other.price.toFixed(2) });
    } else if (item.cross_store_matches.length >= 2) {
        return t('cross_store_badge_both', { price: _perItemPrice(item).toFixed(2) });
    } else {
        // the third supermarket has no price for it, so not 「各超市」
        return t('aldi_cmp_same', { store: other.store });
    }
}


// Everyday low price (Coles "Every Day", Woolworths "Everyday Low Price", ALDI "Lower Prices"): not a discount
// but the lasting shelf price, e.g. the supermarkets' own bread. Shown with a "天天低價" label, after the specials.
function isEverydayPrice(it) {
    if (!it || (it.save_amount || 0) > 0) return false;
    return /^Everyday Low Price/.test(it.discount_desc || '');
}

// Coles' website "SPECIAL" (mostly its own fresh produce): on special, but with no "was" price or saving.
// Shown with a "特價" label; never half price, never copied into next week (scrapers/regions.py SPECIAL_DESC).
function isPlainSpecial(it) {
    return !!it && it.discount_desc === 'Special' && !((it.save_amount || 0) > 0);
}
// Regular shelf price ("一般價"): no discount at all (ALDI's range aisles, Woolworths' regular prices). Listed after
// the specials and everyday low prices, never counted as a special, never in 熱門 or the favourite alerts.
// 一般價, or 最近原價 for a Coles price remembered from before its last special
function regularLabel(it) { return it && it._recent ? t('recent_badge') : t('regular_badge'); }
function recentWeek(day) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day || '');
    if (!m) return '';
    return currentLang === 'en' ? `${+m[3]} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][+m[2] - 1]}`
                                : `${+m[2]}/${+m[3]}`;
}
function isRegularPrice(it) {
    return !!it && !((it.save_amount || 0) > 0) && (it.discount_desc === 'Regular Price' || !!it._regular);
}
function priceTypeOf(it) { return isRegularPrice(it) ? 'regular' : isEverydayPrice(it) ? 'everyday' : 'special'; }
function priceTier(it) { return isRegularPrice(it) ? 2 : isEverydayPrice(it) ? 1 : 0; }

// Robust Australian Supermarket 1/2 Price (Half Price) Detection
function isItemHalfPrice(it) {
    if (!it) return false;
    const desc = (it.discount_desc || '').toLowerCase();
    if (desc.includes('1/2') || desc.includes('half price') || desc.includes('50%')) return true;
    if (/^\d+\s*for\s*\$/.test(desc)) return false;   // multi-buy ("2 for $10"): only cheaper when buying several

    const price = typeof it.price === 'number' ? it.price : parseFloat(it.price) || 0;
    const was = typeof it.was_price === 'number' ? it.was_price : parseFloat(it.was_price) || 0;
    const save = typeof it.save_amount === 'number' ? it.save_amount : parseFloat(it.save_amount) || 0;

    const effectiveWas = was > 0 ? was : (save > 0 ? price + save : 0);
    if (effectiveWas > 0 && price > 0) {
        // Strictly at least 49.5% discount (accounting for odd cent rounding such as $3.15 -> $1.57 save $1.58)
        const discountRatio = (effectiveWas - price) / effectiveWas;
        if (discountRatio >= 0.495) return true;
    }

    // Exact equal save and price: e.g. price $2.00, save $2.00
    if (save > 0 && price > 0 && (save >= price - 0.05)) {
        const total = price + save;
        if (total > 0 && (save / total) >= 0.495) return true;
    }

    return false;
}

// Search & Filtering
function debounceSearch() {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
        const val = document.getElementById('searchInput').value.trim();
        currentSearch = val;
        renderSearchSuggestions();
        
        const clearBtn = document.getElementById('clearSearchBtn');
        if (val) {
            clearBtn.classList.remove('hidden');
        } else {
            clearBtn.classList.add('hidden');
        }
        loadSpecials();
    }, 300);
}

function setSearch(term) {
    document.getElementById('searchInput').value = term;
    currentSearch = term;
    document.getElementById('clearSearchBtn').classList.remove('hidden');
    loadSpecials();
}

function clearSearch() {
    document.getElementById('searchInput').value = '';
    currentSearch = '';
    document.getElementById('clearSearchBtn').classList.add('hidden');
    renderSearchSuggestions();
    loadSpecials();
}

function selectStore(store) {
    currentStore = store;
    document.querySelectorAll('.store-tab').forEach(tab => {
        tab.classList.toggle('is-active', tab.dataset.store === store);
    });
    loadSpecials();
}

let priceType = 'all';
function selectPriceType(type) {
    priceType = type;
    document.querySelectorAll('.type-tab').forEach(tab => tab.classList.toggle('is-active', tab.dataset.type === type));
    loadSpecials();
}

let currentLoadedItems = [];

// Load Specials
async function loadSpecials() {
    const grid = document.getElementById('productsGrid');
    const loading = document.getElementById('loadingState');
    const empty = document.getElementById('emptyState');
    const resultsCountText = document.getElementById('resultsCountText');
    const sentinel = document.getElementById('infiniteScrollSentinel');

    // Immediately stop and disconnect any active infinite scroll observer
    if (infiniteScrollObserver) {
        infiniteScrollObserver.disconnect();
        infiniteScrollObserver = null;
    }
    currentDisplayItems = [];
    renderedCount = 0;
    if (sentinel) sentinel.classList.add('hidden');

    grid.innerHTML = '';
    loading.classList.remove('hidden');
    empty.classList.add('hidden');

    const discountOnly = document.getElementById('halfPriceOnly').checked;
    const sortBy = document.getElementById('sortSelect').value;
    cmpOnly = sortBy === 'same';          // 同款放一起比價: the same product / same kind at the three stores, cheapest first
    updateFilterCount();

    if (!isStaticMode) {
        const params = new URLSearchParams({
            store: currentStore,
            period: currentPeriod,
            category: currentCategory,
            discount_only: discountOnly,
            sort_by: sortBy,
            limit: 150
        });
        if (currentSearch) {
            params.set('q', currentSearch);
        }

        try {
            const res = await apiFetch(`/api/specials?${params.toString()}`);
            if (!res.ok) throw new Error('API specials unavailable');
            const data = await res.json();
            
            loading.classList.add('hidden');
            currentLoadedItems = data.items || [];
            lastResultCount = data.total || 0;
            lastEverydayCount = 0;
            lastRegularCount = 0;
            resultsCountText.textContent = resultsCountLabel();

            if (!currentLoadedItems || currentLoadedItems.length === 0) {
                empty.classList.remove('hidden');
                return;
            }

            if (sortBy === 'popular') {
                currentLoadedItems = retailerOrder(currentLoadedItems);
            }

            renderProducts(currentLoadedItems);
            return;
        } catch (e) {
            console.log('API specials unavailable, falling back to static specials.json');
            isStaticMode = true;
        }
    }

    // Static Mode execution (Cloudflare Pages fallback)
    try {
        await getStaticSpecials();

        // Enrich with cross-supermarket comparison info (before filtering: 比價 needs it)
        enrichCrossStoreComparisons(staticSpecials);
        const isListed = (it) => it.store === 'ALDI' || it.save_amount > 0 || isEverydayPrice(it) || isPlainSpecial(it) || isRegularPrice(it);

        const favMatchIds = favOnly ? new Set(matchFavorites(staticSpecials).map(x => x.id)) : null;
        let filtered = staticSpecials.filter(it => {
            if (it.period !== currentPeriod) return false;
            if (currentStore !== 'All' && it.store !== currentStore) return false;
            if (!itemInCategory(it, currentCategory)) {
                return false;
            }
            // Strictly only show items with genuine discounts (or ALDI Super Savers & Special Buys),
            // plus the everyday low prices
            if (!isListed(it)) return false;
            if (priceType !== 'all' && priceTypeOf(it) !== priceType) return false;
            // ALDI never marks prices down (no "was" price), its prices are its lowest: kept, after the half-price items
            if (discountOnly && it.store !== 'ALDI' && !isItemHalfPrice(it)) return false;
            if (favOnly && !favMatchIds.has(it.id)) return false;
            if (currentSearch) {
                const sc = scoreSearchMatch(it, currentSearch);
                if (!sc) return false;
                it._searchScore = sc;
            }
            return true;
        });

        // 同款合併 (the plain list only): the exact same product at several stores is one card, the cheapest store's,
        // naming the other stores' prices; a store tab, 三家比價 and the favourites still show every card
        // 數量照合併前算：上方統計是每家超市各算一次，合併後的卡片數會比上方少約 200，看起來對不上（2026-11-25）
        const merged = { all: 0, ev: 0, rg: 0 };
        if (currentStore === 'All' && !cmpOnly && !favOnly) {
            const before = filtered;
            filtered = mergeSameProducts(filtered);
            merged.all = before.length - filtered.length;
            merged.ev = before.filter(isEverydayPrice).length - filtered.filter(isEverydayPrice).length;
            merged.rg = before.filter(isRegularPrice).length - filtered.filter(isRegularPrice).length;
        }

        // Sorting & Series Clustering
        if (sortBy === 'popular') {
            filtered = retailerOrder(filtered);
        } else if (sortBy === 'save_desc') {
            // strict order (grouping product series here broke the order, e.g. $11 before $0.95)
            filtered = strictSort(filtered, (a, b) => (b.save_amount || 0) - (a.save_amount || 0));
        } else if (sortBy === 'price_asc') {
            filtered = strictSort(filtered, (a, b) => (a.price || 0) - (b.price || 0));
        } else if (sortBy === 'price_desc') {
            filtered = strictSort(filtered, (a, b) => (b.price || 0) - (a.price || 0));
        } else if (sortBy === 'unit_asc') {
            // cheapest per kg / litre first; items without a weight or volume (TVs, "each" items) go last
            const withU = [], without = [];
            for (const it of filtered) (unitPriceOf(it) ? withU : without).push(it);
            filtered = strictSort(withU, (a, b) => unitPriceOf(a).value - unitPriceOf(b).value)
                .concat(currentSearch ? strictSort(without, (a, b) => (b._searchScore || 0) - (a._searchScore || 0)) : without);
        } else if (currentSearch) {
            // While searching: best matches first
            filtered = strictSort(filtered, (a, b) => (b._searchScore || 0) - (a._searchScore || 0));
        } else if (currentStore === 'ALDI') {
            // ALDI: in the order they go on sale (Super Savers, then Wednesday, then Saturday); its everyday
            // range (no sale date) after the specials
            filtered = buzzFirst(strictSort(filtered, (a, b) => priceTier(a) - priceTier(b) || (a.sf || '').localeCompare(b.sf || '') ||
                (/super/i.test(b.discount_desc || '') - /super/i.test(a.discount_desc || ''))));
        } else {
            // Default & relevance: this week's best sellers first (what people come for), mixed across
            // departments, then everything else grouped by product line
            filtered = buzzFirst(filtered, rest => tasteFirst(rest, popularFirst));
        }
        // 食物在前: food and snacks first, then drinks, then everything else (foodFirst)
        if (sortBy === 'relevance' && !currentSearch) filtered = foodFirst(filtered);
        if (discountOnly) filtered = [...filtered.filter(isItemHalfPrice), ...filtered.filter(it => !isItemHalfPrice(it))];
        if ((priceType === 'regular' || (priceType === 'all' && currentSearch)) && !favOnly && !cmpOnly && !discountOnly && currentPeriod === 'current') {
            // the full Woolworths / Coles regular price lists (only here: ~30,000 products would bury the specials)
            const extra = (await ensureRegularList()).filter(it => {
                if (currentStore !== 'All' && it.store !== currentStore) return false;
                if (!itemInCategory(it, currentCategory)) return false;
                if (currentSearch) { const sc = scoreSearchMatch(it, currentSearch); if (!sc) return false; it._searchScore = sc; }
                return true;
            });
            // numeric keys only: a title tie-break (localeCompare) over ~30,000 items is slow; ties keep file order
            const key = sortBy === 'price_asc' ? it => it.price || 0 : sortBy === 'price_desc' ? it => -(it.price || 0)
                : sortBy === 'unit_asc' ? it => (unitPriceOf(it) || { value: Infinity }).value
                : currentSearch ? it => -(it._searchScore || 0) : null;
            let list = priceType === 'regular' ? filtered.concat(extra) : extra;
            if (key) list = list.map(it => [key(it), it]).sort((a, b) => a[0] - b[0]).map(p => p[1]);
            filtered = priceType === 'regular' ? list : filtered.concat(list);
        }
        cmpGroupOf = new Map();
        cmpHalfOn = false;
        lastCmpGroups = 0;
        if (cmpOnly) {
            // 同品牌放一起比價: the same brand's products of one kind (Monster single cans and 4-packs) in one group,
            // all three supermarkets; the filters (store, half price, category, search...) pick WHICH brands, in their
            // sorted order; each group cheapest per can / bottle / egg / roll / item / kg / litre first
            const half = discountOnly ? filtered.filter(isItemHalfPrice) : [];
            const groups = new Map();
            for (const it of (discountOnly ? half : filtered)) {
                if (it.store === CW_STORE) continue;      // not a supermarket: not in 三家比價
                const k = brandGroupKey(it);
                if (!groups.has(k)) groups.set(k, { key: k, items: [], stores: new Set() });
            }
            for (const it of staticSpecials) {
                if (it.period !== currentPeriod || !isListed(it) || it.store === CW_STORE) continue;
                const g = groups.get(brandGroupKey(it));
                if (g) { g.items.push(it); g.stores.add(it.store); }
            }
            filtered = [];
            for (const g of groups.values()) {
                if (g.items.length < 2) continue;
                sortBrandGroup(g);
                g.items.forEach(it => cmpGroupOf.set(it, g));
                filtered.push(...g.items);
            }
            cmpHalfOn = half.length > 0;
            lastCmpGroups = new Set(cmpGroupOf.values()).size;
        }
        renderCmpExplain();

        loading.classList.add('hidden');
        currentLoadedItems = filtered;
        lastResultCount = filtered.length + merged.all;
        lastEverydayCount = filtered.filter(isEverydayPrice).length + merged.ev;
        lastRegularCount = filtered.filter(isRegularPrice).length + merged.rg;
        resultsCountText.textContent = resultsCountLabel();
        renderFavPanel();
        if (!rawHasNext && loadFavorites().length) loadNextInBackground();   // next week's favourites count
        renderFavSearchButton();
        const notice = document.getElementById('activeFilterNotice');
        if (notice) notice.innerHTML = (favOnly ? `<button type="button" class="tag is-accent" onclick="toggleFavOnly()"><i class="fa-solid fa-heart text-[9px]"></i> ${t('fav_filter_on')} ✕</button>` : '');
        // Wednesday–Sunday: only ALDI has announced next week yet -> say when the others come
        if (notice && currentPeriod === 'next' &&
            !staticSpecials.some(x => x.period === 'next' && (x.store === 'Coles' || x.store === 'Woolworths'))) {
            notice.innerHTML += `<span class="tag is-next">${t('next_cw_pending')}</span>`;
        }
        // the page moved to the new week itself and a store's new specials are only partly read yet
        if (notice && currentPeriod === 'current' && weekRoll && weekRoll.thin.length) {
            notice.innerHTML += `<span class="tag">${t('week_rolled_partial', { stores: weekRoll.thin.join('、') })}</span>`;
        }

        if (filtered.length === 0) {
            loading.classList.add('hidden');
            grid.innerHTML = '';
            currentLoadedItems = [];
            currentDisplayItems = [];
            renderedCount = 0;
            if (sentinel) sentinel.classList.add('hidden');
            if (infiniteScrollObserver) {
                infiniteScrollObserver.disconnect();
                infiniteScrollObserver = null;
            }

            const emptyTitle = document.getElementById('emptyStateTitle');
            const emptySub = document.getElementById('emptyStateSub');
            const emptyAction = document.getElementById('emptyStateAction');
            const emptyClear = document.getElementById('emptyClearWrap');
            if (!rawSpecials) {
                // the specials file could not be downloaded (offline / bad connection)
                if (emptyTitle) emptyTitle.textContent = t('load_failed_title');
                if (emptySub) emptySub.textContent = t('load_failed_sub');
                if (emptyAction) emptyAction.classList.add('hidden');
            } else if (favOnly) {
                if (emptyTitle) emptyTitle.textContent = t('fav_none_title');
                if (emptySub) emptySub.textContent = t('fav_none_sub');
                if (emptyAction) emptyAction.classList.add('hidden');
            } else if (cmpOnly) {
                if (emptyTitle) emptyTitle.textContent = t('cmp_none_title');
                if (emptySub) emptySub.textContent = t('cmp_none_sub');
                if (emptyAction) emptyAction.classList.add('hidden');
            } else if (priceType === 'regular' && (currentStore === 'Coles' || currentStore === 'Woolworths')
                       && !(regularLists || []).some(x => x.store === currentStore)) {
                // that supermarket's regular-price list is missing (Coles' website stops the weekly reader part-way)
                if (emptyTitle) emptyTitle.textContent = t('regular_none_title', { store: currentStore });
                if (emptySub) emptySub.textContent = t('regular_none_sub');
                if (emptyAction) emptyAction.classList.add('hidden');
            } else if (currentPeriod === 'next') {
                if (emptyTitle) {
                    emptyTitle.textContent = currentLang === 'zh' ? '下週特價型錄尚未公布' : (currentLang === 'ja' ? '来週のチラシはまだ公開されていません' : (currentLang === 'ko' ? '다음 주 세일 카탈로그가 아직 공개되지 않았습니다' : 'Next Week Specials Not Released Yet'));
                }
                if (emptySub) {
                    emptySub.textContent = currentLang === 'zh' ? 'Coles 與 Woolworths 每週三更新特價，下週型錄通常於週一或週二公布，請先瀏覽本週特價。' : (currentLang === 'ja' ? '豪州スーパーは通常月曜・火曜に来週のチラシを先行公開します。まずは今週の特売をご覧ください。' : (currentLang === 'ko' ? '호주 대형마트는 보통 월/화요일에 다음 주 카탈로그를 선공개합니다. 이번 주 특가를 먼저 확인해 주십시오.' : 'Supermarkets typically preview next week specials on Mon/Tue. Please browse this week’s specials in the meantime.'));
                }
                if (emptyAction) emptyAction.classList.remove('hidden');
            } else {
                if (emptyTitle) {
                    emptyTitle.textContent = currentLang === 'zh' ? '沒有符合條件的特價商品' : (currentLang === 'ja' ? '該当する商品が見つかりませんでした' : (currentLang === 'ko' ? '조건에 맞는 특가 상품이 없습니다' : 'No matching specials found'));
                }
                if (emptySub) {
                    // 有搜尋字時說清楚：可能這週剛好沒特價，換個說法（中英文都可以）或清除條件
                    const q = (currentSearch || '').trim();
                    emptySub.textContent = q
                        ? (currentLang === 'zh' ? `「${q}」本週可能沒有特價。請嘗試其他關鍵字（可使用中文或英文），或清除所有條件以瀏覽全部特價。`
                          : currentLang === 'ja' ? `「${q}」は今週特売がない可能性があります。別のキーワード（英語も可）でお試しいただくか、条件をすべてクリアしてください。`
                          : currentLang === 'ko' ? `'${q}'은(는) 이번 주 특가가 없을 수 있습니다. 다른 검색어(영어 가능)로 검색하시거나 조건을 모두 해제해 주십시오.`
                          : `"${q}" may not be on special this week. Please try another keyword, or clear all filters to view every special.`)
                        : (currentLang === 'zh' ? '請選擇其他分類或調整搜尋關鍵字' : (currentLang === 'ja' ? '他のカテゴリーを選択するか検索条件を変更してください' : (currentLang === 'ko' ? '다른 카테고리를 선택하시거나 검색어를 변경해 주십시오' : 'Please select another category or adjust your search')));
                }
                if (emptyAction) emptyAction.classList.add('hidden');
                if (emptyClear) emptyClear.classList.toggle('hidden', !hasActiveChoices());
            }
            if (emptyClear && !(rawSpecials && !favOnly && !cmpOnly && currentPeriod !== 'next')) emptyClear.classList.add('hidden');
            empty.classList.remove('hidden');
            return;
        }

        renderProducts(filtered);
    } catch (err) {
        loading.classList.add('hidden');
        empty.classList.remove('hidden');
        console.error('Static specials load error', err);
    }
}

let lastResultCount = null;
let lastEverydayCount = 0;
let lastRegularCount = 0;
// "N specials", plus the everyday low prices on their own: they are listed too but are not specials
function resultsCountLabel() {
    if (cmpOnly && lastCmpGroups) return t('cmp_count', { g: lastCmpGroups, n: lastResultCount || 0 });
    const n = (lastResultCount || 0) - lastEverydayCount - lastRegularCount;
    // nothing on special (the 天天低價 / 一般價 tabs): say what is there instead of "0 specials"
    if (!n && lastEverydayCount) return t('found_everyday_only', { n: lastEverydayCount }) + (lastRegularCount ? t('found_regular', { n: lastRegularCount }) : '');
    if (!n && lastRegularCount) return t('found_regular_only', { n: lastRegularCount });
    return t('found_targets', { n }) + (lastEverydayCount ? t('found_everyday', { n: lastEverydayCount }) : '') + (lastRegularCount ? t('found_regular', { n: lastRegularCount }) : '');
}

function renderProductsCurrent() {
    // keep the result count in the selected language when switching languages
    const countEl = document.getElementById('resultsCountText');
    if (countEl && lastResultCount !== null) countEl.textContent = resultsCountLabel();
    renderCmpExplain();
    if (currentLoadedItems && currentLoadedItems.length > 0) {
        renderProducts(currentLoadedItems);
    } else {
        loadSpecials();      // empty result: redraw its message (and filter notes) in the new language
    }
}

// Authentic Australian Supermarket (Woolworths & Coles online) Price Formatting
function parseSupermarketPrice(priceDisplay, price) {
    let num = (typeof price === 'number' && !isNaN(price)) ? price : 0;
    let unit = 'ea';

    if (priceDisplay && typeof priceDisplay === 'string') {
        const text = priceDisplay.toLowerCase().trim();
        const multi = text.match(/^(\d+)\s*for\s*\$/);          // multi-buy "2 for $12.00": the price is the deal
        if (multi) {
            unit = t('multi_unit', { n: multi[1] });
        } else if (/^from\s*\$/.test(text)) {                     // "From $9.99": the cheapest of several (小黃屋 catalogue)
            unit = t('from_unit');
        } else if (text.includes('/kg') || text.includes('per kg') || text.includes(' kg')) {
            unit = '/kg';
        } else if (text.includes('pk') || text.includes('pack')) {
            unit = 'pk';
        } else if (text.includes('bunch')) {
            unit = 'bunch';
        } else if (text.includes('each') || text.includes(' ea')) {
            unit = 'ea';
        }

        if (!num) {
            const m = priceDisplay.match(/\$?(\d+(?:\.\d{1,2})?)/);
            if (m) num = parseFloat(m[1]);
        }
    }

    const fixed = num.toFixed(2);
    const [dollars, cents] = fixed.split('.');

    return {
        dollars,
        cents,
        unit,
        formatted: `$${fixed}`,
        displayWithUnit: `$${fixed} ${unit}`
    };
}

function formatSupermarketUnitPrice(unitPrice, item) {
    if (!unitPrice || typeof unitPrice !== 'string') return '';
    let s = unitPrice.replace(/A\$/gi, '$').trim();
    // "2 for $10": the shop's unit price is one item at its normal price -> the deal's own unit price (compare.js)
    const k = item ? _multiScale(item, _perItemPrice(item)) : 1;
    if (k !== 1) s = s.replace(/\$\s*(\d[\d,]*(?:\.\d+)?)/, (_, v) => '$' + (parseFloat(v.replace(/,/g, '')) * k).toFixed(2));
    return s;
}

// High-Performance Batch Rendering & Infinite Scrolling State
let currentDisplayItems = [];
let renderedCount = 0;
const BATCH_SIZE = 40;
let infiniteScrollObserver = null;

// Render Products Grid with Instant 40-Card First Paint & Infinite Scroll
function renderProducts(items) {
    const grid = document.getElementById('productsGrid');
    const sentinel = document.getElementById('infiniteScrollSentinel');
    
    // Disconnect any active observer
    if (infiniteScrollObserver) {
        infiniteScrollObserver.disconnect();
        infiniteScrollObserver = null;
    }
    
    grid.innerHTML = '';
    currentDisplayItems = items || [];
    renderedCount = 0;

    if (currentDisplayItems.length === 0) {
        if (sentinel) sentinel.classList.add('hidden');
        return;
    }

    // Render the initial 40 items instantly (<15ms)
    renderNextBatch();

    // Set up IntersectionObserver to automatically load more on scroll
    if (sentinel && renderedCount < currentDisplayItems.length) {
        sentinel.classList.remove('hidden');
        if (typeof IntersectionObserver !== 'undefined') {
            infiniteScrollObserver = new IntersectionObserver((entries) => {
                if (entries[0] && entries[0].isIntersecting) {
                    renderNextBatch();
                }
            }, {
                root: null,
                rootMargin: '500px', // Pre-load 500px before user reaches bottom for zero perceived wait
                threshold: 0.05
            });
            infiniteScrollObserver.observe(sentinel);
        } else {
            renderNextBatch();
        }
    } else if (sentinel) {
        sentinel.classList.add('hidden');
    }
}

let isRenderingBatch = false;

function renderNextBatch() {
    if (isRenderingBatch) return;
    if (renderedCount >= currentDisplayItems.length) {
        const sentinel = document.getElementById('infiniteScrollSentinel');
        if (sentinel) sentinel.classList.add('hidden');
        if (infiniteScrollObserver) {
            infiniteScrollObserver.disconnect();
            infiniteScrollObserver = null;
        }
        return;
    }

    isRenderingBatch = true;
    try {
        const grid = document.getElementById('productsGrid');
        const nextSlice = currentDisplayItems.slice(renderedCount, renderedCount + BATCH_SIZE);
        const fragment = document.createDocumentFragment();

        nextSlice.forEach((item, i) => {
            try {
                const g = cmpOnly && cmpGroupOf.get(item);
                if (g && g !== cmpGroupOf.get(currentDisplayItems[renderedCount + i - 1])) fragment.appendChild(cmpGroupHeader(g));
                const card = createProductCardElement(item);
                if (card) fragment.appendChild(card);
            } catch (cardErr) {
                console.error('Failed to create product card:', item, cardErr);
            }
        });

        grid.appendChild(fragment);
        renderedCount += nextSlice.length;

        const sentinel = document.getElementById('infiniteScrollSentinel');
        if (sentinel) {
            if (renderedCount >= currentDisplayItems.length) {
                sentinel.classList.add('hidden');
                if (infiniteScrollObserver) {
                    infiniteScrollObserver.disconnect();
                    infiniteScrollObserver = null;
                }
            } else {
                sentinel.classList.remove('hidden');
            }
        }
    } finally {
        isRenderingBatch = false;
    }
}

// ---------------- ALDI: each deal has its own date ----------------
// Super Savers = weekly price (Wed–Tue). Special Buys = on sale from a Wednesday or Saturday, while stocks last.
function _brisbaneToday() {
    const d = new Date(Date.now() + 10 * 3600 * 1000);
    return d.toISOString().slice(0, 10);
}
function _fmtAldiDay(iso) {
    const d = new Date(iso + 'T00:00:00Z');
    const wd = (t('weekdays') || [])[d.getUTCDay()] || '';
    return `${wd} ${d.getUTCMonth() + 1}/${d.getUTCDate()}`.trim();
}
function aldiDateInfo(item) {
    if (!item || item.store !== 'ALDI' || !item.sf) return null;
    const isSaver = /super/i.test(item.discount_desc || '');
    const today = _brisbaneToday();
    if (isSaver) {
        const end = new Date(item.sf + 'T00:00:00Z'); end.setUTCDate(end.getUTCDate() + 6);
        const d = _fmtAldiDay(end.toISOString().slice(0, 10));
        return { kind: 'saver', upcoming: item.sf > today, text: t('aldi_until', { d }), long: t('aldi_super_saver', { d }) };
    }
    const d = _fmtAldiDay(item.sf);
    if (item.sf > today) return { kind: 'buy', upcoming: true, text: t('aldi_on_sale_from', { d }), long: `${t('aldi_on_sale_from', { d })} · ${t('aldi_while_stocks')}` };
    return { kind: 'buy', upcoming: false, text: t('aldi_since_short', { d }), long: t('aldi_on_sale_since', { d }) };
}

const _cmpUnit = (basis) => (basis === 'ea' ? t('unit_each') : basis === 'sh' ? t('unit_100sheets')
    : ['can', 'btl', 'egg', 'roll'].includes(basis) ? t('unit_' + basis) : basis);
// keepBase: always per kg / litre, so products compared side by side use one unit
function fmtUnitPrice(up, keepBase) {
    if (!up) return '';
    // expensive small things (make-up, spices) read better per 100g / 100mL, like the shelf labels
    if (!keepBase && up.value >= 100 && (up.basis === 'kg' || up.basis === 'L')) return `$${(up.value / 10).toFixed(2)}/100${up.basis === 'kg' ? 'g' : 'mL'}`;
    return `$${up.value.toFixed(2)}/${_cmpUnit(up.basis)}`;
}

// 同品牌放一起比價: brand + the product's own tag (energy drinks, chocolate...), compare.js brandKeyOf
const brandGroupKey = (it) => brandKeyOf(it, tagOf(it));
// One brand group: the unit most of its items share (per can, per kg...) decides the order; cans / bottles of
// different sizes (Monster 250 mL and 500 mL) are compared per 100 mL instead. The same flavour / variant sits
// together (Monster Ultra single can, 4-pack and 10-pack side by side), the variant with the lowest price first.
// 「最便宜」 marks the cheapest of the group; 「同口味最便宜」 the cheapest size of each other flavour.
function sortBrandGroup(g) {
    const count = {};
    g.items.forEach(it => { const u = sensibleUnitOf(it); if (u) count[u.basis] = (count[u.basis] || 0) + 1; });
    let basis = Object.keys(count).sort((a, b) => count[b] - count[a])[0] || null;
    if (basis === 'can' || basis === 'btl') {
        const sizes = new Set(g.items.map(it => { const u = sensibleUnitOf(it); return u && u.ml ? Math.round(u.ml) : null; }).filter(Boolean));
        if (sizes.size > 1 || g.items.some(it => { const u = sensibleUnitOf(it); return u && u.basis === 'L'; })) basis = '100mL';
    }
    const val = (it) => {
        const u = sensibleUnitOf(it);
        if (basis === '100mL') {
            if (u && u.ml) return u.value / u.ml * 100;
            const l = unitPriceOf(it);
            return l && l.basis === 'L' ? l.value / 10 : Infinity;
        }
        return u && u.basis === basis ? u.value : Infinity;
    };
    const byPrice = (a, b) => (val(a) - val(b)) || (_perItemPrice(a) - _perItemPrice(b));
    const variants = new Map();
    g.items.forEach(it => { const k = variantKeyOf(it); if (!variants.has(k)) variants.set(k, []); variants.get(k).push(it); });
    const lists = [...variants.values()].map(l => l.sort(byPrice)).sort((x, y) => byPrice(x[0], y[0]));
    g.items = lists.flat();
    g.basis = basis;
    g.val = val;
    const all = [...g.items].sort(byPrice);
    g.best = (basis && all[1] && val(all[0]) < Infinity && val(all[0]) < val(all[1]) - 0.0005) ? all[0] : null;
    g.variantBest = new Set(lists.filter(l => l.length > 1 && val(l[0]) < Infinity && val(l[0]) < val(l[1]) - 0.0005 && l[0] !== g.best).map(l => l[0]));
}
// how much per can / bottle / egg / roll / item (or per kg / litre), for the price under a card
function fmtSensibleUnit(up) {
    if (!up) return '';
    if (up.basis === 'kg' || up.basis === 'L') return fmtUnitPrice(up);
    return `$${up.value.toFixed(2)}/${_cmpUnit(up.basis)}`;
}
// "Monster · 能量飲料": the brand as written on the first product, then the kind of product
function brandGroupName(g) {
    const first = g.items[0];
    const brand = g.key.split('|')[0];
    const words = String(first.title || '').replace(/[’']/g, '').split(/\s+/);
    let name = words.slice(0, brand.split(' ').length).join(' ').replace(/,$/, '');
    if (name.length > 2 && name === name.toUpperCase()) name = name.toLowerCase().replace(/(^|[\s-])([a-z])/g, (m, a, c) => a + c.toUpperCase());
    return [name, getCleanCategoryLabel(tagOf(first))].filter(Boolean).join(' · ');
}
// fx codes shared by several kinds (compare.js): one label set per family
const CMP_FX_FAMILY = { chicken_mince: 'mince', beef_mince: 'mince', pork_mince: 'mince', lamb_mince: 'mince',
    pork_chops: 'chops', lamb_chops: 'chops', beef_scotch: 'beef', beef_rump: 'beef', beef_sirloin: 'beef',
    salmon: 'skin', barramundi: 'skin' };
// "Beef mince · Lean · Frozen" from the group key "k:beef_mince|F|l"; the same product: its own name
function cmpGroupName(g) {
    const first = g.items[0];
    if (g.key.startsWith('p:')) return getProductTranslation(first, currentLang) || first.title;
    const [kind, flags, fx] = g.key.slice(2).split('|');
    const fam = CMP_FX_FAMILY[kind] || kind;
    const fxLabel = kind === 'cheese' ? [getCmpLabel('cmp_fx', 'cheese|' + fx.slice(0, 2)), getCmpLabel('cmp_fx', 'cheese|' + fx.slice(2))].filter(Boolean).join(' · ')
        : kind === 'toilet_paper' ? (fx ? t('cmp_ply', { n: fx }) : '')
        : (fx ? getCmpLabel('cmp_fx', fam + '|' + fx) : '');
    return [getCmpLabel('cmp_kind', kind) || kind, fxLabel, ...[...flags].map(f => getCmpLabel('cmp_flag', f))].filter(Boolean).join(' · ');
}
function cmpGroupHeader(g) {
    const el = document.createElement('div');
    el.className = 'cmp-group';
    const meta = g.basis ? t('cmp_group_unit', { u: _cmpUnit(g.basis), n: g.items.length }) : t('cmp_group_price', { n: g.items.length });
    const dots = ['Woolworths', 'Coles', 'ALDI'].filter(s => g.stores.has(s))
        .map(s => `<span class="cmp-group-store"><i class="store-dot ${storeDotClass(s)}"></i>${escHTML(storeLabel(s))}</span>`).join('');
    el.innerHTML = `<span class="cmp-group-name"></span><span class="cmp-group-meta">${meta}</span><span class="cmp-group-stores">${dots}</span>`;
    el.firstChild.textContent = brandGroupName(g);
    return el;
}
// The box above the list while comparing: what the groups mean, and how the other filters act on them
function renderCmpExplain() {
    const pill = document.getElementById('cmpPill');
    if (pill) { pill.classList.toggle('is-on-accent', cmpOnly); pill.setAttribute('aria-pressed', String(cmpOnly)); }
    const bBtn = document.getElementById('cmpBannerBtn'), bBox = document.getElementById('cmpBanner');
    if (bBtn) { bBtn.setAttribute('aria-pressed', String(cmpOnly)); bBox && bBox.classList.toggle('is-on', cmpOnly); }
    const bTxt = document.getElementById('cmpBannerBtnText'), bSub = document.getElementById('cmpBannerSub');
    if (bTxt) { bTxt.dataset.i18n = cmpOnly ? 'cmp_banner_off' : 'cmp_banner_go'; bTxt.textContent = t(bTxt.dataset.i18n); }
    if (bSub) { bSub.dataset.i18n = cmpOnly ? 'cmp_banner_on' : 'cmp_banner_sub'; bSub.textContent = t(bSub.dataset.i18n); }
    const box = document.getElementById('cmpExplain');
    if (!box) return;
    box.hidden = !cmpOnly;
    if (!cmpOnly) return;
    box.innerHTML = `<div class="cmp-explain-head"><b><i class="fa-solid fa-scale-balanced"></i> ${t('cmp_explain_title')}</b>` +
        `<button type="button" class="cmp-explain-off" onclick="toggleCmpOnly()">${t('cmp_turn_off')}</button></div>` +
        `<p>${t('cmp_explain')}</p><p>${t('cmp_explain_tags')}</p>` +
        (currentStore !== 'All' ? `<p>${t('cmp_explain_store', { store: currentStore })}</p>` : '') +
        (cmpHalfOn ? `<p>${t('cmp_explain_half', { label: t('half_price_only') })}</p>` : '');
}
function valueCompareBadgeText(cmp) {
    if (!cmp) return '';
    const s = cmp.cheapest.item.store, u = _cmpUnit(cmp.basis);
    if (cmp.verdict === 'cheaper') return t('aldi_cmp_cheaper', { store: s, amount: cmp.diff.toFixed(2), u });
    if (cmp.verdict === 'dearer') return t('aldi_cmp_dearer', { store: s, price: cmp.cheapest.up.value.toFixed(2), u });
    return t('aldi_cmp_same', { store: s });
}

// 本週三家價格: one row per supermarket for the SAME product (price per item, special or regular price,
// unit price), the cheapest marked; a supermarket without it this week says so. Shown when one other has it.
function renderSameProducts(item) {
    const box = document.getElementById('modalCrossStoreBox');
    const list = document.getElementById('modalCrossStoreList');
    if (!box || !list) return;
    const matches = (item && item.cross_store_matches) || [];
    if (!matches.length) { box.classList.add('hidden'); return; }
    const nx = item.period === 'next' ? '_next' : '';
    const byStore = { [item.store]: item };
    matches.forEach(m => { byStore[m.store] = m.ref; });
    const prices = Object.values(byStore).map(_perItemPrice);
    const low = Math.min(...prices), high = Math.max(...prices);
    const row = (st) => {
        const it = byStore[st], isThis = it === item;
        const color = storeColorVar(st);
        const head = `<div class="aldi-cmp-store" style="color:${color}">${st}${isThis ? ` · ${escHTML(t('aldi_cmp_this'))}` : ''}</div>`;
        if (!it) return `<div class="aldi-cmp-row is-none"><div class="min-w-0">${head}<div class="aldi-cmp-name">${escHTML(t('cmp3_none' + nx))}</div></div></div>`;
        const tr = getProductTranslation(it, currentLang);
        const name = (tr && currentLang !== 'en') ? tr : it.title;
        const each = _perItemPrice(it), up = unitPriceOf(it);
        const pd = String(it.price_display || '').replace(/\s+/g, ' ').trim();
        // ALDI's listed items are its Special Buys and Super Savers, apart from its everyday low prices
        const ind = indicativeMeta(it);
        const indDate = ind && ind.updated ? recentWeek(ind.updated) || ind.updated : '';
        const status = it._regular
            ? (it._recent ? t('cmp3_regular_asof', { date: recentWeek(it._recent) })
                : ind ? t('cmp3_regular_indicative', { state: ind.state, date: indDate }) : t('cmp3_regular_weekly'))
            : isEverydayPrice(it) ? t('everyday_badge')
            : isRegularPrice(it) ? (ind ? t('cmp3_regular_indicative', { state: ind.state, date: indDate }) : regularLabel(it))
            : (it.save_amount > 0 || isPlainSpecial(it) || it.store === 'ALDI')
                ? (ind ? t('cmp3_special_indicative', { state: ind.state, date: indDate }) : t('special_badge'))
                : t('cmp3_regular');
        const cheapest = high - low > 0.05 && each - low < 0.005;
        return `
            <div class="aldi-cmp-row ${isThis ? 'is-this' : ''}" ${isThis || it._regular ? '' : 'role="button" tabindex="0"'} data-cmp-store="${st}">
                <div class="min-w-0">
                    ${head}
                    <div class="aldi-cmp-name">${escHTML(name)}</div>
                    <div class="cmp3-tags"><span class="tag">${escHTML(status)}</span>${cheapest ? `<span class="tag is-accent">${escHTML(t('cmp3_cheapest' + nx))}</span>` : ''}</div>
                </div>
                <div class="text-right shrink-0">
                    <div class="aldi-cmp-up num">$${each.toFixed(2)}</div>
                    ${/\d+\s*for\s*\$/i.test(pd) ? `<div class="aldi-cmp-price num">${escHTML(pd)}</div>` : ''}
                    ${up ? `<div class="aldi-cmp-price num">${fmtUnitPrice(up)}</div>` : ''}
                </div>
            </div>`;
    };
    list.innerHTML = ['Coles', 'Woolworths', 'ALDI'].map(row).join('');
    list.querySelectorAll('.aldi-cmp-row[role="button"]').forEach(el => {      // a regular price has no page of its own
        const open = (e) => { e.stopPropagation(); openProductModal(byStore[el.dataset.cmpStore]); };
        el.onclick = open;
        el.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(e); } };
    });
    document.getElementById('modalCrossStoreTitle').textContent = t('cross_store_title' + nx);
    document.getElementById('modalCrossStoreBadge').textContent = t('cmp_same_item');
    box.classList.remove('hidden');
}

// Same kind of product at the other supermarkets (per kg / litre / item), for every store.
// Listed under the same product's prices, without the same products themselves.
function renderValueCompare(item) {
    const box = document.getElementById('modalAldiCmpBox');
    if (!box) return;
    const cmp = (item && typeof staticSpecials !== 'undefined') ? valueCompare(item, staticSpecials) : null;
    const same = new Set(((item && item.cross_store_matches) || []).map(m => m.ref));
    const rows = cmp ? cmp.rows.filter(r => !same.has(r.item)) : [];
    if (!rows.length) { box.classList.add('hidden'); return; }
    const verdict = document.getElementById('modalAldiCmpVerdict');
    const list = document.getElementById('modalAldiCmpList');
    const u = _cmpUnit(cmp.basis);
    // against the listed rows only (as compare.js valueCompare: >= 3% apart)
    const d = Math.round((rows[0].up.value - cmp.mine.value) * 100) / 100, rel = d / cmp.mine.value;
    const v = rel >= 0.03 ? 'cheaper' : (rel <= -0.03 ? 'dearer' : 'same');
    verdict.className = `aldi-verdict is-${v}`;
    verdict.textContent = v === 'cheaper'
        ? t('aldi_cmp_verdict_cheaper', { amount: Math.abs(d).toFixed(2), u })
        : v === 'dearer'
            ? t('aldi_cmp_verdict_dearer', { store: rows[0].item.store, amount: Math.abs(d).toFixed(2), u })
            : t('aldi_cmp_verdict_same');
    const row = (it, up, isThis) => {
        const tr = getProductTranslation(it, currentLang);
        const name = (tr && currentLang !== 'en') ? tr : it.title;
        const color = storeColorVar(it.store);
        return `
            <div class="aldi-cmp-row ${isThis ? 'is-this' : ''}" ${isThis ? '' : 'role="button" tabindex="0"'} data-cmp-id="${escHTML(it.id)}">
                <div class="min-w-0">
                    <div class="aldi-cmp-store" style="color:${color}">${escHTML(it.store)}${isThis ? ` · ${escHTML(t('aldi_cmp_this'))}` : ''}</div>
                    <div class="aldi-cmp-name">${escHTML(name)}</div>
                </div>
                <div class="text-right shrink-0">
                    <div class="aldi-cmp-up num">${fmtUnitPrice(up, true)}</div>
                    <div class="aldi-cmp-price num">${escHTML(String(it.price_display || `$${_perItemPrice(it).toFixed(2)}`).replace(/\s+/g, ' ').trim())}${isThis ? '' : (it.save_amount > 0 || isPlainSpecial(it) ? ` · ${escHTML(t('aldi_cmp_special'))}` : (isEverydayPrice(it) ? ` · ${escHTML(t('everyday_badge'))}` : ''))}</div>
                </div>
            </div>`;
    };
    list.innerHTML = row(item, cmp.mine, true) + rows.map(r => row(r.item, r.up, false)).join('');
    list.querySelectorAll('.aldi-cmp-row[data-cmp-id]:not(.is-this)').forEach(el => {
        const target = rows.find(r => String(r.item.id) === el.dataset.cmpId);
        if (!target) return;
        const open = (e) => { e.stopPropagation(); openProductModal(target.item); };
        el.onclick = open;
        el.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(e); } };
    });
    box.classList.remove('hidden');
}

function createProductCardElement(item) {
    const card = document.createElement('div');
    card.className = 'p-card group' + (cmpOnly && currentStore !== 'All' && item.store === currentStore ? ' is-cmp-anchor' : '');
    card.onclick = () => openProductModal(item);
    card.tabIndex = 0;      // keyboard: Tab to a card, Enter opens it (no role=button: the card holds its own buttons)

    let storeBadgeClass = 'bg-[#007a3d] text-white';
    let storeIcon = '<i class="fa-solid fa-leaf text-[9px] text-emerald-200"></i>';
    if (item.store === 'Coles') {
        storeBadgeClass = 'bg-[#e01a22] text-white';
        storeIcon = '<i class="fa-solid fa-cart-shopping text-[9px] text-red-200"></i>';
    } else if (item.store === 'ALDI') {
        storeBadgeClass = 'bg-[#00205b] text-white';
        storeIcon = '<i class="fa-solid fa-store text-[9px] text-sky-200"></i>';
    } else if (item.store === CW_STORE) {
        storeBadgeClass = 'bg-[#f2c200] text-[#1b1b19]';
        storeIcon = '<i class="fa-solid fa-prescription-bottle-medical text-[9px]"></i>';
    }

    const isHalfPrice = isItemHalfPrice(item);
    const hasCatalogueBadge = !!(item.image_url && item.image_url.includes('cloudfront.net'));
    const fallbackImg = DEFAULT_FALLBACK_IMG;

    let halfPriceBadgeSrc = '';
    if (isHalfPrice) {
        if (item.store === 'Woolworths' && !hasCatalogueBadge) {
            halfPriceBadgeSrc = './woolworths_half_price_badge.png';
        } else if (item.store === 'Coles') {
            halfPriceBadgeSrc = './coles_half_price_badge.png';
        }
    }

    const effectivePrice = (typeof item.price === 'number') ? item.price : (parseFloat(item.price) || 0);
    let effectiveSave = (typeof item.save_amount === 'number') ? item.save_amount : (parseFloat(item.save_amount) || 0);
    let effectiveWas = (typeof item.was_price === 'number') ? item.was_price : (parseFloat(item.was_price) || 0);

    if (effectiveSave <= 0 && effectiveWas > effectivePrice && effectivePrice > 0) {
        effectiveSave = Math.round((effectiveWas - effectivePrice) * 100) / 100;
    } else if (effectiveWas <= 0 && effectiveSave > 0 && effectivePrice > 0) {
        effectiveWas = Math.round((effectivePrice + effectiveSave) * 100) / 100;
    }

    let cleanDiscountDesc = item.discount_desc || '';
    const lowerDesc = cleanDiscountDesc.toLowerCase();
    if (lowerDesc.startsWith('offers apply') || lowerDesc.includes('while stocks last') || lowerDesc.includes('specials not available')) {
        cleanDiscountDesc = effectiveSave > 0 ? `Save $${effectiveSave.toFixed(2)}` : '';
    } else if (!cleanDiscountDesc && effectiveSave > 0) {
        cleanDiscountDesc = `Save $${effectiveSave.toFixed(2)}`;
    }

    const p = parseSupermarketPrice(item.price_display, item.price);
    const unitPriceClean = formatSupermarketUnitPrice(item.unit_price, item);
    const translated = getProductTranslation(item, currentLang);
    const catStyle = CATEGORY_STYLES[item.category] || { emoji: '🏷️' };
    const aldiInfo = aldiDateInfo(item);
    const valueCmp = (typeof staticSpecials !== 'undefined') ? valueCompare(item, staticSpecials) : null;
    // exact same product elsewhere wins; otherwise the same kind of product (any brand) per kg / litre / item
    // the exact same product (same name) at the other stores, cheapest first: the card says where it is cheapest and
    // by how much ("最便宜 較 Woolworths 低 $0.16"), then every other store's price on its own line
    // ("Woolworths：$2.81 · ALDI：$2.99"); worded differently (loose) or the same kind of product keeps the one-line note
    const twins = (item.cross_store_matches || []).filter(m => !m.loose);
    const cheaperBy = twins.length ? twins[0].price - _perItemPrice(item) : 0;
    const exactText = !twins.length ? getCrossStoreBadgeText(item)
        : cheaperBy > 0.005 ? t('cross_store_badge_cheaper', { store: twins[0].store, amount: cheaperBy.toFixed(2) })
        : cheaperBy < -0.005 ? t('cross_store_badge_dearer', { store: twins[0].store, amount: (-cheaperBy).toFixed(2) })
        : (twins.length >= 2 && twins[1].price <= twins[0].price + 0.005) ? t('cross_store_badge_both', { price: twins[0].price.toFixed(2) })
        : t('cross_store_badge_tie', { store: twins[0].store });
    const othersText = twins.map(m => t('cross_store_badge_other', { store: m.store, price: m.price.toFixed(2) })).join(' · ');
    const crossStoreBadgeText = exactText || valueCompareBadgeText(valueCmp);
    let compareIsGood = twins.length ? cheaperBy > 0.005 : exactText ? !!item.cross_store_cheaper : !!(valueCmp && valueCmp.verdict === 'cheaper');
    // 「最便宜」: nothing the same (or of the same kind) is cheaper this week at any of the three supermarkets
    // (the same product says it in its own text: 「三家中最便宜」 or 「較 Woolworths 低 $2.50」)
    let isCheapest = twins.length ? cheaperBy > 0.005 : (!exactText && !!(valueCmp && valueCmp.verdict === 'cheaper' && valueCmp.lowest));
    // unit price: ALDI always as $/kg or $/L (that's how ALDI shows value); others when sorting by unit price
    const sortVal = (document.getElementById('sortSelect') || {}).value;
    // 比價: the unit it is compared in (per kg / litre / item / 100 sheets), the same for the whole group
    // the price per can / bottle / egg / roll / item when that is how it is counted, else per kg / litre;
    // sorting by unit price keeps per kg / litre, the order it sorts by
    const up = sortVal === 'unit_asc' ? unitPriceOf(item) : sensibleUnitOf(item);
    const countedUnit = !!up && !['kg', 'L', 'sh'].includes(up.basis);
    const showNormUnit = !!up && (item.store === 'ALDI' || sortVal === 'unit_asc' || cmpOnly || countedUnit);
    const cmpG = cmpOnly && cmpGroupOf.get(item);
    const isGroupBest = !!(cmpG && cmpG.best === item);
    const isVariantBest = !!(cmpG && cmpG.variantBest && cmpG.variantBest.has(item));
    if (isGroupBest) card.classList.add('is-best'); else if (isVariantBest) card.classList.add('is-flavour-best');
    // cans / bottles: also per 100 mL, so a 250 mL and a 500 mL can compare fairly
    const per100 = up && up.ml && sortVal !== 'unit_asc' ? `$${(up.value / up.ml * 100).toFixed(2)}/100mL` : '';
    // other drinks (big bottles, casks, multipacks, juice boxes): also how much per 100 mL, so every drink compares
    const drinkPer100 = !per100 && sortVal !== 'unit_asc' ? drinkPer100Of(item) : '';
    const strongUnit = !showNormUnit ? '' : sortVal === 'unit_asc' ? fmtUnitPrice(up)
        : (up.basis === 'L' && drinkPer100) ? drinkPer100 : fmtSensibleUnit(up);
    const per100Line = per100 || (showNormUnit && up.basis !== 'L' ? drinkPer100 : '');
    const plainUnit = !showNormUnit ? (drinkPer100 || unitPriceClean) : '';
    // 近 60 天最低價: this product's own prices on this site (price_history.py)
    // 同款歷史 only on the card that IS this week's cheapest way to buy the drink (or the only one): on the other
    // cards a green 「這週同款最低 $2.19」 read as if this card cost that; they keep their own history instead
    const _pg = packGroupOf(item);
    // 同款不同容量: the same flavour in other sizes (bottle, 10 / 24 / 30 cans) per 100 mL; it covers the
    // same-size packs too, so then it replaces the per-can line
    const _sg = sizeGroupOf(item);
    // a dearer pack of the same drink shows only the 「同款買 X 更便宜」 line: one clear message, no extra history
    const histLine = (_sg || (_pg && !_pg.isBest)) ? '' : (groupHistLine(item) || priceHistoryLine(item));
    // 同款不同包裝: the cheapest way to buy this drink per can / bottle this week (single, pack, any store)
    const packHtml = _sg ? sizeLine(item) : packLine(item);
    const packCheaperElsewhere = !!packHtml && !(_sg ? _sg.isBest : (_pg || {}).isBest);
    if (_sg && _sg.isBest && !isGroupBest && !isVariantBest) card.classList.add('is-size-best');
    if (packCheaperElsewhere) { isCheapest = false; compareIsGood = false; }     // a pack elsewhere is cheaper per can
    const cartPayload = {
        id: item.id,
        store: item.store,
        title: item.title,
        price: effectivePrice,
        was_price: effectiveWas,
        save_amount: effectiveSave,
        price_display: item.price_display || `$${effectivePrice.toFixed(2)}`,
        unit_price: item.unit_price || '',
        image_url: item.image_url || '',
        category: item.category || 'other',
        period: item.period || 'current',
        date_range: item.date_range || ''
    };

    const storeDotCls = storeDotClass(item.store);
    const primaryTitle = translated || item.title;
    const secondaryTitle = translated ? item.title : '';
    const escAttr = (v) => String(v || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');

    // 比價小抄: the three comparison notes together under the price, each wrapping onto a second line rather than
    // being cut off (two cards side by side on phones are narrow): other stores, other pack sizes, the last 60 days
    const compareHtml = crossStoreBadgeText ? `<div class="p-note p-compare ${compareIsGood ? 'is-cheaper' : ''}">`
        + `<i class="fa-solid ${isCheapest ? 'fa-crown' : 'fa-store'}"></i><b class="cmp-kind ${exactText ? 'is-same' : ''}">${t(exactText ? 'cmp_same_item' : 'cmp_same_kind')}${isCheapest ? (['en', 'ko'].includes(currentLang) ? ' · ' : '') + t('cheapest_badge') : ''}</b> `
        + `${crossStoreBadgeText}${othersText ? `<span class="cmp-others">${othersText}</span>` : ''}</div>` : '';
    const notesHtml = (compareHtml || packHtml || histLine) ? `<div class="p-notes">${compareHtml}${packHtml}${histLine}</div>` : '';

    card.innerHTML = `
        <div class="p-media">
            ${halfPriceBadgeSrc ? `
                <div class="p-half"><img src="${halfPriceBadgeSrc}" alt="半價" /></div>
            ` : ''}
            ${aldiInfo ? `<span class="p-aldi-tag ${aldiInfo.kind === 'saver' ? 'is-saver' : ''}">${aldiInfo.kind === 'saver' ? t('aldi_tag_saver') : t('aldi_tag_buy')}</span>` : ''}
            ${buzzScore(item) > 0 ? `
                <span class="p-flag is-buzz"><i class="fa-solid fa-fire text-[8px]"></i>${t('buzz_badge')}</span>
            ` : tasteRank(item) ? `
                <span class="p-flag is-taste"><i class="fa-solid fa-thumbs-up text-[8px]"></i>${t(tasteRank(item) === 1 ? 'taste_badge_1' : 'taste_badge_3')}</span>
            ` : isItemPopular(item) ? `
                <span class="p-flag"><i class="fa-solid fa-star text-[8px]"></i>${t('popular_badge')}</span>
            ` : ''}
            ${isGroupBest ? `<span class="p-best-ribbon"><i class="fa-solid fa-crown"></i>${t('cheapest_badge')}</span>`
                : isVariantBest ? `<span class="p-best-ribbon is-flavour"><i class="fa-solid fa-tag"></i>${t('variant_cheapest')}</span>`
                : (_sg && _sg.isBest) ? `<span class="p-best-ribbon"><i class="fa-solid fa-trophy"></i>${t('sz_ribbon')}</span>` : ''}
            <button type="button" class="p-fav" data-fav-key="${escAttr(favProductKey(item))}" aria-pressed="false"><i class="fa-regular fa-heart"></i></button>
            <img
                class="p-img"
                src="${item.image_url || fallbackImg}"
                alt="${escAttr(item.title)}"
                loading="lazy"
                decoding="async"
                onerror="this.onerror=null;this.src=DEFAULT_FALLBACK_IMG"
            />
        </div>

        <div class="p-body">
            <div class="p-meta">
                <span class="p-store"><i class="store-dot ${storeDotCls}"></i>${escHTML(storeLabel(item.store))}</span>
                <span class="sep">·</span>
                <span class="p-cat">${getCleanCategoryLabel(displayCategoryKey(item))}</span>
            </div>

            <h3 class="p-title" title="${escAttr(primaryTitle)}">${primaryTitle}</h3>
            <p class="p-subtitle" title="${escAttr(secondaryTitle)}">${secondaryTitle}</p>

            <div class="p-price-row">
                <div class="min-w-0">
                    <div class="p-price num">
                        <span class="cur">$</span><span class="dol">${p.dollars}</span><span class="cts">${p.cents}</span><span class="unit">${p.unit}</span>
                    </div>
                    ${showNormUnit ? `<div class="p-unit-strong num" title="${escAttr(unitPriceClean || fmtSensibleUnit(up))}">${strongUnit}</div>${per100Line ? `<div class="p-unit num mt-0.5">${per100Line}</div>` : ''}` : ''}
                    ${aldiInfo ? `<div class="p-aldi ${aldiInfo.upcoming ? 'is-upcoming' : ''} ${aldiInfo.kind === 'saver' ? 'is-saver' : ''}"><i class="fa-regular ${aldiInfo.upcoming ? 'fa-calendar' : (aldiInfo.kind === 'saver' ? 'fa-clock' : 'fa-box-open')}"></i>${aldiInfo.text}</div>` : `
                    <div class="p-was num mt-1.5">
                        ${effectiveWas > 0 ? `<s>${wasLabel(item)} $${effectiveWas.toFixed(2)}</s>` : ''}
                        ${effectiveSave > 0 ? `<span class="p-save">${t('save_badge', { amount: effectiveSave.toFixed(2) })}</span>` : ''}
                        ${isEverydayPrice(item) ? `<span class="p-everyday">${t('everyday_badge')}</span>` : ''}
                        ${isPlainSpecial(item) ? `<span class="p-save">${t('special_badge')}</span>` : ''}
                        ${isRegularPrice(item) ? `<span class="p-regular">${regularLabel(item)}</span>` : ''}
                    </div>`}
                    ${plainUnit ? `<div class="p-unit num mt-0.5 truncate" title="${escAttr(unitPriceClean || plainUnit)}">${plainUnit}</div>` : ''}
                    ${(() => { const ind = indicativeMeta(item); if (!ind) return ''; const d = recentWeek(ind.updated) || ind.updated; return `<div class="p-indicative num" title="${escAttr(t('indicative_modal_note', { state: ind.state, date: ind.updated || d }))}">${escHTML(d ? t('indicative_badge_date', { state: ind.state, date: d }) : t('indicative_badge', { state: ind.state }))}</div>`; })()}
                </div>
                <div class="p-qty"></div>
            </div>
            ${notesHtml}
        </div>
    `;

    card.dataset.slKey = shoppingKey(cartPayload);
    card._slPayload = cartPayload;
    renderQtyControl(card);

    const favBtn = card.querySelector('.p-fav');
    if (favBtn) {
        setFavButton(favBtn, isFavoriteProduct(item));
        favBtn.onclick = (e) => { e.stopPropagation(); toggleFavoriteProduct(item, favBtn); };
    }
    return card;
}

// Drinks: the price per 100 mL (from the supermarket's unit price, or the size in the name; multi-buys per item)
const _NOT_LIQUID = /\b(vinegar|sauce|oil|marinade|dressing|stock|broth|syrup|powder|concentrate|capsules|pods|beans|ground|instant|sachets?|tea bags?|tablets?|jelly)\b/i;
function drinkPer100Of(item) {
    if (!item || !_DRINK_CATS.has(item.category) || _NOT_LIQUID.test(item.title || '')) return '';
    const u = unitPriceOf(item);
    if (!u || u.basis !== 'L' || !(u.value > 0)) return '';
    return `$${(u.value / 10).toFixed(2)}/100mL`;
}

// 同款不同包裝: the same drink (brand + flavour words + can / bottle size + any other number in the name, so
// "Wild Turkey & Cola" never meets "… Cola 101") sold as a single, a 4-pack, a slab or at another store this week.
// Compared per can / bottle (multi-buys per item). Names listing several products ("A or B", "assorted") are left out.
function _packNums(title) {
    return String(title || '').toLowerCase()
        .replace(/\d+(?:\.\d+)?\s*(?:ml|l|litres?|liters?)\b/g, ' ')
        .replace(/\d+\s*[x×]|[x×]\s*\d+/g, ' ')
        .replace(/\b\d+\s*(?:pk|packs?|cans|bottles|each|ea)\b|\b(?:pk|pack of|case of)\s*\d+\b/g, ' ')
        .match(/\d+(?:\.\d+)?/g) || [];
}
function packGroupKey(it) {
    if (it && typeof it.pg === 'string') return it.pg;      // from the export (pack_group.py, the same rules)
    const u = sensibleUnitOf(it);
    if (!u || !u.ml || !['can', 'btl'].includes(u.basis)) return '';
    if (/\bor\b|,|\bassorted\b|\bvarieties\b|\bselected\b|\bmixed\b|\brange\b/i.test(it.title || '')) return '';
    return [brandKeyOf(it, it.category).split('|')[0], variantKeyOf(it), Math.round(u.ml), u.basis,
        _packNums(it.title).sort().join(',')].join('|');
}
let _packIdx = null;
function packGroupOf(it) {
    const list = (typeof staticSpecials !== 'undefined') ? staticSpecials : null;
    if (!list || !list.length || !it || it.period !== 'current') return null;
    if (!_packIdx || _packIdx.list !== list || _packIdx.n !== list.length) {
        const groups = new Map();
        for (const x of list) {
            if (x.period !== 'current') continue;
            const k = packGroupKey(x);
            if (!k) continue;
            if (!groups.has(k)) groups.set(k, []);
            groups.get(k).push(x);
        }
        _packIdx = { list, n: list.length, groups };
    }
    const k = packGroupKey(it);
    const g = k && _packIdx.groups.get(k);
    if (!g || new Set(g.map(x => `${x.store}|${(x.title || '').toLowerCase()}`)).size < 2) return null;
    const val = x => sensibleUnitOf(x).value;
    const best = g.reduce((a, b) => (val(b) < val(a) - 0.005 ? b : a));
    const worst = Math.max(...g.map(val));
    if (worst - val(best) < 0.01) return null;                   // every way costs the same: nothing to say
    return { best, isBest: val(it) <= val(best) + 0.005, value: val(best), basis: sensibleUnitOf(it).basis };
}
function packCountOf(it) {
    const u = sensibleUnitOf(it);
    return u && u.value > 0 ? Math.round(_perItemPrice(it) / u.value) : 0;
}
function packLine(item) {
    const pg = packGroupOf(item);
    if (!pg) return '';
    const u = _cmpUnit(pg.basis);
    if (pg.isBest) return `<div class="p-pack is-best"><i class="fa-solid fa-check"></i>${t('pack_best', { u })}</div>`;
    const n = packCountOf(pg.best);
    const how = n > 1 ? t('pack_n', { n }) : t('pack_single', { u });
    const more = sensibleUnitOf(item).value - pg.value;
    return `<div class="p-pack is-dearer"><i class="fa-solid fa-circle-info"></i>${t('pack_other', { u, price: `<b class="num">$${pg.value.toFixed(2)}</b>`, where: `<span class="nw">${storeLabel(pg.best.store)} ${how}</span>`, diff: `<b class="num d">$${more.toFixed(2)}</b>` })}</div>`;
}

// 同款不同容量 (2026-12-07): the same drink, the same flavour (brand + flavour words + any other number in the name),
// in every size this week: a 1.25 L bottle, a 600 mL bottle, 10 / 24 / 30 cans... compared per 100 mL, so you can
// see which one to buy. Strict: a pack is only read from what the name says outright, and a name that agrees with
// neither the shop's own price per litre nor a clear "24 x 375mL" is left out rather than risk a wrong figure.
function sizeInfoOf(it) {
    const _SIZE_NOT = /\b(powder|concentrate|cordial|syrup|tea bags?|capsules|pods|beans|ground|instant|sachets?|jelly|ice blocks?|icy poles?|ice pops?|tablets?|batter|fries|chips|nuts|cask|vinegar|sauce|oil|marinade|dressing|stock|broth)\b/;
    const _SIZE_SEVERAL = /\bor\b|,|\bassorted\b|\bvarieties\b|\bselected\b|\bmixed\b|\brange\b/i;
    if (!it || !_DRINK_CATS.has(it.category)) return null;
    const sig = `${it.price}|${it.price_display}|${it.unit_price}|${it.was_price}|${it.title}`;
    if (it._sz !== undefined && it._szSig === sig) return it._sz;
    it._szSig = sig;
    it._sz = null;
    const title = String(it.title || '');
    const tl = title.toLowerCase().replace(/(\d),(\d{3})\b/g, '$1$2');
    if (_SIZE_NOT.test(tl) || /\d\s*(kg|g)\b/.test(tl) || _SIZE_SEVERAL.test(title)) return null;
    const p = _drinkPack(tl);
    const per = _perItemPrice(it);
    if (!p || !(per > 0) || p.n < 1 || p.n > 60 || p.ml < 100 || p.ml > 3000) return null;
    // "Multipack Cans 375ml" with no count: how many is unknown
    if (p.n === 1 && /\b(multi-?pack|multi|pack|pk|cans|bottles|slab|case)\b/.test(tl)) return null;
    const perL = per / (p.n * p.ml) * 1000;
    const up = unitPriceOf(it);
    const ok = r => r > 0.8 && r < 1.25;
    const r = (up && up.basis === 'L') ? up.value / perL : 1;
    const explicit = /\d\s*[x×]\s*\d|\d\s*(ml|l|litres?|liters?)\s*[x×]\s*\d/.test(tl);
    // the shop often prices a pack per ONE can ("24 x 375mL" at $142/L): fine when the name is clear; "6 Pack 1.5L"
    // could be six 250 mL boxes, so then the shop must agree unless the other reading is impossible (a 94 mL can)
    const good = ok(r) || (p.n > 1 && ok(r / p.n) && (explicit || p.ml / p.n < 150));
    if (!good) return null;
    const key = [brandKeyOf(it, it.category).split('|')[0], variantKeyOf(it), _packNums(title).sort().join(',')].join('|');
    const can = /\bcans?\b/.test(tl) || ((sensibleUnitOf(it) || {}).basis === 'can');
    it._sz = { key, n: p.n, ml: p.ml, can, per100: Math.round(perL * 10) / 100 };   // per 100 mL, to the cent
    return it._sz;
}
var _sizeIdx = null;   // var: also usable when the page start-up stops early (tests)
function sizeGroupOf(it) {
    const list = (typeof staticSpecials !== 'undefined') ? staticSpecials : null;
    if (!list || !list.length || !it || it.period !== 'current') return null;
    const me = sizeInfoOf(it);
    if (!me) return null;
    if (!_sizeIdx || _sizeIdx.list !== list || _sizeIdx.n !== list.length) {
        const groups = new Map();
        for (const x of list) {
            if (x.period !== 'current') continue;
            const s = sizeInfoOf(x);
            if (!s) continue;
            if (!groups.has(s.key)) groups.set(s.key, []);
            groups.get(s.key).push(x);
        }
        _sizeIdx = { list, n: list.length, groups };
    }
    const g = _sizeIdx.groups.get(me.key);
    // only one size: the per-can line (同款每罐) already covers it
    if (!g || !g.includes(it) || new Set(g.map(x => `${sizeInfoOf(x).n}x${sizeInfoOf(x).ml}`)).size < 2) return null;
    const rows = g.slice().sort((a, b) => sizeInfoOf(a).per100 - sizeInfoOf(b).per100 || _perItemPrice(a) - _perItemPrice(b));
    const low = sizeInfoOf(rows[0]).per100, high = sizeInfoOf(rows[rows.length - 1]).per100;
    if (high - low < 0.005) return null;                                     // every size costs the same per 100 mL
    return { rows, low, best: rows[0], isBest: me.per100 - low < 0.005, me };
}
function sizeLabelOf(it) {
    const s = sizeInfoOf(it);
    if (!s) return '';
    const size = s.ml >= 1000 ? `${+(s.ml / 1000).toFixed(2)}L` : `${Math.round(s.ml)}mL`;
    const w = t(s.can ? 'sz_can' : 'sz_btl') + (currentLang === 'en' && s.n > 1 ? 's' : '');
    return s.n > 1 ? t('sz_pack', { size, n: s.n, w }) : t('sz_one', { size, w });
}
// the cheapest way to buy this flavour, as plain words: "Coles／Woolworths" + "1.25L 單瓶"
function sizeBestOf(sg) {
    const label = sizeLabelOf(sg.best);
    // the same size at the same price at two stores: name both, so nobody drives to the other one for nothing
    const stores = [...new Set(sg.rows.filter(x => sizeInfoOf(x).per100 - sg.low < 0.005 && sizeLabelOf(x) === label)
        .map(x => storeLabel(x.store)))].join(currentLang === 'en' || currentLang === 'ko' ? ' / ' : '／');
    return { label, stores };
}
// 同款不同容量 on the card, made to stand out (2026-12-07: "I don't know cans from bottles, just tell me which to buy"):
// the cheapest card says so in a gold box; every other card names, in big letters, the pack to buy instead
function sizeLine(item) {
    const sg = sizeGroupOf(item);
    if (!sg) return '';
    const n = new Set(sg.rows.map(x => `${sizeInfoOf(x).n}x${sizeInfoOf(x).ml}`)).size;
    // the cheapest pack already has the gold ribbon and frame: one quiet line is enough
    if (sg.isBest) return `<div class="p-pack is-best"><i class="fa-solid fa-check"></i>${t('sz_best', { n })}</div>`;
    // every other pack: one calm tip naming the pack to buy instead (not a loud box on every card)
    const b = sizeBestOf(sg);
    const pct = Math.round((sg.me.per100 - sg.low) / sg.me.per100 * 100);
    return `<div class="p-size-tip"><div class="p-size-tip-v">${t('sz_tip', { pack: `<b class="nw">${escHTML(b.label)}</b>` })}</div>`
        + `<div class="p-size-tip-sub"><span class="nw">${escHTML(b.stores)}</span> · ${t('sz_tip_pct', { pct: `<b class="num">${pct}%</b>` })}</div></div>`;
}
// in the product window: every size of this drink this week, cheapest per 100 mL first
function renderSizeCompare(item) {
    const box = document.getElementById('modalSizeBox');
    const list = document.getElementById('modalSizeList');
    if (!box || !list) return;
    const sg = sizeGroupOf(item);
    if (!sg) { box.classList.add('hidden'); list.innerHTML = ''; return; }
    const sb = sizeBestOf(sg);
    const head = document.getElementById('modalSizeBest');
    if (head) head.innerHTML = `<div class="p-size-k"><i class="fa-solid fa-trophy"></i>${t('sz_best_head')}</div>`
        + `<div class="p-size-v">${escHTML(sb.label)}</div>`
        + `<div class="p-size-sub"><span class="nw">${escHTML(sb.stores)}</span> · <b class="num">$${sg.low.toFixed(2)}</b>/100mL</div>`;
    list.innerHTML = sg.rows.map((it, i) => {
        const s = sizeInfoOf(it), isThis = it === item;
        const pd = String(it.price_display || '').replace(/\s+/g, ' ').trim();
        const multi = pd.match(/(\d+)\s*for\s*\$\s*([\d,.]+)/i);
        const priceTxt = multi ? t('sz_multi', { n: multi[1], price: `$${multi[2]}`, each: `$${_perItemPrice(it).toFixed(2)}` }) : `$${_perItemPrice(it).toFixed(2)}`;
        const cheapest = s.per100 - sg.low < 0.005;
        return `
            <div class="aldi-cmp-row ${isThis ? 'is-this' : ''}" ${isThis ? '' : 'role="button" tabindex="0"'} data-size-i="${i}">
                <div class="min-w-0">
                    <div class="aldi-cmp-store" style="color:${storeColorVar(it.store)}">${escHTML(storeLabel(it.store))}${isThis ? ` · ${escHTML(t('aldi_cmp_this'))}` : ''}</div>
                    <div class="aldi-cmp-name">${escHTML(sizeLabelOf(it))}</div>
                    ${cheapest ? `<div class="cmp3-tags"><span class="tag is-accent">${escHTML(t('sz_cheapest'))}</span></div>` : ''}
                </div>
                <div class="text-right shrink-0">
                    <div class="aldi-cmp-up num">$${s.per100.toFixed(2)}<span class="sz-u">/100mL</span></div>
                    <div class="aldi-cmp-price num">${escHTML(priceTxt)}</div>
                </div>
            </div>`;
    }).join('');
    list.querySelectorAll('.aldi-cmp-row[role="button"]').forEach(el => {
        const open = (e) => { e.stopPropagation(); openProductModal(sg.rows[+el.dataset.sizeI]); };
        el.onclick = open;
        el.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(e); } };
    });
    box.classList.remove('hidden');
}

// 同款歷史 (price_history.py group_summaries): this week's cheapest way to buy this drink (per can / bottle, any
// pack, any store) against the cheapest seen before this week, in any pack at any store:
// pgh = [days, best now, earlier lowest, its store, its cans per pack, its last day, state 0 same / 1 dearer / 3 new low]
function groupHistLine(item) {
    const g = item && item.pgh;
    if (!Array.isArray(g) || g.length < 7 || (item.period && item.period !== 'current')) return '';
    if (item.rp && item.rp[currentRegion]) return '';
    const [n, now, lo, store, cans, day, state] = g;
    const su = sensibleUnitOf(item);
    const u = _cmpUnit(su && su.basis === 'btl' ? 'btl' : 'can');
    const how = cans > 1 ? t('pack_n', { n: cans }) : t('pack_single', { u });
    const money = v => `<b class="num">$${Number(v).toFixed(2)}/${u}</b>`;
    const diff = `<b class="num d">$${Math.abs(now - lo).toFixed(2)}</b>`;
    const where = `<span class="nw">${escHTML(storeLabel(store))} ${how}・${fmtPhDate(day)}</span>`;
    const tip = ` title="${t('pgh_tip', { n })}"`;
    if (state === 3) return `<div class="p-hist is-low"${tip}><i class="fa-solid fa-arrow-down"></i>${t('pgh_new', { n, now: money(now), lo: money(lo), diff })}</div>`;
    if (state === 0) return `<div class="p-hist is-low"${tip}><i class="fa-solid fa-check"></i>${t('pgh_same', { n, now: money(now), where })}</div>`;
    return `<div class="p-hist is-up"${tip}><i class="fa-solid fa-arrow-up"></i>${t('pgh_up', { n, now: money(now), diff, lo: money(lo), where })}</div>`;
}

// 近 60 天最低價 (price_history.py): ph = [days, lowest, last day at the lowest, state, lowest was a multi-buy]
// state 0 = this week is the lowest, 1 = it was cheaper before, 2 = the same price every day (an everyday price).
// Only for this week's list, and not when the visitor's state has its own price (the history is the base price).
function fmtPhDate(iso) {
    const m = String(iso || '').match(/^\d{4}-(\d{2})-(\d{2})$/);
    if (!m) return '';
    const mo = parseInt(m[1], 10), d = parseInt(m[2], 10);
    return currentLang === 'en' ? `${d} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][mo - 1]}` : `${mo}/${d}`;
}
function priceHistoryLine(item) {
    const ph = item && item.ph;
    if (!Array.isArray(ph) || ph.length < 4 || (item.period && item.period !== 'current')) return '';
    if (item.rp && item.rp[currentRegion]) return '';
    const [n, lo, day, state, multi, elo, eday] = ph;
    const tip = ` title="${t('ph_tip', { n })}"`;
    // the same unit as the card: per can / bottle for drinks (a 4-pack at $8.75 = $2.19 a can), else per item
    const su = sensibleUnitOf(item), cnt = packCountOf(item);
    const perCan = !!(su && ['can', 'btl'].includes(su.basis) && cnt >= 1);
    const div = perCan ? cnt : 1;
    const unit = perCan ? `/${_cmpUnit(su.basis)}` : ((multi || /\d+\s*for\s*\$/i.test(item.price_display || '')) ? `/${t('unit_each')}` : '');
    const money = v => `<b class="num">$${(Number(v) / div).toFixed(2)}${unit}</b>`;
    const now = _perItemPrice(item);
    const diff = v => `<b class="num d">$${(Math.abs(now - Number(v)) / div).toFixed(2)}</b>`;
    let main;
    if (state === 3) main = `<div class="p-hist is-low"${tip}><i class="fa-solid fa-arrow-down"></i>${t('ph_new', { n, diff: diff(lo) })}</div>`;
    else if (state === 0) main = `<div class="p-hist is-low"${tip}><i class="fa-solid fa-check"></i>${t('ph_low', { n })}</div>`;
    else if (state === 2) main = `<div class="p-hist"${tip}><i class="fa-solid fa-equals"></i>${t('ph_flat', { n })}</div>`;
    else main = `<div class="p-hist is-up"${tip}><i class="fa-solid fa-arrow-up"></i>${t('ph_up', { n, diff: diff(lo), price: money(lo), date: fmtPhDate(day) })}</div>`;
    // a lower price from before the store's list was complete: a true reference, not called "the lowest"
    const early = (elo > 0 && eday) ? `<div class="p-hist"${tip}><i class="fa-regular fa-clock"></i>${t('ph_early', { price: money(elo), date: fmtPhDate(eday) })}</div>` : '';
    return main + early;
}

// Product Details Modal
let currentModalItem = null;

function sanitizeKeyword(text) {
    if (!text) return '';
    let t = text;
    // Remove department and exclusions
    t = t.replace(/[\u2013\u2014\-–]\s*(From the Deli|From the Meat Dept|Excludes.*)/gi, '');
    // Remove weight and volume ranges
    t = t.replace(/\b\d+(\.\d+)?\s*(g|kg|ml|l|pack|pk)\s*[\-–]\s*\d+(\.\d+)?\s*(g|kg|ml|l|pack|pk)\b/gi, '');
    t = t.replace(/\b\d+\s*x\s*\d+(\.\d+)?\s*(ml|g|l)\b/gi, '');
    t = t.replace(/\b\d+(\.\d+)?\s*x\s*\d+(\.\d+)?\s*(ml|g|l)\b/gi, '');
    t = t.replace(/\b\d+(\.\d+)?\s*(g|kg|ml|l|litre|punnet|pack|pk)\b/gi, '');
    t = t.replace(/\b\d+\s*(pack|pk)\b/gi, '');
    // Strip apostrophes completely (Arnott's -> Arnotts, Smith's -> Smiths, M&M's -> MMs)
    t = t.replace(/['’]/g, '');
    // Replace '&' with space
    t = t.replace(/&/g, ' ');
    // Remove fluff words
    t = t.replace(/\b(biscuits|varieties|selected|regular|bulk)\b/gi, ' ');
    // Remove all non-alphanumeric except spaces
    t = t.replace(/[^a-zA-Z0-9\s]/g, ' ');
    return t.replace(/\s+/g, ' ').trim();
}

function buildStoreSearchUrl(store, queryTerm, fallbackUrl = '') {
    const cleanTerm = sanitizeKeyword(queryTerm);
    const q = encodeURIComponent(cleanTerm);
    if (store === 'Coles') {
        return `https://www.coles.com.au/search?q=${q}`;
    } else if (store === 'Woolworths') {
        if (siteDown('Woolworths')) return `https://browse.woolworths.com.au/search?q=${q}`;
        return `https://www.woolworths.com.au/shop/search/products?searchTerm=${q}`;
    } else if (store === 'ALDI') {
        if (fallbackUrl && fallbackUrl.includes('aldi.com.au')) {
            return fallbackUrl;
        }
        return `https://www.aldi.com.au/products/super-savers/k/1588161426952145`;
    } else if (store === CW_STORE) {
        return `https://www.chemistwarehouse.com.au/search?searchtext=${q}`;
    }
    return fallbackUrl || '#';
}

function extractSubProducts(title) {
    if (!title) return [];
    let t = title
        .replace(/[\u2013\u2014\-–]\s*(From the Deli|From the Meat Dept|Excludes.*)/gi, '')
        .replace(/\b\d+(\.\d+)?\s*(g|kg|ml|l|pack|pk)\s*[\-–]\s*\d+(\.\d+)?\s*(g|kg|ml|l|pack|pk)\b/gi, '')
        .replace(/\b\d+\s*x\s*\d+(\.\d+)?\s*(ml|g|l)\b/gi, '')
        .replace(/\b\d+(\.\d+)?\s*x\s*\d+(\.\d+)?\s*(ml|g|l)\b/gi, '')
        .replace(/\b\d+(\.\d+)?\s*(g|kg|ml|l|litre|punnet|pack|pk)\b/gi, '');

    let items = [];
    if (t.includes(' or ') || t.includes(',')) {
        let rawParts = t.split(/\s+or\s+|,/i);
        for (let p of rawParts) {
            let cleanP = sanitizeKeyword(p);
            if (cleanP.length >= 2 && !items.includes(cleanP)) {
                items.push(cleanP);
            }
        }
    }
    return items;
}

function cleanTitleForSearch(title) {
    if (!title) return '';
    let t = title;
    if (t.includes(' or ') || t.includes(',')) {
        const subs = extractSubProducts(title);
        if (subs.length > 0) return subs[0];
    }
    return sanitizeKeyword(title);
}

function getOfficialStoreUrl(item) {
    if (!item) return '#';

    // If it's already a direct official supermarket link
    if (item.product_url) {
        if (item.product_url.includes('aldi.com.au') || 
            item.product_url.includes('coles.com.au/product') || 
            item.product_url.includes('woolworths.com.au/shop/productdetails') ||
            item.product_url.includes('browse.woolworths.com.au/products/')) {
            return item.product_url;
        }
    }

    const cleanTitle = cleanTitleForSearch(item.title) || item.title;

    if (item.store === 'Coles') {
        return `https://duckduckgo.com/?q=!ducky+site:coles.com.au+${encodeURIComponent(cleanTitle)}`;
    } else if (item.store === 'Woolworths') {
        return `https://duckduckgo.com/?q=!ducky+site:woolworths.com.au+${encodeURIComponent(cleanTitle)}`;
    } else if (item.store === 'ALDI') {
        if (item.product_url && item.product_url.includes('aldi.com.au')) {
            return item.product_url;
        }
        return `https://www.aldi.com.au/products/super-savers/k/1588161426952145`;
    }
    return item.product_url || '#';
}

function openProductModal(item) {
    if (item && item !== currentModalItem) trackInterest(item, 'v');
    currentModalItem = item;
    setTimeout(updateModalFavButton, 0);
    const modal = document.getElementById('productModal');
    const backdrop = document.getElementById('productModalBackdrop');

    let storeColor = 'bg-emerald-600 text-white';
    if (item.store === 'Coles') storeColor = 'bg-rose-600 text-white';
    if (item.store === 'ALDI') storeColor = 'bg-blue-600 text-white';
    if (item.store === CW_STORE) storeColor = 'bg-yellow-400 text-black';

    const isHalfPrice = isItemHalfPrice(item);
    const fallbackImg = DEFAULT_FALLBACK_IMG;

    // Badges
    const storeBadge = document.getElementById('modalStoreBadge');
    storeBadge.className = 'tag';
    storeBadge.style.color = storeColorVar(item.store);
    storeBadge.textContent = storeLabel(item.store);

    document.getElementById('modalCategoryBadge').textContent = getCategoryName(item.category);
    
    const hasCatalogueBadge = !!(item.image_url && item.image_url.includes('cloudfront.net'));
    let modalBadgeSrc = '';
    if (isHalfPrice) {
        if (item.store === 'Woolworths' && !hasCatalogueBadge) {
            modalBadgeSrc = './woolworths_half_price_badge.png';
        } else if (item.store === 'Coles') {
            modalBadgeSrc = './coles_half_price_badge.png';
        }
    }
    const hasCircularBadge = (isHalfPrice && hasCatalogueBadge) || !!modalBadgeSrc;

    const halfBadge = document.getElementById('modalHalfPriceBadge');
    if (isHalfPrice && !hasCircularBadge) {
        halfBadge.textContent = t('half_price_badge');
        halfBadge.classList.remove('hidden');
    } else {
        halfBadge.classList.add('hidden');
    }

    const popularBadge = document.getElementById('modalPopularBadge');
    if (popularBadge) {
        if (isItemPopular(item)) {
            popularBadge.classList.remove('hidden');
            const spanText = popularBadge.querySelector('span');
            if (spanText) spanText.textContent = t('popular_modal_tag');
        } else {
            popularBadge.classList.add('hidden');
        }
    }
    const buzzBox = document.getElementById('modalBuzz');
    if (buzzBox) {
        const d = buzzScore(item) > 0 && item.bzd;
        buzzBox.classList.toggle('hidden', !d);
        if (d) {
            buzzBox.innerHTML = `<i class="fa-solid fa-fire"></i> ${t('buzz_modal', { v: d.v, c: d.c })} ` +
                `<a href="https://www.ozbargain.com.au/node/${encodeURIComponent(d.id)}" target="_blank" rel="noopener nofollow">${t('buzz_link')}</a>`;
        }
    }

    const tasteBox = document.getElementById('modalTaste');
    if (tasteBox) {
        const r = tasteRank(item);
        tasteBox.classList.toggle('hidden', !r);
        if (r) {
            const c = item.tc;
            tasteBox.innerHTML = `<i class="fa-solid fa-thumbs-up"></i> ${t('taste_modal', { y: c.y || '', b: c.b || '', r })} ` +
                `<a href="https://www.canstarblue.com.au/groceries/${encodeURIComponent(c.s)}/" target="_blank" rel="noopener nofollow">${t('taste_link')}</a>`;
        }
    }

    // Image & Title
    const imgElem = document.getElementById('modalProductImg');
    imgElem.src = item.image_url || fallbackImg;
    imgElem.onerror = () => { imgElem.src = fallbackImg; };
    document.getElementById('modalProductTitle').textContent = item.title;

    const modalHalfPriceOverlay = document.getElementById('modalHalfPriceOverlayBadge');
    const modalHalfPriceImg = document.getElementById('modalHalfPriceImg');
    if (modalHalfPriceOverlay && modalHalfPriceImg) {
        if (modalBadgeSrc) {
            modalHalfPriceImg.src = modalBadgeSrc;
            modalHalfPriceOverlay.classList.remove('hidden');
        } else {
            modalHalfPriceOverlay.classList.add('hidden');
        }
    }

    const translated = getProductTranslation(item, currentLang);
    const transElem = document.getElementById('modalProductTranslated');
    if (transElem) {
        if (translated && currentLang !== 'en') {
            transElem.textContent = translated;
            transElem.classList.remove('hidden');
        } else {
            transElem.textContent = '';
            transElem.classList.add('hidden');
        }
    }

    // Dates (ALDI: the deal's own day instead of the week)
    const _aldi = aldiDateInfo(item);
    const dateElem = document.getElementById('modalDateRange');
    dateElem.textContent = item._recent ? t('recent_when', { date: recentWeek(item._recent) })
        : _aldi ? _aldi.long : (item.date_range || (currentLang === 'zh' ? '本週特價' : 'Active Specials'));
    const dateLabel = dateElem.parentElement.querySelector('[data-i18n="valid_period"]');
    if (dateLabel) dateLabel.textContent = item._recent ? t('recent_label') : t('valid_period');
    dateElem.parentElement.classList.toggle('hidden', isRegularPrice(item) && !item._recent);   // a regular price has no special period

    // Supermarket Price Lockup in Modal
    const p = parseSupermarketPrice(item.price_display, item.price);
    document.getElementById('modalDollars').textContent = p.dollars;
    document.getElementById('modalCents').textContent = p.cents;
    document.getElementById('modalUnit').textContent = p.unit;
    
    const effectivePrice = (typeof item.price === 'number') ? item.price : (parseFloat(item.price) || 0);
    let effectiveSave = (typeof item.save_amount === 'number') ? item.save_amount : (parseFloat(item.save_amount) || 0);
    let effectiveWas = (typeof item.was_price === 'number') ? item.was_price : (parseFloat(item.was_price) || 0);

    if (effectiveSave <= 0 && effectiveWas > effectivePrice && effectivePrice > 0) {
        effectiveSave = Math.round((effectiveWas - effectivePrice) * 100) / 100;
    } else if (effectiveWas <= 0 && effectiveSave > 0 && effectivePrice > 0) {
        effectiveWas = Math.round((effectivePrice + effectiveSave) * 100) / 100;
    }

    const wasElem = document.getElementById('modalWasPrice');
    if (effectiveWas > 0) {
        wasElem.textContent = `${wasLabel(item)} $${effectiveWas.toFixed(2)}`;
        wasElem.classList.remove('hidden');
    } else {
        wasElem.classList.add('hidden');
    }

    const saveBadge = document.getElementById('modalSaveBadge');
    saveBadge.classList.toggle('is-everyday', isEverydayPrice(item));
    saveBadge.classList.toggle('is-regular', isRegularPrice(item));
    if (effectiveSave > 0) {
        saveBadge.textContent = t('save_badge', { amount: effectiveSave.toFixed(2) });
        saveBadge.classList.remove('hidden');
    } else if (isEverydayPrice(item)) {
        saveBadge.textContent = t('everyday_badge');
        saveBadge.classList.remove('hidden');
    } else if (isPlainSpecial(item)) {
        saveBadge.textContent = t('special_badge');
        saveBadge.classList.remove('hidden');
    } else if (isRegularPrice(item)) {
        saveBadge.textContent = regularLabel(item);
        saveBadge.classList.remove('hidden');
    } else {
        saveBadge.classList.add('hidden');
    }

    const indNote = document.getElementById('modalIndicativeNote');
    if (indNote) {
        const ind = indicativeMeta(item);
        if (ind) {
            const dt = ind.updated || (globalStats && globalStats.data_updated_at ? globalStats.data_updated_at.slice(0, 10) : '');
            indNote.textContent = t('indicative_modal_note', { state: ind.state, date: dt });
            indNote.classList.remove('hidden');
        } else {
            indNote.textContent = '';
            indNote.classList.add('hidden');
        }
    }

    // Unit price (ALDI: as $/kg or $/L, the number to judge ALDI by)
    const unitPriceBox = document.getElementById('modalUnitPriceBox');
    const unitPriceElem = document.getElementById('modalUnitPrice');
    const modalUp = unitPriceOf(item);
    if (item.store === 'ALDI' && modalUp) {
        unitPriceElem.textContent = fmtUnitPrice(modalUp);
        unitPriceBox.classList.remove('hidden');
    } else if (item.unit_price) {
        unitPriceElem.textContent = formatSupermarketUnitPrice(item.unit_price, item);
        unitPriceBox.classList.remove('hidden');
    } else {
        unitPriceElem.textContent = '--';
        unitPriceBox.classList.add('hidden');
    }

    // the same product at Coles, Woolworths and ALDI this week (本週三家價格)
    renderSameProducts(item);

    // same kind of product at the other supermarkets (per kg / litre / item)
    renderValueCompare(item);

    // the same drink in other sizes, per 100 mL (同款不同容量)
    renderSizeCompare(item);

    // WHV Advice
    document.getElementById('modalWhvAdvice').textContent = generateWhvAdvice(item);

    // Next Week Notice
    const nextNotice = document.getElementById('modalNextWeekNotice');
    if (nextNotice) {
        if (item.period === 'next' && !_aldi) {
            nextNotice.classList.remove('hidden');
        } else {
            nextNotice.classList.add('hidden');
        }
    }

    // Official store link (Direct to real supermarket official website)
    const linkElem = document.getElementById('modalOfficialLink');
    const cleanPrimary = cleanTitleForSearch(item.title) || item.title;
    const officialUrl = getOfficialStoreUrl(item);

    linkElem.href = officialUrl;
    const linkSpan = linkElem.querySelector('span');
    if (linkSpan) {
        linkSpan.textContent = t('open_official_store', { store: item.store });
    }
    document.getElementById('modalOfficialLinkBox').classList.remove('hidden');

    // Sub-item quick links (if title groups multiple items, e.g. Red Rock Deli, Smith's, Doritos)
    const subItems = extractSubProducts(item.title);
    const subItemsBox = document.getElementById('modalSubItemsBox');
    const subItemsList = document.getElementById('modalSubItemsList');
    if (subItemsBox && subItemsList) {
        if (subItems.length > 1) {
            subItemsList.innerHTML = '';
            subItems.forEach(sub => {
                const subLink = document.createElement('a');
                let targetUrl = '';
                if (item.store === 'Coles') {
                    targetUrl = `https://duckduckgo.com/?q=!ducky+site:coles.com.au+${encodeURIComponent(sub)}`;
                } else if (item.store === 'Woolworths') {
                    targetUrl = `https://duckduckgo.com/?q=!ducky+site:woolworths.com.au+${encodeURIComponent(sub)}`;
                } else {
                    targetUrl = `https://www.aldi.com.au/groceries/super-savers/`;
                }
                subLink.href = targetUrl;
                subLink.target = '_blank';
                subLink.rel = 'noopener noreferrer';
                subLink.className = "tag hover:opacity-80 transition inline-flex items-center gap-1";
                subLink.innerHTML = `<span>${sub}</span><i class="fa-solid fa-arrow-up-right-from-square text-[9px] opacity-70"></i>`;
                subItemsList.appendChild(subLink);
            });
            subItemsBox.classList.remove('hidden');
        } else {
            subItemsBox.classList.add('hidden');
        }
    }

    const modalWasHidden = modal.classList.contains('hidden');
    modal.classList.remove('hidden');
    backdrop.classList.remove('hidden');
    lockPage();
    if (modalWasHidden) { try { history.pushState({ overlay: 'modal' }, ''); } catch (e) {} }
}

function closeProductModal() {
    const wasOpen = !document.getElementById('productModal').classList.contains('hidden');
    document.getElementById('productModal').classList.add('hidden');
    document.getElementById('productModalBackdrop').classList.add('hidden');
    unlockPage();
    if (wasOpen && !_closingFromBack && history.state && history.state.overlay === 'modal') history.back();
    currentModalItem = null;
}

function modalAddCurrentToShoppingList() {
    if (currentModalItem) {
        addToShoppingList(currentModalItem);
        closeProductModal();
    }
}

function generateWhvAdvice(item) {
    const isHalf = item.discount_desc && (item.discount_desc.includes('1/2') || item.discount_desc.toLowerCase().includes('half'));
    const cat = item.category;
    const store = item.store;
    const key = isHalf ? 'half' : (['meat', 'seafood', 'health_vitamins', 'dairy_eggs', 'produce'].includes(cat) ? cat : (store === 'ALDI' ? 'aldi' : 'default'));
    const ADVICE = {
        zh: {
            half: '半價商品為本期折扣幅度最大的優惠。清潔用品、衛生紙、罐頭等可長期保存的商品，可於此時一併採購。',
            meat: '選購肉品時，建議參考每公斤單價（$/kg），以比較不同部位與包裝的實際價格。',
            seafood: '選購生鮮海鮮時建議使用保冷袋，返家後分裝冷凍以維持鮮度。',
            health_vitamins: '保健食品（如 Swisse、Blackmores）經常推出半價優惠，可於特價期間選購。',
            dairy_eggs: '鮮奶與雞蛋等日常用品，可一併比較 ALDI 的平日售價；起司與優格則可留意 Coles、Woolworths 的特價。',
            produce: '蔬果價格隨產季變動，建議參考每公斤單價選購。',
            aldi: 'ALDI 自有品牌的平日售價較低，適合採購米、食用油、雞蛋、麵包等日常主食。',
            default: '選購前可參考商品卡上的單位價格（$/100g 或 $/kg），比較不同包裝的實際價格。'
        },
        en: {
            half: 'Half-price specials offer the largest discount of the week. Long-life items such as cleaning products, toilet paper and canned food are worth buying during this period.',
            meat: 'Compare the price per kilogram ($/kg) to evaluate different cuts and pack sizes.',
            seafood: 'Bring an insulated bag for fresh seafood and portion it for the freezer at home.',
            health_vitamins: 'Supplements such as Swisse and Blackmores are regularly offered at half price; consider buying during these promotions.',
            dairy_eggs: "For everyday milk and eggs, compare ALDI's regular prices; look for cheese and yoghurt specials at Coles and Woolworths.",
            produce: 'Produce prices vary by season; compare the price per kilogram.',
            aldi: "ALDI's own brands have low everyday prices and suit staples such as rice, oil, eggs and bread.",
            default: 'Check the unit price ($/100g or $/kg) to compare the real cost of different pack sizes.'
        },
        ja: {
            half: '半額商品は今週最も割引率の高い特売です。洗剤やトイレットペーパー、缶詰など日持ちする商品は、この機会にまとめてご購入いただけます。',
            meat: '精肉は1kgあたりの価格（$/kg）で、部位や容量の異なる商品を比較できます。',
            seafood: '鮮魚・海産物には保冷バッグのご利用をおすすめします。ご帰宅後は小分けにして冷凍保存してください。',
            health_vitamins: 'サプリメント（Swisse、Blackmoresなど）は定期的に半額となるため、特売期間中のご購入をおすすめします。',
            dairy_eggs: '牛乳や卵などの日用品はALDIの通常価格もあわせてご比較ください。チーズやヨーグルトはColes・Woolworthsの特売をご確認ください。',
            produce: '青果の価格は季節により変動します。1kgあたりの価格を目安にお選びください。',
            aldi: 'ALDIのプライベートブランドは通常価格が低めで、米・食用油・卵・パンなどの日常的な食材に適しています。',
            default: '単位価格（$/100g・$/kg）を確認すると、容量の異なる商品の実質価格を比較できます。'
        },
        ko: {
            half: '반값 특가는 이번 주 할인 폭이 가장 큰 상품입니다. 세제, 화장지, 통조림 등 오래 보관할 수 있는 상품은 이 기간에 함께 구매하시는 것이 좋습니다.',
            meat: '정육은 kg당 가격($/kg)으로 부위와 용량이 다른 상품을 비교할 수 있습니다.',
            seafood: '신선 해산물은 보냉백을 이용하시고, 귀가 후 소분하여 냉동 보관하시기 바랍니다.',
            health_vitamins: '영양제(Swisse, Blackmores 등)는 정기적으로 반값 행사가 진행되므로 특가 기간에 구매하시는 것을 권장합니다.',
            dairy_eggs: '우유와 계란 등 생필품은 ALDI의 평소 가격도 함께 비교해 보시고, 치즈와 요거트는 Coles·Woolworths 특가를 확인해 주세요.',
            produce: '채소와 과일은 계절에 따라 가격이 달라지므로 kg당 가격을 참고해 주세요.',
            aldi: 'ALDI 자체 브랜드는 평소 가격이 낮아 쌀, 식용유, 계란, 빵 등 기본 식재료 구매에 적합합니다.',
            default: '단위 가격($/100g, $/kg)을 확인하시면 용량이 다른 상품의 실제 가격을 비교할 수 있습니다.'
        }
    };
    return (ADVICE[currentLang] || ADVICE.zh)[key];
}

// Shopping Drawer Operations
function toggleShoppingDrawer() {
    const drawer = document.getElementById('shoppingDrawer');
    const backdrop = document.getElementById('shoppingDrawerBackdrop');
    const isOpen = !drawer.classList.contains('translate-x-full');

    if (isOpen) {
        drawer.classList.add('translate-x-full');
        drawer.inert = true; // 關著時鍵盤 Tab 不會跑進看不到的清單
        backdrop.classList.add('hidden');
        unlockPage();
        // opened with a history step -> remove it, so the Back button isn't needed twice
        if (!_closingFromBack && history.state && history.state.overlay === 'drawer') history.back();
    } else {
        drawer.classList.remove('translate-x-full');
        drawer.inert = false;
        backdrop.classList.remove('hidden');
        lockPage();
        try { history.pushState({ overlay: 'drawer' }, ''); } catch (e) {}
        loadShoppingList();
    }
}

// Phone "back" (iPhone swipe from the left edge, Android back button) closes the open pop-up
// instead of leaving the website; the page behind never scrolls while a pop-up is open.
let _closingFromBack = false;
function lockPage() { document.documentElement.classList.add('is-locked'); }
function unlockPage() {
    const drawerOpen = !document.getElementById('shoppingDrawer').classList.contains('translate-x-full');
    const modalOpen = !document.getElementById('productModal').classList.contains('hidden');
    const fbOpen = !document.getElementById('feedbackBox').classList.contains('hidden');
    const favOpen = !document.getElementById('favManager').classList.contains('hidden');
    if (!drawerOpen && !modalOpen && !fbOpen && !favOpen) document.documentElement.classList.remove('is-locked');
}
// Close the top-most open overlay (phone Back button and the Esc key do the same thing)
function closeTopOverlay() {
    if (!document.getElementById('feedbackBox').classList.contains('hidden')) { closeFeedback(); return true; }
    if (!document.getElementById('favManager').classList.contains('hidden')) { closeFavManager(); return true; }
    if (!document.getElementById('productModal').classList.contains('hidden')) { closeProductModal(); return true; }
    if (!document.getElementById('shoppingDrawer').classList.contains('translate-x-full')) { toggleShoppingDrawer(); return true; }
    return false;
}
window.addEventListener('popstate', () => {
    _closingFromBack = true;
    try { closeTopOverlay(); } finally { _closingFromBack = false; }
});
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeTopOverlay(); return; }
    // product cards open with Enter / Space like a button
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && e.target.classList.contains('p-card')) {
        e.preventDefault();
        e.target.click();
    }
});
// After a reload the browser may still remember an overlay step that is no longer open
try { if (history.state && history.state.overlay) history.replaceState(null, ''); } catch (e) {}

// ---------------- Quantities: one line per product, with − / + ----------------
// A product is the same product when store + week + name match (database ids change every update).
function shoppingKey(it) {
    return `${it.store || ''}|${it.period || 'current'}|${it.title || ''}`;
}
let _shoppingQty = {};          // key -> quantity in the list
function refreshShoppingQtyMap() {
    _shoppingQty = {};
    getLocalShoppingList().forEach(it => {
        const k = shoppingKey(it);
        _shoppingQty[k] = (_shoppingQty[k] || 0) + (parseInt(it.quantity, 10) || 1);
    });
}
function qtyStepperHTML(q, small) {
    const minusIcon = q <= 1 ? 'fa-trash-can' : 'fa-minus';
    const minusLabel = q <= 1 ? t('delete') : '−1';
    return `<div class="qty-stepper${small ? ' is-small' : ''}" role="group">
        <button type="button" class="qty-btn" data-d="-1" aria-label="${minusLabel}"><i class="fa-solid ${minusIcon}"></i></button>
        <span class="qty-num num" aria-live="polite">${q}</span>
        <button type="button" class="qty-btn" data-d="1" aria-label="+1"><i class="fa-solid fa-plus"></i></button>
    </div>`;
}
// Product card: "+" when not in the list, "− 2 +" when it is
function renderQtyControl(card) {
    const box = card.querySelector('.p-qty');
    if (!box) return;
    const key = card.dataset.slKey;
    const q = _shoppingQty[key] || 0;
    if (box.dataset.q === String(q)) return;
    box.dataset.q = String(q);
    box.onclick = (e) => e.stopPropagation();
    if (!q) {
        box.innerHTML = `<button type="button" class="p-add" title="${t('add_to_list')}" aria-label="${t('add_to_list')}"><i class="fa-solid fa-plus text-[13px]"></i></button>`;
        box.firstElementChild.onclick = (e) => { e.stopPropagation(); addToShoppingList(card._slPayload); };
    } else {
        box.innerHTML = qtyStepperHTML(q);
        box.querySelectorAll('.qty-btn').forEach(b => {
            b.onclick = (e) => { e.stopPropagation(); changeShoppingQty(key, parseInt(b.dataset.d, 10)); };
        });
    }
}
function refreshCardQtyControls() {
    document.querySelectorAll('.p-card').forEach(renderQtyControl);
}
function changeShoppingQty(key, delta) {
    let items = getLocalShoppingList();
    const idx = items.findIndex(it => shoppingKey(it) === key);
    if (idx < 0) return;
    const q = (parseInt(items[idx].quantity, 10) || 1) + delta;
    if (q <= 0) items.splice(idx, 1);
    else items[idx].quantity = Math.min(q, 99);
    saveLocalShoppingList(items);
    loadShoppingList();
}
function changeShoppingQtyById(id, delta) {
    const it = getLocalShoppingList().find(x => x.id === id);
    if (it) changeShoppingQty(shoppingKey(it), delta);
}

// LocalStorage helpers for Shopping List in Static / Cloudflare Pages mode
function getLocalShoppingList() {
    try {
        const v = JSON.parse(safeStore.getItem('whv_shopping_items') || '[]');
        return Array.isArray(v) ? v.filter(x => x && typeof x === 'object' && x.title).map(sanitizeProduct) : [];
    } catch (e) {
        return [];
    }
}

function saveLocalShoppingList(items) {
    try { safeStore.setItem('whv_shopping_items', JSON.stringify(items)); } catch (e) {}
}

// Start/end dates of a special's week: 'Wed 7 Oct 2026 - Tue 13 Oct 2026' or ALDI's '(10/07 - 10/13)'
function parseWeekRange(text) {
    if (!text) return null;
    const MONTHS = ['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'];
    const year = Number(_brisbaneToday().slice(0, 4));
    const iso = (y, m, d) => `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    let m = [...text.matchAll(/(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*(\d{4})?/g)].filter(x => MONTHS.includes(x[2].toLowerCase()));
    if (m.length >= 2) {
        const ye = Number(m[1][3] || year), ys = Number(m[0][3] || ye);
        return { start: iso(ys, MONTHS.indexOf(m[0][2].toLowerCase()) + 1, m[0][1]), end: iso(ye, MONTHS.indexOf(m[1][2].toLowerCase()) + 1, m[1][1]) };
    }
    m = [...text.matchAll(/(\d{1,2})\/(\d{1,2})/g)];
    if (m.length >= 2) {
        // No year is written: the week is the one closest to today. On 31 Dec '(01/06 - 01/12)' is next January,
        // on 1 Jan '(12/30 - 01/05)' started last December (a fixed "this year" was wrong around New Year).
        const t = Date.parse(_brisbaneToday() + 'T00:00:00Z');
        const wrap = Number(m[1][1]) < Number(m[0][1]) ? 1 : 0;      // the week runs over New Year
        let best = null;
        for (const ys of [year - 1, year, year + 1]) {
            const r = { start: iso(ys, m[0][1], m[0][2]), end: iso(ys + wrap, m[1][1], m[1][2]) };
            const gap = Math.min(Math.abs(Date.parse(r.start + 'T00:00:00Z') - t), Math.abs(Date.parse(r.end + 'T00:00:00Z') - t));
            if (!best || gap < best.gap) best = { r, gap };
        }
        return best.r;
    }
    return null;
}

// Weekly switch-over for the shopping list: "next week" items become "this week" on Wednesday,
// and items whose special has ended are marked so nobody goes to the shop for an old price.
function rollShoppingListWeek(items) {
    const today = _brisbaneToday();
    let changed = false;
    const pool = (typeof staticSpecials !== 'undefined' && staticSpecials) || [];
    items.forEach(it => {
        if (!it.date_range && pool.length) {     // older list entries: find the week from today's data
            const m = pool.find(s => s.store === it.store && s.title === it.title && s.period === (it.period || 'current'))
                   || pool.find(s => s.store === it.store && s.title === it.title);
            if (m && m.date_range) { it.date_range = m.date_range; changed = true; }
        }
        const r = parseWeekRange(it.date_range);
        if (!r) return;
        if (it.period === 'next' && r.start <= today) { it.period = 'current'; changed = true; }
        const expired = r.end < today;
        if (!!it.expired !== expired) { it.expired = expired; changed = true; }
    });
    return changed;
}

// The data is made a few times a day; next week's specials are already in it before Wednesday. When next week
// starts (Brisbane date) before new data is out, move them into this week here, drop the specials that ended,
// and recount the numbers, so the site changes at midnight.
function rollWeek(items) {
    const today = _brisbaneToday();
    const ranges = new Map();
    const range = (it) => { const k = it.date_range || ''; if (!ranges.has(k)) ranges.set(k, parseWeekRange(k)); return ranges.get(k); };
    if (!items.some(it => it.period === 'next' && range(it) && range(it).start <= today)) return items;
    const was = {}, now = {}, out = [];
    for (const it of items) {
        const r = range(it);
        if (it.period === 'next' && r && r.start <= today) {
            if (priceTier(it) === 0) now[it.store] = (now[it.store] || 0) + 1;
            out.push(Object.assign({}, it, { period: 'current' }));
        } else if (it.period === 'current' && r && r.end < today) {
            if (priceTier(it) === 0) was[it.store] = (was[it.store] || 0) + 1;
        } else out.push(it);
    }
    // a store with under half last week's number of specials is still being read
    weekRoll = { day: today, thin: Object.keys(was).filter(s => (now[s] || 0) < was[s] * 0.5) };
    return out;
}

// The numbers stats.json carries for one week and region (export_static_data.py _region_stats)
function countItems(items, period, region) {
    const s = { total: 0, by_store: {}, half_price_count: 0, everyday_count: 0, everyday_by_store: {}, regular_count: 0, regular_by_store: {} };
    const add = (o, k) => { o[k] = (o[k] || 0) + 1; };
    for (const it of items) {
        if (it.period !== period || (it.rg && !it.rg.includes(region))) continue;
        const o = it.rp && it.rp[region];
        const p = o ? Object.assign({}, it, o) : it;
        if (isEverydayPrice(p)) { s.everyday_count++; add(s.everyday_by_store, p.store); }
        else if (isRegularPrice(p)) { s.regular_count++; add(s.regular_by_store, p.store); }
        else {
            s.total++; add(s.by_store, p.store);
            if ((p.store === 'ALDI' || (p.save_amount || 0) > 0) && isItemHalfPrice(p)) s.half_price_count++;
        }
    }
    return s;
}

// After rollWeek the counts and week dates in stats.json are last week's: count them again from the items
function applyWeekRollToStats() {
    if (!weekRoll || !rawSpecials || globalStats._rolled === weekRoll.day) return;
    const regions = globalStats.regions || (globalStats.regions = {});
    const pick = (p) => (rawSpecials.find(x => x.period === p && x.store !== 'ALDI' && parseWeekRange(x.date_range))
                      || rawSpecials.find(x => x.period === p) || {}).date_range || '';
    for (const r of Object.keys(regions)) {
        regions[r] = Object.assign({}, regions[r], { current: countItems(rawSpecials, 'current', r), next: countItems(rawSpecials, 'next', r) });
    }
    const b = globalStats.base_region || DEFAULT_REGION;
    const base = regions[b] || { current: countItems(rawSpecials, 'current', b), next: countItems(rawSpecials, 'next', b) };
    for (const p of ['current', 'next']) globalStats[p] = Object.assign({}, base[p], { date_range: pick(p) });
    globalStats._rolled = weekRoll.day;
}

async function rollIfDue() {
    if (!rawSpecials) return;
    let changed = false;
    // next week has started: fetch its file first (that load moves the week itself)
    if (!rawHasNext && nextWeekDue()) { await getStaticSpecials(); changed = rawHasNext; }
    const rolled = rollWeek(rawSpecials);
    if (rolled === rawSpecials && !changed) return;
    rawSpecials = rolled;
    regularLists = null;      // its "on special this week" set was built from last week
    staticSpecials = regionize(rawSpecials);
    updateStatsDisplay();
    updatePeriodBadges();
    loadSpecials();
    try { renderFavPanel(); } catch (e) {}
}

// Check again just after each Brisbane midnight (a hidden tab's timer may run late; coming back to the page checks too)
function scheduleMidnightRoll() {
    setTimeout(() => { rollIfDue(); scheduleMidnightRoll(); }, 86400000 - (Date.now() + 10 * 3600 * 1000) % 86400000 + 5000);
}

function repairLocalShoppingItems() {
    try {
        let items = getLocalShoppingList();
        if (!items || items.length === 0) return;
        let changed = rollShoppingListWeek(items);
        const byKey = new Map();
        items = items.filter(it => {
            const k = shoppingKey(it);
            const first = byKey.get(k);
            if (!first) { it.quantity = parseInt(it.quantity, 10) || 1; byKey.set(k, it); return true; }
            first.quantity = Math.min(99, first.quantity + (parseInt(it.quantity, 10) || 1));
            changed = true;
            return false;
        });
        const pool = (typeof staticSpecials !== 'undefined' && staticSpecials) || [];
        items.forEach(it => {
            const price = (typeof it.price === 'number') ? it.price : (parseFloat(it.price) || 0);
            let was = (typeof it.was_price === 'number') ? it.was_price : (parseFloat(it.was_price) || 0);
            let save = (typeof it.save_amount === 'number') ? it.save_amount : (parseFloat(it.save_amount) || 0);

            // Match against staticSpecials pool if available
            if ((save <= 0 || was <= 0) && pool.length > 0) {
                const match = pool.find(s => (it.product_id && s.id === it.product_id) || (s.title === it.title && s.store === it.store));
                if (match) {
                    const matchPrice = (typeof match.price === 'number') ? match.price : (parseFloat(match.price) || 0);
                    const matchWas = (typeof match.was_price === 'number') ? match.was_price : (parseFloat(match.was_price) || 0);
                    let matchSave = (typeof match.save_amount === 'number') ? match.save_amount : (parseFloat(match.save_amount) || 0);
                    if (matchSave <= 0 && matchWas > matchPrice && matchPrice > 0) {
                        matchSave = Math.round((matchWas - matchPrice) * 100) / 100;
                    }
                    if (matchSave > 0 && save <= 0) {
                        save = matchSave;
                        it.save_amount = save;
                        changed = true;
                    }
                    if (matchWas > 0 && was <= 0) {
                        was = matchWas;
                        it.was_price = was;
                        changed = true;
                    }
                }
            }

            // Derive save from was - price
            if (save <= 0 && was > price && price > 0) {
                save = Math.round((was - price) * 100) / 100;
                it.save_amount = save;
                changed = true;
            }
            // Derive was from price + save
            if (was <= 0 && save > 0 && price > 0) {
                was = Math.round((price + save) * 100) / 100;
                it.was_price = was;
                changed = true;
            }
        });
        if (changed) {
            saveLocalShoppingList(items);
        }
    } catch (e) {
        console.error('Error repairing shopping list items:', e);
    }
}

function getLocalShoppingData() {
    const items = getLocalShoppingList();
    const grouped = {'Woolworths': [], 'Coles': [], 'ALDI': [], [CW_STORE]: [], 'Other': []};
    let total_cost = 0;
    let total_saved = 0;
    let total_original = 0;
    items.forEach(it => {
        const st = it.store || 'Other';
        if (!grouped[st]) grouped[st] = [];
        grouped[st].push(it);
        const price = (typeof it.price === 'number') ? it.price : (parseFloat(it.price) || 0);
        const qty = it.quantity || 1;
        total_cost += price * qty;

        let save = (typeof it.save_amount === 'number') ? it.save_amount : (parseFloat(it.save_amount) || 0);
        const was = (typeof it.was_price === 'number') ? it.was_price : (parseFloat(it.was_price) || 0);
        if (save <= 0 && was > price && price > 0) {
            save = Math.round((was - price) * 100) / 100;
        }
        total_saved += save * qty;

        const origPrice = (was > price) ? was : (save > 0 ? (price + save) : price);
        total_original += origPrice * qty;
    });

    const calculatedOriginal = Math.round((total_cost + total_saved) * 100) / 100;
    const finalOriginal = Math.max(Math.round(total_original * 100) / 100, calculatedOriginal);

    return {
        items,
        grouped,
        total_items: items.reduce((n, it) => n + (parseInt(it.quantity, 10) || 1), 0),
        total_original: finalOriginal,
        total_saved: Math.round(total_saved * 100) / 100,
        total_cost: Math.round(total_cost * 100) / 100
    };
}

async function loadShoppingList() {
    repairLocalShoppingItems();
    refreshShoppingQtyMap();
    refreshCardQtyControls();
    let data = null;
    try {
        const res = await apiFetch('/api/shopping-list');
        if (res.ok) {
            data = await res.json();
        } else {
            data = getLocalShoppingData();
        }
    } catch (e) {
        data = getLocalShoppingData();
    }

    try {
        const originalTotal = data.total_original !== undefined ? data.total_original : (data.total_cost + (data.total_saved || 0));
        const discountTotal = data.total_saved || 0;
        const checkoutTotal = data.total_cost || 0;

        const elCartBadge = document.getElementById('cartCountBadge');
        if (elCartBadge) elCartBadge.textContent = data.total_items || 0;


        const elOriginal = document.getElementById('drawerOriginalTotal');
        if (elOriginal) elOriginal.textContent = `$${originalTotal.toFixed(2)}`;

        const elDiscount = document.getElementById('drawerDiscountTotal');
        if (elDiscount) elDiscount.textContent = `- $${discountTotal.toFixed(2)}`;

        const elCheckout = document.getElementById('drawerCheckoutTotal');
        if (elCheckout) elCheckout.textContent = `$${checkoutTotal.toFixed(2)}`;

        const elTotalCost = document.getElementById('drawerTotalCost');
        if (elTotalCost) elTotalCost.textContent = `$${checkoutTotal.toFixed(2)}`;

        const elTotalSaved = document.getElementById('drawerTotalSaved');
        if (elTotalSaved) elTotalSaved.textContent = `$${discountTotal.toFixed(2)}`;

        const container = document.getElementById('shoppingListContainer');
        container.innerHTML = '';

        if (!data.items || data.items.length === 0) {
            container.innerHTML = `
                <div class="py-20 text-center t-ink-3">
                    <i class="fa-solid fa-basket-shopping text-3xl mb-4 opacity-40"></i>
                    <p class="text-[14px] font-semibold t-ink-2">${t('empty_manifest')}</p>
                    <p class="text-[12px] mt-1">${t('empty_manifest_sub')}</p>
                </div>
            `;
            return;
        }

        const stores = [...STORE_LIST, 'Other'];
        stores.forEach(store => {
            const items = data.grouped[store];
            if (!items || items.length === 0) return;

            const dotClass = storeDotClass(store);

            let storeSubtotal = items.reduce((acc, cur) => acc + (cur.price * (parseInt(cur.quantity, 10) || 1)), 0);

            const section = document.createElement('div');
            section.className = 'list-section space-y-2';
            section.innerHTML = `
                <div class="flex items-center justify-between px-1 pb-1 text-[13px]">
                    <span class="store-label"><i class="store-dot ${dotClass}"></i>${escHTML(storeLabel(store))} <span class="t-ink-3 font-normal">(${items.reduce((n, it) => n + (parseInt(it.quantity, 10) || 1), 0)})</span></span>
                    <span class="num font-semibold t-ink-2">${t('subtotal')} $${storeSubtotal.toFixed(2)}</span>
                </div>
                <div class="space-y-1.5">
                    ${items.map(it => {
                        const itPrice = parseSupermarketPrice(it.price_display, it.price);
                        const itPriceNum = (typeof it.price === 'number') ? it.price : (parseFloat(it.price) || 0);
                        let itSave = (typeof it.save_amount === 'number') ? it.save_amount : (parseFloat(it.save_amount) || 0);
                        let itWas = (typeof it.was_price === 'number') ? it.was_price : (parseFloat(it.was_price) || 0);
                        if (itSave <= 0 && itWas > itPriceNum && itPriceNum > 0) {
                            itSave = Math.round((itWas - itPriceNum) * 100) / 100;
                        } else if (itWas <= 0 && itSave > 0 && itPriceNum > 0) {
                            itWas = Math.round((itPriceNum + itSave) * 100) / 100;
                        }
                        const fallbackImg = DEFAULT_FALLBACK_IMG;
                        return `
                        <div class="list-item ${it.is_bought ? 'opacity-40' : ''}">
                            <div class="flex items-center gap-2.5 flex-1 min-w-0">
                                <input 
                                    type="checkbox" 
                                    ${it.is_bought ? 'checked' : ''} 
                                    onchange="toggleShoppingItem(${it.id}, this.checked)"
                                    class="w-4 h-4 cursor-pointer shrink-0" style="accent-color: var(--accent)"
                                />
                                <!-- Product Image Thumbnail -->
                                <div class="w-12 h-12 rounded-lg p-1 flex items-center justify-center shrink-0 overflow-hidden" style="background:#fff;border:1px solid var(--line)">
                                    <img 
                                        src="${it.image_url || fallbackImg}" 
                                        alt="${escHTML(it.title)}" 
                                        loading="lazy" 
                                        class="max-h-full max-w-full object-contain"
                                        onerror="this.onerror=null;this.src=DEFAULT_FALLBACK_IMG"
                                    />
                                </div>
                                <div class="min-w-0 flex-1">
                                    <div class="flex items-center gap-1.5">
                                        <h4 class="text-[13px] font-medium t-ink truncate ${it.is_bought ? 'line-through' : ''}" title="${escHTML(it.title)}">
                                             ${it.title}
                                        </h4>
                                        <span class="tag shrink-0 ${it.expired ? 'is-sale' : (it.period === 'next' ? 'is-next' : '')}">
                                            ${it.expired ? t('expired_tag') : (it.period === 'next' ? t('next_cycle') : t('current_cycle'))}
                                        </span>
                                    </div>
                                    ${(() => {
                                        const itTrans = getProductTranslation(it, currentLang);
                                        return (itTrans && currentLang !== 'en') ? `<div class="text-[12px] t-ink-2 truncate mt-0.5" title="${escHTML(itTrans)}">${itTrans}</div>` : '';
                                    })()}
                                    <div class="text-[12px] t-ink-3 flex items-center gap-2 mt-0.5 flex-wrap num">
                                        <span class="font-semibold t-ink">${itPrice.displayWithUnit}</span>
                                        ${(parseInt(it.quantity, 10) || 1) > 1 ? `<span class="t-ink-2">× ${it.quantity} = <b class="t-ink">$${(itPriceNum * it.quantity).toFixed(2)}</b></span>` : ''}
                                        ${itSave > 0 ? `<span class="t-sale font-medium">${t('save_badge', { amount: itSave.toFixed(2) })}</span>` : ''}
                                        ${itWas > 0 ? `<span class="line-through">${t('was_price')} $${itWas.toFixed(2)}</span>` : ''}
                                    </div>
                                </div>
                            </div>
                            <div class="list-qty" data-id="${it.id}">${qtyStepperHTML(parseInt(it.quantity, 10) || 1, true)}</div>
                        </div>
                    `;}).join('')}
                </div>
            `;
            container.appendChild(section);
        });
        container.querySelectorAll('.list-qty').forEach(box => {
            const id = Number(box.dataset.id);
            box.querySelectorAll('.qty-btn').forEach(b => {
                b.onclick = () => changeShoppingQtyById(id, parseInt(b.dataset.d, 10));
            });
        });

    } catch (e) {
        console.error('Failed to load shopping list', e);
    }
}

async function addToShoppingList(item) {
    trackInterest(item, 'a');
    const price = (typeof item.price === 'number') ? item.price : (parseFloat(item.price) || 0);
    let save = (typeof item.save_amount === 'number') ? item.save_amount : (parseFloat(item.save_amount) || 0);
    let was = (typeof item.was_price === 'number') ? item.was_price : (parseFloat(item.was_price) || 0);

    if (save <= 0 && was > price && price > 0) {
        save = Math.round((was - price) * 100) / 100;
    } else if (was <= 0 && save > 0 && price > 0) {
        was = Math.round((price + save) * 100) / 100;
    }

    const payload = {
        product_id: item.id,
        store: item.store,
        period: item.period || currentPeriod,
        date_range: item.date_range || '',
        title: item.title,
        price: price,
        price_display: item.price_display,
        quantity: 1,
        image_url: item.image_url,
        save_amount: save,
        was_price: was
    };

    try {
        const res = await apiFetch('/api/shopping-list', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        if (res.ok) {
            showToast(`${t('added')}: ${item.title.substring(0, 18)}…`);
            loadShoppingList();
            return;
        }
    } catch (e) {}

    // Fallback to localStorage
    const items = getLocalShoppingList();
    const existing = items.find(it => shoppingKey(it) === shoppingKey(payload));
    if (existing) {
        existing.quantity = Math.min(99, (parseInt(existing.quantity, 10) || 1) + 1);
        saveLocalShoppingList(items);
        showToast(`${t('added')}: ${item.title.substring(0, 18)}… × ${existing.quantity}`);
        loadShoppingList();
        return;
    }
    payload.id = Date.now();
    payload.is_bought = false;
    items.push(payload);
    saveLocalShoppingList(items);
    showToast(`${t('added')}: ${item.title.substring(0, 18)}…`);
    loadShoppingList();
}

async function toggleShoppingItem(id, isBought) {
    try {
        const res = await apiFetch(`/api/shopping-list/${id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_bought: isBought })
        });
        if (res.ok) {
            loadShoppingList();
            return;
        }
    } catch (e) {}

    const items = getLocalShoppingList();
    const target = items.find(it => it.id === id);
    if (target) target.is_bought = isBought;
    saveLocalShoppingList(items);
    loadShoppingList();
}

async function deleteShoppingItem(id) {
    try {
        const res = await apiFetch(`/api/shopping-list/${id}`, { method: 'DELETE' });
        if (res.ok) {
            loadShoppingList();
            return;
        }
    } catch (e) {}

    let items = getLocalShoppingList();
    items = items.filter(it => it.id !== id);
    saveLocalShoppingList(items);
    loadShoppingList();
}

async function clearShoppingList() {
    if (!confirm(currentLang === 'zh' ? '確定要清空採買清單？' : t('clear_manifest') + '?')) return;
    try {
        const res = await apiFetch('/api/shopping-list', { method: 'DELETE' });
        if (res.ok) {
            showToast(t('clear_manifest'));
            loadShoppingList();
            return;
        }
    } catch (e) {}

    saveLocalShoppingList([]);
    showToast(t('clear_manifest'));
    loadShoppingList();
}

async function copyShoppingList() {
    try {
        let data = null;
        try {
            const res = await apiFetch('/api/shopping-list');
            if (res.ok) data = await res.json();
            else data = getLocalShoppingData();
        } catch (err) {
            data = getLocalShoppingData();
        }

        if (!data.items || data.items.length === 0) {
            showToast(t('empty_manifest'), 'fa-circle-exclamation', true);
            return;
        }

        let text = `🛒 ${t('shopping_manifest')} (${new Date().toLocaleDateString()})\n`;
        text += `🇦🇺 All prices in AUD ($)\n\n`;
        const stores = [...STORE_LIST, 'Other'];
        stores.forEach(st => {
            const items = data.grouped[st];
            if (items && items.length > 0) {
                text += `【${storeLabel(st)}】\n`;
                items.forEach((it, idx) => {
                    const tag = it.expired ? `[${t('expired_tag')}]` : (it.period === 'next' ? `[${t('next_cycle')}]` : `[${t('current_cycle')}]`);
                    const itPrice = parseSupermarketPrice(it.price_display, it.price);
                    const itTrans = getProductTranslation(it, currentLang);
                    const titleDisplay = (itTrans && currentLang !== 'en') ? `${it.title} (${itTrans})` : it.title;
                    const qty = parseInt(it.quantity, 10) || 1;
                    const qtyText = qty > 1 ? ` × ${qty} = $${((parseFloat(it.price) || 0) * qty).toFixed(2)}` : '';
                    text += `  ${idx + 1}. ${tag} ${titleDisplay} - ${itPrice.displayWithUnit}${qtyText}\n`;
                });
                text += `\n`;
            }
        });

        const origTotal = data.total_original !== undefined ? data.total_original : (data.total_cost + (data.total_saved || 0));
        text += `💰 ${t('original_total')} $${origTotal.toFixed(2)}\n`;
        text += `🏷️ ${t('discount_total')} - $${data.total_saved.toFixed(2)}\n`;
        text += `🧾 ${t('checkout_total')} $${data.total_cost.toFixed(2)}`;

        await navigator.clipboard.writeText(text);
        showToast(t('copied'));
    } catch (e) {
        showToast(currentLang === 'zh' ? '複製失敗，請手動選取文字' : 'Copy failed', 'fa-circle-xmark', true);
    }
}

async function triggerUpdate() {
    if (isUpdating) return;
    if (!confirm(currentLang === 'zh' ? '確定要更新型錄？' : t('update_feed') + '?')) return;

    try {
        const res = await apiFetch('/api/update?pages=10', { method: 'POST' });
        const data = await res.json();
        showToast(t('updating'));
        checkUpdateStatus();
    } catch (e) {
        showToast(currentLang === 'zh' ? '更新失敗，請稍後再試' : 'Update failed', 'fa-circle-xmark', true);
    }
}

async function checkUpdateStatus() {
    const updateBtn = document.getElementById('updateBtn');
    const updateIcon = document.getElementById('updateIcon');
    const updateText = document.getElementById('updateBtnText');

    try {
        const res = await apiFetch('/api/update-status');
        const data = await res.json();

        if (data.is_updating) {
            isUpdating = true;
            if (updateBtn) updateBtn.disabled = true;
            if (updateIcon) updateIcon.classList.add('fa-spin');
            if (updateText) updateText.textContent = t('updating');
            setTimeout(checkUpdateStatus, 3000);
        } else {
            if (isUpdating) {
                showToast(t('update_done'));
                loadStats();
                loadSpecials();
            }
            isUpdating = false;
            if (updateBtn) updateBtn.disabled = false;
            if (updateIcon) updateIcon.classList.remove('fa-spin');
            if (updateText) updateText.textContent = t('update_feed');
        }
    } catch (e) {
        // Background update status check optional
    }
}

// Creator Announcement / 站長的話 (多語系同步切換)
let cachedAnnouncement = null;

async function loadAnnouncement() {
    try {
        cachedAnnouncement = await fetchStaticJson('announcement.json');
        if (cachedAnnouncement) {
            renderAnnouncement();
        }
    } catch (e) {
        console.log('No announcement available');
    }
}

function renderAnnouncement() {
    const box = document.getElementById('announcementBox');
    if (!box || !cachedAnnouncement) return;

    if (!cachedAnnouncement.enabled) {
        box.classList.add('hidden');
        return;
    }

    const isDismissed = safeStore.getItem('dismiss_announcement_date');
    if (isDismissed === cachedAnnouncement.date) {
        box.classList.add('hidden');
        return;
    }

    // Read language specific announcement
    const langData = cachedAnnouncement[currentLang] || cachedAnnouncement['zh'] || cachedAnnouncement;

    document.getElementById('announcementTitle').textContent = langData.title || cachedAnnouncement.title || '網站公告';
    document.getElementById('announcementAuthor').textContent = langData.author || cachedAnnouncement.author || '網站管理員';
    document.getElementById('announcementDate').textContent = cachedAnnouncement.date || '';
    document.getElementById('announcementBadge').textContent = langData.badge || cachedAnnouncement.badge || '最新公告';
    document.getElementById('announcementContent').textContent = langData.content || cachedAnnouncement.content || '';

    const linkElem = document.getElementById('announcementLink');
    const linkText = document.getElementById('announcementLinkText');
    const linkUrl = cachedAnnouncement.link_url || langData.link_url;
    if (linkUrl && linkUrl.trim()) {
        linkElem.href = linkUrl;
        // 自家網站同分頁開啟，外部網站才開新分頁
        let own = false; try { own = /\.pages\.dev$/.test(new URL(linkUrl, location.href).hostname); } catch (e) {}
        linkElem.target = own ? '_self' : '_blank';
        linkText.textContent = langData.link_text || '了解更多';
        linkElem.classList.remove('hidden');
    } else {
        linkElem.classList.add('hidden');
    }

    box.classList.remove('hidden');
}

function toggleAnnouncementOpen() {
    const box = document.getElementById('announcementBox');
    if (!box) return;
    const open = !box.classList.contains('is-open');
    box.classList.toggle('is-open', open);
    const btn = box.querySelector('.notice-toggle');
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
}

function dismissAnnouncement() {
    const box = document.getElementById('announcementBox');
    if (box) {
        box.classList.add('hidden');
        const dateText = document.getElementById('announcementDate').textContent;
        if (dateText) {
            safeStore.setItem('dismiss_announcement_date', dateText);
        }
    }
}

// App Initialization (Runs after all constants, models, and UI functions are defined)
function initApp() {
    isStaticMode = window.location.hostname.includes('pages.dev') ||
                   window.location.hostname.includes('github.io') ||
                   window.location.protocol === 'file:' ||
                   window.location.hostname === 'localhost' ||
                   window.location.hostname === '127.0.0.1' ||
                   !window.location.port;

    initTheme();
    initAccount();
    initLanguage();
    renderCategoryBar();
    initCategoryArrows();
    initScrollListeners();
    loadStats();
    loadAnnouncement();
    loadSpecials();
    applyUrlSearch();
    loadShoppingList();
    checkUpdateStatus();
    setTimeout(loadTranslations, 1500);
    setTimeout(() => checkForNewData(true), 8000);   // a slow connection may have shown the saved copy first
    scheduleMidnightRoll();
    setTimeout(recordVisit, 1500);
}

// 2026-12-14 the owner's own devices (站長模式 ?owner=1, see platform.js) and automated browsers
// (preview screenshots ?shot=, Playwright / headless checks) are not counted anywhere.
function notCounted() {
    try {
        if (window.OZWHOwner && !window.OZWHOwner.counted) return true;
        if (localStorage.getItem('ozwh-owner')) return true;
        if (navigator.webdriver === true || /[?&]shot=/.test(location.search)) return true;
        return /HeadlessChrome|Lighthouse/i.test(navigator.userAgent || '');
    } catch (e) { return false; }
}

// Anonymous visitor count for the owner's dashboard: a random id made up by this browser
// (no name, email or IP), phone/computer, language and state. "Do Not Track" is respected.
function recordVisit() {
    try {
        if (navigator.doNotTrack === '1' || window.doNotTrack === '1') return;
        if (!/pages\.dev$|^localhost$|^127\.0\.0\.1$/.test(location.hostname)) return;
        if (notCounted()) return;
        let vid = safeStore.getItem('vid');
        if (!vid || !/^[a-f0-9]{16,32}$/.test(vid)) {
            const a = new Uint8Array(12);
            crypto.getRandomValues(a);
            vid = [...a].map(b => b.toString(16).padStart(2, '0')).join('');
            safeStore.setItem('vid', vid);
        }
        fetch('/api/hit', {
            method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vid, device: window.innerWidth < 768 ? 'mobile' : 'desktop', lang: currentLang, region: currentRegion })
        }).catch(() => {});
    } catch (e) {}
}

// Anonymous product interest (counts only): which specials people open, add to a list or save.
// It teaches the default order what people really look at (see functions/api/track.js).
// Nothing about the visitor is sent; each product and action counts once a day per browser;
// "Do Not Track" is respected.
function trackInterest(item, ev) {
    try {
        if (!item || !item.title || !['v', 'a', 'f'].includes(ev)) return;
        if (isRegularPrice(item)) return;     // regular prices stay out of 熱門
        if (navigator.doNotTrack === '1' || window.doNotTrack === '1') return;
        if (!/pages\.dev$|^localhost$|^127\.0\.0\.1$/.test(location.hostname)) return;
        if (notCounted()) return;
        const k = String(item.title).trim().replace(/\s+/g, ' ').toLowerCase().slice(0, 160);
        const day = new Date(Date.now() + 10 * 3600 * 1000).toISOString().slice(0, 10);
        let h = 2166136261;                                     // short fingerprint of "action|product"
        for (const ch of ev + '|' + k) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619) >>> 0; }
        const tag = h.toString(36);
        let seen = {};
        try { seen = JSON.parse(safeStore.getItem('ti') || '{}') || {}; } catch (e) { seen = {}; }
        if (seen.d !== day || !Array.isArray(seen.s)) seen = { d: day, s: [] };
        if (seen.s.includes(tag)) return;
        seen.s.push(tag);
        if (seen.s.length > 400) seen.s = seen.s.slice(-400);
        safeStore.setItem('ti', JSON.stringify(seen));
        fetch('/api/track', {
            method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ k, e: ev })
        }).catch(() => {});
    } catch (e) {}
}

// =====================================================================
//  匿名意見箱: the message goes straight to the owner's mailbox (Web3Forms, free, no backend).
//  Nothing identifying is sent: no name, no email, no IP stored by this site.
// =====================================================================
const FEEDBACK_ACCESS_KEY = 'ed265f26-46f5-4048-9eb6-d7d6d4a6c09f';   // Web3Forms access key (safe to be public: it can only email the owner)
let feedbackType = 'suggestion';
// Until the access key is added, keep the feedback entry points hidden (nothing that can't work is shown)
if (!FEEDBACK_ACCESS_KEY) document.documentElement.classList.add('fb-off');

function openFeedback(prefill) {
    const box = document.getElementById('feedbackBox');
    const msg = document.getElementById('fbMessage');
    const st = document.getElementById('fbStatus');
    st.classList.add('hidden'); st.className = 'text-[13px] hidden';
    msg.placeholder = t('fb_placeholder');
    if (prefill) msg.value = prefill;
    updateFeedbackCount();
    document.getElementById('feedbackBackdrop').classList.remove('hidden');
    const wasHidden = box.classList.contains('hidden');
    box.classList.remove('hidden');
    lockPage();
    if (wasHidden) { try { history.pushState({ overlay: 'feedback' }, ''); } catch (e) {} }
    setTimeout(() => { try { msg.focus({ preventScroll: true }); msg.setSelectionRange(msg.value.length, msg.value.length); } catch (e) {} }, 60);
}
function closeFeedback() {
    const box = document.getElementById('feedbackBox');
    const wasOpen = !box.classList.contains('hidden');
    box.classList.add('hidden');
    document.getElementById('feedbackBackdrop').classList.add('hidden');
    unlockPage();
    if (wasOpen && !_closingFromBack && history.state && history.state.overlay === 'feedback') history.back();
}
function pickFeedbackType(btn) {
    document.querySelectorAll('#fbTypes .fb-type').forEach(b => b.classList.toggle('is-active', b === btn));
    feedbackType = btn.dataset.type;
}
function updateFeedbackCount() {
    const n = (document.getElementById('fbMessage').value || '').length;
    document.getElementById('fbCount').textContent = `${n} / 1000`;
}
function reportCurrentProduct() {
    const it = currentModalItem;
    closeProductModal();
    const btn = document.querySelector('#fbTypes [data-type="data_error"]');
    if (btn) pickFeedbackType(btn);
    // say which price the visitor saw: a regular or everyday price is not "this week's special"
    const kind = it ? priceTypeOf(it) : '';
    const label = kind === 'regular' ? regularLabel(it) : kind === 'everyday' ? t('everyday_badge')
        : (currentPeriod === 'next' ? t('next_cycle') : t('current_cycle'));
    const info = it ? `【${it.store}】${it.title}  $${Number(it.price || 0).toFixed(2)}（${label}）\n` : '';
    setTimeout(() => openFeedback(info + t('fb_report_prompt')), 150);
}
async function sendFeedback() {
    const msgEl = document.getElementById('fbMessage');
    const st = document.getElementById('fbStatus');
    const btn = document.getElementById('fbSend');
    const message = (msgEl.value || '').trim();
    const show = (text, ok) => { st.textContent = text; st.className = 'text-[13px] ' + (ok ? 'is-ok' : 'is-err'); };
    if (message.length < 2) { show(t('fb_too_short'), false); return; }
    if (document.getElementById('fbBot').checked) return;           // spam robot
    let last = 0;
    try { last = +safeStore.getItem('fb_last_sent') || 0; } catch (e) {}
    if (Date.now() - last < 30000) { show(t('fb_wait'), false); return; }
    btn.disabled = true;
    const typeLabel = { suggestion: '建議', data_error: '價格/商品有誤', bug: '網站問題', other: '其他' }[feedbackType] || feedbackType;
    const device = window.innerWidth < 768 ? '手機' : '電腦';
    // 1) backup copy in the site's own database (never lost, even if the email service is full)
    let savedToDb = false;
    try {
        const r = await fetch('/api/feedback', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ type: feedbackType, message, lang: currentLang, region: currentRegion, device, botcheck: '' })
        });
        const d = await r.json().catch(() => ({}));
        savedToDb = !!(r.ok && d.ok);
        if (r.status === 429) { show(t('fb_wait'), false); btn.disabled = false; return; }
    } catch (e) {}
    const finishOk = () => {
        try { safeStore.setItem('fb_last_sent', String(Date.now())); } catch (e) {}
        msgEl.value = '';
        updateFeedbackCount();
        show(t('fb_thanks'), true);
        showToast(t('fb_thanks'));
        setTimeout(closeFeedback, 1600);
    };
    if (!FEEDBACK_ACCESS_KEY) {
        if (savedToDb) finishOk(); else show(t('fb_not_ready'), false);
        btn.disabled = false;
        return;
    }
    // 2) email to the owner
    try {
        const res = await fetch('https://api.web3forms.com/submit', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({
                access_key: FEEDBACK_ACCESS_KEY,
                subject: `【意見回饋】${typeLabel}：${message.slice(0, 30)}`,
                from_name: '澳洲超市特價資訊 · 意見回饋',
                '類型': typeLabel,
                '內容': message,
                '訪客使用的語言': currentLang,
                '訪客選的地區': currentRegion,
                '裝置': device,
                '送出時間（布里斯本）': new Date().toLocaleString('zh-TW', { timeZone: 'Australia/Brisbane' }),
                botcheck: ''
            })
        });
        const data = await res.json().catch(() => ({}));
        if ((res.ok && data.success) || savedToDb) finishOk();
        else show(t('fb_failed'), false);
    } catch (e) {
        if (savedToDb) finishOk(); else show(t('fb_failed'), false);
    } finally {
        btn.disabled = false;
    }
}
document.addEventListener('input', (e) => { if (e.target && e.target.id === 'fbMessage') updateFeedbackCount(); });

// ---------- Always show the latest week ----------
// Phones keep yesterday's tab in memory and show it again without reloading (and a slow connection
// may show the saved offline copy). Whenever the page comes back to the screen, check for newer data.
let lastFreshCheck = 0;
async function checkForNewData(force) {
    if (!rawSpecials) {
        // the first download failed (no reception): try again now instead of staying empty
        try { staticJsonCache.clear(); } catch (e) {}
        try { if (!globalStats) await loadStats(); await loadSpecials(); renderFavPanel(); } catch (e) {}
        return;
    }
    rollIfDue();
    if (!isStaticMode) return;
    if (!force && Date.now() - lastFreshCheck < 3 * 60 * 1000) return;
    lastFreshCheck = Date.now();
    try {
        const res = await fetch('/data/stats.json?fresh=' + Date.now(), { cache: 'no-store' });
        if (!res.ok) return;
        const fresh = await res.json();
        if (!fresh || !fresh.data_updated_at || !globalStats || fresh.data_updated_at === globalStats.data_updated_at) return;
        staticJsonCache.clear();
        staticJsonCache.set('stats.json', fresh);
        rawSpecials = null;
        rawHasNext = false;
        staticSpecials = [];
        globalStats = fresh;
        updateStatsDisplay();
        await loadSpecials();
        try { renderFavPanel(); } catch (e) {}
        showToast(t('data_refreshed'), 'fa-rotate');
    } catch (e) {}
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') checkForNewData(); });
window.addEventListener('pageshow', (e) => { if (e.persisted) checkForNewData(true); });
window.addEventListener('focus', () => checkForNewData());
window.addEventListener('online', () => checkForNewData(true));
setInterval(() => { if (document.visibilityState === 'visible') checkForNewData(true); }, 30 * 60 * 1000);

// ---------- Offline support (works in supermarkets with bad reception) ----------
function initOfflineSupport() {
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
        window.addEventListener('load', () => {
            navigator.serviceWorker.register('/sw.js').catch(err => console.log('Service worker not registered', err));
        });
    }
    const notify = (online) => {
        try { showToast(t(online ? 'back_online' : 'offline_notice'), online ? 'fa-wifi' : 'fa-cloud', !online); } catch (e) {}
    };
    window.addEventListener('offline', () => notify(false));
    window.addEventListener('online', () => notify(true));
    if (navigator.onLine === false) setTimeout(() => notify(false), 1200);
}
initOfflineSupport();

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}



// Phone: the search box and filters (then the store counts) sit right under the week title, above the categories, so they are the first
// thing to reach; on a wider screen they go back to the top of the product list
function placeToolbar() {
    const bar = document.getElementById('mainToolbar'), slot = document.getElementById('mobileToolbarSlot');
    const main = document.querySelector('main');
    if (!bar || !slot || !main) return;
    const phone = window.matchMedia('(max-width: 640px)').matches;
    if (phone && bar.parentNode !== slot) slot.appendChild(bar);
    else if (!phone && bar.parentNode !== main) main.insertBefore(bar, main.firstChild);
    // the counts per supermarket (a small bar chart) follow the search box on a phone, so search stays on top
    const hero = document.getElementById('heroSection');
    ['statsRow', 'statsNote', 'storeNotices'].forEach(id => {
        const el = document.getElementById(id);
        if (!el || !hero) return;
        if (phone && el.parentNode !== slot) slot.appendChild(el);
        else if (!phone && el.parentNode !== hero) hero.appendChild(el);
    });
}
placeToolbar();
try { window.matchMedia('(max-width: 640px)').addEventListener('change', placeToolbar); } catch (e) { /* old Safari */ }

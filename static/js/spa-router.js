// ========== SPA 无刷新路由系统 ==========
// 点击导航不刷新页面，瞬时切换

const SpaRouter = (() => {
    const pageCache = new Map();      // 页面内容缓存：url -> { title, content, scripts }
    const loadedScripts = new Set();  // 已加载的 JS 文件路径
    let currentPageKey = null;
    let isTransitioning = false;

    // 页面模块与初始化函数的映射
    const pageInitMap = {
        '/dashboard': 'initDashboardPage',
        '/orders': 'initOrdersPage',
        '/customers': 'initCustomersPage',
        '/funnel': 'initFunnelPage',
        '/shipments': 'initShipmentsPage',
        '/products': 'initProductsPage',
        '/tags': 'initTagsPage',
        '/cashier': 'initCashierPage',
        '/contracts': 'initContractsPage',
        '/data': 'initDataPage',
        '/team': 'initTeamPage',
        '/finance': 'initFinancePage',
        '/accounts': 'initAccountsPage',
        '/funds/dashboard': 'initFundsDashboardPage',
        '/operation-logs': 'initOperationLogsPage',
        '/users': 'initUsersPage',
    };

    // 页面销毁函数映射（离开页面时调用）
    const pageDestroyMap = {};

    function init() {
        // 拦截所有侧边栏导航点击
        document.addEventListener('click', (e) => {
            const link = e.target.closest('a[data-spa-link]');
            if (!link) return;

            e.preventDefault();
            const href = link.getAttribute('href');
            if (!href || href.startsWith('#')) return;

            navigateTo(href);
        });

        // 拦截客户列表中的客户详情链接
        document.addEventListener('click', (e) => {
            const link = e.target.closest('a[data-spa-detail]');
            if (!link) return;
            e.preventDefault();
            navigateTo(link.getAttribute('href'));
        });

        // 浏览器前进后退（首次进入的页面没有 state，回退到当前地址）
        window.addEventListener('popstate', (e) => {
            const url = (e.state && e.state.url) || (location.pathname + location.search);
            if (url && url !== currentPageKey) {
                loadPage(url, false);
            }
        });

        // 记录初始页面（保存当前 DOM 内容到缓存）
        currentPageKey = location.pathname;
        const mainContent = document.querySelector('.main-content');
        pageCache.set(currentPageKey, {
            title: document.title,
            content: mainContent ? mainContent.innerHTML : '',
            scripts: [], // 初始页面的脚本已经加载了
            initialized: true,
        });
    }

    function navigateTo(url) {
        if (isTransitioning) return;
        if (url === currentPageKey) return;

        history.pushState({ url }, '', url);
        loadPage(url, true);
    }

    async function loadPage(url, pushHistory) {
        if (isTransitioning) return;
        isTransitioning = true;

        const mainContent = document.querySelector('.main-content');
        if (!mainContent) {
            isTransitioning = false;
            return;
        }

        // 离开旧页面：调用销毁函数
        callPageDestroy(currentPageKey);

        // 淡出动画
        mainContent.style.opacity = '0';
        mainContent.style.transform = 'translateY(8px)';
        mainContent.style.transition = 'opacity 0.2s ease, transform 0.2s ease';

        await sleep(150);

        try {
            let pageData = pageCache.get(url);

            if (!pageData) {
                // 缓存未命中，fetch 新页面
                const res = await fetch(url);
                // 登录失效时后端会重定向到 /login，这里跟随整页跳转
                if (res.redirected) {
                    window.location.href = res.url;
                    return;
                }
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const html = await res.text();

                // 解析 HTML，提取 title、main 内容、script 标签
                pageData = parsePageHtml(html, url);
                pageCache.set(url, pageData);
            }

            // 替换页面内容
            if (pageData.content) {
                mainContent.innerHTML = pageData.content;
            }

            // 更新标题
            if (pageData.title) {
                document.title = pageData.title;
            }

            // 更新导航高亮
            updateNavActive(url);

            // 加载并执行页面脚本
            if (pageData.scripts && pageData.scripts.length > 0) {
                await loadPageScripts(pageData.scripts);
            }

            // 调用页面初始化函数
            callPageInit(url);

            currentPageKey = url;

            // 淡入动画
            mainContent.style.opacity = '1';
            mainContent.style.transform = 'translateY(0)';

        } catch (err) {
            console.error('SPA 页面加载失败:', err);
            // 失败时回退到全页面刷新
            window.location.href = url;
            return;
        }

        // 滚动到顶部
        mainContent.scrollTop = 0;

        await sleep(200);
        // 动画结束后必须清掉内联 transform：只要它还存在（哪怕是 translateY(0)），
        // main-content 就会成为内部 position:fixed 弹窗的定位祖先，
        // 弹窗会相对整个长页面居中，而不是相对视口居中（表现为要下滑才能看到弹窗）。
        mainContent.style.transform = '';
        mainContent.style.transition = '';
        isTransitioning = false;
    }

    function parsePageHtml(html, url) {
        const parser = new DOMParser();
        const doc = parser.parseFromString(html, 'text/html');

        const title = doc.querySelector('title')?.textContent || '';
        const mainContent = doc.querySelector('.main-content');
        const content = mainContent ? mainContent.innerHTML : '';

        // 提取 scripts block 里的脚本（在 body 末尾的 script 标签）
        const scripts = [];
        const scriptTags = doc.querySelectorAll('body script[src]');
        scriptTags.forEach(s => {
            const src = s.getAttribute('src');
            // 跳过 app.js（全局的）
            if (src && !src.includes('app.js') && !src.includes('spa-router')) {
                scripts.push(src);
            }
        });

        return { title, content, scripts, initialized: false };
    }

    async function loadPageScripts(scriptUrls) {
        const promises = scriptUrls.map(src => {
            if (loadedScripts.has(src)) {
                return Promise.resolve();
            }
            return new Promise((resolve, reject) => {
                const script = document.createElement('script');
                script.src = src;
                script.onload = () => {
                    loadedScripts.add(src);
                    resolve();
                };
                script.onerror = reject;
                document.body.appendChild(script);
            });
        });
        await Promise.all(promises);
    }

    function safeCall(fnName, url, label) {
        if (typeof window[fnName] !== 'function') return false;
        try {
            window[fnName](url);
        } catch (e) {
            console.error(`${label}初始化失败 ${fnName}:`, e);
        }
        return true;
    }

    function callPageInit(url) {
        // 详情页必须优先判断：否则 /customers/2 会被 /customers 的前缀匹配吞掉
        if (/^\/customers\/\d+/.test(url)) {
            safeCall('initCustomerDetailPage', url, '客户详情');
            return;
        }
        if (/^\/orders\/\d+/.test(url)) {
            safeCall('initOrderDetailPage', url, '订单详情');
            return;
        }
        if (/^\/contracts\/\d+/.test(url)) {
            safeCall('initContractDetailPage', url, '合同详情');
            return;
        }

        // 列表页模块
        for (const [prefix, fnName] of Object.entries(pageInitMap)) {
            if (url === prefix || url.startsWith(prefix + '/') || url.startsWith(prefix + '?')) {
                safeCall(fnName, url, '页面');
                return;
            }
        }
    }

    function callPageDestroy(url) {
        if (!url) return;
        for (const [prefix, fnName] of Object.entries(pageDestroyMap)) {
            if (url === prefix || url.startsWith(prefix + '/')) {
                if (typeof window[fnName] === 'function') {
                    try {
                        window[fnName]();
                    } catch (e) {
                        console.error(`页面销毁失败 ${fnName}:`, e);
                    }
                }
                return;
            }
        }
    }

    function updateNavActive(url) {
        const navItems = document.querySelectorAll('.sidebar-nav .nav-item');
        navItems.forEach(item => {
            const href = item.getAttribute('href');
            if (!href) return;
            // 精确匹配或前缀匹配
            const isActive = (href === url) ||
                (url.startsWith(href + '/') && href !== '/') ||
                (url.startsWith(href + '?') && href !== '/');
            item.classList.toggle('active', isActive);
        });
    }

    // 清除缓存（重置数据后调用）
    function clearCache() {
        pageCache.clear();
    }

    function sleep(ms) {
        return new Promise(resolve => setTimeout(resolve, ms));
    }

    return {
        init,
        navigateTo,
        clearCache,
    };
})();

// 暴露到 window：app.js 的 spaNavigate 依赖 window.SpaRouter
window.SpaRouter = SpaRouter;

// 页面加载完成后初始化 SPA 路由
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => SpaRouter.init());
} else {
    SpaRouter.init();
}

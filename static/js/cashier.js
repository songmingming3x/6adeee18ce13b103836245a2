// ========== 收银台 POS ==========

window._posAllProducts = [];
window._posAllCategories = [];
window._posCart = [];
window._posCurrentCategory = '';
window._posPayMethod = 'cash';
window._posMember = null;
window._posTotals = { subtotal: 0, discountAmt: 0, memberDiscount: 0, total: 0, memberPay: 0, cashDue: 0 };

function initCashierPage() {
    loadPosProducts();
    renderPosCustomerSelect();      // 客户由放大镜选择，这里只放「散客」占位
    renderPosCart();      // 先渲染空购物车提示，模板里不再写死
    renderCashQuick();
    bindPosKeys();
    EntityPicker.attach(document.getElementById('pos-customer-select'), 'customer');
    const search = document.getElementById('pos-search');
    if (search) setTimeout(() => search.focus(), 150);
}

/* 键盘优先：收银台是高频操作，尽量不摸鼠标 */
function bindPosKeys() {
    // SPA 每次进入收银台都会调用 init，监听器只绑一次，避免重复触发收款
    if (window._posKeysBound) return;
    window._posKeysBound = true;

    document.addEventListener('keydown', (e) => {
        const search = document.getElementById('pos-search');
        // 已离开收银台页面时不再响应快捷键
        if (!search) return;
        const successOpen = !document.getElementById('pos-success-modal')?.classList.contains('hidden');

        if (successOpen) {
            if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); closePosSuccess(); }
            return;
        }

        if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
            e.preventDefault();
            posCheckout();
            return;
        }

        if (e.key === 'Escape') {
            if (document.activeElement === search && search.value) {
                search.value = '';
                filterPosProducts();
            }
            return;
        }

        if (e.key === 'Enter' && document.activeElement === search) {
            // 回车 = 直接加第一个匹配商品
            e.preventDefault();
            const first = window._posVisible && window._posVisible[0];
            if (first) {
                addPosToCart(first.id);
                search.value = '';
                filterPosProducts();
                search.focus();
            }
            return;
        }

        // 不在输入框里时，按 / 聚焦搜索
        const tag = (document.activeElement.tagName || '').toLowerCase();
        if (e.key === '/' && tag !== 'input' && tag !== 'select' && tag !== 'textarea') {
            e.preventDefault();
            search && search.focus();
        }
    });
}

/* 现金快捷金额：整钱 / 50 / 100 / 200 */
function renderCashQuick() {
    const box = document.getElementById('pos-cash-quick');
    if (!box) return;
    const total = (window._posTotals && window._posTotals.cashDue) || 0;
    const exact = Math.round(total * 100) / 100;
    const roundUp = (step) => Math.ceil(exact / step) * step;
    const chips = [
        { label: '整钱', value: exact },
        { label: '¥50', value: 50 },
        { label: '¥100', value: 100 },
        { label: '¥200', value: 200 },
    ];
    box.innerHTML = chips.map(c =>
        `<button class="chip" onclick="setCashQuick(${c.value})">${c.label}</button>`
    ).join('');
}

function setCashQuick(value) {
    const input = document.getElementById('pos-cash-received');
    if (!input) return;
    input.value = Number(value).toFixed(2);
    calculateChange();
}

function clearPosCart() {
    if (!window._posCart.length) return;
    window._posCart = [];
    renderPosCart();
    const search = document.getElementById('pos-search');
    search && search.focus();
}

// 加载产品：服务端分页 + 关键词搜索，不再只取前 500 个
let _posSearchTimer = null;

async function loadPosProducts(reset = true) {
    const search = document.getElementById('pos-search')?.value.trim() || '';
    const category = window._posCurrentCategory || '';
    const page = reset ? 1 : (window._posProductsPage || 1) + 1;

    try {
        const params = new URLSearchParams({
            page: String(page),
            page_size: '100',
            status: 'active',
            sort: 'name',
            order: 'asc',
        });
        if (search) params.set('search', search);
        if (category) params.set('category', category);

        const res = await api('/api/products?' + params.toString());
        const items = Array.isArray(res) ? res : (res.items || []);
        window._posProductsPage = Array.isArray(res) ? 1 : (res.page || page);
        window._posProductsPages = Array.isArray(res) ? 1 : (res.pages || 1);
        window._posProductsTotal = Array.isArray(res) ? items.length : (res.total || 0);
        window._posAllProducts = reset ? items : (window._posAllProducts || []).concat(items);

        if (reset) {
            if (!window._posAllCategories || !window._posAllCategories.length) {
                const cats = await api('/api/products/categories').catch(() => []);
                window._posAllCategories = Array.isArray(cats) ? cats : [];
            }
            renderPosCategories();
        }
    } catch (e) {
        window._posAllProducts = reset ? [] : (window._posAllProducts || []);
        showToast('商品加载失败', 'error');
        return;
    }
    renderPosProducts();
}

async function loadMorePosProducts() {
    if ((window._posProductsPage || 1) >= (window._posProductsPages || 1)) return;
    await loadPosProducts(false);
}

async function onPosCustomerChange() {
    const customerId = document.getElementById('pos-customer-select')?.value || '';
    if (!customerId) {
        window._posMember = null;
        renderPosMemberPanel();
        calculatePosTotal();
        return;
    }
    try {
        const res = await api(`/api/customers/${customerId}/member`);
        window._posMember = (res && res.member) ? res.member : null;
    } catch (e) {
        window._posMember = null;
    }
    renderPosMemberPanel();
    calculatePosTotal();
}

// 会员信息面板：一张卡看全余额、积分、折扣、状态
function renderPosMemberPanel() {
    const panel = document.getElementById('pos-member-panel');
    const wrap = document.getElementById('pos-use-balance-wrap');
    if (!panel) return;
    const m = window._posMember;
    const select = document.getElementById('pos-customer-select');
    const customerId = select?.value || '';

    if (!m) {
        if (!customerId) {
            panel.classList.add('hidden');
            panel.innerHTML = '';
            if (wrap) wrap.classList.add('hidden');
            return;
        }
        // 客户存在但未开卡：明确展示「无余额」，避免误以为漏显示
        const customerName = select.selectedIndex >= 0 ? select.options[select.selectedIndex].textContent.trim() : '当前客户';
        panel.classList.remove('hidden');
        panel.innerHTML = `
            <div class="pos-member-card pos-member-card-empty">
                <div class="pos-member-empty-title">${escapeHtml(customerName)}</div>
                <div class="pos-member-empty-sub">未开通会员卡 · 无卡内余额与会员折扣</div>
            </div>
        `;
        if (wrap) wrap.classList.add('hidden');
        return;
    }

    const lv = m.level_info || { name: '会员', icon: '💳', color: '#0071A8', discount: 1 };
    const status = m.status_info || { label: '正常', color: '#1B7F3B' };
    const customer = m.customer || {};
    const frozen = m.status === 'frozen';
    const rate = Number(m.discount_rate || 1);
    const offText = rate < 1 ? `${(rate * 10).toFixed(1)} 折` : '无折扣';

    panel.classList.remove('hidden');
    panel.innerHTML = `
        <div class="pos-member-card" style="--member-color: ${lv.color};">
            <div class="pos-member-card-head">
                <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                    ${lv.icon} ${lv.name}
                </span>
                <span class="pos-member-status" style="color: ${status.color || '#1B7F3B'};">
                    ● ${status.label || '正常'}
                </span>
            </div>
            ${customer.name ? `<div class="pos-member-customer">${escapeHtml(customer.name)}${customer.phone ? ' · ' + escapeHtml(customer.phone) : ''}</div>` : ''}
            <div class="pos-member-balance-row">
                <div>
                    <div class="pos-member-balance-label">卡内余额</div>
                    <div class="pos-member-balance" id="pos-member-balance">${posMoneyHTML(m.balance, { size: 'md' })}</div>
                </div>
                <div class="pos-member-side">
                    <div><span>积分</span><strong>${m.points || 0}</strong></div>
                    <div><span>折扣</span><strong>${offText}</strong></div>
                </div>
            </div>
            <div class="pos-member-card-foot">
                <span class="pos-member-no">${escapeHtml(m.member_no)}</span>
                <span>${frozen ? '❄️ 已冻结，不可抵扣' : '余额可直接抵扣本单'}</span>
            </div>
        </div>
    `;

    if (wrap) {
        wrap.classList.toggle('hidden', frozen);
        const cb = document.getElementById('pos-use-balance');
        if (cb) cb.checked = !frozen;
    }
}

function renderPosCustomerSelect() {
    const sel = document.getElementById('pos-customer-select');
    if (!sel) return;
    // 只保留“散客”，具体客户由放大镜选择后动态写入
    sel.innerHTML = '<option value="">散客</option>';
}

// 渲染分类标签
function renderPosCategories() {
    const container = document.getElementById('pos-categories');
    if (!container) return;
    const cur = window._posCurrentCategory;
    container.innerHTML = `
        <button class="pos-cat-btn ${!cur ? 'active' : ''}" onclick="filterPosCategory('')">全部</button>
        ${window._posAllCategories.map(c => `
            <button class="pos-cat-btn ${cur === c ? 'active' : ''}" data-cat="${encodeURIComponent(c)}" onclick="filterPosCategory(decodeURIComponent(this.dataset.cat))">${escapeHtml(c)}</button>
        `).join('')}
    `;
}

function filterPosCategory(cat) {
    window._posCurrentCategory = cat;
    renderPosCategories();
    loadPosProducts(true);
}

// 搜索过滤：走服务端，输入停止 300ms 后查询
function filterPosProducts() {
    clearTimeout(_posSearchTimer);
    _posSearchTimer = setTimeout(() => loadPosProducts(true), 300);
}

// 渲染商品网格
function renderPosProducts() {
    const grid = document.getElementById('pos-product-grid');
    if (!grid) return;

    // 搜索与分类已由服务端完成，这里只做状态兜底，避免二次过滤误杀模糊匹配结果
    let list = (window._posAllProducts || []).filter(p => p.status === 'active');

    if (list.length === 0) {
        // 清空可见列表，避免回车把上一次搜索的第一个商品加进购物车
        window._posVisible = [];
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">🔍</div>
                <div class="empty-state-text">没有找到商品</div>
            </div>
        `;
        return;
    }

    window._posVisible = list;
    const hasMore = (window._posProductsPage || 1) < (window._posProductsPages || 1);
    const moreBtn = hasMore
        ? `<button type="button" class="btn" style="grid-column: 1 / -1; margin: 4px 0 12px;"
                   onclick="loadMorePosProducts()">加载更多（已显示 ${list.length} / 共 ${window._posProductsTotal || list.length} 个）</button>`
        : '';
    grid.innerHTML = list.map(p => `
        <div class="pos-product-card" onclick="addPosToCart(${p.id})">
            <div class="pos-product-name">${escapeHtml(p.name)}</div>
            <div class="pos-product-sku">${escapeHtml(p.sku || '')}</div>
            <div class="pos-product-price">${posMoneyHTML(p.selling_price || 0, { size: 'md' })}</div>
            <div class="pos-product-stock ${(p.stock || 0) < 10 ? 'low' : ''}">库存: ${p.stock || 0}</div>
        </div>
    `).join('') + moreBtn;
}

// 添加到购物车
function addPosToCart(productId) {
    const product = window._posAllProducts.find(p => p.id === productId);
    if (!product) return;
    if ((product.stock || 0) <= 0) {
        showToast('库存不足', 'error');
        return;
    }

    const existing = window._posCart.find(item => item.product_id === productId);
    if (existing) {
        if (existing.quantity >= product.stock) {
            showToast('库存不足', 'error');
            return;
        }
        existing.quantity++;
    } else {
        window._posCart.push({
            product_id: product.id,
            name: product.name,
            sku: product.sku,
            price: product.selling_price || 0,
            quantity: 1,
            stock: product.stock || 0,
        });
    }
    renderPosCart();
}

// 修改数量
function changePosQty(productId, delta) {
    const item = window._posCart.find(i => i.product_id === productId);
    if (!item) return;

    const newQty = item.quantity + delta;
    if (newQty <= 0) {
        removePosFromCart(productId);
        return;
    }
    if (newQty > item.stock) {
        showToast('库存不足', 'error');
        return;
    }
    item.quantity = newQty;
    renderPosCart();
}

// 移除商品
function removePosFromCart(productId) {
    window._posCart = window._posCart.filter(i => i.product_id !== productId);
    renderPosCart();
}

// 渲染购物车
function renderPosCart() {
    const listEl = document.getElementById('pos-cart-list');
    const countEl = document.getElementById('pos-item-count');
    const checkoutBtn = document.getElementById('pos-checkout-btn');
    if (!listEl) return;

    const totalQty = window._posCart.reduce((sum, i) => sum + i.quantity, 0);
    if (countEl) countEl.textContent = `${totalQty} 件`;

    if (window._posCart.length === 0) {
        listEl.innerHTML = `
            <div class="empty-state" style="padding: 40px 20px;">
                <div class="empty-state-icon">🛒</div>
                <div class="empty-state-text">购物车为空<br>点击左侧商品添加</div>
            </div>
        `;
    } else {
        listEl.innerHTML = window._posCart.map(item => `
            <div class="pos-cart-item">
                <div class="pos-cart-item-info">
                    <div class="pos-cart-item-name">${escapeHtml(item.name)}</div>
                    <div class="pos-cart-item-price">
                        <span class="pos-cart-unit">${posMoneyHTML(item.price, { size: 'sm' })} × ${item.quantity}</span>
                        <span class="pos-cart-eq">=</span>
                        ${posMoneyHTML(item.price * item.quantity, { size: 'md' })}
                    </div>
                </div>
                <div class="pos-cart-qty">
                    <button class="pos-qty-btn" onclick="changePosQty(${item.product_id}, -1)">−</button>
                    <span class="pos-qty-num">${item.quantity}</span>
                    <button class="pos-qty-btn" onclick="changePosQty(${item.product_id}, 1)">+</button>
                </div>
                <button class="pos-cart-item-del" onclick="removePosFromCart(${item.product_id})" title="移除">✕</button>
            </div>
        `).join('');
    }

    calculatePosTotal();
    if (checkoutBtn) checkoutBtn.disabled = window._posCart.length === 0;
}

// 计算总金额（整单折扣 + 会员等级折扣 + 会员余额抵扣）
function calculatePosTotal() {
    const subtotal = window._posCart.reduce((sum, i) => sum + i.price * i.quantity, 0);
    const rawDiscountPct = parseFloat(document.getElementById('pos-discount')?.value || 0) || 0;
    const discountPct = Math.min(100, Math.max(0, rawDiscountPct));
    const discountAmt = Math.round(subtotal * discountPct / 100 * 100) / 100;
    const afterManual = Math.round((subtotal - discountAmt) * 100) / 100;

    const member = window._posMember;
    const memberActive = member && member.status === 'active';
    const rate = memberActive ? (member.discount_rate || 1) : 1;
    const memberDiscount = Math.round(afterManual * (1 - rate) * 100) / 100;
    const total = Math.round((afterManual - memberDiscount) * 100) / 100;

    const useBalance = !!(document.getElementById('pos-use-balance')?.checked && memberActive);
    const balance = memberActive ? Number(member.balance || 0) : 0;
    const memberPay = useBalance ? Math.round(Math.min(balance, total) * 100) / 100 : 0;
    const cashDue = Math.round((total - memberPay) * 100) / 100;

    // 展示：金额按「符号 / 整数 / 小数」分段，主金额为 L1
    setPosAmount(document.getElementById('pos-subtotal'), subtotal, { size: 'md' });
    setPosAmount(document.getElementById('pos-total'), total, { size: 'lg' });

    const discRow = document.getElementById('pos-member-discount-row');
    const payRow = document.getElementById('pos-member-pay-row');
    if (discRow) {
        discRow.style.display = memberActive ? 'flex' : 'none';
        const tag = document.getElementById('pos-member-level-tag');
        if (tag && member) tag.textContent = `${member.level_info?.icon || ''}${member.level_info?.name || ''}`;
        setPosAmount(document.getElementById('pos-member-discount'), -memberDiscount, { size: 'md' });
    }
    if (payRow) {
        payRow.style.display = memberPay > 0 ? 'flex' : 'none';
        setPosAmount(document.getElementById('pos-member-pay'), memberPay, { size: 'md' });
    }
    const cashLabel = document.getElementById('pos-cash-label');
    if (cashLabel) cashLabel.textContent = memberPay > 0 ? '还需收现金' : '实收金额';

    window._posTotals = { subtotal, discountAmt, memberDiscount, total, memberPay, cashDue };

    const payLabel = document.getElementById('pos-checkout-label');
    if (payLabel) payLabel.innerHTML = '收款 ' + posMoneyHTML(cashDue, { size: 'md' });

    renderCashQuick();
    calculatePosChange();
}

// 支付方式选择
function selectPosPayMethod(method) {
    window._posPayMethod = method;
    document.querySelectorAll('.pos-segmented .seg').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.method === method);
    });

    const cashEl = document.getElementById('pos-cash-change');
    if (cashEl) {
        cashEl.style.display = method === 'cash' ? 'block' : 'none';
    }
    // 切回现金时按当前输入重算找零，避免沿用切换前的旧值
    calculatePosChange();
}

// 计算找零
function calculatePosChange() {
    if (window._posPayMethod !== 'cash') return;
    const total = (window._posTotals && window._posTotals.cashDue) || 0;
    const received = parseFloat(document.getElementById('pos-cash-received')?.value || 0) || 0;
    const change = Math.round((received - total) * 100) / 100;

    const changeEl = document.getElementById('pos-change');
    if (changeEl) {
        // 收少了直接告诉他"还差多少"，别显示 0 让人以为够了
        if (change < 0) {
            changeEl.innerHTML = '还差 ' + posMoneyHTML(Math.abs(change), { size: 'md' });
            changeEl.style.color = 'var(--red-ink)';
        } else {
            setPosAmount(changeEl, change, { size: 'md' });
            changeEl.style.color = 'var(--pos-text-primary)';
        }
    }
}

// 结算
async function posCheckout() {
    if (window._posCart.length === 0) return;

    const totals = window._posTotals || {};
    const total = totals.total || 0;
    const cashDue = totals.cashDue !== undefined ? totals.cashDue : total;

    if (window._posPayMethod === 'cash') {
        const received = parseFloat(document.getElementById('pos-cash-received')?.value || 0) || 0;
        if (received < cashDue) {
            showToast(`实收金额不足，还需收取 ¥${formatPosNumber(cashDue - received)}`, 'error');
            return;
        }
    }

    const btn = document.getElementById('pos-checkout-btn');
    if (!btn) return;
    btn.disabled = true;
    btn.textContent = '处理中...';

    const discountPct = Math.min(100, Math.max(0,
        parseFloat(document.getElementById('pos-discount')?.value || 0) || 0));
    const customerId = document.getElementById('pos-customer-select')?.value || null;
    const cashReceived = window._posPayMethod === 'cash'
        ? parseFloat(document.getElementById('pos-cash-received')?.value || 0)
        : cashDue;
    const useMemberBalance = !!(document.getElementById('pos-use-balance')?.checked && window._posMember);

    try {
        const result = await api('/api/cashier/checkout', {
            method: 'POST',
            body: {
                items: window._posCart.map(i => ({
                    product_id: i.product_id,
                    quantity: i.quantity,
                    unit_price: i.price,
                })),
                customer_id: customerId ? parseInt(customerId) : null,
                discount_percent: discountPct,
                pay_method: window._posPayMethod,
                cash_received: cashReceived,
                use_member_balance: useMemberBalance,
            }
        });

        // 显示成功弹窗
        document.getElementById('pos-success-order-no').textContent = result.order_no;
        setPosAmount(document.getElementById('pos-success-amount'), result.total_amount, { size: 'lg' });

        // 注意：这里不要再声明 cashReceived，外层已有同名变量，
        // 重复声明会形成暂时性死区（TDZ），导致请求体里引用它时抛 ReferenceError。
        const changeRow = document.getElementById('pos-success-change-row');
        if (changeRow) {
            const change = Math.max(0, Math.round((cashReceived - cashDue) * 100) / 100);
            setPosAmount(document.getElementById('pos-success-change'), change, { size: 'sm' });
            changeRow.style.display = (window._posPayMethod === 'cash' && change > 0) ? 'block' : 'none';
        }
        const memberRow = document.getElementById('pos-success-member-row');
        if (memberRow) {
            if (result.member_paid > 0) {
                setPosAmount(document.getElementById('pos-success-member'), result.member_paid, { size: 'sm' });
                setPosAmount(document.getElementById('pos-success-balance'), result.member_balance_after, { size: 'sm' });
                memberRow.classList.remove('hidden');
            } else {
                memberRow.classList.add('hidden');
            }
        }
        document.getElementById('pos-success-modal').classList.remove('hidden');

    } catch(err) {
        // 错误已在 api 函数中弹 toast
    } finally {
        btn.disabled = false;
        const label = document.getElementById('pos-checkout-label');
        const due = (window._posTotals && window._posTotals.cashDue) || 0;
        if (label) label.innerHTML = '收款 ' + posMoneyHTML(due, { size: 'md' });
    }
}

// 关闭成功弹窗并清空购物车
function closePosSuccess() {
    document.getElementById('pos-success-modal').classList.add('hidden');
    // 清空购物车
    window._posCart = [];
    const discountEl = document.getElementById('pos-discount');
    if (discountEl) discountEl.value = 0;
    const cashEl = document.getElementById('pos-cash-received');
    if (cashEl) cashEl.value = 0;
    const custSel = document.getElementById('pos-customer-select');
    if (custSel) custSel.value = '';
    window._posMember = null;
    renderPosMemberPanel();
    // 会员余额可能已变化，刷新客户会员数据
    renderPosCart();
    // 刷新产品库存
    loadPosProducts();
    // 连单场景：立刻回到搜索框
    const search = document.getElementById('pos-search');
    if (search) setTimeout(() => search.focus(), 60);
}

// 工具函数
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function formatPosNumber(num) {
    if (num === null || num === undefined) return '0.00';
    return parseFloat(num).toFixed(2);
}

// ========== 金额排版：符号 0.5x / 整数主角 / 小数 0.6x ==========
function posSplitMoney(value) {
    const num = Number(value || 0);
    const negative = num < 0;
    const fixed = Math.abs(num).toFixed(2);
    const [intPart, decPart] = fixed.split('.');
    return {
        negative,
        int: intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ','),
        dec: decPart,
    };
}

function posMoneyHTML(value, options = {}) {
    const { negative, int, dec } = posSplitMoney(value);
    const size = options.size === 'lg' ? 'pos-money-lg'
        : options.size === 'sm' ? 'pos-money-sm' : 'pos-money-md';
    const sign = negative ? '-' : (options.plus && Number(value) > 0 ? '+' : '');
    return `<span class="pos-money ${size}${options.className ? ' ' + options.className : ''}">`
        + `<span class="pos-money-symbol">${sign}¥</span>`
        + `<span class="pos-money-int">${int}</span>`
        + `<span class="pos-money-dec">.${dec}</span>`
        + `</span>`;
}

function setPosAmount(el, value, options = {}) {
    if (!el) return;
    const size = options.size || 'md';
    const key = `${Number(value || 0).toFixed(2)}|${size}`;
    // 内容没有变化就不重放动画，避免每次重算都闪一下
    if (el.dataset.moneyKey === key) return;
    el.dataset.moneyKey = key;
    el.innerHTML = posMoneyHTML(value, options);
    if (options.animate !== false) {
        el.classList.remove('is-updating');
        void el.offsetWidth; // 强制重排，重启动画
        el.classList.add('is-updating');
    }
}

// 旧函数名兼容（HTML模板里用的旧名字）
window.addPosToCart = addPosToCart;      // 模板/卡片用的是内部名，必须一起挂出去
window.changePosQty = changePosQty;
window.removePosFromCart = removePosFromCart;
window.filterPosCategory = filterPosCategory;
window.clearPosCart = clearPosCart;
window.setCashQuick = setCashQuick;
window.addToCart = addPosToCart;
window.changeQty = changePosQty;
window.removeFromCart = removePosFromCart;
window.filterProducts = filterPosProducts;
window.filterByCategory = filterPosCategory;
window.selectPayMethod = selectPosPayMethod;
window.calculateTotal = calculatePosTotal;
window.calculateChange = calculatePosChange;
window.checkout = posCheckout;
window.closePosSuccess = closePosSuccess;
window.initCashierPage = initCashierPage;
window.onPosCustomerChange = onPosCustomerChange;

document.addEventListener('DOMContentLoaded', initCashierPage);
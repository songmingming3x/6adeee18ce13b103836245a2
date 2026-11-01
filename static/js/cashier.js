// ========== 收银台 POS ==========

window._posAllProducts = [];
window._posAllCategories = [];
window._posAllCustomers = [];
window._posCart = [];
window._posCurrentCategory = '';
window._posPayMethod = 'cash';
window._posMember = null;
window._posTotals = { subtotal: 0, discountAmt: 0, memberDiscount: 0, pointsUsed: 0, pointsDiscount: 0, total: 0, memberPay: 0, cashDue: 0 };
window._posMemberMeta = null;

function initCashierPage() {
    loadPosProducts();
    loadPosCustomers();
    loadPosMemberMeta();
}

async function loadPosMemberMeta() {
    try {
        window._posMemberMeta = await api('/api/member-levels');
    } catch (e) {
        window._posMemberMeta = null;
    }
}

// 加载产品
async function loadPosProducts() {
    try {
        const res = await api('/api/products?per_page=500');
        window._posAllProducts = Array.isArray(res) ? res : (res.products || []);
    } catch(e) {
        window._posAllProducts = [];
        showToast('商品加载失败', 'error');
        return;
    }
    // 提取分类
    const cats = [...new Set(window._posAllProducts.map(p => p.category).filter(Boolean))];
    window._posAllCategories = cats;
    renderPosCategories();
    renderPosProducts();
}

// 加载客户列表
async function loadPosCustomers() {
    try {
        const res = await api('/api/customers?per_page=200');
        window._posAllCustomers = Array.isArray(res) ? res : (res.customers || []);
        renderPosCustomerSelect();
    } catch(e) {
        console.error('加载客户失败', e);
    }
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

// 会员信息面板
function renderPosMemberPanel() {
    const panel = document.getElementById('pos-member-panel');
    const wrap = document.getElementById('pos-use-balance-wrap');
    if (!panel) return;
    const m = window._posMember;

    if (!m) {
        panel.classList.add('hidden');
        panel.innerHTML = '';
        if (wrap) wrap.classList.add('hidden');
        return;
    }

    const lv = m.level_info || { name: '会员', icon: '💳', color: '#00f0ff', discount: 1 };
    const frozen = m.status === 'frozen';
    const rate = Number(m.discount_rate || 1);
    const offText = rate < 1 ? `${(rate * 10).toFixed(1)} 折` : '无折扣';

    panel.classList.remove('hidden');
    panel.innerHTML = `
        <div class="pos-member-head">
            <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                ${lv.icon} ${lv.name}
            </span>
            <span class="pos-member-no">${escapeHtml(m.member_no)}</span>
        </div>
        <div class="pos-member-body">
            <div>预付 <strong style="color: var(--neon-green);">¥${formatPosNumber(m.balance)}</strong></div>
            <div>积分 <strong style="color: var(--neon-yellow);">${(m.points || 0).toLocaleString()}</strong></div>
            <div>折扣 <strong style="color: ${lv.color};">${offText}</strong></div>
        </div>
        ${frozen ? '<div class="pos-member-frozen">❄️ 该会员卡已冻结，无法享受折扣与余额支付</div>' : ''}
    `;

    if (wrap) {
        wrap.classList.toggle('hidden', frozen);
        const cb = document.getElementById('pos-use-balance');
        if (cb) cb.checked = !frozen;
    }

    const pointsWrap = document.getElementById('pos-use-points-wrap');
    const pointsLabel = document.getElementById('pos-use-points-label');
    const toCash = (window._posMemberMeta && window._posMemberMeta.points_to_cash) || 100;
    if (pointsWrap) {
        const hasPoints = !frozen && (m.points || 0) > 0;
        pointsWrap.classList.toggle('hidden', !hasPoints);
        const cb = document.getElementById('pos-use-points');
        if (cb) cb.checked = hasPoints;
        if (pointsLabel && hasPoints) {
            pointsLabel.textContent = `使用积分抵现（${(m.points || 0).toLocaleString()} 积分 ≈ ¥${formatPosNumber((m.points || 0) / toCash)}）`;
        }
    }
}

function renderPosCustomerSelect() {
    const sel = document.getElementById('pos-customer-select');
    if (!sel) return;
    sel.innerHTML = '<option value="">散客</option>' +
        window._posAllCustomers.map(c => `<option value="${c.id}">${escapeHtml(c.name)} ${c.phone ? '- ' + c.phone : ''}</option>`).join('');
}

// 渲染分类标签
function renderPosCategories() {
    const container = document.getElementById('pos-categories');
    if (!container) return;
    const cur = window._posCurrentCategory;
    container.innerHTML = `
        <button class="pos-cat-btn ${!cur ? 'active' : ''}" onclick="filterPosCategory('')">全部</button>
        ${window._posAllCategories.map(c => `
            <button class="pos-cat-btn ${cur === c ? 'active' : ''}" onclick="filterPosCategory('${escapeHtml(c)}')">${escapeHtml(c)}</button>
        `).join('')}
    `;
}

function filterPosCategory(cat) {
    window._posCurrentCategory = cat;
    renderPosCategories();
    renderPosProducts();
}

// 搜索过滤
function filterPosProducts() {
    renderPosProducts();
}

// 渲染商品网格
function renderPosProducts() {
    const grid = document.getElementById('pos-product-grid');
    if (!grid) return;

    const search = document.getElementById('pos-search')?.value.trim().toLowerCase() || '';

    let list = window._posAllProducts.filter(p => {
        if (p.status !== 'active') return false;
        if (window._posCurrentCategory && p.category !== window._posCurrentCategory) return false;
        if (search) {
            const haystack = `${p.name} ${p.sku} ${p.barcode} ${p.brand}`.toLowerCase();
            if (!haystack.includes(search)) return false;
        }
        return true;
    });

    if (list.length === 0) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">🔍</div>
                <div class="empty-state-text">没有找到商品</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = list.map(p => `
        <div class="pos-product-card" onclick="addPosToCart(${p.id})">
            <div class="pos-product-name">${escapeHtml(p.name)}</div>
            <div class="pos-product-sku">${escapeHtml(p.sku || '')}</div>
            <div class="pos-product-price">¥${formatPosNumber(p.selling_price || 0)}</div>
            <div class="pos-product-stock ${(p.stock || 0) < 10 ? 'low' : ''}">库存: ${p.stock || 0}</div>
        </div>
    `).join('');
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
                    <div class="pos-cart-item-price">¥${formatPosNumber(item.price)} × ${item.quantity} = ¥${formatPosNumber(item.price * item.quantity)}</div>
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
    const discountPct = parseFloat(document.getElementById('pos-discount')?.value || 0) || 0;
    const discountAmt = Math.round(subtotal * discountPct / 100 * 100) / 100;
    const afterManual = Math.round((subtotal - discountAmt) * 100) / 100;

    const member = window._posMember;
    const memberActive = member && member.status === 'active';
    const rate = memberActive ? (member.discount_rate || 1) : 1;
    const memberDiscount = Math.round(afterManual * (1 - rate) * 100) / 100;
    const total = Math.round((afterManual - memberDiscount) * 100) / 100;

    // 积分抵现：100 积分 = 1 元，单笔最多抵 30%（由后端同规则复核）
    const meta = window._posMemberMeta || {};
    const toCash = meta.points_to_cash || 100;
    const maxRatio = meta.max_points_ratio || 0.3;
    const usePoints = !!(document.getElementById('pos-use-points')?.checked && memberActive && (member.points || 0) > 0);
    const maxPointsByRatio = Math.floor(total * maxRatio * toCash);
    const pointsUsed = usePoints ? Math.min(Number(member.points || 0), maxPointsByRatio) : 0;
    const pointsDiscount = Math.round(pointsUsed / toCash * 100) / 100;
    const afterPoints = Math.max(0, Math.round((total - pointsDiscount) * 100) / 100);

    const useBalance = !!(document.getElementById('pos-use-balance')?.checked && memberActive);
    const balance = memberActive ? Number(member.balance || 0) : 0;
    const memberPay = useBalance ? Math.round(Math.min(balance, afterPoints) * 100) / 100 : 0;
    const cashDue = Math.round((afterPoints - memberPay) * 100) / 100;

    // 展示
    document.getElementById('pos-subtotal').textContent = `¥${formatPosNumber(subtotal)}`;
    document.getElementById('pos-total').textContent = `¥${formatPosNumber(afterPoints)}`;

    const discRow = document.getElementById('pos-member-discount-row');
    const payRow = document.getElementById('pos-member-pay-row');
    if (discRow) {
        discRow.style.display = memberActive ? 'flex' : 'none';
        const tag = document.getElementById('pos-member-level-tag');
        if (tag && member) tag.textContent = `${member.level_info?.icon || ''}${member.level_info?.name || ''}`;
        document.getElementById('pos-member-discount').textContent = `-¥${formatPosNumber(memberDiscount)}`;
    }
    if (payRow) {
        payRow.style.display = memberPay > 0 ? 'flex' : 'none';
        document.getElementById('pos-member-pay').textContent = `¥${formatPosNumber(memberPay)}`;
    }
    const pointsRow = document.getElementById('pos-points-row');
    if (pointsRow) {
        pointsRow.style.display = pointsUsed > 0 ? 'flex' : 'none';
        const hint = document.getElementById('pos-points-hint');
        if (hint) hint.textContent = pointsUsed > 0 ? `（${pointsUsed.toLocaleString()} 积分）` : '';
        const val = document.getElementById('pos-points-discount');
        if (val) val.textContent = `-¥${formatPosNumber(pointsDiscount)}`;
    }

    const cashLabel = document.getElementById('pos-cash-label');
    if (cashLabel) cashLabel.textContent = (memberPay > 0 || pointsUsed > 0) ? '还需收现金' : '实收金额';

    window._posTotals = { subtotal, discountAmt, memberDiscount, pointsUsed, pointsDiscount, total: afterPoints, memberPay, cashDue };
    calculatePosChange();
}

// 支付方式选择
function selectPosPayMethod(method) {
    window._posPayMethod = method;
    document.querySelectorAll('.pay-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.method === method);
    });

    const cashEl = document.getElementById('pos-cash-change');
    if (cashEl) {
        cashEl.style.display = method === 'cash' ? 'block' : 'none';
    }
}

// 计算找零
function calculatePosChange() {
    if (window._posPayMethod !== 'cash') return;
    const total = (window._posTotals && window._posTotals.cashDue) || 0;
    const received = parseFloat(document.getElementById('pos-cash-received')?.value || 0) || 0;
    const change = Math.round((received - total) * 100) / 100;

    const changeEl = document.getElementById('pos-change');
    if (changeEl) {
        changeEl.textContent = `¥${formatPosNumber(Math.max(0, change))}`;
        changeEl.style.color = change < 0 ? '#ef4444' : 'var(--neon-green)';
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
    btn.disabled = true;
    btn.textContent = '处理中...';

    const discountPct = parseFloat(document.getElementById('pos-discount')?.value || 0) || 0;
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
                use_points: !!(document.getElementById('pos-use-points')?.checked && window._posMember && window._posMember.points > 0),
            }
        });

        // 显示成功弹窗
        document.getElementById('pos-success-order-no').textContent = result.order_no;
        document.getElementById('pos-success-amount').textContent = `¥${formatPosNumber(result.total_amount)}`;
        const memberRow = document.getElementById('pos-success-member-row');
        if (memberRow) {
            if (result.member_paid > 0) {
                document.getElementById('pos-success-member').textContent = `¥${formatPosNumber(result.member_paid)}`;
                document.getElementById('pos-success-balance').textContent = `¥${formatPosNumber(result.member_balance_after)}`;
                memberRow.classList.remove('hidden');
            } else {
                memberRow.classList.add('hidden');
            }
        }
        const pointsRow = document.getElementById('pos-success-points-row');
        if (pointsRow) {
            if (result.member_points_after !== null && result.member_points_after !== undefined) {
                document.getElementById('pos-success-points-earned').textContent = (result.points_earned || 0).toLocaleString();
                document.getElementById('pos-success-points').textContent = (result.member_points_after || 0).toLocaleString();
                pointsRow.classList.remove('hidden');
            } else {
                pointsRow.classList.add('hidden');
            }
        }
        document.getElementById('pos-success-modal').classList.remove('hidden');

    } catch(err) {
        // 错误已在 api 函数中弹 toast
    } finally {
        btn.disabled = false;
        btn.textContent = '💰 确认收款';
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

// 旧函数名兼容（HTML模板里用的旧名字）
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
// ========== 收银台 POS ==========

window._posAllProducts = [];
window._posAllCategories = [];
window._posAllCustomers = [];
window._posCart = [];
window._posCurrentCategory = '';
window._posPayMethod = 'cash';

function initCashierPage() {
    loadPosProducts();
    loadPosCustomers();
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

// 计算总金额
function calculatePosTotal() {
    const subtotal = window._posCart.reduce((sum, i) => sum + i.price * i.quantity, 0);
    const discountPct = parseFloat(document.getElementById('pos-discount')?.value || 0) || 0;
    const discountAmt = Math.round(subtotal * discountPct / 100 * 100) / 100;
    const total = Math.round((subtotal - discountAmt) * 100) / 100;

    document.getElementById('pos-subtotal').textContent = `¥${formatPosNumber(subtotal)}`;
    document.getElementById('pos-total').textContent = `¥${formatPosNumber(total)}`;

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
    const totalText = document.getElementById('pos-total')?.textContent || '0';
    const total = parseFloat(totalText.replace(/[^\d.]/g, '')) || 0;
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

    const totalText = document.getElementById('pos-total')?.textContent || '0';
    const total = parseFloat(totalText.replace(/[^\d.]/g, '')) || 0;

    if (window._posPayMethod === 'cash') {
        const received = parseFloat(document.getElementById('pos-cash-received')?.value || 0) || 0;
        if (received < total) {
            showToast('实收金额不足', 'error');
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
        : total;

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
            }
        });

        // 显示成功弹窗
        document.getElementById('pos-success-order-no').textContent = result.order_no;
        document.getElementById('pos-success-amount').textContent = `¥${formatPosNumber(result.total_amount)}`;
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

document.addEventListener('DOMContentLoaded', initCashierPage);
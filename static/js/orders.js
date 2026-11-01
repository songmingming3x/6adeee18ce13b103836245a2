(function() {
// ========== 订单管理页面 ==========

let allOrders = [];           // 当前页订单数据
let allStatuses = [];         // 订单状态定义
let allCustomers = [];        // 客户列表
let currentPage = 1;
let totalPages = 1;
let totalOrders = 0;
let perPage = 20;
let currentStatusFilter = ''; // 当前筛选的状态

// ========== 初始化入口 ==========

function initOrdersPage(url) {
    loadAllData(url);
}

document.addEventListener('DOMContentLoaded', () => {
    initOrdersPage();
});

// ========== 数据加载 ==========

async function loadAllData(pageUrl) {
    try {
        const [statuses, customers] = await Promise.all([
            api('/api/order-status'),
            api('/api/customers?per_page=100'),
        ]);
        allStatuses = statuses;
        allCustomers = customers.customers || customers;

        populateStatusFilter();
        populateCustomerFilter();

        // 从 URL 参数读取初始筛选条件
        // 优先使用传入的 URL（SPA 导航时），否则用当前页面 URL
        let searchParams;
        if (pageUrl && pageUrl.includes('?')) {
            searchParams = new URLSearchParams(pageUrl.split('?')[1]);
        } else {
            searchParams = new URLSearchParams(window.location.search);
        }

        const urlCustomerId = searchParams.get('customer_id');
        if (urlCustomerId) {
            const customerFilter = document.getElementById('customer-filter');
            if (customerFilter) customerFilter.value = urlCustomerId;
        }
        const urlStatus = searchParams.get('status');
        if (urlStatus) {
            const statusFilter = document.getElementById('status-filter');
            if (statusFilter) statusFilter.value = urlStatus;
            currentStatusFilter = urlStatus;
        }

        renderStats();
        loadOrders();
    } catch (err) {
        console.error(err);
    }
}

function populateStatusFilter() {
    const select = document.getElementById('status-filter');
    if (!select) return;
    select.innerHTML = '<option value="">全部状态</option>';
    allStatuses.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.key;
        opt.textContent = `${s.icon} ${s.label}`;
        select.appendChild(opt);
    });
    // 绑定 change 事件，同步 currentStatusFilter
    select.onchange = () => {
        currentStatusFilter = select.value;
        updateStatsActiveState();
        currentPage = 1;
        loadOrders();
    };
}

function populateCustomerFilter() {
    const select = document.getElementById('customer-filter');
    if (!select) return;
    select.innerHTML = '<option value="">全部客户</option>';
    allCustomers.forEach(c => {
        const opt = document.createElement('option');
        opt.value = c.id;
        opt.textContent = c.name + (c.company ? ` - ${c.company}` : '');
        select.appendChild(opt);
    });
}

// ========== 统计卡片 ==========

function renderStats() {
    const container = document.getElementById('stats-row');
    if (!container) return;

    const displayStatuses = allStatuses.filter(s => s.key !== 'exception');

    loadOrderStats();

    // 渲染卡片
    container.innerHTML = displayStatuses.map(s => {
        return `
        <div class="card stat-card" data-status="${s.key}" data-color="${s.color}">
            <div class="stat-icon">${s.icon}</div>
            <div class="stat-count">--</div>
            <div class="stat-label">${s.label}</div>
        </div>
    `}).join('');

    // 事件委托：点击统计卡片筛选
    container.onclick = (e) => {
        const card = e.target.closest('.stat-card');
        if (!card) return;
        const status = card.dataset.status;
        if (status) filterByStatus(status);
    };
}

function updateStatsActiveState() {
    const container = document.getElementById('stats-row');
    if (!container) return;
    const cards = container.querySelectorAll('.stat-card');
    cards.forEach(card => {
        const isActive = card.dataset.status === currentStatusFilter;
        card.classList.toggle('stat-card-active', isActive);
        // 激活状态下用状态色边框
        if (isActive) {
            card.style.borderColor = card.dataset.color;
            card.style.boxShadow = `0 0 15px ${card.dataset.color}40`;
        } else {
            card.style.borderColor = '';
            card.style.boxShadow = '';
        }
    });
}

async function loadOrderStats() {
    try {
        const stats = await api('/api/orders/stats');
        const statusCounts = stats.status_counts || {};

        const container = document.getElementById('stats-row');
        if (!container) return;

        const cards = container.querySelectorAll('.stat-card');
        cards.forEach(card => {
            const statusKey = card.dataset.status;
            const color = card.dataset.color;
            const countEl = card.querySelector('.stat-count');
            if (countEl) {
                countEl.textContent = statusCounts[statusKey] !== undefined ? statusCounts[statusKey] : 0;
                countEl.style.color = color;
                countEl.style.textShadow = `0 0 8px ${color}, 0 0 16px ${color}80`;
            }
            const iconEl = card.querySelector('.stat-icon');
            if (iconEl) {
                iconEl.style.filter = `drop-shadow(0 0 4px ${color})`;
            }
        });
    } catch (err) {
        console.error('加载订单统计失败', err);
    }
}

// ========== 状态筛选 ==========

function filterByStatus(status) {
    // 如果点击的是当前已选中的状态，则取消筛选
    if (currentStatusFilter === status) {
        currentStatusFilter = '';
    } else {
        currentStatusFilter = status;
    }
    // 同步下拉框
    const select = document.getElementById('status-filter');
    if (select) select.value = currentStatusFilter;
    updateStatsActiveState();
    currentPage = 1;
    loadOrders();
}

// ========== 加载订单列表 ==========

async function loadOrders() {
    const search = document.getElementById('search-input')?.value.trim() || '';
    const status = currentStatusFilter;
    const customerId = document.getElementById('customer-filter')?.value || '';
    const sortVal = document.getElementById('sort-filter')?.value || '';

    let sort_by = 'created_at';
    let sort_order = 'desc';
    if (sortVal) {
        const parts = sortVal.split('_');
        sort_order = parts.pop();
        sort_by = parts.join('_');
    }

    const params = new URLSearchParams({
        page: currentPage,
        per_page: perPage,
    });
    if (search) params.append('search', search);
    if (status) params.append('status', status);
    if (customerId) params.append('customer_id', customerId);
    if (sort_by) params.append('sort_by', sort_by);
    if (sort_order) params.append('sort_order', sort_order);
    const payment = document.getElementById('payment-filter')?.value || '';
    if (payment) params.append('payment', payment);

    try {
        const data = await api(`/api/orders?${params.toString()}`);
        allOrders = data.orders || [];
        totalOrders = data.total || 0;
        totalPages = data.pages || 1;
        currentPage = data.page || 1;

        renderOrders();
        renderPagination();
    } catch (err) {
        console.error(err);
    }
}

// ========== 渲染订单卡片 ==========

function renderOrders() {
    const container = document.getElementById('orders-list');
    if (!container) return;

    if (allOrders.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-state-icon">📋</div>
                <div class="empty-state-text">暂无订单记录</div>
                <button class="btn btn-primary" onclick="openCreateOrderModal()">创建第一个订单</button>
            </div>
        `;
        return;
    }

    container.innerHTML = allOrders.map(o => renderOrderCard(o)).join('');
}

function renderOrderCard(order) {
    const statusInfo = order.status_info || allStatuses.find(st => st.key === order.status) || allStatuses[0];
    const progress = order.progress !== undefined ? order.progress : 0;

    // 计算下一状态（只有 step >= 0 的状态才能推进）
    const normalStatuses = allStatuses.filter(st => st.step >= 0);
    const currentIdx = normalStatuses.findIndex(st => st.key === order.status);
    const canAdvance = currentIdx >= 0 && currentIdx < normalStatuses.length - 1;
    const nextStatus = canAdvance ? normalStatuses[currentIdx + 1] : null;

    const amount = parseFloat(order.total_amount || 0).toFixed(2);
    const itemCount = order.item_count || 0;
    const orderDate = order.order_date || order.created_at;

    return `
        <div class="detail-section order-card" style="margin-bottom: 16px; cursor: pointer; position: relative; overflow: hidden;"
             onclick="openOrderDetail(${order.id})"
             onmouseover="this.style.transform='translateX(4px)'; this.style.transition='transform 0.2s ease';"
             onmouseout="this.style.transform='translateX(0)';">

            <!-- 目标达成印章（已完成/已取消状态显示） -->
            ${order.status === 'completed' ? `
            <div class="stamp-complete" style="border-color: #ef4444; color: #ef4444; text-shadow: 0 0 8px rgba(239,68,68,0.5);">
                <div class="stamp-inner" style="border-color: #ef4444;">
                    <div class="stamp-text-main" style="color: #ef4444;">目標達成</div>
                </div>
            </div>
            ` : order.status === 'cancelled' ? `
            <div class="stamp-cancelled">
                <div class="stamp-inner-cancel">
                    <div class="stamp-text-main">已取消</div>
                    <div class="stamp-text-sub">CANCELLED</div>
                </div>
            </div>
            ` : ''}

            <div class="detail-section-body" style="padding: 18px 24px;">
                <!-- 头部：订单号 + 状态徽章 -->
                <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px;">
                    <div>
                        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 6px;">
                            <span style="font-family: var(--font-mono); font-size: 18px; color: var(--neon-cyan); text-shadow: 0 0 8px rgba(0,240,255,0.4); letter-spacing: 1px; font-weight: 700;">
                                ${escapeHtml(order.order_no)}
                            </span>
                            <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}15; text-shadow: 0 0 4px ${statusInfo.color};">
                                ${statusInfo.icon} ${statusInfo.label}
                            </span>
                            ${order.payment_status && order.payment_status !== 'paid' ? `
                            <span class="payment-badge" style="color: ${order.payment_status === 'unpaid' ? 'var(--neon-pink)' : 'var(--neon-yellow)'}; border-color: currentColor;">
                                ${order.payment_status === 'unpaid' ? '未收款' : '部分收款'} ¥${Number((order.total_amount || 0) - (order.received_amount || 0)).toFixed(2)}
                            </span>` : (order.payment_status === 'paid' ? '<span class="payment-badge" style="color: var(--neon-green); border-color: currentColor;">已收清</span>' : '')}
                        </div>
                        <div style="font-size: 13px; color: var(--text-secondary);">
                            <span style="color: var(--neon-magenta);">▸</span> ${escapeHtml(order.customer_name || '未知客户')}
                            ${order.customer_company ? ` · ${escapeHtml(order.customer_company)}` : ''}
                        </div>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-family: var(--font-display); font-size: 24px; font-weight: 900; color: var(--neon-green); text-shadow: 0 0 8px rgba(5,255,161,0.4); line-height: 1.2;">
                            ¥${amount}
                        </div>
                        <div style="font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); margin-top: 4px;">
                            共 ${itemCount} 件商品
                        </div>
                    </div>
                </div>

                <!-- 进度条 -->
                <div style="position: relative; height: 6px; background: rgba(0,240,255,0.1); margin-bottom: 14px; overflow: hidden; clip-path: polygon(0 0, 100% 0, 99% 100%, 1% 100%);">
                    <div style="position: absolute; top: 0; left: 0; height: 100%; width: ${progress}%;
                         background: linear-gradient(90deg, ${statusInfo.color}, var(--neon-cyan));
                         box-shadow: 0 0 10px ${statusInfo.color};
                         transition: width 0.5s ease;">
                        <div style="position: absolute; top: 0; right: 0; width: 20px; height: 100%;
                             background: linear-gradient(90deg, transparent, rgba(255,255,255,0.5), transparent);
                             animation: orderProgressShine 1.5s infinite;"></div>
                    </div>
                    <!-- 节点标记 -->
                    ${[33, 67, 100].map((p, idx) => {
                        const nodeStatuses = ['confirmed', 'shipped', 'completed'];
                        const isActive = progress >= p;
                        return `
                        <div style="position: absolute; top: 50%; left: ${p}%; transform: translate(-50%, -50%);
                             width: 10px; height: 10px; background: ${isActive ? statusInfo.color : 'rgba(255,255,255,0.2)'};
                             clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
                             box-shadow: ${isActive ? `0 0 6px ${statusInfo.color}` : 'none'};"></div>
                    `}).join('')}
                </div>

                <!-- 时间信息 -->
                <div style="display: flex; gap: 20px; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); margin-bottom: 10px;">
                    <span>📅 下单: ${orderDate ? formatDate(orderDate) : '--'}</span>
                    ${order.confirmed_at ? `<span>✅ 确认: ${formatDate(order.confirmed_at)}</span>` : ''}
                    ${order.shipped_at ? `<span>🚚 发货: ${formatDate(order.shipped_at)}</span>` : ''}
                    ${order.completed_at ? `<span>🎉 完成: ${formatDate(order.completed_at)}</span>` : ''}
                </div>

                <!-- 操作按钮 -->
                ${canAdvance ? `
                <div style="margin-top: 14px; padding-top: 12px; border-top: 1px dashed rgba(0,240,255,0.15); display: flex; justify-content: flex-end; gap: 10px;">
                    <button class="btn btn-sm"
                            onclick="event.stopPropagation(); openOrderDetail(${order.id})"
                            style="font-size: 11px; padding: 6px 14px;">
                        👁️ 查看详情
                    </button>
                    <button class="btn btn-sm btn-primary"
                            onclick="event.stopPropagation(); advanceOrder(${order.id}, this)"
                            style="font-size: 11px; padding: 6px 14px; border-color: ${nextStatus ? nextStatus.color : 'var(--neon-cyan)'}; color: ${nextStatus ? nextStatus.color : 'var(--neon-cyan)'};">
                        ⏭️ 推进到 ${nextStatus ? nextStatus.icon + ' ' + nextStatus.label : ''}
                    </button>
                </div>
                ` : `
                <div style="margin-top: 14px; padding-top: 12px; border-top: 1px dashed rgba(0,240,255,0.15); display: flex; justify-content: flex-end;">
                    <button class="btn btn-sm"
                            onclick="event.stopPropagation(); openOrderDetail(${order.id})"
                            style="font-size: 11px; padding: 6px 14px;">
                        👁️ 查看详情
                    </button>
                </div>
                `}
            </div>
        </div>
    `;
}

// ========== 分页 ==========

function renderPagination() {
    const container = document.getElementById('pagination-bar');
    if (!container) return;

    if (totalPages <= 1) {
        container.innerHTML = '';
        return;
    }

    let pagesHTML = '';
    const maxVisible = 5;
    let startPage = Math.max(1, currentPage - Math.floor(maxVisible / 2));
    let endPage = Math.min(totalPages, startPage + maxVisible - 1);
    if (endPage - startPage + 1 < maxVisible) {
        startPage = Math.max(1, endPage - maxVisible + 1);
    }

    pagesHTML += `
        <button class="btn btn-sm" onclick="goToPage(${currentPage - 1})" ${currentPage <= 1 ? 'disabled style="opacity: 0.4; cursor: not-allowed;"' : ''}>
            ◀ 上一页
        </button>
    `;

    if (startPage > 1) {
        pagesHTML += `<button class="btn btn-sm" onclick="goToPage(1)">1</button>`;
        if (startPage > 2) {
            pagesHTML += `<span style="color: var(--text-muted);">...</span>`;
        }
    }

    for (let i = startPage; i <= endPage; i++) {
        const isActive = i === currentPage;
        pagesHTML += `
            <button class="btn btn-sm"
                    onclick="goToPage(${i})"
                    style="${isActive ? 'border-color: var(--neon-cyan); color: var(--neon-cyan); box-shadow: 0 0 10px rgba(0,240,255,0.3);' : ''}">
                ${i}
            </button>
        `;
    }

    if (endPage < totalPages) {
        if (endPage < totalPages - 1) {
            pagesHTML += `<span style="color: var(--text-muted);">...</span>`;
        }
        pagesHTML += `<button class="btn btn-sm" onclick="goToPage(${totalPages})">${totalPages}</button>`;
    }

    pagesHTML += `
        <button class="btn btn-sm" onclick="goToPage(${currentPage + 1})" ${currentPage >= totalPages ? 'disabled style="opacity: 0.4; cursor: not-allowed;"' : ''}>
            下一页 ▶
        </button>
    `;

    pagesHTML += `
        <span style="font-size: 12px; color: var(--text-muted); font-family: var(--font-mono); margin-left: 8px;">
            共 ${totalOrders} 条 / ${totalPages} 页
        </span>
    `;

    container.innerHTML = pagesHTML;
}

function goToPage(page) {
    if (page < 1 || page > totalPages) return;
    currentPage = page;
    loadOrders();
    // 滚动到顶部
    const listEl = document.getElementById('orders-list');
    if (listEl) {
        listEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}

// ========== 订单详情 ==========

function openOrderDetail(id) {
    // 跳转到订单详情页（用 spaNavigate）
    spaNavigate(`/orders/${id}`);
}

// ========== 新建订单弹窗 ==========

let allProducts = [];
let createOrderItems = [];

function openCreateOrderModal() {
    // 加载产品列表（如果还没加载）
    if (allProducts.length === 0) {
        api('/api/products?per_page=200').then(data => {
            allProducts = Array.isArray(data) ? data : (data.products || data.items || []);
            showCreateOrderModal();
        }).catch(() => {
            showCreateOrderModal();
        });
    } else {
        showCreateOrderModal();
    }
}

function showCreateOrderModal() {
    createOrderItems = [];

    const customerOptions = allCustomers.map(c =>
        `<option value="${c.id}">${c.name}${c.company ? ` - ${c.company}` : ''}</option>`
    ).join('');

    const content = `
        <div style="max-height: 65vh; overflow-y: auto; padding-right: 8px;">
            <!-- 客户选择 -->
            <div class="form-group">
                <label class="form-label">选择客户 <span style="color: #ef4444;">*</span></label>
                <select class="form-input" id="co-customer" onchange="onCreateOrderCustomerChange()">
                    <option value="">请选择客户</option>
                    ${customerOptions}
                </select>
            </div>

            <!-- 收货信息 -->
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px;">
                <div class="form-group">
                    <label class="form-label">联系人</label>
                    <input type="text" class="form-input" id="co-contact-name" placeholder="联系人姓名">
                </div>
                <div class="form-group">
                    <label class="form-label">联系电话</label>
                    <input type="text" class="form-input" id="co-contact-phone" placeholder="手机号码">
                </div>
            </div>
            <div class="form-group">
                <label class="form-label">收货地址</label>
                <input type="text" class="form-input" id="co-address" placeholder="详细收货地址">
            </div>

            <!-- 商品列表 -->
            <div style="margin: 20px 0 12px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                    <label class="form-label" style="margin: 0;">商品明细 <span style="color: #ef4444;">*</span></label>
                    <button class="btn btn-sm btn-primary" onclick="addCreateOrderItem()">+ 添加商品</button>
                </div>
                <div id="co-items-list" style="border: 1px solid rgba(0,240,255,0.15); border-radius: 8px; padding: 12px; background: rgba(0,240,255,0.03);">
                    <div style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 20px 0;" id="co-items-empty">
                        点击上方"添加商品"按钮添加订单商品
                    </div>
                </div>
            </div>

            <!-- 金额汇总 -->
            <div style="background: rgba(10, 255, 161, 0.05); border: 1px solid rgba(10, 255, 161, 0.15); border-radius: 8px; padding: 14px 16px; margin: 16px 0;">
                <div style="display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 13px;">
                    <span style="color: var(--text-secondary);">商品小计</span>
                    <span id="co-subtotal">¥0.00</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 13px;">
                    <span style="color: var(--text-secondary);">折扣</span>
                    <div style="display: flex; align-items: center; gap: 6px;">
                        <span style="color: #f59e0b;">-¥</span>
                        <input type="number" id="co-discount" value="0" min="0" style="width: 80px; background: transparent; border: 1px solid rgba(245,158,11,0.3); border-radius: 4px; padding: 3px 6px; color: #f59e0b; font-size: 12px; text-align: right;" oninput="calculateCreateOrderTotal()">
                    </div>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 13px;">
                    <span style="color: var(--text-secondary);">运费</span>
                    <div style="display: flex; align-items: center; gap: 6px;">
                        <span style="color: var(--neon-cyan);">+¥</span>
                        <input type="number" id="co-shipping" value="0" min="0" style="width: 80px; background: transparent; border: 1px solid rgba(0,240,255,0.3); border-radius: 4px; padding: 3px 6px; color: var(--neon-cyan); font-size: 12px; text-align: right;" oninput="calculateCreateOrderTotal()">
                    </div>
                </div>
                <div style="border-top: 1px dashed rgba(10,255,161,0.2); margin: 10px 0; padding-top: 10px; display: flex; justify-content: space-between; align-items: center;">
                    <span style="font-size: 14px; font-weight: 600;">订单总额</span>
                    <span id="co-total" style="font-size: 22px; font-weight: 900; color: var(--neon-green); text-shadow: 0 0 10px rgba(10,255,161,0.5);">¥0.00</span>
                </div>
            </div>

            <!-- 备注 -->
            <div class="form-group">
                <label class="form-label">备注</label>
                <textarea class="form-input" id="co-notes" rows="2" placeholder="订单备注信息..." style="resize: vertical;"></textarea>
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" id="co-submit-btn" onclick="submitCreateOrder()">🚀 创建订单</button>
    `;

    openModal('📝 新建订单', content, footer);

    // 默认添加第一个商品行
    setTimeout(() => addCreateOrderItem(), 50);
}

function onCreateOrderCustomerChange() {
    const customerId = parseInt(document.getElementById('co-customer').value);
    if (!customerId) return;

    const customer = allCustomers.find(c => c.id === customerId);
    if (customer) {
        const nameEl = document.getElementById('co-contact-name');
        const phoneEl = document.getElementById('co-contact-phone');
        const addrEl = document.getElementById('co-address');
        if (nameEl && !nameEl.value) nameEl.value = customer.name || '';
        if (phoneEl && !phoneEl.value) phoneEl.value = customer.phone || '';
        if (addrEl && !addrEl.value) addrEl.value = customer.address || '';
    }
}

function addCreateOrderItem() {
    const emptyEl = document.getElementById('co-items-empty');
    if (emptyEl) emptyEl.style.display = 'none';

    const itemId = Date.now() + Math.random();
    createOrderItems.push({ id: itemId, product_id: null, quantity: 1, unit_price: 0 });

    const productOptions = allProducts.map(p =>
        `<option value="${p.id}" data-price="${p.selling_price}" data-stock="${p.stock}">${p.name} (${p.sku}) - ¥${p.selling_price}</option>`
    ).join('');

    const itemHTML = `
        <div class="co-item-row" data-item-id="${itemId}" style="display: grid; grid-template-columns: 2fr 80px 100px 100px 30px; gap: 8px; align-items: end; margin-bottom: 10px;">
            <div>
                <select class="form-input co-item-product" style="font-size: 12px; padding: 6px 8px;" onchange="onCreateOrderProductChange(${itemId})">
                    <option value="">选择商品</option>
                    ${productOptions}
                </select>
            </div>
            <div>
                <input type="number" class="form-input co-item-qty" value="1" min="1" style="font-size: 12px; padding: 6px 8px; text-align: center;" oninput="onCreateOrderQtyChange(${itemId})">
            </div>
            <div>
                <input type="number" class="form-input co-item-price" value="0" min="0" style="font-size: 12px; padding: 6px 8px; text-align: right;" oninput="onCreateOrderPriceChange(${itemId})">
            </div>
            <div style="text-align: right; font-size: 13px; color: var(--neon-green); font-weight: 600; padding-bottom: 6px;" class="co-item-subtotal">
                ¥0.00
            </div>
            <div style="text-align: center; padding-bottom: 6px;">
                <button class="btn btn-sm" style="padding: 4px 8px; color: #ef4444; border-color: rgba(239,68,68,0.3);" onclick="removeCreateOrderItem(${itemId})">✕</button>
            </div>
        </div>
    `;

    const listEl = document.getElementById('co-items-list');
    if (listEl) {
        listEl.insertAdjacentHTML('beforeend', itemHTML);
    }
}

function removeCreateOrderItem(itemId) {
    createOrderItems = createOrderItems.filter(i => i.id !== itemId);
    const row = document.querySelector(`.co-item-row[data-item-id="${itemId}"]`);
    if (row) row.remove();

    if (createOrderItems.length === 0) {
        const emptyEl = document.getElementById('co-items-empty');
        if (emptyEl) emptyEl.style.display = 'block';
    }

    calculateCreateOrderTotal();
}

function onCreateOrderProductChange(itemId) {
    const row = document.querySelector(`.co-item-row[data-item-id="${itemId}"]`);
    if (!row) return;

    const select = row.querySelector('.co-item-product');
    const productId = parseInt(select.value);
    const item = createOrderItems.find(i => i.id === itemId);
    if (!item) return;

    item.product_id = productId || null;

    if (productId) {
        const opt = select.selectedOptions[0];
        const price = parseFloat(opt?.dataset?.price || 0);
        item.unit_price = price;
        const priceInput = row.querySelector('.co-item-price');
        if (priceInput) priceInput.value = price;
    }

    updateItemSubtotal(itemId);
    calculateCreateOrderTotal();
}

function onCreateOrderQtyChange(itemId) {
    const row = document.querySelector(`.co-item-row[data-item-id="${itemId}"]`);
    if (!row) return;
    const qtyInput = row.querySelector('.co-item-qty');
    const qty = parseInt(qtyInput?.value || 1);
    const item = createOrderItems.find(i => i.id === itemId);
    if (item) item.quantity = Math.max(1, qty);
    updateItemSubtotal(itemId);
    calculateCreateOrderTotal();
}

function onCreateOrderPriceChange(itemId) {
    const row = document.querySelector(`.co-item-row[data-item-id="${itemId}"]`);
    if (!row) return;
    const priceInput = row.querySelector('.co-item-price');
    const price = parseFloat(priceInput?.value || 0);
    const item = createOrderItems.find(i => i.id === itemId);
    if (item) item.unit_price = Math.max(0, price);
    updateItemSubtotal(itemId);
    calculateCreateOrderTotal();
}

function updateItemSubtotal(itemId) {
    const row = document.querySelector(`.co-item-row[data-item-id="${itemId}"]`);
    if (!row) return;
    const item = createOrderItems.find(i => i.id === itemId);
    if (!item) return;
    const subtotal = round2(item.unit_price * item.quantity);
    const subtotalEl = row.querySelector('.co-item-subtotal');
    if (subtotalEl) subtotalEl.textContent = `¥${subtotal.toFixed(2)}`;
}

function calculateCreateOrderTotal() {
    let subtotal = 0;
    createOrderItems.forEach(item => {
        subtotal += item.unit_price * item.quantity;
    });
    subtotal = round2(subtotal);

    const discount = parseFloat(document.getElementById('co-discount')?.value || 0);
    const shipping = parseFloat(document.getElementById('co-shipping')?.value || 0);
    const total = round2(subtotal - discount + shipping);

    const subtotalEl = document.getElementById('co-subtotal');
    const totalEl = document.getElementById('co-total');
    if (subtotalEl) subtotalEl.textContent = `¥${subtotal.toFixed(2)}`;
    if (totalEl) totalEl.textContent = `¥${total.toFixed(2)}`;
}

function round2(n) {
    return Math.round(n * 100) / 100;
}

async function submitCreateOrder() {
    const customerId = parseInt(document.getElementById('co-customer').value);
    if (!customerId) {
        showToast('请选择客户', 'error');
        return;
    }

    const validItems = createOrderItems.filter(i => i.product_id && i.quantity > 0);
    if (validItems.length === 0) {
        showToast('请至少添加一个商品', 'error');
        return;
    }

    const btn = document.getElementById('co-submit-btn');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 创建中...';
    }

    try {
        const orderData = {
            customer_id: customerId,
            contact_name: document.getElementById('co-contact-name')?.value || '',
            contact_phone: document.getElementById('co-contact-phone')?.value || '',
            shipping_address: document.getElementById('co-address')?.value || '',
            discount: parseFloat(document.getElementById('co-discount')?.value || 0),
            shipping_fee: parseFloat(document.getElementById('co-shipping')?.value || 0),
            notes: document.getElementById('co-notes')?.value || '',
            items: validItems.map(i => ({
                product_id: i.product_id,
                quantity: i.quantity,
                unit_price: i.unit_price,
            })),
        };

        const result = await api('/api/orders', {
            method: 'POST',
            body: orderData,
        });

        showToast('订单创建成功！', 'success');
        closeModal();
        loadOrders();
        loadOrderStats();

        // 自动跳转到新订单详情
        setTimeout(() => {
            spaNavigate(`/orders/${result.id}`);
        }, 500);

    } catch (err) {
        if (btn) {
            btn.disabled = false;
            btn.textContent = '🚀 创建订单';
        }
    }
}

// ========== 推进订单状态 ==========

async function advanceOrder(id, btn) {
    if (!btn) return;

    const originalText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '⏳ 处理中...';

    try {
        await api(`/api/orders/${id}/advance`, { method: 'POST' });
        showToast('订单状态已推进', 'success');
        // 刷新列表和统计
        loadOrderStats();
        loadOrders();
    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = originalText;
        // 错误提示已经在 api 函数中处理
    }
}

// ========== 工具函数 ==========

function formatDate(dateStr) {
    if (!dateStr) return '--';
    const d = new Date(dateStr);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// ========== CSS 动画 ==========

const style = document.createElement('style');
style.textContent = `
    @keyframes orderProgressShine {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(400%); }
    }
    @keyframes orderPulseNode {
        0%, 100% { opacity: 1; transform: scale(1); }
        50% { opacity: 0.6; transform: scale(1.3); }
    }
    .stat-card {
        padding: 16px 12px;
        text-align: center;
        cursor: pointer;
        transition: all 0.3s ease;
        user-select: none;
    }
    .stat-card:hover {
        transform: translateY(-2px);
        border-color: var(--stat-color, var(--neon-cyan));
        box-shadow: 0 4px 20px rgba(0, 240, 255, 0.2);
    }
    .stat-card-active {
        border-width: 2px;
        background: rgba(0, 240, 255, 0.08);
        box-shadow: 0 0 20px rgba(0, 240, 255, 0.3);
    }
    .stat-card .stat-icon {
        font-size: 26px;
        margin-bottom: 6px;
    }
    .stat-card .stat-count {
        font-family: var(--font-display);
        font-size: 28px;
        font-weight: 900;
        line-height: 1;
    }
    .stat-card .stat-label {
        font-size: 10px;
        color: var(--text-secondary);
        letter-spacing: 1px;
        text-transform: uppercase;
        font-family: var(--font-display);
        margin-top: 6px;
    }
    .order-card {
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .order-card:hover {
        transform: translateX(4px);
        box-shadow: -4px 0 20px rgba(0, 240, 255, 0.15);
    }

    /* ========== 目标达成印章（怪物猎人风格） ========== */
    .stamp-complete {
        position: absolute;
        top: 12px;
        right: -8px;
        width: 110px;
        height: 110px;
        transform: rotate(-18deg);
        z-index: 10;
        pointer-events: none;
        opacity: 0.92;
    }
    .stamp-complete .stamp-inner {
        width: 100%;
        height: 100%;
        border: 3px solid #05ffa1;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(5,255,161,0.15) 0%, rgba(5,255,161,0.05) 60%, transparent 100%);
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        box-shadow:
            0 0 15px rgba(5,255,161,0.4),
            0 0 30px rgba(5,255,161,0.2),
            inset 0 0 15px rgba(5,255,161,0.1);
        position: relative;
        animation: stampAppear 0.5s cubic-bezier(0.34, 1.56, 0.64, 1) 0.2s both;
    }
    .stamp-complete .stamp-inner::before {
        content: '';
        position: absolute;
        top: 4px;
        left: 4px;
        right: 4px;
        bottom: 4px;
        border: 1px dashed rgba(5,255,161,0.4);
        border-radius: 50%;
    }
    .stamp-complete .stamp-inner::after {
        content: '';
        position: absolute;
        top: -2px;
        left: -2px;
        right: -2px;
        bottom: -2px;
        border: 1px solid rgba(5,255,161,0.3);
        border-radius: 50%;
    }
    .stamp-text-main {
        font-family: var(--font-display);
        font-size: 18px;
        font-weight: 900;
        color: #05ffa1;
        text-shadow: 0 0 6px #05ffa1, 0 0 12px rgba(5,255,161,0.6);
        letter-spacing: 2px;
        line-height: 1.2;
    }
    .stamp-text-sub {
        font-family: var(--font-mono);
        font-size: 9px;
        color: rgba(5,255,161,0.8);
        text-shadow: 0 0 4px rgba(5,255,161,0.4);
        letter-spacing: 1px;
        margin-top: 2px;
    }
    .stamp-rank {
        position: absolute;
        bottom: 14px;
        right: 18px;
        font-family: var(--font-display);
        font-size: 16px;
        font-weight: 900;
        color: #ffd700;
        text-shadow: 0 0 6px #ffd700, 0 0 12px rgba(255,215,0,0.6);
        transform: rotate(8deg);
    }

    /* 已取消印章 */
    .stamp-cancelled {
        position: absolute;
        top: 20px;
        right: -12px;
        width: 120px;
        height: 48px;
        transform: rotate(-15deg);
        z-index: 10;
        pointer-events: none;
        opacity: 0.9;
    }
    .stamp-cancelled .stamp-inner-cancel {
        width: 100%;
        height: 100%;
        border: 2px solid #ef4444;
        border-radius: 4px;
        background: rgba(239,68,68,0.1);
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        box-shadow: 0 0 12px rgba(239,68,68,0.3);
        animation: stampAppear 0.5s cubic-bezier(0.34, 1.56, 0.64, 1) 0.2s both;
        position: relative;
    }
    .stamp-cancelled .stamp-inner-cancel::before {
        content: '';
        position: absolute;
        top: 3px;
        left: 3px;
        right: 3px;
        bottom: 3px;
        border: 1px dashed rgba(239,68,68,0.4);
        border-radius: 2px;
    }
    .stamp-cancelled .stamp-text-main {
        font-family: var(--font-display);
        font-size: 16px;
        font-weight: 900;
        color: #ef4444;
        text-shadow: 0 0 6px rgba(239,68,68,0.6);
        letter-spacing: 2px;
        line-height: 1;
    }
    .stamp-cancelled .stamp-text-sub {
        font-family: var(--font-mono);
        font-size: 8px;
        color: rgba(239,68,68,0.7);
        letter-spacing: 1px;
        margin-top: 3px;
    }

    @keyframes stampAppear {
        0% {
            opacity: 0;
            transform: scale(2) rotate(-30deg);
        }
        60% {
            opacity: 1;
            transform: scale(0.9) rotate(-15deg);
        }
        100% {
            opacity: 0.92;
            transform: scale(1) rotate(-18deg);
        }
    }
`;
document.head.appendChild(style);

// ========== 挂载到 window（供内联调用） ==========

window.initOrdersPage = initOrdersPage;
window.loadOrders = loadOrders;
window.filterByStatus = filterByStatus;
window.openOrderDetail = openOrderDetail;
window.openCreateOrderModal = openCreateOrderModal;
window.advanceOrder = advanceOrder;
window.goToPage = goToPage;
window.onCreateOrderCustomerChange = onCreateOrderCustomerChange;
window.addCreateOrderItem = addCreateOrderItem;
window.removeCreateOrderItem = removeCreateOrderItem;
window.onCreateOrderProductChange = onCreateOrderProductChange;
window.onCreateOrderQtyChange = onCreateOrderQtyChange;
window.onCreateOrderPriceChange = onCreateOrderPriceChange;
window.calculateCreateOrderTotal = calculateCreateOrderTotal;
window.submitCreateOrder = submitCreateOrder;

})();

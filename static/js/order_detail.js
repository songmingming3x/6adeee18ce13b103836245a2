(function() {
// ========== 订单详情页逻辑 ==========

let currentOrderId = window.currentOrderId || 0;
let orderData = null;
let allStatuses = [];
let paymentData = null;
let allPaymentMethods = [];
let orderContract = null;   // 订单关联合同（完成时自动生成）

// 状态样式映射
const statusStyleMap = {
    pending:   { bg: 'rgba(245, 158, 11, 0.15)',  color: '#B45309', border: 'rgba(245, 158, 11, 0.3)' },
    confirmed: { bg: 'rgba(59, 130, 246, 0.15)',  color: '#0A84FF', border: 'rgba(59, 130, 246, 0.3)' },
    shipped:   { bg: 'rgba(139, 92, 246, 0.15)',  color: '#6D28D9', border: 'rgba(139, 92, 246, 0.3)' },
    completed: { bg: 'rgba(16, 185, 129, 0.15)',  color: '#1B7F3B', border: 'rgba(16, 185, 129, 0.3)' },
    cancelled: { bg: 'rgba(239, 68, 68, 0.15)',   color: '#D70015', border: 'rgba(239, 68, 68, 0.3)' },
};

// ========== 初始化入口 ==========

function initOrderDetailPage(url) {
    // 支持 SPA 无刷新跳转：从 URL 解析订单 id
    if (url) {
        const m = String(url).match(/\/orders\/(\d+)/);
        if (m) {
            currentOrderId = parseInt(m[1]);
            window.currentOrderId = currentOrderId;
        }
    }
    loadAllData();
}

document.addEventListener('DOMContentLoaded', () => {
    initOrderDetailPage();
});

// ========== 数据加载 ==========

async function loadAllData() {
    try {
        const [order, statuses, payments, payMeta] = await Promise.all([
            api(`/api/orders/${currentOrderId}`),
            api('/api/order-status'),
            api(`/api/orders/${currentOrderId}/payments`),
            api('/api/payment-methods'),
        ]);
        orderData = order;
        allStatuses = statuses;
        paymentData = payments;
        allPaymentMethods = (payMeta && payMeta.methods) || [];

        orderContract = null;
        if (order.contract_id) {
            try {
                orderContract = await api(`/api/contracts/${order.contract_id}`);
            } catch (e) {
                orderContract = null;
            }
        }

        renderAll();
    } catch (e) {
        console.error('加载订单详情失败', e);
    }
}

function renderAll() {
    renderHeader();
    renderProgress();
    renderPayment();
    renderShippingInfo();
    renderItems();
    renderShipment();
    renderFourFlow();
    renderNotes();
    renderCustomerInfo();
    renderAmount();
    renderOrderInfo();
    renderBottomActions();
}

// ========== 头部渲染 ==========

function renderHeader() {
    const header = document.getElementById('order-detail-header');
    if (!header || !orderData) return;

    const statusInfo = orderData.status_info || allStatuses.find(s => s.key === orderData.status) || {};
    const style = statusStyleMap[orderData.status] || statusStyleMap.pending;

    header.innerHTML = `
        <div class="detail-info" style="flex: 1; position: relative; z-index: 1;">
            <div style="display: flex; align-items: center; gap: 16px; margin-bottom: 8px;">
                <h2 data-text="${escapeHtml(orderData.order_no)}" style="font-family: var(--font-mono); font-size: 28px; font-weight: 900; color: var(--text-primary); text-shadow: 0 0 10px rgba(0, 113, 168, 0.22); letter-spacing: 2px; position: relative; display: inline-block; margin: 0;">
                    ${escapeHtml(orderData.order_no)}
                </h2>
                <span class="tag" style="border-color: ${style.color}; color: ${style.color}; background: ${style.bg}; text-shadow: 0 0 6px ${style.color}; font-size: 12px; padding: 4px 14px;">
                    ${statusInfo.icon || '📦'} ${statusInfo.label || '未知状态'}
                </span>
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); font-family: var(--font-mono);">
                <span style="color: var(--text-primary);">▸</span> ORDER DETAIL // ORDER #${orderData.id}
            </div>
        </div>

        <!-- 目标达成大印章（详情页版） -->
        ${orderData.status === 'completed' ? `
        <div class="stamp-big-complete" style="border-color: #D70015; color: #D70015; text-shadow: 0 0 10px rgba(239,68,68,0.5);">
            <div class="stamp-big-inner" style="border-color: #D70015;">
                <div class="stamp-big-main" style="color: #D70015;">目標達成</div>
            </div>
        </div>
        ` : orderData.status === 'cancelled' ? `
        <div class="stamp-big-cancelled">
            <div class="stamp-big-cancel-inner">
                <div class="stamp-big-main-cancel">已取消</div>
                <div class="stamp-big-sub-cancel">CANCELLED</div>
            </div>
        </div>
        ` : ''}

        <div class="detail-actions" style="position: relative; z-index: 1;">
            ${orderContract ? `
            <button class="btn" onclick="openOrderContract()" title="${escapeHtml(orderContract.title || '')}">📄 合同 ${escapeHtml(orderContract.contract_no)}</button>
            ` : (orderData.status === 'completed' ? `
            <button class="btn" onclick="generateOrderContract()">📄 生成合同</button>
            ` : '')}
            <button class="btn btn-primary" id="advance-btn-header" onclick="advanceOrder()">⏭️ 推进状态</button>
            <button class="btn" id="cancel-btn-header" onclick="cancelOrder()" style="border-color: #D70015; color: #D70015;">❌ 取消订单</button>
            <button class="btn" id="delete-btn-header" onclick="deleteOrder()" style="border-color: #D70015; color: #D70015;">🗑️ 删除</button>
        </div>
    `;

    // 更新头部装饰文字
    header.style.position = 'relative';
    // 调整 detail-header::after 文字（通过 CSS 无法动态改，这里加一个元素）
    const decor = document.createElement('div');
    decor.style.cssText = 'position: absolute; top: 12px; right: 24px; font-family: var(--font-mono); font-size: 10px; color: var(--text-muted); letter-spacing: 2px;';
    decor.textContent = 'ORDER DETAIL v2.077';
    header.appendChild(decor);

    updateActionButtons();
}

// ========== 进度条渲染 ==========

function renderProgress() {
    const container = document.getElementById('progress-section');
    if (!container || !orderData) return;

    const normalStatuses = allStatuses.filter(s => s.step >= 0);
    const currentStep = orderData.status_info ? orderData.status_info.step : 0;
    const isCancelled = orderData.status === 'cancelled';
    const progress = isCancelled ? 0 : orderData.progress || 0;

    // 节点 HTML
    const nodesHTML = normalStatuses.map((s, idx) => {
        const isCompleted = s.step <= currentStep && !isCancelled;
        const isCurrent = s.step === currentStep && !isCancelled;
        const style = statusStyleMap[s.key] || statusStyleMap.pending;

        return `
            <div style="text-align: center; flex: 1; position: relative;">
                <div style="width: 40px; height: 40px; margin: 0 auto 8px; border-radius: 50%;
                     background: ${isCompleted ? style.color : 'rgba(255,255,255,0.05)'};
                     border: 2px solid ${isCompleted ? style.color : 'rgba(255,255,255,0.15)'};
                     display: flex; align-items: center; justify-content: center; font-size: 18px;
                     box-shadow: ${isCurrent ? '0 0 15px ' + style.color + ', 0 0 30px ' + style.color + '60' : (isCompleted ? '0 0 8px ' + style.color + '60' : 'none')};
                     ${isCurrent ? 'animation: pulseGlow 1.5s infinite;' : ''}
                     transition: all 0.3s ease;">
                    ${isCompleted && !isCurrent ? '✓' : s.icon}
                </div>
                <div style="font-size: 11px; font-family: var(--font-display); color: ${isCompleted ? style.color : 'var(--text-muted)'}; letter-spacing: 0.5px; text-transform: uppercase; ${isCompleted ? 'text-shadow: 0 0 4px ' + style.color : ''};">
                    ${s.label}
                </div>
                <div style="font-size: 10px; font-family: var(--font-mono); color: var(--text-muted); margin-top: 4px;">
                    ${getStatusTime(s.key)}
                </div>
            </div>
        `;
    }).join('');

    // 进度条背景连线
    const lineHTML = `
        <div style="position: absolute; top: 20px; left: 12.5%; right: 12.5%; height: 3px; background: rgba(255,255,255,0.08); z-index: 0;"></div>
        <div style="position: absolute; top: 20px; left: 12.5%; width: ${isCancelled ? 0 : progress}%; height: 3px;
             background: linear-gradient(90deg, var(--neon-cyan), var(--neon-magenta));
             box-shadow: 0 0 10px var(--neon-cyan);
             transition: width 0.5s ease; z-index: 0;"></div>
    `;

    if (isCancelled) {
        container.innerHTML = `
            <div style="text-align: center; padding: 20px 0;">
                <div style="font-size: 48px; margin-bottom: 12px; opacity: 0.6;">❌</div>
                <div style="font-family: var(--font-display); font-size: 16px; color: #D70015; letter-spacing: 2px; text-shadow: 0 0 8px rgba(239,68,68,0.4);">
                    订单已取消
                </div>
                <div style="font-size: 12px; color: var(--text-muted); margin-top: 6px; font-family: var(--font-mono);">
                    取消时间：${formatDateTime(orderData.cancelled_at)}
                </div>
            </div>
        `;
    } else {
        container.innerHTML = `
            <div style="position: relative; padding: 10px 0 20px;">
                ${lineHTML}
                <div style="display: flex; justify-content: space-between; position: relative; z-index: 1;">
                    ${nodesHTML}
                </div>
            </div>
        `;
    }
}

function getStatusTime(statusKey) {
    if (!orderData) return '--';
    const timeMap = {
        'pending': orderData.order_date,
        'confirmed': orderData.confirmed_at,
        'shipped': orderData.shipped_at,
        'completed': orderData.completed_at,
    };
    const time = timeMap[statusKey];
    return time ? formatShortDate(time) : '--';
}

// ========== 收货信息渲染 ==========

function renderShippingInfo() {
    const container = document.getElementById('shipping-info');
    if (!container || !orderData) return;

    container.innerHTML = `
        <ul class="info-list">
            <li>
                <span class="info-label">联系人</span>
                <span class="info-value">${escapeHtml(orderData.contact_name || '--')}</span>
            </li>
            <li>
                <span class="info-label">联系电话</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">${escapeHtml(orderData.contact_phone || '--')}</span>
            </li>
            <li style="border-bottom: none;">
                <span class="info-label">收货地址</span>
                <span class="info-value">${escapeHtml(orderData.shipping_address || '--')}</span>
            </li>
        </ul>
    `;

    // 根据状态控制编辑按钮显示
    const editBtn = document.getElementById('edit-shipping-btn');
    if (editBtn) {
        const canEdit = orderData.status === 'pending' || orderData.status === 'confirmed';
        editBtn.style.display = canEdit ? '' : 'none';
    }
}

// ========== 商品明细渲染 ==========

function renderItems() {
    const container = document.getElementById('items-section');
    if (!container || !orderData) return;

    const items = orderData.items || [];

    if (items.length === 0) {
        container.innerHTML = `
            <div style="text-align: center; padding: 30px 0; color: var(--text-muted);">
                <div style="font-size: 32px; margin-bottom: 8px;">📦</div>
                <div>暂无商品</div>
            </div>
        `;
        return;
    }

    const itemsHTML = items.map((item, idx) => `
        <tr>
            <td style="text-align: center; color: var(--text-muted); font-family: var(--font-mono); font-size: 11px;">${idx + 1}</td>
            <td>
                <div style="font-weight: 600; color: var(--text-primary); margin-bottom: 2px;">${escapeHtml(item.product_name)}</div>
                <div style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">
                    SKU: ${escapeHtml(item.product_sku || '--')}
                    ${item.product_spec ? ' · ' + escapeHtml(item.product_spec) : ''}
                </div>
            </td>
            <td style="text-align: right; font-family: var(--font-mono); color: var(--text-primary);">¥${parseFloat(item.unit_price).toFixed(2)}</td>
            <td style="text-align: center; font-family: var(--font-mono);">
                <span style="display: inline-block; min-width: 40px; padding: 4px 12px; background: rgba(0, 113, 168, 0.065); border: 1px solid rgba(0, 113, 168, 0.11); color: var(--text-primary);">
                    ${item.quantity}
                </span>
            </td>
            <td style="text-align: right; font-family: var(--font-mono); font-weight: 600; color: var(--text-primary); text-shadow: 0 0 4px rgba(162, 28, 175, 0.155);">
                ¥${parseFloat(item.subtotal).toFixed(2)}
            </td>
        </tr>
    `).join('');

    container.innerHTML = `
        <table style="width: 100%; border-collapse: collapse;">
            <thead>
                <tr style="border-bottom: 1px solid rgba(0, 113, 168, 0.11);">
                    <th style="padding: 10px 8px; text-align: left; font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1px; text-transform: uppercase; width: 40px;">#</th>
                    <th style="padding: 10px 8px; text-align: left; font-family: var(--font-display); font-size: 12px; color: var(--text-secondary); letter-spacing: 1px;">产品信息</th>
                    <th style="padding: 10px 8px; text-align: right; font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1px; text-transform: uppercase; width: 100px;">单价</th>
                    <th style="padding: 10px 8px; text-align: center; font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1px; text-transform: uppercase; width: 80px;">数量</th>
                    <th style="padding: 10px 8px; text-align: right; font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1px; text-transform: uppercase; width: 110px;">小计</th>
                </tr>
            </thead>
            <tbody>
                ${itemsHTML}
            </tbody>
        </table>
        <!-- 金额汇总 -->
        <div style="margin-top: 16px; padding-top: 16px; border-top: 1px dashed rgba(0, 113, 168, 0.088);">
            <div style="display: flex; justify-content: flex-end; gap: 24px; margin-bottom: 8px;">
                <span style="color: var(--text-secondary); font-size: 13px;">商品小计</span>
                <span style="font-family: var(--font-mono); color: var(--text-primary);">¥${parseFloat(orderData.subtotal).toFixed(2)}</span>
            </div>
            ${orderData.discount > 0 ? `
            <div style="display: flex; justify-content: flex-end; gap: 24px; margin-bottom: 8px;">
                <span style="color: var(--text-secondary); font-size: 13px;">折扣</span>
                <span style="font-family: var(--font-mono); color: var(--text-primary);">-¥${parseFloat(orderData.discount).toFixed(2)}</span>
            </div>
            ` : ''}
            <div style="display: flex; justify-content: flex-end; gap: 24px; margin-bottom: 8px;">
                <span style="color: var(--text-secondary); font-size: 13px;">运费</span>
                <span style="font-family: var(--font-mono); color: ${orderData.shipping_fee > 0 ? '#8A6D00' : 'var(--text-primary)'};">
                    ${orderData.shipping_fee > 0 ? '+¥' + parseFloat(orderData.shipping_fee).toFixed(2) : '免运费'}
                </span>
            </div>
            <div style="display: flex; justify-content: flex-end; gap: 24px; padding-top: 10px; border-top: 1px solid rgba(0, 113, 168, 0.088);">
                <span style="font-weight: 600; color: var(--text-primary); font-size: 14px;">订单总额</span>
                <span style="font-family: var(--font-mono); font-size: 20px; font-weight: 900; color: var(--text-primary); text-shadow: 0 0 10px rgba(162, 28, 175, 0.2);">
                    ¥${parseFloat(orderData.total_amount).toFixed(2)}
                </span>
            </div>
        </div>
    `;

    // 根据状态控制编辑按钮显示
    const editBtn = document.getElementById('edit-items-btn');
    if (editBtn) {
        const canEdit = orderData.status === 'pending' || orderData.status === 'confirmed';
        editBtn.style.display = canEdit ? '' : 'none';
    }
}

// ========== 物流信息渲染 ==========

function renderShipment() {
    const container = document.getElementById('shipment-section');
    const sectionContainer = document.getElementById('shipment-section-container');
    if (!container || !sectionContainer || !orderData) return;

    const shipment = orderData.shipment;
    if (!shipment) {
        sectionContainer.style.display = 'none';
        return;
    }

    sectionContainer.style.display = '';
    const progress = shipment.progress || 0;
    const statusInfo = shipment.status_info || { color: '#6D28D9', label: '运输中', icon: '🚚' };

    // 最新一条轨迹
    const events = shipment.tracking_events || [];
    const latestEvent = events.length > 0
        ? events.slice().sort((a, b) => new Date(b.event_time) - new Date(a.event_time))[0]
        : null;

    container.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px;">
            <div>
                <div style="font-family: var(--font-mono); font-size: 16px; color: var(--text-primary); text-shadow: 0 0 6px rgba(0, 113, 168, 0.2); margin-bottom: 4px;">
                    ${escapeHtml(shipment.tracking_number || '--')}
                </div>
                <div style="font-size: 12px; color: var(--text-secondary);">
                    承运商: <span style="color: var(--text-primary);">${escapeHtml(shipment.carrier || '--')}</span>
                </div>
            </div>
            <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}20; text-shadow: 0 0 4px ${statusInfo.color};">
                ${statusInfo.icon || '📦'} ${statusInfo.label || '未知'}
            </span>
        </div>

        <!-- 进度条 -->
        <div style="position: relative; height: 6px; background: rgba(0, 113, 168, 0.065); margin-bottom: 12px; overflow: hidden; clip-path: polygon(0 0, 100% 0, 99% 100%, 1% 100%);">
            <div style="position: absolute; top: 0; left: 0; height: 100%; width: ${progress}%;
                 background: linear-gradient(90deg, ${statusInfo.color}, var(--neon-cyan));
                 box-shadow: 0 0 10px ${statusInfo.color};
                 transition: width 0.5s ease;">
                <div style="position: absolute; top: 0; right: 0; width: 20px; height: 100%;
                     background: linear-gradient(90deg, transparent, rgba(255,255,255,0.5), transparent);
                     animation: progressShine 1.5s infinite;"></div>
            </div>
        </div>

        <div style="display: flex; justify-content: space-between; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); margin-bottom: 12px;">
            <span>📤 发货: ${shipment.shipped_at ? formatShortDate(shipment.shipped_at) : '--'}</span>
            <span>🎯 预计: ${shipment.estimated_arrival ? formatShortDate(shipment.estimated_arrival) : '--'}</span>
            <span>✅ 签收: ${shipment.delivered_at ? formatShortDate(shipment.delivered_at) : '--'}</span>
        </div>

        <!-- 最新轨迹 -->
        ${latestEvent ? `
        <div style="padding: 10px 12px; background: rgba(139, 92, 246, 0.08); border-left: 2px solid #6D28D9; margin-bottom: 12px; border-radius: 0 4px 4px 0;">
            <div style="font-size: 11px; color: var(--text-muted); margin-bottom: 2px;">
                📍 ${escapeHtml(latestEvent.location || '')} · ${formatShortDate(latestEvent.event_time)}
            </div>
            <div style="font-size: 12px; color: var(--text-primary);">
                ${escapeHtml(latestEvent.description || '')}
            </div>
        </div>
        ` : ''}

        <button class="btn btn-sm btn-primary" style="width: 100%;" onclick="viewShipmentDetail()">
            📡 查看完整物流轨迹 →
        </button>
    `;
}

function viewShipmentDetail() {
    if (orderData && orderData.shipment) {
        // 跳转到物流跟踪页并带上运单ID，自动打开详情
        spaNavigate(`/shipments?shipment_id=${orderData.shipment.id}`);
    }
}

// ========== 备注渲染 ==========

async function ensureCaseForOrder() {
    if (!window.currentOrderId) return;
    try {
        const res = await api(`/api/orders/${window.currentOrderId}/case`, { method: 'POST' });
        showToast(res.created ? '结算单已创建，四流数据开始汇总' : '结算单已刷新', 'success');
        await loadAllData();
    } catch (e) {
        showToast(e.message || '生成结算单失败', 'error');
    }
}

function renderFourFlow() {
    const box = document.getElementById('four-flow-section');
    if (!box || !orderData) return;
    const c = orderData.business_case;
    const flows = orderData.fund_flows || [];
    if (!c) {
        box.innerHTML = `<div style="font-size:13px;color:var(--text-secondary);padding:6px 0;">
            该订单还没有业务结算单。点击下方按钮自动创建，创建后物流、资金、发票、合同会汇总到这里。
            <div style="margin-top:10px;">
                <button class="btn btn-sm btn-primary" onclick="ensureCaseForOrder()">🔗 一键生成结算单</button>
            </div>
        </div>`;
        return;
    }
    const pill = (label, color) => `<span style="display:inline-block;padding:2px 8px;border-radius:999px;background:${color}18;color:${color};font-size:11px;">${label}</span>`;
    const tags = (c.four_flow_items || []).map(i =>
        `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;margin:0 4px 4px 0;background:${i.done ? 'rgba(52,199,89,.14)' : 'rgba(142,142,147,.14)'};color:${i.done ? '#1B7F3B' : '#6C6C70'};">${i.icon}${i.label}</span>`
    ).join('');
    box.innerHTML = `
        <div class="payment-summary" style="grid-template-columns: repeat(4, 1fr); margin-bottom:10px;">
            <div><span>结算金额</span><strong>¥${parseFloat(c.total_amount || 0).toFixed(2)}</strong></div>
            <div><span>已开票</span><strong>¥${parseFloat(c.invoice_amount || 0).toFixed(2)}</strong></div>
            <div><span>资金流水</span><strong>¥${parseFloat(c.fund_amount || 0).toFixed(2)}</strong></div>
            <div><span>货物金额</span><strong>¥${parseFloat(c.goods_amount || 0).toFixed(2)}</strong></div>
        </div>
        <div class="payment-meta" style="margin-bottom:8px;">
            <span class="fund-mono">${escapeHtml(c.case_no)}</span>
            <span>${pill(c.status_label, c.status_color || '#6C6C70')}</span>
            <a href="/accounts" data-spa-link style="color:var(--accent);margin-left:auto;font-size:12px;">在资金账户中打开 →</a>
        </div>
        <div style="margin-bottom:10px;">${tags}</div>
        ${flows.length ? flows.slice(0, 6).map(f => `
            <div class="payment-item">
                <div class="payment-item-main">
                    <span style="font-size:12px;color:var(--text-primary);">${escapeHtml(f.fund_type_label)} · ${escapeHtml(f.from_company || f.payer_name || '—')} → ${escapeHtml(f.to_company || f.payee_name || '—')}</span>
                    <span class="payment-item-time">${String(f.flow_date || '').substring(0, 10)} · ${escapeHtml(f.status_label)}</span>
                </div>
                <strong class="fund-mono">${f.direction === 'in' ? '+' : (f.direction === 'out' ? '−' : '')}¥${parseFloat(f.amount || 0).toFixed(2)}</strong>
            </div>`).join('') : '<div class="payment-empty">还没有资金流水</div>'}
    `;
}

function renderNotes() {
    const container = document.getElementById('notes-section');
    if (!container || !orderData) return;

    const notes = orderData.notes || '';
    if (!notes.trim()) {
        container.innerHTML = `
            <div style="color: var(--text-muted); font-size: 13px; text-align: center; padding: 10px 0;">
                暂无备注
            </div>
        `;
    } else {
        container.innerHTML = `
            <div style="padding: 12px 16px; background: rgba(138, 109, 0, 0.043); border-left: 2px solid var(--neon-yellow); font-size: 13px; color: var(--text-primary); line-height: 1.6;">
                ${escapeHtml(notes)}
            </div>
        `;
    }
}

// ========== 客户信息渲染 ==========

function renderCustomerInfo() {
    const container = document.getElementById('customer-info-section');
    if (!container || !orderData) return;

    const customer = orderData.customer;
    if (!customer) {
        container.innerHTML = '<div style="color: var(--text-muted); font-size: 12px; text-align: center;">无客户信息</div>';
        return;
    }

    container.innerHTML = `
        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 14px; padding-bottom: 14px; border-bottom: 1px dashed rgba(0, 113, 168, 0.065);">
            <div class="avatar detail-avatar" style="width: 48px; height: 48px; font-size: 20px; background: ${getAvatarColor(customer.name)}; color: white; border-radius: 50%; display: flex; align-items: center; justify-content-center; font-weight: 600; flex-shrink: 0;">
                ${getInitials(customer.name)}
            </div>
            <div style="flex: 1; min-width: 0;">
                <div style="font-weight: 600; color: var(--text-primary); margin-bottom: 2px;">${escapeHtml(customer.name)}</div>
                <div style="font-size: 12px; color: var(--text-primary); font-family: var(--font-mono);">${escapeHtml(customer.title || '--')}</div>
            </div>
        </div>
        <ul class="info-list" style="font-size: 12px;">
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">公司</span>
                <span class="info-value">${escapeHtml(customer.company || '--')}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">电话</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary); font-size: 12px;">${escapeHtml(customer.phone || '--')}</span>
            </li>
            <li style="border-bottom: none;">
                <span class="info-label" style="width: 70px; font-size: 11px;">邮箱</span>
                <span class="info-value" style="font-size: 12px;">${escapeHtml(customer.email || '--')}</span>
            </li>
        </ul>
        <button class="btn btn-sm btn-primary" style="width: 100%; margin-top: 14px;" onclick="viewCustomerDetail()">
            👁️ 查看客户详情
        </button>
    `;
}

function viewCustomerDetail() {
    if (orderData && orderData.customer_id) {
        spaNavigate(`/customers/${orderData.customer_id}`);
    }
}

// ========== 订单金额渲染 ==========

function renderAmount() {
    const container = document.getElementById('amount-section');
    if (!container || !orderData) return;

    container.innerHTML = `
        <div style="margin-bottom: 16px; padding-bottom: 16px; border-bottom: 1px dashed rgba(0, 113, 168, 0.065);">
            <div style="font-family: var(--font-display); font-size: 10px; color: var(--text-muted); letter-spacing: 1px; text-transform: uppercase; margin-bottom: 8px;">订单总额</div>
            <div style="font-family: var(--font-mono); font-size: 28px; font-weight: 900; color: var(--text-primary); text-shadow: 0 0 12px rgba(162, 28, 175, 0.2);">
                ¥${parseFloat(orderData.total_amount).toFixed(2)}
            </div>
        </div>
        <ul class="info-list" style="font-size: 12px;">
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">商品小计</span>
                <span class="info-value" style="font-family: var(--font-mono);">¥${parseFloat(orderData.subtotal).toFixed(2)}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">折扣</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">-¥${parseFloat(orderData.discount).toFixed(2)}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">运费</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">+¥${parseFloat(orderData.shipping_fee).toFixed(2)}</span>
            </li>
            <li style="border-bottom: none;">
                <span class="info-label" style="width: 70px; font-size: 11px;">商品件数</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">${orderData.item_count || 0} 件</span>
            </li>
        </ul>
    `;
}

// ========== 订单信息渲染 ==========

function renderOrderInfo() {
    const container = document.getElementById('order-info-section');
    if (!container || !orderData) return;

    container.innerHTML = `
        <ul class="info-list" style="font-size: 12px;">
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">订单ID</span>
                <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">#${orderData.id}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">下单时间</span>
                <span class="info-value" style="font-family: var(--font-mono); font-size: 11px;">${formatDateTime(orderData.order_date)}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">更新时间</span>
                <span class="info-value" style="font-family: var(--font-mono); font-size: 11px;">${formatDateTime(orderData.updated_at)}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">归属销售</span>
                <span class="info-value" style="font-size: 11px;">${orderData.owner_name ? escapeHtml(orderData.owner_name) : '<span style="color: var(--text-muted);">未分配</span>'}</span>
            </li>
            <li>
                <span class="info-label" style="width: 70px; font-size: 11px;">关联合同</span>
                <span class="info-value" style="font-size: 11px;">${orderContract
                    ? `<a href="javascript:void(0)" onclick="openOrderContract()" style="color: var(--accent); text-decoration: none; font-family: var(--font-mono);">${escapeHtml(orderContract.contract_no)}</a>`
                    : (orderData.status === 'completed'
                        ? `<a href="javascript:void(0)" onclick="generateOrderContract()" style="color: var(--accent); text-decoration: none;">未生成，点此生成</a>`
                        : '<span style="color: var(--text-muted);">订单完成后自动生成</span>')}</span>
            </li>
            <li style="border-bottom: none;">
                <span class="info-label" style="width: 70px; font-size: 11px;">订单状态</span>
                <span class="info-value" style="font-family: var(--font-mono); font-size: 11px; text-transform: uppercase;">${orderData.status}</span>
            </li>
        </ul>
    `;
}

// ========== 底部操作按钮 ==========

function renderBottomActions() {
    const container = document.getElementById('bottom-actions');
    if (!container || !orderData) return;

    const normalStatuses = allStatuses.filter(s => s.step >= 0);
    const currentIdx = normalStatuses.findIndex(s => s.key === orderData.status);
    const canAdvance = currentIdx >= 0 && currentIdx < normalStatuses.length - 1;
    const canCancel = orderData.status === 'pending' || orderData.status === 'confirmed';

    let buttonsHTML = '';

    if (canAdvance) {
        const nextStatus = normalStatuses[currentIdx + 1];
        buttonsHTML += `
            <button class="btn btn-primary btn-lg" onclick="advanceOrder()">
                ⏭️ 推进到 ${nextStatus.icon} ${nextStatus.label}
            </button>
        `;
    }

    if (canCancel) {
        buttonsHTML += `
            <button class="btn btn-lg" onclick="cancelOrder()" style="border-color: #D70015; color: #D70015;">
                ❌ 取消订单
            </button>
        `;
    }

    container.innerHTML = buttonsHTML;
}

function updateActionButtons() {
    if (!orderData) return;

    const normalStatuses = allStatuses.filter(s => s.step >= 0);
    const currentIdx = normalStatuses.findIndex(s => s.key === orderData.status);
    const canAdvance = currentIdx >= 0 && currentIdx < normalStatuses.length - 1;
    const canCancel = orderData.status === 'pending' || orderData.status === 'confirmed';

    // 顶部推进按钮
    const advanceBtnTop = document.getElementById('advance-btn-top');
    const advanceBtnHeader = document.getElementById('advance-btn-header');
    if (advanceBtnTop) advanceBtnTop.style.display = canAdvance ? '' : 'none';
    if (advanceBtnHeader) advanceBtnHeader.style.display = canAdvance ? '' : 'none';

    // 取消按钮
    const cancelBtnHeader = document.getElementById('cancel-btn-header');
    if (cancelBtnHeader) cancelBtnHeader.style.display = canCancel ? '' : 'none';

    // 更新推进按钮文字
    if (canAdvance) {
        const nextStatus = normalStatuses[currentIdx + 1];
        if (advanceBtnTop) advanceBtnTop.textContent = `⏭️ 推进到 ${nextStatus.icon} ${nextStatus.label}`;
        if (advanceBtnHeader) advanceBtnHeader.textContent = `⏭️ 推进到 ${nextStatus.icon} ${nextStatus.label}`;
    }
}

// ========== 推进订单状态 ==========

function advanceOrder() {
    if (!orderData) return;

    // 待确认 → 已确认：直接推进
    if (orderData.status === 'pending') {
        confirmAdvance();
        return;
    }

    // 已确认 → 已发货：弹出确认框（填写快递单号、快递公司）
    if (orderData.status === 'confirmed') {
        openShipConfirmModal();
        return;
    }

    // 已发货 → 已完成：确认签收
    if (orderData.status === 'shipped') {
        openCompleteConfirmModal();
        return;
    }
}

async function confirmAdvance() {
    try {
        const updated = await api(`/api/orders/${orderData.id}/advance`, { method: 'POST' });
        orderData = updated;
        renderAll();
        showToast('订单状态已推进', 'success');
    } catch (err) {
        // API 函数已经 showToast 了
    }
}

// 发货确认弹窗
function openShipConfirmModal() {
    const content = `
        <div class="form-group">
            <label class="form-label">物流单号</label>
            <input type="text" class="form-input" id="ship-tracking-input" placeholder="留空自动生成">
        </div>
        <div class="form-group">
            <label class="form-label">快递公司</label>
            <input type="text" class="form-input" id="ship-carrier-input" placeholder="如：顺丰、京东物流" value="系统发货">
        </div>
        <div style="padding: 10px 14px; background: rgba(0, 113, 168, 0.043); border: 1px solid rgba(0, 113, 168, 0.088); font-size: 12px; color: var(--text-secondary); line-height: 1.6;">
            <div style="color: var(--text-primary); margin-bottom: 4px;">⚠️ 发货后将自动：</div>
            <div>• 生成物流运单</div>
            <div>• 扣减产品库存</div>
            <div>• 生成库存变动记录</div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="confirmShipAdvance()">🚀 确认发货</button>
    `;

    openModal('确认发货', content, footer);

    setTimeout(() => {
        const input = document.getElementById('ship-tracking-input');
        if (input) input.focus();
    }, 100);
}

async function confirmShipAdvance() {
    const trackingNumber = document.getElementById('ship-tracking-input').value.trim();
    const carrier = document.getElementById('ship-carrier-input').value.trim();

    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        const body = {};
        if (trackingNumber) body.tracking_number = trackingNumber;
        if (carrier) body.carrier = carrier;

        const updated = await api(`/api/orders/${orderData.id}/advance`, {
            method: 'POST',
            body: body
        });
        orderData = updated;
        closeModal();
        renderAll();
        showToast('已发货，物流单已生成', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '🚀 确认发货';
    }
}

// 完成确认弹窗
function openCompleteConfirmModal() {
    const content = `
        <div style="text-align: center; padding: 20px 0;">
            <div style="font-size: 48px; margin-bottom: 16px;">🎉</div>
            <div style="font-size: 16px; color: var(--text-primary); margin-bottom: 8px;">确认订单已完成？</div>
            <div style="font-size: 13px; color: var(--text-secondary);">
                订单号: <span style="color: var(--text-primary); font-family: var(--font-mono);">${escapeHtml(orderData.order_no)}</span>
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); margin-top: 4px;">
                金额: <span style="color: var(--text-primary); font-family: var(--font-mono);">¥${parseFloat(orderData.total_amount).toFixed(2)}</span>
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="confirmCompleteAdvance()">✅ 确认签收</button>
    `;

    openModal('确认完成', content, footer);
}

async function confirmCompleteAdvance() {
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        const updated = await api(`/api/orders/${orderData.id}/advance`, { method: 'POST' });
        orderData = updated;
        orderContract = updated.contract || null;
        if (!orderContract && updated.contract_id) {
            orderContract = await api(`/api/contracts/${updated.contract_id}`).catch(() => null);
        }
        closeModal();
        renderAll();
        showToast(orderContract ? `订单已完成，已生成合同 ${orderContract.contract_no}` : '订单已完成', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '✅ 确认签收';
    }
}

// ========== 关联合同 ==========

async function generateOrderContract() {
    if (!orderData) return;
    try {
        const contract = await api(`/api/orders/${orderData.id}/contract`, { method: 'POST' });
        orderContract = contract;
        orderData.contract_id = contract.id;
        renderAll();
        showToast(`已生成合同 ${contract.contract_no}`, 'success');
    } catch (e) {
        // api() 已提示错误
    }
}

function openOrderContract() {
    if (orderContract && window.spaNavigate) {
        spaNavigate(`/contracts/${orderContract.id}`);
    }
}

// ========== 取消订单 ==========

function cancelOrder() {
    if (!orderData) return;

    const content = `
        <div style="text-align: center; padding: 20px 0;">
            <div style="font-size: 48px; margin-bottom: 16px;">❌</div>
            <div style="font-size: 16px; color: var(--text-primary); margin-bottom: 8px;">确认取消此订单？</div>
            <div style="font-size: 13px; color: var(--text-secondary);">
                订单号: <span style="color: var(--text-primary); font-family: var(--font-mono);">${escapeHtml(orderData.order_no)}</span>
            </div>
            <div style="margin-top: 12px; padding: 10px 14px; background: rgba(239,68,68,0.05); border: 1px solid rgba(239,68,68,0.2); font-size: 12px; color: #f87171; text-align: left;">
                ⚠️ 取消后订单将无法恢复，但已发货的物流单不受影响。
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">再想想</button>
        <button class="btn" style="border-color: #D70015; color: #D70015;" onclick="confirmCancelOrder()">确认取消</button>
    `;

    openModal('取消订单', content, footer);
}

async function confirmCancelOrder() {
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        const updated = await api(`/api/orders/${orderData.id}/cancel`, { method: 'POST' });
        orderData = updated;
        closeModal();
        renderAll();
        showToast('订单已取消', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '确认取消';
    }
}

// ========== 删除订单 ==========

function deleteOrder() {
    if (!orderData) return;

    const content = `
        <div style="text-align: center; padding: 20px 0;">
            <div style="font-size: 48px; margin-bottom: 16px;">🗑️</div>
            <div style="font-size: 16px; color: var(--text-primary); margin-bottom: 8px;">确认删除此订单？</div>
            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 12px;">
                订单号: <span style="color: var(--text-primary); font-family: var(--font-mono);">${escapeHtml(orderData.order_no)}</span>
            </div>
            <div style="padding: 10px 14px; background: rgba(239,68,68,0.05); border: 1px solid rgba(239,68,68,0.2); font-size: 12px; color: #f87171; text-align: left; line-height: 1.6;">
                ⚠️ 此操作不可恢复！<br>
                删除后订单记录将永久消失。
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn" style="border-color: #D70015; color: #D70015;" onclick="confirmDeleteOrder()">确认删除</button>
    `;

    openModal('删除订单', content, footer);
}

async function confirmDeleteOrder() {
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        await api(`/api/orders/${orderData.id}`, { method: 'DELETE' });
        closeModal();
        showToast('订单已删除', 'success');
        // 返回列表页
        setTimeout(() => {
            spaNavigate('/orders');
        }, 800);
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '确认删除';
    }
}

// ========== 编辑收货信息 ==========

function openShippingEditModal() {
    if (!orderData) return;

    const content = `
        <div class="form-group">
            <label class="form-label">联系人</label>
            <input type="text" class="form-input" id="edit-contact-name" value="${escapeHtml(orderData.contact_name || '')}">
        </div>
        <div class="form-group">
            <label class="form-label">联系电话</label>
            <input type="text" class="form-input" id="edit-contact-phone" value="${escapeHtml(orderData.contact_phone || '')}">
        </div>
        <div class="form-group">
            <label class="form-label">收货地址</label>
            <textarea class="form-textarea" id="edit-shipping-address" rows="2">${escapeHtml(orderData.shipping_address || '')}</textarea>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveShippingEdit()">保存</button>
    `;

    openModal('编辑收货信息', content, footer);
}

async function saveShippingEdit() {
    const contactName = document.getElementById('edit-contact-name').value.trim();
    const contactPhone = document.getElementById('edit-contact-phone').value.trim();
    const shippingAddress = document.getElementById('edit-shipping-address').value.trim();

    if (!contactName) {
        showToast('请输入联系人', 'error');
        return;
    }

    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 保存中...';

    try {
        const updated = await api(`/api/orders/${orderData.id}`, {
            method: 'PUT',
            body: {
                contact_name: contactName,
                contact_phone: contactPhone,
                shipping_address: shippingAddress,
            }
        });
        orderData = updated;
        closeModal();
        renderShippingInfo();
        renderHeader();
        showToast('收货信息已更新', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '保存';
    }
}

// ========== 编辑商品明细 ==========

function openItemsEditModal() {
    if (!orderData) return;

    const items = orderData.items || [];

    const itemsRows = items.map((item, idx) => `
        <tr data-idx="${idx}" data-unit-price="${item.unit_price}">
            <td style="padding: 6px; width: 45%;">
                <select class="form-select edit-item-product" style="font-size: 14px;" onchange="updateItemSubtotal(this)">
                    <option value="${item.product_id}" data-price="${item.unit_price}" selected>${escapeHtml(item.product_name || '选择产品')}</option>
                </select>
            </td>
            <td style="padding: 6px; width: 20%;">
                <input type="number" class="form-input edit-item-qty" value="${item.quantity}" min="1" style="font-size: 14px; padding: 10px 8px; text-align: center;" onchange="updateItemSubtotal(this)">
            </td>
            <td style="padding: 6px; width: 20%; text-align: right; font-family: var(--font-mono); color: var(--text-primary); font-size: 14px;">
                <span class="edit-item-price">¥${parseFloat(item.unit_price).toFixed(2)}</span>
            </td>
            <td style="padding: 6px; width: 15%;">
                <button class="btn btn-sm" onclick="removeEditItem(this)" style="border-color: #D70015; color: #D70015; padding: 7px 12px; font-size: 13px;">删除</button>
            </td>
        </tr>
    `).join('');

    const content = `
        <div style="max-height: 400px; overflow-y: auto;">
            <table style="width: 100%;" id="edit-items-table">
                <thead>
                    <tr style="border-bottom: 1px solid rgba(0, 113, 168, 0.11);">
                        <th style="padding: 8px; text-align: left; font-size: 12px; color: var(--text-secondary); letter-spacing: 1px;">产品</th>
                        <th style="padding: 8px; text-align: center; font-size: 12px; color: var(--text-secondary); letter-spacing: 1px;">数量</th>
                        <th style="padding: 8px; text-align: right; font-size: 12px; color: var(--text-secondary); letter-spacing: 1px;">单价</th>
                        <th style="padding: 8px; width: 60px;"></th>
                    </tr>
                </thead>
                <tbody id="edit-items-body">
                    ${itemsRows}
                </tbody>
            </table>
        </div>
        <div style="margin-top: 12px; display: flex; justify-content: space-between; align-items: center;">
            <button class="btn btn-sm" onclick="addEditItem()" style="border-color: var(--text-primary); color: var(--text-primary);">+ 添加商品</button>
            <div style="font-size: 13px; color: var(--text-secondary);">
                合计: <span id="edit-total-amount" style="font-family: var(--font-mono); color: var(--text-primary); font-weight: 600;">¥${parseFloat(orderData.total_amount).toFixed(2)}</span>
            </div>
        </div>
        <div style="margin-top: 12px; padding-top: 12px; border-top: 1px dashed rgba(0, 113, 168, 0.065);">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">折扣金额</label>
                    <input type="number" class="form-input" id="edit-discount" value="${orderData.discount || 0}" step="0.01" min="0" oninput="recalcEditTotal()">
                </div>
                <div class="form-group">
                    <label class="form-label">运费</label>
                    <input type="number" class="form-input" id="edit-shipping-fee" value="${orderData.shipping_fee || 0}" step="0.01" min="0" oninput="recalcEditTotal()">
                </div>
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveItemsEdit()">保存</button>
    `;

    openModal('编辑商品明细', content, footer, { width: 720 });

    // 商品选择改为服务端搜索 + 分页，避免只加载前 100 个商品
    document.querySelectorAll('#edit-items-body .edit-item-product').forEach(sel => {
        EntityPicker.attach(sel, 'product');
    });
}

function addEditItem() {
    const tbody = document.getElementById('edit-items-body');
    if (!tbody) return;

    const tr = document.createElement('tr');
    tr.dataset.unitPrice = '0';
    tr.innerHTML = `
        <td style="padding: 6px; width: 45%;">
            <select class="form-select edit-item-product" style="font-size: 14px;" onchange="updateItemSubtotal(this)">
                <option value="">搜索并选择商品</option>
            </select>
        </td>
        <td style="padding: 6px; width: 20%;">
            <input type="number" class="form-input edit-item-qty" value="1" min="1" style="font-size: 14px; padding: 10px 8px; text-align: center;" onchange="updateItemSubtotal(this)">
        </td>
        <td style="padding: 6px; width: 20%; text-align: right; font-family: var(--font-mono); color: var(--text-primary); font-size: 14px;">
            <span class="edit-item-price">¥0.00</span>
        </td>
        <td style="padding: 6px; width: 15%;">
            <button class="btn btn-sm" onclick="removeEditItem(this)" style="border-color: #D70015; color: #D70015; padding: 7px 12px; font-size: 13px;">删除</button>
        </td>
    `;
    tbody.appendChild(tr);
    EntityPicker.attach(tr.querySelector('.edit-item-product'), 'product');
    recalcEditTotal();
}

function removeEditItem(btn) {
    const tr = btn.closest('tr');
    if (tr) {
        tr.remove();
        recalcEditTotal();
    }
}

function updateItemSubtotal(el) {
    const tr = el.closest('tr');
    if (!tr) return;

    const priceSpan = tr.querySelector('.edit-item-price');
    if (!priceSpan) return;

    // 只有切换产品时才更新单价；改数量保留原成交价，不能覆盖成目录价
    if (el.classList.contains('edit-item-product')) {
        const selectedOption = el.options[el.selectedIndex];
        const price = selectedOption && selectedOption.dataset.price ? parseFloat(selectedOption.dataset.price) : 0;
        tr.dataset.unitPrice = price;
        priceSpan.textContent = `¥${price.toFixed(2)}`;
    }
    recalcEditTotal();
}

function recalcEditTotal() {
    const tbody = document.getElementById('edit-items-body');
    const totalEl = document.getElementById('edit-total-amount');
    const discountEl = document.getElementById('edit-discount');
    const shippingEl = document.getElementById('edit-shipping-fee');

    if (!tbody || !totalEl) return;

    let subtotal = 0;
    tbody.querySelectorAll('tr').forEach(tr => {
        const unitPrice = parseFloat(tr.dataset.unitPrice) || 0;
        const qtyInput = tr.querySelector('.edit-item-qty');
        const qty = parseInt(qtyInput ? qtyInput.value : 1) || 1;
        subtotal += unitPrice * qty;
    });

    const discount = parseFloat(discountEl ? discountEl.value : 0) || 0;
    const shipping = parseFloat(shippingEl ? shippingEl.value : 0) || 0;
    const total = Math.max(0, subtotal - discount + shipping);

    totalEl.textContent = `¥${total.toFixed(2)}`;
}

async function saveItemsEdit() {
    const tbody = document.getElementById('edit-items-body');
    if (!tbody) return;

    const items = [];
    const rows = tbody.querySelectorAll('tr');

    for (const tr of rows) {
        const productSelect = tr.querySelector('.edit-item-product');
        const qtyInput = tr.querySelector('.edit-item-qty');
        const productId = parseInt(productSelect.value);
        const quantity = parseInt(qtyInput.value) || 1;

        if (!productId) {
            showToast('请选择所有行的产品', 'error');
            return;
        }

        const unitPrice = parseFloat(tr.dataset.unitPrice) || 0;

        items.push({
            product_id: productId,
            quantity: quantity,
            unit_price: unitPrice,
        });
    }

    if (items.length === 0) {
        showToast('至少需要一个商品', 'error');
        return;
    }

    const discount = parseFloat(document.getElementById('edit-discount').value) || 0;
    const shippingFee = parseFloat(document.getElementById('edit-shipping-fee').value) || 0;

    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 保存中...';

    try {
        const updated = await api(`/api/orders/${orderData.id}`, {
            method: 'PUT',
            body: {
                items: items,
                discount: discount,
                shipping_fee: shippingFee,
            }
        });
        orderData = updated;
        closeModal();
        renderItems();
        renderAmount();
        showToast('商品明细已更新', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '保存';
    }
}

// ========== 编辑备注 ==========

function openNotesEditModal() {
    if (!orderData) return;

    const content = `
        <div class="form-group">
            <label class="form-label">订单备注</label>
            <textarea class="form-textarea" id="edit-notes-input" rows="4" placeholder="输入订单备注...">${escapeHtml(orderData.notes || '')}</textarea>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveNotesEdit()">保存</button>
    `;

    openModal('编辑备注', content, footer);
}

async function saveNotesEdit() {
    const notes = document.getElementById('edit-notes-input').value.trim();

    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 保存中...';

    try {
        const updated = await api(`/api/orders/${orderData.id}`, {
            method: 'PUT',
            body: { notes: notes }
        });
        orderData = updated;
        closeModal();
        renderNotes();
        showToast('备注已更新', 'success');
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '保存';
    }
}

// ========== 返回列表 ==========

function goBack() {
    spaNavigate('/orders');
}

// ========== 工具函数 ==========

function formatDateTime(isoStr) {
    if (!isoStr) return '--';
    const d = new Date(isoStr);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatShortDate(isoStr) {
    if (!isoStr) return '--';
    const d = new Date(isoStr);
    const pad = n => String(n).padStart(2, '0');
    return `${pad(d.getMonth()+1)}/${pad(d.getDate())}`;
}

// 添加 CSS 动画
const style = document.createElement('style');
style.textContent = `
    @keyframes progressShine {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(400%); }
    }
    @keyframes pulseGlow {
        0%, 100% { box-shadow: 0 0 15px currentColor, 0 0 30px currentColor; opacity: 1; }
        50% { box-shadow: 0 0 25px currentColor, 0 0 50px currentColor; opacity: 0.8; }
    }
    .detail-header::after {
        content: 'ORDER DETAIL v2.077' !important;
    }

    /* ========== 详情页大印章 ========== */
    .stamp-big-complete {
        position: absolute;
        top: 50%;
        right: 180px;
        transform: translateY(-50%) rotate(-12deg);
        width: 150px;
        height: 150px;
        z-index: 0;
        opacity: 0.85;
        pointer-events: none;
        animation: bigStampAppear 0.6s cubic-bezier(0.34, 1.56, 0.64, 1) 0.3s both;
    }
    .stamp-big-complete .stamp-big-inner {
        width: 100%;
        height: 100%;
        border: 4px solid #1B7F3B;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(27, 127, 59, 0.074) 0%, rgba(27, 127, 59, 0.034) 65%, transparent 100%);
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        box-shadow:
            0 0 20px rgba(27, 127, 59, 0.177),
            0 0 45px rgba(27, 127, 59, 0.088),
            inset 0 0 20px rgba(27, 127, 59, 0.056);
        position: relative;
    }
    .stamp-big-complete .stamp-big-inner::before {
        content: '';
        position: absolute;
        top: 6px;
        left: 6px;
        right: 6px;
        bottom: 6px;
        border: 1px dashed rgba(27, 127, 59, 0.177);
        border-radius: 50%;
    }
    .stamp-big-complete .stamp-big-inner::after {
        content: '';
        position: absolute;
        top: -3px;
        left: -3px;
        right: -3px;
        bottom: -3px;
        border: 1px solid rgba(27, 127, 59, 0.133);
        border-radius: 50%;
    }
    .stamp-big-main {
        font-family: var(--font-display);
        font-size: 24px;
        font-weight: 900;
        color: #1B7F3B;
        text-shadow: 0 0 8px #1B7F3B, 0 0 16px rgba(27, 127, 59, 0.22);
        letter-spacing: 3px;
        line-height: 1.1;
    }
    .stamp-big-sub {
        font-family: var(--font-mono);
        font-size: 11px;
        color: rgba(27, 127, 59, 0.22);
        text-shadow: 0 0 4px rgba(27, 127, 59, 0.155);
        letter-spacing: 2px;
        margin-top: 4px;
    }
    .stamp-big-rank {
        position: absolute;
        bottom: 22px;
        right: 22px;
        font-family: var(--font-display);
        font-size: 14px;
        font-weight: 900;
        color: #ffd700;
        text-shadow: 0 0 6px #ffd700, 0 0 14px rgba(255,215,0,0.5);
        transform: rotate(10deg);
        letter-spacing: 1px;
    }
    .stamp-big-date {
        position: absolute;
        bottom: 10px;
        left: 50%;
        transform: translateX(-50%);
        font-family: var(--font-mono);
        font-size: 9px;
        color: rgba(27, 127, 59, 0.22);
        letter-spacing: 0.5px;
    }

    /* 已取消大印章 */
    .stamp-big-cancelled {
        position: absolute;
        top: 50%;
        right: 180px;
        transform: translateY(-50%) rotate(-10deg);
        width: 170px;
        height: 60px;
        z-index: 0;
        opacity: 0.85;
        pointer-events: none;
        animation: bigStampAppear 0.6s cubic-bezier(0.34, 1.56, 0.64, 1) 0.3s both;
    }
    .stamp-big-cancelled .stamp-big-cancel-inner {
        width: 100%;
        height: 100%;
        border: 3px solid #D70015;
        border-radius: 6px;
        background: rgba(239,68,68,0.08);
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        box-shadow: 0 0 18px rgba(239,68,68,0.25);
        position: relative;
    }
    .stamp-big-cancelled .stamp-big-cancel-inner::before {
        content: '';
        position: absolute;
        top: 4px;
        left: 4px;
        right: 4px;
        bottom: 4px;
        border: 1px dashed rgba(239,68,68,0.35);
        border-radius: 3px;
    }
    .stamp-big-main-cancel {
        font-family: var(--font-display);
        font-size: 22px;
        font-weight: 900;
        color: #D70015;
        text-shadow: 0 0 8px rgba(239,68,68,0.5);
        letter-spacing: 3px;
        line-height: 1;
    }
    .stamp-big-sub-cancel {
        font-family: var(--font-mono);
        font-size: 10px;
        color: rgba(239,68,68,0.6);
        letter-spacing: 2px;
        margin-top: 5px;
    }

    @keyframes bigStampAppear {
        0% {
            opacity: 0;
            transform: translateY(-50%) scale(2.5) rotate(-25deg);
        }
        55% {
            opacity: 1;
            transform: translateY(-50%) scale(0.88) rotate(-8deg);
        }
        100% {
            opacity: 0.85;
            transform: translateY(-50%) scale(1) rotate(-12deg);
        }
    }
`;
document.head.appendChild(style);

// ========== 收款 ==========

function payMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function renderPayment() {
    const box = document.getElementById('payment-section');
    if (!box || !paymentData) return;

    const o = paymentData.order || {};
    const total = Number(o.total_amount || 0);
    const received = Number(o.received_amount || 0);
    const rest = Math.max(0, Math.round((total - received) * 100) / 100);
    const pct = total > 0 ? Math.min(100, Math.round(received / total * 100)) : 0;
    const status = o.payment_status_info || { label: '未收款', color: '#D70015', icon: '🔴' };
    const overdue = Number(o.overdue_days || 0);
    const dueText = o.due_date ? `账期至 ${String(o.due_date).substring(0, 10)}` : '未设账期';
    const canPay = total > 0 && rest > 0.01;

    const list = (paymentData.payments || []).map(p => `
        <div class="payment-item">
            <div class="payment-item-main">
                <span class="payment-item-amount" style="${p.direction === 'out' ? 'color: var(--red-ink);' : ''}">
                    ${p.direction === 'out' ? '-¥' : '+¥'}${payMoney(p.amount)}
                </span>
                ${p.direction === 'out' ? '<span class="payment-badge" style="color: var(--red-ink); border-color: currentColor;">退款</span>' : ''}
                <span class="payment-item-method">${p.method_info ? p.method_info.icon + ' ' + p.method_info.label : p.method}</span>
                <span class="payment-item-time">${String(p.paid_at || '').replace('T', ' ').substring(0, 16)}</span>
                ${p.note ? `<span class="payment-item-note">${escapeHtml(p.note)}</span>` : ''}
            </div>
            <button class="btn btn-xs" onclick="deletePayment(${p.id})" title="撤销这笔收款">撤销</button>
        </div>
    `).join('') || '<div class="payment-empty">还没有收款记录</div>';

    box.innerHTML = `
        <div class="payment-summary">
            <div><span>订单金额</span><strong>¥${payMoney(total)}</strong></div>
            <div><span>已收</span><strong style="color: var(--text-primary);">¥${payMoney(received)}</strong></div>
            <div><span>未收</span><strong style="color: ${rest > 0 ? '#D70015' : 'var(--text-muted)'};">¥${payMoney(rest)}</strong></div>
            <div>
                <span>状态</span>
                <strong style="color: ${status.color};">${status.icon} ${status.label}</strong>
            </div>
        </div>
        <div class="payment-bar"><div style="width: ${pct}%; background: ${rest > 0 ? '#8A6D00' : '#1B7F3B'};"></div></div>
        <div class="payment-meta">
            <span>${dueText}
                <button class="btn btn-xs" style="margin-left: 8px;" onclick="openDueDateModal()">改账期</button>
            </span>
            ${overdue > 0 ? `<span style="color: var(--red-ink);">⚠️ 已逾期 ${overdue} 天</span>` : ''}
        </div>
        ${canPay ? '' : '<div class="payment-meta" style="color: var(--text-primary);">✅ 已收清，无需再收款</div>'}
        <div class="payment-list">${list}</div>
    `;

    const btn = document.getElementById('add-payment-btn');
    if (btn) btn.disabled = !canPay;
}

function openRefundModal() {
    if (!paymentData) return;
    const o = paymentData.order || {};
    const received = Number(o.received_amount || 0);
    if (received <= 0.01) {
        showToast('该订单没有已收金额，无法退款', 'info');
        return;
    }
    document.getElementById('refund-amount').value = '';
    document.getElementById('refund-amount').max = received;
    document.getElementById('refund-note').value = '';
    document.getElementById('refund-hint').textContent = `已收 ¥${payMoney(received)}，退款会冲减已收金额与营收`;
    const sel = document.getElementById('refund-method');
    sel.innerHTML = allPaymentMethods
        .filter(m => m.key !== 'prepaid')
        .map(m => `<option value="${m.key}">${m.icon} ${m.label}</option>`).join('');
    renderRefundItems();
    document.getElementById('refund-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('refund-amount').focus(), 50);
}

function renderRefundItems() {
    const box = document.getElementById('refund-items-list');
    if (!box) return;
    const items = (orderData && orderData.items) || [];
    const returns = (paymentData && paymentData.returns) || [];

    if (!items.length) {
        box.innerHTML = '<div style="color: var(--text-muted); font-size: 12px;">该订单没有商品明细</div>';
        return;
    }

    box.onchange = (e) => {
        if (e.target.classList.contains('refund-item-check')) {
            const pid = e.target.dataset.pid;
            const input = box.querySelector(`.refund-item-qty[data-pid="${pid}"]`);
            if (input && e.target.checked && parseInt(input.value || 0) === 0) {
                input.value = 1;
            }
        }
    };

    box.innerHTML = items.map(it => {
        const returned = returns
            .filter(r => r.product_id === it.product_id)
            .reduce((sum, r) => sum + (r.quantity || 0), 0);
        const remain = (it.quantity || 0) - returned;
        return `
            <div class="refund-item-row">
                <label style="display: flex; align-items: center; gap: 8px; flex: 1; cursor: ${remain > 0 ? 'pointer' : 'not-allowed'};">
                    <input type="checkbox" class="refund-item-check" data-pid="${it.product_id}" ${remain > 0 ? '' : 'disabled'}>
                    <span>${escapeHtml(it.product_name)}</span>
                </label>
                <span class="refund-item-meta">已购 ${it.quantity}${returned ? ` · 已退 ${returned}` : ''} · 可退 ${remain}</span>
                <input type="number" class="form-input refund-item-qty" data-pid="${it.product_id}"
                       min="0" max="${remain}" value="0" style="width: 70px;" ${remain > 0 ? '' : 'disabled'}>
            </div>
        `;
    }).join('');
}

function closeRefundModal() {
    document.getElementById('refund-modal').classList.add('hidden');
}

async function submitRefund() {
    const amount = parseFloat(document.getElementById('refund-amount').value || 0) || 0;
    if (amount <= 0) { showToast('请输入退款金额', 'error'); return; }

    const items = [];
    document.querySelectorAll('.refund-item-check:checked').forEach(cb => {
        const pid = parseInt(cb.dataset.pid);
        const qtyInput = document.querySelector(`.refund-item-qty[data-pid="${pid}"]`);
        const qty = parseInt(qtyInput?.value || 0);
        if (qty > 0) items.push({ product_id: pid, quantity: qty });
    });

    const btn = document.getElementById('refund-submit-btn');
    btn.disabled = true;
    btn.textContent = '提交中...';
    try {
        const res = await api(`/api/orders/${currentOrderId}/refunds`, {
            method: 'POST',
            body: {
                amount,
                method: document.getElementById('refund-method').value,
                note: document.getElementById('refund-note').value.trim(),
                items,
            },
        });
        showToast(res.message || '退款已登记', 'success');
        closeRefundModal();
        await refreshPayments();
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '确认退款';
    }
}

function openDueDateModal() {
    const o = (paymentData && paymentData.order) || {};
    const input = document.getElementById('due-date-input');
    input.value = o.due_date ? String(o.due_date).substring(0, 10) : '';
    document.getElementById('due-date-modal').classList.remove('hidden');
}

function closeDueDateModal() {
    document.getElementById('due-date-modal').classList.add('hidden');
}

async function saveDueDate() {
    const value = document.getElementById('due-date-input').value;
    try {
        const res = await api(`/api/orders/${currentOrderId}/due-date`, {
            method: 'PUT',
            body: { due_date: value || null },
        });
        showToast(res.message || '已更新', 'success');
        closeDueDateModal();
        await refreshPayments();
    } catch (e) {}
}

function openPaymentModal() {
    if (!paymentData) return;
    const o = paymentData.order || {};
    const rest = Math.max(0, Math.round(((o.total_amount || 0) - (o.received_amount || 0)) * 100) / 100);
    if (rest <= 0.01) {
        showToast('该订单已收清', 'info');
        return;
    }
    document.getElementById('payment-amount').value = rest;
    document.getElementById('payment-remain-hint').textContent = `未收金额：¥${payMoney(rest)}`;
    document.getElementById('payment-note').value = '';
    document.getElementById('payment-time').value = localDateTimeValue();

    const sel = document.getElementById('payment-method');
    sel.innerHTML = allPaymentMethods
        .filter(m => m.key !== 'prepaid')
        .map(m => `<option value="${m.key}">${m.icon} ${m.label}</option>`).join('');

    document.getElementById('payment-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('payment-amount').select(), 50);
}

function closePaymentModal() {
    document.getElementById('payment-modal').classList.add('hidden');
}

async function submitPayment() {
    const amount = parseFloat(document.getElementById('payment-amount').value || 0) || 0;
    if (amount <= 0) { showToast('请输入收款金额', 'error'); return; }

    const btn = document.getElementById('payment-submit-btn');
    btn.disabled = true;
    btn.textContent = '提交中...';
    try {
        const res = await api(`/api/orders/${currentOrderId}/payments`, {
            method: 'POST',
            body: {
                amount,
                method: document.getElementById('payment-method').value,
                paid_at: document.getElementById('payment-time').value,
                note: document.getElementById('payment-note').value.trim(),
            },
        });
        showToast(res.message || '收款已登记', 'success');
        closePaymentModal();
        await refreshPayments();
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '确认收款';
    }
}

async function deletePayment(paymentId) {
    if (!confirm('确定撤销这笔收款记录吗？订单的已收金额会相应减少。')) return;
    try {
        await api(`/api/payments/${paymentId}`, { method: 'DELETE' });
        showToast('收款记录已撤销', 'success');
        await refreshPayments();
    } catch (e) {}
}

async function refreshPayments() {
    try {
        const [order, payments] = await Promise.all([
            api(`/api/orders/${currentOrderId}`),
            api(`/api/orders/${currentOrderId}/payments`),
        ]);
        orderData = order;
        paymentData = payments;
        renderHeader();
        renderPayment();
    } catch (e) {}
}

// ========== 挂载到 window（供内联 onclick 调用） ==========
window.initOrderDetailPage = initOrderDetailPage;
window.ensureCaseForOrder = ensureCaseForOrder;
window.advanceOrder = advanceOrder;
window.cancelOrder = cancelOrder;
window.deleteOrder = deleteOrder;
window.confirmCancelOrder = confirmCancelOrder;
window.confirmDeleteOrder = confirmDeleteOrder;
window.confirmShipAdvance = confirmShipAdvance;
window.confirmCompleteAdvance = confirmCompleteAdvance;
window.goBack = goBack;
window.viewShipmentDetail = viewShipmentDetail;
window.viewCustomerDetail = viewCustomerDetail;
window.openShippingEditModal = openShippingEditModal;
window.saveShippingEdit = saveShippingEdit;
window.openItemsEditModal = openItemsEditModal;
window.generateOrderContract = generateOrderContract;
window.openOrderContract = openOrderContract;
window.addEditItem = addEditItem;
window.removeEditItem = removeEditItem;
window.updateItemSubtotal = updateItemSubtotal;
window.saveItemsEdit = saveItemsEdit;
window.openNotesEditModal = openNotesEditModal;
window.saveNotesEdit = saveNotesEdit;
window.openPaymentModal = openPaymentModal;
window.closePaymentModal = closePaymentModal;
window.submitPayment = submitPayment;
window.deletePayment = deletePayment;
window.openDueDateModal = openDueDateModal;
window.openRefundModal = openRefundModal;
window.closeRefundModal = closeRefundModal;
window.submitRefund = submitRefund;
window.closeDueDateModal = closeDueDateModal;
window.saveDueDate = saveDueDate;
})();

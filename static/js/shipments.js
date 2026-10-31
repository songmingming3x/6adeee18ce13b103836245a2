(function() {
// ========== 物流跟踪页面 ==========

let allShipments = [];        // 全量运单数据（用于统计）
let filteredShipments = [];   // 筛选后的运单（用于列表显示）
let allStatuses = [];
let allCustomers = [];
let currentShipment = null;
let selectedCustomerId = null;

let _shipmentsEventsBound = false;

function initShipmentsPage() {
    loadAllData();

    // 发货弹窗：按回车快速确认（避免重复绑定）
    if (!_shipmentsEventsBound) {
        const shipInput = document.getElementById('ship-tracking-number');
        if (shipInput) {
            shipInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    confirmShipOut();
                }
            });
        }
        _shipmentsEventsBound = true;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    initShipmentsPage();
});

async function loadAllData() {
    try {
        const [statuses, customers, shipments] = await Promise.all([
            api('/api/shipment-status'),
            api('/api/customers?per_page=100'),
            api('/api/shipments'),
        ]);
        allStatuses = statuses;
        allCustomers = customers.customers || customers;
        allShipments = shipments;
        filteredShipments = shipments;

        populateStatusFilter();
        renderStats();
        renderShipmentsList();

        // 检查 URL 参数，自动打开指定运单详情
        const params = new URLSearchParams(window.location.search);
        const shipmentId = params.get('shipment_id');
        if (shipmentId) {
            setTimeout(() => openShipmentDetail(parseInt(shipmentId)), 300);
        }
    } catch (err) {
        console.error(err);
    }
}

function populateStatusFilter() {
    const select = document.getElementById('status-filter');
    allStatuses.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.key;
        opt.textContent = `${s.icon} ${s.label}`;
        select.appendChild(opt);
    });
}

function renderStats() {
    const container = document.getElementById('stats-row');
    if (!container) return;
    const statuses = allStatuses.filter(s => s.step >= 0);
    const counts = {};
    allStatuses.forEach(s => counts[s.key] = 0);
    allShipments.forEach(s => counts[s.status] = (counts[s.status] || 0) + 1);

    container.innerHTML = statuses.map(s => {
        const count = counts[s.key] || 0;
        return `
        <div class="card" style="padding: 16px 12px; text-align: center; cursor: pointer; transition: all 0.3s;"
             onmouseover="this.style.borderColor='${s.color}'; this.style.boxShadow='0 0 20px ${s.color}40';"
             onmouseout="this.style.borderColor=''; this.style.boxShadow='';"
             onclick="filterByStatus('${s.key}')">
            <div style="font-size: 26px; margin-bottom: 6px; filter: drop-shadow(0 0 4px ${s.color});">${s.icon}</div>
            <div style="font-family: var(--font-display); font-size: 28px; font-weight: 900; color: ${s.color}; text-shadow: 0 0 8px ${s.color}, 0 0 16px ${s.color}80; line-height: 1;">
                ${count}
            </div>
            <div style="font-size: 10px; color: var(--text-secondary); letter-spacing: 1px; text-transform: uppercase; font-family: var(--font-display); margin-top: 6px;">
                ${s.label}
            </div>
        </div>
    `}).join('');
}

function filterByStatus(status) {
    document.getElementById('status-filter').value = status;
    loadShipments();
}

async function loadShipments() {
    const search = document.getElementById('search-input').value.trim().toLowerCase();
    const status = document.getElementById('status-filter').value;

    // 基于全量数据做本地筛选（更快，且统计卡片始终显示全量数据）
    let filtered = allShipments;

    // 状态筛选
    if (status) {
        filtered = filtered.filter(s => s.status === status);
    }

    // 搜索筛选
    if (search) {
        filtered = filtered.filter(s =>
            (s.tracking_number || '').toLowerCase().includes(search) ||
            (s.customer_name || '').toLowerCase().includes(search) ||
            (s.content || '').toLowerCase().includes(search) ||
            (s.carrier || '').toLowerCase().includes(search)
        );
    }

    filteredShipments = filtered;
    renderStats();
    renderShipmentsList(filtered);
}

function renderShipmentsList(shipments) {
    const container = document.getElementById('shipments-list');
    const list = shipments || allShipments;

    if (list.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-state-icon">📦</div>
                <div class="empty-state-text">暂无运单记录</div>
                <div style="font-size: 12px; color: var(--text-muted); margin-top: 8px;">
                    订单发货后会自动生成运单
                </div>
            </div>
        `;
        return;
    }

    container.innerHTML = list.map(s => renderShipmentCard(s)).join('');
}

function renderShipmentCard(s) {
    const statusInfo = s.status_info || allStatuses.find(st => st.key === s.status) || allStatuses[0];
    const progress = s.progress || 0;

    // 计算下一状态
    const normalStatuses = allStatuses.filter(st => st.step >= 0);
    const currentIdx = normalStatuses.findIndex(st => st.key === s.status);
    const canAdvance = currentIdx >= 0 && currentIdx < normalStatuses.length - 1;
    const nextStatus = canAdvance ? normalStatuses[currentIdx + 1] : null;

    return `
        <div class="detail-section" style="margin-bottom: 16px; cursor: pointer;" onclick="openShipmentDetail(${s.id})">
            <div class="detail-section-body" style="padding: 18px 24px;">
                <!-- 关联订单（有则显示） -->
                ${s.order_no ? `
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <div style="font-size: 11px; color: var(--text-muted); font-family: var(--font-display); letter-spacing: 0.5px; text-transform: uppercase;">
                        🧾 关联订单
                    </div>
                    <span style="font-family: var(--font-mono); font-size: 12px; color: var(--neon-cyan); cursor: pointer;"
                          onclick="goToOrderFromShipmentCard(event, ${s.order_id})"
                          onmouseover="this.style.textShadow='0 0 6px rgba(0,240,255,0.5)'"
                          onmouseout="this.style.textShadow='none'">
                        ${escapeHtml(s.order_no)} →
                    </span>
                </div>
                ` : ''}

                <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px;">
                    <div>
                        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 4px;">
                            <span style="font-family: var(--font-mono); font-size: 14px; color: var(--neon-cyan); text-shadow: 0 0 6px rgba(0,240,255,0.3);">
                                ${escapeHtml(s.tracking_number)}
                            </span>
                            <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}15; text-shadow: 0 0 4px ${statusInfo.color};">
                                ${statusInfo.icon} ${statusInfo.label}
                            </span>
                        </div>
                        <div style="font-size: 13px; color: var(--text-secondary);">
                            <span style="color: var(--neon-magenta);">▸</span> ${escapeHtml(s.customer_name || '未知客户')}
                            ${s.carrier ? ` · ${escapeHtml(s.carrier)}` : ''}
                        </div>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-family: var(--font-mono); font-size: 12px; color: var(--text-muted);">
                            进度 ${progress}%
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
                             animation: progressShine 1.5s infinite;"></div>
                    </div>
                    <!-- 节点标记 -->
                    ${[25, 50, 75, 100].map(p => `
                        <div style="position: absolute; top: 50%; left: ${p}%; transform: translate(-50%, -50%);
                             width: 8px; height: 8px; background: ${progress >= p ? statusInfo.color : 'rgba(255,255,255,0.2)'};
                             clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
                             box-shadow: ${progress >= p ? `0 0 6px ${statusInfo.color}` : 'none'};"></div>
                    `).join('')}
                </div>

                <!-- 时间信息 -->
                <div style="display: flex; gap: 20px; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); margin-bottom: 10px;">
                    <span>📤 发货: ${s.shipped_at ? formatDate(s.shipped_at) : '--'}</span>
                    <span>🎯 预计: ${s.estimated_arrival ? formatDate(s.estimated_arrival) : '--'}</span>
                    <span>✅ 签收: ${s.delivered_at ? formatDate(s.delivered_at) : '--'}</span>
                </div>

                ${s.content ? `
                <div style="margin-top: 10px; font-size: 12px; color: var(--text-secondary);">
                    <span style="color: var(--neon-yellow);">▸</span> 物品: ${escapeHtml(s.content)}
                </div>
                ` : ''}

                <!-- 快捷操作 -->
                ${canAdvance ? `
                <div style="margin-top: 14px; padding-top: 12px; border-top: 1px dashed rgba(0,240,255,0.15); display: flex; justify-content: flex-end;">
                    <button class="btn btn-sm btn-primary"
                            onclick="event.stopPropagation(); quickAdvance(${s.id}, this)"
                            style="font-size: 10px; padding: 6px 14px;">
                        ⏭️ 推进到 ${nextStatus.icon} ${nextStatus.label}
                    </button>
                </div>
                ` : ''}
            </div>
        </div>
    `;
}

// 快捷推进（列表卡片上的按钮）
async function quickAdvance(id, btn) {
    event.stopPropagation();
    // 找到这个运单
    const shipment = allShipments.find(s => s.id === id);
    if (!shipment) return;

    // 待发货 → 已发货：弹出填单号弹窗
    if (shipment.status === 'pending') {
        openShipModal(id, shipment, btn);
        return;
    }

    // 其他状态直接推进
    const originalText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '⏳ 处理中...';

    try {
        await api(`/api/shipments/${id}/advance`, { method: 'POST' });
        showToast('状态已推进', 'success');
        loadAllData();
    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = originalText;
        showToast(err.message || '推进失败', 'error');
    }
}

// ========== 发货确认弹窗 ==========

let shipModalShipmentId = null;
let shipModalSourceBtn = null;
let shipModalFromDetail = false;

function openShipModal(shipmentId, shipment, sourceBtn) {
    shipModalShipmentId = shipmentId;
    shipModalSourceBtn = sourceBtn;
    shipModalFromDetail = false;

    // 填充运单信息
    document.getElementById('ship-modal-sku').textContent = shipment.tracking_number || '待填写单号';
    document.getElementById('ship-modal-content').textContent = shipment.content || '';

    // 如果已有单号，预填
    if (shipment.tracking_number && !shipment.tracking_number.startsWith('待发货')) {
        document.getElementById('ship-tracking-number').value = shipment.tracking_number;
    } else {
        document.getElementById('ship-tracking-number').value = '';
    }
    // 预填充承运商
    if (shipment.carrier) {
        document.getElementById('ship-carrier').value = shipment.carrier;
    } else {
        document.getElementById('ship-carrier').value = '';
    }
    document.getElementById('ship-remark').value = '';

    document.getElementById('ship-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('ship-tracking-number').focus(), 100);
}

function closeShipModal() {
    document.getElementById('ship-modal').classList.add('hidden');
    shipModalShipmentId = null;
    shipModalSourceBtn = null;
    shipModalFromDetail = false;
}

async function confirmShipOut() {
    const trackingNumber = document.getElementById('ship-tracking-number').value.trim();
    const carrier = document.getElementById('ship-carrier').value;
    const remark = document.getElementById('ship-remark').value.trim();

    if (!trackingNumber) {
        showToast('请输入快递单号', 'error');
        document.getElementById('ship-tracking-number').focus();
        return;
    }

    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        const body = {
            tracking_number: trackingNumber,
            carrier: carrier,
            remark: remark,
        };
        await api(`/api/shipments/${shipModalShipmentId}/advance`, {
            method: 'POST',
            body: body
        });
        showToast('已发货，揽收成功', 'success');
        closeShipModal();
        loadAllData();

        // 如果从详情页来的，也刷新详情
        if (shipModalFromDetail && currentShipment && currentShipment.id === shipModalShipmentId) {
            const updated = await api(`/api/shipments/${shipModalShipmentId}`);
            currentShipment = updated;
            renderShipmentDetail();
            updateAdvanceButton();
        }
    } catch (err) {
        showToast(err.message || '发货失败', 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = '🚀 确认发货';
    }
}

// ========== 运单详情 ==========

async function openShipmentDetail(id) {
    try {
        const shipment = await api(`/api/shipments/${id}`);
        currentShipment = shipment;
        renderShipmentDetail();
        document.getElementById('shipment-detail-modal').classList.remove('hidden');
    } catch (err) {}
}

function closeShipmentDetail() {
    document.getElementById('shipment-detail-modal').classList.add('hidden');
    currentShipment = null;
}

// 从物流详情跳转到对应订单详情
function goToOrderFromShipment(orderId) {
    closeShipmentDetail();
    setTimeout(() => {
        if (typeof spaNavigate === 'function') {
            spaNavigate(`/orders/${orderId}`);
        } else {
            window.location.href = `/orders/${orderId}`;
        }
    }, 100);
}

// 运单卡片上点击订单号跳转（阻止冒泡，不打开详情弹窗）
function goToOrderFromShipmentCard(event, orderId) {
    event.stopPropagation();
    if (typeof spaNavigate === 'function') {
        spaNavigate(`/orders/${orderId}`);
    } else {
        window.location.href = `/orders/${orderId}`;
    }
}

function renderShipmentDetail() {
    if (!currentShipment) return;
    const s = currentShipment;
    const statusInfo = s.status_info || allStatuses.find(st => st.key === s.status) || {color:'#888', label:'未知', icon:'📦'};
    const progress = parseInt(s.progress) || 0;
    const events = s.tracking_events || [];

    const container = document.getElementById('shipment-detail-content');
    if (!container) return;

    // 进度节点 HTML
    const statusNodes = allStatuses.filter(st => st.step >= 0);
    const nodesHTML = statusNodes.map(st => {
        const isActive = progress >= (st.step / 4 * 100);
        return `
            <div style="text-align: center; flex: 1;">
                <div style="font-size: 16px; margin-bottom: 2px; opacity: ${isActive ? 1 : 0.4};">${st.icon}</div>
                <div style="font-size: 9px; font-family: var(--font-display); color: ${isActive ? st.color : 'var(--text-muted)'}; letter-spacing: 0.5px; text-transform: uppercase; ${isActive ? 'text-shadow: 0 0 4px ' + st.color : ''};">
                    ${st.label}
                </div>
            </div>
        `;
    }).join('');

    // 轨迹时间线 HTML
    const timelineHTML = renderTimeline(events);

    container.innerHTML = `
        <!-- 头部信息 -->
        <div style="margin-bottom: 20px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                <div style="font-family: var(--font-mono); font-size: 18px; color: var(--neon-cyan); text-shadow: 0 0 8px var(--neon-cyan); letter-spacing: 1px;">
                    ${escapeHtml(s.tracking_number)}
                </div>
                <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}20; text-shadow: 0 0 6px ${statusInfo.color}; font-size: 11px; padding: 4px 12px;">
                    ${statusInfo.icon} ${statusInfo.label}
                </span>
            </div>
            <div style="font-size: 13px; color: var(--text-secondary);">
                客户: <span style="color: var(--neon-magenta);">${escapeHtml(s.customer_name || '--')}</span>
                ${s.carrier ? ' · 承运商: ' + escapeHtml(s.carrier) : ''}
            </div>
        </div>

        <!-- 关联订单（有则显示） -->
        ${s.order_no ? `
        <div style="margin-bottom: 20px; padding: 14px 16px; background: linear-gradient(135deg, rgba(0,240,255,0.08), rgba(139,92,246,0.08)); border: 1px solid rgba(0,240,255,0.2); border-radius: 8px;">
            <div style="display: flex; justify-content: space-between; align-items: center;">
                <div>
                    <div style="font-size: 10px; color: var(--text-muted); font-family: var(--font-display); letter-spacing: 1px; text-transform: uppercase; margin-bottom: 4px;">
                        🧾 关联订单
                    </div>
                    <div style="font-family: var(--font-mono); font-size: 14px; color: var(--neon-cyan); text-shadow: 0 0 6px rgba(0,240,255,0.3);">
                        ${escapeHtml(s.order_no)}
                    </div>
                </div>
                <button class="btn btn-sm btn-primary" onclick="goToOrderFromShipment(${s.order_id})">
                    查看订单 →
                </button>
            </div>
        </div>
        ` : ''}

        <!-- 进度条大版 -->
        <div style="position: relative; margin-bottom: 24px; padding: 16px 0;">
            <div style="position: relative; height: 8px; background: rgba(0,240,255,0.1); overflow: hidden; clip-path: polygon(0 0, 100% 0, 99% 100%, 1% 100%);">
                <div style="position: absolute; top: 0; left: 0; height: 100%; width: ${progress}%;
                     background: linear-gradient(90deg, ${statusInfo.color}, var(--neon-cyan));
                     box-shadow: 0 0 15px ${statusInfo.color};">
                    <div style="position: absolute; top: 0; right: 0; width: 30px; height: 100%;
                         background: linear-gradient(90deg, transparent, rgba(255,255,255,0.6), transparent);
                         animation: progressShine 1.5s infinite;"></div>
                </div>
            </div>
            <!-- 进度节点 -->
            <div style="display: flex; justify-content: space-between; margin-top: 8px;">
                ${nodesHTML}
            </div>
        </div>

        <!-- 时间节点 -->
        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 20px;">
            <div style="padding: 12px; background: rgba(0,240,255,0.05); border: 1px solid rgba(0,240,255,0.2); text-align: center;">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 4px;">📤 发货时间</div>
                <div style="font-family: var(--font-mono); font-size: 12px; color: var(--neon-cyan);">
                    ${s.shipped_at ? formatDate(s.shipped_at) : '--'}
                </div>
            </div>
            <div style="padding: 12px; background: rgba(255,0,255,0.05); border: 1px solid rgba(255,0,255,0.2); text-align: center;">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 4px;">🎯 预计到达</div>
                <div style="font-family: var(--font-mono); font-size: 12px; color: var(--neon-magenta);">
                    ${s.estimated_arrival ? formatDate(s.estimated_arrival) : '--'}
                </div>
            </div>
            <div style="padding: 12px; background: rgba(5,255,161,0.05); border: 1px solid rgba(5,255,161,0.2); text-align: center;">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 4px;">✅ 实际签收</div>
                <div style="font-family: var(--font-mono); font-size: 12px; color: var(--neon-green);">
                    ${s.delivered_at ? formatDate(s.delivered_at) : '--'}
                </div>
            </div>
        </div>

        <!-- 物品信息 -->
        ${s.content ? `
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-yellow); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 6px;">
                📦 物流内容
            </div>
            <div style="font-size: 13px; color: var(--text-primary); padding: 10px 14px; background: rgba(255,242,0,0.05); border-left: 2px solid var(--neon-yellow);">
                ${escapeHtml(s.content)}
            </div>
        </div>
        ` : ''}

        <!-- 费用 -->
        ${s.cost ? `
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-green); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 6px;">
                💰 物流费用
            </div>
            <div style="font-size: 18px; font-family: var(--font-mono); color: var(--neon-green); text-shadow: 0 0 6px rgba(5,255,161,0.4);">
                ${parseFloat(s.cost).toFixed(2)} ${s.currency || 'CNY'}
            </div>
        </div>
        ` : ''}

        <!-- 轨迹时间线 -->
        <div>
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-cyan); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 12px;">
                🛰️ 物流轨迹
            </div>
            <div style="position: relative; padding-left: 20px;">
                ${timelineHTML}
            </div>
        </div>
    `;

    // 更新推进按钮状态
    setTimeout(() => updateAdvanceButton(), 0);
}

function renderTimeline(events) {
    if (!events || events.length === 0) {
        return '<div style="color: var(--text-muted); font-size: 13px; padding: 10px 0;">暂无轨迹信息</div>';
    }

    // 竖线
    let html = '<div style="position: absolute; left: 5px; top: 5px; bottom: 5px; width: 2px; background: linear-gradient(180deg, var(--neon-cyan), var(--neon-magenta), transparent);"></div>';

    // 倒序排列（最新的在上面）
    const sorted = events.slice().sort((a, b) => new Date(b.event_time) - new Date(a.event_time));

    sorted.forEach((ev, idx) => {
        const isLatest = idx === 0;
        const dotColor = isLatest ? 'var(--neon-cyan)' : 'var(--neon-magenta)';
        const animClass = isLatest ? 'pulseNode' : '';

        html += `
            <div style="position: relative; margin-bottom: 16px;">
                <div style="position: absolute; left: -19px; top: 4px; width: 12px; height: 12px;
                     background: ${dotColor};
                     clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
                     box-shadow: 0 0 8px ${dotColor};
                     ${isLatest ? 'animation: pulseNode 1.5s infinite;' : ''}"></div>
                <div style="padding-left: 8px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                        <span style="font-size: 13px; color: var(--text-primary); font-weight: 600;">
                            ${escapeHtml(ev.location || '未知地点')}
                        </span>
                        <span style="font-size: 11px; font-family: var(--font-mono); color: var(--text-muted);">
                            ${formatDateTime(ev.event_time)}
                        </span>
                    </div>
                    <div style="font-size: 12px; color: var(--text-secondary);">
                        ${escapeHtml(ev.description || '')}
                    </div>
                </div>
            </div>
        `;
    });

    return html;
}

// ========== 新建运单 ==========

function openCreateShipmentModal() {
    const customerOptions = allCustomers.map(c =>
        `<option value="${c.id}">${escapeHtml(c.name)} - ${escapeHtml(c.company || '')}</option>`
    ).join('');

    const statusOptions = allStatuses.map(s =>
        `<option value="${s.key}">${s.icon} ${s.label}</option>`
    ).join('');

    const content = `
        <div class="form-group">
            <label class="form-label">客户</label>
            <select class="form-select" id="new-shipment-customer">
                <option value="">选择客户</option>
                ${customerOptions}
            </select>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">物流单号</label>
                <input type="text" class="form-input" id="new-shipment-tracking" placeholder="留空自动生成">
            </div>
            <div class="form-group">
                <label class="form-label">承运商</label>
                <input type="text" class="form-input" id="new-shipment-carrier" placeholder="如：顺丰、京东物流">
            </div>
        </div>
        <div class="form-group">
            <label class="form-label">物流内容</label>
            <textarea class="form-textarea" id="new-shipment-content" rows="2" placeholder="物品描述..."></textarea>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">状态</label>
                <select class="form-select" id="new-shipment-status">
                    ${statusOptions}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label">费用</label>
                <input type="number" class="form-input" id="new-shipment-cost" placeholder="0.00" step="0.01">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">发货时间</label>
                <input type="datetime-local" class="form-input" id="new-shipment-shipped">
            </div>
            <div class="form-group">
                <label class="form-label">预计到达</label>
                <input type="datetime-local" class="form-input" id="new-shipment-estimated">
            </div>
        </div>
        <div class="form-group">
            <label class="form-label">备注</label>
            <textarea class="form-textarea" id="new-shipment-notes" rows="2"></textarea>
        </div>
    `;

    document.getElementById('create-shipment-content').innerHTML = content;
    document.getElementById('create-shipment-modal').classList.remove('hidden');
}

async function createShipment() {
    const customerId = document.getElementById('new-shipment-customer').value;
    if (!customerId) {
        showToast('请选择客户', 'error');
        return;
    }

    const data = {
        tracking_number: document.getElementById('new-shipment-tracking').value.trim(),
        carrier: document.getElementById('new-shipment-carrier').value.trim(),
        content: document.getElementById('new-shipment-content').value.trim(),
        status: document.getElementById('new-shipment-status').value,
        cost: document.getElementById('new-shipment-cost').value || 0,
        notes: document.getElementById('new-shipment-notes').value.trim(),
        shipped_at: document.getElementById('new-shipment-shipped').value || null,
        estimated_arrival: document.getElementById('new-shipment-estimated').value || null,
    };

    try {
        await api(`/api/customers/${customerId}/shipments`, { method: 'POST', body: data });
        showToast('运单创建成功', 'success');
        closeCreateModal();
        loadAllData();
    } catch (err) {}
}

// ========== 添加轨迹 ==========

function openAddEventModal() {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    document.getElementById('event-time').value = now.toISOString().slice(0, 16);
    document.getElementById('event-location').value = '';
    document.getElementById('event-description').value = '';
    document.getElementById('add-event-modal').classList.remove('hidden');
}

function closeEventModal() {
    document.getElementById('add-event-modal').classList.add('hidden');
}

// ========== 状态流转 ==========

async function advanceShipmentStatus() {
    if (!currentShipment) return;

    // 待发货 → 已发货：弹出填单号弹窗
    if (currentShipment.status === 'pending') {
        shipModalFromDetail = true;
        openShipModal(currentShipment.id, currentShipment, null);
        return;
    }

    const btn = document.getElementById('advance-status-btn');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 处理中...';
    }

    try {
        const updated = await api(`/api/shipments/${currentShipment.id}/advance`, { method: 'POST' });
        currentShipment = updated;
        renderShipmentDetail();
        updateAdvanceButton();
        showToast('状态已推进', 'success');

        // 刷新列表和统计
        loadAllData();
    } catch (err) {
        if (btn) {
            updateAdvanceButton();
        }
    }
}

function updateAdvanceButton() {
    const btn = document.getElementById('advance-status-btn');
    if (!btn || !currentShipment) return;

    const normalStatuses = allStatuses.filter(s => s.step >= 0);
    const currentIdx = normalStatuses.findIndex(s => s.key === currentShipment.status);
    const isLast = currentIdx >= normalStatuses.length - 1;
    const isException = currentShipment.status === 'exception';

    btn.disabled = false;

    if (isLast) {
        btn.style.display = 'none';
    } else {
        btn.style.display = '';
        const nextStatus = normalStatuses[currentIdx + 1];
        if (nextStatus) {
            btn.innerHTML = `⏭️ 推进到 ${nextStatus.icon} ${nextStatus.label}`;
        }
    }

    // 如果是异常状态，也可以恢复
    if (isException) {
        btn.style.display = '';
        btn.innerHTML = '🔄 恢复到运输中';
    }
}

async function addTrackingEvent() {
    if (!currentShipment) return;

    const data = {
        location: document.getElementById('event-location').value.trim(),
        description: document.getElementById('event-description').value.trim(),
        event_type: document.getElementById('event-type').value,
        event_time: document.getElementById('event-time').value,
    };

    if (document.getElementById('event-update-status').checked) {
        const typeMap = {
            'pickup': 'shipped',
            'transit': 'in_transit',
            'out_for_delivery': 'out_for_delivery',
            'delivery': 'delivered',
            'exception': 'exception',
        };
        data.update_status = typeMap[data.event_type] || currentShipment.status;
    }

    try {
        await api(`/api/shipments/${currentShipment.id}/events`, { method: 'POST', body: data });
        showToast('轨迹添加成功', 'success');
        closeEventModal();
        // 刷新详情
        const shipment = await api(`/api/shipments/${currentShipment.id}`);
        currentShipment = shipment;
        renderShipmentDetail();
        // 刷新列表
        loadAllData();
    } catch (err) {}
}

// ========== 工具函数 ==========

function formatDateTime(isoStr) {
    if (!isoStr) return '--';
    const d = new Date(isoStr);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// 添加 CSS 动画
const style = document.createElement('style');
style.textContent = `
    @keyframes progressShine {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(400%); }
    }
    @keyframes pulseNode {
        0%, 100% { opacity: 1; transform: scale(1); }
        50% { opacity: 0.6; transform: scale(1.3); }
    }
`;
document.head.appendChild(style);

// ========== 弹窗控制 ==========

function closeCreateModal() {
    document.getElementById('create-shipment-modal').classList.add('hidden');
}

// 重写模板中调用的 closeModal
function closeModal() {
    closeCreateModal();
}

// SPA 路由切换时重新初始化 / 内联 onclick/onchange 调用
window.initShipmentsPage = initShipmentsPage;
window.filterByStatus = filterByStatus;
window.loadShipments = loadShipments;
window.openCreateShipmentModal = openCreateShipmentModal;
window.closeCreateModal = closeCreateModal;
window.createShipment = createShipment;
window.openShipmentDetail = openShipmentDetail;
window.closeShipmentDetail = closeShipmentDetail;
window.goToOrderFromShipment = goToOrderFromShipment;
window.goToOrderFromShipmentCard = goToOrderFromShipmentCard;
window.quickAdvance = quickAdvance;
window.advanceShipmentStatus = advanceShipmentStatus;
window.openAddEventModal = openAddEventModal;
window.closeEventModal = closeEventModal;
window.addTrackingEvent = addTrackingEvent;
window.openShipModal = openShipModal;
window.closeShipModal = closeShipModal;
window.confirmShipOut = confirmShipOut;
})();

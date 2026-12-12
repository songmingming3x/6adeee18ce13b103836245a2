(function() {
// ========== 客户详情页逻辑 ==========

let currentCustomerId = window.currentCustomerId || 0;
let customerData = null;
let customerMember = null;
let customerMemberMeta = null;
let allRelationshipTypes = [];
let allTags = [];
let allSalesStages = [];
let customerProfile = null;
let radarMetrics = [];
let contactsData = [];
let contactRoles = [];

// 销售阶段样式映射
const stageStyleMap = {
    lead:      { bg: 'rgba(148, 163, 184, 0.15)', color: '#5B6470', border: 'rgba(148, 163, 184, 0.3)' },
    interest:  { bg: 'rgba(59, 130, 246, 0.15)',  color: '#0A84FF', border: 'rgba(59, 130, 246, 0.3)' },
    proposal:  { bg: 'rgba(139, 92, 246, 0.15)',  color: '#6D28D9', border: 'rgba(139, 92, 246, 0.3)' },
    quotation: { bg: 'rgba(245, 158, 11, 0.15)',  color: '#B45309', border: 'rgba(245, 158, 11, 0.3)' },
    won:       { bg: 'rgba(16, 185, 129, 0.15)',  color: '#1B7F3B', border: 'rgba(16, 185, 129, 0.3)' },
    lost:      { bg: 'rgba(239, 68, 68, 0.15)',   color: '#D70015', border: 'rgba(239, 68, 68, 0.3)' },
};

// 初始化（支持 SPA 无刷新跳转：从 URL 解析客户 id）
function initCustomerDetailPage(url) {
    if (url) {
        const m = String(url).match(/\/customers\/(\d+)/);
        if (m) {
            currentCustomerId = parseInt(m[1]);
            window.currentCustomerId = currentCustomerId;
        }
    }
    loadAllData();
}

document.addEventListener('DOMContentLoaded', () => {
    initCustomerDetailPage();
});

let orgChartData = null;
let careersData = [];

async function loadAllData() {
    try {
        const [customer, relTypes, tags, stages, profileData, contacts, roles] = await Promise.all([
            api(`/api/customers/${currentCustomerId}`),
            api('/api/relationship-types'),
            api('/api/tags'),
            api('/api/sales-stages'),
            api(`/api/customers/${currentCustomerId}/profile`),
            api(`/api/customers/${currentCustomerId}/contacts`).catch(() => []),
            api('/api/contact-roles').catch(() => []),
        ]);
        customerData = customer;
        allRelationshipTypes = relTypes;
        allTags = tags;
        allSalesStages = stages;
        customerProfile = profileData.profile;
        radarMetrics = profileData.metrics;
        contactsData = contacts || [];
        contactRoles = roles || [];

        // 加载组织架构和职业生涯
        try {
            orgChartData = await api(`/api/customers/${currentCustomerId}/org-tree`);
        } catch (e) { orgChartData = null; }
        try {
            careersData = await api(`/api/customers/${currentCustomerId}/careers`);
        } catch (e) { careersData = []; }

        renderAll();
    } catch (e) {
        console.error('加载数据失败', e);
    }
}

function renderAll() {
    renderHeader();
    renderBasicInfo();
    renderContacts();
    renderSalesStage();
    renderRelationships();
    renderContracts();
    renderOrders();
    renderInteractions();
    renderTags();
    renderRelStats();
    renderTimeInfo();
    renderRadarChart();
    renderProfileGrade();
    loadCustomerPrices();
    renderProfileStrategy();
    loadShipmentsQuick();
    renderOrgChart();
    renderCareerTimeline();
    loadMemberCard();
    loadFollowups();
    loadStatement();
}

// ========== 会员卡 ==========

async function loadMemberCard() {
    const section = document.getElementById('member-card-section');
    if (!section) return;
    try {
        if (!customerMemberMeta) {
            customerMemberMeta = await api('/api/member-levels');
        }
        const res = await api(`/api/customers/${currentCustomerId}/member`);
        customerMember = res.member || null;
    } catch (e) {
        customerMember = null;
    }
    renderMemberCard();
}

function getMemberLevelInfo(key) {
    const levels = (customerMemberMeta && customerMemberMeta.levels) || [];
    return levels.find(l => l.key === key) || { name: '普通会员', icon: '🎫', color: '#5B6470', discount: 1 };
}

function renderMemberCard() {
    const section = document.getElementById('member-card-section');
    const openBtn = document.getElementById('member-open-btn');
    if (!section) return;

    if (!customerMember) {
        if (openBtn) openBtn.classList.remove('hidden');
        section.innerHTML = `
            <div style="text-align: center; padding: 10px 0;">
                <div style="font-size: 28px; opacity: .35; margin-bottom: 6px;">💳</div>
                <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 10px;">该客户还不是会员</div>
                <button class="btn btn-primary btn-sm" onclick="openMemberCardModal()">💳 开通会员卡</button>
            </div>
        `;
        return;
    }

    if (openBtn) openBtn.classList.add('hidden');
    const m = customerMember;
    const lv = m.level_info || getMemberLevelInfo(m.level);
    const progress = m.level_progress || { percent: 0, need: 0 };
    const status = m.status_info || { label: '正常', color: '#1B7F3B' };
    const discountText = (m.benefits || {}).discount_text || '无折扣';
    const segment = m.segment || {};
    const growth = m.growth || {};

    section.innerHTML = `
        <div style="padding: 2px 0 10px;">
            <div style="display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px;">
                <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                    ${lv.icon} ${lv.name}
                </span>
                <span style="display: flex; align-items: center; gap: 8px;">
                    <span style="font-size: 11px; color: ${status.color || '#1B7F3B'};">● ${status.label || '正常'}</span>
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">${escapeHtml(m.member_no)}</span>
                </span>
            </div>

            <!-- 卡内余额：会员卡第一视觉重点 -->
            <div class="member-balance-box">
                <div class="member-balance-label">卡内余额</div>
                <div class="member-balance-value">${cdMoneyHTML(m.balance)}</div>
                <div class="member-balance-sub">
                    可直接抵扣消费 · ${m.points || 0} 积分可抵 ¥${cdMoney(m.points_value)}
                </div>
            </div>

            <div class="member-info-grid">
                <div><span>会员折扣</span><strong>${escapeHtml(discountText)}</strong></div>
                <div><span>近 12 月采购</span><strong>¥${cdMoney(growth.amount)} · ${growth.orders || 0} 单</strong></div>
                <div><span>会员分层</span><strong>${segment.icon || ''} ${escapeHtml(segment.label || '-')}</strong></div>
            </div>

            <div class="member-progress">
                <div class="member-progress-bar" style="width: ${progress.percent || 0}%; background: ${lv.color};"></div>
            </div>
            <div class="member-progress-text">
                ${progress.next_level ? `再采购 ¥${cdMoney(progress.need)} 升至 ${progress.next_level.name}` : '已是最高等级 👑'}
            </div>
            ${m.status === 'frozen' ? '<div class="pos-member-frozen" style="margin-bottom: 10px;">❄️ 该会员卡已冻结，无法充值/消费</div>' : ''}
            <div class="member-actions" style="flex-wrap: wrap;">
                <button class="member-action-btn primary" onclick="openCustomerRecharge()">💰 充值</button>
                <button class="member-action-btn" onclick="openCustomerMemberTx()">📜 流水</button>
                <button class="member-action-btn" onclick="openCustomerMemberAdjust()">🔧 调整余额</button>
                <button class="member-action-btn" onclick="recalcCustomerMember()">🔄 重算等级</button>
                <button class="member-action-btn" onclick="toggleCustomerMemberStatus()">${m.status === 'frozen' ? '✅ 解冻' : '❄️ 冻结'}</button>
                <button class="member-action-btn" onclick="openCustomerMemberBenefits()">🎁 权益</button>
            </div>
        </div>
    `;
}

// 金额排版：¥ 0.5x、整数主角、小数弱化
function cdMoneyHTML(value) {
    const num = Number(value || 0);
    const fixed = Math.abs(num).toFixed(2);
    const [intPart, decPart] = fixed.split('.');
    const intText = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return `<span class="m-sym">${num < 0 ? '-' : ''}¥</span>`
        + `<span class="m-int">${intText}</span>`
        + `<span class="m-dec">.${decPart}</span>`;
}

function cdMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function openMemberCardModal() {
    if (!confirm('确定要为该客户开通会员卡吗？开通后可充值、享等级折扣。')) return;
    try {
        const res = await api('/api/members', {
            method: 'POST',
            body: { customer_id: currentCustomerId },
        });
        showToast(`开卡成功：${res.member_no}`, 'success');
        await loadMemberCard();
    } catch (e) {}
}

function openCustomerRecharge() {
    if (!customerMember) return;
    document.getElementById('cr-member-name').textContent = `${customerData?.name || '会员'} · ${customerMember.member_no}`;
    document.getElementById('cr-member-balance').textContent = `¥${cdMoney(customerMember.balance)}`;
    document.getElementById('cr-amount').value = '';
    updateCustomerRechargePreview();
    document.getElementById('customer-recharge-modal').classList.remove('hidden');
}

function closeCustomerRecharge() {
    document.getElementById('customer-recharge-modal').classList.add('hidden');
}

function setCustomerRechargeAmount(amount) {
    document.getElementById('cr-amount').value = amount;
    updateCustomerRechargePreview();
}

function updateCustomerRechargePreview() {
    const amount = parseFloat(document.getElementById('cr-amount').value || 0) || 0;
    const tiers = (customerMemberMeta && customerMemberMeta.bonus_tiers) || [];
    let bonus = 0;
    for (const t of tiers) {
        if (amount >= t.threshold) {
            bonus = Math.round(amount * t.rate * 100) / 100;
            break;
        }
    }
    document.getElementById('cr-bonus').textContent = `¥${cdMoney(bonus)}`;
    document.getElementById('cr-total').textContent = `¥${cdMoney(amount + bonus)}`;
    document.querySelectorAll('#customer-recharge-modal .quick-amount').forEach(btn => {
        btn.classList.toggle('active', parseFloat(btn.dataset.amount) === amount);
    });
}

async function submitCustomerRecharge() {
    if (!customerMember) return;
    const amount = parseFloat(document.getElementById('cr-amount').value || 0) || 0;
    if (amount <= 0) {
        showToast('请输入大于 0 的充值金额', 'error');
        return;
    }
    const btn = document.getElementById('cr-submit-btn');
    btn.disabled = true;
    btn.textContent = '充值中...';
    try {
        const res = await api(`/api/members/${customerMember.id}/recharge`, {
            method: 'POST',
            body: { amount },
        });
        showToast(res.message || '充值成功', 'success');
        closeCustomerRecharge();
        await loadMemberCard();
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '💰 确认充值';
    }
}

// 会员流水（原会员中心详情页能力，现直接挂在客户详情）
async function openCustomerMemberTx() {
    if (!customerMember) return;
    try {
        const res = await api(`/api/members/${customerMember.id}/transactions?per_page=30`);
        const txs = res.transactions || [];
        const rows = txs.map(t => {
            const info = t.type_info || { icon: '📝', label: t.type, color: '#5B6470' };
            const amount = Math.abs(t.amount || 0) >= 0.01
                ? `<span style="color:${t.amount > 0 ? '#1B7F3B' : '#D70015'};font-weight:600;">${t.amount > 0 ? '+' : '-'}¥${cdMoney(Math.abs(t.amount))}</span>`
                : '';
            const points = t.points_delta
                ? `<span style="color:#8A6D00;font-size:11px;">${t.points_delta > 0 ? '+' : ''}${t.points_delta} 积分</span>`
                : '';
            return `<div style="display:flex;gap:10px;padding:10px 0;border-bottom:1px solid var(--border-color,#eef1f5);">
                <div style="font-size:16px;color:${info.color};">${info.icon}</div>
                <div style="flex:1;min-width:0;">
                    <div style="font-size:13px;font-weight:500;">${escapeHtml(info.label || '')}${t.order_no ? ' · ' + escapeHtml(t.order_no) : ''}</div>
                    <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">${escapeHtml(t.note || '')}</div>
                    <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">${String(t.created_at || '').replace('T', ' ').slice(0, 16)}</div>
                </div>
                <div style="text-align:right;white-space:nowrap;">
                    <div>${amount}</div>
                    <div>${points}</div>
                    <div style="font-size:11px;color:var(--text-muted);">余额 ¥${cdMoney(t.balance_after)}</div>
                </div>
            </div>`;
        }).join('') || '<div style="padding:30px;text-align:center;color:var(--text-muted);">暂无流水记录</div>';

        openModal('📜 预付款与积分流水',
            `<div style="max-height: 60vh; overflow-y: auto;">${rows}</div>`,
            '<button class="btn btn-primary" onclick="closeModal()">关闭</button>',
            { width: 720 });
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 调整预付款余额（正数增加、负数扣减）
function openCustomerMemberAdjust() {
    if (!customerMember) return;
    const body = `
        <div style="font-size:12px;color:var(--text-secondary);margin-bottom:12px;">
            正数增加余额，负数扣减余额（如 -500 表示扣 500 元），不影响等级与积分。
        </div>
        <div class="form-group">
            <label>调整金额 <span class="required">*</span></label>
            <input class="form-input" id="cm-adjust-amount" type="number" step="0.01" placeholder="如：1000 或 -500">
        </div>
        <div class="form-group">
            <label>调整原因 <span class="required">*</span></label>
            <input class="form-input" id="cm-adjust-note" placeholder="如：对公转账到账 / 操作纠错">
        </div>
    `;
    openModal('🔧 调整预付款余额', body,
        `<button class="btn" onclick="closeModal()">取消</button>
         <button class="btn btn-primary" onclick="submitCustomerMemberAdjust()">确认调整</button>`,
        { width: 440 });
}

async function submitCustomerMemberAdjust() {
    if (!customerMember) return;
    const amount = parseFloat(document.getElementById('cm-adjust-amount').value || 0) || 0;
    const note = (document.getElementById('cm-adjust-note').value || '').trim();
    if (!amount) {
        showToast('请输入不为 0 的调整金额', 'error');
        return;
    }
    if (!note) {
        showToast('请填写调整原因', 'error');
        return;
    }
    try {
        const res = await api(`/api/members/${customerMember.id}/adjust`, {
            method: 'POST',
            body: { amount, note },
        });
        showToast(res.message || '调整成功', 'success');
        closeModal();
        await loadMemberCard();
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 按近 12 个月采购额重算等级
async function recalcCustomerMember() {
    if (!customerMember) return;
    if (!confirm('将按近 12 个月采购额重新评定等级（可能升级，也可能降级）。确定继续吗？')) return;
    try {
        const res = await api(`/api/members/${customerMember.id}/recalc`, { method: 'POST' });
        showToast(res.message || '已重算', res.changed ? 'success' : 'info');
        await loadMemberCard();
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 冻结 / 解冻会员卡
async function toggleCustomerMemberStatus() {
    if (!customerMember) return;
    const frozen = customerMember.status === 'frozen';
    if (!confirm(frozen ? '确定解冻该会员卡吗？' : '确定冻结该会员卡吗？冻结后无法充值/消费。')) return;
    try {
        await api(`/api/members/${customerMember.id}`, {
            method: 'PUT',
            body: { status: frozen ? 'active' : 'frozen' },
        });
        showToast(frozen ? '会员已解冻' : '会员已冻结', 'success');
        await loadMemberCard();
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 等级权益
function openCustomerMemberBenefits() {
    if (!customerMember) return;
    const lv = customerMember.level_info || {};
    const b = customerMember.benefits || {};
    const perks = (b.perks || []).map(p =>
        `<span style="display:inline-block;padding:3px 10px;margin:0 6px 6px 0;border-radius:999px;background:rgba(0,99,204,.08);color:var(--text-secondary);font-size:12px;">${escapeHtml(p)}</span>`
    ).join('');
    const body = `
        <div style="text-align:center;margin-bottom:16px;">
            <span class="member-level-badge" style="color:${lv.color};border-color:${lv.color}66;background:${lv.color}14;font-size:14px;">
                ${lv.icon || '💳'} ${escapeHtml(lv.name || '会员')}
            </span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;">
            <div class="benefit-item"><span>采购折扣</span><strong style="color:${lv.color};">${b.discount_text || '-'}</strong></div>
            <div class="benefit-item"><span>积分倍率</span><strong>×${b.points_rate || 1}</strong></div>
            <div class="benefit-item"><span>协议返点</span><strong>${Math.round((b.rebate_rate || 0) * 1000) / 10}%</strong></div>
            <div class="benefit-item"><span>账期</span><strong>${b.payment_days || 0} 天</strong></div>
            <div class="benefit-item"><span>信用额度</span><strong>¥${cdMoney(b.credit_limit)}</strong></div>
            <div class="benefit-item"><span>预付款余额</span><strong>¥${cdMoney(customerMember.balance)}</strong></div>
        </div>
        ${perks ? `<div style="margin-top:14px;">${perks}</div>` : ''}
    `;
    openModal('🎁 会员等级权益', body,
        '<button class="btn btn-primary" onclick="closeModal()">关闭</button>', { width: 560 });
}

// ========== 物流快览（同公司所有运单） ==========

async function loadShipmentsQuick() {
    try {
        const shipments = await api(`/api/customers/${currentCustomerId}/company-shipments`);
        renderShipmentsQuick(shipments);
    } catch (err) {
        document.getElementById('shipments-quick-list').innerHTML =
            '<div style="color: var(--text-muted); font-size: 12px; text-align: center;">加载失败</div>';
    }
}

function renderShipmentsQuick(shipments) {
    const container = document.getElementById('shipments-quick-list');
    if (!container) return;

    // 更新标题数量
    const titleEl = document.getElementById('shipments-quick-title');
    if (titleEl && customerData && customerData.company) {
        titleEl.innerHTML = `公司物流 <span style="color: var(--text-primary); font-size: 11px;">[${customerData.company}]</span>`;
    }

    if (!shipments || shipments.length === 0) {
        container.innerHTML = `
            <div style="text-align: center; padding: 15px 0;">
                <div style="font-size: 28px; margin-bottom: 6px; opacity: 0.4;">📦</div>
                <div style="font-size: 12px; color: var(--text-muted);">暂无运单</div>
            </div>
        `;
        return;
    }

    // 只显示最近 5 个（同公司的可以多显示几个）
    const recent = shipments.slice(0, 5);

    container.innerHTML = recent.map(s => {
        const color = s.status_info ? s.status_info.color : '#5B6470';
        const label = s.status_info ? s.status_info.label : '未知';
        const icon = s.status_info ? s.status_info.icon : '📦';
        const progress = s.progress || 0;

        return `
            <div style="padding: 10px 0; border-bottom: 1px dashed rgba(0, 113, 168, 0.065); cursor: pointer;"
                 onclick="window.location.href='/shipments'">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                    <span style="font-family: var(--font-mono); font-size: 11px; color: var(--text-primary);">
                        ${escapeHtml(s.tracking_number).slice(0, 14)}
                    </span>
                    <span style="font-size: 9px; padding: 2px 6px; border: 1px solid ${color}; color: ${color}; font-family: var(--font-display); letter-spacing: 0.5px; text-shadow: 0 0 4px ${color};">
                        ${icon} ${label}
                    </span>
                </div>
                <!-- 收件人 + 物品 -->
                <div style="font-size: 10px; color: var(--text-secondary); margin-bottom: 6px;">
                    <span style="color: var(--text-primary);">◈</span> ${escapeHtml(s.customer_name || '未知')}
                    <span style="color: var(--text-muted);"> · ${escapeHtml(s.content || '').slice(0, 18) || '无物品信息'}</span>
                </div>
                <!-- 迷你进度条 -->
                <div style="height: 3px; background: rgba(0, 113, 168, 0.065); position: relative;">
                    <div style="position: absolute; left: 0; top: 0; height: 100%; width: ${progress}%;
                         background: linear-gradient(90deg, ${color}, var(--neon-cyan));
                         box-shadow: 0 0 4px ${color};"></div>
                </div>
            </div>
        `;
    }).join('') + (shipments.length > 5 ? `
        <div style="text-align: center; padding-top: 8px; font-size: 11px; color: var(--text-primary); cursor: pointer;"
             onclick="window.location.href='/shipments'">
            查看全部 ${shipments.length} 个运单 →
        </div>
    ` : '');
}

// 渲染头部
function renderHeader() {
    const c = customerData;
    const tagsHTML = (c.tags || []).map(t => tagChipHtml(t, '')).join('');

    const statusMap = {
        'active': { text: '活跃', color: '#1B7F3B' },
        'potential': { text: '潜在', color: '#B45309' },
        'inactive': { text: '不活跃', color: '#6B7280' },
    };
    const status = statusMap[c.status] || statusMap.active;

    document.getElementById('detail-header').innerHTML = `
        <div class="avatar detail-avatar" style="background: ${getAvatarColor(c.name)}">
            ${getInitials(c.name)}
        </div>
        <div class="detail-info">
            <h2 data-text="${escapeHtml(c.name)}">${escapeHtml(c.name)}</h2>
            <div class="company-title">
                ${escapeHtml(c.company || '')} ${c.company && c.title ? ' · ' : ''} ${escapeHtml(c.title || '')}
            </div>
            <div class="mb-2">${tagsHTML}</div>
            <div style="display: flex; gap: 16px; font-size: 13px; color: #5B6470;">
                <span>状态: <span style="color: ${status.color};">● ${status.text}</span></span>
                <span>优先级: ${'⭐'.repeat(c.priority)}</span>
                <span>关系数: ${(c.relationships || []).length}</span>
            </div>
        </div>
        <div class="detail-actions">
            <button class="btn" onclick="openCustomerModal(${c.id})">✏️ 编辑</button>
            <button class="btn btn-danger" onclick="deleteCustomerAction()">🗑️ 删除</button>
        </div>
    `;
}

// 渲染基本信息
function renderBasicInfo() {
    const c = customerData;
    const items = [
        { label: '电话', value: c.phone, icon: '📱' },
        { label: '邮箱', value: c.email, icon: '📧' },
        { label: '公司', value: c.company, icon: '🏢' },
        { label: '统一社会信用代码', value: c.tax_no, icon: '🧾' },
        { label: '职位', value: c.title, icon: '💼' },
        { label: '地址', value: c.address, icon: '📍' },
        { label: '网站', value: c.website, icon: '🌐', isLink: true },
    ];

    const html = `
        <ul class="info-list">
            ${items.filter(i => i.value).map(i => `
                <li>
                    <span class="info-label">${i.icon} ${i.label}</span>
                    <span class="info-value">
                        ${i.isLink ? `<a href="${escapeHtml(i.value)}" target="_blank" style="color: #0A84FF;">${escapeHtml(i.value)}</a>` : escapeHtml(i.value)}
                    </span>
                </li>
            `).join('')}
            ${c.notes ? `
                <li style="flex-direction: column; gap: 4px;">
                    <span class="info-label">📝 备注</span>
                    <span class="info-value" style="white-space: pre-wrap;">${escapeHtml(c.notes)}</span>
                </li>
            ` : ''}
        </ul>
        ${items.filter(i => i.value).length === 0 && !c.notes ?
            '<div class="empty-state" style="padding: 20px 0;"><div class="empty-state-icon">📋</div><div style="font-size: 13px;">暂无详细信息</div></div>' : ''}
    `;
    document.getElementById('basic-info').innerHTML = html;
}

// 渲染销售阶段进度条
// ========== 联系人（合作组织下属，一对多）==========
function renderContacts() {
    const section = document.getElementById('contacts-section');
    const countEl = document.getElementById('contacts-count');
    if (!section) return;
    const list = contactsData || [];
    if (countEl) countEl.textContent = `(${list.length})`;

    if (!list.length) {
        section.innerHTML = `<div class="empty-state" style="padding:18px 0;">
            <div class="empty-state-icon">👥</div>
            <div style="font-size:13px;">该组织还没有联系人，点右上角「添加联系人」录入具体经办人</div>
        </div>`;
        return;
    }

    const roleIcon = { business: '🤝', finance: '💰', boss: '⭐', tech: '🔧', other: '👤' };
    section.innerHTML = `<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;">${
        list.map(c => `
            <div style="border:1px solid var(--border-tertiary);border-radius:10px;padding:12px;background:var(--bg-secondary);">
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
                    <div class="avatar avatar-sm" style="background:${getAvatarColor(c.name)}">${getInitials(c.name)}</div>
                    <div style="flex:1;min-width:0;">
                        <div style="font-weight:500;display:flex;align-items:center;gap:6px;">
                            ${escapeHtml(c.name)}
                            ${c.is_primary ? '<span style="font-size:11px;color:#1B7F3B;border:1px solid #1B7F3B66;border-radius:8px;padding:1px 6px;">首要</span>' : ''}
                        </div>
                        <div style="font-size:12px;color:var(--text-secondary);">${roleIcon[c.role] || '👤'} ${escapeHtml(c.role_label || '')}${c.title ? ' · ' + escapeHtml(c.title) : ''}</div>
                    </div>
                    <button class="btn btn-icon btn-sm" onclick="setPrimaryContact(${c.id})" title="设为首要" ${c.is_primary ? 'disabled' : ''}>⭐</button>
                    <button class="btn btn-icon btn-sm" onclick="openContactModal(${c.id})" title="编辑">✎</button>
                    <button class="btn btn-icon btn-sm" onclick="deleteContact(${c.id},'${escapeHtml(c.name)}')" title="删除" style="color:#D70015;">×</button>
                </div>
                <div style="font-size:12px;color:var(--text-secondary);line-height:1.7;">
                    ${c.phone ? '<div>📞 ' + escapeHtml(c.phone) + '</div>' : ''}
                    ${c.mobile ? '<div>📱 ' + escapeHtml(c.mobile) + '</div>' : ''}
                    ${c.email ? '<div>✉️ ' + escapeHtml(c.email) + '</div>' : ''}
                    ${c.wechat ? '<div>💬 ' + escapeHtml(c.wechat) + '</div>' : ''}
                    ${c.department ? '<div>🏢 ' + escapeHtml(c.department) + '</div>' : ''}
                    ${!c.phone && !c.mobile && !c.email && !c.wechat && !c.department ? '<div style="color:var(--text-muted);">暂无联系方式</div>' : ''}
                </div>
            </div>
        `).join('')}</div>`;
}

function openContactModal(contactId = null) {
    const isEdit = !!contactId;
    const c = isEdit ? (contactsData || []).find(x => x.id === contactId) : null;
    const opts = (roleOptions => roleOptions.map(r =>
        `<option value="${r.key}" ${c && c.role === r.key ? 'selected' : ''}>${r.icon} ${escapeHtml(r.label)}</option>`
    ).join(''))(contactRoles.length ? contactRoles : [
        {key:'business',label:'业务对接',icon:'🤝'},{key:'finance',label:'财务对接',icon:'💰'},
        {key:'boss',label:'负责人',icon:'👔'},{key:'tech',label:'技术对接',icon:'🔧'},{key:'other',label:'其他',icon:'👤'}
    ]);
    const body = `
        <div class="form-group"><label class="form-label">姓名 *</label><input class="form-input" id="ct-name" value="${c ? escapeHtml(c.name) : ''}" placeholder="联系人姓名"></div>
        <div class="form-row">
            <div class="form-group"><label class="form-label">角色</label><select class="form-select" id="ct-role">${opts}</select></div>
            <div class="form-group"><label class="form-label">职位</label><input class="form-input" id="ct-title" value="${c ? escapeHtml(c.title) : ''}" placeholder="如：销售经理"></div>
        </div>
        <div class="form-row">
            <div class="form-group"><label class="form-label">手机</label><input class="form-input" id="ct-mobile" value="${c ? escapeHtml(c.mobile) : ''}"></div>
            <div class="form-group"><label class="form-label">座机</label><input class="form-input" id="ct-phone" value="${c ? escapeHtml(c.phone) : ''}"></div>
        </div>
        <div class="form-row">
            <div class="form-group"><label class="form-label">邮箱</label><input class="form-input" id="ct-email" value="${c ? escapeHtml(c.email) : ''}"></div>
            <div class="form-group"><label class="form-label">微信</label><input class="form-input" id="ct-wechat" value="${c ? escapeHtml(c.wechat) : ''}"></div>
        </div>
        <div class="form-group"><label class="form-label">部门</label><input class="form-input" id="ct-department" value="${c ? escapeHtml(c.department) : ''}"></div>
        <label class="fund-check"><input type="checkbox" id="ct-primary" ${c && c.is_primary ? 'checked' : ''}> 设为首要联系人</label>
        <div class="form-group" style="margin-top:10px;"><label class="form-label">备注</label><textarea class="form-input" id="ct-notes" rows="2">${c ? escapeHtml(c.notes) : ''}</textarea></div>
    `;
    const footer = `<button class="btn" onclick="closeModal()">取消</button><button class="btn btn-primary" onclick="saveContact(${isEdit ? c.id : 'null'})">保存</button>`;
    openModal(isEdit ? '编辑联系人' : '添加联系人', body, footer, { width: 560 });
}

async function saveContact(contactId) {
    const payload = {
        name: document.getElementById('ct-name').value.trim(),
        role: document.getElementById('ct-role').value,
        title: document.getElementById('ct-title').value.trim(),
        mobile: document.getElementById('ct-mobile').value.trim(),
        phone: document.getElementById('ct-phone').value.trim(),
        email: document.getElementById('ct-email').value.trim(),
        wechat: document.getElementById('ct-wechat').value.trim(),
        department: document.getElementById('ct-department').value.trim(),
        is_primary: document.getElementById('ct-primary').checked,
        notes: document.getElementById('ct-notes').value.trim(),
    };
    if (!payload.name) { showToast('请填写联系人姓名', 'error'); return; }
    try {
        if (contactId) {
            await api(`/api/contacts/${contactId}`, { method: 'PUT', body: payload });
        } else {
            await api(`/api/customers/${currentCustomerId}/contacts`, { method: 'POST', body: payload });
        }
        closeModal();
        showToast('已保存', 'success');
        await loadAllData();
    } catch (e) { /* api() 已提示 */ }
}

async function deleteContact(contactId, name) {
    if (!confirm(`确定删除联系人「${name}」吗？`)) return;
    try {
        await api(`/api/contacts/${contactId}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        await loadAllData();
    } catch (e) { /* api() 已提示 */ }
}

async function setPrimaryContact(contactId) {
    try {
        await api(`/api/contacts/${contactId}`, { method: 'PUT', body: { is_primary: true } });
        showToast('已设为首要联系人', 'success');
        await loadAllData();
    } catch (e) { /* api() 已提示 */ }
}

// ===== 合作组织：往来账户（在本页直接新增/编辑，挂到该组织）=====
let orgAccountsCache = null;

async function openOrgAccountModal(accountId = null) {
    let a = null;
    if (accountId) {
        try {
            if (!orgAccountsCache) orgAccountsCache = await api('/api/accounts');
            a = (orgAccountsCache.external || []).find(x => x.id === accountId) || null;
        } catch (e) { /* 拉取失败仍允许新增 */ }
    }
    const isEdit = !!a;
    const body = `
        <div class="form-group"><label class="form-label">账户名称 *</label><input class="form-input" id="oa-name" value="${a ? escapeHtml(a.name) : ''}" placeholder="如：中国银行 尾号1234"></div>
        <div class="form-row">
            <div class="form-group"><label class="form-label">账户类型</label><select class="form-select" id="oa-type">
                <option value="public" ${!a || a.account_type === 'public' ? 'selected' : ''}>对公账户</option>
                <option value="private" ${a && a.account_type === 'private' ? 'selected' : ''}>私人账户</option>
            </select></div>
            <div class="form-group"><label class="form-label">开户行</label><input class="form-input" id="oa-bank" value="${a ? escapeHtml(a.bank_name) : ''}" placeholder="如：中国银行深圳分行"></div>
        </div>
        <div class="form-group"><label class="form-label">账号</label><input class="form-input" id="oa-no" value="${a ? escapeHtml(a.account_no) : ''}" placeholder="银行账号"></div>
        <div class="form-row">
            <div class="form-group"><label class="form-label">开户支行</label><input class="form-input" id="oa-branch" value="${a ? escapeHtml(a.bank_branch) : ''}"></div>
            <div class="form-group"><label class="form-label">账户联系人</label><input class="form-input" id="oa-contact" value="${a ? escapeHtml(a.contact) : ''}"></div>
        </div>
        <label class="fund-check"><input type="checkbox" id="oa-default" ${a && a.is_default ? 'checked' : ''}> 设为该组织默认收付账户</label>
        <div class="form-group" style="margin-top:10px;"><label class="form-label">备注</label><textarea class="form-input" id="oa-notes" rows="2">${a ? escapeHtml(a.notes) : ''}</textarea></div>
    `;
    const footer = (isEdit ? '<button class="btn btn-danger" onclick="deleteOrgAccount(' + a.id + ')">删除</button>' : '') +
        `<button class="btn" onclick="closeModal()">取消</button><button class="btn btn-primary" onclick="saveOrgAccount(${isEdit ? a.id : 'null'})">保存</button>`;
    openModal(isEdit ? '编辑往来账户' : '新增往来账户', body, footer, { width: 560 });
}

async function saveOrgAccount(accountId) {
    const payload = {
        name: document.getElementById('oa-name').value.trim(),
        account_type: document.getElementById('oa-type').value,
        bank_name: document.getElementById('oa-bank').value.trim(),
        account_no: document.getElementById('oa-no').value.trim(),
        bank_branch: document.getElementById('oa-branch').value.trim(),
        contact: document.getElementById('oa-contact').value.trim(),
        is_default: document.getElementById('oa-default').checked,
        notes: document.getElementById('oa-notes').value.trim(),
        customer_id: currentCustomerId,
        kind: 'external',
    };
    if (!payload.name) { showToast('请填写账户名称', 'error'); return; }
    try {
        if (accountId) {
            await api(`/api/accounts/${accountId}`, { method: 'PUT', body: payload });
        } else {
            await api('/api/accounts', { method: 'POST', body: payload });
        }
        closeModal();
        orgAccountsCache = null;
        showToast('已保存', 'success');
        await loadAllData();
    } catch (e) { /* api() 已提示 */ }
}

async function deleteOrgAccount(accountId) {
    if (!confirm('确定删除该往来账户吗？')) return;
    try {
        await api(`/api/accounts/${accountId}`, { method: 'DELETE' });
        closeModal();
        orgAccountsCache = null;
        showToast('已删除', 'success');
        await loadAllData();
    } catch (e) { /* api() 已提示 */ }
}

function renderSalesStage() {
    const section = document.getElementById('sales-stage-section');
    if (!section || !customerData) return;

    const currentStage = customerData.sales_stage || 'lead';
    const stageInfo = allSalesStages.find(s => s.key === currentStage);
    if (!stageInfo) return;

    const activeStages = allSalesStages.filter(s => s.step >= 0);
    const currentStep = stageInfo.step;
    const style = stageStyleMap[currentStage] || stageStyleMap.lead;
    const totalSteps = activeStages.length;

    // 生成阶段进度条
    const stagesHTML = activeStages.map((s, idx) => {
        const isCompleted = s.step < currentStep;
        const isCurrent = s.step === currentStep;
        const sStyle = stageStyleMap[s.key] || stageStyleMap.lead;

        let nodeClass = '';
        let nodeStyle = '';
        if (isCompleted) {
            nodeStyle = `background: ${sStyle.color}; border-color: ${sStyle.color}; color: white;`;
        } else if (isCurrent) {
            nodeStyle = `background: ${sStyle.bg}; border-color: ${sStyle.color}; color: ${sStyle.color};
                        box-shadow: 0 0 12px ${sStyle.color}80;`;
        } else {
            nodeStyle = `background: var(--surface-muted); border-color: var(--border); color: var(--text-muted);`;
        }

        const lineColor = idx < currentStep ? sStyle.color : 'var(--border)';

        return `
            <div style="display: flex; flex-direction: column; align-items: center; flex: 1; position: relative;">
                <div style="width: 36px; height: 36px; border-radius: 50%; border: 2px solid;
                            display: flex; align-items: center; justify-content: center;
                            font-size: 14px; font-weight: 600; transition: all 0.3s ease;
                            ${nodeStyle}">
                    ${isCompleted ? '✓' : s.icon}
                </div>
                <div style="margin-top: 8px; font-size: 11px; font-weight: ${isCurrent ? '600' : '400'};
                            color: ${isCurrent ? sStyle.color : isCompleted ? 'var(--text-secondary)' : 'var(--text-muted)'};
                            text-align: center;">
                    ${s.label}
                </div>
                ${idx < activeStages.length - 1 ? `
                    <div style="position: absolute; top: 18px; left: calc(50% + 18px); right: calc(-50% + 18px);
                                height: 2px; background: ${lineColor}; transition: background 0.3s ease;"></div>
                ` : ''}
            </div>
        `;
    }).join('');

    // 当前阶段信息
    const stageChangedText = customerData.stage_changed_at
        ? formatDate(customerData.stage_changed_at)
        : '未记录';

    section.innerHTML = `
        <div style="margin-bottom: 20px; display: flex; align-items: center; gap: 16px;">
            <span class="stage-badge" style="background:${style.bg};color:${style.color};
                        border:1px solid ${style.border}; font-size: 14px; padding: 6px 16px;
                        border-radius: 20px; font-weight: 600;">
                ${stageInfo.icon} 当前阶段：${stageInfo.label}
            </span>
            <span style="font-size: 12px; color: var(--text-muted);">
                最近变更：${stageChangedText}
            </span>
        </div>
        <div style="display: flex; align-items: flex-start; padding: 0 10px;">
            ${stagesHTML}
        </div>
        ${currentStage === 'lost' ? `
            <div style="margin-top: 16px; padding: 12px; background: rgba(239, 68, 68, 0.1);
                        border-left: 3px solid #D70015; border-radius: 4px; font-size: 13px;
                        color: var(--text-secondary);">
                ⚠️ 该客户已标记为流失，可在推进阶段中重新激活
            </div>
        ` : ''}
    `;
}

// 打开阶段变更弹窗
function openStageChangeModal() {
    const currentStage = customerData.sales_stage || 'lead';
    const activeStages = allSalesStages.filter(s => s.step >= 0);
    const currentStep = allSalesStages.find(s => s.key === currentStage)?.step ?? 0;

    const stageOptions = allSalesStages.map(s => {
        const sStyle = stageStyleMap[s.key] || stageStyleMap.lead;
        const isCurrent = s.key === currentStage;
        return `
            <div class="stage-option" data-stage="${s.key}"
                 style="padding: 12px 16px; border: 2px solid ${isCurrent ? sStyle.color : 'var(--border)'};
                        border-radius: 8px; cursor: pointer; display: flex; align-items: center;
                        justify-content: space-between; margin-bottom: 8px; transition: all 0.2s ease;
                        background: ${isCurrent ? sStyle.bg : 'transparent'};"
                 onclick="selectStageOption('${s.key}')"
                 onmouseover="this.style.borderColor='${sStyle.color}';"
                 onmouseout="this.style.borderColor='${isCurrent ? sStyle.color : 'var(--border)'}';">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 20px;">${s.icon}</span>
                    <div>
                        <div style="font-weight: 600; color: var(--text-primary);">${s.label}</div>
                        <div style="font-size: 11px; color: var(--text-muted);">
                            ${s.step >= 0 ? `第 ${s.step + 1} 阶段` : '流失状态'}
                        </div>
                    </div>
                </div>
                ${isCurrent ? `<span style="font-size: 11px; color: ${sStyle.color}; font-weight: 600;">当前</span>` : ''}
            </div>
        `;
    }).join('');

    const html = `
        <div style="margin-bottom: 16px;">
            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 8px;">
                选择新的销售阶段：
            </div>
            ${stageOptions}
        </div>
        <div style="display: flex; justify-content: flex-end; gap: 8px;">
            <button class="btn" onclick="closeModal()">取消</button>
            <button class="btn btn-primary" id="stage-confirm-btn" onclick="confirmStageChange()" disabled>
                确认变更
            </button>
        </div>
    `;

    document.getElementById('modal-title').textContent = '🔄 变更销售阶段';
    document.getElementById('modal-body').innerHTML = html;
    document.getElementById('modal-overlay').classList.remove('hidden');

    window._selectedStage = currentStage;
}

// 选择阶段选项
function selectStageOption(stageKey) {
    window._selectedStage = stageKey;

    // 更新选中样式
    document.querySelectorAll('.stage-option').forEach(el => {
        const key = el.dataset.stage;
        const style = stageStyleMap[key] || stageStyleMap.lead;
        const isSelected = key === stageKey;
        el.style.borderColor = isSelected ? style.color : 'var(--border)';
        el.style.background = isSelected ? style.bg : 'transparent';
    });

    // 启用确认按钮
    const currentStage = customerData.sales_stage || 'lead';
    document.getElementById('stage-confirm-btn').disabled = stageKey === currentStage;
}

// 确认阶段变更
async function confirmStageChange() {
    const newStage = window._selectedStage;
    const currentStage = customerData.sales_stage || 'lead';
    if (newStage === currentStage) return;

    const btn = document.getElementById('stage-confirm-btn');
    btn.disabled = true;
    btn.textContent = '变更中...';

    try {
        const result = await api(`/api/customers/${currentCustomerId}/stage`, {
            method: 'PUT',
            body: { sales_stage: newStage }
        });

        if (result.success) {
            customerData = result.customer;
            renderSalesStage();
            renderHeader();
            closeModal();
            showToast(`阶段已变更为 ${allSalesStages.find(s => s.key === newStage)?.label || newStage}`, 'success');
        }
    } catch (e) {
        btn.disabled = false;
        btn.textContent = '确认变更';
    }
}

// 渲染关系列表
function renderRelationships() {
    const rels = customerData.relationships || [];
    const section = document.getElementById('relationships-section');

    if (rels.length === 0) {
        section.innerHTML = `
            <div class="empty-state" style="padding: 20px 0;">
                <div class="empty-state-icon">🔗</div>
                <div style="font-size: 13px;">暂无关系记录，点击"添加关系"开始构建关系网络</div>
            </div>
        `;
        return;
    }

    // 按关系类型分组
    const grouped = {};
    rels.forEach(r => {
        const type = r.type;
        if (!grouped[type]) grouped[type] = [];
        grouped[type].push(r);
    });

    const typeLabelMap = {};
    allRelationshipTypes.forEach(t => {
        typeLabelMap[t.key] = t.label;
    });

    const html = Object.entries(grouped).map(([type, items]) => `
        <div style="margin-bottom: 16px;">
            <div style="font-size: 13px; color: #5B6470; margin-bottom: 8px; font-weight: 500;">
                ${typeLabelMap[type] || type} (${items.length})
            </div>
            ${items.map(r => renderRelationshipItem(r)).join('')}
        </div>
    `).join('');

    section.innerHTML = html;
}

function renderRelationshipItem(rel) {
    const other = rel.related_customer;
    const strengthStars = Array(5).fill(0).map((_, i) =>
        `<span class="${i < rel.strength ? 'active' : ''}">★</span>`
    ).join('');

    const typeInfo = allRelationshipTypes.find(t => t.key === rel.type);
    const typeLabel = typeInfo ? typeInfo.label : rel.type;
    const icon = typeInfo ? typeInfo.icon : '🔗';

    // 关系方向描述
    let directionText = '';
    if (rel.direction === 'directed') {
        directionText = rel.is_outgoing ? '→' : '←';
    }

    return `
        <div class="relationship-item">
            <div class="avatar avatar-sm" style="background: ${getAvatarColor(other.name)}">
                ${getInitials(other.name)}
            </div>
            <div style="flex: 1; min-width: 0;">
                <div style="display: flex; align-items: center; gap: 6px; margin-bottom: 2px;">
                    <a href="/customers/${other.id}" style="font-weight: 500; color: #1d1d1f; text-decoration: none;">
                        ${escapeHtml(other.name)}
                    </a>
                    <span class="rel-type-badge">${icon} ${typeLabel} ${directionText}</span>
                </div>
                <div style="font-size: 12px; color: #6B7280;">
                    ${escapeHtml(other.company || other.title || '—')}
                </div>
                ${rel.notes ? `<div style="font-size: 12px; color: #5B6470; margin-top: 4px;">${escapeHtml(rel.notes)}</div>` : ''}
            </div>
            <div class="rel-strength" title="关系强度: ${rel.strength}/5">
                ${strengthStars}
            </div>
            <button class="btn btn-icon btn-sm" onclick="deleteRelationship(${rel.id})" title="删除关系" style="color: #D70015;">
                ×
            </button>
        </div>
    `;
}

// 渲染合同记录
function renderContracts() {
    const section = document.getElementById('contracts-section');
    if (!section || !customerData) return;

    // 异步加载合同列表
    api(`/api/contracts?customer_id=${currentCustomerId}&per_page=5`).then(res => {
        const contracts = Array.isArray(res) ? res : (res.contracts || []);
        const total = res.total || contracts.length;

        // 更新标题数量
        const header = section.previousElementSibling;
        if (header) {
            const titleEl = header.querySelector('.detail-section-title');
            if (titleEl) {
                titleEl.innerHTML = `📄 合同记录 <span style="color: var(--text-primary); font-size: 11px;">[${total}]</span>`;
            }
        }

        if (contracts.length === 0) {
            section.innerHTML = `
                <div style="text-align: center; padding: 20px 0;">
                    <div style="font-size: 32px; margin-bottom: 8px; opacity: 0.4;">📄</div>
                    <div style="font-size: 12px; color: var(--text-muted);">暂无合同记录</div>
                </div>
            `;
            return;
        }

        section.innerHTML = contracts.map(c => {
            const status = c.status_info || {label: c.status, icon: '📝', color: '#666'};
            const start = c.start_date ? c.start_date.substring(0, 10) : '-';
            const end = c.end_date ? c.end_date.substring(0, 10) : '-';
            return `
            <div class="order-card" onclick="goToContractDetail(${c.id})" style="padding: 12px; border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 8px; cursor: pointer;">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <div style="font-family: var(--font-mono); color: var(--text-primary); font-size: 12px;">${escapeHtml(c.contract_no)}</div>
                        <div style="font-size: 14px; font-weight: 600; margin-top: 2px;">${escapeHtml(c.title)}</div>
                    </div>
                    <span style="font-size: 12px; color: ${status.color};">${status.icon} ${status.label}</span>
                </div>
                <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 6px;">
                    <span style="color: var(--red-ink); font-weight: 600; font-size: 14px;">¥${parseFloat(c.total_amount).toFixed(2)}</span>
                    <span style="font-size: 11px; color: var(--text-tertiary);">${start} ~ ${end}</span>
                </div>
            </div>
            `;
        }).join('');
    }).catch(err => {
        section.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-tertiary); font-size: 13px;">加载失败</div>`;
    });
}

function viewAllCustomerContracts() {
    const url = `/contracts?customer_id=${currentCustomerId}`;
    if (typeof spaNavigate === 'function') {
        spaNavigate(url);
    } else {
        window.location.href = url;
    }
}

function goToContractDetail(id) {
    const url = `/contracts/${id}`;
    if (typeof spaNavigate === 'function') {
        spaNavigate(url);
    } else {
        window.location.href = url;
    }
}

// 渲染订单记录
function renderOrders() {
    const section = document.getElementById('orders-section');
    if (!section || !customerData) return;

    const orders = customerData.recent_orders || [];
    const orderCount = customerData.order_count || 0;

    // 更新标题（带数量）
    const header = section.previousElementSibling;
    if (header) {
        const titleEl = header.querySelector('.detail-section-title');
        if (titleEl) {
            titleEl.innerHTML = `🧾 订单记录 <span style="color: var(--text-primary); font-size: 11px;">[${orderCount}]</span>`;
        }
    }

    if (orders.length === 0) {
        section.innerHTML = `
            <div style="text-align: center; padding: 20px 0;">
                <div style="font-size: 32px; margin-bottom: 8px; opacity: 0.4;">🧾</div>
                <div style="font-size: 12px; color: var(--text-muted);">暂无订单记录</div>
            </div>
        `;
        return;
    }

    section.innerHTML = orders.map(o => {
        const color = o.status_info ? o.status_info.color : '#5B6470';
        const label = o.status_info ? o.status_info.label : '未知';
        const icon = o.status_info ? o.status_info.icon : '🧾';
        const date = o.order_date ? o.order_date.slice(0, 10) : '';

        return `
            <div style="padding: 12px 0; border-bottom: 1px dashed rgba(0, 113, 168, 0.065); cursor: pointer;"
                 onclick="goToOrderFromCustomer(${o.id})"
                 onmouseover="this.style.background='rgba(0, 113, 168, 0.043)'; this.style.margin='0 -12px'; this.style.paddingLeft='12px'; this.style.paddingRight='12px';"
                 onmouseout="this.style.background=''; this.style.margin=''; this.style.paddingLeft='0'; this.style.paddingRight='0';">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                    <span style="font-family: var(--font-mono); font-size: 12px; color: var(--text-primary); font-weight: 600;">
                        ${escapeHtml(o.order_no)}
                    </span>
                    <span style="font-size: 10px; padding: 2px 8px; border: 1px solid ${color}; color: ${color}; font-family: var(--font-display); letter-spacing: 0.5px; text-shadow: 0 0 4px ${color};">
                        ${icon} ${label}
                    </span>
                </div>
                <div style="display: flex; justify-content: space-between; align-items: flex-end;">
                    <div>
                        <div style="font-size: 11px; color: var(--text-secondary); margin-bottom: 2px;">
                            ${o.item_count || 0} 件商品
                        </div>
                        <div style="font-size: 10px; color: var(--text-muted);">
                            ${date}
                        </div>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-size: 16px; font-weight: 700; color: var(--text-primary); text-shadow: 0 0 8px rgba(27, 127, 59, 0.22); margin-bottom: 4px;">
                            ¥${(o.total_amount || 0).toLocaleString()}
                        </div>
                        <span style="font-size: 10px; color: var(--text-primary); font-family: var(--font-mono);">查看 →</span>
                    </div>
                </div>
            </div>
        `;
    }).join('');

    // 查看更多按钮（如果还有更多订单）
    if (orderCount > orders.length) {
        section.innerHTML += `
            <div style="text-align: center; padding-top: 12px;">
                <button class="btn btn-sm" onclick="viewAllCustomerOrders()">
                    查看全部 ${orderCount} 个订单 →
                </button>
            </div>
        `;
    }
}

// 跳转到订单详情
function goToOrderFromCustomer(orderId) {
    if (typeof spaNavigate === 'function') {
        spaNavigate(`/orders/${orderId}`);
    } else {
        window.location.href = `/orders/${orderId}`;
    }
}

// 跳转到该客户的全部订单列表
function viewAllCustomerOrders() {
    const url = `/orders?customer_id=${currentCustomerId}`;
    if (typeof spaNavigate === 'function') {
        spaNavigate(url);
    } else {
        window.location.href = url;
    }
}

// 渲染互动记录
function renderInteractions() {
    api(`/api/customers/${currentCustomerId}/interactions`).then(data => {
        const section = document.getElementById('interactions-section');

        if (data.length === 0) {
            section.innerHTML = `
                <div class="empty-state" style="padding: 20px 0;">
                    <div class="empty-state-icon">📝</div>
                    <div style="font-size: 13px;">暂无互动记录</div>
                </div>
            `;
            return;
        }

        const typeMap = {
            'call': { label: '电话', color: '#0A84FF' },
            'email': { label: '邮件', color: '#6D28D9' },
            'meeting': { label: '会议', color: '#1B7F3B' },
            'note': { label: '备注', color: '#B45309' },
            'task': { label: '任务', color: '#D70015' },
        };

        section.innerHTML = data.map(i => {
            const type = typeMap[i.type] || typeMap.note;
            return `
                <div class="interaction-item">
                    <div class="interaction-header">
                        <span class="interaction-type" style="background: ${type.color}20; color: ${type.color};">
                            ${type.label}
                        </span>
                        <span class="interaction-date">${formatDate(i.interaction_date)}</span>
                    </div>
                    ${i.title ? `<div class="interaction-title">${escapeHtml(i.title)}</div>` : ''}
                    ${i.content ? `<div class="interaction-content">${escapeHtml(i.content)}</div>` : ''}
                    <div style="text-align: right; margin-top: 6px;">
                        <button class="btn btn-icon btn-sm" onclick="deleteInteraction(${i.id})"
                                style="font-size: 11px; color: #D70015;">删除</button>
                    </div>
                </div>
            `;
        }).join('');
    }).catch(() => {});
}

// 渲染标签
function renderTags() {
    const tags = customerData.tags || [];
    const section = document.getElementById('tags-section');

    if (tags.length === 0) {
        section.innerHTML = '<div style="color: #6B7280; font-size: 13px;">暂无标签</div>';
        return;
    }

    section.innerHTML = tags.map(t => tagChipHtml(t, '')).join('');
}

// 渲染关系统计
function renderRelStats() {
    const rels = customerData.relationships || [];
    const section = document.getElementById('rel-stats-section');

    const typeCount = {};
    rels.forEach(r => {
        typeCount[r.type] = (typeCount[r.type] || 0) + 1;
    });

    const typeLabelMap = {};
    allRelationshipTypes.forEach(t => {
        typeLabelMap[t.key] = t.label;
    });

    const total = rels.length;
    const avgStrength = total > 0
        ? (rels.reduce((sum, r) => sum + r.strength, 0) / total).toFixed(1)
        : 0;

    const html = `
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px;">
            <div style="text-align: center; padding: 12px; background: #f9fafb; border-radius: 8px;">
                <div style="font-size: 24px; font-weight: 600; color: #0A84FF;">${total}</div>
                <div style="font-size: 12px; color: #5B6470;">总关系数</div>
            </div>
            <div style="text-align: center; padding: 12px; background: #f9fafb; border-radius: 8px;">
                <div style="font-size: 24px; font-weight: 600; color: #B45309;">${avgStrength}</div>
                <div style="font-size: 12px; color: #5B6470;">平均强度</div>
            </div>
        </div>
        ${Object.keys(typeCount).length > 0 ? `
            <div style="font-size: 13px; font-weight: 500; margin-bottom: 8px; color: #374151;">关系类型分布</div>
            ${Object.entries(typeCount).map(([type, count]) => `
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; font-size: 13px;">
                    <span style="color: #5B6470;">${typeLabelMap[type] || type}</span>
                    <span style="font-weight: 500;">${count}</span>
                </div>
            `).join('')}
        ` : ''}
    `;

    section.innerHTML = html;
}

// 渲染时间信息
function renderTimeInfo() {
    const c = customerData;
    document.getElementById('time-info').innerHTML = `
        <ul class="info-list">
            <li>
                <span class="info-label">创建时间</span>
                <span class="info-value">${formatDate(c.created_at)}</span>
            </li>
            <li>
                <span class="info-label">更新时间</span>
                <span class="info-value">${formatDate(c.updated_at)}</span>
            </li>
        </ul>
    `;
}

// ========== 添加关系 ==========

function openAddRelationshipModal() {
    const typeOptions = allRelationshipTypes.map(t =>
        `<option value="${t.key}" data-direction="${t.direction}">${t.icon} ${t.label}</option>`
    ).join('');

    const content = `
        <div class="form-group">
            <label class="form-label">关联客户 *</label>
            <select class="form-select" id="rel-customer">
                <option value="">请选择客户（可点右侧放大镜搜索或新增）</option>
            </select>
        </div>
        <div class="form-group">
            <label class="form-label">关系类型 *</label>
            <select class="form-select" id="rel-type" onchange="updateDirectionHint()">
                ${typeOptions}
            </select>
            <div class="form-hint" id="rel-direction-hint">无向关系：双方互为该关系</div>
        </div>
        <div class="form-group">
            <label class="form-label">关系方向</label>
            <select class="form-select" id="rel-direction">
                <option value="undirected">无向（互为关系）</option>
                <option value="outgoing">我 → 对方（主动关系）</option>
                <option value="incoming">对方 → 我（被动关系）</option>
            </select>
        </div>
        <div class="form-group">
            <label class="form-label">关系强度</label>
            <select class="form-select" id="rel-strength">
                <option value="5">⭐⭐⭐⭐⭐ 非常强</option>
                <option value="4">⭐⭐⭐⭐ 强</option>
                <option value="3" selected>⭐⭐⭐ 一般</option>
                <option value="2">⭐⭐ 弱</option>
                <option value="1">⭐ 很弱</option>
            </select>
        </div>
        <div class="form-group">
            <label class="form-label">关系说明</label>
            <textarea class="form-textarea" id="rel-notes" rows="2" placeholder="例如：通过XX展会认识，对产品A感兴趣"></textarea>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveRelationship()">添加</button>
    `;

    openModal('添加关系', content, footer);
    // 关联客户走放大镜，排除当前客户自己
    EntityPicker.attach(document.getElementById('rel-customer'), 'customer', {
        params: { exclude_id: currentCustomerId },
    });
    updateDirectionHint();
}

function updateDirectionHint() {
    const select = document.getElementById('rel-type');
    const option = select.options[select.selectedIndex];
    const direction = option.dataset.direction;
    const hint = document.getElementById('rel-direction-hint');

    if (direction === 'directed') {
        hint.textContent = '有向关系：请在下方设置关系方向';
    } else {
        hint.textContent = '无向关系：双方互为该关系';
    }
}

function saveRelationship() {
    const otherId = parseInt(document.getElementById('rel-customer').value);
    const relType = document.getElementById('rel-type').value;
    const directionVal = document.getElementById('rel-direction').value;
    const strength = parseInt(document.getElementById('rel-strength').value);
    const notes = document.getElementById('rel-notes').value.trim();

    const typeOption = document.querySelector(`#rel-type option[value="${relType}"]`);
    const defaultDirection = typeOption ? typeOption.dataset.direction : 'undirected';

    // 确定 from 和 to
    let fromId, toId, direction;
    if (directionVal === 'outgoing' || defaultDirection === 'directed') {
        fromId = currentCustomerId;
        toId = otherId;
        direction = 'directed';
    } else if (directionVal === 'incoming') {
        fromId = otherId;
        toId = currentCustomerId;
        direction = 'directed';
    } else {
        fromId = currentCustomerId;
        toId = otherId;
        direction = 'undirected';
    }

    api('/api/relationships', {
        method: 'POST',
        body: {
            from_customer_id: fromId,
            to_customer_id: toId,
            rel_type: relType,
            direction: direction,
            strength: strength,
            notes: notes,
        }
    }).then(() => {
        showToast('关系添加成功', 'success');
        closeModal();
        loadAllData();
        loadStats();
    }).catch(() => {});
}

function deleteRelationship(relId) {
    if (!confirm('确定要删除这条关系吗？')) return;
    api(`/api/relationships/${relId}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        loadAllData();
        loadStats();
    }).catch(() => {});
}

// ========== 互动记录 ==========

function openAddInteractionModal() {
    const content = `
        <div class="form-group">
            <label class="form-label">类型</label>
            <select class="form-select" id="int-type">
                <option value="note">📝 备注</option>
                <option value="call">📞 电话</option>
                <option value="email">📧 邮件</option>
                <option value="meeting">🤝 会议</option>
                <option value="task">✅ 任务</option>
            </select>
        </div>
        <div class="form-group">
            <label class="form-label">标题</label>
            <input type="text" class="form-input" id="int-title" placeholder="简短描述">
        </div>
        <div class="form-group">
            <label class="form-label">内容</label>
            <textarea class="form-textarea" id="int-content" rows="4" placeholder="详细内容..."></textarea>
        </div>
        <div class="form-group">
            <label class="form-label">日期</label>
            <input type="datetime-local" class="form-input" id="int-date">
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveInteraction()">保存</button>
    `;

    openModal('添加互动记录', content, footer);

    // 默认当前时间
    document.getElementById('int-date').value = localDateTimeValue();
}

function saveInteraction() {
    const type = document.getElementById('int-type').value;
    const title = document.getElementById('int-title').value.trim();
    const content = document.getElementById('int-content').value.trim();
    const date = document.getElementById('int-date').value;

    if (!title && !content) {
        showToast('请填写标题或内容', 'error');
        return;
    }

    api(`/api/customers/${currentCustomerId}/interactions`, {
        method: 'POST',
        body: {
            type,
            title,
            content,
            // 直接传 input 里的本地时间字符串（后端按北京时间存），不要再转 UTC
            interaction_date: date || null,
        }
    }).then(() => {
        showToast('记录添加成功', 'success');
        closeModal();
        renderInteractions();
    }).catch(() => {});
}

function deleteInteraction(id) {
    if (!confirm('确定删除这条记录吗？')) return;
    api(`/api/interactions/${id}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        renderInteractions();
    }).catch(() => {});
}

// ========== 删除客户 ==========

function deleteCustomerAction() {
    if (!confirm(`确定要删除客户"${customerData.name}"吗？\n所有关系和互动记录都将被删除，此操作不可撤销！`)) {
        return;
    }
    api(`/api/customers/${currentCustomerId}`, { method: 'DELETE' }).then(() => {
        showToast('客户已删除', 'success');
        setTimeout(() => {
            if (window.SpaRouter) { window.SpaRouter.navigateTo('/customers'); } else { window.location.href = '/customers'; }
        }, 1000);
    }).catch(() => {});
}

// ========== 编辑客户（复用 customers.js 中的逻辑，这里重写一下）==========

function openCustomerModal(customerId) {
    const isEdit = !!customerId;
    const title = isEdit ? '编辑客户' : '新建客户';

    const tagsOptions = allTags.map(t =>
        `<label style="display: inline-flex; align-items: center; gap: 4px; margin-right: 12px; margin-bottom: 6px;">
            <input type="checkbox" value="${t.id}" name="tag_ids" class="tag-checkbox">
            ${tagChipHtml(t)}
        </label>`
    ).join('');

    const content = `
        <form id="customer-form">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">姓名 *</label>
                    <input type="text" class="form-input" id="f-name" required>
                </div>
                <div class="form-group">
                    <label class="form-label">公司</label>
                    <input type="text" class="form-input" id="f-company">
                </div>
            </div>
            <div class="form-group">
                <label class="form-label">统一社会信用代码</label>
                <input type="text" class="form-input" id="f-tax-no" placeholder="18 位统一社会信用代码，开票用，可留空">
            </div>

            <div class="form-group">
                <label class="own-toggle">
                    <input type="checkbox" id="f-own-company">
                    <span>
                        <strong>本公司（合同供方）</strong>
                        <small>勾选后可在新建合同时作为「乙方（供方 · 本公司）」选择；可以标记多条，默认带出最早的一条。</small>
                    </span>
                </label>
            </div>

            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">开户银行</label>
                    <input type="text" class="form-input" id="f-bank-name" placeholder="本公司收款银行，供合同使用">
                </div>
                <div class="form-group">
                    <label class="form-label">银行账号</label>
                    <input type="text" class="form-input" id="f-bank-account" placeholder="供合同使用">
                </div>
            </div>

            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">职位</label>
                    <input type="text" class="form-input" id="f-title">
                </div>
                <div class="form-group">
                    <label class="form-label">优先级</label>
                    <select class="form-select" id="f-priority">
                        <option value="5">⭐⭐⭐⭐⭐ 最高</option>
                        <option value="4">⭐⭐⭐⭐ 高</option>
                        <option value="3" selected>⭐⭐⭐ 普通</option>
                        <option value="2">⭐⭐ 低</option>
                        <option value="1">⭐ 最低</option>
                    </select>
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">电话</label>
                    <input type="text" class="form-input" id="f-phone">
                </div>
                <div class="form-group">
                    <label class="form-label">邮箱</label>
                    <input type="email" class="form-input" id="f-email">
                </div>
            </div>
            <div class="form-group">
                <label class="form-label">地址</label>
                <input type="text" class="form-input" id="f-address">
            </div>
            <div class="form-group">
                <label class="form-label">网站</label>
                <input type="text" class="form-input" id="f-website">
            </div>
            <div class="form-group">
                <label class="form-label">状态</label>
                <select class="form-select" id="f-status">
                    <option value="active">活跃</option>
                    <option value="potential">潜在</option>
                    <option value="inactive">不活跃</option>
                </select>
            </div>
            <div class="form-group">
                <label class="form-label">标签</label>
                <div>${tagsOptions}</div>
            </div>
            <div class="form-group">
                <label class="form-label">备注</label>
                <textarea class="form-textarea" id="f-notes" rows="3"></textarea>
            </div>
        </form>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveCustomerEdit(${customerId})">保存</button>
    `;

    openModal(title, content, footer);

    if (isEdit) {
        const c = customerData;
        document.getElementById('f-name').value = c.name || '';
        document.getElementById('f-company').value = c.company || '';
        document.getElementById('f-tax-no').value = c.tax_no || '';
        const ownCb = document.getElementById('f-own-company');
        if (ownCb) ownCb.checked = !!c.is_own_company;
        document.getElementById('f-bank-name').value = c.bank_name || '';
        document.getElementById('f-bank-account').value = c.bank_account || '';
        document.getElementById('f-title').value = c.title || '';
        document.getElementById('f-phone').value = c.phone || '';
        document.getElementById('f-email').value = c.email || '';
        document.getElementById('f-address').value = c.address || '';
        document.getElementById('f-website').value = c.website || '';
        const _pr = parseInt(c.priority, 10);
            document.getElementById('f-priority').value = (_pr >= 1 && _pr <= 5) ? _pr : 3;
        document.getElementById('f-status').value = c.status;
        document.getElementById('f-notes').value = c.notes || '';

        const tagIds = (c.tags || []).map(t => t.id);
        document.querySelectorAll('.tag-checkbox').forEach(cb => {
            cb.checked = tagIds.includes(parseInt(cb.value));
        });
    }
}

function saveCustomerEdit(customerId) {
    const name = document.getElementById('f-name').value.trim();
    if (!name) {
        showToast('请输入客户姓名', 'error');
        return;
    }

    const tagIds = Array.from(document.querySelectorAll('.tag-checkbox:checked'))
        .map(cb => parseInt(cb.value));

    const data = {
        name,
        company: document.getElementById('f-company').value.trim(),
        tax_no: document.getElementById('f-tax-no').value.trim(),
        is_own_company: !!(document.getElementById('f-own-company') || {}).checked,
        bank_name: document.getElementById('f-bank-name').value.trim(),
        bank_account: document.getElementById('f-bank-account').value.trim(),
        title: document.getElementById('f-title').value.trim(),
        phone: document.getElementById('f-phone').value.trim(),
        email: document.getElementById('f-email').value.trim(),
        address: document.getElementById('f-address').value.trim(),
        website: document.getElementById('f-website').value.trim(),
        priority: parseInt(document.getElementById('f-priority').value) || 3,
        status: document.getElementById('f-status').value,
        notes: document.getElementById('f-notes').value.trim(),
        tag_ids: tagIds,
    };

    api(`/api/customers/${customerId}`, { method: 'PUT', body: data }).then(() => {
        showToast('更新成功', 'success');
        closeModal();
        loadAllData();
    }).catch(() => {});
}

// ========== 人物画像 A-F 综合评级 ==========

function renderProfileGrade() {
    const badge = document.getElementById('profile-grade-badge');
    const banner = document.getElementById('profile-grade-banner');
    if (!customerProfile) return;

    const grade = customerProfile.grade || 'F';
    const info = customerProfile.grade_info || { name: grade + ' 级', color: '#888780', desc: '', advice: '' };
    const score = customerProfile.score != null ? customerProfile.score : '—';
    const manual = customerProfile.grade_manual;
    const color = info.color || '#888780';

    if (badge) {
        badge.innerHTML = `<span style="display:inline-flex;align-items:center;justify-content:center;
            min-width:26px;height:26px;padding:0 7px;border-radius:8px;
            background:${color};color:#fff;font-size:14px;font-weight:600;
            vertical-align:middle;margin-left:6px;">${escapeHtml(grade)}</span>`;
    }

    if (banner) {
        banner.innerHTML = `
            <div style="display:flex;align-items:center;gap:14px;padding:12px 16px;
                        border:1px solid var(--border-color);border-radius:var(--radius-lg);
                        background:rgba(255,255,255,0.5);">
                <div style="flex:0 0 auto;width:52px;height:52px;border-radius:14px;
                            background:${color};color:#fff;display:flex;align-items:center;
                            justify-content:center;font-size:26px;font-weight:600;box-shadow:var(--shadow-xs);">
                    ${escapeHtml(grade)}
                </div>
                <div style="flex:1 1 auto;min-width:0;">
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:3px;">
                        <span style="font-size:14px;font-weight:600;color:var(--text-primary);">${escapeHtml(info.name || (grade + ' 级'))}</span>
                        <span style="font-size:12px;color:var(--text-secondary);">综合分 ${score} / 10</span>
                        ${manual ? '<span style="font-size:11px;color:var(--text-tertiary);border:1px solid var(--border-color);border-radius:6px;padding:1px 6px;">手动指定</span>' : '<span style="font-size:11px;color:var(--text-tertiary);border:1px solid var(--border-color);border-radius:6px;padding:1px 6px;">自动评级</span>'}
                    </div>
                    <div style="font-size:12px;color:var(--text-secondary);line-height:1.5;">${escapeHtml(info.desc || '')}</div>
                </div>
                <div style="flex:0 1 260px;font-size:12px;color:var(--text-secondary);line-height:1.5;
                            padding-left:14px;border-left:1px solid var(--border-color);">
                    <span style="color:var(--text-primary);">经营建议 · </span>${escapeHtml(info.advice || '')}
                </div>
            </div>`;
    }
}

// ========== 雷达图渲染 ==========

function renderRadarChart() {
    const canvas = document.getElementById('radar-canvas');
    if (!canvas || !customerProfile || radarMetrics.length === 0) return;

    // ---- 按设备像素比放大画布，否则 retina 屏上文字和线条都是虚的 ----
    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth || 400;
    const cssH = canvas.clientHeight || cssW;
    if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
        canvas.width = Math.round(cssW * dpr);
        canvas.height = Math.round(cssH * dpr);
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);   // 之后全部按 CSS 像素坐标绘制

    const w = cssW;
    const h = cssH;
    const cx = w / 2;
    const cy = h / 2;
    const maxRadius = Math.min(w, h) * 0.34;
    const numAxes = radarMetrics.length;

    ctx.clearRect(0, 0, w, h);

    // ---- 网格（4 层，纯灰）----
    for (let level = 4; level >= 1; level--) {
        const r = maxRadius * (level / 4);
        ctx.beginPath();
        for (let i = 0; i < numAxes; i++) {
            const angle = (Math.PI * 2 * i / numAxes) - Math.PI / 2;
            const x = cx + Math.cos(angle) * r;
            const y = cy + Math.sin(angle) * r;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.closePath();
        if (level === 4) {
            ctx.fillStyle = 'rgba(0, 0, 0, 0.015)';
            ctx.fill();
        }
        ctx.strokeStyle = level === 4 ? 'rgba(0, 0, 0, 0.16)' : 'rgba(0, 0, 0, 0.06)';
        ctx.lineWidth = 1;
        ctx.stroke();
    }

    // ---- 轴线 ----
    for (let i = 0; i < numAxes; i++) {
        const angle = (Math.PI * 2 * i / numAxes) - Math.PI / 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(cx + Math.cos(angle) * maxRadius, cy + Math.sin(angle) * maxRadius);
        ctx.strokeStyle = 'rgba(0, 0, 0, 0.07)';
        ctx.lineWidth = 1;
        ctx.stroke();
    }

    // ---- 数据多边形 ----
    ctx.beginPath();
    for (let i = 0; i < numAxes; i++) {
        const metric = radarMetrics[i];
        const value = customerProfile[metric.key] || 5;
        const ratio = value / 10;
        const angle = (Math.PI * 2 * i / numAxes) - Math.PI / 2;
        const r = maxRadius * ratio;
        const x = cx + Math.cos(angle) * r;
        const y = cy + Math.sin(angle) * r;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    }
    ctx.closePath();

    const gradient = ctx.createRadialGradient(cx, cy, 0, cx, cy, maxRadius);
    gradient.addColorStop(0, 'rgba(10, 132, 255, 0.18)');
    gradient.addColorStop(1, 'rgba(10, 132, 255, 0.05)');
    ctx.fillStyle = gradient;
    ctx.fill();

    ctx.strokeStyle = '#0A84FF';
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.stroke();

    // ---- 数据点：统一系统蓝，不做彩虹色 ----
    for (let i = 0; i < numAxes; i++) {
        const metric = radarMetrics[i];
        const value = customerProfile[metric.key] || 5;
        const ratio = value / 10;
        const angle = (Math.PI * 2 * i / numAxes) - Math.PI / 2;
        const r = maxRadius * ratio;
        const x = cx + Math.cos(angle) * r;
        const y = cy + Math.sin(angle) * r;

        ctx.beginPath();
        ctx.arc(x, y, 4.5, 0, Math.PI * 2);
        ctx.fillStyle = '#ffffff';
        ctx.fill();
        ctx.strokeStyle = '#0A84FF';
        ctx.lineWidth = 2;
        ctx.stroke();
    }

    // ---- 轴标签：深灰文字，无发光 ----
    ctx.textBaseline = 'middle';
    for (let i = 0; i < numAxes; i++) {
        const metric = radarMetrics[i];
        const value = customerProfile[metric.key] || 5;
        const angle = (Math.PI * 2 * i / numAxes) - Math.PI / 2;
        const labelRadius = maxRadius + 26;
        const x = cx + Math.cos(angle) * labelRadius;
        const y = cy + Math.sin(angle) * labelRadius;

        const cos = Math.cos(angle);
        let textAlign = 'center';
        if (cos > 0.5) textAlign = 'left';
        else if (cos < -0.5) textAlign = 'right';

        ctx.textAlign = textAlign;
        const offsetX = cos > 0.5 ? 4 : (cos < -0.5 ? -4 : 0);

        ctx.font = '600 12px -apple-system, "PingFang SC", "Helvetica Neue", sans-serif';
        ctx.fillStyle = '#1d1d1f';
        ctx.fillText(metric.label, x + offsetX, y - 7);

        ctx.font = '500 11px -apple-system, "PingFang SC", sans-serif';
        ctx.fillStyle = '#8e8e93';
        ctx.fillText(`${value}/10`, x + offsetX, y + 9);
    }

    // ---- 中心点：一个安静的小圆点 ----
    ctx.beginPath();
    ctx.arc(cx, cy, 3, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(0, 0, 0, 0.045)';
    ctx.fill();
}

// ========== 应对策略渲染 ==========

function renderProfileStrategy() {
    const section = document.getElementById('profile-strategy-section');
    if (!customerProfile) return;

    const strategy = customerProfile.strategy || '暂无应对策略，点击"编辑画像"添加';
    const strengths = customerProfile.strengths || '';
    const weaknesses = customerProfile.weaknesses || '';

    section.innerHTML = `
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;">
                <span style="color: var(--text-primary); text-shadow: 0 0 6px var(--neon-green);">▸</span>
                应对策略
            </div>
            <div style="font-size: 13px; color: var(--text-primary); line-height: 1.7; background: rgba(27, 127, 59, 0.043); border: 1px solid rgba(27, 127, 59, 0.11); padding: 12px; border-left: 2px solid var(--neon-green);">
                ${customerProfile.strategy ? escapeHtml(strategy).replace(/\\n/g, '<br>') : '<span style="color: var(--text-muted); font-style: italic;">暂无</span>'}
            </div>
        </div>

        ${strengths ? `
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;">
                <span style="color: var(--text-primary); text-shadow: 0 0 6px var(--neon-cyan);">▸</span>
                特点优势
            </div>
            <div style="font-size: 12px; color: var(--text-secondary); line-height: 1.6;">
                ${escapeHtml(strengths).replace(/\\n/g, '<br>')}
            </div>
        </div>
        ` : ''}

        ${weaknesses ? `
        <div>
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--red-ink); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;">
                <span style="color: var(--red-ink); text-shadow: 0 0 6px var(--neon-pink);">▸</span>
                注意事项
            </div>
            <div style="font-size: 12px; color: var(--text-secondary); line-height: 1.6;">
                ${escapeHtml(weaknesses).replace(/\\n/g, '<br>')}
            </div>
        </div>
        ` : ''}

        <div style="margin-top: 16px; padding-top: 12px; border-top: 1px dashed rgba(0, 0, 0, 0.06);">
            <div style="font-family: var(--font-mono); font-size: 10px; color: var(--text-muted); letter-spacing: 1px;">
                LAST UPDATE: ${formatDate(customerProfile.updated_at)}
            </div>
        </div>
    `;
}

// ========== 编辑画像弹窗 ==========

function openProfileModal() {
    if (!customerProfile) return;

    const slidersHTML = radarMetrics.map((m, i) => `
        <div class="form-group" style="margin-bottom: 14px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <label class="form-label" style="margin-bottom: 0; color: ${m.color}; text-shadow: 0 0 4px ${m.color};">
                    ${m.icon} ${m.label}
                </label>
                <span id="slider-val-${i}" style="font-family: var(--font-mono); font-size: 13px; color: ${m.color}; text-shadow: 0 0 4px ${m.color};">
                    ${customerProfile[m.key]}/10
                </span>
            </div>
            <input type="range" min="1" max="10" value="${customerProfile[m.key]}"
                   class="form-input"
                   data-key="${m.key}" data-index="${i}"
                   oninput="updateSliderVal(${i}, this.value, '${m.color}')"
                   style="width: 100%;">
        </div>
    `).join('');

    const grade = customerProfile.grade || 'F';
    const manual = customerProfile.grade_manual;
    const gradeOptions = ['A', 'B', 'C', 'D', 'E', 'F'].map(g =>
        `<option value="${g}" ${(manual && grade === g) ? 'selected' : ''}>${g} 级</option>`).join('');

    const content = `
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:18px;
                    padding:12px 14px;border:1px solid var(--border-color);border-radius:var(--radius-lg);
                    background:rgba(255,255,255,0.5);">
            <label class="form-label" style="margin:0;">综合评级</label>
            <select id="profile-grade-select" class="form-select" style="width:auto;min-width:150px;"
                    onchange="toggleGradeMode()">
                <option value="auto" ${manual ? '' : 'selected'}>自动评级（按指标算）</option>
                ${gradeOptions}
            </select>
            <span style="font-size:12px;color:var(--text-secondary);">
                当前：<strong style="color:var(--text-primary);">${escapeHtml(grade)} 级</strong> · 综合分 ${customerProfile.score != null ? customerProfile.score : '—'}
            </span>
            <span id="profile-grade-hint" style="flex-basis:100%;font-size:11px;color:var(--text-tertiary);">
                ${manual ? '保存后将固定为你指定的等级，不再随指标变化' : '保存后将根据 8 项指标自动计算等级'}
            </span>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px;">
            <div>
                <div style="font-family: var(--font-display); font-size: 12px; color: var(--text-primary); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid rgba(0, 0, 0, 0.08);">
                    📡 雷达图指标
                </div>
                ${slidersHTML}
            </div>
            <div>
                <div style="font-family: var(--font-display); font-size: 12px; color: var(--text-primary); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid rgba(27, 127, 59, 0.11);">
                    🎯 应对策略
                </div>
                <div class="form-group">
                    <label class="form-label">沟通策略</label>
                    <textarea class="form-textarea" id="profile-strategy" rows="4" placeholder="例如：对方是技术型，要用数据说话，避免虚话...">${escapeHtml(customerProfile.strategy || '')}</textarea>
                </div>
                <div class="form-group">
                    <label class="form-label">特点优势</label>
                    <textarea class="form-textarea" id="profile-strengths" rows="3" placeholder="这个人的优势、强项、感兴趣的点...">${escapeHtml(customerProfile.strengths || '')}</textarea>
                </div>
                <div class="form-group">
                    <label class="form-label">注意事项</label>
                    <textarea class="form-textarea" id="profile-weaknesses" rows="3" placeholder="需要注意的雷区、不喜欢的方式...">${escapeHtml(customerProfile.weaknesses || '')}</textarea>
                </div>
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveProfile()">保存画像</button>
    `;

    openModal('编辑人物画像', content, footer);
}

function updateSliderVal(index, val, color) {
    const el = document.getElementById(`slider-val-${index}`);
    if (el) {
        el.textContent = `${val}/10`;
    }
}

function toggleGradeMode() {
    const sel = document.getElementById('profile-grade-select');
    const hint = document.getElementById('profile-grade-hint');
    if (!sel || !hint) return;
    hint.textContent = sel.value === 'auto'
        ? '保存后将根据 8 项指标自动计算等级'
        : '保存后将固定为你指定的等级，不再随指标变化';
}

function saveProfile() {
    const data = {};

    // 收集指标
    document.querySelectorAll('input[type="range"][data-key]').forEach(input => {
        const key = input.dataset.key;
        data[key] = parseInt(input.value);
    });

    // 收集文本
    data.strategy = document.getElementById('profile-strategy').value;
    data.strengths = document.getElementById('profile-strengths').value;
    data.weaknesses = document.getElementById('profile-weaknesses').value;

    // 收集评级：auto 表示恢复按指标自动算
    const gradeSel = document.getElementById('profile-grade-select');
    data.grade = gradeSel ? gradeSel.value : 'auto';

    api(`/api/customers/${currentCustomerId}/profile`, {
        method: 'PUT',
        body: data,
    }).then(profile => {
        customerProfile = profile;
        showToast('画像更新成功', 'success');
        closeModal();
        renderRadarChart();
        renderProfileGrade();
        renderProfileStrategy();
    }).catch(() => {});
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// ========== 组织架构模块 ==========

function renderOrgChart() {
    const section = document.getElementById('org-chart-section');
    const setManagerBtn = document.getElementById('set-manager-btn');

    if (!orgChartData || !orgChartData.employees || orgChartData.employees.length === 0) {
        section.innerHTML = `
            <div class="org-empty">
                <div class="org-empty-icon">🏢</div>
                <div style="font-family: var(--font-mono); font-size: 11px; letter-spacing: 1px;">NO ORG DATA</div>
                <div style="font-size: 12px; margin-top: 4px;">暂无组织架构数据</div>
            </div>
        `;
        if (setManagerBtn) setManagerBtn.style.display = 'none';
        return;
    }

    // 树状图视图
    if (currentOrgView === 'tree') {
        renderOrgTree();
        return;
    }

    // 列表视图
    if (setManagerBtn) setManagerBtn.style.display = 'inline-flex';

    const { company, total_employees, departments } = orgChartData;

    let departmentsHtml = '';
    const deptEntries = Object.entries(departments || {});

    // 按部门名称排序
    deptEntries.sort((a, b) => a[0].localeCompare(b[0]));

    for (const [deptName, employees] of deptEntries) {
        const employeesHtml = employees.map(emp => renderOrgEmployeeCard(emp)).join('');
        departmentsHtml += `
            <div class="org-department">
                <div class="org-dept-name">
                    <span>${escapeHtml(deptName || '未分配部门')}</span>
                    <span class="org-dept-count">${employees.length}人</span>
                </div>
                ${employeesHtml}
            </div>
        `;
    }

    section.innerHTML = `
        <div class="org-company-header">
            <div class="org-company-name">${escapeHtml(company || '未知公司')}</div>
            <div class="org-company-stats">
                TOTAL: <span>${total_employees || 0}</span> EMPLOYEES
            </div>
        </div>
        ${departmentsHtml}
    `;
}

function renderOrgEmployeeCard(emp) {
    const isCurrent = emp.id === currentCustomerId;
    const isManager = emp.id === customerData.manager_id;
    const isSubordinate = emp.manager_id === currentCustomerId;

    let roleTag = '';
    if (isCurrent) {
        // 当前用户不显示标签，用发光边框代替
    } else if (isManager) {
        roleTag = '<span class="org-role-tag manager">👑 上级</span>';
    } else if (isSubordinate) {
        roleTag = '<span class="org-role-tag subordinate">⬇️ 下属</span>';
    }

    return `
        <div class="org-employee-card ${isCurrent ? 'current-user' : ''}"
             onclick="spaNavigate('/customers/${emp.id}')">
            <div class="org-avatar" style="background: ${getAvatarColor(emp.name)}">
                ${getInitials(emp.name)}
            </div>
            <div class="org-employee-info">
                <div class="org-employee-name">${escapeHtml(emp.name)}</div>
                <div class="org-employee-title">${escapeHtml(emp.title || '—')}</div>
            </div>
            ${roleTag}
        </div>
    `;
}

// ========== 组织架构树状地图 ==========

let currentOrgView = 'tree'; // tree | list

function switchOrgView(view) {
    currentOrgView = view;
    const treeBtn = document.getElementById('org-view-tree-btn');
    const listBtn = document.getElementById('org-view-list-btn');
    if (treeBtn && listBtn) {
        if (view === 'tree') {
            treeBtn.classList.add('btn-primary');
            listBtn.classList.remove('btn-primary');
        } else {
            listBtn.classList.add('btn-primary');
            treeBtn.classList.remove('btn-primary');
        }
    }
    renderOrgChart();
}

function renderOrgTree() {
    const section = document.getElementById('org-chart-section');
    if (!orgChartData || !orgChartData.employees || orgChartData.employees.length === 0) return '';

    const employees = orgChartData.employees;
    const empMap = {};
    employees.forEach(e => empMap[e.id] = e);

    // 找顶层（没有上级或上级不在列表中的）
    const topLevels = employees.filter(e => !e.manager_id || !empMap[e.manager_id]);

    // 构建层级树的HTML
    function buildTree(person, level = 0) {
        const isCurrent = person.id === currentCustomerId;
        const subs = person.subordinates || [];
        const hasSubs = subs && subs.length > 0;

        const cardClass = isCurrent ? 'org-tree-node current-user' : 'org-tree-node';

        let html = `
            <div class="org-tree-level" style="--level: ${level};">
                <div class="${cardClass}" onclick="spaNavigate('/customers/${person.id}')">
                    <div class="org-tree-avatar" style="background: ${getAvatarColor(person.name)};">
                        ${person.name ? person.name.charAt(0) : '?'}
                    </div>
                    <div class="org-tree-info">
                        <div class="org-tree-name">${escapeHtml(person.name)}</div>
                        <div class="org-tree-title">${escapeHtml(person.title || '—')}</div>
                    </div>
                    ${isCurrent ? '<div class="org-tree-current-badge">●</div>' : ''}
                </div>
            </div>
        `;

        if (hasSubs) {
            html += '<div class="org-tree-children">';
            // 从 person 对象里拿到的 subordinates 可能不全，需要从 empMap 里查
            const directSubs = employees.filter(e => e.manager_id === person.id);
            directSubs.forEach(sub => {
                html += buildTree(sub, level + 1);
            });
            html += '</div>';
        }

        return html;
    }

    let treeHtml = '<div class="org-tree-container">';
    topLevels.forEach(top => {
        treeHtml += buildTree(top);
    });
    treeHtml += '</div>';

    // 底部统计
    treeHtml += `
        <div class="org-tree-footer">
            <span>🏢 ${orgChartData.company}</span>
            <span class="org-tree-stat">👥 ${orgChartData.total_employees} 人</span>
        </div>
    `;

    section.innerHTML = treeHtml;
}

function openSetManagerModal() {
    if (!orgChartData || !orgChartData.employees) return;

    // 过滤掉当前用户和当前用户的下属（避免循环）
    const candidates = orgChartData.employees.filter(e => e.id !== currentCustomerId);

    // 收集所有下属ID（递归）
    const subordinateIds = new Set();
    function collectSubordinates(empId) {
        const emp = orgChartData.employees.find(e => e.id === empId);
        if (emp && emp.subordinates) {
            for (const sub of emp.subordinates) {
                subordinateIds.add(sub.id);
                collectSubordinates(sub.id);
            }
        }
    }
    collectSubordinates(currentCustomerId);

    const validCandidates = candidates.filter(c => !subordinateIds.has(c.id));

    const options = validCandidates.map(c =>
        `<option value="${c.id}" ${customerData.manager_id === c.id ? 'selected' : ''}>
            ${escapeHtml(c.name)} - ${escapeHtml(c.title || '无职位')} ${c.department ? '(' + escapeHtml(c.department) + ')' : ''}
        </option>`
    ).join('');

    const content = `
        <div class="form-group">
            <label class="form-label">选择上级</label>
            <select class="form-select" id="manager-select">
                <option value="">无上级</option>
                ${options}
            </select>
            <div class="form-hint">选择同公司的员工作为该客户的直属上级</div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveManager()">保存</button>
    `;

    openModal('设置上级', content, footer);
}

function saveManager() {
    const managerId = document.getElementById('manager-select').value;
    const data = managerId ? { manager_id: parseInt(managerId) } : { manager_id: null };

    api(`/api/customers/${currentCustomerId}/manager`, {
        method: 'PUT',
        body: data
    }).then(() => {
        showToast('上级设置成功', 'success');
        closeModal();
        loadAllData();
    }).catch(() => {});
}

// ========== 职业生涯时间线 ==========

let editingCareerId = null;

function renderCareerTimeline() {
    const section = document.getElementById('career-timeline-section');

    if (!careersData || careersData.length === 0) {
        section.innerHTML = `
            <div class="career-empty">
                <div class="career-empty-icon">💼</div>
                <div class="career-empty-text">NO CAREER DATA</div>
                <div style="font-size: 12px; margin-top: 6px;">暂无职业经历</div>
            </div>
        `;
        return;
    }

    // 按start_date倒序排列
    const sorted = [...careersData].sort((a, b) => {
        const dateA = a.start_date ? new Date(a.start_date) : new Date(0);
        const dateB = b.start_date ? new Date(b.start_date) : new Date(0);
        return dateB - dateA;
    });

    // 计算总工作年限
    let totalYears = 0;
    sorted.forEach(c => {
        if (c.duration_years) totalYears += c.duration_years;
        if (c.duration_months) totalYears += c.duration_months / 12;
    });
    totalYears = Math.round(totalYears * 10) / 10;

    const timelineHtml = sorted.map((career, index) => renderCareerItem(career, index)).join('');

    section.innerHTML = `
        <div class="career-total-years">
            <div class="years-num">${totalYears}</div>
            <div class="years-label">TOTAL YEARS</div>
        </div>
        <div class="career-timeline">
            ${timelineHtml}
        </div>
    `;
}

function renderCareerItem(career, index) {
    const isCurrent = career.is_current;
    const startDate = formatCareerDate(career.start_date);
    const endDate = isCurrent ? '至今' : formatCareerDate(career.end_date);
    const duration = career.duration_years ? `${career.duration_years}年` : '';
    const durationMonths = career.duration_months ? `${career.duration_months}个月` : '';
    const durationText = career.duration_years ?
        (career.duration_months ? `${career.duration_years}年${career.duration_months}个月` : `${career.duration_years}年`)
        : (career.duration_months ? `${career.duration_months}个月` : '');

    return `
        <div class="career-timeline-item ${isCurrent ? 'current' : ''}">
            <div class="career-timeline-dot"></div>
            <div class="career-timeline-card">
                <div class="career-date-row">
                    <span class="career-date">${startDate} - ${endDate}</span>
                    <span class="career-duration">${durationText}</span>
                </div>
                <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;">
                    <div style="flex: 1; min-width: 0;">
                        <div class="career-company">${escapeHtml(career.company || '未知公司')}</div>
                        <div class="career-position">${escapeHtml(career.title || '—')}</div>
                        ${career.department ? `<div class="career-dept">${escapeHtml(career.department)}</div>` : ''}
                    </div>
                    ${isCurrent ? '<span class="career-tag-current">💼 当前</span>' : ''}
                </div>

                <div class="career-expand-btn" onclick="toggleCareerDetails(${career.id})">
                    <span id="expand-icon-${career.id}">▸</span>
                    <span id="expand-text-${career.id}">查看详情</span>
                </div>

                <div class="career-details" id="career-details-${career.id}">
                    ${career.description ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">📋 工作描述</div>
                            <div class="career-detail-content">${escapeHtml(career.description)}</div>
                        </div>
                    ` : ''}

                    ${career.achievements ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">🏆 主要成就</div>
                            <div class="career-detail-content">
                                <ul>
                                    ${career.achievements.split('\n').filter(a => a.trim()).map(a => `<li>${escapeHtml(a.trim())}</li>`).join('')}
                                </ul>
                            </div>
                        </div>
                    ` : ''}

                    ${career.manager_name ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">👔 上级</div>
                            <div class="career-detail-content">${escapeHtml(career.manager_name)}${career.manager_contact ? ' · ' + escapeHtml(career.manager_contact) : ''}</div>
                        </div>
                    ` : ''}

                    ${career.colleague_names ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">🤝 同事</div>
                            <div class="career-detail-content">${escapeHtml(career.colleague_names)}</div>
                        </div>
                    ` : ''}

                    ${career.location ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">📍 地点</div>
                            <div class="career-detail-content">${escapeHtml(career.location)}</div>
                        </div>
                    ` : ''}

                    ${career.salary ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">💰 薪资</div>
                            <div class="career-detail-content">${escapeHtml(career.salary)}</div>
                        </div>
                    ` : ''}

                    ${career.reason_for_leaving && !isCurrent ? `
                        <div class="career-detail-section">
                            <div class="career-detail-label">🚪 离职原因</div>
                            <div class="career-detail-content">${escapeHtml(career.reason_for_leaving)}</div>
                        </div>
                    ` : ''}

                    <div class="career-actions">
                        <button class="career-action-btn edit" onclick="openCareerModal(${career.id})">✏️ 编辑</button>
                        <button class="career-action-btn delete" onclick="deleteCareer(${career.id})">🗑️ 删除</button>
                    </div>
                </div>
            </div>
        </div>
    `;
}

function toggleCareerDetails(careerId) {
    const details = document.getElementById(`career-details-${careerId}`);
    const icon = document.getElementById(`expand-icon-${careerId}`);
    const text = document.getElementById(`expand-text-${careerId}`);

    if (details.classList.contains('expanded')) {
        details.classList.remove('expanded');
        if (icon) icon.textContent = '▸';
        if (text) text.textContent = '查看详情';
    } else {
        details.classList.add('expanded');
        if (icon) icon.textContent = '▾';
        if (text) text.textContent = '收起详情';
    }
}

function formatCareerDate(dateStr) {
    if (!dateStr) return '—';
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return '—';
    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, '0');
    return `${year}.${month}`;
}

function openCareerModal(careerId) {
    editingCareerId = careerId || null;
    const isEdit = !!careerId;
    const title = isEdit ? '编辑经历' : '添加经历';

    let career = null;
    if (isEdit) {
        career = careersData.find(c => c.id === careerId);
        if (!career) return;
    }

    const content = `
        <div class="modal-body career-modal" style="padding: 0;">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">公司 *</label>
                    <input type="text" class="form-input" id="career-company" placeholder="例如：夜之城科技">
                </div>
                <div class="form-group">
                    <label class="form-label">职位 *</label>
                    <input type="text" class="form-input" id="career-title" placeholder="例如：高级工程师">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">部门</label>
                    <input type="text" class="form-input" id="career-department" placeholder="例如：研发部">
                </div>
                <div class="form-group">
                    <label class="form-label">地点</label>
                    <input type="text" class="form-input" id="career-location" placeholder="例如：上海">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">开始时间 *</label>
                    <input type="month" class="form-input" id="career-start-date">
                </div>
                <div class="form-group">
                    <label class="form-label">结束时间</label>
                    <input type="month" class="form-input" id="career-end-date">
                </div>
            </div>
            <div class="form-group">
                <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; font-family: var(--font-display); font-size: 11px; color: var(--text-primary); letter-spacing: 1px; text-transform: uppercase;">
                    <input type="checkbox" id="career-is-current" onchange="toggleEndDate()">
                    <span>💼 当前在职</span>
                </label>
            </div>
            <div class="form-group">
                <label class="form-label">薪资</label>
                <input type="text" class="form-input" id="career-salary" placeholder="例如：25K-35K">
            </div>
            <div class="form-group">
                <label class="form-label">工作描述</label>
                <textarea class="form-textarea" id="career-description" rows="3" placeholder="描述主要工作职责..."></textarea>
            </div>
            <div class="form-group">
                <label class="form-label">主要成就</label>
                <textarea class="form-textarea" id="career-achievements" rows="3" placeholder="每行一条成就..."></textarea>
            </div>
            <div class="form-group">
                <label class="form-label">离职原因</label>
                <textarea class="form-textarea" id="career-reason" rows="2" placeholder="如适用..."></textarea>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label">上级姓名</label>
                    <input type="text" class="form-input" id="career-manager-name" placeholder="例如：张三">
                </div>
                <div class="form-group">
                    <label class="form-label">上级联系方式</label>
                    <input type="text" class="form-input" id="career-manager-contact" placeholder="电话/微信/邮箱">
                </div>
            </div>
            <div class="form-group">
                <label class="form-label">同事</label>
                <input type="text" class="form-input" id="career-colleagues" placeholder="多个同事用逗号分隔">
            </div>
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveCareer()">${isEdit ? '保存' : '添加'}</button>
    `;

    openModal(title, content, footer);

    // 填充数据
    if (career) {
        document.getElementById('career-company').value = career.company || '';
        document.getElementById('career-title').value = career.title || '';
        document.getElementById('career-department').value = career.department || '';
        document.getElementById('career-location').value = career.location || '';
        document.getElementById('career-salary').value = career.salary || '';
        document.getElementById('career-description').value = career.description || '';
        document.getElementById('career-achievements').value = career.achievements || '';
        document.getElementById('career-reason').value = career.reason_for_leaving || '';
        document.getElementById('career-manager-name').value = career.manager_name || '';
        document.getElementById('career-manager-contact').value = career.manager_contact || '';
        document.getElementById('career-colleagues').value = career.colleague_names || '';

        if (career.start_date) {
            const d = new Date(career.start_date);
            document.getElementById('career-start-date').value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
        }
        if (career.end_date) {
            const d = new Date(career.end_date);
            document.getElementById('career-end-date').value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
        }
        document.getElementById('career-is-current').checked = !!career.is_current;
        toggleEndDate();
    }
}

function toggleEndDate() {
    const isCurrent = document.getElementById('career-is-current').checked;
    const endDateInput = document.getElementById('career-end-date');
    if (isCurrent) {
        endDateInput.disabled = true;
        endDateInput.style.opacity = '0.4';
    } else {
        endDateInput.disabled = false;
        endDateInput.style.opacity = '1';
    }
}

function saveCareer() {
    const company = document.getElementById('career-company').value.trim();
    const title = document.getElementById('career-title').value.trim();
    const startDate = document.getElementById('career-start-date').value;
    const isCurrent = document.getElementById('career-is-current').checked;
    const endDate = isCurrent ? null : document.getElementById('career-end-date').value;

    if (!company || !title || !startDate) {
        showToast('请填写公司、职位和开始时间', 'error');
        return;
    }

    const data = {
        company,
        title,
        department: document.getElementById('career-department').value.trim(),
        location: document.getElementById('career-location').value.trim(),
        start_date: startDate ? `${startDate}-01` : null,
        end_date: endDate ? `${endDate}-01` : null,
        is_current: isCurrent,
        salary: document.getElementById('career-salary').value.trim(),
        description: document.getElementById('career-description').value.trim(),
        achievements: document.getElementById('career-achievements').value.trim(),
        reason_for_leaving: document.getElementById('career-reason').value.trim(),
        manager_name: document.getElementById('career-manager-name').value.trim(),
        manager_contact: document.getElementById('career-manager-contact').value.trim(),
        colleague_names: document.getElementById('career-colleagues').value.trim(),
    };

    const url = editingCareerId
        ? `/api/careers/${editingCareerId}`
        : `/api/customers/${currentCustomerId}/careers`;
    const method = editingCareerId ? 'PUT' : 'POST';

    api(url, { method, body: data }).then(() => {
        showToast(editingCareerId ? '更新成功' : '添加成功', 'success');
        closeModal();
        // 重新加载career数据
        api(`/api/customers/${currentCustomerId}/careers`).then(data => {
            careersData = data;
            renderCareerTimeline();
        }).catch(() => {});
    }).catch(() => {});
}

function deleteCareer(careerId) {
    if (!confirm('确定要删除这条职业经历吗？')) return;
    api(`/api/careers/${careerId}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        // 重新加载career数据
        api(`/api/customers/${currentCustomerId}/careers`).then(data => {
            careersData = data;
            renderCareerTimeline();
        }).catch(() => {});
    }).catch(() => {});
}

// SPA 路由切换时重新初始化 / 内联 onclick/onchange 调用
// ========== 跟进待办 ==========

async function loadFollowups() {
    const box = document.getElementById('followup-section');
    if (!box) return;
    let data;
    try {
        data = await api(`/api/followups?customer_id=${currentCustomerId}&status=pending&limit=20`);
    } catch (e) {
        box.innerHTML = '<div style="color: var(--text-muted); font-size: 12px;">加载失败</div>';
        return;
    }
    const items = data.followups || [];
    if (!items.length) {
        box.innerHTML = '<div style="color: var(--text-muted); font-size: 12px; padding: 6px 0;">还没有待办，点右上角「添加待办」安排下次联系</div>';
        return;
    }
    box.innerHTML = items.map(f => `
        <div class="todo-item ${f.overdue ? 'todo-overdue' : ''}">
            <input type="checkbox" class="todo-check" onclick="completeFollowup(event, ${f.id})" title="标记完成">
            <div class="todo-main">
                <div class="todo-title">${escapeHtml(f.title)}</div>
                <div class="todo-sub">
                    ${f.due_at ? String(f.due_at).replace('T', ' ').substring(0, 16) : '无期限'}
                    ${f.overdue ? ' · 已逾期' : ''}
                    ${f.content ? ' · ' + escapeHtml(f.content) : ''}
                </div>
            </div>
            <button class="btn btn-xs" onclick="deleteFollowup(${f.id})" title="删除">✕</button>
        </div>
    `).join('');
}

function openFollowupModal() {
    document.getElementById('followup-title').value = '';
    document.getElementById('followup-content').value = '';
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(10, 0, 0, 0);
    const pad = n => String(n).padStart(2, '0');
    document.getElementById('followup-due').value =
        `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    document.getElementById('followup-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('followup-title').focus(), 50);
}

function closeFollowupModal() {
    document.getElementById('followup-modal').classList.add('hidden');
}

async function submitFollowup() {
    const title = document.getElementById('followup-title').value.trim();
    const due = document.getElementById('followup-due').value;
    if (!title) { showToast('请填写事项', 'error'); return; }
    if (!due) { showToast('请选择跟进时间', 'error'); return; }

    const btn = document.getElementById('followup-submit-btn');
    btn.disabled = true;
    btn.textContent = '保存中...';
    try {
        await api('/api/followups', {
            method: 'POST',
            body: {
                customer_id: currentCustomerId,
                title,
                due_at: due,
                content: document.getElementById('followup-content').value.trim(),
                source: 'manual',
            },
        });
        showToast('待办已添加', 'success');
        closeFollowupModal();
        loadFollowups();
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '保存';
    }
}

async function completeFollowup(event, id) {
    event.stopPropagation();
    try {
        await api(`/api/followups/${id}`, { method: 'PUT', body: { status: 'done' } });
        showToast('已完成 ✅', 'success');
        loadFollowups();
    } catch (e) {}
}

async function deleteFollowup(id) {
    if (!confirm('删除这条待办？')) return;
    try {
        await api(`/api/followups/${id}`, { method: 'DELETE' });
        loadFollowups();
    } catch (e) {}
}

// ========== 对账单 ==========

let _statement = null;

async function loadStatement() {
    const box = document.getElementById('statement-section');
    if (!box) return;
    try {
        _statement = await api(`/api/customers/${currentCustomerId}/statement`);
    } catch (e) {
        box.innerHTML = '<div style="color: var(--text-muted); font-size: 12px;">加载失败</div>';
        return;
    }
    const s = _statement.summary || {};
    const overdue = s.overdue > 0;
    const totalBase = s.case_total > 0 ? s.case_total : (s.contract_total > 0 ? s.contract_total : s.order_total);
    const outstandingOrders = (_statement.orders || []).filter(o => o.payment_status !== 'paid');

    box.innerHTML = `
        <div class="payment-summary" style="grid-template-columns: repeat(4, 1fr); margin-bottom: 10px;">
            <div><span>合同/结算金额</span><strong>¥${cdMoney(totalBase)}</strong></div>
            <div><span>已收（资金流水）</span><strong style="color: var(--text-primary);">¥${cdMoney(s.received)}</strong></div>
            <div><span>应收</span><strong style="color: ${s.receivable > 0 ? '#8A6D00' : 'var(--text-muted)'};">¥${cdMoney(s.receivable)}</strong></div>
            <div><span>逾期</span><strong style="color: ${overdue ? '#D70015' : 'var(--text-muted)'};">¥${cdMoney(s.overdue)}</strong></div>
        </div>
        <div class="payment-meta">
            <span>已开票 ¥${cdMoney(s.invoice_total)} · ${s.invoice_count || 0} 张</span>
            <span>结算单 ${s.open_case_count || 0} 张待完成 / 共 ${s.case_count || 0} 张</span>
        </div>
        <div class="payment-list">
            ${outstandingOrders.slice(0, 4).map(o => `
                <div class="payment-item" style="cursor: pointer;" onclick="spaNavigate('/orders/${o.id}')">
                    <div class="payment-item-main">
                        <span style="font-family: var(--font-mono); color: var(--text-primary); font-size: 12px;">${o.order_no}</span>
                        <span class="payment-item-time">${String(o.order_date || '').substring(0, 10)}</span>
                        ${o.overdue_days > 0 ? `<span style="color: var(--red-ink); font-size: 11px;">逾期 ${o.overdue_days} 天</span>` : ''}
                    </div>
                    <div style="text-align: right; font-family: var(--font-mono);">
                        <div style="color: var(--text-primary); font-size: 12px;">订单未收 ¥${cdMoney(o.receivable)}</div>
                    </div>
                </div>
            `).join('') || '<div class="payment-empty">✅ 该客户没有未收款项</div>'}
        </div>
    `;
    renderCustomerFunds(_statement);
}

function renderCustomerFunds(data) {
    const box = document.getElementById('funds-section');
    if (!box) return;
    const s = data.summary || {};
    const cases = data.cases || [];
    const flows = data.fund_flows || [];
    const accounts = data.accounts || [];
    const invoices = data.invoices || [];
    const advances = data.advances || [];
    const shipments = data.shipments || [];

    const statusPill = (label, color) => `<span style="display:inline-block;padding:2px 8px;border-radius:999px;background:${color}18;color:${color};font-size:11px;">${label}</span>`;
    const fourTags = c => (c.four_flow_items || []).map(i =>
        `<span title="${i.label}" style="display:inline-block;padding:1px 7px;border-radius:999px;font-size:11px;margin-right:4px;background:${i.done ? 'rgba(52,199,89,.14)' : 'rgba(142,142,147,.14)'};color:${i.done ? '#1B7F3B' : '#6C6C70'};">${i.icon}${i.label}</span>`
    ).join('');

    box.innerHTML = `
        <div class="payment-summary" style="grid-template-columns: repeat(3, 1fr); margin-bottom: 12px;">
            <div><span>资金账户</span><strong>${accounts.length}</strong></div>
            <div><span>垫付未返还</span><strong>¥${cdMoney(s.advance_remaining)}</strong></div>
            <div><span>物流运单</span><strong>${shipments.length}</strong></div>
        </div>

        <div class="fund-sub" style="font-weight:600;color:var(--text-primary);margin:10px 0 6px;display:flex;align-items:center;justify-content:space-between;">
            <span>往来账户（${accounts.length}）</span>
            <button class="btn btn-xs" onclick="openOrgAccountModal()">＋ 添加</button>
        </div>
        ${accounts.length ? accounts.map(a => `
            <div class="payment-item" style="cursor:pointer;" onclick="openOrgAccountModal(${a.id})" title="点击编辑">
                <div class="payment-item-main">
                    <span style="font-size:12px;color:var(--text-primary);">${escapeHtml(a.name)}</span>
                    <span class="payment-item-time">${escapeHtml(a.bank_name || '')} ${escapeHtml(a.account_no_tail ? '尾号' + a.account_no_tail : '')}</span>
                </div>
                <span class="fund-mono">${a.account_type === 'public' ? '对公' : '私人'}${a.is_default ? ' · 默认' : ''}</span>
            </div>`).join('') : '<div class="payment-empty">还没有往来账户，点「添加」录入该组织的收款账号</div>'}

        <div class="fund-sub" style="font-weight:600;color:var(--text-primary);margin:12px 0 6px;">业务结算单（四流）</div>
        ${cases.length ? cases.slice(0, 6).map(c => `
            <div class="payment-item">
                <div class="payment-item-main" style="flex-wrap:wrap;gap:6px;">
                    <span class="fund-mono" style="font-size:12px;">${escapeHtml(c.case_no)}</span>
                    <span class="payment-item-time">¥${cdMoney(c.total_amount)}</span>
                    ${statusPill(c.status_label, c.status_color || '#6C6C70')}
                </div>
                <div style="text-align:right;">${fourTags(c)}</div>
            </div>`).join('') : '<div class="payment-empty">还没有业务结算单</div>'}

        <div class="fund-sub" style="font-weight:600;color:var(--text-primary);margin:12px 0 6px;">发票 / 资金流水</div>
        <div class="payment-meta" style="margin-bottom:6px;">
            <span>发票 ${invoices.length} 张 · 价税合计 ¥${cdMoney(s.invoice_total)}</span>
            <span>流入 ¥${cdMoney(s.fund_in)} · 流出 ¥${cdMoney(s.fund_out)}</span>
        </div>
        ${flows.length ? flows.slice(0, 6).map(f => `
            <div class="payment-item">
                <div class="payment-item-main">
                    <span style="font-size:12px;color:var(--text-primary);">${escapeHtml(f.fund_type_label)} · ${escapeHtml(f.from_company || f.payer_name || '—')} → ${escapeHtml(f.to_company || f.payee_name || '—')}</span>
                    <span class="payment-item-time">${String(f.flow_date || '').substring(0, 10)}${f.case_no ? ' · ' + escapeHtml(f.case_no) : ''}</span>
                </div>
                <strong class="fund-mono">${f.direction === 'in' ? '+' : (f.direction === 'out' ? '−' : '')}¥${cdMoney(f.amount)}</strong>
            </div>`).join('') : '<div class="payment-empty">还没有资金流水</div>'}

        ${advances.length ? `
        <div class="fund-sub" style="font-weight:600;color:var(--text-primary);margin:12px 0 6px;">个人垫付</div>
        ${advances.slice(0, 4).map(a => `
            <div class="payment-item">
                <div class="payment-item-main">
                    <span class="fund-mono" style="font-size:12px;">${escapeHtml(a.advance_no)}</span>
                    <span class="payment-item-time">${escapeHtml(a.manager_name || '')}</span>
                </div>
                <span class="fund-mono">剩余 ¥${cdMoney(a.remaining_amount)}</span>
            </div>`).join('')}` : ''}
    `;
}

function exportStatement() {
    if (!_statement) return;
    const s = _statement.summary || {};
    const rows = [
        ['客户', _statement.customer.name],
        ['公司', _statement.customer.company || ''],
        ['合同/结算金额', s.case_total > 0 ? s.case_total : (s.contract_total > 0 ? s.contract_total : s.order_total)],
        ['已收款（资金流水）', s.received],
        ['已开票', s.invoice_total],
        ['应收余额', s.receivable],
        ['逾期金额', s.overdue],
        ['账单生成时间', new Date().toLocaleString('zh-CN')],
    ];
    // 防止 CSV 公式注入：Excel 会把 = + - @ 开头的单元格当公式执行
    const csvCell = v => {
        let text = String(v ?? '');
        if (/^[=+\-@\t\r]/.test(text)) text = "'" + text;
        return `"${text.replace(/"/g, '""')}"`;
    };
    const csv = '\ufeff' + rows.map(r => r.map(csvCell).join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `对账单-${_statement.customer.name}-${localDateValue()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
}

window.initCustomerDetailPage = initCustomerDetailPage;
window.openMemberCardModal = openMemberCardModal;
window.openCustomerRecharge = openCustomerRecharge;
window.closeCustomerRecharge = closeCustomerRecharge;
window.setCustomerRechargeAmount = setCustomerRechargeAmount;
window.updateCustomerRechargePreview = updateCustomerRechargePreview;
window.submitCustomerRecharge = submitCustomerRecharge;
window.openFollowupModal = openFollowupModal;
window.closeFollowupModal = closeFollowupModal;
window.submitFollowup = submitFollowup;
window.completeFollowup = completeFollowup;
window.deleteFollowup = deleteFollowup;
window.exportStatement = exportStatement;

/* ========== 客户专属价 ========== */
let _custPrices = [];

async function loadCustomerPrices() {
    const box = document.getElementById('customer-price-section');
    if (!box || !currentCustomerId) return;
    try {
        const res = await api(`/api/customer-prices?customer_id=${currentCustomerId}`);
        _custPrices = res.prices || [];
        renderCustomerPrices();
    } catch (e) {}
}

function renderCustomerPrices() {
    const box = document.getElementById('customer-price-section');
    if (!box) return;

    if (!_custPrices.length) {
        box.innerHTML = `<div style="font-size:13px; color:var(--text-secondary); padding:8px 0;">
            还没有专属价。添加后，新建合同时选这个客户会自动带出协议价。
        </div>`;
        return;
    }

    box.innerHTML = `
        <div class="table-responsive">
            <table class="data-table">
                <thead>
                    <tr><th>产品</th><th>规格</th><th style="text-align:right;">专属价</th><th>备注</th><th style="text-align:right;">操作</th></tr>
                </thead>
                <tbody>
                    ${_custPrices.map(p => `
                        <tr>
                            <td>${escapeHtml(p.product_name)}</td>
                            <td style="color:var(--text-secondary);">${escapeHtml(p.spec || '—')}</td>
                            <td style="text-align:right; font-weight:600; font-variant-numeric:tabular-nums;">¥${cdMoney(p.price)}</td>
                            <td style="color:var(--text-tertiary); font-size:12px;">${escapeHtml(p.note || '')}</td>
                            <td style="text-align:right;">
                                <button class="btn btn-xs" onclick="deleteCustomerPrice(${p.id})">删除</button>
                            </td>
                        </tr>`).join('')}
                </tbody>
            </table>
        </div>`;
}

async function openCustomerPriceModal() {
    document.getElementById('customer-price-modal').classList.remove('hidden');
    document.getElementById('cp-price').value = '';
    document.getElementById('cp-spec').value = '';
    document.getElementById('cp-note').value = '';

    const sel = document.getElementById('cp-product');
    // 商品通过放大镜搜索，选中后自动带出售价和规格
    sel.innerHTML = `<option value="">请选择产品（可点右侧放大镜搜索或新增）</option>`;
    EntityPicker.attach(sel, 'product');
}

function closeCustomerPriceModal() {
    document.getElementById('customer-price-modal').classList.add('hidden');
}

function onCustomerPriceProductChange() {
    const sel = document.getElementById('cp-product');
    const opt = sel.options[sel.selectedIndex];
    if (!opt) return;
    if (!document.getElementById('cp-price').value) {
        document.getElementById('cp-price').value = opt.dataset.price || '';
    }
    if (!document.getElementById('cp-spec').value) {
        document.getElementById('cp-spec').value = opt.dataset.spec || '';
    }
}

async function saveCustomerPrice() {
    const sel = document.getElementById('cp-product');
    const productId = parseInt(sel.value);
    const price = parseFloat(document.getElementById('cp-price').value || 0);
    if (!productId) { showToast('请选择产品', 'error'); return; }
    if (!price || price <= 0) { showToast('请输入专属价', 'error'); return; }

    try {
        await api('/api/customer-prices', {
            method: 'POST',
            body: {
                customer_id: currentCustomerId,
                product_id: productId,
                price: price,
                spec: document.getElementById('cp-spec').value.trim(),
                note: document.getElementById('cp-note').value.trim(),
            }
        });
        showToast('专属价已保存', 'success');
        closeCustomerPriceModal();
        loadCustomerPrices();
    } catch (e) {}
}

async function deleteCustomerPrice(id) {
    if (!confirm('删除这条专属价？')) return;
    try {
        await api(`/api/customer-prices/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadCustomerPrices();
    } catch (e) {}
}

window.openCustomerModal = openCustomerModal;
window.openCustomerPriceModal = openCustomerPriceModal;
window.closeCustomerPriceModal = closeCustomerPriceModal;
window.saveCustomerPrice = saveCustomerPrice;
window.deleteCustomerPrice = deleteCustomerPrice;
window.onCustomerPriceProductChange = onCustomerPriceProductChange;
window.saveCustomerEdit = saveCustomerEdit;
window.deleteCustomerAction = deleteCustomerAction;
window.openStageChangeModal = openStageChangeModal;
window.selectStageOption = selectStageOption;
window.confirmStageChange = confirmStageChange;
window.openAddRelationshipModal = openAddRelationshipModal;
window.saveRelationship = saveRelationship;
window.deleteRelationship = deleteRelationship;
window.updateDirectionHint = updateDirectionHint;
window.openAddInteractionModal = openAddInteractionModal;
window.saveInteraction = saveInteraction;
window.deleteInteraction = deleteInteraction;
window.openProfileModal = openProfileModal;
window.saveProfile = saveProfile;
window.toggleGradeMode = toggleGradeMode;
window.renderProfileGrade = renderProfileGrade;
window.switchOrgView = switchOrgView;
window.saveManager = saveManager;
window.openCareerModal = openCareerModal;
window.saveCareer = saveCareer;
window.deleteCareer = deleteCareer;
window.toggleCareerDetails = toggleCareerDetails;
window.toggleEndDate = toggleEndDate;
window.goToOrderFromCustomer = goToOrderFromCustomer;
window.viewAllCustomerOrders = viewAllCustomerOrders;
window.viewAllCustomerContracts = viewAllCustomerContracts;
window.goToContractDetail = goToContractDetail;
window.renderContacts = renderContacts;
window.openContactModal = openContactModal;
window.saveContact = saveContact;
window.deleteContact = deleteContact;
window.setPrimaryContact = setPrimaryContact;
window.openOrgAccountModal = openOrgAccountModal;
window.saveOrgAccount = saveOrgAccount;
window.deleteOrgAccount = deleteOrgAccount;
})();

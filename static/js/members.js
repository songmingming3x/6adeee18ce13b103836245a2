// ========== 会员中心（B2B 采购成长版） ==========

let _members = [];
let _memberPage = 1;
let _memberTotal = 0;
let _memberPerPage = 12;
let _memberMeta = null;
let _memberStats = null;
let _currentMember = null;
let _rechargeTarget = null;
let _adjustTarget = null;
let _segmentFilter = '';
let _memberSearchTimer = null;

function fmtMoney(n) {
    const num = Number(n || 0);
    return num.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtInt(n) {
    return Number(n || 0).toLocaleString('zh-CN', { maximumFractionDigits: 0 });
}

function getLevelMeta(key) {
    const levels = (_memberMeta && _memberMeta.levels) || [];
    return levels.find(l => l.key === key) || { key: 'v1', name: '普通会员', icon: '🎫', color: '#8892b0', discount: 1 };
}

function getSegmentMeta(key) {
    const segs = (_memberMeta && _memberMeta.segments) || [];
    return segs.find(s => s.key === key) || { key: key, label: key, color: '#8892b0', icon: '•', advice: '' };
}

function initMembersPage() {
    loadMemberMeta().then(() => {
        loadMemberStats();
        loadMembers(1);
    });
}

// ---------- 元数据 ----------

async function loadMemberMeta() {
    if (_memberMeta) return _memberMeta;
    try {
        _memberMeta = await api('/api/member-levels');
        const levelFilter = document.getElementById('member-level-filter');
        if (levelFilter) {
            levelFilter.innerHTML = '<option value="">全部等级</option>' +
                _memberMeta.levels.map(l => `<option value="${l.key}">${l.icon} ${l.name}</option>`).join('');
        }
        return _memberMeta;
    } catch (e) {
        return null;
    }
}

// ---------- 统计与分层 ----------

async function loadMemberStats() {
    try {
        _memberStats = await api('/api/members/stats');
    } catch (e) {
        return;
    }
    const s = _memberStats;
    setText('kpi-total', s.total);
    setText('kpi-active', `正常 ${s.active} / 冻结 ${s.frozen}`);
    setText('kpi-growth', `¥${compactMoney(s.growth_total)}`);
    setText('kpi-growth-window', `滚动 ${s.growth_window_days || 365} 天，决定等级`);
    setText('kpi-points', fmtInt(s.points_total));
    setText('kpi-points-value', `可抵货款 ¥${fmtMoney(s.points_value_total)}`);

    const bySegment = s.by_segment || [];
    const sleeping = (bySegment.find(x => x.key === 'sleeping') || {}).count || 0;
    const lost = (bySegment.find(x => x.key === 'lost') || {}).count || 0;
    setText('kpi-attention', sleeping + lost);
    setText('kpi-attention-sub', `沉睡 ${sleeping} · 流失预警 ${lost}`);

    renderSegments(bySegment);
}

function compactMoney(n) {
    const num = Number(n || 0);
    if (num >= 10000) return (num / 10000).toFixed(1) + ' 万';
    return fmtInt(num);
}

function renderSegments(list) {
    const el = document.getElementById('segment-grid');
    if (!el) return;
    const total = list.reduce((sum, x) => sum + (x.count || 0), 0);
    el.innerHTML = list.map(seg => {
        const active = _segmentFilter === seg.key;
        return `
            <div class="segment-chip ${active ? 'active' : ''}" style="--seg-color: ${seg.color};" onclick="toggleSegmentFilter('${seg.key}')">
                <div class="segment-icon">${seg.icon}</div>
                <div class="segment-info">
                    <div class="segment-label">${seg.label} <span class="segment-count">${seg.count} 人</span></div>
                    <div class="segment-desc">${seg.desc}</div>
                    <div class="segment-amount">采购 ¥${compactMoney(seg.amount)}${total ? ' · ' + Math.round(seg.count / total * 100) + '%' : ''}</div>
                </div>
            </div>
        `;
    }).join('');
}

function toggleSegmentFilter(key) {
    _segmentFilter = _segmentFilter === key ? '' : key;
    renderSegments((_memberStats && _memberStats.by_segment) || []);
    loadMembers(1);
}

// ---------- 列表 ----------

function debounceMemberSearch() {
    clearTimeout(_memberSearchTimer);
    _memberSearchTimer = setTimeout(() => loadMembers(1), 300);
}

async function loadMembers(page) {
    const keyword = (document.getElementById('member-search')?.value || '').trim();
    const level = document.getElementById('member-level-filter')?.value || '';
    const status = document.getElementById('member-status-filter')?.value || '';
    const sort = document.getElementById('member-sort')?.value || 'growth';

    let url = `/api/members?page=${page}&per_page=${_memberPerPage}&sort=${sort}`;
    if (keyword) url += `&keyword=${encodeURIComponent(keyword)}`;
    if (level) url += `&level=${level}`;
    if (status) url += `&status=${status}`;
    if (_segmentFilter) url += `&segment=${_segmentFilter}`;

    try {
        const res = await api(url);
        _members = res.members || [];
        _memberPage = res.page || page;
        _memberTotal = res.total || 0;
        setText('member-total-hint', `共 ${_memberTotal} 位会员${_segmentFilter ? '（已筛选分层）' : ''}`);
        renderMembers();
        renderMemberPagination(res.pages || 0);
    } catch (e) {}
}

function renderMembers() {
    const grid = document.getElementById('member-grid');
    if (!grid) return;

    if (!_members.length) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">💳</div>
                <div class="empty-state-text">${_segmentFilter ? '这个分层下暂时没有会员' : '还没有会员<br>点击右上角「开通会员」为老客户开卡'}</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = _members.map(m => {
        const lv = m.level_info || getLevelMeta(m.level);
        const cust = m.customer || {};
        const g = m.growth || {};
        const seg = m.segment || getSegmentMeta('idle');
        const progress = m.level_progress || { percent: 0, need: 0, next_level: null };
        const frozen = m.status === 'frozen';
        const nextText = progress.next_level
            ? (progress.need > 0
                ? `再采购 ¥${compactMoney(progress.need)} 升 ${progress.next_level.icon} ${progress.next_level.name}`
                : '已达升级门槛，点「重算等级」更新')
            : '已是最高等级 👑';

        return `
        <div class="member-card ${frozen ? 'is-frozen' : ''}" style="--lv-color: ${lv.color}; --seg-color: ${seg.color};" onclick="openMemberDetail(${m.id})">
            <div class="member-card-top">
                <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                    ${lv.icon} ${lv.name}${m.level_locked ? ' 🔒' : ''}
                </span>
                <span class="segment-tag" style="color: ${seg.color}; border-color: ${seg.color}55; background: ${seg.color}14;">
                    ${seg.icon} ${seg.label}
                </span>
                ${m.level_stale ? '<span class="stale-tag" title="近 12 个月采购额与当前等级不匹配，点开明细可重算">待重算</span>' : ''}
            </div>
            <div class="member-name">${escapeHtml(cust.name || '未知客户')}</div>
            <div class="member-no">${escapeHtml(m.member_no)}${cust.company ? ' · ' + escapeHtml(cust.company) : ''}</div>

            <div class="member-growth">
                <span class="growth-num">¥${compactMoney(g.amount)}</span>
                <span class="growth-label">近 12 月采购 · ${g.orders || 0} 单</span>
            </div>
            <div class="member-progress">
                <div class="member-progress-bar" style="width: ${progress.percent || 0}%; background: ${lv.color};"></div>
            </div>
            <div class="member-progress-text">${nextText}</div>

            <div class="member-meta">
                <span>✨ ${fmtInt(m.points)} 积分 · 抵 ¥${fmtMoney(m.points_value)}</span>
                <span>💰 预付 ¥${fmtMoney(m.balance)}</span>
            </div>
            <div class="member-actions" onclick="event.stopPropagation()">
                <button class="member-action-btn primary" onclick="openRechargeModal(${m.id})">💰 充值</button>
                <button class="member-action-btn" onclick="openMemberDetail(${m.id})">📄 明细</button>
            </div>
        </div>
        `;
    }).join('');
}

function renderMemberPagination(pages) {
    const el = document.getElementById('member-pagination');
    if (!el) return;
    if (pages <= 1) {
        el.innerHTML = '';
        return;
    }
    let html = `<button class="page-btn" ${_memberPage <= 1 ? 'disabled' : ''} onclick="loadMembers(${_memberPage - 1})">‹</button>`;
    const start = Math.max(1, _memberPage - 2);
    const end = Math.min(pages, _memberPage + 2);
    for (let i = start; i <= end; i++) {
        html += `<button class="page-btn ${i === _memberPage ? 'active' : ''}" onclick="loadMembers(${i})">${i}</button>`;
    }
    html += `<button class="page-btn" ${_memberPage >= pages ? 'disabled' : ''} onclick="loadMembers(${_memberPage + 1})">›</button>`;
    el.innerHTML = html;
}

// ---------- 开卡 ----------

async function openCreateMemberModal() {
    await loadMemberMeta();
    const select = document.getElementById('create-member-customer');
    const hint = document.getElementById('create-member-hint');
    if (!select) return;

    select.innerHTML = '<option value="">加载中...</option>';
    try {
        const [custRes, memberRes] = await Promise.all([
            api('/api/customers?per_page=500'),
            api('/api/members?per_page=500'),
        ]);
        const customers = Array.isArray(custRes) ? custRes : (custRes.customers || []);
        const memberCustomers = new Set((memberRes.members || []).map(m => m.customer_id));
        const available = customers.filter(c => !memberCustomers.has(c.id));

        if (!available.length) {
            select.innerHTML = '<option value="">所有客户都已开通会员</option>';
            hint.textContent = '没有可开卡的客户了';
        } else {
            select.innerHTML = '<option value="">请选择客户</option>' + available
                .map(c => `<option value="${c.id}">${escapeHtml(c.name)}${c.company ? ' · ' + escapeHtml(c.company) : ''}</option>`)
                .join('');
            hint.textContent = `还有 ${available.length} 位客户未开通会员`;
        }
    } catch (e) {
        select.innerHTML = '<option value="">客户加载失败</option>';
        return;
    }

    document.getElementById('create-member-remark').value = '';
    document.getElementById('member-create-modal').classList.remove('hidden');
}

function closeCreateMemberModal() {
    document.getElementById('member-create-modal').classList.add('hidden');
}

async function submitCreateMember() {
    const customerId = document.getElementById('create-member-customer').value;
    const remark = document.getElementById('create-member-remark').value.trim();
    if (!customerId) {
        showToast('请选择要开卡的客户', 'error');
        return;
    }
    const btn = document.getElementById('create-member-btn');
    btn.disabled = true;
    btn.textContent = '开卡中...';
    try {
        const res = await api('/api/members', {
            method: 'POST',
            body: { customer_id: parseInt(customerId), remark },
        });
        const tip = res.level_reason ? `${res.member_no} · ${res.level_reason}` : res.member_no;
        showToast(`开卡成功：${tip}`, 'success');
        closeCreateMemberModal();
        loadMemberStats();
        loadMembers(1);
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '💳 确认开卡';
    }
}

// ---------- 充值 ----------

function openRechargeModal(memberId) {
    let member = _members.find(m => m.id === memberId);
    if (!member && _currentMember && _currentMember.id === memberId) {
        member = _currentMember;
    }
    if (!member) return;
    _rechargeTarget = member;

    setText('recharge-member-name', `${member.customer?.name || '会员'} · ${member.member_no}`);
    setText('recharge-member-balance', `¥${fmtMoney(member.balance)}`);
    document.getElementById('recharge-amount').value = '';
    document.getElementById('recharge-note').value = '';
    updateRechargePreview();
    document.getElementById('member-recharge-modal').classList.remove('hidden');
}

function closeRechargeModal() {
    document.getElementById('member-recharge-modal').classList.add('hidden');
    _rechargeTarget = null;
}

function setRechargeAmount(amount) {
    document.getElementById('recharge-amount').value = amount;
    updateRechargePreview();
}

function updateRechargePreview() {
    const amount = parseFloat(document.getElementById('recharge-amount').value || 0) || 0;
    const tiers = (_memberMeta && _memberMeta.bonus_tiers) || [];
    let bonus = 0;
    for (const t of tiers) {
        if (amount >= t.threshold) {
            bonus = Math.round(amount * t.rate * 100) / 100;
            break;
        }
    }
    setText('recharge-bonus', `¥${fmtMoney(bonus)}`);
    setText('recharge-total', `¥${fmtMoney(amount + bonus)}`);
    document.querySelectorAll('#quick-amounts .quick-amount').forEach(btn => {
        btn.classList.toggle('active', parseFloat(btn.dataset.amount) === amount);
    });
}

async function submitRecharge() {
    if (!_rechargeTarget) return;
    const memberId = _rechargeTarget.id;
    const amount = parseFloat(document.getElementById('recharge-amount').value || 0) || 0;
    if (amount <= 0) {
        showToast('请输入大于 0 的充值金额', 'error');
        return;
    }
    const note = document.getElementById('recharge-note').value.trim();
    const btn = document.getElementById('recharge-submit-btn');
    btn.disabled = true;
    btn.textContent = '充值中...';
    try {
        const res = await api(`/api/members/${memberId}/recharge`, {
            method: 'POST',
            body: { amount, note },
        });
        showToast(res.message || '充值成功', 'success');
        closeRechargeModal();
        loadMemberStats();
        loadMembers(_memberPage);
        if (_currentMember && _currentMember.id === memberId) {
            openMemberDetail(memberId);
        }
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '💰 确认充值';
    }
}

// ---------- 详情 ----------

async function openMemberDetail(memberId) {
    let member;
    try {
        member = await api(`/api/members/${memberId}`);
    } catch (e) {
        return;
    }
    _currentMember = member;
    renderMemberDetail(member);
    document.getElementById('member-detail-modal').classList.remove('hidden');
}

function closeMemberDetail() {
    document.getElementById('member-detail-modal').classList.add('hidden');
}

function renderMemberDetail(m) {
    const body = document.getElementById('member-detail-body');
    if (!body) return;
    const lv = m.level_info || getLevelMeta(m.level);
    const cust = m.customer || {};
    const g = m.growth || {};
    const seg = m.segment || getSegmentMeta('idle');
    const benefits = m.benefits || {};
    const progress = m.level_progress || { percent: 0, need: 0 };
    const frozen = m.status === 'frozen';

    const txs = (m.transactions || []).map(t => {
        const info = t.type_info || { icon: '📝', label: t.type, color: '#8892b0' };
        const amountText = Math.abs(t.amount) >= 0.01
            ? `<div class="tx-amount" style="color: ${t.amount > 0 ? 'var(--neon-green)' : 'var(--neon-pink)'};">${t.amount > 0 ? '+' : '-'}¥${fmtMoney(Math.abs(t.amount))}</div>`
            : '';
        const pointsText = t.points_delta
            ? `<div class="tx-points" style="color: ${t.points_delta > 0 ? 'var(--neon-yellow)' : 'var(--neon-orange)'};">${t.points_delta > 0 ? '+' : ''}${t.points_delta} 积分</div>`
            : '';
        return `
            <div class="tx-item">
                <div class="tx-icon" style="color: ${info.color};">${info.icon}</div>
                <div class="tx-main">
                    <div class="tx-title">${escapeHtml(info.label)}${t.order_no ? ' · ' + escapeHtml(t.order_no) : ''}</div>
                    <div class="tx-note">${escapeHtml(t.note || '')}</div>
                    <div class="tx-time">${formatDateTime(t.created_at)} · ${escapeHtml(t.operator || '')}</div>
                </div>
                <div class="tx-right">
                    ${amountText}${pointsText}
                    <div class="tx-balance">余额 ¥${fmtMoney(t.balance_after)}</div>
                </div>
            </div>
        `;
    }).join('') || '<div style="padding: 24px; text-align: center; color: var(--text-muted);">暂无流水记录</div>';

    body.innerHTML = `
        <div class="member-detail-head" style="--lv-color: ${lv.color};">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px;">
                <div>
                    <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
                        <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                            ${lv.icon} ${lv.name}${m.level_locked ? ' 🔒 已锁定' : ''}
                        </span>
                        <span class="segment-tag" style="color: ${seg.color}; border-color: ${seg.color}55; background: ${seg.color}14;">
                            ${seg.icon} ${seg.label}
                        </span>
                    </div>
                    <div style="font-size: 20px; font-weight: 700; margin-top: 10px;">${escapeHtml(cust.name || '未知客户')}</div>
                    <div class="member-no">${escapeHtml(m.member_no)}${cust.company ? ' · ' + escapeHtml(cust.company) : ''}</div>
                </div>
                <div style="text-align: right;">
                    <div class="member-balance-num" style="font-size: 26px; color: ${lv.color};">¥${fmtMoney(g.amount)}</div>
                    <div class="member-balance-label">近 12 个月采购</div>
                    <div style="margin-top: 6px; font-size: 12px; color: var(--text-secondary);">✨ ${fmtInt(m.points)} 积分 · 可抵 ¥${fmtMoney(m.points_value)}</div>
                </div>
            </div>
            <div class="member-progress" style="margin-top: 16px;">
                <div class="member-progress-bar" style="width: ${progress.percent || 0}%; background: ${lv.color};"></div>
            </div>
            <div class="member-progress-text">
                ${progress.next_level
                    ? (progress.need > 0
                        ? `再采购 ¥${compactMoney(progress.need)} 升至 ${progress.next_level.icon} ${progress.next_level.name}`
                        : '已达升级门槛，点「重算等级」更新')
                    : '已是最高等级 👑'}
            </div>
        </div>

        <div class="rfm-grid">
            <div><span>近 12 月采购额</span><strong>¥${fmtMoney(g.amount)}</strong></div>
            <div><span>订单数</span><strong>${g.orders || 0} 单</strong></div>
            <div><span>客单价</span><strong>¥${fmtMoney(g.avg_order)}</strong></div>
            <div><span>最近采购</span><strong>${g.last_order_at ? formatDate(g.last_order_at) + `（${g.days_since_last} 天前）` : '从未采购'}</strong></div>
        </div>

        <div class="segment-advice" style="border-left-color: ${seg.color};">
            <div class="segment-advice-title">${seg.icon} ${seg.label} · 建议动作</div>
            <div>${escapeHtml(seg.advice || '')}</div>
        </div>

        ${m.level_stale ? `<div class="notice-bar notice-warning" style="margin-bottom: 12px;">
            ⚠️ 当前等级与近 12 个月采购额不匹配：按规则应为
            <b>${getLevelMeta(m.computed_level).icon} ${getLevelMeta(m.computed_level).name}</b>，
            点「🔄 重算等级」重新评定。
        </div>` : ''}

        <div class="tx-section-title" style="margin-top: 18px;">🎁 等级权益</div>
        <div class="benefit-grid">
            <div class="benefit-item"><span>采购折扣</span><strong style="color: ${lv.color};">${benefits.discount_text || '-'}</strong></div>
            <div class="benefit-item"><span>积分倍率</span><strong>×${benefits.points_rate || 1}</strong></div>
            <div class="benefit-item"><span>协议返点</span><strong>${Math.round((benefits.rebate_rate || 0) * 1000) / 10}%</strong></div>
            <div class="benefit-item"><span>账期</span><strong>${benefits.payment_days || 0} 天</strong></div>
            <div class="benefit-item"><span>信用额度</span><strong>¥${compactMoney(benefits.credit_limit || 0)}</strong></div>
            <div class="benefit-item"><span>预付款余额</span><strong>¥${fmtMoney(m.balance)}</strong></div>
        </div>
        <div class="perk-row">
            ${(benefits.perks || []).map(p => `<span class="perk-chip">${escapeHtml(p)}</span>`).join('')}
        </div>

        <div class="member-detail-actions">
            <button class="btn btn-primary btn-sm" onclick="openRechargeModal(${m.id})">💰 充值</button>
            <button class="btn btn-sm" onclick="openAdjustModal(${m.id})">🔧 调整余额</button>
            <button class="btn btn-sm" onclick="recalcLevel(${m.id})" ${m.level_locked ? 'disabled title="等级已锁定"' : ''}>🔄 重算等级</button>
            ${m.level_locked ? `<button class="btn btn-sm" onclick="unlockLevel(${m.id})">🔓 解锁自动定级</button>` : ''}
            <button class="btn btn-sm" onclick="toggleMemberStatus(${m.id}, '${frozen ? 'active' : 'frozen'}')">
                ${frozen ? '✅ 解冻' : '❄️ 冻结'}
            </button>
            <button class="btn btn-danger btn-sm" onclick="deleteMember(${m.id})">🗑️ 注销会员</button>
        </div>

        <div class="tx-section-title">📜 预付款与积分流水</div>
        <div class="tx-list">${txs}</div>
    `;
}

function formatDateTime(value) {
    if (!value) return '-';
    const d = new Date(value);
    if (isNaN(d)) return value;
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatDate(value) {
    if (!value) return '-';
    return String(value).substring(0, 10);
}

async function recalcLevel(memberId) {
    if (!confirm('将按近 12 个月采购额重新评定等级（可能升级，也可能降级）。确定继续吗？')) return;
    try {
        const res = await api(`/api/members/${memberId}/recalc`, { method: 'POST' });
        showToast(res.message || '已重算', res.changed ? 'success' : 'info');
        loadMembers(_memberPage);
        loadMemberStats();
        openMemberDetail(memberId);
    } catch (e) {}
}

async function unlockLevel(memberId) {
    try {
        await api(`/api/members/${memberId}`, { method: 'PUT', body: { unlock_level: true } });
        showToast('已解锁，等级将按采购额自动计算', 'success');
        loadMembers(_memberPage);
        openMemberDetail(memberId);
    } catch (e) {}
}

async function toggleMemberStatus(memberId, status) {
    try {
        await api(`/api/members/${memberId}`, { method: 'PUT', body: { status } });
        showToast(status === 'frozen' ? '会员已冻结' : '会员已解冻', 'success');
        loadMembers(_memberPage);
        loadMemberStats();
        openMemberDetail(memberId);
    } catch (e) {}
}

async function deleteMember(memberId) {
    if (!confirm('确定要注销这张会员卡吗？注销后无法恢复。')) return;
    try {
        await api(`/api/members/${memberId}`, { method: 'DELETE' });
        showToast('会员卡已注销', 'success');
        closeMemberDetail();
        loadMemberStats();
        loadMembers(_memberPage);
    } catch (e) {}
}

// ---------- 余额调整 ----------

function openAdjustModal(memberId) {
    _adjustTarget = memberId;
    document.getElementById('adjust-amount').value = '';
    document.getElementById('adjust-note').value = '';
    document.getElementById('member-adjust-modal').classList.remove('hidden');
}

function closeAdjustModal() {
    document.getElementById('member-adjust-modal').classList.add('hidden');
    _adjustTarget = null;
}

async function submitAdjust() {
    if (!_adjustTarget) return;
    const amount = parseFloat(document.getElementById('adjust-amount').value || 0) || 0;
    const note = document.getElementById('adjust-note').value.trim();
    if (!amount) {
        showToast('请输入不为 0 的调整金额', 'error');
        return;
    }
    if (!note) {
        showToast('请填写调整原因', 'error');
        return;
    }
    const btn = document.getElementById('adjust-submit-btn');
    btn.disabled = true;
    btn.textContent = '处理中...';
    try {
        const res = await api(`/api/members/${_adjustTarget}/adjust`, {
            method: 'POST',
            body: { amount, note },
        });
        showToast(res.message || '调整成功', 'success');
        const memberId = _adjustTarget;
        closeAdjustModal();
        loadMemberStats();
        loadMembers(_memberPage);
        openMemberDetail(memberId);
    } catch (e) {
    } finally {
        btn.disabled = false;
        btn.textContent = '确认调整';
    }
}

// ---------- 等级权益说明 ----------

async function openLevelHelp() {
    await loadMemberMeta();
    const body = document.getElementById('level-help-body');
    if (!body || !_memberMeta) return;
    const levels = _memberMeta.levels || [];
    const segs = _memberMeta.segments || [];
    const toCash = _memberMeta.points_to_cash || 100;
    const ratio = Math.round((_memberMeta.max_points_ratio || 0.3) * 100);
    const perYuan = _memberMeta.points_per_yuan || 1;

    body.innerHTML = `
        <div class="table-responsive">
            <table class="benefit-table">
                <thead>
                    <tr>
                        <th>等级</th><th>近 12 月采购门槛</th><th>折扣</th><th>积分倍率</th>
                        <th>返点</th><th>账期</th><th>信用额度</th><th>服务权益</th>
                    </tr>
                </thead>
                <tbody>
                    ${levels.map(l => `
                        <tr>
                            <td style="color:${l.color}; white-space:nowrap;">${l.icon} ${l.name}</td>
                            <td>¥${compactMoney(l.threshold)}</td>
                            <td>${l.discount < 1 ? (Math.round(l.discount * 100) / 10) + ' 折' : '—'}</td>
                            <td>×${l.points_rate}</td>
                            <td>${Math.round(l.rebate_rate * 100)}%</td>
                            <td>${l.payment_days ? l.payment_days + ' 天' : '—'}</td>
                            <td>${l.credit_limit ? '¥' + compactMoney(l.credit_limit) : '—'}</td>
                            <td style="white-space:normal;">${l.perks.join('、')}</td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        </div>

        <div class="tx-section-title" style="margin-top: 20px;">✨ 积分规则</div>
        <div class="form-hint" style="line-height: 2;">
            1. 订单<b>完成</b>后按「实付金额 × 等级积分倍率」发放积分（当前基础：消费 1 元 = ${perYuan} 积分）；<br>
            2. 积分可抵货款：<b>${toCash} 积分 = 1 元</b>，单笔最多抵扣订单金额的 <b>${ratio}%</b>；<br>
            3. 积分在收银台结算 / 订单完成时自动抵扣与发放，同一订单只发一次；<br>
            4. 订单取消不返积分，退款按比例扣回。
        </div>

        <div class="tx-section-title" style="margin-top: 20px;">🎯 客户分层与营销动作</div>
        <div class="segment-help">
            ${segs.map(s => `
                <div class="segment-help-row" style="border-left-color:${s.color};">
                    <div class="segment-help-title" style="color:${s.color};">${s.icon} ${s.label}</div>
                    <div class="segment-help-desc">${s.desc}</div>
                    <div class="segment-help-advice">👉 ${s.advice}</div>
                </div>
            `).join('')}
        </div>

        <div class="form-hint" style="margin-top: 16px; line-height: 1.9;">
            <b>等级怎么变：</b>等级 = 近 365 天「非取消订单」金额，滚动计算；每次订单完成或手动点「重算等级」时更新，
            有升有降（一年不采购会掉级）。手动指定等级会锁定，需点「解锁自动定级」才会再自动计算。
        </div>
    `;
    document.getElementById('level-help-modal').classList.remove('hidden');
}

function closeLevelHelp() {
    document.getElementById('level-help-modal').classList.add('hidden');
}

// ---------- 工具 ----------

function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}

window.initMembersPage = initMembersPage;
window.loadMembers = loadMembers;
window.debounceMemberSearch = debounceMemberSearch;
window.toggleSegmentFilter = toggleSegmentFilter;
window.openCreateMemberModal = openCreateMemberModal;
window.closeCreateMemberModal = closeCreateMemberModal;
window.submitCreateMember = submitCreateMember;
window.openRechargeModal = openRechargeModal;
window.closeRechargeModal = closeRechargeModal;
window.setRechargeAmount = setRechargeAmount;
window.updateRechargePreview = updateRechargePreview;
window.submitRecharge = submitRecharge;
window.openMemberDetail = openMemberDetail;
window.closeMemberDetail = closeMemberDetail;
window.toggleMemberStatus = toggleMemberStatus;
window.deleteMember = deleteMember;
window.recalcLevel = recalcLevel;
window.unlockLevel = unlockLevel;
window.openAdjustModal = openAdjustModal;
window.closeAdjustModal = closeAdjustModal;
window.submitAdjust = submitAdjust;
window.openLevelHelp = openLevelHelp;
window.closeLevelHelp = closeLevelHelp;

document.addEventListener('DOMContentLoaded', initMembersPage);

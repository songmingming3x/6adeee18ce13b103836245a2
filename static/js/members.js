// ========== 会员管理 ==========

let _members = [];
let _memberPage = 1;
let _memberTotal = 0;
let _memberPerPage = 12;
let _memberMeta = null;
let _memberStats = null;
let _currentMember = null;
let _allCustomersCache = null;
let _rechargeTarget = null;
let _adjustTarget = null;
let _memberSearchTimer = null;

function fmtMoney(n) {
    const num = Number(n || 0);
    return num.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function getLevelMeta(key) {
    const levels = (_memberMeta && _memberMeta.levels) || [];
    return levels.find(l => l.key === key) || { key: 'normal', name: '普通会员', icon: '🎫', color: '#8892b0', discount: 1 };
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
        const createLevel = document.getElementById('create-member-level');
        if (createLevel) {
            createLevel.innerHTML = _memberMeta.levels
                .map(l => `<option value="${l.key}" ${l.key === 'normal' ? 'selected' : ''}>${l.icon} ${l.name}（${Math.round(l.discount * 100) / 10} 折）</option>`)
                .join('');
        }
        return _memberMeta;
    } catch (e) {
        return null;
    }
}

// ---------- 统计 ----------

async function loadMemberStats() {
    try {
        _memberStats = await api('/api/members/stats');
    } catch (e) {
        return;
    }
    const s = _memberStats;
    setText('kpi-total', s.total);
    setText('kpi-active', `正常 ${s.active} / 冻结 ${s.frozen}`);
    setText('kpi-balance', `¥${fmtMoney(s.balance_total)}`);
    setText('kpi-recharge-total', `累计充值 ¥${fmtMoney(s.recharge_total)}`);
    setText('kpi-month-recharge', `¥${fmtMoney(s.month_recharge)}`);
    setText('kpi-month-bonus', `含赠送 ¥${fmtMoney(s.month_bonus)}`);
    setText('kpi-month-consume', `¥${fmtMoney(s.month_consume)}`);
    setText('kpi-consumed-total', `累计消费 ¥${fmtMoney(s.consumed_total)}`);

    renderLevelDist(s.by_level || []);
}

function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}

function renderLevelDist(byLevel) {
    const el = document.getElementById('level-dist');
    if (!el) return;
    const total = byLevel.reduce((sum, x) => sum + x.count, 0);
    if (!total) {
        el.innerHTML = '<div style="padding: 18px; color: var(--text-muted); font-size: 13px;">还没有会员，点击右上角「开通会员」开始</div>';
        return;
    }
    el.innerHTML = byLevel.map(x => {
        const lv = x.level;
        const pct = total ? Math.round(x.count / total * 100) : 0;
        return `
            <div class="level-dist-item">
                <div class="level-dist-head">
                    <span style="color: ${lv.color};">${lv.icon} ${lv.name}</span>
                    <span class="level-dist-num">${x.count} 人 · ¥${fmtMoney(x.balance)}</span>
                </div>
                <div class="level-dist-bar">
                    <div style="width: ${pct}%; background: ${lv.color}; box-shadow: 0 0 10px ${lv.color};"></div>
                </div>
            </div>
        `;
    }).join('');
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
    const sort = document.getElementById('member-sort')?.value || 'recent';

    let url = `/api/members?page=${page}&per_page=${_memberPerPage}&sort=${sort}`;
    if (keyword) url += `&keyword=${encodeURIComponent(keyword)}`;
    if (level) url += `&level=${level}`;
    if (status) url += `&status=${status}`;

    try {
        const res = await api(url);
        _members = res.members || [];
        _memberPage = res.page || page;
        _memberTotal = res.total || 0;
        setText('member-total-hint', `共 ${_memberTotal} 位会员`);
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
                <div class="empty-state-text">还没有会员卡<br>点击右上角「开通会员」为老客户开卡</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = _members.map(m => {
        const lv = m.level_info || getLevelMeta(m.level);
        const cust = m.customer || {};
        const progress = m.level_progress || { percent: 0, need: 0, next_level: null };
        const frozen = m.status === 'frozen';
        const nextText = progress.next_level
            ? `再充 ¥${fmtMoney(progress.need)} 升至 ${progress.next_level.icon} ${progress.next_level.name}`
            : '已是最高等级 👑';

        return `
        <div class="member-card ${frozen ? 'is-frozen' : ''}" style="--lv-color: ${lv.color};" onclick="openMemberDetail(${m.id})">
            <div class="member-card-top">
                <span class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                    ${lv.icon} ${lv.name}
                </span>
                ${frozen ? '<span class="member-status-tag">❄️ 已冻结</span>' : ''}
            </div>
            <div class="member-name">${escapeHtml(cust.name || '未知客户')}</div>
            <div class="member-no">${escapeHtml(m.member_no)}${cust.company ? ' · ' + escapeHtml(cust.company) : ''}</div>
            <div class="member-balance">
                <span class="member-balance-num">¥${fmtMoney(m.balance)}</span>
                <span class="member-balance-label">储值余额</span>
            </div>
            <div class="member-meta">
                <span>✨ ${m.points || 0} 积分</span>
                <span>累计充值 ¥${fmtMoney(m.total_recharge)}</span>
            </div>
            <div class="member-progress">
                <div class="member-progress-bar" style="width: ${progress.percent || 0}%; background: ${lv.color};"></div>
            </div>
            <div class="member-progress-text">${nextText}</div>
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

// ---------- 开通会员 ----------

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
        _allCustomersCache = available;

        if (!available.length) {
            select.innerHTML = '<option value="">所有客户都已开通会员</option>';
            hint.textContent = '没有可开卡的客户了';
        } else {
            select.innerHTML = '<option value="">请选择客户</option>' + available
                .map(c => `<option value="${c.id}">${escapeHtml(c.name)}${c.company ? ' · ' + escapeHtml(c.company) : ''}${c.phone ? ' · ' + escapeHtml(c.phone) : ''}</option>`)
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
    const level = document.getElementById('create-member-level').value || 'normal';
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
            body: { customer_id: parseInt(customerId), level, remark },
        });
        showToast(`开卡成功：${res.member_no}`, 'success');
        closeCreateMemberModal();
        loadMemberStats();
        loadMembers(1);
    } catch (e) {
        // api() 已弹 toast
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
        // api() 已弹 toast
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
    const progress = m.level_progress || { percent: 0, need: 0 };
    const frozen = m.status === 'frozen';

    const txs = (m.transactions || []).map(t => {
        const info = t.type_info || { icon: '📝', label: t.type, color: '#8892b0' };
        const sign = t.amount > 0 ? '+' : '';
        const color = t.amount >= 0 ? 'var(--neon-green)' : 'var(--neon-pink)';
        const bonusText = t.bonus > 0 ? `<span class="tx-bonus">赠 ¥${fmtMoney(t.bonus)}</span>` : '';
        const pointsText = t.points_delta ? `<span class="tx-points">${t.points_delta > 0 ? '+' : ''}${t.points_delta} 积分</span>` : '';
        return `
            <div class="tx-item">
                <div class="tx-icon" style="color: ${info.color};">${info.icon}</div>
                <div class="tx-main">
                    <div class="tx-title">${escapeHtml(info.label)}${t.order_no ? ' · ' + escapeHtml(t.order_no) : ''}</div>
                    <div class="tx-note">${escapeHtml(t.note || '')}</div>
                    <div class="tx-time">${formatDateTime(t.created_at)} · ${escapeHtml(t.operator || '')} ${pointsText}</div>
                </div>
                <div class="tx-right">
                    <div class="tx-amount" style="color: ${color};">${sign}¥${fmtMoney(Math.abs(t.amount))}</div>
                    ${bonusText}
                    <div class="tx-balance">余额 ¥${fmtMoney(t.balance_after)}</div>
                </div>
            </div>
        `;
    }).join('') || '<div style="padding: 24px; text-align: center; color: var(--text-muted);">暂无流水记录</div>';

    body.innerHTML = `
        <div class="member-detail-head" style="--lv-color: ${lv.color};">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px;">
                <div>
                    <div class="member-level-badge" style="color: ${lv.color}; border-color: ${lv.color}66; background: ${lv.color}14;">
                        ${lv.icon} ${lv.name} <span style="opacity: .7; font-size: 11px;">${Math.round(lv.discount * 100) / 10} 折</span>
                    </div>
                    <div style="font-size: 20px; font-weight: 700; margin-top: 10px;">${escapeHtml(cust.name || '未知客户')}</div>
                    <div class="member-no">${escapeHtml(m.member_no)}${cust.company ? ' · ' + escapeHtml(cust.company) : ''}</div>
                    ${cust.phone ? `<div class="member-no">📱 ${escapeHtml(cust.phone)}</div>` : ''}
                </div>
                <div style="text-align: right;">
                    <div class="member-balance-num" style="font-size: 28px; color: ${lv.color};">¥${fmtMoney(m.balance)}</div>
                    <div class="member-balance-label">储值余额</div>
                    <div style="margin-top: 6px; font-size: 12px; color: var(--text-secondary);">✨ ${m.points || 0} 积分</div>
                </div>
            </div>
            <div class="member-progress" style="margin-top: 16px;">
                <div class="member-progress-bar" style="width: ${progress.percent || 0}%; background: ${lv.color};"></div>
            </div>
            <div class="member-progress-text">
                ${progress.next_level ? `再充 ¥${fmtMoney(progress.need)} 升至 ${progress.next_level.icon} ${progress.next_level.name}` : '已是最高等级 👑'}
            </div>
        </div>

        <div class="member-detail-stats">
            <div><span>累计充值</span><strong>¥${fmtMoney(m.total_recharge)}</strong></div>
            <div><span>累计消费</span><strong>¥${fmtMoney(m.total_consumed)}</strong></div>
            <div><span>累计赠送</span><strong>¥${fmtMoney(m.total_bonus)}</strong></div>
            <div><span>开卡时间</span><strong>${formatDate(m.joined_at)}</strong></div>
        </div>

        <div class="member-detail-actions">
            <button class="btn btn-primary btn-sm" onclick="openRechargeModal(${m.id})">💰 充值</button>
            <button class="btn btn-sm" onclick="openAdjustModal(${m.id})">🔧 调整余额</button>
            <button class="btn btn-sm" onclick="toggleMemberStatus(${m.id}, '${frozen ? 'active' : 'frozen'}')">
                ${frozen ? '✅ 解冻' : '❄️ 冻结'}
            </button>
            <button class="btn btn-danger btn-sm" onclick="deleteMember(${m.id})">🗑️ 注销会员卡</button>
        </div>

        <div class="tx-section-title">📜 资金流水</div>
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

async function toggleMemberStatus(memberId, status) {
    try {
        await api(`/api/members/${memberId}`, { method: 'PUT', body: { status } });
        showToast(status === 'frozen' ? '会员卡已冻结' : '会员卡已解冻', 'success');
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

// ---------- 等级说明 ----------

async function openLevelHelp() {
    await loadMemberMeta();
    const body = document.getElementById('level-help-body');
    if (!body || !_memberMeta) return;
    const levels = _memberMeta.levels || [];
    const tiers = _memberMeta.bonus_tiers || [];

    body.innerHTML = `
        <div class="level-help-table">
            ${levels.map(l => `
                <div class="level-help-row">
                    <span style="color: ${l.color}; font-weight: 600;">${l.icon} ${l.name}</span>
                    <span>满 ¥${fmtMoney(l.threshold)} 自动升级</span>
                    <span>${Math.round(l.discount * 100) / 10} 折</span>
                </div>
            `).join('')}
        </div>
        <div class="tx-section-title" style="margin-top: 18px;">💰 充值赠送</div>
        <div class="level-help-table">
            ${tiers.map(t => `
                <div class="level-help-row">
                    <span>单笔满 ¥${fmtMoney(t.threshold)}</span>
                    <span style="color: var(--neon-green);">赠 ${Math.round(t.rate * 100)}%</span>
                </div>
            `).join('')}
        </div>
        <div class="form-hint" style="margin-top: 16px; line-height: 1.8;">
            1. 等级按「累计充值额」自动升级，只升不降；<br>
            2. 收银台选中会员客户后自动按等级折扣结算；<br>
            3. 消费 1 元累计 1 积分，退款会扣回对应积分；<br>
            4. 余额只能用于消费，不可提现，注销前需清零。
        </div>
    `;
    document.getElementById('level-help-modal').classList.remove('hidden');
}

function closeLevelHelp() {
    document.getElementById('level-help-modal').classList.add('hidden');
}

// ---------- 导出给 SPA / 内联事件 ----------
window.initMembersPage = initMembersPage;
window.loadMembers = loadMembers;
window.debounceMemberSearch = debounceMemberSearch;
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
window.openAdjustModal = openAdjustModal;
window.closeAdjustModal = closeAdjustModal;
window.submitAdjust = submitAdjust;
window.openLevelHelp = openLevelHelp;
window.closeLevelHelp = closeLevelHelp;

document.addEventListener('DOMContentLoaded', initMembersPage);

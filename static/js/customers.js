(function() {
// ========== 客户列表页逻辑 ==========

let currentPage = 1;
let totalPages = 1;
let currentView = 'grid';
let searchTimer = null;
let allTags = [];
let allSalesStages = [];
let allEmployees = [];
let lastCustomers = [];   // 最近一次加载的客户，切换卡片/列表视图时复用
let memberMeta = null;    // 会员等级 / 分层元数据
let memberStats = null;   // 会员经营概览
let memberSegmentFilter = '';  // 当前选中的 RFM 分层
let memberOverviewOpen = false;

// 销售阶段样式映射
const stageStyleMap = {
    lead:      { bg: 'rgba(148, 163, 184, 0.15)', color: '#5B6470', border: 'rgba(148, 163, 184, 0.3)' },
    interest:  { bg: 'rgba(59, 130, 246, 0.15)',  color: '#0071E3', border: 'rgba(59, 130, 246, 0.3)' },
    proposal:  { bg: 'rgba(139, 92, 246, 0.15)',  color: '#6D28D9', border: 'rgba(139, 92, 246, 0.3)' },
    quotation: { bg: 'rgba(245, 158, 11, 0.15)',  color: '#B45309', border: 'rgba(245, 158, 11, 0.3)' },
    won:       { bg: 'rgba(16, 185, 129, 0.15)',  color: '#1B7F3B', border: 'rgba(16, 185, 129, 0.3)' },
    lost:      { bg: 'rgba(239, 68, 68, 0.15)',   color: '#D70015', border: 'rgba(239, 68, 68, 0.3)' },
};

// 防抖搜索
function debounceSearch() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
        currentPage = 1;
        loadCustomers();
    }, 300);
}

// 切换视图
function switchView(view) {
    currentView = view;
    document.querySelectorAll('.view-toggle button').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.view === view);
    });
    document.getElementById('customer-grid-view').classList.toggle('hidden', view !== 'grid');
    document.getElementById('customer-list-view').classList.toggle('hidden', view !== 'list');

    // 另一个视图可能还没渲染过，切换时补一次，避免看到空表
    if (view === 'list') {
        renderCustomerTable(lastCustomers);
    } else if (view === 'grid') {
        renderCustomerGrid(lastCustomers);
    }
}

// 加载标签
async function loadTags() {
    try {
        allTags = await api('/api/tags');
        const select = document.getElementById('filter-tag');
        select.innerHTML = '<option value="">全部标签</option>';
        allTags.forEach(tag => {
            select.innerHTML += `<option value="${tag.id}">${escapeHtml(tag.name)}</option>`;
        });
    } catch (e) {
        console.error('加载标签失败', e);
    }
}

// 加载销售阶段
async function loadSalesStages() {
    try {
        allSalesStages = await api('/api/sales-stages');
        const select = document.getElementById('filter-stage');
        if (!select) return;
        select.innerHTML = '<option value="">全部阶段</option>';
        allSalesStages.forEach(s => {
            select.innerHTML += `<option value="${s.key}">${s.icon} ${s.label}</option>`;
        });

        // 从 URL 参数读取阶段筛选
        const params = new URLSearchParams(window.location.search);
        const stageParam = params.get('stage');
        if (stageParam) {
            select.value = stageParam;
        }
    } catch (e) {
        console.error('加载销售阶段失败', e);
    }
}

// 获取阶段标签 HTML
function getStageBadge(stageKey) {
    const stage = allSalesStages.find(s => s.key === stageKey);
    if (!stage) return '';
    const style = stageStyleMap[stageKey] || stageStyleMap.lead;
    return `<span class="stage-badge" style="background:${style.bg};color:${style.color};border:1px solid ${style.border};">
        ${stage.icon} ${stage.label}
    </span>`;
}

// 本公司徽标（合同乙方来源）
function ownCompanyBadge(c) {
    return c && c.is_own_company
        ? '<span class="own-company-badge" title="本公司：合同乙方（供方）默认抬头取自这里">本公司</span>'
        : '';
}

// 加载客户列表
async function loadCustomers() {
    const search = document.getElementById('search-input').value;
    const tagId = document.getElementById('filter-tag').value;
    const status = document.getElementById('filter-status').value;
    const stage = document.getElementById('filter-stage').value;
    const companyTypeEl = document.getElementById('filter-company-type');
    const companyType = companyTypeEl ? companyTypeEl.value : '';
    const memberEl = document.getElementById('filter-member');
    const hasMember = memberEl ? memberEl.value : '';
    const memberLevelEl = document.getElementById('filter-member-level');
    const memberLevel = memberLevelEl ? memberLevelEl.value : '';
    const sortVal = document.getElementById('filter-sort').value;
    // 用最后一个下划线拆分，兼容 updated_at_desc / member_balance_desc 这类多段字段名
    const splitAt = sortVal.lastIndexOf('_');
    const sortBy = splitAt > 0 ? sortVal.slice(0, splitAt) : sortVal;
    const sortOrder = splitAt > 0 ? sortVal.slice(splitAt + 1) : 'desc';

    const params = new URLSearchParams({
        page: currentPage,
        per_page: 12,
        search,
        tag_id: tagId,
        status,
        sales_stage: stage,
        is_own_company: companyType,
        sort_by: sortBy,
        sort_order: sortOrder,
    });
    if (hasMember) params.set('has_member', hasMember);
    if (memberLevel) params.set('member_level', memberLevel);
    if (memberSegmentFilter) params.set('member_segment', memberSegmentFilter);

    try {
        const data = await api('/api/customers?' + params.toString());

        totalPages = data.pages;
        lastCustomers = data.customers || [];

        if (currentView === 'grid') {
            renderCustomerGrid(data.customers);
        } else {
            renderCustomerTable(data.customers);
        }
        renderPagination(data.page, data.pages, data.total);

        // 更新统计
        loadStats();
    } catch (e) {
        console.error('加载客户失败', e);
    }
}

// ========== 会员能力（已并入客户列表） ==========

function memberMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function memberCompactMoney(n) {
    const num = Number(n || 0);
    return num >= 10000 ? (num / 10000).toFixed(1) + ' 万' : String(Math.round(num));
}

function memberFmtInt(n) {
    return Number(n || 0).toLocaleString('zh-CN');
}

async function loadMemberMeta() {
    if (memberMeta) return memberMeta;
    try {
        memberMeta = await api('/api/member-levels');
        const levelSelect = document.getElementById('filter-member-level');
        if (levelSelect) {
            levelSelect.innerHTML = '<option value="">全部会员等级</option>' +
                (memberMeta.levels || []).map(l =>
                    `<option value="${l.key}">${l.icon} ${escapeHtml(l.name)}</option>`
                ).join('');
        }
    } catch (e) {
        memberMeta = null;
    }
    return memberMeta;
}

async function loadMemberOverview() {
    try {
        memberStats = await api('/api/members/stats');
    } catch (e) {
        return;
    }
    const s = memberStats;
    const bySegment = s.by_segment || [];
    const sleeping = (bySegment.find(x => x.key === 'sleeping') || {}).count || 0;
    const lost = (bySegment.find(x => x.key === 'lost') || {}).count || 0;

    const setText = (id, text) => {
        const el = document.getElementById(id);
        if (el) el.textContent = text;
    };
    setText('mo-total', s.total);
    setText('mo-active', `正常 ${s.active} / 冻结 ${s.frozen}`);
    setText('mo-growth', `¥${memberCompactMoney(s.growth_total)}`);
    setText('mo-growth-window', `滚动 ${s.growth_window_days || 365} 天`);
    setText('mo-points', memberFmtInt(s.points_total));
    setText('mo-points-value', `可抵货款 ¥${memberMoney(s.points_value_total)}`);
    setText('mo-attention', sleeping + lost);
    setText('mo-attention-sub', `沉睡 ${sleeping} · 流失 ${lost}`);
    setText('member-overview-hint', `会员 ${s.total} 位 · 待营销 ${sleeping + lost} 位`);

    renderMemberSegments(bySegment);
}

function renderMemberSegments(list) {
    const el = document.getElementById('member-segment-grid');
    if (!el) return;
    const total = list.reduce((sum, x) => sum + (x.count || 0), 0);
    el.innerHTML = list.map(seg => {
        const active = memberSegmentFilter === seg.key;
        return `
            <div class="segment-chip ${active ? 'active' : ''}" style="--seg-color: ${seg.color};"
                 onclick="toggleMemberSegment('${seg.key}')">
                <div class="segment-icon">${seg.icon}</div>
                <div class="segment-info">
                    <div class="segment-label">${seg.label} <span class="segment-count">${seg.count} 人</span></div>
                    <div class="segment-desc">${seg.desc}</div>
                    <div class="segment-amount">采购 ¥${memberCompactMoney(seg.amount)}${total ? ' · ' + Math.round(seg.count / total * 100) + '%' : ''}</div>
                </div>
            </div>
        `;
    }).join('');
}

function toggleMemberSegment(key) {
    memberSegmentFilter = memberSegmentFilter === key ? '' : key;
    currentPage = 1;
    if (memberStats) renderMemberSegments(memberStats.by_segment || []);
    loadCustomers();
}

function toggleMemberOverview() {
    memberOverviewOpen = !memberOverviewOpen;
    const body = document.getElementById('member-overview-body');
    const arrow = document.getElementById('member-overview-arrow');
    if (body) body.classList.toggle('hidden', !memberOverviewOpen);
    if (arrow) arrow.textContent = memberOverviewOpen ? '▾' : '▸';
    if (memberOverviewOpen && !memberStats) loadMemberOverview();
}

function onMemberFilterChange() {
    const levelEl = document.getElementById('filter-member-level');
    const memberEl = document.getElementById('filter-member');
    // 选了等级就自动切到「仅会员」
    if (levelEl && levelEl.value && memberEl) memberEl.value = '1';
    currentPage = 1;
    loadCustomers();
}

function memberBadgeHtml(member) {
    const lv = (member && member.level_info) || {};
    const color = lv.color || '#5B6470';
    const frozen = member && member.status === 'frozen';
    return `<span class="member-level-badge" style="color:${color};border-color:${color}66;background:${color}14;">
        ${lv.icon || '💳'} ${escapeHtml(lv.name || '会员')}${frozen ? ' · 冻结' : ''}
    </span>`;
}

function memberStripHtml(c) {
    if (!c.member) {
        return `<div style="display:flex;align-items:center;gap:8px;font-size:12px;color:var(--text-muted);">
            <span>💳 未开通会员</span>
            <button class="btn btn-xs" onclick="event.stopPropagation(); openMemberCardQuick(${c.id})">开通会员</button>
        </div>`;
    }
    const m = c.member;
    return `<div style="display:flex;align-items:center;gap:8px;font-size:12px;flex-wrap:wrap;">
        ${memberBadgeHtml(m)}
        <span style="color:var(--text-secondary);">余额 ¥${memberMoney(m.balance)}</span>
        <span style="color:var(--text-muted);">✨ ${memberFmtInt(m.points)}</span>
    </div>`;
}

function memberTableCell(c) {
    if (!c.member) {
        return `<button class="btn btn-xs" onclick="event.stopPropagation(); openMemberCardQuick(${c.id})">开通会员</button>`;
    }
    return `<div style="display:flex;flex-direction:column;gap:3px;align-items:flex-start;">
        ${memberBadgeHtml(c.member)}
        <span style="font-size:11px;color:var(--text-muted);">余额 ¥${memberMoney(c.member.balance)} · ${memberFmtInt(c.member.points)} 积分</span>
    </div>`;
}

async function openMemberCardQuick(customerId) {
    if (!confirm('确定要为该客户开通会员卡吗？开通后可充值、享等级折扣。')) return;
    try {
        const res = await api('/api/members', { method: 'POST', body: { customer_id: customerId } });
        showToast(`开卡成功：${res.member_no || ''}`, 'success');
        loadCustomers();
        loadMemberOverview();
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 渲染卡片视图
function renderCustomerGrid(customers) {
    const grid = document.getElementById('customer-grid');
    if (customers.length === 0) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">📭</div>
                <div class="empty-state-text">暂无合作组织，点击右上角新建第一个</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = customers.map(c => {
        const tagsHTML = (c.tags || []).slice(0, 3).map(t => tagChipHtml(t)).join('');

        const priorityDots = Array(5).fill(0).map((_, i) =>
            `<span class="priority-dot ${i < c.priority ? 'active' : ''}"></span>`
        ).join('');

        const relCount = (c.relationships || []).length;

        return `
            <div class="customer-card" onclick="goToDetail(${c.id})">
                <div class="customer-card-header">
                    <div class="avatar" style="background: ${getAvatarColor(c.name)}">
                        ${getInitials(c.name)}
                    </div>
                    <div class="customer-info">
                        <h4>${escapeHtml(c.name)} ${ownCompanyBadge(c)}</h4>
                        <div class="company">${escapeHtml(c.company || c.title || '—')}</div>
                    </div>
                </div>
                <div class="customer-card-body">
                    ${c.email ? `<p><span>📧</span><span title="${escapeHtml(c.email)}">${escapeHtml(c.email)}</span></p>` : ''}
                    ${c.phone ? `<p><span>📱</span><span>${escapeHtml(c.phone)}</span></p>` : ''}
                    <p><span>🧾</span><span style="color: ${c.tax_no ? 'var(--text-secondary)' : 'var(--text-tertiary)'}; font-size: 12px;">
                        ${c.tax_no ? `信用代码 ${escapeHtml(c.tax_no)}` : '信用代码未填'}
                    </span></p>
                </div>
                <div class="mb-2">${getStageBadge(c.sales_stage)}</div>
                <div class="mb-2">${memberStripHtml(c)}</div>
                <div class="mb-2">${tagsHTML}</div>
                <div class="customer-card-footer">
                    <div class="relationship-count">
                        <span>🔗</span>
                        <span>${relCount} 个关系</span>
                    </div>
                    <div class="card-actions" style="display: flex; gap: 6px;">
                        <button class="btn btn-xs" onclick="event.stopPropagation(); openCustomerModal(${c.id})" title="编辑">✏️</button>
                        <button class="btn btn-xs btn-danger" data-name="${escapeHtml(c.name)}" onclick="event.stopPropagation(); deleteCustomer(${c.id}, this.dataset.name)" title="删除">🗑️</button>
                    </div>
                </div>
            </div>
        `;
    }).join('');
}

// 渲染列表视图
function renderCustomerTable(customers) {
    const tbody = document.getElementById('customer-table-body');
    if (customers.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="9" style="text-align: center; padding: 40px; color: #6B7280;">
                    暂无客户数据
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = customers.map(c => {
        const tagsHTML = (c.tags || []).map(t => tagChipHtml(t)).join('');

        return `
            <tr>
                <td>
                    <div class="flex items-center gap-2">
                        <div class="avatar avatar-sm" style="background: ${getAvatarColor(c.name)}">
                            ${getInitials(c.name)}
                        </div>
                        <span style="font-weight: 500;">${escapeHtml(c.name)}</span>
                        ${ownCompanyBadge(c)}
                    </div>
                </td>
                <td>${escapeHtml(c.company || '—')}</td>
                <td>${c.tax_no
                    ? `<span style="font-family: var(--font-mono); font-size: 12px;">${escapeHtml(c.tax_no)}</span>`
                    : '<span style="color: var(--text-tertiary); font-size: 12px;">未填</span>'}</td>
                <td>
                    <div>${c.email ? escapeHtml(c.email) : ''}</div>
                    <div style="color: #6B7280; font-size: 12px;">${c.phone ? escapeHtml(c.phone) : ''}</div>
                </td>
                <td>${getStageBadge(c.sales_stage)}</td>
                <td>${memberTableCell(c)}</td>
                <td>${tagsHTML}</td>
                <td>
                    <div class="priority-dots">
                        ${Array(5).fill(0).map((_, i) => `<span class="priority-dot ${i < c.priority ? 'active' : ''}"></span>`).join('')}
                    </div>
                </td>
                <td>
                    <button class="btn btn-sm" onclick="event.stopPropagation(); goToDetail(${c.id})">查看</button>
                    <button class="btn btn-sm" onclick="event.stopPropagation(); openCustomerModal(${c.id})">编辑</button>
                    <button class="btn btn-sm btn-danger" data-name="${escapeHtml(c.name)}" onclick="event.stopPropagation(); deleteCustomer(${c.id}, this.dataset.name)">删除</button>
                </td>
            </tr>
        `;
    }).join('');
}

// 渲染分页
function renderPagination(page, pages, total) {
    const pagination = document.getElementById('pagination');
    if (pages <= 1) {
        pagination.innerHTML = `<div style="color: #6B7280; font-size: 13px;">共 ${total} 个客户</div>`;
        return;
    }

    let html = `<button class="page-btn" onclick="goToPage(${page - 1})" ${page === 1 ? 'disabled' : ''}>上一页</button>`;

    // 页码逻辑
    const maxVisible = 5;
    let start = Math.max(1, page - Math.floor(maxVisible / 2));
    let end = Math.min(pages, start + maxVisible - 1);
    start = Math.max(1, end - maxVisible + 1);

    if (start > 1) {
        html += `<button class="page-btn" onclick="goToPage(1)">1</button>`;
        if (start > 2) html += `<span style="padding: 0 4px; color: #6B7280;">...</span>`;
    }

    for (let i = start; i <= end; i++) {
        html += `<button class="page-btn ${i === page ? 'active' : ''}" onclick="goToPage(${i})">${i}</button>`;
    }

    if (end < pages) {
        if (end < pages - 1) html += `<span style="padding: 0 4px; color: #6B7280;">...</span>`;
        html += `<button class="page-btn" onclick="goToPage(${pages})">${pages}</button>`;
    }

    html += `<button class="page-btn" onclick="goToPage(${page + 1})" ${page === pages ? 'disabled' : ''}>下一页</button>`;
    html += `<span style="margin-left: 12px; color: #6B7280; font-size: 13px;">共 ${total} 个</span>`;

    pagination.innerHTML = html;
}

function goToPage(page) {
    if (page < 1 || page > totalPages) return;
    currentPage = page;
    loadCustomers();
}

function goToDetail(id) {
    if (window.SpaRouter) {
        window.SpaRouter.navigateTo(`/customers/${id}`);
    } else {
        window.location.href = `/customers/${id}`;
    }
}

// 删除客户
function deleteCustomer(id, name) {
    if (!confirm(`确定要删除客户"${name}"吗？相关的关系和互动记录也会被删除，此操作不可撤销。`)) {
        return;
    }
    api(`/api/customers/${id}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        loadCustomers();
    }).catch(() => {});
}

// 打开新建/编辑客户弹窗
function openCustomerModal(customerId = null) {
    const isEdit = !!customerId;
    const title = isEdit ? '编辑合作组织' : '新建合作组织';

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
                <label class="form-label">负责人</label>
                <select class="form-select" id="f-owner">
                    <option value="">未分配</option>
                    ${allEmployees.map(e => `<option value="${e.id}">${escapeHtml(e.name)}${e.position_info ? ' · ' + e.position_info.label : ''}</option>`).join('')}
                </select>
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
        <button class="btn btn-primary" onclick="saveCustomer(${customerId || 'null'})">保存</button>
    `;

    openModal(title, content, footer);

    // 公司可从已有客户公司中选择；这里只填文本，不重复创建占位客户
    EntityPicker.attach(document.getElementById('f-company'), 'company', { customAsText: true });

    // 如果是编辑，加载数据
    if (isEdit) {
        api(`/api/customers/${customerId}`).then(c => {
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
            const ownerSel = document.getElementById('f-owner');
            if (ownerSel) ownerSel.value = c.owner_id || '';

            // 勾选标签
            const tagIds = (c.tags || []).map(t => t.id);
            document.querySelectorAll('.tag-checkbox').forEach(cb => {
                cb.checked = tagIds.includes(parseInt(cb.value));
            });
        }).catch(() => {});
    }
}

// 保存客户
function saveCustomer(customerId) {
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
        owner_id: document.getElementById('f-owner') && document.getElementById('f-owner').value
            ? parseInt(document.getElementById('f-owner').value) : null,
    };

    const url = customerId ? `/api/customers/${customerId}` : '/api/customers';
    const method = customerId ? 'PUT' : 'POST';

    api(url, { method, body: data }).then(() => {
        showToast(customerId ? '更新成功' : '创建成功', 'success');
        closeModal();
        loadCustomers();
    }).catch(() => {});
}

// HTML 转义
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// 加载员工（负责人下拉）
async function loadEmployees() {
    try {
        const res = await api('/api/employees');
        allEmployees = res.employees || [];
    } catch (e) {
        allEmployees = [];
    }
}

// 初始化
function initCustomersPage() {
    currentPage = 1;
    memberStats = null;

    // 从 /members 重定向或外部链接进入时，支持预置会员筛选
    const params = new URLSearchParams(location.search);
    const memberFilter = document.getElementById('filter-member');
    if (memberFilter) {
        memberFilter.value = (params.get('member') === '1' || params.get('level')) ? '1' : '';
    }
    memberSegmentFilter = params.get('segment') || '';

    // 概览默认收起，保持客户列表为主
    memberOverviewOpen = false;
    const overviewBody = document.getElementById('member-overview-body');
    const overviewArrow = document.getElementById('member-overview-arrow');
    if (overviewBody) overviewBody.classList.add('hidden');
    if (overviewArrow) overviewArrow.textContent = '▸';

    Promise.all([loadTags(), loadSalesStages(), loadEmployees(), loadMemberMeta()]).then(() => {
        const levelEl = document.getElementById('filter-member-level');
        if (levelEl && params.get('level')) levelEl.value = params.get('level');
        loadCustomers();
        loadMemberOverview();
        if (memberSegmentFilter) toggleMemberOverview();
    });
}

document.addEventListener('DOMContentLoaded', () => {
    initCustomersPage();
});

// 暴露到全局（供内联 onclick/onchange/oninput 调用）
window.debounceSearch = debounceSearch;
window.switchView = switchView;
window.loadCustomers = loadCustomers;
window.goToPage = goToPage;
window.goToDetail = goToDetail;
window.deleteCustomer = deleteCustomer;
window.openCustomerModal = openCustomerModal;
window.saveCustomer = saveCustomer;
window.toggleMemberOverview = toggleMemberOverview;
window.toggleMemberSegment = toggleMemberSegment;
window.onMemberFilterChange = onMemberFilterChange;
window.openMemberCardQuick = openMemberCardQuick;
window.loadMemberOverview = loadMemberOverview;

// SPA 路由切换时重新初始化
window.initCustomersPage = initCustomersPage;
})();

// ========== 资金账户 · 四流合一 ==========
// 依赖 app.js：api / openModal / closeModal / showToast / escapeHtml / localDateValue

window.F = {
    meta: null,
    tab: 'overview',
    pages: { orgs: 1, cases: 1, flows: 1, invoices: 1, advances: 1, goods: 1 },
    cache: { orgs: [], accounts: [], cases: [], flows: [], invoices: [], advances: [], goods: [] },
};

/* ---------------- 基础工具 ---------------- */

function fundMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fundDate(s) {
    return s ? String(s).slice(0, 10) : '—';
}

function fundDateTime(s) {
    return s ? String(s).replace('T', ' ').slice(0, 16) : '—';
}

function fundPill(label, color) {
    const c = color || '#5B6470';
    return `<span class="fund-pill" style="--pill:${c};">${escapeHtml(label || '')}</span>`;
}

function fundEmpty(cols, text) {
    return `<tr><td colspan="${cols}" class="fund-empty">${escapeHtml(text)}</td></tr>`;
}

function fundPager(id, data, fnName) {
    const box = document.getElementById(id);
    if (!box) return;
    const pages = data.pages || 1;
    if (pages <= 1) { box.innerHTML = ''; return; }
    box.innerHTML = Array.from({ length: pages }, (_, i) => i + 1)
        .filter(p => p === 1 || p === pages || Math.abs(p - data.page) <= 2)
        .map((p, idx, arr) => {
            const gap = idx > 0 && p - arr[idx - 1] > 1
                ? '<span class="fund-pager-gap">…</span>' : '';
            return `${gap}<button class="page-btn ${p === data.page ? 'active' : ''}" onclick="${fnName}(${p})">${p}</button>`;
        }).join('');
}

function fundOptions(items, selected, placeholder, valueKey = 'id', labelKey = 'name') {
    const head = placeholder !== null ? `<option value="">${escapeHtml(placeholder || '请选择')}</option>` : '';
    return head + (items || []).map(item => {
        const value = item[valueKey];
        const label = item[labelKey] ?? value;
        return `<option value="${value}" ${String(selected) === String(value) ? 'selected' : ''}>${escapeHtml(label)}</option>`;
    }).join('');
}

function fundEnumOptions(items, selected, placeholder) {
    return fundOptions(items || [], selected, placeholder, 'key', 'label');
}

async function fundMeta() {
    if (!F.meta) {
        F.meta = await api('/api/funds/meta');
        fillFundFilters();
    }
    return F.meta;
}

async function refreshFundMeta() {
    try {
        F.meta = await api('/api/funds/meta');
        fillFundFilters();
    } catch (e) {}
}

function fillFundFilters() {
    const e = F.meta.enums;
    const set = (id, items, placeholder) => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = `<option value="">${placeholder}</option>` +
            items.map(i => `<option value="${i.key}">${escapeHtml(i.label)}</option>`).join('');
    };
    set('org-type-filter', e.partner_org_types, '全部类型');
    set('case-status-filter', e.case_statuses, '全部状态');
    set('flow-type-filter', e.fund_types, '全部资金类型');
    set('flow-status-filter', e.flow_statuses, '全部状态');
    set('invoice-status-filter', e.invoice_statuses, '全部状态');
    set('advance-status-filter', e.advance_statuses, '全部状态');
    set('goods-type-filter', e.goods_flow_types, '全部类型');
}

function fundCache(kind, id) {
    return (F.cache[kind] || []).find(x => String(x.id) === String(id));
}

/* ---------------- 初始化 / Tab ---------------- */

async function initAccountsPage() {
    const tabs = document.getElementById('fund-tabs');
    if (!tabs) return;
    try {
        await fundMeta();
    } catch (e) { /* api 已提示 */ }
    switchFundTab(F.tab || 'overview', true);
}

function switchFundTab(tab, force) {
    F.tab = tab;
    document.querySelectorAll('.fund-tab').forEach(b =>
        b.classList.toggle('active', b.dataset.tab === tab));
    document.querySelectorAll('.fund-panel').forEach(p =>
        p.classList.toggle('active', p.id === `panel-${tab}`));

    if (tab === 'overview') loadOverview();
    else if (tab === 'orgs') loadOrgs(force ? 1 : F.pages.orgs);
    else if (tab === 'accounts') loadAccounts();
    else if (tab === 'cases') loadCases(force ? 1 : F.pages.cases);
    else if (tab === 'flows') loadFlows(force ? 1 : F.pages.flows);
    else if (tab === 'invoices') loadInvoices(force ? 1 : F.pages.invoices);
    else if (tab === 'advances') loadAdvances(force ? 1 : F.pages.advances);
    else if (tab === 'goods') loadGoods(force ? 1 : F.pages.goods);
}

/* ---------------- 概览 ---------------- */

async function loadKpi() {
    try {
        const d = await api('/api/funds/summary');
        const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
        set('kpi-own', '¥' + fundMoney(d.own_total));
        set('kpi-in', '¥' + fundMoney(d.month_in));
        set('kpi-out', '¥' + fundMoney(d.month_out));
        set('kpi-pending', d.pending_cases);
        set('kpi-cases', `共 ${d.total_cases} 张 · 四流齐全 ${d.four_flow_complete} 张`);
        set('kpi-unmatched', d.unmatched_flows);
        set('kpi-advance', '¥' + fundMoney(d.advance_remaining));
        set('kpi-advance-count', `${d.open_advances} 笔 · 发票累计 ¥${fundMoney(d.invoice_total)}`);
        set('kpi-accounts', `${d.accounts} 个账户 · ${d.partner_orgs} 个合作组织`);
    } catch (e) {}
}

async function loadOverview() {
    loadKpi();
    try {
        const cases = await api('/api/business-cases?four_flow=incomplete&per_page=6');
        F.cache.cases = cases.cases || [];
        const box = document.getElementById('overview-pending');
        if (box) {
            box.innerHTML = cases.cases.length ? cases.cases.map(c => `
                <div class="fund-list-item" onclick="showCaseDetail(${c.id})">
                    <div>
                        <div class="fund-list-title">${escapeHtml(c.case_no)} · ${escapeHtml(c.partner_org_name)}</div>
                        <div class="fund-list-sub">${c.four_flow_items.filter(i => !i.done).map(i => i.icon + i.label).join(' ') || '四流齐全'}
                            · 金额 ¥${fundMoney(c.total_amount)}</div>
                    </div>
                    <span class="fund-list-arrow">›</span>
                </div>`).join('')
                : '<div class="fund-empty">暂无待补齐四流的结算单</div>';
        }
    } catch (e) {}

    try {
        const flows = await api('/api/fund-flows?per_page=8');
        const box = document.getElementById('overview-flows');
        if (box) {
            box.innerHTML = flows.flows.length ? flows.flows.map(f => `
                <div class="fund-list-item">
                    <div>
                        <div class="fund-list-title">${escapeHtml(f.fund_type_label)} · ${escapeHtml(f.from_company || '—')} → ${escapeHtml(f.to_company || '—')}</div>
                        <div class="fund-list-sub">${fundDate(f.flow_date)} · ${escapeHtml(f.status_label)}${f.case_no ? ' · ' + escapeHtml(f.case_no) : ''}</div>
                    </div>
                    <strong class="fund-list-amount">¥${fundMoney(f.amount)}</strong>
                </div>`).join('')
                : '<div class="fund-empty">暂无资金流水</div>';
        }
    } catch (e) {}
}

/* ---------------- 合作组织 ---------------- */

async function loadOrgs(page = 1) {
    F.pages.orgs = page;
    const params = new URLSearchParams({ page, per_page: 20 });
    const kw = document.getElementById('org-keyword')?.value.trim();
    const type = document.getElementById('org-type-filter')?.value;
    if (kw) params.set('keyword', kw);
    if (type) params.set('org_type', type);
    try {
        const data = await api(`/api/partner-orgs?${params}`);
        F.cache.orgs = data.orgs || [];
        const tbody = document.getElementById('org-table-body');
        if (tbody) {
            tbody.innerHTML = F.cache.orgs.length ? F.cache.orgs.map(o => `
                <tr>
                    <td class="fund-mono">${escapeHtml(o.org_code)}</td>
                    <td><strong>${escapeHtml(o.name)}</strong>${o.legal_person ? `<div class="fund-sub">法人：${escapeHtml(o.legal_person)}</div>` : ''}</td>
                    <td class="fund-mono">${escapeHtml(o.credit_code || '—')}</td>
                    <td>${escapeHtml(o.org_type_label)}</td>
                    <td>${escapeHtml(o.manager_name || '—')}</td>
                    <td>${o.account_count}</td>
                    <td>${o.case_count}</td>
                    <td>${o.status === 'active' ? fundPill('启用', '#1B7F3B') : fundPill('停用', '#5B6470')}</td>
                    <td style="text-align:right; white-space:nowrap;">
                        <button class="btn btn-xs" onclick="openOrgModal(${o.id})">编辑</button>
                        <button class="btn btn-xs" onclick="deleteOrg(${o.id})">删除</button>
                    </td>
                </tr>`).join('') : fundEmpty(9, '还没有合作组织，点右上角「＋ 合作组织」新增');
        }
        fundPager('org-pagination', data, 'loadOrgs');
    } catch (e) {}
}

function openOrgModal(id) {
    const o = id ? fundCache('orgs', id) : null;
    const e = F.meta.enums;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">组织名称 *</label><input class="form-input" id="org-name" value="${escapeHtml(o?.name || '')}"></div>
            <div class="form-group"><label class="form-label">统一社会信用代码</label><input class="form-input" id="org-credit" maxlength="18" value="${escapeHtml(o?.credit_code || '')}" placeholder="18 位"></div>
            <div class="form-group"><label class="form-label">组织类型</label><select class="form-select" id="org-type">${fundEnumOptions(e.partner_org_types, o?.org_type, null)}</select></div>
            <div class="form-group"><label class="form-label">客户经理</label><select class="form-select" id="org-manager">${fundOptions(F.meta.employees, o?.manager_id, '未指定')}</select></div>
            <div class="form-group"><label class="form-label">法人</label><input class="form-input" id="org-legal" value="${escapeHtml(o?.legal_person || '')}"></div>
            <div class="form-group"><label class="form-label">税务联系电话</label><input class="form-input" id="org-tax-phone" value="${escapeHtml(o?.tax_phone || '')}"></div>
            <div class="form-group fund-span-2"><label class="form-label">税务地址</label><input class="form-input" id="org-tax-address" value="${escapeHtml(o?.tax_address || '')}"></div>
            <div class="form-group"><label class="form-label">状态</label><select class="form-select" id="org-status">
                <option value="active" ${o?.status !== 'inactive' ? 'selected' : ''}>启用</option>
                <option value="inactive" ${o?.status === 'inactive' ? 'selected' : ''}>停用</option></select></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><textarea class="form-input" id="org-remark" rows="2">${escapeHtml(o?.remark || '')}</textarea></div>
        </div>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveOrg(${id || 'null'})">保存</button>`;
    openModal(id ? '编辑合作组织' : '新增合作组织', body, footer, { width: 640 });
}

async function saveOrg(id) {
    const body = {
        name: document.getElementById('org-name').value.trim(),
        credit_code: document.getElementById('org-credit').value.trim(),
        org_type: document.getElementById('org-type').value,
        manager_id: document.getElementById('org-manager').value || null,
        legal_person: document.getElementById('org-legal').value.trim(),
        tax_phone: document.getElementById('org-tax-phone').value.trim(),
        tax_address: document.getElementById('org-tax-address').value.trim(),
        status: document.getElementById('org-status').value,
        remark: document.getElementById('org-remark').value.trim(),
    };
    if (!body.name) { showToast('请填写组织名称', 'error'); return; }
    try {
        await api(id ? `/api/partner-orgs/${id}` : '/api/partner-orgs', { method: id ? 'PUT' : 'POST', body });
        showToast('已保存', 'success');
        closeModal();
        loadOrgs(id ? F.pages.orgs : 1);
        refreshFundMeta();
        loadKpi();
    } catch (e) {}
}

async function deleteOrg(id) {
    if (!confirm('删除该合作组织？')) return;
    try {
        await api(`/api/partner-orgs/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadOrgs(F.pages.orgs);
        refreshFundMeta();
        loadKpi();
    } catch (e) {}
}

/* ---------------- 对公账户 ---------------- */

async function loadAccounts() {
    try {
        const data = await api('/api/accounts');
        F.cache.accounts = [...(data.own || []), ...(data.external || [])];
        const hint = document.getElementById('own-account-hint');
        if (hint) hint.textContent = `${data.own.length} 个账户 · 合计 ¥${fundMoney(data.own_total)}`;
        const ownBox = document.getElementById('own-accounts');
        if (ownBox) {
            ownBox.innerHTML = data.own.length ? data.own.map(a => `
                <div class="acct-card own" onclick="openAccountModal(${a.id})">
                    <div class="acct-card-top"><span class="acct-badge">${escapeHtml(a.holder_label)}</span>
                        <span class="acct-bank">${escapeHtml(a.bank_name || '')}${a.account_no_tail ? ' · ' + escapeHtml(a.account_no_tail) : ''}</span></div>
                    <div class="acct-name">${escapeHtml(a.name)}</div>
                    <div class="acct-balance">¥${fundMoney(a.balance)}</div>
                    <div class="acct-foot"><span>流入 ¥${fundMoney(a.in_total)}</span><span>流出 ¥${fundMoney(a.out_total)}</span></div>
                </div>`).join('') : '<div class="acct-empty">还没有本公司账户，点「新增账户」添加</div>';
        }
        const tbody = document.getElementById('external-account-body');
        if (tbody) {
            tbody.innerHTML = data.external.length ? data.external.map(a => `
                <tr>
                    <td>${escapeHtml(a.partner_org_name || a.company_name || '—')}</td>
                    <td>${escapeHtml(a.name)}</td>
                    <td>${a.account_type === 'private' ? '私人' : '对公'}</td>
                    <td>${escapeHtml(a.bank_name || '—')}${a.bank_branch ? `<div class="fund-sub">${escapeHtml(a.bank_branch)}</div>` : ''}</td>
                    <td class="fund-mono">${escapeHtml(a.account_no || '—')}</td>
                    <td>${a.is_default ? fundPill('默认', '#0071E3') : '—'}</td>
                    <td>${a.status === 'active' ? fundPill('启用', '#1B7F3B') : fundPill('停用', '#5B6470')}</td>
                    <td style="text-align:right;"><button class="btn btn-xs" onclick="openAccountModal(${a.id})">编辑</button></td>
                </tr>`).join('') : fundEmpty(8, '还没有合作组织账户');
        }
    } catch (e) {}
}

function openAccountModal(id) {
    const a = id ? fundCache('accounts', id) : null;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">账户归属</label><select class="form-select" id="acct-kind">
                <option value="own" ${a?.kind !== 'external' ? 'selected' : ''}>本公司</option>
                <option value="external" ${a?.kind === 'external' ? 'selected' : ''}>合作组织</option></select></div>
            <div class="form-group"><label class="form-label">合作组织</label><select class="form-select" id="acct-org">${fundOptions(F.meta.partner_orgs, a?.partner_org_id, '不绑定')}</select></div>
            <div class="form-group"><label class="form-label">账户名称 *</label><input class="form-input" id="acct-name" value="${escapeHtml(a?.name || '')}" placeholder="如：平安银行 5997"></div>
            <div class="form-group"><label class="form-label">账户性质</label><select class="form-select" id="acct-type">
                <option value="public" ${a?.account_type !== 'private' ? 'selected' : ''}>对公账户</option>
                <option value="private" ${a?.account_type === 'private' ? 'selected' : ''}>私人账户</option></select></div>
            <div class="form-group"><label class="form-label">开户行</label><input class="form-input" id="acct-bank" value="${escapeHtml(a?.bank_name || '')}"></div>
            <div class="form-group"><label class="form-label">开户支行</label><input class="form-input" id="acct-branch" value="${escapeHtml(a?.bank_branch || '')}"></div>
            <div class="form-group"><label class="form-label">账号 / 卡号</label><input class="form-input" id="acct-no" value="${escapeHtml(a?.account_no || '')}"></div>
            <div class="form-group"><label class="form-label">联系人</label><input class="form-input" id="acct-contact" value="${escapeHtml(a?.contact || '')}"></div>
            <div class="form-group"><label class="form-label">期初余额（本公司）</label><input type="number" step="0.01" class="form-input" id="acct-opening" value="${a?.opening_balance ?? 0}"></div>
            <div class="form-group"><label class="form-label">默认收付账户</label><label class="fund-check"><input type="checkbox" id="acct-default" ${a?.is_default ? 'checked' : ''}> 设为该组织默认账户</label></div>
            <div class="form-group fund-span-2"><label class="form-label">开户资料 / 附件说明</label><input class="form-input" id="acct-attachments" value="${escapeHtml(a?.attachments || '')}" placeholder="如：开户许可证已归档"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><input class="form-input" id="acct-notes" value="${escapeHtml(a?.notes || '')}"></div>
        </div>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveAccount(${id || 'null'})">保存</button>`;
    openModal(id ? '编辑账户' : '新增账户', body, footer, { width: 640 });
}

async function saveAccount(id) {
    const body = {
        kind: document.getElementById('acct-kind').value,
        partner_org_id: document.getElementById('acct-org').value || null,
        name: document.getElementById('acct-name').value.trim(),
        account_type: document.getElementById('acct-type').value,
        bank_name: document.getElementById('acct-bank').value.trim(),
        bank_branch: document.getElementById('acct-branch').value.trim(),
        account_no: document.getElementById('acct-no').value.trim(),
        contact: document.getElementById('acct-contact').value.trim(),
        opening_balance: parseFloat(document.getElementById('acct-opening').value || 0) || 0,
        is_default: document.getElementById('acct-default').checked,
        attachments: document.getElementById('acct-attachments').value.trim(),
        notes: document.getElementById('acct-notes').value.trim(),
    };
    if (!body.name) { showToast('请填写账户名称', 'error'); return; }
    try {
        await api(id ? `/api/accounts/${id}` : '/api/accounts', { method: id ? 'PUT' : 'POST', body });
        showToast('已保存', 'success');
        closeModal();
        loadAccounts();
        refreshFundMeta();
        loadKpi();
    } catch (e) {}
}

/* ---------------- 业务结算单 ---------------- */

function fourFlowChips(items) {
    if (!items) return '—';
    return `<div class="fund-flow-chips">` + items.map(i =>
        `<span class="fund-flow-chip ${i.done ? 'done' : ''}" title="${escapeHtml(i.label)}">${i.icon}${escapeHtml(i.label.replace('流', ''))}</span>`
    ).join('') + `</div>`;
}

async function loadCases(page = 1) {
    F.pages.cases = page;
    const params = new URLSearchParams({ page, per_page: 20 });
    const kw = document.getElementById('case-keyword')?.value.trim();
    const status = document.getElementById('case-status-filter')?.value;
    const flow = document.getElementById('case-flow-filter')?.value;
    if (kw) params.set('keyword', kw);
    if (status) params.set('status', status);
    if (flow) params.set('four_flow', flow);
    try {
        const data = await api(`/api/business-cases?${params}`);
        F.cache.cases = data.cases || [];
        const tbody = document.getElementById('case-table-body');
        if (tbody) {
            tbody.innerHTML = F.cache.cases.length ? F.cache.cases.map(c => `
                <tr>
                    <td class="fund-mono">${escapeHtml(c.case_no)}</td>
                    <td><strong>${escapeHtml(c.partner_org_name)}</strong><div class="fund-sub">${escapeHtml(c.partner_org_credit_code || '')}</div></td>
                    <td><div>${escapeHtml(c.contract_no || '未绑合同')}</div><div class="fund-sub">${escapeHtml(c.order_no || '未绑订单')}</div></td>
                    <td>${escapeHtml(c.manager_name || '—')}</td>
                    <td style="text-align:right;" class="fund-mono">¥${fundMoney(c.total_amount)}</td>
                    <td>${fourFlowChips(c.four_flow_items)}</td>
                    <td>${fundPill(c.status_label, c.status_color)}</td>
                    <td style="text-align:right; white-space:nowrap;">
                        <button class="btn btn-xs" onclick="showCaseDetail(${c.id})">详情</button>
                        ${['settled', 'archived', 'void'].includes(c.status) ? '' : `<button class="btn btn-xs" onclick="closeCase(${c.id})">关闭</button>`}
                        ${c.status === 'settled' ? `<button class="btn btn-xs" onclick="archiveCase(${c.id})">归档</button>` : ''}
                        ${c.status === 'draft' ? `<button class="btn btn-xs" onclick="deleteCase(${c.id})">删除</button>` : ''}
                    </td>
                </tr>`).join('') : fundEmpty(8, '还没有业务结算单，点右上角「＋ 结算单」创建');
        }
        fundPager('case-pagination', data, 'loadCases');
    } catch (e) {}
}

function openCaseModal(id) {
    const c = id ? fundCache('cases', id) : null;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">合作组织 *</label><select class="form-select" id="case-org">${fundOptions(F.meta.partner_orgs, c?.partner_org_id, '请选择')}</select></div>
            <div class="form-group"><label class="form-label">客户经理</label><select class="form-select" id="case-manager">${fundOptions(F.meta.employees, c?.manager_id, '未指定')}</select></div>
            <div class="form-group"><label class="form-label">合同</label><select class="form-select" id="case-contract" onchange="onCaseContractChange()">${fundOptions(F.meta.contracts, c?.contract_id, '请选择合同', 'id', 'contract_no')}</select></div>
            <div class="form-group"><label class="form-label">订单</label><select class="form-select" id="case-order" onchange="onCaseOrderChange()">${fundOptions(F.meta.orders, c?.order_id, '请选择订单', 'id', 'order_no')}</select></div>
            <div class="form-group"><label class="form-label">我方收付主体</label><select class="form-select" id="case-entity">${fundOptions(F.meta.own_accounts, c?.our_entity_id, '未指定')}</select></div>
            <div class="form-group"><label class="form-label">结算金额</label><input type="number" step="0.01" class="form-input" id="case-total" value="${c?.total_amount ?? 0}"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><textarea class="form-input" id="case-remark" rows="2">${escapeHtml(c?.remark || '')}</textarea></div>
        </div>
        <p class="form-hint">结算单关闭前必须同时具备：合同、发票、对公资金流水、签收货物。</p>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveCase(${id || 'null'})">保存</button>`;
    openModal(id ? '编辑结算单' : '新增业务结算单', body, footer, { width: 640 });
}

function onCaseContractChange() {
    const id = document.getElementById('case-contract').value;
    const c = (F.meta.contracts || []).find(x => String(x.id) === String(id));
    if (c && c.total_amount > 0) document.getElementById('case-total').value = c.total_amount;
}

function onCaseOrderChange() {
    const id = document.getElementById('case-order').value;
    const o = (F.meta.orders || []).find(x => String(x.id) === String(id));
    if (!o) return;
    if (o.contract_id) document.getElementById('case-contract').value = o.contract_id;
    if (o.total_amount > 0) document.getElementById('case-total').value = o.total_amount;
}

async function saveCase(id) {
    const body = {
        partner_org_id: document.getElementById('case-org').value || null,
        manager_id: document.getElementById('case-manager').value || null,
        contract_id: document.getElementById('case-contract').value || null,
        order_id: document.getElementById('case-order').value || null,
        our_entity_id: document.getElementById('case-entity').value || null,
        total_amount: parseFloat(document.getElementById('case-total').value || 0) || 0,
        remark: document.getElementById('case-remark').value.trim(),
    };
    if (!body.partner_org_id) { showToast('请选择合作组织', 'error'); return; }
    try {
        await api(id ? `/api/business-cases/${id}` : '/api/business-cases', { method: id ? 'PUT' : 'POST', body });
        showToast('已保存', 'success');
        closeModal();
        loadCases(id ? F.pages.cases : 1);
        refreshFundMeta();
        loadKpi();
    } catch (e) {}
}

async function showCaseDetail(id) {
    try {
        const c = await api(`/api/business-cases/${id}`);
        const rows = (items, cols, render, empty) => items.length
            ? items.map(render).join('') : fundEmpty(cols, empty);
        const body = `
            <div class="fund-detail-head">
                <div><div class="fund-detail-title">${escapeHtml(c.case_no)} · ${escapeHtml(c.partner_org_name)}</div>
                    <div class="fund-sub">信用代码 ${escapeHtml(c.partner_org_credit_code || '—')} · 客户经理 ${escapeHtml(c.manager_name || '—')}</div></div>
                <div style="text-align:right;"><div class="fund-detail-amount">¥${fundMoney(c.total_amount)}</div>${fundPill(c.status_label, c.status_color)}</div>
            </div>
            <div class="fund-four-big">${(c.four_flow_items || []).map(i => `
                <div class="fund-four-big-item ${i.done ? 'done' : ''}"><span>${i.icon}</span><strong>${escapeHtml(i.label)}</strong><em>${i.done ? '已关联' : '缺失'}</em></div>`).join('')}</div>
            <div class="fund-detail-stats">
                <span>合同 ${escapeHtml(c.contract_no || '—')}</span>
                <span>订单 ${escapeHtml(c.order_no || '—')}</span>
                <span>开票 ¥${fundMoney(c.invoice_amount)}</span>
                <span>资金 ¥${fundMoney(c.fund_amount)}</span>
            </div>
            <h4 class="fund-detail-subtitle">资金流水（对公货款）</h4>
            <div class="table-container"><table class="data-table"><thead><tr><th>日期</th><th>方向</th><th>金额</th><th>银行流水号</th><th>状态</th></tr></thead><tbody>
                ${rows(c.flows.filter(f => f.fund_type === 'corporate_payment'), 5, f => `<tr><td>${fundDate(f.flow_date)}</td><td>${escapeHtml(f.direction_label)}</td><td>¥${fundMoney(f.amount)}</td><td class="fund-mono">${escapeHtml(f.bank_serial_no || '—')}</td><td>${fundPill(f.status_label, f.status === 'void' ? '#D70015' : '#0071E3')}</td></tr>`, '暂无对公流水')}
            </tbody></table></div>
            <h4 class="fund-detail-subtitle">发票</h4>
            <div class="table-container"><table class="data-table"><thead><tr><th>日期</th><th>发票号</th><th>价税合计</th><th>状态</th></tr></thead><tbody>
                ${rows(c.invoices, 4, i => `<tr><td>${fundDate(i.invoice_date)}</td><td class="fund-mono">${escapeHtml(i.invoice_no)}</td><td>¥${fundMoney(i.total_amount)}</td><td>${fundPill(i.status_label, i.status_color)}</td></tr>`, '暂无发票')}
            </tbody></table></div>
            <h4 class="fund-detail-subtitle">货物流</h4>
            <div class="table-container"><table class="data-table"><thead><tr><th>类型</th><th>单据号</th><th>数量</th><th>签收人</th><th>状态</th></tr></thead><tbody>
                ${rows(c.goods_flows, 5, g => `<tr><td>${escapeHtml(g.flow_type_label)}</td><td class="fund-mono">${escapeHtml(g.doc_no || g.tracking_no || '—')}</td><td>${g.quantity}</td><td>${escapeHtml(g.signed_by || '—')}</td><td>${fundPill(g.status_label, g.status_color)}</td></tr>`, '暂无货物流')}
            </tbody></table></div>
            <h4 class="fund-detail-subtitle">垫付链路</h4>
            <div class="table-container"><table class="data-table"><thead><tr><th>垫付单</th><th>金额</th><th>已返还</th><th>状态</th></tr></thead><tbody>
                ${rows(c.advances, 4, a => `<tr><td class="fund-mono">${escapeHtml(a.advance_no)}</td><td>¥${fundMoney(a.amount)}</td><td>¥${fundMoney(a.returned_amount)}</td><td>${fundPill(a.status_label, a.status_color)}</td></tr>`, '无垫付')}
            </tbody></table></div>`;
        const actions = ['settled', 'archived', 'void'].includes(c.status) ? ''
            : `<button class="btn" onclick="closeCase(${c.id})">关闭结算</button>`;
        openModal('结算单详情', body, `<button class="btn" onclick="closeModal()">关闭</button>${actions}`, { width: 860 });
    } catch (e) {}
}

async function closeCase(id) {
    if (!confirm('关闭结算单？关闭前会校验四流完整性。')) return;
    try {
        await api(`/api/business-cases/${id}/close`, { method: 'POST', body: {} });
        showToast('结算单已关闭', 'success');
        closeModal();
        loadCases(F.pages.cases);
        loadKpi();
    } catch (e) {}
}

async function archiveCase(id) {
    if (!confirm('归档该结算单？归档前所有资金流水必须已勾对。')) return;
    try {
        await api(`/api/business-cases/${id}/archive`, { method: 'POST', body: {} });
        showToast('已归档', 'success');
        loadCases(F.pages.cases);
        loadKpi();
    } catch (e) {}
}

async function deleteCase(id) {
    if (!confirm('删除该结算单？')) return;
    try {
        await api(`/api/business-cases/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadCases(F.pages.cases);
        loadKpi();
    } catch (e) {}
}

/* ---------------- 资金流水 ---------------- */

async function loadFlows(page = 1) {
    F.pages.flows = page;
    const params = new URLSearchParams({ page, per_page: 30 });
    const from = document.getElementById('flow-date-from')?.value;
    const to = document.getElementById('flow-date-to')?.value;
    const type = document.getElementById('flow-type-filter')?.value;
    const status = document.getElementById('flow-status-filter')?.value;
    const kw = document.getElementById('flow-keyword')?.value.trim();
    if (from) params.set('date_from', from);
    if (to) params.set('date_to', to);
    if (type) params.set('fund_type', type);
    if (status) params.set('status', status);
    if (kw) params.set('keyword', kw);
    try {
        const data = await api(`/api/fund-flows?${params}`);
        F.cache.flows = data.flows || [];
        const tbody = document.getElementById('flow-table-body');
        const summary = document.getElementById('flow-summary');
        if (summary) summary.textContent = `共 ${data.total} 笔 · 流入 ¥${fundMoney(data.sum_in)} · 流出 ¥${fundMoney(data.sum_out)}`;
        if (tbody) {
            tbody.innerHTML = F.cache.flows.length ? F.cache.flows.map(f => `
                <tr>
                    <td class="fund-mono">${fundDate(f.flow_date)}</td>
                    <td><span class="flow-dir dir-${f.direction}">${f.direction_icon} ${escapeHtml(f.direction_label)}</span>
                        <div class="fund-sub">${escapeHtml(f.fund_type_label)}</div></td>
                    <td class="flow-route"><span class="flow-from">${escapeHtml(f.from_company || '—')}</span><span class="flow-arrow">→</span><span class="flow-to">${escapeHtml(f.to_company || '—')}</span></td>
                    <td style="text-align:right;font-weight:600;font-variant-numeric:tabular-nums;">${f.direction === 'in' ? '+' : (f.direction === 'out' ? '−' : '')}¥${fundMoney(f.amount)}</td>
                    <td class="fund-mono">${escapeHtml(f.case_no || '—')}</td>
                    <td class="fund-mono">${escapeHtml(f.bank_serial_no || '—')}</td>
                    <td>${fundPill(f.status_label, f.status === 'void' ? '#D70015' : (f.status === 'reconciled' ? '#1B7F3B' : '#0071E3'))}</td>
                    <td>${fundPill(f.reconciliation_label, f.reconciliation_status === 'matched' ? '#1B7F3B' : (f.reconciliation_status === 'diff' ? '#D70015' : '#B45309'))}</td>
                    <td style="text-align:right;white-space:nowrap;">
                        ${f.status !== 'void' && f.reconciliation_status !== 'matched' ? `<button class="btn btn-xs" onclick="reconcileFlow(${f.id})">勾对</button>` : ''}
                        ${f.status !== 'void' ? `<button class="btn btn-xs" onclick="voidFlow(${f.id})">红冲</button>` : ''}
                        ${f.status === 'draft' ? `<button class="btn btn-xs" onclick="deleteFlow(${f.id})">删除</button>` : ''}
                    </td>
                </tr>`).join('') : fundEmpty(9, '暂无资金流水');
        }
        fundPager('flow-pagination', data, 'loadFlows');
    } catch (e) {}
}

function openFlowModal(direction = 'in') {
    const e = F.meta.enums;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">资金方向 *</label><select class="form-select" id="flow-dir" onchange="onFlowDirChange()">
                <option value="in">收款（对方 → 我方）</option><option value="out">付款（我方 → 对方）</option><option value="internal">内部调拨</option></select></div>
            <div class="form-group"><label class="form-label">资金类型 *</label><select class="form-select" id="flow-fund-type" onchange="onFlowTypeChange()">
                ${fundEnumOptions(e.fund_types.filter(t => !['advance', 'advance_return'].includes(t.key)), 'corporate_payment', null)}</select></div>
            <div class="form-group"><label class="form-label">日期</label><input type="date" class="form-input" id="flow-date" value="${localDateValue()}"></div>
            <div class="form-group"><label class="form-label">金额 *</label><input type="number" step="0.01" min="0" class="form-input" id="flow-amount" placeholder="0.00"></div>
            <div class="form-group"><label class="form-label" id="flow-from-label">付款账户</label><select class="form-select" id="flow-from"></select></div>
            <div class="form-group"><label class="form-label" id="flow-to-label">收款账户</label><select class="form-select" id="flow-to"></select></div>
            <div class="form-group" id="flow-case-wrap"><label class="form-label">业务结算单 *</label><select class="form-select" id="flow-case">${fundOptions(F.meta.cases, '', '请选择结算单', 'id', 'case_no')}</select></div>
            <div class="form-group" id="flow-bank-wrap"><label class="form-label">银行流水号 *</label><input class="form-input" id="flow-bank-serial" placeholder="银行回单流水号"></div>
            <div class="form-group"><label class="form-label">结算方式</label><select class="form-select" id="flow-method">${fundEnumOptions(e.fund_methods, 'bank', null)}</select></div>
            <div class="form-group"><label class="form-label">分类</label><select class="form-select" id="flow-category">${fundEnumOptions(e.fund_categories, 'sale', null)}</select></div>
            <div class="form-group"><label class="form-label">对方单号</label><input class="form-input" id="flow-ref"></div>
            <div class="form-group"><label class="form-label">凭证附件说明</label><input class="form-input" id="flow-attachment" placeholder="回单/凭证编号"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><input class="form-input" id="flow-note"></div>
        </div>
        <p class="form-hint" id="flow-hint">对公货款必须关联业务结算单并填写银行流水号；个人垫付/返还在「垫付」页登记。</p>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveFlow()">保存</button>`;
    openModal('记一笔资金流水', body, footer, { width: 680 });
    document.getElementById('flow-dir').value = direction;
    onFlowDirChange();
    onFlowTypeChange();
}

function onFlowDirChange() {
    const dir = document.getElementById('flow-dir').value;
    const accounts = F.meta.accounts || [];
    const own = accounts.filter(a => a.kind === 'own');
    const ext = accounts.filter(a => a.kind !== 'own');
    const fromSel = document.getElementById('flow-from');
    const toSel = document.getElementById('flow-to');
    const fromLabel = document.getElementById('flow-from-label');
    const toLabel = document.getElementById('flow-to-label');
    if (dir === 'in') {
        fromLabel.textContent = '付款方（合作组织账户）';
        toLabel.textContent = '收款方（本公司账户）';
        fromSel.innerHTML = fundOptions(ext, '', '请选择');
        toSel.innerHTML = fundOptions(own, '', '请选择');
    } else if (dir === 'out') {
        fromLabel.textContent = '付款方（本公司账户）';
        toLabel.textContent = '收款方（合作组织账户）';
        fromSel.innerHTML = fundOptions(own, '', '请选择');
        toSel.innerHTML = fundOptions(ext, '', '请选择');
    } else {
        fromLabel.textContent = '转出账户';
        toLabel.textContent = '转入账户';
        fromSel.innerHTML = fundOptions(own, '', '请选择');
        toSel.innerHTML = fundOptions(own, '', '请选择');
        const typeSel = document.getElementById('flow-fund-type');
        if (typeSel) typeSel.value = 'other';
    }
    onFlowTypeChange();
}

function onFlowTypeChange() {
    const type = document.getElementById('flow-fund-type')?.value;
    const dir = document.getElementById('flow-dir')?.value;
    const isCorp = type === 'corporate_payment';
    const caseWrap = document.getElementById('flow-case-wrap');
    const bankWrap = document.getElementById('flow-bank-wrap');
    if (caseWrap) caseWrap.style.display = isCorp ? '' : 'none';
    if (bankWrap) bankWrap.style.display = isCorp ? '' : 'none';
    const cat = document.getElementById('flow-category');
    if (cat) {
        if (isCorp) cat.value = dir === 'out' ? 'purchase' : 'sale';
        else if (cat.value === 'sale' || cat.value === 'purchase') cat.value = 'other';
    }
}

async function saveFlow() {
    const dir = document.getElementById('flow-dir').value;
    const type = document.getElementById('flow-fund-type').value;
    const body = {
        direction: dir,
        fund_type: type,
        flow_date: document.getElementById('flow-date').value,
        amount: parseFloat(document.getElementById('flow-amount').value || 0),
        from_account_id: document.getElementById('flow-from').value || null,
        to_account_id: document.getElementById('flow-to').value || null,
        case_id: document.getElementById('flow-case').value || null,
        bank_serial_no: document.getElementById('flow-bank-serial').value.trim(),
        method: document.getElementById('flow-method').value,
        category: document.getElementById('flow-category').value,
        reference_no: document.getElementById('flow-ref').value.trim(),
        attachment: document.getElementById('flow-attachment').value.trim(),
        note: document.getElementById('flow-note').value.trim(),
    };
    if (!body.amount || body.amount <= 0) { showToast('请输入金额', 'error'); return; }
    if (type === 'corporate_payment' && !body.case_id) { showToast('对公货款必须选择结算单', 'error'); return; }
    if (type === 'corporate_payment' && !body.bank_serial_no) { showToast('请填写银行流水号', 'error'); return; }
    try {
        await api('/api/fund-flows', { method: 'POST', body });
        showToast('已记录', 'success');
        closeModal();
        loadFlows(1);
        loadKpi();
    } catch (e) {}
}

async function reconcileFlow(id) {
    if (!confirm('确认该笔流水已与银行对账单勾对？')) return;
    try {
        await api(`/api/fund-flows/${id}/reconcile`, { method: 'POST', body: { status: 'matched' } });
        showToast('已勾对', 'success');
        loadFlows(F.pages.flows);
        loadKpi();
    } catch (e) {}
}

async function voidFlow(id) {
    if (!confirm('红冲该笔流水？红冲后不可恢复。')) return;
    try {
        await api(`/api/fund-flows/${id}/void`, { method: 'POST', body: {} });
        showToast('已红冲', 'success');
        loadFlows(F.pages.flows);
        loadKpi();
    } catch (e) {}
}

async function deleteFlow(id) {
    if (!confirm('删除该草稿流水？')) return;
    try {
        await api(`/api/fund-flows/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadFlows(F.pages.flows);
        loadKpi();
    } catch (e) {}
}

/* ---------------- 发票 ---------------- */

async function loadInvoices(page = 1) {
    F.pages.invoices = page;
    const params = new URLSearchParams({ page, per_page: 30 });
    const kw = document.getElementById('invoice-keyword')?.value.trim();
    const status = document.getElementById('invoice-status-filter')?.value;
    if (kw) params.set('keyword', kw);
    if (status) params.set('status', status);
    try {
        const data = await api(`/api/invoices?${params}`);
        F.cache.invoices = data.invoices || [];
        const tbody = document.getElementById('invoice-table-body');
        if (tbody) {
            tbody.innerHTML = F.cache.invoices.length ? F.cache.invoices.map(i => `
                <tr>
                    <td class="fund-mono">${fundDate(i.invoice_date)}</td>
                    <td class="fund-mono">${escapeHtml(i.invoice_no)}</td>
                    <td>${escapeHtml(i.invoice_type_label)}</td>
                    <td>${escapeHtml(i.seller_name || '—')}</td>
                    <td>${escapeHtml(i.buyer_name || '—')}</td>
                    <td style="text-align:right;" class="fund-mono">¥${fundMoney(i.total_amount)}</td>
                    <td class="fund-mono">${escapeHtml(i.case_no || '—')}</td>
                    <td>${fundPill(i.status_label, i.status_color)}</td>
                    <td style="text-align:right;white-space:nowrap;">
                        <button class="btn btn-xs" onclick="openInvoiceModal(${i.id})">编辑</button>
                        <button class="btn btn-xs" onclick="deleteInvoice(${i.id})">删除</button>
                    </td>
                </tr>`).join('') : fundEmpty(9, '暂无发票');
        }
        fundPager('invoice-pagination', data, 'loadInvoices');
    } catch (e) {}
}

function fillInvoiceBuyer() {
    const caseId = document.getElementById('invoice-case').value;
    const c = (F.meta.cases || []).find(x => String(x.id) === String(caseId));
    const org = c ? (F.meta.partner_orgs || []).find(o => o.id === c.partner_org_id) : null;
    if (org) {
        document.getElementById('invoice-buyer').value = org.name || '';
        document.getElementById('invoice-buyer-credit').value = org.credit_code || '';
    }
    calcInvoice();
}

function calcInvoice(force) {
    const excl = parseFloat(document.getElementById('invoice-excl').value || 0) || 0;
    const rate = parseFloat(document.getElementById('invoice-rate').value || 0) || 0;
    const taxEl = document.getElementById('invoice-tax');
    const totalEl = document.getElementById('invoice-total');
    if (force || !taxEl.value) taxEl.value = (excl * rate / 100).toFixed(2);
    if (force || !totalEl.value) totalEl.value = (excl + parseFloat(taxEl.value || 0)).toFixed(2);
}

function openInvoiceModal(id) {
    const inv = id ? fundCache('invoices', id) : null;
    const e = F.meta.enums;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">业务结算单</label><select class="form-select" id="invoice-case" onchange="fillInvoiceBuyer()">${fundOptions(F.meta.cases, inv?.case_id, '不关联', 'id', 'case_no')}</select></div>
            <div class="form-group"><label class="form-label">发票号码 *</label><input class="form-input" id="invoice-no" value="${escapeHtml(inv?.invoice_no || '')}"></div>
            <div class="form-group"><label class="form-label">发票代码</label><input class="form-input" id="invoice-code" value="${escapeHtml(inv?.invoice_code || '')}"></div>
            <div class="form-group"><label class="form-label">发票类型</label><select class="form-select" id="invoice-type">${fundEnumOptions(e.invoice_types, inv?.invoice_type, null)}</select></div>
            <div class="form-group"><label class="form-label">开票日期</label><input type="date" class="form-input" id="invoice-date" value="${inv?.invoice_date ? fundDate(inv.invoice_date) : localDateValue()}"></div>
            <div class="form-group"><label class="form-label">状态</label><select class="form-select" id="invoice-status">${fundEnumOptions(e.invoice_statuses, inv?.status, null)}</select></div>
            <div class="form-group"><label class="form-label">销售方</label><input class="form-input" id="invoice-seller" value="${escapeHtml(inv?.seller_name || '')}"></div>
            <div class="form-group"><label class="form-label">销售方信用代码</label><input class="form-input" id="invoice-seller-credit" value="${escapeHtml(inv?.seller_credit_code || '')}"></div>
            <div class="form-group"><label class="form-label">购买方</label><input class="form-input" id="invoice-buyer" value="${escapeHtml(inv?.buyer_name || '')}"></div>
            <div class="form-group"><label class="form-label">购买方信用代码</label><input class="form-input" id="invoice-buyer-credit" value="${escapeHtml(inv?.buyer_credit_code || '')}"></div>
            <div class="form-group"><label class="form-label">不含税金额</label><input type="number" step="0.01" class="form-input" id="invoice-excl" value="${inv?.amount_excl_tax ?? 0}" oninput="calcInvoice(true)"></div>
            <div class="form-group"><label class="form-label">税率（%）</label><input type="number" step="0.01" class="form-input" id="invoice-rate" value="${inv?.tax_rate ?? 0}" oninput="calcInvoice(true)"></div>
            <div class="form-group"><label class="form-label">税额</label><input type="number" step="0.01" class="form-input" id="invoice-tax" value="${inv?.tax_amount ?? 0}" oninput="calcInvoice(false)"></div>
            <div class="form-group"><label class="form-label">价税合计</label><input type="number" step="0.01" class="form-input" id="invoice-total" value="${inv?.total_amount ?? 0}"></div>
            <div class="form-group"><label class="form-label">红冲对应发票号</label><input class="form-input" id="invoice-red" value="${escapeHtml(inv?.red_offset_no || '')}"></div>
            <div class="form-group"><label class="form-label">附件说明</label><input class="form-input" id="invoice-attachment" value="${escapeHtml(inv?.attachment || '')}"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><input class="form-input" id="invoice-remark" value="${escapeHtml(inv?.remark || '')}"></div>
        </div>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveInvoice(${id || 'null'})">保存</button>`;
    openModal(id ? '编辑发票' : '新增发票', body, footer, { width: 720 });
}

async function saveInvoice(id) {
    const body = {
        case_id: document.getElementById('invoice-case').value || null,
        invoice_no: document.getElementById('invoice-no').value.trim(),
        invoice_code: document.getElementById('invoice-code').value.trim(),
        invoice_type: document.getElementById('invoice-type').value,
        invoice_date: document.getElementById('invoice-date').value,
        status: document.getElementById('invoice-status').value,
        seller_name: document.getElementById('invoice-seller').value.trim(),
        seller_credit_code: document.getElementById('invoice-seller-credit').value.trim(),
        buyer_name: document.getElementById('invoice-buyer').value.trim(),
        buyer_credit_code: document.getElementById('invoice-buyer-credit').value.trim(),
        amount_excl_tax: parseFloat(document.getElementById('invoice-excl').value || 0) || 0,
        tax_rate: parseFloat(document.getElementById('invoice-rate').value || 0) || 0,
        tax_amount: parseFloat(document.getElementById('invoice-tax').value || 0) || 0,
        total_amount: parseFloat(document.getElementById('invoice-total').value || 0) || 0,
        red_offset_no: document.getElementById('invoice-red').value.trim(),
        attachment: document.getElementById('invoice-attachment').value.trim(),
        remark: document.getElementById('invoice-remark').value.trim(),
    };
    if (!body.invoice_no) { showToast('请填写发票号码', 'error'); return; }
    if (body.total_amount <= 0) { showToast('价税合计必须大于 0', 'error'); return; }
    try {
        await api(id ? `/api/invoices/${id}` : '/api/invoices', { method: id ? 'PUT' : 'POST', body });
        showToast('已保存', 'success');
        closeModal();
        loadInvoices(id ? F.pages.invoices : 1);
        loadKpi();
    } catch (e) {}
}

async function deleteInvoice(id) {
    if (!confirm('删除该发票？')) return;
    try {
        await api(`/api/invoices/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadInvoices(F.pages.invoices);
        loadKpi();
    } catch (e) {}
}

/* ---------------- 垫付 ---------------- */

async function loadAdvances(page = 1) {
    F.pages.advances = page;
    const params = new URLSearchParams({ page, per_page: 30 });
    const kw = document.getElementById('advance-keyword')?.value.trim();
    const status = document.getElementById('advance-status-filter')?.value;
    if (kw) params.set('keyword', kw);
    if (status) params.set('status', status);
    try {
        const data = await api(`/api/advances?${params}`);
        F.cache.advances = data.advances || [];
        const summary = document.getElementById('advance-summary');
        if (summary) summary.textContent = `共 ${data.total} 笔 · 未返还 ¥${fundMoney(data.sum_remaining)}`;
        const tbody = document.getElementById('advance-table-body');
        if (tbody) {
            tbody.innerHTML = F.cache.advances.length ? F.cache.advances.map(a => `
                <tr>
                    <td class="fund-mono">${escapeHtml(a.advance_no)}</td>
                    <td>${escapeHtml(a.partner_org_name)}</td>
                    <td>${escapeHtml(a.manager_name)}</td>
                    <td class="fund-mono">${fundDate(a.advance_date)}</td>
                    <td style="text-align:right;" class="fund-mono">¥${fundMoney(a.amount)}</td>
                    <td style="text-align:right;" class="fund-mono">¥${fundMoney(a.returned_amount)}</td>
                    <td class="fund-mono">${escapeHtml(a.settlement_flow_no || '—')}</td>
                    <td>${fundPill(a.status_label, a.status_color)}</td>
                    <td style="text-align:right;white-space:nowrap;">
                        ${a.status === 'advanced' ? `<button class="btn btn-xs" onclick="openAdvanceVerify(${a.id})">验收</button>` : ''}
                        ${['advanced', 'verified'].includes(a.status) ? `<button class="btn btn-xs" onclick="openAdvanceSettle(${a.id})">对公结算</button>` : ''}
                        ${['settled', 'returning'].includes(a.status) ? `<button class="btn btn-xs" onclick="openAdvanceReturn(${a.id})">返还</button>` : ''}
                        ${a.status === 'advanced' ? `<button class="btn btn-xs" onclick="deleteAdvance(${a.id})">删除</button>` : ''}
                    </td>
                </tr>`).join('') : fundEmpty(9, '暂无垫付单');
        }
        fundPager('advance-pagination', data, 'loadAdvances');
    } catch (e) {}
}

function openAdvanceModal() {
    const e = F.meta.enums;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">合作组织 *</label><select class="form-select" id="adv-org" onchange="onAdvanceOrgChange()">${fundOptions(F.meta.partner_orgs, '', '请选择')}</select></div>
            <div class="form-group"><label class="form-label">客户经理 *</label><select class="form-select" id="adv-manager">${fundOptions(F.meta.employees, '', '请选择')}</select></div>
            <div class="form-group"><label class="form-label">业务结算单</label><select class="form-select" id="adv-case" onchange="onAdvanceCaseChange()">${fundOptions(F.meta.cases, '', '不关联', 'id', 'case_no')}</select></div>
            <div class="form-group"><label class="form-label">垫付日期</label><input type="date" class="form-input" id="adv-date" value="${localDateValue()}"></div>
            <div class="form-group"><label class="form-label">垫付金额 *</label><input type="number" step="0.01" class="form-input" id="adv-amount"></div>
            <div class="form-group"><label class="form-label">收款方</label><input class="form-input" id="adv-payee" placeholder="默认合作组织名称"></div>
            <div class="form-group"><label class="form-label">支付方式</label><select class="form-select" id="adv-method">${fundEnumOptions(e.fund_methods, 'bank', null)}</select></div>
            <div class="form-group"><label class="form-label">预计返还日期</label><input type="date" class="form-input" id="adv-return-date"></div>
            <div class="form-group fund-span-2"><label class="form-label">垫付凭证 *</label><input class="form-input" id="adv-proof" placeholder="转账凭证号 / 说明"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><input class="form-input" id="adv-remark"></div>
        </div>
        <p class="form-hint">垫付资金单独记账，不计入对公货款；验收 → 对公结算 → 返还，三步凭证齐全后自动关闭。</p>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveAdvance()">保存</button>`;
    openModal('登记个人垫付', body, footer, { width: 680 });
}

function onAdvanceOrgChange() {
    const orgId = document.getElementById('adv-org').value;
    const org = (F.meta.partner_orgs || []).find(o => String(o.id) === String(orgId));
    if (org?.manager_id) document.getElementById('adv-manager').value = org.manager_id;
    if (org) document.getElementById('adv-payee').value = org.name;
}

function onAdvanceCaseChange() {
    const caseId = document.getElementById('adv-case').value;
    const c = (F.meta.cases || []).find(x => String(x.id) === String(caseId));
    if (!c) return;
    document.getElementById('adv-org').value = c.partner_org_id;
    if (c.manager_id) document.getElementById('adv-manager').value = c.manager_id;
    onAdvanceOrgChange();
}

async function saveAdvance() {
    const body = {
        partner_org_id: document.getElementById('adv-org').value || null,
        manager_id: document.getElementById('adv-manager').value || null,
        case_id: document.getElementById('adv-case').value || null,
        advance_date: document.getElementById('adv-date').value,
        amount: parseFloat(document.getElementById('adv-amount').value || 0) || 0,
        payee_name: document.getElementById('adv-payee').value.trim(),
        pay_method: document.getElementById('adv-method').value,
        expected_return_date: document.getElementById('adv-return-date').value || null,
        proof: document.getElementById('adv-proof').value.trim(),
        remark: document.getElementById('adv-remark').value.trim(),
    };
    if (!body.partner_org_id) { showToast('请选择合作组织', 'error'); return; }
    if (!body.manager_id) { showToast('请选择客户经理', 'error'); return; }
    if (body.amount <= 0) { showToast('请填写垫付金额', 'error'); return; }
    if (!body.proof) { showToast('请填写垫付凭证', 'error'); return; }
    try {
        await api('/api/advances', { method: 'POST', body });
        showToast('垫付单已登记', 'success');
        closeModal();
        loadAdvances(1);
        loadKpi();
    } catch (e) {}
}

function openAdvanceVerify(id) {
    const body = `<div class="form-group"><label class="form-label">到货验收凭证 *</label>
        <input class="form-input" id="adv-verify-proof" placeholder="验收单号 / 签收说明"></div>`;
    openModal('垫付到货验收', body,
        `<button class="btn" onclick="closeModal()">取消</button>
         <button class="btn btn-primary" onclick="submitAdvanceVerify(${id})">确认验收</button>`, { width: 480 });
}

async function submitAdvanceVerify(id) {
    const proof = document.getElementById('adv-verify-proof').value.trim();
    if (!proof) { showToast('请填写验收凭证', 'error'); return; }
    try {
        await api(`/api/advances/${id}/verify`, { method: 'POST', body: { proof } });
        showToast('已验收', 'success');
        closeModal();
        loadAdvances(F.pages.advances);
    } catch (e) {}
}

async function openAdvanceSettle(id) {
    const a = fundCache('advances', id);
    let flows = [];
    if (a?.case_id) {
        try {
            const data = await api(`/api/fund-flows?case_id=${a.case_id}&fund_type=corporate_payment&per_page=100`);
            flows = (data.flows || []).filter(f => f.status !== 'void');
        } catch (e) {}
    }
    if (!flows.length) {
        showToast('该结算单还没有对公货款流水，请先在「资金流水」登记', 'error');
        return;
    }
    const body = `
        <div class="form-group"><label class="form-label">对公结算流水 *</label>
            <select class="form-select" id="adv-settle-flow">${flows.map(f =>
                `<option value="${f.id}">${fundDate(f.flow_date)} · ${escapeHtml(f.direction_label)} ¥${fundMoney(f.amount)} · ${escapeHtml(f.bank_serial_no || f.flow_no)}</option>`).join('')}</select></div>
        <div class="form-group"><label class="form-label">对公结算凭证 *</label>
            <input class="form-input" id="adv-settle-proof" placeholder="结算单号 / 银行回单号"></div>`;
    openModal('垫付转对公结算', body,
        `<button class="btn" onclick="closeModal()">取消</button>
         <button class="btn btn-primary" onclick="submitAdvanceSettle(${id})">确认结算</button>`, { width: 540 });
}

async function submitAdvanceSettle(id) {
    const body = {
        settlement_flow_id: document.getElementById('adv-settle-flow').value || null,
        proof: document.getElementById('adv-settle-proof').value.trim(),
    };
    if (!body.proof) { showToast('请填写对公结算凭证', 'error'); return; }
    try {
        await api(`/api/advances/${id}/settle`, { method: 'POST', body });
        showToast('已完成对公结算', 'success');
        closeModal();
        loadAdvances(F.pages.advances);
    } catch (e) {}
}

function openAdvanceReturn(id) {
    const a = fundCache('advances', id);
    if (!a) return;
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">本次返还金额 *</label>
                <input type="number" step="0.01" class="form-input" id="adv-return-amount" value="${a.remaining_amount}"></div>
            <div class="form-group"><label class="form-label">返还日期</label><input type="date" class="form-input" id="adv-return-flow-date" value="${localDateValue()}"></div>
            <div class="form-group"><label class="form-label">返还方式</label>
                <select class="form-select" id="adv-return-method"><option value="bank">银行转账</option><option value="wechat">微信</option><option value="alipay">支付宝</option><option value="cash">现金</option></select></div>
            <div class="form-group fund-span-2"><label class="form-label">返还凭证 *</label><input class="form-input" id="adv-return-proof" placeholder="返还回单号 / 说明"></div>
        </div>
        <p class="form-hint">剩余可返还 ¥${fundMoney(a.remaining_amount)}；返还资金单独标记，不计入对公收入。</p>`;
    openModal('垫付款返还', body,
        `<button class="btn" onclick="closeModal()">取消</button>
         <button class="btn btn-primary" onclick="submitAdvanceReturn(${id})">确认返还</button>`, { width: 560 });
}

async function submitAdvanceReturn(id) {
    const body = {
        amount: parseFloat(document.getElementById('adv-return-amount').value || 0) || 0,
        flow_date: document.getElementById('adv-return-flow-date').value,
        method: document.getElementById('adv-return-method').value,
        proof: document.getElementById('adv-return-proof').value.trim(),
    };
    if (body.amount <= 0) { showToast('请填写返还金额', 'error'); return; }
    if (!body.proof) { showToast('请填写返还凭证', 'error'); return; }
    try {
        await api(`/api/advances/${id}/return`, { method: 'POST', body });
        showToast('已登记返还', 'success');
        closeModal();
        loadAdvances(F.pages.advances);
        loadKpi();
    } catch (e) {}
}

async function deleteAdvance(id) {
    if (!confirm('删除该垫付单？')) return;
    try {
        await api(`/api/advances/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadAdvances(F.pages.advances);
        loadKpi();
    } catch (e) {}
}

/* ---------------- 货物流 ---------------- */

async function loadGoods(page = 1) {
    F.pages.goods = page;
    const params = new URLSearchParams({ page, per_page: 30 });
    const kw = document.getElementById('goods-keyword')?.value.trim();
    const type = document.getElementById('goods-type-filter')?.value;
    if (kw) params.set('keyword', kw);
    if (type) params.set('flow_type', type);
    try {
        const data = await api(`/api/goods-flows?${params}`);
        F.cache.goods = data.goods_flows || [];
        const tbody = document.getElementById('goods-table-body');
        if (tbody) {
            tbody.innerHTML = F.cache.goods.length ? F.cache.goods.map(g => `
                <tr>
                    <td class="fund-mono">${escapeHtml(g.goods_no)}</td>
                    <td>${escapeHtml(g.flow_type_label)}</td>
                    <td class="fund-mono">${escapeHtml(g.case_no)}</td>
                    <td class="fund-mono">${escapeHtml(g.doc_no || '—')}</td>
                    <td>${escapeHtml(g.logistics_company || '—')}${g.tracking_no ? `<div class="fund-sub fund-mono">${escapeHtml(g.tracking_no)}</div>` : ''}</td>
                    <td>${g.quantity}</td>
                    <td class="fund-sub">${fundDateTime(g.shipped_at)}<br>${fundDateTime(g.received_at)}${g.signed_by ? ' · ' + escapeHtml(g.signed_by) : ''}</td>
                    <td>${fundPill(g.status_label, g.status_color)}</td>
                    <td style="text-align:right;white-space:nowrap;">
                        <button class="btn btn-xs" onclick="openGoodsModal(${g.id})">编辑</button>
                        <button class="btn btn-xs" onclick="deleteGoods(${g.id})">删除</button>
                    </td>
                </tr>`).join('') : fundEmpty(9, '暂无货物流记录');
        }
        fundPager('goods-pagination', data, 'loadGoods');
    } catch (e) {}
}

function openGoodsModal(id) {
    const g = id ? fundCache('goods', id) : null;
    const e = F.meta.enums;
    const detailText = (g?.goods_detail || []).map(d => d.name || d).join('\n');
    const body = `
        <div class="fund-form-grid">
            <div class="form-group"><label class="form-label">业务结算单 *</label><select class="form-select" id="goods-case">${fundOptions(F.meta.cases, g?.case_id, '请选择', 'id', 'case_no')}</select></div>
            <div class="form-group"><label class="form-label">类型</label><select class="form-select" id="goods-type" onchange="onGoodsTypeChange()">${fundEnumOptions(e.goods_flow_types, g?.flow_type, null)}</select></div>
            <div class="form-group"><label class="form-label">单据号</label><input class="form-input" id="goods-doc" value="${escapeHtml(g?.doc_no || '')}" placeholder="出库单 / 签收单"></div>
            <div class="form-group"><label class="form-label">数量</label><input type="number" class="form-input" id="goods-qty" value="${g?.quantity ?? 0}"></div>
            <div class="form-group"><label class="form-label">物流公司</label><input class="form-input" id="goods-carrier" value="${escapeHtml(g?.logistics_company || '')}"></div>
            <div class="form-group"><label class="form-label">物流单号</label><input class="form-input" id="goods-tracking" value="${escapeHtml(g?.tracking_no || '')}"></div>
            <div class="form-group"><label class="form-label">发货时间</label><input type="datetime-local" class="form-input" id="goods-shipped" value="${g?.shipped_at ? String(g.shipped_at).slice(0, 16) : ''}"></div>
            <div class="form-group"><label class="form-label">签收时间</label><input type="datetime-local" class="form-input" id="goods-received" value="${g?.received_at ? String(g.received_at).slice(0, 16) : ''}"></div>
            <div class="form-group"><label class="form-label">签收人</label><input class="form-input" id="goods-signed" value="${escapeHtml(g?.signed_by || '')}"></div>
            <div class="form-group"><label class="form-label">状态</label><select class="form-select" id="goods-status">${fundEnumOptions(e.goods_flow_statuses, g?.status, null)}</select></div>
            <div class="form-group fund-span-2"><label class="form-label">货物明细（每行一项）</label><textarea class="form-input" id="goods-detail" rows="3">${escapeHtml(detailText)}</textarea></div>
            <div class="form-group fund-span-2"><label class="form-label">凭证说明</label><input class="form-input" id="goods-proof" value="${escapeHtml(g?.proof || '')}"></div>
            <div class="form-group fund-span-2"><label class="form-label">备注</label><input class="form-input" id="goods-remark" value="${escapeHtml(g?.remark || '')}"></div>
        </div>
        <p class="form-hint">签收数量不能超过出库/入库数量；有签收记录后，四流中的「货物流」才会标记为完成。</p>`;
    const footer = `<button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveGoods(${id || 'null'})">保存</button>`;
    openModal(id ? '编辑货物流' : '新增货物流', body, footer, { width: 700 });
    if (!id) onGoodsTypeChange();
}

function onGoodsTypeChange() {
    const type = document.getElementById('goods-type')?.value;
    const statusSel = document.getElementById('goods-status');
    if (!statusSel) return;
    const map = { outbound: 'shipped', inbound: 'received', receipt: 'received', logistics: 'in_transit' };
    statusSel.value = map[type] || 'pending';
}

function parseGoodsDetail(text) {
    return text.split('\n').map(x => x.trim()).filter(Boolean).map(name => ({ name }));
}

async function saveGoods(id) {
    const body = {
        case_id: document.getElementById('goods-case').value || null,
        flow_type: document.getElementById('goods-type').value,
        doc_no: document.getElementById('goods-doc').value.trim(),
        quantity: parseInt(document.getElementById('goods-qty').value || 0, 10) || 0,
        logistics_company: document.getElementById('goods-carrier').value.trim(),
        tracking_no: document.getElementById('goods-tracking').value.trim(),
        shipped_at: document.getElementById('goods-shipped').value || null,
        received_at: document.getElementById('goods-received').value || null,
        signed_by: document.getElementById('goods-signed').value.trim(),
        status: document.getElementById('goods-status').value,
        goods_detail: parseGoodsDetail(document.getElementById('goods-detail').value),
        proof: document.getElementById('goods-proof').value.trim(),
        remark: document.getElementById('goods-remark').value.trim(),
    };
    if (!body.case_id) { showToast('请选择结算单', 'error'); return; }
    if (['outbound', 'inbound', 'receipt'].includes(body.flow_type) && body.quantity <= 0) {
        showToast('数量必须大于 0', 'error'); return;
    }
    try {
        await api(id ? `/api/goods-flows/${id}` : '/api/goods-flows', { method: id ? 'PUT' : 'POST', body });
        showToast('已保存', 'success');
        closeModal();
        loadGoods(id ? F.pages.goods : 1);
    } catch (e) {}
}

async function deleteGoods(id) {
    if (!confirm('删除该货物流记录？')) return;
    try {
        await api(`/api/goods-flows/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadGoods(F.pages.goods);
    } catch (e) {}
}

/* ---------------- 导出 ---------------- */

window.initAccountsPage = initAccountsPage;
window.switchFundTab = switchFundTab;
window.loadKpi = loadKpi;
window.loadOrgs = loadOrgs;
window.openOrgModal = openOrgModal;
window.saveOrg = saveOrg;
window.deleteOrg = deleteOrg;
window.loadAccounts = loadAccounts;
window.openAccountModal = openAccountModal;
window.saveAccount = saveAccount;
window.loadCases = loadCases;
window.openCaseModal = openCaseModal;
window.saveCase = saveCase;
window.onCaseContractChange = onCaseContractChange;
window.onCaseOrderChange = onCaseOrderChange;
window.showCaseDetail = showCaseDetail;
window.closeCase = closeCase;
window.archiveCase = archiveCase;
window.deleteCase = deleteCase;
window.loadFlows = loadFlows;
window.openFlowModal = openFlowModal;
window.onFlowDirChange = onFlowDirChange;
window.onFlowTypeChange = onFlowTypeChange;
window.saveFlow = saveFlow;
window.reconcileFlow = reconcileFlow;
window.voidFlow = voidFlow;
window.deleteFlow = deleteFlow;
window.loadInvoices = loadInvoices;
window.openInvoiceModal = openInvoiceModal;
window.saveInvoice = saveInvoice;
window.deleteInvoice = deleteInvoice;
window.fillInvoiceBuyer = fillInvoiceBuyer;
window.calcInvoice = calcInvoice;
window.loadAdvances = loadAdvances;
window.openAdvanceModal = openAdvanceModal;
window.saveAdvance = saveAdvance;
window.onAdvanceOrgChange = onAdvanceOrgChange;
window.onAdvanceCaseChange = onAdvanceCaseChange;
window.openAdvanceVerify = openAdvanceVerify;
window.submitAdvanceVerify = submitAdvanceVerify;
window.openAdvanceSettle = openAdvanceSettle;
window.submitAdvanceSettle = submitAdvanceSettle;
window.openAdvanceReturn = openAdvanceReturn;
window.submitAdvanceReturn = submitAdvanceReturn;
window.deleteAdvance = deleteAdvance;
window.loadGoods = loadGoods;
window.openGoodsModal = openGoodsModal;
window.onGoodsTypeChange = onGoodsTypeChange;
window.saveGoods = saveGoods;
window.deleteGoods = deleteGoods;

document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('fund-tabs')) initAccountsPage();
});

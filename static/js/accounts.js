// ========== 资金账户 / 往来流水 ==========

window._accData = null;
window._accMeta = null;
window._accPage = 1;
window._flowDirection = 'in';
window._accountKind = 'own';

function initAccountsPage() {
    loadAccounts();
    loadFlows(1);
}

/* ---------------- 账户 ---------------- */

async function loadAccounts() {
    try {
        const data = await api('/api/accounts');
        window._accData = data;
        window._accMeta = data.meta || {};
        renderAccounts();
        fillAccountSelects();
    } catch (e) {
        // api() 已提示
    }
}

function fmtMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function renderAccounts() {
    const data = window._accData || { own: [], external: [], own_total: 0 };
    const ownBox = document.getElementById('own-accounts');
    const extBox = document.getElementById('external-accounts');
    const hint = document.getElementById('own-account-hint');
    if (!ownBox || !extBox) return;

    if (hint) hint.textContent = `${data.own.length} 个账户 · 合计 ¥${fmtMoney(data.own_total)}`;

    const ownCard = (a) => `
        <div class="acct-card own" onclick="openFlowModal('in')">
            <div class="acct-card-top">
                <span class="acct-badge">${escapeHtml(a.holder_label)}</span>
                <span class="acct-bank">${escapeHtml(a.bank_name || '')}${a.account_no_tail ? ' · ' + escapeHtml(a.account_no_tail) : ''}</span>
            </div>
            <div class="acct-name">${escapeHtml(a.name)}</div>
            <div class="acct-balance">¥${fmtMoney(a.balance)}</div>
            <div class="acct-foot">
                <span>流入 ¥${fmtMoney(a.in_total)}</span>
                <span>流出 ¥${fmtMoney(a.out_total)}</span>
            </div>
        </div>`;

    if (!data.own.length) {
        ownBox.innerHTML = `<div class="acct-empty">还没有本公司账户，点右上角「＋ 新增账户」添加（银行、微信、支付宝、现金都可以）</div>`;
    } else {
        ownBox.innerHTML = data.own.map(ownCard).join('');
    }

    if (!data.external.length) {
        extBox.innerHTML = `<div class="acct-empty">还没有外部账户。客户公司、货源公司的公户或私户都在这里登记，记流水时就能选到。</div>`;
    } else {
        extBox.innerHTML = data.external.map(a => `
            <div class="acct-card external">
                <div class="acct-card-top">
                    <span class="acct-badge muted">${escapeHtml(a.holder_label)}</span>
                    ${a.customer_name ? `<span class="acct-bank">客户档案：${escapeHtml(a.customer_name)}</span>` : ''}
                </div>
                <div class="acct-name">${escapeHtml(a.company_name || a.name)}</div>
                <div class="acct-sub">${escapeHtml(a.name)}${a.account_no_tail ? ' · ' + escapeHtml(a.account_no_tail) : ''}</div>
                <div class="acct-foot">
                    <!-- 对「外部账户」而言：in = 我们付给它，out = 它付给我们 -->
                    <span>我们付 ¥${fmtMoney(a.in_total)}</span>
                    <span>我们收 ¥${fmtMoney(a.out_total)}</span>
                </div>
            </div>`).join('');
    }
}

function fillAccountSelects() {
    const data = window._accData || { own: [], external: [] };
    const fromSel = document.getElementById('flow-from');
    const toSel = document.getElementById('flow-to');
    const filterSel = document.getElementById('flow-account-filter');
    const m = window._accMeta || {};

    const ownOpts = data.own.map(a => `<option value="${a.id}">${escapeHtml(a.name)}</option>`).join('');
    const extOpts = data.external.map(a => `<option value="${a.id}">${escapeHtml(a.company_name || a.name)}${a.account_no_tail ? ' ·' + escapeHtml(a.account_no_tail) : ''}</option>`).join('');

    if (fromSel) fromSel.innerHTML = `<option value="">请选择</option>` + ownOpts;
    if (toSel) toSel.innerHTML = `<option value="">请选择</option>` + extOpts;

    if (filterSel) {
        filterSel.innerHTML = `<option value="">全部账户</option>`
            + (data.own.length ? `<optgroup label="本公司">${ownOpts}</optgroup>` : '')
            + (data.external.length ? `<optgroup label="外部公司">${extOpts}</optgroup>` : '');
    }

    const catSel = document.getElementById('flow-category');
    if (catSel && m.categories) {
        catSel.innerHTML = m.categories.map(c => `<option value="${c.key}">${c.label}</option>`).join('');
    }
    const methodSel = document.getElementById('flow-method');
    if (methodSel && m.methods) {
        methodSel.innerHTML = m.methods.map(c => `<option value="${c.key}">${c.label}</option>`).join('');
    }
}

/* ---------------- 流水 ---------------- */

async function loadFlows(page = 1) {
    window._accPage = page;
    const params = new URLSearchParams({ page, per_page: 30 });
    const from = document.getElementById('flow-date-from')?.value;
    const to = document.getElementById('flow-date-to')?.value;
    const acc = document.getElementById('flow-account-filter')?.value;
    const dir = document.getElementById('flow-direction-filter')?.value;
    if (from) params.set('date_from', from);
    if (to) params.set('date_to', to);
    if (acc) params.set('account_id', acc);
    if (dir) params.set('direction', dir);

    try {
        const data = await api(`/api/fund-flows?${params}`);
        renderFlows(data);
    } catch (e) {}
}

function renderFlows(data) {
    const tbody = document.getElementById('flow-table-body');
    const pag = document.getElementById('flow-pagination');
    const summary = document.getElementById('flow-summary');
    if (!tbody) return;

    if (summary) {
        summary.textContent = `共 ${data.total} 笔 · 收款合计 ¥${fmtMoney(data.sum_in)}`;
    }

    if (!data.flows.length) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding:40px; color:var(--text-secondary);">还没有流水，点右上角「＋ 记一笔」开始记录</td></tr>`;
        if (pag) pag.innerHTML = '';
        return;
    }

    tbody.innerHTML = data.flows.map(f => `
        <tr>
            <td style="font-family:var(--font-mono); font-size:12px; white-space:nowrap;">${f.flow_date || '-'}</td>
            <td><span class="flow-dir dir-${f.direction}">${f.direction_icon} ${f.direction_label}</span></td>
            <td class="flow-route">
                <span class="flow-from">${escapeHtml(f.from_company || '—')}</span>
                <span class="flow-arrow">→</span>
                <span class="flow-to">${escapeHtml(f.to_company || '—')}</span>
            </td>
            <td style="text-align:right; font-weight:600; font-variant-numeric:tabular-nums;
                       color:${f.direction === 'in' ? 'var(--green-ink)' : 'var(--text-primary)'};">
                ${f.direction === 'in' ? '+' : (f.direction === 'out' ? '−' : '')}¥${fmtMoney(f.amount)}
            </td>
            <td>${escapeHtml(f.category_label)}</td>
            <td>${escapeHtml(f.method_label)}</td>
            <td style="color:var(--text-secondary); max-width:220px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"
                title="${escapeHtml(f.note || '')}">${escapeHtml(f.note || '')}</td>
            <td style="text-align:right;">
                <button class="btn btn-xs" onclick="deleteFlow(${f.id})">删除</button>
            </td>
        </tr>`).join('');

    if (pag) {
        const pages = data.pages || 1;
        pag.innerHTML = pages <= 1 ? '' : Array.from({ length: pages }, (_, i) => i + 1)
            .filter(p => p === 1 || p === pages || Math.abs(p - data.page) <= 2)
            .map((p, idx, arr) => {
                const gap = idx > 0 && p - arr[idx - 1] > 1 ? '<span style="padding:0 6px;color:var(--text-tertiary);">…</span>' : '';
                return `${gap}<button class="page-btn ${p === data.page ? 'active' : ''}" onclick="loadFlows(${p})">${p}</button>`;
            }).join('');
    }
}

/* ---------------- 账户弹窗 ---------------- */

function setAccountKind(kind) {
    window._accountKind = kind;
    document.querySelectorAll('#account-kind-seg .seg').forEach(b =>
        b.classList.toggle('active', b.dataset.kind === kind));
    const companyWrap = document.getElementById('acct-company-wrap');
    const openingWrap = document.getElementById('acct-opening-wrap');
    if (companyWrap) companyWrap.style.display = kind === 'external' ? '' : 'none';
    if (openingWrap) openingWrap.style.display = kind === 'own' ? '' : 'none';
}

function openAccountModal() {
    document.getElementById('account-modal-title').textContent = '新增账户';
    ['acct-name', 'acct-company', 'acct-bank', 'acct-no', 'acct-notes'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
    });
    const opening = document.getElementById('acct-opening');
    if (opening) opening.value = 0;
    const holder = document.getElementById('acct-holder');
    if (holder) holder.value = 'company';
    setAccountKind('own');
    document.getElementById('account-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('acct-name')?.focus(), 80);
}

function closeAccountModal() {
    document.getElementById('account-modal').classList.add('hidden');
}

async function saveAccount() {
    const name = document.getElementById('acct-name').value.trim();
    if (!name) { showToast('请输入账户名称', 'error'); return; }

    const body = {
        name,
        kind: window._accountKind,
        holder: document.getElementById('acct-holder').value,
        company_name: document.getElementById('acct-company').value.trim(),
        bank_name: document.getElementById('acct-bank').value.trim(),
        account_no: document.getElementById('acct-no').value.trim(),
        opening_balance: parseFloat(document.getElementById('acct-opening').value || 0) || 0,
        notes: document.getElementById('acct-notes').value.trim(),
    };
    try {
        await api('/api/accounts', { method: 'POST', body });
        showToast('账户已创建', 'success');
        closeAccountModal();
        loadAccounts();
    } catch (e) {}
}

/* ---------------- 流水弹窗 ---------------- */

function setFlowDirection(dir) {
    window._flowDirection = dir;
    document.querySelectorAll('#flow-direction-seg .seg').forEach(b =>
        b.classList.toggle('active', b.dataset.dir === dir));

    const fromLabel = document.getElementById('flow-from-label');
    const toLabel = document.getElementById('flow-to-label');
    const fromSel = document.getElementById('flow-from');
    const toSel = document.getElementById('flow-to');
    const hint = document.getElementById('flow-direction-hint');
    const data = window._accData || { own: [], external: [] };

    const ownOpts = data.own.map(a => `<option value="${a.id}">${escapeHtml(a.name)}</option>`).join('');
    const extOpts = data.external.map(a => `<option value="${a.id}">${escapeHtml(a.company_name || a.name)}</option>`).join('');

    if (dir === 'in') {
        fromLabel.textContent = '来自（外部账户）';
        toLabel.textContent = '收进（本公司账户）';
        fromSel.innerHTML = `<option value="">请选择</option>` + extOpts;
        toSel.innerHTML = `<option value="">请选择</option>` + ownOpts;
        hint.textContent = '客户/货源方把钱打到我们账户';
    } else if (dir === 'out') {
        fromLabel.textContent = '付出（本公司账户）';
        toLabel.textContent = '付给（外部账户）';
        fromSel.innerHTML = `<option value="">请选择</option>` + ownOpts;
        toSel.innerHTML = `<option value="">请选择</option>` + extOpts;
        hint.textContent = '我们从本公司账户付款给对方';
    } else {
        fromLabel.textContent = '转出账户';
        toLabel.textContent = '转入账户';
        fromSel.innerHTML = `<option value="">请选择</option>` + ownOpts;
        toSel.innerHTML = `<option value="">请选择</option>` + ownOpts;
        hint.textContent = '本公司账户之间挪钱（如公户 → 私户）';
    }
}

function openFlowModal(dir = 'in') {
    const today = new Date().toISOString().slice(0, 10);
    const dateEl = document.getElementById('flow-date');
    if (dateEl) dateEl.value = today;
    ['flow-amount', 'flow-ref', 'flow-note'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
    });
    setFlowDirection(dir);
    document.getElementById('flow-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('flow-amount')?.focus(), 80);
}

function closeFlowModal() {
    document.getElementById('flow-modal').classList.add('hidden');
}

async function saveFlow() {
    const body = {
        direction: window._flowDirection,
        flow_date: document.getElementById('flow-date').value,
        amount: parseFloat(document.getElementById('flow-amount').value || 0),
        from_account_id: parseInt(document.getElementById('flow-from').value) || null,
        to_account_id: parseInt(document.getElementById('flow-to').value) || null,
        category: document.getElementById('flow-category').value,
        method: document.getElementById('flow-method').value,
        reference_no: document.getElementById('flow-ref').value.trim(),
        note: document.getElementById('flow-note').value.trim(),
    };
    if (!body.amount || body.amount <= 0) { showToast('请输入金额', 'error'); return; }

    try {
        await api('/api/fund-flows', { method: 'POST', body });
        showToast('已记录', 'success');
        closeFlowModal();
        loadAccounts();
        loadFlows(1);
    } catch (e) {}
}

async function deleteFlow(id) {
    if (!confirm('删除这笔流水？')) return;
    try {
        await api(`/api/fund-flows/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadAccounts();
        loadFlows(window._accPage);
    } catch (e) {}
}

function exportFlowsCsv() {
    window.open('/api/export/fund-flows.csv', '_blank');
}

/* ---------------- 工具 ---------------- */

function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    const div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
}

window.initAccountsPage = initAccountsPage;
window.loadAccounts = loadAccounts;
window.loadFlows = loadFlows;
window.openAccountModal = openAccountModal;
window.closeAccountModal = closeAccountModal;
window.saveAccount = saveAccount;
window.setAccountKind = setAccountKind;
window.openFlowModal = openFlowModal;
window.closeFlowModal = closeFlowModal;
window.saveFlow = saveFlow;
window.setFlowDirection = setFlowDirection;
window.deleteFlow = deleteFlow;
window.exportFlowsCsv = exportFlowsCsv;

document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('own-accounts')) initAccountsPage();
});

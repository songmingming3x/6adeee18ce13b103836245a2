// ========== 财务与成本 ==========

let _finOverview = null;
let _finCategories = [];
let _finProducts = [];
let _finMonth = '';

function initFinancePage() {
    const now = new Date();
    const pad = n => String(n).padStart(2, '0');
    _finMonth = `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
    const input = document.getElementById('finance-month');
    if (input && !input.value) input.value = _finMonth;

    Promise.all([loadFinanceMeta(), loadFinProducts()]).then(() => {
        loadFinance();
    });
    loadAccountsTotal();
}

async function loadFinanceMeta() {
    try {
        const res = await api('/api/expenses?month=' + currentMonth());
        _finCategories = res.categories || [];
        const sel = document.getElementById('exp-category');
        if (sel) {
            sel.innerHTML = _finCategories.map(c => `<option value="${c.key}">${c.icon} ${c.label}</option>`).join('');
        }
    } catch (e) {}
}

async function loadFinProducts() {
    try {
        const res = await api('/api/products?per_page=500');
        _finProducts = Array.isArray(res) ? res : (res.products || []);
        const sel = document.getElementById('exp-product');
        if (sel) {
            sel.innerHTML = '<option value="">不关联产品</option>' +
                _finProducts.map(p => `<option value="${p.id}">${escapeHtml(p.name)}（库存 ${p.stock}）</option>`).join('');
        }
    } catch (e) {
        _finProducts = [];
    }
}

function currentMonth() {
    return document.getElementById('finance-month')?.value || _finMonth;
}

function fmtMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function compactMoney(n) {
    const num = Number(n || 0);
    if (Math.abs(num) >= 10000) return (num / 10000).toFixed(1) + ' 万';
    return Number(num).toLocaleString('zh-CN', { maximumFractionDigits: 0 });
}

function setText(id, v) {
    const el = document.getElementById(id);
    if (el) el.textContent = v;
}

async function loadFinance() {
    const month = currentMonth();
    let d;
    try {
        d = await api(`/api/finance/overview?month=${month}`);
    } catch (e) {
        return;
    }
    _finOverview = d;

    setText('fin-revenue', `¥${compactMoney(d.revenue)}`);
    setText('fin-revenue-sub', `本年累计 ¥${compactMoney(d.revenue_year)}`);
    setText('fin-cost', `¥${compactMoney(d.cost)}`);
    setText('fin-cost-sub', `工资 ¥${compactMoney(d.payroll)} · 支出 ¥${compactMoney(d.expense_total)}`);
    setText('fin-profit', `¥${compactMoney(d.profit)}`);
    document.getElementById('fin-profit').style.color = d.profit >= 0 ? 'var(--text-primary)' : 'var(--red-ink)';
    setText('fin-margin', `利润率 ${d.margin}% · 上月利润 ¥${compactMoney(d.prev.profit)}`);
    setText('fin-cash', `¥${compactMoney(d.cash_in)}`);
    setText('fin-cash-sub', `现金净额 ¥${compactMoney(d.cash_net)}`);

    renderCostBreakdown(d);
    renderArAp(d);
    renderPlan(d);
    loadBudgets();
    loadTrend();
    loadExpenses();
}

function renderCostBreakdown(d) {
    const box = document.getElementById('cost-breakdown');
    if (!box) return;
    const total = d.cost || 0;
    setText('fin-breakdown-total', `合计 ¥${fmtMoney(total)}`);

    if (!d.cost_breakdown || !d.cost_breakdown.length) {
        box.innerHTML = '<div class="dash-empty">本月还没有成本记录</div>';
        return;
    }
    box.innerHTML = d.cost_breakdown.map(c => {
        const pct = total > 0 ? Math.round(c.amount / total * 100) : 0;
        return `
            <div class="cost-row">
                <div class="cost-row-head">
                    <span style="color: ${c.color};">${c.icon} ${c.label}</span>
                    <span class="cost-amount">¥${fmtMoney(c.amount)} <span style="color: var(--text-muted);">${pct}%</span></span>
                </div>
                <div class="cost-bar"><div style="width: ${pct}%; background: ${c.color};"></div></div>
            </div>
        `;
    }).join('');
}

function renderArAp(d) {
    const ap = d.payable || {};
    const ar = d.receivable || {};
    setText('fin-receivable', `¥${fmtMoney(ar.total)}`);
    setText('fin-receivable-count', `${ar.count || 0} 单未收清`);
    setText('fin-payable', `¥${fmtMoney(ap.total)}`);
    setText('fin-payable-count', `${ap.count || 0} 笔未付款`);

    const box = document.getElementById('payable-list');
    if (!box) return;
    const items = ap.items || [];
    if (!items.length) {
        box.innerHTML = '<div class="payable-empty">没有未付的供应商款项 👍</div>';
        return;
    }
    box.innerHTML = items.map(x => `
        <div class="payable-item">
            <div class="payable-main">
                <div class="payable-title">${escapeHtml(x.supplier || x.category_info.label)} · ¥${fmtMoney(x.amount)}</div>
                <div class="payable-sub">${String(x.expense_date || '').substring(0, 10)} ${escapeHtml(x.note || '')}</div>
            </div>
            <button class="btn btn-xs" onclick="payExpense(${x.id})">标记已付</button>
        </div>
    `).join('');
}

async function payExpense(id) {
    try {
        await api(`/api/expenses/${id}/pay`, { method: 'POST' });
        showToast('已标记为已付款', 'success');
        loadFinance();
    } catch (e) {}
}

// ---------- 预算 ----------

let _budgetData = null;
let _budgetPeriod = 'month';

function budgetKey() {
    const month = currentMonth();
    const [y, m] = month.split('-').map(Number);
    if (_budgetPeriod === 'quarter') return `${y}-Q${Math.floor((m - 1) / 3) + 1}`;
    if (_budgetPeriod === 'year') return `${y}`;
    return month;
}

function onBudgetPeriodChange() {
    _budgetPeriod = document.getElementById('budget-period').value;
    loadBudgets();
}

async function loadBudgets() {
    const box = document.getElementById('budget-list');
    if (!box) return;
    const key = budgetKey();
    const label = document.getElementById('budget-period-label');
    if (label) label.textContent = `（${key}）`;
    try {
        _budgetData = await api(`/api/budgets?period=${_budgetPeriod}&key=${key}`);
    } catch (e) {
        return;
    }
    const items = _budgetData.items || [];
    box.innerHTML = items.map(i => `
        <div class="budget-row ${i.over ? 'is-over' : ''}">
            <div class="budget-label" style="color: ${i.color};">${i.icon} ${i.label}</div>
            <input type="number" class="budget-input" data-category="${i.key}" min="0" step="500"
                   value="${i.budget || ''}" placeholder="预算">
            <div class="budget-actual">
                实际 ¥${compactMoney(i.actual)}
                ${i.over ? `<span style="color: var(--red-ink);">超支 ¥${compactMoney(i.actual - i.budget)}</span>`
                         : (i.budget > 0 ? `<span style="color: var(--text-muted);">${i.percent}%</span>` : '')}
            </div>
        </div>
    `).join('');
}

async function saveBudgets() {
    const inputs = document.querySelectorAll('.budget-input');
    const items = [...inputs].map(el => ({
        category: el.dataset.category,
        amount: parseFloat(el.value || 0) || 0,
    }));
    try {
        await api('/api/budgets', {
            method: 'PUT',
            body: { period: _budgetPeriod, key: budgetKey(), items },
        });
        showToast(`预算已保存（${budgetKey()}）`, 'success');
        loadBudgets();
    } catch (e) {}
}

function renderPlan(d) {
    const p = d.purchase || {};
    setText('plan-actual', `¥${fmtMoney(p.actual)}`);
    setText('plan-month-label', `计划：${p.next_month || '-'}`);
    const next = p.next_plan;
    setText('plan-next', next ? `¥${fmtMoney(next.planned_purchase)}` : '未设置');
    const input = document.getElementById('plan-input');
    if (input) input.placeholder = `下月（${p.next_month}）预计进货金额`;
    if (input && next && !input.value) input.value = next.planned_purchase || '';
}

async function savePlan() {
    const d = _finOverview;
    if (!d) return;
    const amount = parseFloat(document.getElementById('plan-input').value || 0) || 0;
    try {
        await api(`/api/plans/${d.purchase.next_month}`, {
            method: 'PUT',
            body: { planned_purchase: amount },
        });
        showToast('进货计划已保存', 'success');
        loadFinance();
    } catch (e) {}
}

async function loadTrend() {
    const box = document.getElementById('fin-trend');
    if (!box) return;
    let d;
    try {
        d = await api(`/api/finance/trend?months=6&month=${currentMonth()}`);
    } catch (e) {
        return;
    }
    const points = d.points || [];
    if (!points.length) {
        box.innerHTML = '<div class="dash-empty">暂无数据</div>';
        return;
    }
    const max = Math.max(...points.map(p => Math.max(p.revenue, p.cost)), 1);
    box.innerHTML = points.map(p => `
        <div class="fin-trend-row">
            <div class="fin-trend-month">${p.month.slice(5)} 月</div>
            <div class="fin-trend-bars">
                <div class="fin-bar income" style="width: ${Math.max(1, p.revenue / max * 100)}%;" title="营收 ¥${fmtMoney(p.revenue)}"></div>
                <div class="fin-bar cost" style="width: ${Math.max(1, p.cost / max * 100)}%;" title="成本 ¥${fmtMoney(p.cost)}"></div>
            </div>
            <div class="fin-trend-nums">
                <span style="color: var(--text-primary);">¥${compactMoney(p.revenue)}</span>
                <span style="color: var(--red-ink);">¥${compactMoney(p.cost)}</span>
                <span style="color: ${p.profit >= 0 ? '#0063CC' : '#D70015'};">${p.profit >= 0 ? '+' : ''}${compactMoney(p.profit)}</span>
            </div>
        </div>
    `).join('');
}

// ---------- 支出明细 ----------

async function loadExpenses() {
    const month = currentMonth();
    const tbody = document.getElementById('expense-body');
    if (!tbody) return;
    let d;
    try {
        d = await api(`/api/expenses?month=${month}`);
    } catch (e) {
        return;
    }
    const items = d.expenses || [];
    setText('expense-count', `${items.length} 笔 · 合计 ¥${fmtMoney(d.total)}`);

    if (!items.length) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color: var(--text-muted);">本月还没有支出记录</td></tr>';
        return;
    }
    tbody.innerHTML = items.map(x => `
        <tr>
            <td>${String(x.expense_date || '').substring(0, 10)}</td>
            <td style="color: ${x.category_info.color};">${x.category_info.icon} ${x.category_info.label}</td>
            <td style="color: var(--red-ink);">¥${fmtMoney(x.amount)}</td>
            <td>${escapeHtml(x.supplier || '-')}</td>
            <td>${x.product_name ? escapeHtml(x.product_name) + (x.quantity ? ` ×${x.quantity}` : '') : '-'}</td>
            <td style="white-space: normal;">${escapeHtml(x.note || '')}</td>
            <td><button class="btn btn-xs btn-danger" onclick="deleteExpense(${x.id})">删除</button></td>
        </tr>
    `).join('');
}

function openExpenseModal() {
    document.getElementById('exp-amount').value = '';
    document.getElementById('exp-supplier').value = '';
    document.getElementById('exp-note').value = '';
    document.getElementById('exp-qty').value = '';
    document.getElementById('exp-product').value = '';
    const d = new Date();
    const pad = n => String(n).padStart(2, '0');
    document.getElementById('exp-date').value = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    onExpenseCategoryChange();
    document.getElementById('expense-modal').classList.remove('hidden');
}

function closeExpenseModal() {
    document.getElementById('expense-modal').classList.add('hidden');
}

function onExpenseCategoryChange() {
    const cat = document.getElementById('exp-category').value;
    const group = document.getElementById('exp-product-group');
    if (group) group.style.display = cat === 'purchase' ? 'block' : 'none';
}

async function submitExpense() {
    const amount = parseFloat(document.getElementById('exp-amount').value || 0) || 0;
    if (amount <= 0) { showToast('请输入支出金额', 'error'); return; }

    const body = {
        category: document.getElementById('exp-category').value,
        amount,
        expense_date: document.getElementById('exp-date').value || null,
        supplier: document.getElementById('exp-supplier').value.trim(),
        note: document.getElementById('exp-note').value.trim(),
        paid: document.getElementById('exp-paid') ? document.getElementById('exp-paid').checked : true,
    };
    if (body.category === 'purchase') {
        const pid = document.getElementById('exp-product').value;
        const qty = parseInt(document.getElementById('exp-qty').value || 0);
        if (pid && qty > 0) {
            body.product_id = parseInt(pid);
            body.quantity = qty;
        }
    }

    const btn = document.getElementById('exp-submit-btn');
    btn.disabled = true;
    try {
        await api('/api/expenses', { method: 'POST', body });
        showToast('已记一笔支出', 'success');
        closeExpenseModal();
        loadFinance();
    } catch (e) {
    } finally {
        btn.disabled = false;
    }
}

async function deleteExpense(id) {
    if (!confirm('删除这笔支出记录？')) return;
    try {
        await api(`/api/expenses/${id}`, { method: 'DELETE' });
        loadFinance();
    } catch (e) {}
}

function exportExpenses() {
    window.location.href = `/api/finance/export?month=${currentMonth()}`;
    showToast('支出明细开始下载', 'success');
}

window.initFinancePage = initFinancePage;
window.payExpense = payExpense;
window.onBudgetPeriodChange = onBudgetPeriodChange;
window.saveBudgets = saveBudgets;
window.loadFinance = loadFinance;
window.openExpenseModal = openExpenseModal;
window.closeExpenseModal = closeExpenseModal;
window.onExpenseCategoryChange = onExpenseCategoryChange;
window.submitExpense = submitExpense;
window.deleteExpense = deleteExpense;
window.savePlan = savePlan;
window.exportExpenses = exportExpenses;

document.addEventListener('DOMContentLoaded', initFinancePage);

/* 财务页顶部的资金账户合计 */
async function loadAccountsTotal() {
    const el = document.getElementById('fin-accounts-total');
    if (!el) return;
    try {
        const data = await api('/api/accounts');
        const total = Number(data.own_total || 0);
        el.textContent = `合计 ¥${total.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    } catch (e) {}
}

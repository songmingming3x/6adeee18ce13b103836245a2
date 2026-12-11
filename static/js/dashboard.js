// ========== 工作台（仪表盘） ==========

let _dashData = null;

function initDashboardPage() {
    renderGreeting();
    loadDashboard();
}

function refreshDashboard() {
    showToast('正在刷新数据...', 'info');
    loadDashboard();
}

function renderGreeting() {
    const el = document.getElementById('dash-greeting');
    if (!el) return;
    const now = new Date();
    const hour = now.getHours();
    let greet = '你好';
    if (hour < 6) greet = '夜深了';
    else if (hour < 11) greet = '早上好';
    else if (hour < 14) greet = '中午好';
    else if (hour < 18) greet = '下午好';
    else greet = '晚上好';
    const week = ['日', '一', '二', '三', '四', '五', '六'][now.getDay()];
    el.textContent = `${greet}，今天是 ${now.getFullYear()} 年 ${now.getMonth() + 1} 月 ${now.getDate()} 日 星期${week}`;
}

async function loadDashboard() {
    let d;
    try {
        d = await api('/api/dashboard/summary');
    } catch (e) {
        return;
    }
    _dashData = d;

    const [fin, trend] = await Promise.all([
        api('/api/finance/overview').catch(() => null),
        api('/api/finance/trend?months=6').catch(() => null),
    ]);

    renderKpis(d, fin);
    renderStrip(d);
    renderTrendV2(trend);

    loadFinance();
    loadTodos();
    renderStages(d.customers.by_stage || []);
    renderFollowups(d.followups || [], d.followup_total || 0);
    renderExpiring(d.contracts.expiring || []);
    renderActivity(d.activity || []);
}

// ---------- 经营核心 KPI ----------

function renderKpis(d, fin) {
    const set = (id, text) => {
        const el = document.getElementById(id);
        if (el) el.textContent = text;
    };
    if (fin) {
        set('dash-revenue', `¥${compactMoney(fin.revenue)}`);
        set('dash-revenue-total', `本年累计 ¥${compactMoney(fin.revenue_year)}${fin.refunds ? ` · 退款 ¥${compactMoney(fin.refunds)}` : ''}`);
        set('dash-cost', `¥${compactMoney(fin.cost)}`);
        set('dash-cost-sub', `工资 ¥${compactMoney(fin.payroll)} · 支出 ¥${compactMoney(fin.expense_total)}`);
        set('dash-profit', `¥${compactMoney(fin.profit)}`);
        set('dash-profit-sub', `利润率 ${fin.margin}% · 上月 ¥${compactMoney(fin.prev ? fin.prev.profit : 0)}`);
        document.getElementById('dash-profit').style.color = fin.profit >= 0 ? 'var(--text-primary)' : 'var(--red-ink)';
        set('dash-cash', `¥${compactMoney(fin.cash_in)}`);
        set('dash-cash-sub', `现金净额 ¥${compactMoney(fin.cash_net)}`);
        set('dash-receivable', `¥${compactMoney(fin.receivable.total)}`);
        set('dash-receivable-sub', `${fin.receivable.count} 单未收清`);
        set('dash-payable', `¥${compactMoney(fin.payable.total)}`);
        set('dash-payable-sub', `${fin.payable.count} 笔未付`);

        document.getElementById('dash-overdue').textContent = `¥${compactMoney(fin.receivable.overdue || 0)}`;
        document.getElementById('dash-overdue').style.color = (fin.receivable.overdue || 0) > 0 ? 'var(--red-ink)' : 'var(--text-muted)';

        const overCount = fin.budget ? fin.budget.over_count : 0;
        document.getElementById('dash-budget-over').textContent = `${overCount} 项`;
        document.getElementById('dash-budget-over').style.color = overCount > 0 ? 'var(--orange-ink)' : 'var(--text-muted)';

        document.getElementById('dash-approvals').textContent = (fin.pending_approvals || 0);
    }

    // 今日待办数由 loadTodos 更新，这里先占位
    const todoEl = document.getElementById('dash-todo-risk');
    if (todoEl) todoEl.textContent = '0';
}

function renderStrip(d) {
    const el = document.getElementById('dash-strip');
    if (!el) return;
    el.innerHTML = [
        ['客户', d.customers.total, '/customers'],
        ['待处理订单', d.orders.pending, '/orders'],
        ['合同', d.contracts.total, '/contracts'],
        ['在途运单', d.shipments.in_transit, '/shipments'],
        ['会员', d.members.total, '/customers?member=1'],
        ['会员储值', `¥${compactMoney(d.members.balance_total)}`, '/customers?member=1'],
    ].map(([label, value, link]) => `
        <div class="strip-item" onclick="spaNavigate('${link}')">
            <span>${label}</span><strong>${value}</strong>
        </div>
    `).join('');
}

function renderTrendV2(trend) {
    const box = document.getElementById('dash-trend');
    if (!box) return;
    const points = (trend && trend.points) || [];
    const sumEl = document.getElementById('dash-trend-sum');
    if (sumEl) {
        const total = points.reduce((s, p) => s + p.revenue, 0);
        sumEl.textContent = `合计营收 ¥${fmtMoney(total)}`;
    }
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
                <span style="color: var(--text-primary);">¥${compactMoney(p.cost)}</span>
                <span style="color: ${p.profit >= 0 ? 'var(--text-primary)' : 'var(--red)'};">${p.profit >= 0 ? '+' : ''}${compactMoney(p.profit)}</span>
            </div>
        </div>
    `).join('');
}

function compactMoney(n) {
    const num = Number(n || 0);
    if (Math.abs(num) >= 10000) return (num / 10000).toFixed(1) + ' 万';
    return Number(num).toLocaleString('zh-CN', { maximumFractionDigits: 0 });
}

// ---------- 回款看板 ----------

async function loadFinance() {
    let d;
    try {
        d = await api('/api/finance/summary');
    } catch (e) {
        return;
    }
    const box = document.getElementById('dash-finance');
    if (box) {
        box.innerHTML = `
            <div class="finance-metric">
                <span>本月回款</span>
                <strong style="color: var(--text-primary);">¥${fmtMoney(d.month_received)}</strong>
            </div>
            <div class="finance-metric">
                <span>应收总额</span>
                <strong style="color: var(--text-primary);">¥${fmtMoney(d.receivable_total)}</strong>
            </div>
            <div class="finance-metric">
                <span>逾期应收</span>
                <strong style="color: ${d.overdue_total > 0 ? 'var(--red)' : 'var(--text-muted)'};">¥${fmtMoney(d.overdue_total)}</strong>
                <span class="finance-sub">${d.overdue_count} 单逾期</span>
            </div>
        `;
    }

    const list = document.getElementById('dash-debtors');
    if (!list) return;
    const debtors = d.debtors || [];
    if (!debtors.length) {
        list.innerHTML = '<div class="dash-empty">🎉 没有未收款项</div>';
        return;
    }
    list.innerHTML = `
        <div class="dash-section-label">欠款 TOP</div>
        ${debtors.slice(0, 4).map(x => `
            <div class="dash-list-item" onclick="spaNavigate('/customers/${x.customer_id}')">
                <div class="dash-item-main">
                    <span class="dash-item-title">${escapeHtml(x.customer_name)}</span>
                    <span class="dash-item-tag ${x.overdue > 0 ? 'danger' : 'warning'}">¥${fmtMoney(x.amount)}</span>
                </div>
                <div class="dash-item-sub">${escapeHtml(x.company || '')} · ${x.orders} 单${x.overdue > 0 ? ' · 逾期 ¥' + fmtMoney(x.overdue) : ''}</div>
            </div>
        `).join('')}
    `;
}

// ---------- 今日待办 ----------

async function loadTodos() {
    let d;
    try {
        d = await api('/api/followups?scope=today&limit=8');
    } catch (e) {
        return;
    }
    const list = document.getElementById('dash-todos');
    const countEl = document.getElementById('dash-todo-count');
    const summary = d.summary || {};
    if (countEl) {
        countEl.textContent = summary.overdue > 0
            ? `${summary.pending} 待办 · ${summary.overdue} 逾期`
            : `${summary.pending} 待办`;
        countEl.style.color = summary.overdue > 0 ? 'var(--red-ink)' : '';
    }
    const riskTodo = document.getElementById('dash-todo-risk');
    if (riskTodo) {
        riskTodo.textContent = summary.pending || 0;
        riskTodo.style.color = (summary.overdue || 0) > 0 ? 'var(--red-ink)' : '';
    }
    if (!list) return;

    const items = d.followups || [];
    if (!items.length) {
        list.innerHTML = '<div class="dash-empty">今天没有待办，去客户页安排下次跟进吧</div>';
        return;
    }
    list.innerHTML = items.map(f => `
        <div class="todo-item ${f.overdue ? 'todo-overdue' : ''}">
            <input type="checkbox" class="todo-check" onclick="completeTodo(event, ${f.id})" title="标记完成">
            <div class="todo-main" onclick="spaNavigate('/customers/${f.customer_id}')" style="cursor: pointer;">
                <div class="todo-title">${escapeHtml(f.title)}</div>
                <div class="todo-sub">
                    ${escapeHtml(f.customer_name || '')} · ${f.due_at ? String(f.due_at).replace('T', ' ').substring(5, 16) : '无期限'}
                    ${f.overdue ? ' · 已逾期' : ''}
                </div>
            </div>
        </div>
    `).join('');
}

async function completeTodo(event, id) {
    event.stopPropagation();
    try {
        await api(`/api/followups/${id}`, { method: 'PUT', body: { status: 'done' } });
        showToast('已完成 ✅', 'success');
        loadTodos();
    } catch (e) {}
}

function fmtMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// ---------- 营收趋势 ----------

function renderTrend(trend) {
    const el = document.getElementById('dash-trend');
    if (!el) return;
    const sumEl = document.getElementById('dash-trend-sum');
    const total = trend.reduce((s, t) => s + t.amount, 0);
    if (sumEl) sumEl.textContent = `合计 ¥${fmtMoney(total)}`;

    if (!trend.length) {
        el.innerHTML = '<div class="dash-empty">暂无营收数据</div>';
        return;
    }
    const max = Math.max(...trend.map(t => t.amount), 1);
    el.innerHTML = trend.map(t => {
        const h = Math.max(2, Math.round(t.amount / max * 100));
        const isMax = t.amount === max && t.amount > 0;
        return `
            <div class="trend-col" title="${t.label}：¥${fmtMoney(t.amount)}">
                <div class="trend-value">${t.amount ? '¥' + (t.amount >= 10000 ? (t.amount / 10000).toFixed(1) + 'w' : Math.round(t.amount)) : ''}</div>
                <div class="trend-bar-wrap">
                    <div class="trend-bar ${isMax ? 'is-max' : ''}" style="height: ${h}%;"></div>
                </div>
                <div class="trend-label">${t.label}</div>
            </div>
        `;
    }).join('');
}

// ---------- 阶段分布 ----------

function renderStages(stages) {
    const el = document.getElementById('dash-stages');
    if (!el) return;
    const total = stages.reduce((s, x) => s + x.count, 0);
    if (!total) {
        el.innerHTML = '<div class="dash-empty">还没有客户数据</div>';
        return;
    }
    el.innerHTML = stages.map(s => {
        const pct = Math.round(s.count / total * 100);
        return `
            <div class="stage-row" onclick="spaNavigate('/funnel')" style="cursor: pointer;">
                <div class="stage-row-head">
                    <span style="color: ${s.color};">${s.icon} ${s.label}</span>
                    <span class="stage-count">${s.count} 人 · ${pct}%</span>
                </div>
                <div class="stage-bar"><div style="width: ${pct}%; background: ${s.color}; box-shadow: 0 0 8px ${s.color};"></div></div>
            </div>
        `;
    }).join('');
}

// ---------- 待跟进 ----------

function renderFollowups(list, total) {
    const el = document.getElementById('dash-followups');
    const sub = document.getElementById('dash-followup-sub');
    if (sub) sub.textContent = total > list.length ? `超过 14 天未联系 · 共 ${total} 位` : '超过 14 天未联系';
    if (!el) return;
    if (!list.length) {
        el.innerHTML = '<div class="dash-empty">👍 所有客户都在跟进节奏内</div>';
        return;
    }
    el.innerHTML = list.map(f => {
        const days = f.days_since === null || f.days_since === undefined
            ? '从未联系'
            : `${f.days_since} 天未联系`;
        return `
            <div class="dash-list-item" onclick="spaNavigate('/customers/${f.id}')">
                <div class="dash-item-main">
                    <span class="dash-item-title">${escapeHtml(f.name)}</span>
                    <span class="dash-item-tag" style="color: ${f.stage_color}; border-color: ${f.stage_color}55;">${escapeHtml(f.stage)}</span>
                </div>
                <div class="dash-item-sub">
                    ${f.company ? escapeHtml(f.company) + ' · ' : ''}${days}
                    ${f.estimated_value ? ' · 预计 ¥' + fmtMoney(f.estimated_value) : ''}
                </div>
            </div>
        `;
    }).join('');
}

// ---------- 合同到期 ----------

function renderExpiring(list) {
    const el = document.getElementById('dash-expiring');
    if (!el) return;
    if (!list.length) {
        el.innerHTML = '<div class="dash-empty">近 30 天没有到期合同</div>';
        return;
    }
    el.innerHTML = list.map(c => {
        const urgent = c.days_left <= 7;
        return `
            <div class="dash-list-item" onclick="spaNavigate('/contracts/${c.id}')">
                <div class="dash-item-main">
                    <span class="dash-item-title">${escapeHtml(c.title)}</span>
                    <span class="dash-item-tag ${urgent ? 'danger' : 'warning'}">${c.days_left} 天</span>
                </div>
                <div class="dash-item-sub">${escapeHtml(c.contract_no)} · ${escapeHtml(c.customer_name || '')} · ¥${fmtMoney(c.total_amount)}</div>
            </div>
        `;
    }).join('');
}

// ---------- 最近动态 ----------

function renderActivity(list) {
    const el = document.getElementById('dash-activity');
    if (!el) return;
    if (!list.length) {
        el.innerHTML = '<div class="dash-empty">暂无动态</div>';
        return;
    }
    el.innerHTML = list.map(a => `
        <div class="dash-list-item" onclick="spaNavigate('${a.link}')">
            <div class="dash-item-main">
                <span class="dash-item-title"><span style="color: ${a.color};">${a.icon}</span> ${escapeHtml(a.title)}</span>
            </div>
            <div class="dash-item-sub">${escapeHtml(a.subtitle || '')} · ${relativeTime(a.time)}</div>
        </div>
    `).join('');
}

function relativeTime(iso) {
    if (!iso) return '';
    const t = new Date(iso).getTime();
    if (isNaN(t)) return '';
    const diff = Date.now() - t;
    const min = Math.floor(diff / 60000);
    if (min < 1) return '刚刚';
    if (min < 60) return `${min} 分钟前`;
    const hour = Math.floor(min / 60);
    if (hour < 24) return `${hour} 小时前`;
    const day = Math.floor(hour / 24);
    if (day < 30) return `${day} 天前`;
    return String(iso).substring(0, 10);
}

window.initDashboardPage = initDashboardPage;
window.refreshDashboard = refreshDashboard;
document.addEventListener('DOMContentLoaded', initDashboardPage);

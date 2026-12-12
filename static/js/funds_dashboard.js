// 资金看板：时间维度 + 合作组织 + 资金类型穿透
// 依赖 app.js：api / showToast / escapeHtml

const FD = {
    period: 'month',
    bound: false,
    timer: null,
};

const FD_COLORS = ['#0A84FF', '#D85A30', '#BA7517', '#3B6D11', '#6D28D9', '#A21CAF', '#5F5E5A', '#0071A8'];
const FD_STATUS_LABELS = {
    draft: '草稿', confirmed: '已确认', reconciled: '已勾对', void: '已红冲',
};

function fdMoney(value) {
    const number = Number(value || 0);
    return '¥' + number.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fdCompact(value) {
    const number = Number(value || 0);
    const abs = Math.abs(number);
    if (abs >= 100000000) return '¥' + (number / 100000000).toFixed(1) + '亿';
    if (abs >= 10000) return '¥' + (number / 10000).toFixed(1) + '万';
    return '¥' + Math.round(number);
}

function fdEsc(value) {
    return typeof escapeHtml === 'function' ? escapeHtml(value == null ? '' : value) : String(value == null ? '' : value);
}

function fdSetPeriod(period) {
    FD.period = period;
    document.querySelectorAll('#fd-period-tabs .fd-tab').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.period === period);
    });
    fdSyncPeriodFields();
    fdLoad();
}

function fdSyncPeriodFields() {
    const period = FD.period;
    const showYear = ['month', 'quarter', 'year'].includes(period);
    const showQuarter = period === 'quarter';
    const showMonth = period === 'month';
    const showDates = period === 'custom';
    const set = (id, visible) => {
        const el = document.getElementById(id);
        if (el) el.style.display = visible ? '' : 'none';
    };
    set('fd-year', showYear);
    set('fd-quarter', showQuarter);
    set('fd-month', showMonth);
    set('fd-start', showDates);
    set('fd-end', showDates);
    const sep = document.querySelector('.fd-date-sep');
    if (sep) sep.style.display = showDates ? '' : 'none';
}

function fdBuildParams() {
    const params = new URLSearchParams();
    params.set('period', FD.period);
    if (['month', 'quarter', 'year'].includes(FD.period)) {
        const year = document.getElementById('fd-year').value;
        if (year) params.set('year', year);
    }
    if (FD.period === 'month') {
        const month = document.getElementById('fd-month').value;
        if (month) params.set('month', month);
    }
    if (FD.period === 'quarter') {
        const quarter = document.getElementById('fd-quarter').value;
        if (quarter) params.set('quarter', quarter);
    }
    if (FD.period === 'custom') {
        const start = document.getElementById('fd-start').value;
        const end = document.getElementById('fd-end').value;
        if (start) params.set('start_date', start);
        if (end) params.set('end_date', end);
    }
    const customer = document.getElementById('fd-customer').value;
    if (customer) params.set('customer_id', customer);
    const fundType = document.getElementById('fd-fund-type').value;
    if (fundType) params.set('fund_type', fundType);
    const direction = document.getElementById('fd-direction').value;
    if (direction) params.set('direction', direction);
    const search = document.getElementById('fd-search').value.trim();
    if (search) params.set('search', search);
    return params.toString();
}

async function fdLoad() {
    const kpis = document.getElementById('fd-kpis');
    if (!kpis) return;
    kpis.innerHTML = '<div class="fd-kpi">正在加载资金数据…</div>';
    try {
        const data = await api('/api/funds/dashboard?' + fdBuildParams());
        fdPopulateFilters(data.meta || {});
        fdRender(data);
    } catch (err) {
        kpis.innerHTML = '<div class="fd-kpi">加载失败，请刷新重试</div>';
    }
}

function fdFillSelect(id, items, placeholder, keepCurrent = true) {
    const select = document.getElementById(id);
    if (!select) return;
    const current = keepCurrent ? select.value : '';
    let html = `<option value="">${fdEsc(placeholder)}</option>`;
    (items || []).forEach(item => {
        html += `<option value="${fdEsc(item.id != null ? item.id : item.key)}">${fdEsc(item.name || item.label)}</option>`;
    });
    select.innerHTML = html;
    if (current && [...select.options].some(o => o.value === current)) {
        select.value = current;
    }
}

function fdPopulateFilters(meta) {
    fdFillSelect('fd-customer', meta.customer_options || [], '全部合作组织');
    fdFillSelect('fd-fund-type', meta.fund_types || [], '全部资金类型');
    fdFillSelect('fd-direction', meta.fund_directions || [], '全部资金方向');
}

function fdChangeHtml(value) {
    if (value == null || Number.isNaN(Number(value))) return '';
    const number = Number(value);
    const cls = number >= 0 ? 'up' : 'down';
    const sign = number >= 0 ? '+' : '';
    return `<span class="fd-kpi-change ${cls}">${sign}${number.toFixed(1)}% 环比</span>`;
}

function fdRenderKpis(data) {
    const s = data.summary || {};
    const c = data.comparison || {};
    const cards = [
        { label: '区间收款', value: fdMoney(s.total_in), foot: `共 ${s.in_count || 0} 笔`, change: c.total_in_change },
        { label: '区间付款', value: fdMoney(s.total_out), foot: `共 ${s.out_count || 0} 笔`, change: c.total_out_change },
        { label: '净流入', value: fdMoney(s.net), foot: '收款减付款', change: c.net_change },
        { label: '资金流水', value: String(s.count || 0), foot: `未勾对 ${s.unmatched_count || 0} 笔`, change: c.count_change },
        { label: '本公司账户余额', value: fdMoney(s.own_balance), foot: `共 ${s.own_account_count || 0} 个账户`, change: null },
        { label: '其他方向资金', value: fdMoney(s.transfer_amount), foot: '调拨/垫付等单列', change: null },
    ];
    document.getElementById('fd-kpis').innerHTML = cards.map(card => `
        <div class="fd-kpi">
            <span class="fd-kpi-label">${fdEsc(card.label)}</span>
            <strong class="fd-kpi-value">${fdEsc(card.value)}</strong>
            <span class="fd-kpi-foot">${fdEsc(card.foot)} ${fdChangeHtml(card.change)}</span>
        </div>
    `).join('');
    document.getElementById('fd-period-label').textContent = (data.period || {}).label || '';
    document.getElementById('fd-scope-note').textContent = (data.meta || {}).scope_note || '';
}

function fdRenderTrend(data) {
    const target = document.getElementById('fd-trend');
    const rows = data.trend || [];
    if (!rows.length) {
        target.innerHTML = '<div class="fd-empty">当前条件下没有资金流水</div>';
        return;
    }
    const width = 900;
    const height = 260;
    const left = 58;
    const right = 16;
    const top = 16;
    const bottom = 36;
    const plotW = width - left - right;
    const plotH = height - top - bottom;
    const max = Math.max(1, ...rows.flatMap(r => [Number(r.total_in) || 0, Number(r.total_out) || 0]));
    const x = i => rows.length === 1 ? left + plotW / 2 : left + (i / (rows.length - 1)) * plotW;
    const y = v => top + plotH - (Number(v) || 0) / max * plotH;

    const inPoints = rows.map((r, i) => `${x(i).toFixed(1)},${y(r.total_in).toFixed(1)}`).join(' ');
    const outPoints = rows.map((r, i) => `${x(i).toFixed(1)},${y(r.total_out).toFixed(1)}`).join(' ');
    const area = `${left},${top + plotH} ${inPoints} ${x(rows.length - 1).toFixed(1)},${top + plotH}`;

    let grid = '';
    for (let i = 0; i <= 4; i++) {
        const gy = top + (plotH / 4) * i;
        const value = max - (max / 4) * i;
        grid += `<line x1="${left}" y1="${gy}" x2="${width - right}" y2="${gy}" class="fd-grid-line"></line>`;
        grid += `<text x="${left - 8}" y="${gy + 4}" text-anchor="end" class="fd-axis-label">${fdEsc(fdCompact(value))}</text>`;
    }
    const labelStep = Math.max(1, Math.ceil(rows.length / 7));
    let xLabels = '';
    rows.forEach((r, i) => {
        if (i % labelStep === 0 || i === rows.length - 1) {
            xLabels += `<text x="${x(i).toFixed(1)}" y="${height - 10}" text-anchor="middle" class="fd-axis-label">${fdEsc(r.label)}</text>`;
        }
    });

    target.innerHTML = `
        <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="资金往来趋势图">
            ${grid}
            <polygon points="${area}" class="fd-area-in"></polygon>
            <polyline points="${inPoints}" class="fd-line-in"></polyline>
            <polyline points="${outPoints}" class="fd-line-out"></polyline>
            ${xLabels}
        </svg>
    `;
}

function fdRenderComposition(data) {
    const target = document.getElementById('fd-composition');
    const rows = (data.distribution || {}).fund_types || [];
    const total = rows.reduce((sum, row) => sum + (Number(row.total_in) || 0) + (Number(row.total_out) || 0), 0);
    if (!total) {
        target.innerHTML = '<div class="fd-empty">当前条件下没有资金类型数据</div>';
        return;
    }
    let cursor = 0;
    const stops = rows.map((row, idx) => {
        const value = (Number(row.total_in) || 0) + (Number(row.total_out) || 0);
        const start = cursor / total * 100;
        cursor += value;
        const end = cursor / total * 100;
        const color = FD_COLORS[idx % FD_COLORS.length];
        return `${color} ${start.toFixed(2)}% ${end.toFixed(2)}%`;
    }).join(', ');
    const legend = rows.map((row, idx) => `
        <div class="fd-legend-item">
            <i class="fd-dot" style="background:${FD_COLORS[idx % FD_COLORS.length]}"></i>
            <span>${fdEsc(row.name)}</span>
            <strong>${fdMoney((Number(row.total_in) || 0) + (Number(row.total_out) || 0))}</strong>
        </div>
    `).join('');
    target.innerHTML = `
        <div class="fd-donut-wrap">
            <div class="fd-donut" style="background:conic-gradient(${stops})">
                <div class="fd-donut-inner"><strong>${fdCompact(total)}</strong><span>资金总额</span></div>
            </div>
            <div class="fd-donut-legend">${legend}</div>
        </div>
    `;
}

function fdRenderBars(targetId, rows, heading) {
    const target = document.getElementById(targetId);
    if (!target) return;
    if (!rows || !rows.length) {
        target.innerHTML += `<div class="fd-empty">${fdEsc(heading)}：暂无数据</div>`;
        return;
    }
    const max = Math.max(1, ...rows.map(r => Math.abs(Number(r.net) || 0)));
    const bars = rows.slice(0, 8).map(row => {
        const net = Number(row.net) || 0;
        const width = Math.abs(net) / max * 100;
        return `
            <div class="fd-bar-row">
                <span class="fd-bar-name" title="${fdEsc(row.name)}">${fdEsc(row.name)}</span>
                <div class="fd-bar-track"><div class="fd-bar-fill ${net < 0 ? 'negative' : ''}" style="width:${width.toFixed(1)}%"></div></div>
                <span class="fd-bar-value">${fdMoney(net)}</span>
                <span class="fd-bar-sub">收 ${fdCompact(row.total_in)} / 付 ${fdCompact(row.total_out)}</span>
            </div>
        `;
    }).join('');
    target.innerHTML += `<div class="fd-bar-heading">${fdEsc(heading)}</div>${bars}`;
}

function fdRenderBreakdown(data) {
    const dist = data.distribution || {};
    const customers = document.getElementById('fd-customers');
    const categories = document.getElementById('fd-categories');
    customers.innerHTML = '';
    categories.innerHTML = '';
    fdRenderBars('fd-customers', dist.customers, '按合作组织（净流入）');
    fdRenderBars('fd-categories', dist.categories, '按资金类别（净流入）');
    fdRenderBars('fd-categories', dist.methods, '按收付方式（净流入）');
}

function fdRenderRecent(data) {
    const body = document.getElementById('fd-recent-body');
    const rows = data.recent_flows || [];
    document.getElementById('fd-recent-count').textContent = `共展示最近 ${rows.length} 笔`;
    if (!rows.length) {
        body.innerHTML = '<tr><td colspan="9" class="fd-empty">当前条件下没有资金流水</td></tr>';
        return;
    }
    const typeLabels = {};
    (data.meta || {}).fund_types?.forEach(item => { typeLabels[item.key] = item.label; });
    body.innerHTML = rows.map(flow => {
        const direction = flow.direction || '';
        const dirLabel = direction === 'in' ? '收款' : direction === 'out' ? '付款' : direction === 'internal' ? '调拨' : '垫付';
        const amountClass = direction === 'in' ? 'fd-amount-in' : direction === 'out' ? 'fd-amount-out' : '';
        return `
            <tr>
                <td>${fdEsc(flow.flow_date || '')}</td>
                <td>${fdEsc(flow.flow_no || '')}</td>
                <td><span class="fd-pill ${fdEsc(direction)}">${fdEsc(dirLabel)}</span></td>
                <td class="${amountClass}">${fdMoney(flow.amount)}</td>
                <td>${fdEsc(flow.customer_name || '未关联')}</td>
                <td>${fdEsc(flow.case_no || '-')}</td>
                <td>${fdEsc(typeLabels[flow.fund_type] || flow.fund_type || '-')}</td>
                <td>${fdEsc(FD_STATUS_LABELS[flow.status] || flow.status || '-')}</td>
                <td class="fd-note" title="${fdEsc(flow.note || '')}">${fdEsc(flow.note || '-')}</td>
            </tr>
        `;
    }).join('');
}

function fdRender(data) {
    fdRenderKpis(data);
    fdRenderTrend(data);
    fdRenderComposition(data);
    fdRenderBreakdown(data);
    fdRenderRecent(data);
}

function fdBindEvents() {
    if (FD.bound) return;
    FD.bound = true;
    ['fd-year', 'fd-quarter', 'fd-month', 'fd-start', 'fd-end', 'fd-customer', 'fd-fund-type', 'fd-direction'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', fdLoad);
    });
    const search = document.getElementById('fd-search');
    if (search) {
        search.addEventListener('input', () => {
            clearTimeout(FD.timer);
            FD.timer = setTimeout(fdLoad, 300);
        });
    }
}

function initFundsDashboardPage() {
    if (!document.getElementById('fd-kpis')) return;
    const currentYear = new Date().getFullYear();
    const currentMonth = new Date().getMonth() + 1;
    const year = document.getElementById('fd-year');
    if (year && !year.options.length) {
        let html = '';
        for (let y = currentYear + 1; y >= currentYear - 4; y--) {
            html += `<option value="${y}" ${y === currentYear ? 'selected' : ''}>${y} 年</option>`;
        }
        year.innerHTML = html;
    }
    const month = document.getElementById('fd-month');
    if (month && !month.options.length) {
        let html = '';
        for (let m = 1; m <= 12; m++) {
            html += `<option value="${m}" ${m === currentMonth ? 'selected' : ''}>${m} 月</option>`;
        }
        month.innerHTML = html;
    }
    const quarter = document.getElementById('fd-quarter');
    if (quarter) quarter.value = String(Math.floor((currentMonth - 1) / 3) + 1);
    fdBindEvents();
    fdSyncPeriodFields();
    fdLoad();
}

window.initFundsDashboardPage = initFundsDashboardPage;
window.fdSetPeriod = fdSetPeriod;
window.loadFundDashboard = fdLoad;

document.addEventListener('DOMContentLoaded', initFundsDashboardPage);

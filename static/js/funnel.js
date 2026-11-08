(function() {
// ========== 商机漏斗页逻辑 ==========

let funnelData = null;
let allSalesStages = [];
let funnelViewMode = 'count';  // 'count' 按客户数量 | 'value' 按预计金额

// ========== 工具函数 ==========
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function getInitials(name) {
    if (!name) return '?';
    return name.charAt(0);
}

function getAvatarColor(name) {
    if (!name) return '#5B6470';
    const colors = [
        '#D70015', '#f97316', '#B45309', '#84cc16',
        '#1B7F3B', '#14b8a6', '#06b6d4', '#0063CC',
        '#6366f1', '#6D28D9', '#a855f7', '#ec4899',
    ];
    let hash = 0;
    for (let i = 0; i < name.length; i++) {
        hash = name.charCodeAt(i) + ((hash << 5) - hash);
    }
    return colors[Math.abs(hash) % colors.length];
}

// 金额格式化
function formatMoney(val) {
    if (!val) return '¥0';
    if (val >= 10000) {
        return '¥' + (val / 10000).toFixed(1) + '万';
    }
    return '¥' + val.toLocaleString();
}

// 销售阶段样式映射
const stageStyleMap = {
    lead:      { bg: 'rgba(148, 163, 184, 0.15)', color: '#5B6470', border: 'rgba(148, 163, 184, 0.3)' },
    interest:  { bg: 'rgba(59, 130, 246, 0.15)',  color: '#0063CC', border: 'rgba(59, 130, 246, 0.3)' },
    proposal:  { bg: 'rgba(139, 92, 246, 0.15)',  color: '#6D28D9', border: 'rgba(139, 92, 246, 0.3)' },
    quotation: { bg: 'rgba(245, 158, 11, 0.15)',  color: '#B45309', border: 'rgba(245, 158, 11, 0.3)' },
    won:       { bg: 'rgba(16, 185, 129, 0.15)',  color: '#1B7F3B', border: 'rgba(16, 185, 129, 0.3)' },
    lost:      { bg: 'rgba(239, 68, 68, 0.15)',   color: '#D70015', border: 'rgba(239, 68, 68, 0.3)' },
};

function initFunnelPage() {
    loadFunnelData();
}

document.addEventListener('DOMContentLoaded', () => {
    initFunnelPage();
});

async function loadFunnelData() {
    try {
        const [stages, funnel] = await Promise.all([
            api('/api/sales-stages'),
            api('/api/sales-funnel'),
        ]);
        allSalesStages = stages;
        funnelData = funnel;
        renderStats();
        renderFunnelChart();
        renderFunnelDetails();
    } catch (e) {
        console.error('加载漏斗数据失败', e);
    }
}

// 切换视图模式（数量/金额）
function toggleFunnelView(mode) {
    funnelViewMode = mode;
    renderStats();
    renderFunnelChart();
}

// 渲染顶部统计卡片
function renderStats() {
    const container = document.getElementById('funnel-stats');
    if (!container || !funnelData) return;

    const { funnel, lost, total_active, total_value, won_value, lost_value } = funnelData;
    const wonStage = funnel.find(s => s.key === 'won');
    const wonCount = wonStage ? wonStage.count : 0;
    const winRate = total_active > 0 ? Math.round(wonCount / total_active * 100) : 0;
    const leadStage = funnel.find(s => s.key === 'lead');
    const leadCount = leadStage ? leadStage.count : 0;
    const totalConversion = leadCount > 0 ? Math.round(wonCount / leadCount * 100) : 0;

    const isValueMode = funnelViewMode === 'value';
    const mainValue = isValueMode ? formatMoney(total_value) : total_active;
    const wonMainValue = isValueMode ? formatMoney(won_value) : wonCount;
    const lostMainValue = isValueMode ? formatMoney(lost_value) : lost;

    const stats = [
        { label: '商机总值', value: mainValue, sub: `${total_active} 个客户`, icon: '💰', color: '#0071A8' },
        { label: '已成交', value: wonMainValue, sub: `${wonCount} 个客户`, icon: '🎉', color: '#1B7F3B' },
        { label: '成交率', value: winRate + '%', sub: `按客户数`, icon: '📈', color: '#7B3FA0' },
        { label: '全链路转化', value: totalConversion + '%', sub: '线索→成交', icon: '🔄', color: '#8A6D00' },
        { label: '流失', value: lostMainValue, sub: `${lost} 个客户`, icon: '💔', color: '#C8102E' },
    ];

    container.innerHTML = stats.map(s => `
        <div class="card" style="padding: 16px; text-align: center; flex: 1;">
            <div style="font-size: 24px; margin-bottom: 6px;">${s.icon}</div>
            <div style="font-family: var(--font-display); font-size: 26px; font-weight: 900;
                        color: var(--text-primary); line-height: 1; font-variant-numeric: tabular-nums;
                        margin-bottom: 4px;">
                ${s.value}
            </div>
            <div style="font-size: 11px; color: var(--text-secondary); margin-bottom: 4px;">
                ${s.sub}
            </div>
            <div style="font-size: 10px; color: var(--text-muted); letter-spacing: 1px;
                        text-transform: uppercase; font-family: var(--font-display);">
                ${s.label}
            </div>
        </div>
    `).join('');
}

// 渲染漏斗图
function renderFunnelChart() {
    const container = document.getElementById('funnel-chart');
    if (!container || !funnelData) return;

    const { funnel, total_active, total_value } = funnelData;
    const total = funnelViewMode === 'value' ? total_value : total_active;

    if (total === 0) {
        container.innerHTML = `
            <div style="text-align: center; padding: 60px; color: var(--text-secondary);">
                <div style="font-size: 48px; margin-bottom: 16px;">📭</div>
                <div>暂无商机数据</div>
            </div>
        `;
        return;
    }

    // 计算最大值（用于漏斗宽度比例）
    const maxVal = Math.max(...funnel.map(s => funnelViewMode === 'value' ? s.value : s.count), 1);

    let html = '';

    // 视图切换按钮
    html += `
        <div style="display: flex; justify-content: flex-end; margin-bottom: 16px; gap: 0;">
            <button class="btn btn-sm ${funnelViewMode === 'count' ? 'btn-primary' : ''}"
                    onclick="toggleFunnelView('count')"
                    style="border-radius: 6px 0 0 6px;">
                按客户数
            </button>
            <button class="btn btn-sm ${funnelViewMode === 'value' ? 'btn-primary' : ''}"
                    onclick="toggleFunnelView('value')"
                    style="border-radius: 0 6px 6px 0; border-left: none;">
                按金额
            </button>
        </div>
    `;

    html += '<div style="display: flex; flex-direction: column; align-items: center; gap: 2px;">';

    funnel.forEach((stage, idx) => {
        const style = stageStyleMap[stage.key] || stageStyleMap.lead;
        const count = funnelViewMode === 'value' ? stage.value : stage.count;
        const displayVal = funnelViewMode === 'value' ? formatMoney(stage.value) : `${stage.count} 人`;
        const widthPercent = Math.max((count / maxVal) * 100, 30);
        const conversion = funnelViewMode === 'value' ? stage.value_conversion_from_prev : stage.conversion_from_prev;
        const ratio = funnelViewMode === 'value' ? stage.value_ratio_of_total : stage.ratio_of_total;

        html += `
            <div class="funnel-stage" style="width: ${widthPercent}%; position: relative; cursor: pointer;
                         transition: all 0.3s ease;"
                 onclick="goToStage('${stage.key}')"
                 onmouseover="this.style.transform='scale(1.02)'; this.style.filter='brightness(1.1)';"
                 onmouseout="this.style.transform=''; this.style.filter='';">
                <div style="background: rgba(255, 255, 255, 0.92);
                            border: 1px solid rgba(0, 0, 0, 0.08);
                            border-left: 4px solid ${style.color};
                            border-radius: 10px;
                            padding: 16px 24px;
                            display: flex;
                            align-items: center;
                            justify-content: space-between;
                            box-shadow: var(--shadow-xs);
                            transition: all 0.3s ease;">
                    <div style="display: flex; align-items: center; gap: 12px;">
                        <span style="font-size: 22px;">${stage.icon}</span>
                        <div>
                            <div style="font-size: 15px; font-weight: 600; color: var(--text-primary);">
                                ${stage.label}
                            </div>
                            <div style="font-size: 11px; color: var(--text-secondary);">
                                占总量 ${ratio}%
                            </div>
                        </div>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-family: var(--font-display); font-size: 24px; font-weight: 900;
                                    color: var(--text-primary); font-variant-numeric: tabular-nums;">
                            ${displayVal}
                        </div>
                        ${idx > 0 ? `
                            <div style="font-size: 11px; color: var(--text-secondary);">
                                转化率 <span style="color: ${conversion >= 50 ? '#1B7F3B' : conversion >= 30 ? '#B45309' : '#D70015'}; font-weight: 600;">
                                    ${conversion}%
                                </span>
                            </div>
                        ` : '<div style="font-size: 11px; color: var(--text-muted);">入口阶段</div>'}
                    </div>
                </div>
                ${idx < funnel.length - 1 ? `
                    <div style="text-align: center; margin: 2px 0;
                                color: var(--text-tertiary); font-size: 10px;">
                        ▼
                    </div>
                ` : ''}
            </div>
        `;
    });

    html += '</div>';

    // 底部流失提示
    if (funnelData.lost > 0) {
        const lostVal = funnelViewMode === 'value' ? formatMoney(funnelData.lost_value) : `${funnelData.lost} 人`;
        html += `
            <div style="margin-top: 16px; padding: 10px 16px;
                        background: rgba(239, 68, 68, 0.08);
                        border-left: 3px solid #D70015;
                        border-radius: 4px;
                        display: flex; justify-content: space-between; align-items: center;">
                <span style="font-size: 13px; color: var(--text-secondary);">
                    💔 流失客户
                </span>
                <span style="font-size: 13px; font-weight: 600; color: #D70015;">
                    ${lostVal}
                </span>
            </div>
        `;
    }

    container.innerHTML = html;
}

// 渲染阶段明细
function renderFunnelDetails() {
    const container = document.getElementById('funnel-details');
    if (!container || !funnelData) return;

    const { funnel, total_active } = funnelData;
    if (total_active === 0) {
        container.innerHTML = '<div style="text-align:center;padding:20px;color:var(--text-secondary);">暂无数据</div>';
        return;
    }

    let html = '<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px;">';

    funnel.forEach(stage => {
        const style = stageStyleMap[stage.key] || stageStyleMap.lead;
        const valText = funnelViewMode === 'value' ? formatMoney(stage.value) : '';
        html += `
            <div style="background: var(--surface-muted); border: 1px solid var(--border);
                        border-radius: var(--radius); overflow: hidden;
                        border-top: 3px solid ${style.color};">
                <div style="padding: 14px 16px; background: var(--surface);
                            border-bottom: 1px solid var(--border);
                            display: flex; justify-content: space-between; align-items: center;">
                    <div style="display: flex; align-items: center; gap: 8px; cursor: pointer;"
                         onclick="goToStage('${stage.key}')">
                        <span style="font-size: 16px;">${stage.icon}</span>
                        <span style="font-weight: 600; color: var(--text-primary); font-size: 14px;">
                            ${stage.label}
                        </span>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-family: var(--font-display); font-size: 18px; font-weight: 900;
                                    color: ${style.color}; line-height: 1;">
                            ${stage.count}
                        </div>
                        ${valText ? `<div style="font-size: 10px; color: var(--text-muted);">${valText}</div>` : ''}
                    </div>
                </div>
                <div id="stage-customers-${stage.key}" style="padding: 8px 12px; font-size: 12px; min-height: 40px;">
                    <span style="color: var(--text-muted); font-size: 11px;">加载中...</span>
                </div>
            </div>
        `;
    });

    html += '</div>';
    container.innerHTML = html;

    // 逐个加载每个阶段的客户
    funnel.forEach(stage => {
        loadStageCustomers(stage.key);
    });
}

// 加载某个阶段的客户
async function loadStageCustomers(stageKey) {
    try {
        const data = await api(`/api/customers?per_page=5&sales_stage=${stageKey}&sort_by=updated_at&sort_order=desc`);
        const customers = data.customers || data;
        const container = document.getElementById(`stage-customers-${stageKey}`);
        if (!container) return;

        if (customers.length === 0) {
            container.innerHTML = '<div style="text-align:center; padding: 12px 0; color: var(--text-muted); font-size: 11px;">暂无客户</div>';
            return;
        }

        container.innerHTML = customers.map(c => `
            <div style="display: flex; align-items: center; gap: 10px; padding: 8px 0;
                        border-bottom: 1px solid var(--border); cursor: pointer;"
                 onclick="spaNavigate('/customers/${c.id}')">
                <div class="avatar" style="background: ${getAvatarColor(c.name)};
                            width: 32px; height: 32px; font-size: 12px; flex-shrink: 0;
                            border-radius: 50%; display: flex; align-items: center; justify-content: center;
                            color: white; font-weight: 600;">
                    ${getInitials(c.name)}
                </div>
                <div style="flex: 1; min-width: 0;">
                    <div style="font-size: 13px; font-weight: 500; color: var(--text-primary);
                                white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                        ${escapeHtml(c.name)}
                    </div>
                    <div style="font-size: 11px; color: var(--text-secondary);
                                white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                        ${escapeHtml(c.company || '—')}
                    </div>
                </div>
                ${c.estimated_value ? `
                    <div style="font-size: 11px; color: var(--text-primary); font-weight: 500; flex-shrink: 0;">
                        ¥${(c.estimated_value / 10000).toFixed(1)}万
                    </div>
                ` : ''}
            </div>
        `).join('');

        // 去掉最后一个的border
        const items = container.querySelectorAll('[style*="border-bottom"]');
        if (items.length > 0) {
            items[items.length - 1].style.borderBottom = 'none';
        }

        const total = data.total || customers.length;
        if (total > 5) {
            container.innerHTML += `
                <div style="text-align: center; padding-top: 8px; border-top: 1px solid var(--border);">
                    <a href="/customers?stage=${stageKey}"
                       style="font-size: 11px; color: var(--text-primary); text-decoration: none;
                              font-weight: 500;">
                        查看全部 ${total} 个 →
                    </a>
                </div>
            `;
        }
    } catch (e) {
        console.error('加载阶段客户失败', stageKey, e);
        const container = document.getElementById(`stage-customers-${stageKey}`);
        if (container) {
            container.innerHTML = '<div style="text-align:center; padding: 12px 0; color: #D70015; font-size: 11px;">加载失败</div>';
        }
    }
}

// 跳转到指定阶段的客户列表
function goToStage(stageKey) {
    if (window.SpaRouter) { window.SpaRouter.navigateTo(`/customers?stage=${stageKey}`); } else { window.location.href = `/customers?stage=${stageKey}`; }
}

// SPA 路由切换时重新初始化 / 内联 onclick 调用
window.initFunnelPage = initFunnelPage;
window.toggleFunnelView = toggleFunnelView;
window.goToStage = goToStage;
})();

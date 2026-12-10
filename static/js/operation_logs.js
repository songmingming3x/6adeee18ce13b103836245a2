(function() {
// ========== 操作记录页面 ==========

let logState = { page: 1, pages: 0, total: 0, per_page: 50, items: [] };
let _logKeywordTimer = null;

function initOperationLogsPage() {
    loadOperationLogs(1);
}

function onLogKeywordInput() {
    clearTimeout(_logKeywordTimer);
    _logKeywordTimer = setTimeout(() => loadOperationLogs(1), 400);
}

function resetLogFilters() {
    ['log-keyword', 'log-operator', 'log-start', 'log-end'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const moduleEl = document.getElementById('log-module');
    if (moduleEl) moduleEl.value = '';
    const actionEl = document.getElementById('log-action');
    if (actionEl) actionEl.value = '';
    loadOperationLogs(1);
}

async function loadOperationLogs(page) {
    const params = new URLSearchParams();
    params.set('page', page || 1);
    params.set('per_page', logState.per_page);

    const read = (id) => {
        const el = document.getElementById(id);
        return el ? (el.value || '').trim() : '';
    };
    const module = read('log-module');
    const action = read('log-action');
    const operator = read('log-operator');
    const keyword = read('log-keyword');
    const start = read('log-start');
    const end = read('log-end');
    if (module) params.set('module', module);
    if (action) params.set('action', action);
    if (operator) params.set('operator', operator);
    if (keyword) params.set('keyword', keyword);
    if (start) params.set('start', start);
    if (end) params.set('end', end);

    try {
        const data = await api('/api/operation-logs?' + params.toString());
        renderOperationLogs(data);
    } catch (e) {
        console.error('加载操作记录失败', e);
    }
}

function renderOperationLogs(data) {
    const tbody = document.getElementById('log-tbody');
    if (!tbody) return;

    populateLogOptions(data);
    logState.items = data.items || [];
    logState.page = data.page || 1;
    logState.pages = data.pages || 0;
    logState.total = data.total || 0;

    if (!logState.items.length) {
        tbody.innerHTML = `
            <tr>
                <td colspan="8" style="text-align: center; padding: 44px; color: var(--text-muted);">
                    暂无操作记录
                </td>
            </tr>
        `;
    } else {
        tbody.innerHTML = logState.items.map(log => {
            const ok = (log.status_code || 0) < 400;
            const statusColor = ok ? '#1B7F3B' : '#D70015';
            const detailBtn = log.detail
                ? `<button class="btn btn-sm" onclick="openLogDetail(${log.id})">详情</button>`
                : '';
            return `
                <tr>
                    <td style="white-space: nowrap; font-family: var(--font-mono); font-size: 12px; color: var(--text-secondary);">${formatLogTime(log.created_at)}</td>
                    <td>${escapeHtml(log.operator || '系统')}</td>
                    <td style="font-weight: 500;">${escapeHtml(log.summary || '')}</td>
                    <td><span class="tag tag-sm">${escapeHtml(log.module_label || log.module || '')}</span></td>
                    <td style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);">${escapeHtml(log.method || '')} ${escapeHtml(log.path || '')}</td>
                    <td style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);">${escapeHtml(log.ip || '')}</td>
                    <td><span style="font-family: var(--font-mono); font-size: 12px; color: ${statusColor};">${log.status_code || ''}</span></td>
                    <td>${detailBtn}</td>
                </tr>
            `;
        }).join('');
    }

    renderLogPager();
}

function populateLogOptions(data) {
    const moduleEl = document.getElementById('log-module');
    if (moduleEl && moduleEl.options.length <= 1) {
        (data.module_options || []).forEach(opt => {
            const el = document.createElement('option');
            el.value = opt.key;
            el.textContent = opt.label;
            moduleEl.appendChild(el);
        });
    }
    const actionEl = document.getElementById('log-action');
    if (actionEl && actionEl.options.length <= 1) {
        (data.action_options || []).forEach(opt => {
            const el = document.createElement('option');
            el.value = opt.key;
            el.textContent = opt.label;
            actionEl.appendChild(el);
        });
    }
}

function renderLogPager() {
    const pager = document.getElementById('log-pager');
    if (!pager) return;
    const infoStyle = 'color: var(--text-muted); font-size: 12px; font-family: var(--font-mono);';
    if (!logState.total) {
        pager.innerHTML = '';
        return;
    }
    const start = (logState.page - 1) * logState.per_page + 1;
    const end = Math.min(logState.page * logState.per_page, logState.total);
    pager.innerHTML = `
        <button class="page-btn" ${logState.page <= 1 ? 'disabled' : ''}
                onclick="loadOperationLogs(${logState.page - 1})">上一页</button>
        <span style="${infoStyle}">第 ${start}-${end} 条 / 共 ${logState.total} 条 · ${logState.page}/${logState.pages || 1} 页</span>
        <button class="page-btn" ${logState.page >= logState.pages ? 'disabled' : ''}
                onclick="loadOperationLogs(${logState.page + 1})">下一页</button>
    `;
}

function openLogDetail(id) {
    const log = (logState.items || []).find(item => item.id === id);
    if (!log) return;

    let detailHtml = '<div style="color: var(--text-muted);">无请求内容（文件上传或空请求体）</div>';
    if (log.detail) {
        let pretty = log.detail;
        try {
            pretty = JSON.stringify(JSON.parse(log.detail), null, 2);
        } catch (e) {}
        detailHtml = `
            <pre style="margin: 0; padding: 14px; background: rgba(0, 113, 168, 0.043); border: 1px solid rgba(0, 113, 168, 0.11);
                        border-radius: 8px; max-height: 320px; overflow: auto; font-family: var(--font-mono);
                        font-size: 12px; line-height: 1.6; white-space: pre-wrap; word-break: break-all;">${escapeHtml(pretty)}</pre>
        `;
    }

    const content = `
        <div style="display: grid; grid-template-columns: 80px 1fr; gap: 10px 14px; font-size: 13px; margin-bottom: 16px;">
            <div style="color: var(--text-muted);">操作内容</div><div style="font-weight: 600;">${escapeHtml(log.summary || '')}</div>
            <div style="color: var(--text-muted);">操作人</div><div>${escapeHtml(log.operator || '系统')}</div>
            <div style="color: var(--text-muted);">时间</div><div>${formatLogTime(log.created_at)}</div>
            <div style="color: var(--text-muted);">请求</div><div style="font-family: var(--font-mono); font-size: 12px; word-break: break-all;">${escapeHtml(log.method || '')} ${escapeHtml(log.path || '')}</div>
            <div style="color: var(--text-muted);">IP</div><div>${escapeHtml(log.ip || '-')}</div>
            <div style="color: var(--text-muted);">结果</div><div>${log.status_code || '-'}</div>
        </div>
        <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 6px;">请求内容</div>
        ${detailHtml}
    `;

    const body = document.getElementById('log-detail-content');
    if (body) body.innerHTML = content;
    const modal = document.getElementById('log-detail-modal');
    if (modal) modal.classList.remove('hidden');
}

function closeLogDetail() {
    const modal = document.getElementById('log-detail-modal');
    if (modal) modal.classList.add('hidden');
}

function formatLogTime(value) {
    if (!value) return '';
    return String(value).replace('T', ' ').slice(0, 19);
}

document.addEventListener('DOMContentLoaded', initOperationLogsPage);

window.initOperationLogsPage = initOperationLogsPage;
window.loadOperationLogs = loadOperationLogs;
window.onLogKeywordInput = onLogKeywordInput;
window.resetLogFilters = resetLogFilters;
window.openLogDetail = openLogDetail;
window.closeLogDetail = closeLogDetail;
})();

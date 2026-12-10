// ========== 数据管理：备份 / 导出 / 导入 ==========

let _dataOverview = null;
const _importState = { customers: null, products: null };

const IMPORT_REQUIRED = {
    customers: { any: ['姓名', '客户姓名', '客户', 'name'], label: '姓名' },
    products: { any: ['名称', '产品名称', '品名', 'name'], label: '名称/品名' },
};

function initDataPage() {
    loadDataOverview();
    renderLastBackup();
}

// ---------- 概览 ----------

async function loadDataOverview() {
    try {
        _dataOverview = await api('/api/data/overview');
    } catch (e) {
        return;
    }
    const c = _dataOverview.counts;
    const set = (id, v) => {
        const el = document.getElementById(id);
        if (el) el.textContent = v;
    };
    set('data-db-size', _dataOverview.db_size_text);
    set('data-db-updated', `上次写入 ${_dataOverview.db_updated_at || '-'}`);
    set('data-customers', c.customers);
    set('data-members', `会员 ${c.members}`);
    set('data-products', c.products);
    set('data-orders', `订单 ${c.orders}`);
    set('data-contracts', c.contracts);
    set('data-shipments', `运单 ${c.shipments}`);
    set('count-customers', `${c.customers} 条`);
    set('count-orders', `${c.orders} 条`);
    set('count-products', `${c.products} 条`);
    set('count-members', `${c.members} 条`);
}

// ---------- 备份 ----------

function downloadBackup() {
    window.location.href = '/api/backup/db';
    try {
        localStorage.setItem('crm:lastBackup', new Date().toISOString());
    } catch (e) {}
    setTimeout(renderLastBackup, 600);
    showToast('备份文件开始下载，请查收浏览器下载目录', 'success');
}

function renderLastBackup() {
    const el = document.getElementById('last-backup');
    if (!el) return;
    let iso = null;
    try {
        iso = localStorage.getItem('crm:lastBackup');
    } catch (e) {}
    if (!iso) {
        el.textContent = '本机还没备份过';
        return;
    }
    const d = new Date(iso);
    const pad = n => String(n).padStart(2, '0');
    el.textContent = `本机最近备份：${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    el.style.color = 'var(--text-primary)';
}

// ---------- 导出 ----------

function exportCsv(kind) {
    window.location.href = `/api/export/${kind}.csv`;
    showToast('CSV 开始下载', 'success');
}

// ---------- 导入 ----------

function onPickFile(kind, input) {
    const file = input.files && input.files[0];
    if (!file) return;
    if (file.size > 30 * 1024 * 1024) {
        showToast('文件超过 30MB，请拆分后再导入', 'error');
        input.value = '';
        return;
    }
    // Excel 交给服务端解析（openpyxl），前端只做文件名/大小预览
    if (/\.(xlsx|xlsm)$/i.test(file.name)) {
        _importState[kind] = { file, headers: [], rows: [], excel: true };
        renderImportPreview(kind);
        return;
    }
    const reader = new FileReader();
    reader.onload = () => {
        const text = decodeCsvBuffer(reader.result).replace(/^\ufeff/, '');
        const rows = parseCsv(text);
        if (rows.length < 2) {
            showToast('文件里没有数据行', 'error');
            input.value = '';
            return;
        }
        const headers = rows[0].map(h => h.trim());
        const dataRows = rows.slice(1).filter(r => r.some(cell => String(cell).trim() !== ''));
        _importState[kind] = { file, headers, rows: dataRows };
        renderImportPreview(kind);
    };
    reader.onerror = () => showToast('读取文件失败', 'error');
    reader.readAsArrayBuffer(file);
}

// 自动识别编码：优先 UTF-8（严格模式），失败则按 GBK 解码
function decodeCsvBuffer(buffer) {
    const bytes = new Uint8Array(buffer);
    try {
        return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch (e) {
        try {
            return new TextDecoder('gbk').decode(bytes);
        } catch (e2) {
            return new TextDecoder('utf-8').decode(bytes);
        }
    }
}

function parseCsv(text) {
    const rows = [];
    let row = [];
    let field = '';
    let inQuotes = false;
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (inQuotes) {
            if (ch === '"') {
                if (text[i + 1] === '"') {
                    field += '"';
                    i++;
                } else {
                    inQuotes = false;
                }
            } else {
                field += ch;
            }
        } else if (ch === '"') {
            inQuotes = true;
        } else if (ch === ',') {
            row.push(field);
            field = '';
        } else if (ch === '\n') {
            row.push(field);
            rows.push(row);
            row = [];
            field = '';
        } else if (ch !== '\r') {
            field += ch;
        }
    }
    if (field !== '' || row.length) {
        row.push(field);
        rows.push(row);
    }
    return rows;
}

function renderImportPreview(kind) {
    const box = document.getElementById(`preview-${kind}`);
    const state = _importState[kind];
    if (!box || !state) return;

    if (state.excel) {
        const sizeMb = (state.file.size / 1024 / 1024).toFixed(1);
        box.innerHTML = `
            <div class="import-preview">
                <div class="import-file-row">
                    <span class="import-file-name">📊 ${escapeHtml(state.file.name)}</span>
                    <span class="import-file-meta">Excel · ${sizeMb} MB</span>
                    <button class="btn btn-xs" onclick="clearImport('${kind}')">重选</button>
                </div>
                <div class="import-more">Excel 由服务器解析：自动取数据行最多的工作表，表头按列名自动匹配</div>
                <div class="data-actions">
                    <button class="btn btn-primary btn-sm" id="import-btn-${kind}"
                            onclick="submitImport('${kind}')">✅ 确认导入</button>
                </div>
            </div>
        `;
        return;
    }

    const required = IMPORT_REQUIRED[kind];
    const hasRequired = state.headers.some(h => required.any.includes(h.trim().toLowerCase()) || required.any.includes(h));
    const previewCols = state.headers.slice(0, 6);
    const previewRows = state.rows.slice(0, 3);

    box.innerHTML = `
        <div class="import-preview">
            <div class="import-file-row">
                <span class="import-file-name">📄 ${escapeHtml(state.file.name)}</span>
                <span class="import-file-meta">${state.rows.length} 行 · ${state.headers.length} 列</span>
                <button class="btn btn-xs" onclick="clearImport('${kind}')">重选</button>
            </div>
            ${hasRequired ? '' : `<div class="import-warn">⚠️ 没找到「${required.label}」列，导入会失败，请检查表头或用模板重新整理</div>`}
            <table class="preview-table">
                <thead><tr>${previewCols.map(h => `<th>${escapeHtml(h || '(空)')}</th>`).join('')}</tr></thead>
                <tbody>
                    ${previewRows.map(r => `<tr>${previewCols.map((_, i) => `<td>${escapeHtml(String(r[i] ?? '').slice(0, 24))}</td>`).join('')}</tr>`).join('')}
                </tbody>
            </table>
            ${state.rows.length > previewRows.length ? `<div class="import-more">仅预览前 ${previewRows.length} 行，共 ${state.rows.length} 行</div>` : ''}
            <div class="data-actions">
                <button class="btn btn-primary btn-sm" id="import-btn-${kind}"
                        onclick="submitImport('${kind}')" ${hasRequired ? '' : 'disabled'}>
                    ✅ 确认导入 ${state.rows.length} 行
                </button>
            </div>
        </div>
    `;
}

function clearImport(kind) {
    _importState[kind] = null;
    const box = document.getElementById(`preview-${kind}`);
    if (box) box.innerHTML = '';
    const input = document.getElementById(`file-${kind}`);
    if (input) input.value = '';
}

async function submitImport(kind) {
    const state = _importState[kind];
    if (!state) return;
    const btn = document.getElementById(`import-btn-${kind}`);
    if (btn) {
        btn.disabled = true;
        btn.textContent = '导入中...';
    }

    const form = new FormData();
    form.append('file', state.file);

    try {
        const res = await fetch(`/api/import/${kind}`, { method: 'POST', body: form, headers: operatorHeaders() });
        let data = null;
        try {
            data = await res.json();
        } catch (e) {
            throw new Error(`服务器返回异常（HTTP ${res.status}）`);
        }
        if (!res.ok) {
            throw new Error(data.error || '导入失败');
        }
        clearImport(kind);
        renderImportResult(kind, data);
        showToast(data.message || '导入完成', data.error_count ? 'info' : 'success');
        loadDataOverview();
    } catch (e) {
        showToast(e.message || '导入失败', 'error');
        if (btn) {
            btn.disabled = false;
            btn.textContent = '重新导入';
        }
    }
}

function renderImportResult(kind, data) {
    const box = document.getElementById(`import-result-${kind}`);
    if (!box) return;
    const errs = (data.errors || []).slice(0, 5);
    box.innerHTML = `
        <div class="import-result">
            <div class="import-result-head">
                <span class="ok">✅ 新增 ${data.created}</span>
                ${data.merged ? `<span class="skip">🔗 合并同 SKU ${data.merged} 行</span>` : ''}
                ${data.updated ? `<span class="ok">🧾 补全信用代码 ${data.updated}</span>` : ''}
                <span class="skip">⏭ 跳过 ${data.skipped}</span>
                <span class="${data.error_count ? 'err' : ''}">⚠️ 失败 ${data.error_count}</span>
            </div>
            ${errs.length ? `<ul class="import-errors">${errs.map(e => `<li>第 ${e.row} 行：${escapeHtml(e.message)}</li>`).join('')}</ul>` : ''}
            ${data.error_count > errs.length ? `<div class="import-more">还有 ${data.error_count - errs.length} 条错误未显示</div>` : ''}
        </div>
    `;
}

window.initDataPage = initDataPage;
window.downloadBackup = downloadBackup;
window.exportCsv = exportCsv;
window.onPickFile = onPickFile;
window.clearImport = clearImport;
window.submitImport = submitImport;

document.addEventListener('DOMContentLoaded', initDataPage);

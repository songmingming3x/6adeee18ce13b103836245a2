// ========== 合同管理 ==========

let _contracts = [];
let _contractsPage = 1;
let _contractsTotal = 0;
let _contractsPerPage = 20;
let _editingContractId = null;
let _contractItems = [];
let _allProducts = [];
let _allCustomers = [];

function initContractsPage() {
    loadContracts(1);
    loadProductsForContract();
    loadCustomersForContract();
    loadExpiringBanner();
}

// 到期提醒横幅
async function loadExpiringBanner() {
    const el = document.getElementById('contract-expiring-banner');
    if (!el) return;
    let data;
    try {
        data = await api('/api/contracts/expiring?days=30');
    } catch (e) {
        return;
    }
    const expiring = data.expiring || [];
    const expired = data.expired || [];
    if (!expiring.length && !expired.length) {
        el.classList.add('hidden');
        el.innerHTML = '';
        return;
    }

    const expiredHtml = expired.slice(0, 3).map(c => `
        <span class="expire-chip danger" onclick="goToContractDetail(${c.id})" title="${escapeHtml(c.title)}">
            ${escapeHtml(c.contract_no)} 已到期
        </span>`).join('');
    const expiringHtml = expiring.slice(0, 5).map(c => `
        <span class="expire-chip ${c.days_left <= 7 ? 'danger' : 'warning'}" onclick="goToContractDetail(${c.id})" title="${escapeHtml(c.title)} · ${c.end_date}">
            ${escapeHtml(c.contract_no)} · ${c.days_left} 天
        </span>`).join('');

    el.className = 'notice-bar ' + (expired.length ? 'notice-danger' : 'notice-warning');
    el.innerHTML = `
        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
            <strong>${expired.length ? '⚠️ 有合同已到期' : '⏰ 合同到期提醒'}</strong>
            ${expiredHtml}
            ${expiringHtml}
            <span style="font-size: 12px; opacity: .75;">共 ${expired.length} 份已到期 / ${expiring.length} 份 30 天内到期</span>
        </div>
    `;
}

async function loadContracts(page) {
    const keyword = document.getElementById('contract-keyword')?.value.trim() || '';
    const status = document.getElementById('contract-status-filter')?.value || '';

    let url = `/api/contracts?page=${page}&per_page=${_contractsPerPage}`;
    if (keyword) url += `&keyword=${encodeURIComponent(keyword)}`;
    if (status) url += `&status=${status}`;

    try {
        const res = await api(url);
        _contracts = Array.isArray(res) ? res : (res.contracts || []);
        _contractsPage = res.page || page;
        _contractsTotal = res.total || _contracts.length;
        _contractsPerPage = res.per_page || 20;
        renderContracts();
        renderContractPagination();
    } catch(e) {
        console.error('加载合同失败', e);
    }
}

function renderContracts() {
    const grid = document.getElementById('contract-grid');
    const totalEl = document.getElementById('contract-total');
    if (!grid) return;

    if (totalEl) totalEl.textContent = `共 ${_contractsTotal} 份`;

    if (_contracts.length === 0) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">📄</div>
                <div class="empty-state-text">暂无合同<br>点击右上角"新建合同"创建第一份</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = _contracts.map(c => {
        const status = c.status_info || {label: c.status, icon: '📝', color: '#666'};
        const start = c.start_date ? c.start_date.substring(0, 10) : '-';
        const end = c.end_date ? c.end_date.substring(0, 10) : '-';
        const cust = c.customer || {};
        return `
        <div class="contract-card" onclick="goToContractDetail(${c.id})">
            <div class="contract-card-actions" onclick="event.stopPropagation()">
                ${['signed', 'executing'].includes(c.status) ? `<button class="contract-action-btn" title="生成订单" onclick="generateOrderFromContract(${c.id})">🧾</button>` : ''}
                <button class="contract-action-btn" title="导出Word" onclick="exportContract(${c.id})">📄</button>
                <button class="contract-action-btn" title="编辑" onclick="editContract(${c.id})">✏️</button>
                <button class="contract-action-btn delete" title="删除" onclick="deleteContract(${c.id})">🗑️</button>
            </div>
            <div class="contract-card-header">
                <span class="contract-no">${escapeHtml(c.contract_no)}</span>
                <span class="contract-status-badge" style="background: ${status.color}20; color: ${status.color};">
                    ${status.icon} ${status.label}
                </span>
            </div>
            <div class="contract-title">${escapeHtml(c.title)}</div>
            <div class="contract-customer">👤 ${escapeHtml(cust.name || '未知客户')}</div>
            <div class="contract-amount">¥${formatMoney(c.total_amount)}</div>
            <div class="contract-date-row">
                <span>📅 ${start} ~ ${end}</span>
                <span>${c.item_count || 0} 项商品</span>
            </div>
        </div>
        `;
    }).join('');
}

function renderContractPagination() {
    const el = document.getElementById('contract-pagination');
    if (!el) return;
    const pages = Math.ceil(_contractsTotal / _contractsPerPage);
    if (pages <= 1) {
        el.innerHTML = '';
        return;
    }

    let html = '';
    html += `<button class="page-btn" ${_contractsPage <= 1 ? 'disabled' : ''} onclick="loadContracts(${_contractsPage - 1})">‹</button>`;

    const start = Math.max(1, _contractsPage - 2);
    const end = Math.min(pages, _contractsPage + 2);
    for (let i = start; i <= end; i++) {
        html += `<button class="page-btn ${i === _contractsPage ? 'active' : ''}" onclick="loadContracts(${i})">${i}</button>`;
    }

    html += `<button class="page-btn" ${_contractsPage >= pages ? 'disabled' : ''} onclick="loadContracts(${_contractsPage + 1})">›</button>`;
    el.innerHTML = html;
}

// ===== 新建/编辑弹窗 =====

async function loadProductsForContract() {
    try {
        const res = await api('/api/products?per_page=500');
        _allProducts = Array.isArray(res) ? res : (res.products || []);
    } catch(e) {
        _allProducts = [];
    }
}

async function loadCustomersForContract() {
    try {
        const res = await api('/api/customers?per_page=500');
        _allCustomers = Array.isArray(res) ? res : (res.customers || []);
        // 填充客户下拉
        const sel = document.getElementById('contract-customer');
        if (sel) {
            sel.innerHTML = '<option value="">请选择客户</option>' +
                _allCustomers.map(c => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join('');
        }
    } catch(e) {
        _allCustomers = [];
    }
}

function openContractModal() {
    _editingContractId = null;
    _contractItems = [];
    document.getElementById('contract-modal-title').textContent = '➕ 新建合同';
    document.getElementById('contract-submit-btn').textContent = '💾 保存';

    // 重置表单
    document.getElementById('contract-title').value = '';
    document.getElementById('contract-status').value = 'draft';
    document.getElementById('contract-customer').value = '';
    document.getElementById('contract-party-a-signatory').value = '';
    document.getElementById('contract-party-b-name').value = '';
    document.getElementById('contract-party-b-signatory').value = '';
    document.getElementById('contract-party-b-phone').value = '';
    document.getElementById('contract-party-b-address').value = '';
    document.getElementById('contract-notes').value = '';

    // 默认日期：今天开始，一年后结束（用本地日期，避免 UTC 导致凌晨差一天）
    const today = localDateStr(new Date());
    const nextYear = new Date();
    nextYear.setFullYear(nextYear.getFullYear() + 1);
    document.getElementById('contract-start-date').value = today;
    document.getElementById('contract-end-date').value = localDateStr(nextYear);
    document.getElementById('contract-signed-date').value = today;

    renderContractItems();
    document.getElementById('contract-modal').classList.remove('hidden');
}

async function editContract(id) {
    try {
        const c = await api(`/api/contracts/${id}`);
        _editingContractId = id;
        _contractItems = c.items || [];

        document.getElementById('contract-modal-title').textContent = '✏️ 编辑合同';
        document.getElementById('contract-submit-btn').textContent = '💾 保存修改';

        document.getElementById('contract-title').value = c.title || '';
        document.getElementById('contract-status').value = c.status || 'draft';
        document.getElementById('contract-customer').value = c.customer_id || '';
        document.getElementById('contract-party-a-signatory').value = c.party_a_signatory || '';
        document.getElementById('contract-party-b-name').value = c.party_b_name || '';
        document.getElementById('contract-party-b-signatory').value = c.party_b_signatory || '';
        document.getElementById('contract-party-b-phone').value = c.party_b_phone || '';
        document.getElementById('contract-party-b-address').value = c.party_b_address || '';
        document.getElementById('contract-notes').value = c.notes || '';
        document.getElementById('contract-start-date').value = c.start_date ? c.start_date.substring(0, 10) : '';
        document.getElementById('contract-end-date').value = c.end_date ? c.end_date.substring(0, 10) : '';
        document.getElementById('contract-signed-date').value = c.signed_date ? c.signed_date.substring(0, 10) : '';

        renderContractItems();
        document.getElementById('contract-modal').classList.remove('hidden');
    } catch(e) {
        console.error('加载合同详情失败', e);
    }
}

function localDateStr(d) {
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function closeContractModal() {
    document.getElementById('contract-modal').classList.add('hidden');
}

function addContractItem() {
    _contractItems.push({
        product_id: null,
        name: '',
        spec: '',
        quantity: 1,
        price: 0,
        subtotal: 0,
    });
    renderContractItems();
}

function removeContractItem(index) {
    _contractItems.splice(index, 1);
    renderContractItems();
}

function updateContractItem(index, field, value) {
    const item = _contractItems[index];
    if (!item) return;

    if (field === 'product_id') {
        const pid = parseInt(value);
        const product = _allProducts.find(p => p.id === pid);
        if (product) {
            item.product_id = pid;
            item.name = product.name;
            item.spec = product.spec || '';
            item.price = product.selling_price || 0;
        } else {
            item.product_id = null;
        }
    } else if (field === 'quantity') {
        item.quantity = parseInt(value) || 0;
    } else if (field === 'price') {
        item.price = parseFloat(value) || 0;
    } else if (field === 'name') {
        item.name = value;
    } else if (field === 'spec') {
        item.spec = value;
    }

    item.subtotal = Math.round((item.price || 0) * (item.quantity || 0) * 100) / 100;
    renderContractItems();
}

function renderContractItems() {
    const list = document.getElementById('contract-items-list');
    if (!list) return;

    let total = 0;
    _contractItems.forEach(i => { total += i.subtotal || 0; });

    document.getElementById('contract-total-amount').textContent = `¥${formatMoney(total)}`;

    const productOptions = _allProducts.map(p =>
        `<option value="${p.id}">${escapeHtml(p.name)} - ¥${formatMoney(p.selling_price)}</option>`
    ).join('');

    if (_contractItems.length === 0) {
        list.innerHTML = `
            <div class="contract-item-row header">
                <div>商品名称</div>
                <div>规格</div>
                <div>数量</div>
                <div>单价</div>
                <div>小计</div>
                <div></div>
            </div>
            <div style="padding: 20px; text-align: center; color: var(--text-tertiary); font-size: 13px;">
                暂无商品，点击上方"添加商品"按钮
            </div>
        `;
        return;
    }

    list.innerHTML = `
        <div class="contract-item-row header">
            <div>商品名称</div>
            <div>规格</div>
            <div>数量</div>
            <div>单价</div>
            <div>小计</div>
            <div></div>
        </div>
        ${_contractItems.map((item, idx) => `
            <div class="contract-item-row">
                <select class="form-select" onchange="updateContractItem(${idx}, 'product_id', this.value)">
                    <option value="">选择商品</option>
                    ${productOptions}
                </select>
                <input type="text" class="form-input" value="${escapeHtml(item.spec || '')}" onchange="updateContractItem(${idx}, 'spec', this.value)" placeholder="规格">
                <input type="number" class="form-input" value="${item.quantity || 1}" min="1" onchange="updateContractItem(${idx}, 'quantity', this.value)">
                <input type="number" class="form-input" value="${item.price || 0}" min="0" step="0.01" onchange="updateContractItem(${idx}, 'price', this.value)">
                <div style="text-align: right; font-weight: 600; color: var(--neon-pink);">¥${formatMoney(item.subtotal)}</div>
                <button class="contract-item-del" onclick="removeContractItem(${idx})">✕</button>
            </div>
        `).join('')}
    `;

    // 回填已选的product_id
    _contractItems.forEach((item, idx) => {
        if (item.product_id) {
            const selects = list.querySelectorAll('select');
            if (selects[idx]) selects[idx].value = item.product_id;
        }
    });
}

async function saveContract() {
    const title = document.getElementById('contract-title').value.trim();
    const customer_id = parseInt(document.getElementById('contract-customer').value);

    if (!title) { showToast('请输入合同标题', 'error'); return; }
    if (!customer_id) { showToast('请选择客户', 'error'); return; }
    if (_contractItems.length === 0) { showToast('请至少添加一个商品', 'error'); return; }

    const btn = document.getElementById('contract-submit-btn');
    btn.disabled = true;
    btn.textContent = '保存中...';

    const data = {
        title: title,
        customer_id: customer_id,
        status: document.getElementById('contract-status').value,
        start_date: document.getElementById('contract-start-date').value || null,
        end_date: document.getElementById('contract-end-date').value || null,
        signed_date: document.getElementById('contract-signed-date').value || null,
        party_a_signatory: document.getElementById('contract-party-a-signatory').value.trim(),
        party_b_name: document.getElementById('contract-party-b-name').value.trim(),
        party_b_signatory: document.getElementById('contract-party-b-signatory').value.trim(),
        party_b_phone: document.getElementById('contract-party-b-phone').value.trim(),
        party_b_address: document.getElementById('contract-party-b-address').value.trim(),
        notes: document.getElementById('contract-notes').value.trim(),
        items: _contractItems,
    };

    try {
        if (_editingContractId) {
            await api(`/api/contracts/${_editingContractId}`, { method: 'PUT', body: data });
            showToast('合同已更新', 'success');
        } else {
            await api('/api/contracts', { method: 'POST', body: data });
            showToast('合同已创建', 'success');
        }
        closeContractModal();
        loadContracts(_contractsPage);
    } catch(e) {
        // 错误已弹 toast
    } finally {
        btn.disabled = false;
        btn.textContent = _editingContractId ? '💾 保存修改' : '💾 保存';
    }
}

async function generateOrderFromContract(id) {
    if (!confirm('按合同商品明细生成一张待确认订单吗？\n生成后可在「订单管理」里确认并发货。')) return;
    try {
        const res = await api(`/api/contracts/${id}/generate-order`, { method: 'POST', body: {} });
        showToast(res.message || '已生成订单', 'success');
        loadContracts(_contractsPage);
        loadExpiringBanner();
    } catch (e) {
        // api() 已弹 toast
    }
}

async function deleteContract(id) {
    if (!confirm('确定要删除这份合同吗？')) return;
    try {
        await api(`/api/contracts/${id}`, { method: 'DELETE' });
        showToast('已删除', 'success');
        loadContracts(_contractsPage);
    } catch(e) {}
}

function exportContract(id) {
    window.open(`/api/contracts/${id}/export`, '_blank');
}

function goToContractDetail(id) {
    spaNavigate(`/contracts/${id}`);
}

// 工具函数
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function formatMoney(num) {
    if (num === null || num === undefined) return '0.00';
    return parseFloat(num).toFixed(2);
}

document.addEventListener('DOMContentLoaded', initContractsPage);
window.initContractsPage = initContractsPage;
window.loadContracts = loadContracts;
window.openContractModal = openContractModal;
window.editContract = editContract;
window.closeContractModal = closeContractModal;
window.addContractItem = addContractItem;
window.removeContractItem = removeContractItem;
window.updateContractItem = updateContractItem;
window.saveContract = saveContract;
window.deleteContract = deleteContract;
window.exportContract = exportContract;
window.generateOrderFromContract = generateOrderFromContract;
window.loadExpiringBanner = loadExpiringBanner;
window.goToContractDetail = goToContractDetail;
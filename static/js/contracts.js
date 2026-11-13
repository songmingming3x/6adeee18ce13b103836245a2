// ========== 合同管理 ==========

let _contracts = [];
let _contractsPage = 1;
let _contractsTotal = 0;
let _contractsPerPage = 20;
let _editingContractId = null;
let _contractItems = [];
let _allProducts = [];

function initContractsPage() {
    loadContracts(1);
    initContractPickers();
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

// 合同弹窗里的三个选择器都走放大镜：甲方客户、甲方公司、乙方（本公司）
function initContractPickers() {
    if (!window.EntityPicker) return;
    const sel = document.getElementById('contract-customer');
    if (sel) {
        sel.innerHTML = '<option value="">请选择客户（点放大镜搜索或新增）</option>';
        EntityPicker.attach(sel, 'customer');
    }
    const partyACompany = document.getElementById('contract-party-a-company');
    if (partyACompany) EntityPicker.attach(partyACompany, 'company');

    // 乙方公司：从「客户管理」里标记为本公司的记录中选，选中后带出税号/开户行/账号/电话/地址
    const partyBName = document.getElementById('contract-party-b-name');
    if (partyBName) {
        EntityPicker.attach(partyBName, 'own_company', {
            onSelect: (c) => {
                _setVal('contract-party-b-tax-no', c.tax_no || '');
                _setVal('contract-party-b-bank', c.bank_name || '');
                _setVal('contract-party-b-account', c.bank_account || '');
                _setVal('contract-party-b-phone', c.phone || '');
                _setVal('contract-party-b-address', c.address || '');
            },
        });
    }
}

let _contractDefaults = null;
let _customerPrices = {};   // 当前客户的专属价：产品名 → 价格
let _contractTermDefaults = {};
let _contractDisputeOptions = [];

async function loadContractDefaults() {
    // 每次都重新取：本公司/供方信息可能刚在客户管理里改过，不能缓存旧抬头
    try {
        const res = await api('/api/contracts/defaults');
        _contractDefaults = res.party_b || {};
        _contractTermDefaults = res.terms || {};
        _contractDisputeOptions = res.dispute_options || [];
        const sel = document.getElementById('contract-dispute');
        if (sel) {
            sel.innerHTML = _contractDisputeOptions
                .map(o => `<option value="${o.key}">${escapeHtml(o.label)}</option>`).join('');
        }
    } catch (e) {
        _contractDefaults = {};
    }
}

function _setVal(id, value) {
    const el = document.getElementById(id);
    if (el) el.value = value == null ? '' : value;
}

function _getVal(id) {
    const el = document.getElementById(id);
    return el ? el.value.trim() : '';
}

/* 金额转中文大写（与后端 num_to_chinese 口径一致，用于表单实时预览） */
function numberToChinese(amount) {
    const digits = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖'];
    const units = ['', '拾', '佰', '仟', '万', '拾', '佰', '仟', '亿'];
    let num = Math.round((Number(amount) || 0) * 100) / 100;
    if (num === 0) return '零元整';
    const negative = num < 0;
    num = Math.abs(num);
    const intPart = Math.floor(num + 1e-9);
    const cents = Math.round((num - intPart) * 100);

    let intStr = '';
    if (intPart === 0) {
        intStr = '零';
    } else {
        let n = intPart, i = 0, zeroFlag = false;
        while (n > 0) {
            const d = n % 10;
            if (d === 0) {
                if (zeroFlag && i % 4 !== 0) intStr = digits[0] + intStr;
                else if (i % 4 === 0 && intStr && !intStr.startsWith('万')) { /* 节末零省略 */ }
            } else {
                intStr = digits[d] + units[i] + intStr;
            }
            zeroFlag = d === 0;
            n = Math.floor(n / 10);
            i++;
        }
    }
    intStr = intStr.replace(/零+/g, '零').replace(/零$/, '');

    let result = intStr + '元';
    if (cents === 0) return (negative ? '负' : '') + result + '整';
    const jiao = Math.floor(cents / 10), fen = cents % 10;
    if (jiao) result += digits[jiao] + '角';
    if (fen) result += digits[fen] + '分';
    if (!jiao) result += '零' + digits[fen] + '分';
    return (negative ? '负' : '') + result;
}

async function fillPartyAFromCustomer() {
    const cid = parseInt(document.getElementById('contract-customer').value);
    if (!cid) {
        // 取消选择 → 清空甲方抬头，避免残留上一个客户的信息
        _setVal('contract-party-a-company', '');
        _setVal('contract-party-a-phone', '');
        _setVal('contract-party-a-address', '');
        _setVal('contract-party-a-tax-no', '');
        return;
    }
    // 客户下拉只保留当前选择，详情按需从服务端获取
    let c;
    try {
        c = await api(`/api/customers/${cid}`);
    } catch (e) {
        return;
    }
    // 切换客户时无条件覆盖：之前"只在空值时填充"会导致换客户后公司名不变
    _setVal('contract-party-a-company', c.company || c.name || '');
    _setVal('contract-party-a-phone', c.phone || '');
    _setVal('contract-party-a-address', c.address || '');
    _setVal('contract-party-a-tax-no', c.tax_no || '');
    loadCustomerPricesForContract(cid);
}

async function loadCustomerPricesForContract(customerId) {
    _customerPrices = {};
    if (!customerId) return;
    try {
        const res = await api(`/api/customer-prices?customer_id=${customerId}`);
        (res.prices || []).forEach(p => { _customerPrices[p.product_name] = p; });
    } catch (e) { _customerPrices = {}; }
}

function applyTermDefaults(terms) {
    terms = terms || {};
    _setVal('contract-terms-quality', terms.quality || '');
    _setVal('contract-terms-delivery', terms.delivery || '');
    _setVal('contract-terms-settlement', terms.settlement || '');
    _setVal('contract-terms-guarantee', terms.guarantee || '');
    _setVal('contract-terms-effective', terms.effective || '');
    _setVal('contract-supply-days', terms.supply_days != null ? terms.supply_days : 5);
    _setVal('contract-penalty-rate', terms.penalty_rate != null ? terms.penalty_rate : 5);
    const disputeSel = document.getElementById('contract-dispute');
    if (disputeSel) disputeSel.value = terms.dispute || 'negotiate';
}

async function openContractModal() {
    _editingContractId = null;
    _contractItems = [];
    document.getElementById('contract-modal-title').textContent = '➕ 新建合同';
    document.getElementById('contract-submit-btn').textContent = '💾 保存';

    await loadContractDefaults();

    // 清空所有文本/日期字段
    ['contract-title', 'contract-party-a-company', 'contract-party-a-tax-no',
     'contract-party-a-phone', 'contract-party-a-address', 'contract-party-a-signatory',
     'contract-party-b-phone', 'contract-party-b-address', 'contract-party-b-signatory',
     'contract-notes'].forEach(id => _setVal(id, ''));

    _setVal('contract-status', 'draft');
    _setVal('contract-customer', '');

    // 乙方（供方）默认值：全部来自客户管理里标记的「本公司」，没有则留空并提示
    const ownHint = document.getElementById('contract-party-b-hint');
    if (ownHint) ownHint.classList.toggle('hidden', !!_contractDefaults.name);
    const bNameEl = document.getElementById('contract-party-b-name');
    if (bNameEl) {
        bNameEl.placeholder = _contractDefaults.name
            ? '可手动填写，也可点放大镜从「本公司」里选'
            : '还没有本公司，可直接填写或先去客户列表标记';
    }
    _setVal('contract-party-b-name', _contractDefaults.name || '');
    _setVal('contract-party-b-tax-no', _contractDefaults.tax_no || '');
    _setVal('contract-party-b-bank', _contractDefaults.bank || '');
    _setVal('contract-party-b-account', _contractDefaults.account || '');
    _setVal('contract-party-b-phone', _contractDefaults.phone || '');
    _setVal('contract-party-b-address', _contractDefaults.address || '');

    // 条款默认文案
    applyTermDefaults(_contractTermDefaults);

    // 默认日期：今天开始，一年后结束
    const today = new Date().toISOString().split('T')[0];
    const nextYear = new Date();
    nextYear.setFullYear(nextYear.getFullYear() + 1);
    _setVal('contract-start-date', today);
    _setVal('contract-end-date', nextYear.toISOString().split('T')[0]);
    _setVal('contract-signed-date', today);

    renderContractItems();
    document.getElementById('contract-modal').classList.remove('hidden');

    initContractPickers();
}

async function editContract(id) {
    try {
        const c = await api(`/api/contracts/${id}`);
        await loadContractDefaults();
        _editingContractId = id;
        _contractItems = (c.items || []).map(i => ({ ...i, note: i.note || '' }));

        document.getElementById('contract-modal-title').textContent = '✏️ 编辑合同';
        document.getElementById('contract-submit-btn').textContent = '💾 保存修改';

        loadCustomerPricesForContract(c.customer_id);
        _setVal('contract-title', c.title || '');
        _setVal('contract-status', c.status || 'draft');

        // 编辑时把当前客户补进下拉（下拉平时只放一个占位项）
        const custSel = document.getElementById('contract-customer');
        if (custSel && c.customer_id) {
            const cname = (c.customer && c.customer.name) || c.party_a_company || `客户 #${c.customer_id}`;
            if (!Array.from(custSel.options).some(o => o.value === String(c.customer_id))) {
                custSel.add(new Option(cname, String(c.customer_id)));
            }
            custSel.value = String(c.customer_id);
        }

        _setVal('contract-party-a-company', c.party_a_company || '');
        _setVal('contract-party-a-tax-no', c.party_a_tax_no || '');
        _setVal('contract-party-a-phone', c.party_a_phone || '');
        _setVal('contract-party-a-address', c.party_a_address || '');
        _setVal('contract-party-a-signatory', c.party_a_signatory || '');

        const ownHintEdit = document.getElementById('contract-party-b-hint');
        if (ownHintEdit) ownHintEdit.classList.add('hidden');
        _setVal('contract-party-b-name', c.party_b_name || '');
        _setVal('contract-party-b-tax-no', c.party_b_tax_no || '');
        _setVal('contract-party-b-bank', c.party_b_bank || '');
        _setVal('contract-party-b-account', c.party_b_account || '');
        _setVal('contract-party-b-phone', c.party_b_phone || '');
        _setVal('contract-party-b-address', c.party_b_address || '');
        _setVal('contract-party-b-signatory', c.party_b_signatory || '');
        _setVal('contract-notes', c.notes || '');

        applyTermDefaults(Object.assign({}, _contractTermDefaults, c.terms || {}));

        _setVal('contract-start-date', c.start_date ? c.start_date.substring(0, 10) : '');
        _setVal('contract-end-date', c.end_date ? c.end_date.substring(0, 10) : '');
        _setVal('contract-signed-date', c.signed_date ? c.signed_date.substring(0, 10) : '');

        renderContractItems();
        document.getElementById('contract-modal').classList.remove('hidden');
        initContractPickers();
    } catch (e) {
        console.error('加载合同详情失败', e);
    }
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
        note: '',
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
        const q = parseInt(value, 10);
        item.quantity = Number.isFinite(q) && q > 0 ? q : 0;
    } else if (field === 'price') {
        item.price = parseFloat(value) || 0;
    } else if (field === 'name') {
        item.name = value;
        // 手动改名后不再关联原来的商品，避免保存错产品
        if (item.product_id) item.product_id = null;
    } else if (field === 'spec') {
        item.spec = value;
    } else if (field === 'note') {
        item.note = value;
    }

    item.subtotal = Math.round((item.price || 0) * (item.quantity || 0) * 100) / 100;

    // 只更新受影响的那一行 + 总计，不重建整张表。
    // 整表 innerHTML 重绘会丢焦点、吞点击（表现为"点了没反应"）。
    const rows = document.querySelectorAll('.contract-item-row:not(.header)');
    const row = rows[index];
    if (row) {
        if (field === 'product_id') {
            const inputs = row.querySelectorAll('input');
            if (inputs[2]) inputs[2].value = item.spec || '';   // [名称, 数量, 规格, 单价, 备注]
            if (inputs[3]) inputs[3].value = item.price || 0;
        }
        const cell = row.querySelector('.contract-item-subtotal');
        if (cell) cell.textContent = `¥${formatMoney(item.subtotal)}`;
    }
    refreshContractTotals();
}

function pickProductByName(index, name) {
    const item = _contractItems[index];
    if (!item) return;
    const product = (_allProducts || []).find(p => p.name === name);
    if (!product) {
        item.product_id = null;
        return;
    }
    item.product_id = product.id;
    item.name = product.name;
    item.spec = product.spec || item.spec || '';

    // 客户专属价优先于产品标准售价
    const special = _customerPrices[product.name];
    if (special && special.price > 0) {
        item.price = special.price;
        if (special.spec && !item.spec) item.spec = special.spec;
        showToast(`已按「${product.name}」客户专属价 ¥${special.price}`, 'success');
    } else {
        item.price = product.selling_price != null ? product.selling_price : item.price || 0;
    }
    item.subtotal = Math.round((item.price || 0) * (item.quantity || 0) * 100) / 100;

    const rows = document.querySelectorAll('.contract-item-row:not(.header)');
    const row = rows[index];
    if (row) {
        const inputs = row.querySelectorAll('input');
        if (inputs[2]) inputs[2].value = item.spec || '';   // [名称, 数量, 规格, 单价, 备注]
        if (inputs[3]) inputs[3].value = item.price || 0;
        const cell = row.querySelector('.contract-item-subtotal');
        if (cell) cell.textContent = `¥${formatMoney(item.subtotal)}`;
    }
    refreshContractTotals();
}

// 放大镜选择商品：直接从服务端搜索全库商品，选中后带出规格与价格
function pickContractProduct(index) {
    EntityPicker.open('product', (product) => {
        const item = _contractItems[index];
        if (!item) return;
        const special = _customerPrices[product.name];
        item.product_id = product.id;
        item.name = product.name;
        item.spec = product.spec || item.spec || (special && special.spec) || '';
        item.price = special && special.price > 0
            ? special.price
            : (product.selling_price != null ? product.selling_price : item.price || 0);
        item.subtotal = Math.round((item.price || 0) * (item.quantity || 0) * 100) / 100;
        renderContractItems();
        if (special && special.price > 0) {
            showToast(`已按「${product.name}」客户专属价 ¥${special.price}`, 'success');
        }
    });
}

function refreshContractTotals() {
    let total = 0;
    _contractItems.forEach(i => { total += i.subtotal || 0; });
    const amountEl = document.getElementById('contract-total-amount');
    if (amountEl) amountEl.textContent = `¥${formatMoney(total)}`;
    const upperEl = document.getElementById('contract-total-upper');
    if (upperEl) upperEl.textContent = `人民币（大写）：${numberToChinese(total)}`;
}

function renderContractItems() {
    const list = document.getElementById('contract-items-list');
    if (!list) return;

    let total = 0;
    _contractItems.forEach(i => { total += i.subtotal || 0; });

    document.getElementById('contract-total-amount').textContent = `¥${formatMoney(total)}`;
    const upper = document.getElementById('contract-total-upper');
    if (upper) upper.textContent = `人民币（大写）：${numberToChinese(total)}`;

    if (_contractItems.length === 0) {
        list.innerHTML = `
            <div class="contract-item-row header">
                <div>产品名称</div><div>数量</div><div>规格</div><div>单价</div>
                <div>金额</div><div>备注</div><div></div>
            </div>
            <div style="padding: 20px; text-align: center; color: var(--text-tertiary); font-size: 13px;">
                暂无产品，点击上方"添加商品"按钮
            </div>
        `;
        return;
    }

    list.innerHTML = `
        <div class="contract-item-row header">
            <div>产品名称</div><div>数量</div><div>规格</div><div>单价</div>
            <div>金额</div><div>备注</div><div></div>
        </div>
        ${_contractItems.map((item, idx) => `
            <div class="contract-item-row">
                <div class="ep-field">
                    <input type="text" class="form-input"
                           value="${escapeHtml(item.name || '')}"
                           oninput="updateContractItem(${idx}, 'name', this.value)"
                           onchange="pickProductByName(${idx}, this.value)"
                           placeholder="产品名称">
                    <button type="button" class="ep-btn" title="搜索或新增商品" aria-label="搜索或新增商品"
                            onclick="pickContractProduct(${idx})"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"></circle><path d="M20 20l-4.2-4.2"></path></svg></button>
                </div>
                <input type="number" class="form-input" value="${item.quantity || 1}" min="1" step="1"
                       oninput="updateContractItem(${idx}, 'quantity', this.value)">
                <input type="text" class="form-input" value="${escapeHtml(item.spec || '')}"
                       oninput="updateContractItem(${idx}, 'spec', this.value)" placeholder="规格">
                <input type="number" class="form-input" value="${item.price || 0}" min="0" step="0.01"
                       oninput="updateContractItem(${idx}, 'price', this.value)">
                <div class="contract-item-subtotal" style="text-align: right; font-weight: 600;">¥${formatMoney(item.subtotal)}</div>
                <input type="text" class="form-input" value="${escapeHtml(item.note || '')}" onchange="updateContractItem(${idx}, 'note', this.value)" placeholder="备注">
                <button class="contract-item-del" onclick="removeContractItem(${idx})">✕</button>
            </div>
        `).join('')}
    `;

}

async function saveContract() {
    const title = _getVal('contract-title');
    const customer_id = parseInt(document.getElementById('contract-customer').value);

    if (!title) { showToast('请输入合同标题', 'error'); return; }
    if (!customer_id) { showToast('请选择客户', 'error'); return; }
    if (_contractItems.length === 0) { showToast('请至少添加一个产品', 'error'); return; }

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

        party_a_company: _getVal('contract-party-a-company'),
        party_a_tax_no: _getVal('contract-party-a-tax-no'),
        party_a_phone: _getVal('contract-party-a-phone'),
        party_a_address: _getVal('contract-party-a-address'),
        party_a_signatory: _getVal('contract-party-a-signatory'),

        party_b_name: _getVal('contract-party-b-name'),
        party_b_tax_no: _getVal('contract-party-b-tax-no'),
        party_b_bank: _getVal('contract-party-b-bank'),
        party_b_account: _getVal('contract-party-b-account'),
        party_b_phone: _getVal('contract-party-b-phone'),
        party_b_address: _getVal('contract-party-b-address'),
        party_b_signatory: _getVal('contract-party-b-signatory'),

        notes: _getVal('contract-notes'),
        items: _contractItems,
        terms: {
            quality: _getVal('contract-terms-quality'),
            delivery: _getVal('contract-terms-delivery'),
            settlement: _getVal('contract-terms-settlement'),
            guarantee: _getVal('contract-terms-guarantee'),
            effective: _getVal('contract-terms-effective'),
            dispute: document.getElementById('contract-dispute').value,
            supply_days: parseFloat(_getVal('contract-supply-days')) || 0,
            penalty_rate: parseFloat(_getVal('contract-penalty-rate')) || 0,
        },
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
    } catch (e) {
        // api() 已弹 toast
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
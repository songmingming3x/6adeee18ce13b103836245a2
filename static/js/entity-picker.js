// ========== 通用实体选择器（放大镜搜索 + 服务端分页 + 自定义新增） ==========
// 用于「选择客户 / 选择商品 / 选择公司」等场景，避免一次性把几万条数据塞进下拉框。
// 用法：
//   EntityPicker.attach(selectEl, 'customer' | 'product' | 'company', opts)
//   EntityPicker.attach(textInputEl, 'company', { customAsText: true })
// 选择后会直接写入原控件（select 写入 value，input 写入名称），并触发 change 事件，
// 原有 onchange 逻辑无需改动。opts 支持：
//   customAsText  只把名称写回输入框，不落地新记录（用于和当前表单一起提交的场景）
//   params        追加到列表接口的查询参数，例如 { has_member: '0' }
//   prefill       新增表单的预填值，例如 { name: '张三' }
//   onLoaded      列表加载完成回调 (res)，可用于展示“未开卡客户”数量等
(function () {
    const esc = (s) => {
        if (typeof escapeHtml === 'function') return escapeHtml(String(s == null ? '' : s));
        const div = document.createElement('div');
        div.textContent = String(s == null ? '' : s);
        return div.innerHTML;
    };

    const money = (v) => (Number(v) || 0).toFixed(2);

    const TYPES = {
        customer: {
            title: '选择客户',
            addLabel: '自定义新增客户',
            placeholder: '输入姓名 / 公司 / 电话搜索全部客户',
            empty: '没有找到客户',
            fetch: (q, page, opts) => {
                const params = new URLSearchParams({
                    search: q,
                    page: String(page),
                    per_page: '20',
                    sort_by: 'updated_at',
                    sort_order: 'desc',
                    // 本公司置顶，方便在任意页面直接选到
                    own_first: '1',
                });
                Object.entries(opts.params || {}).forEach(([k, v]) => {
                    if (v !== undefined && v !== null && v !== '') params.set(k, v);
                });
                return api('/api/customers?' + params.toString());
            },
            items: (r) => r.customers || [],
            total: (r) => r.total || 0,
            pages: (r) => r.pages || 1,
            value: (i) => i.id,
            label: (i) => i.name,
            optionLabel: (i) => i.name + (i.company ? ` · ${i.company}` : ''),
            titleOf: (i) => i.name,
            subOf: (i) => [i.company, i.phone].filter(Boolean).join(' · ') || '暂无公司 / 电话',
            dataset: (i) => ({
                price: i.selling_price,
                phone: i.phone,
                company: i.company,
                spec: i.spec,
                unit: i.unit,
                sku: i.sku,
                stock: i.stock,
            }),
            fields: [
                { key: 'name', label: '客户姓名', required: true, placeholder: '必填，后续可在客户页补充' },
                { key: 'company', label: '公司', placeholder: '可留空，后续补充' },
                { key: 'phone', label: '手机号', placeholder: '可留空，后续补充' },
            ],
            create: (v) => api('/api/customers', {
                method: 'POST',
                body: { name: v.name, company: v.company || '', phone: v.phone || '' },
            }),
            created: (r) => r,
        },
        product: {
            title: '选择商品',
            addLabel: '自定义新增商品',
            placeholder: '输入名称 / SKU / 条码 / 品牌搜索全部商品',
            empty: '没有找到商品',
            fetch: (q, page, opts) => {
                const params = new URLSearchParams({
                    search: q,
                    page: String(page),
                    page_size: '20',
                    sort: 'name',
                    order: 'asc',
                });
                Object.entries(opts.params || {}).forEach(([k, v]) => {
                    if (v !== undefined && v !== null && v !== '') params.set(k, v);
                });
                return api('/api/products?' + params.toString());
            },
            items: (r) => r.items || [],
            total: (r) => r.total || 0,
            pages: (r) => r.pages || 1,
            value: (i) => i.id,
            label: (i) => i.name,
            optionLabel: (i) => i.name + (i.spec ? `（${i.spec}）` : ''),
            titleOf: (i) => i.name,
            subOf: (i) => [
                i.sku,
                `¥${money(i.selling_price)}`,
                `库存 ${i.stock == null ? 0 : i.stock}`,
            ].filter(Boolean).join(' · '),
            dataset: (i) => ({
                price: i.selling_price,
                stock: i.stock,
                spec: i.spec,
                unit: i.unit,
                sku: i.sku,
                cost: i.cost_price,
            }),
            fields: [
                { key: 'name', label: '商品名称', required: true, placeholder: '必填，后续可在产品页补充规格/图片' },
                { key: 'selling_price', label: '售价（元）', type: 'number', placeholder: '可留空，后续补充' },
                { key: 'unit', label: '单位', placeholder: '默认：件', value: '件' },
            ],
            create: (v) => api('/api/products', {
                method: 'POST',
                body: {
                    name: v.name,
                    selling_price: Number(v.selling_price) || 0,
                    unit: v.unit || '件',
                },
            }),
            created: (r) => r,
        },
        company: {
            title: '选择公司',
            addLabel: '自定义新增公司',
            placeholder: '输入公司名称搜索（来自客户资料）',
            empty: '没有找到公司',
            fetch: (q, page, opts) => {
                const params = new URLSearchParams({ search: q, page: String(page), per_page: '20' });
                Object.entries(opts.params || {}).forEach(([k, v]) => {
                    if (v !== undefined && v !== null && v !== '') params.set(k, v);
                });
                return api('/api/companies?' + params.toString());
            },
            items: (r) => r.items || [],
            total: (r) => r.total || 0,
            pages: (r) => r.pages || 1,
            value: (i) => i.name,
            label: (i) => i.name,
            optionLabel: (i) => i.name,
            titleOf: (i) => i.name,
            subOf: (i) => `共 ${i.customer_count || 0} 位联系人`,
            dataset: (i) => ({ company: i.name }),
            fields: [
                { key: 'name', label: '公司名称', required: true, placeholder: '必填，会先创建一个占位客户' },
            ],
            create: (v) => api('/api/companies', { method: 'POST', body: { name: v.name } }),
            created: (r) => ({ name: r.name, id: r.id, customer_count: r.created ? 1 : 0 }),
        },
        // 本公司（供方）：只列出客户管理里勾选了「本公司」的记录，供合同选乙方抬头
        own_company: {
            title: '选择本公司（合同乙方 / 供方）',
            addLabel: '没有本公司？先去客户列表勾选',
            placeholder: '输入公司名称 / 联系人 / 电话搜索本公司',
            empty: '还没有标记为本公司的客户',
            canCreate: false,
            fetch: (q, page, opts) => {
                const params = new URLSearchParams({
                    search: q,
                    page: String(page),
                    per_page: '20',
                    is_own_company: '1',
                    sort_by: 'updated_at',
                    sort_order: 'desc',
                });
                Object.entries(opts.params || {}).forEach(([k, v]) => {
                    if (v !== undefined && v !== null && v !== '') params.set(k, v);
                });
                return api('/api/customers?' + params.toString());
            },
            items: (r) => r.customers || [],
            total: (r) => r.total || 0,
            pages: (r) => r.pages || 1,
            value: (i) => i.id,
            label: (i) => i.company || i.name,
            textOf: (i) => i.company || i.name,
            optionLabel: (i) => i.company || i.name,
            titleOf: (i) => i.company || i.name,
            subOf: (i) => [i.tax_no, i.bank_name, i.phone].filter(Boolean).join(' · ') || '未填税号 / 开户行',
            dataset: (i) => ({
                company: i.company,
                name: i.name,
                tax_no: i.tax_no,
                bank_name: i.bank_name,
                bank_account: i.bank_account,
                phone: i.phone,
                address: i.address,
            }),
            fields: [],
            create: null,
            created: (r) => r,
        },
    };

    let overlay = null;
    let current = null; // { type, onSelect, opts, query, page, pages, total, mode }
    let reqSeq = 0;       // 请求序号，避免慢响应覆盖新搜索结果
    let searchTimer = null;

    function ensureOverlay() {
        if (overlay) return overlay;
        overlay = document.createElement('div');
        overlay.id = 'entity-picker-overlay';
        overlay.className = 'ep-overlay hidden';
        overlay.innerHTML = `
            <div class="ep-modal" role="dialog" aria-modal="true" aria-labelledby="ep-title">
                <div class="ep-head">
                    <div class="ep-head-title" id="ep-title">选择</div>
                    <button type="button" class="ep-close" onclick="EntityPicker.close()" aria-label="关闭">×</button>
                </div>
                <div class="ep-search">
                    <span class="ep-search-icon">🔍</span>
                    <input type="text" id="ep-search-input" class="ep-search-input" autocomplete="off" placeholder="搜索">
                    <button type="button" class="ep-search-clear hidden" id="ep-search-clear" onclick="EntityPicker.clearSearch()">清除</button>
                </div>
                <div class="ep-body" id="ep-body"></div>
                <div class="ep-foot">
                    <span class="ep-info" id="ep-info"></span>
                    <div class="ep-pager">
                        <button type="button" class="btn btn-sm" id="ep-prev" onclick="EntityPicker.prevPage()">上一页</button>
                        <button type="button" class="btn btn-sm" id="ep-next" onclick="EntityPicker.nextPage()">下一页</button>
                    </div>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        overlay.addEventListener('click', (e) => {
            if (e.target === overlay) close();
        });
        const input = overlay.querySelector('#ep-search-input');
        input.addEventListener('input', () => {
            overlay.querySelector('#ep-search-clear').classList.toggle('hidden', !input.value);
            clearTimeout(searchTimer);
            searchTimer = setTimeout(() => {
                if (!current) return;
                current.query = input.value.trim();
                current.page = 1;
                loadList();
            }, 300);
        });
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                clearTimeout(searchTimer);
                if (!current) return;
                current.query = input.value.trim();
                current.page = 1;
                loadList();
            }
        });
        // 捕获阶段拦截 ESC：先关闭选择器，避免把背后的编辑弹窗一起关掉
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && overlay && !overlay.classList.contains('hidden')) {
                e.preventDefault();
                e.stopPropagation();
                close();
            }
        }, true);
        return overlay;
    }

    function open(type, onSelect, opts) {
        const cfg = TYPES[type];
        if (!cfg) return;
        ensureOverlay();
        current = {
            type,
            onSelect,
            opts: opts || {},
            query: '',
            page: 1,
            pages: 1,
            total: 0,
            mode: 'list',
        };
        overlay.classList.remove('hidden');
        document.body.classList.add('ep-open');
        const input = overlay.querySelector('#ep-search-input');
        input.value = '';
        input.placeholder = cfg.placeholder;
        overlay.querySelector('#ep-search-clear').classList.add('hidden');
        overlay.querySelector('#ep-title').textContent = cfg.title;
        overlay.querySelector('.ep-foot').classList.remove('hidden');
        loadList();
        setTimeout(() => input.focus(), 60);
    }

    function close() {
        if (overlay) overlay.classList.add('hidden');
        document.body.classList.remove('ep-open');
        current = null;
        clearTimeout(searchTimer);
    }

    function clearSearch() {
        if (!current) return;
        const input = overlay.querySelector('#ep-search-input');
        input.value = '';
        input.focus();
        overlay.querySelector('#ep-search-clear').classList.add('hidden');
        current.query = '';
        current.page = 1;
        loadList();
    }

    async function loadList() {
        if (!current) return;
        const cfg = TYPES[current.type];
        const body = overlay.querySelector('#ep-body');
        body.innerHTML = `<div class="ep-state">搜索中…</div>`;
        const seq = ++reqSeq;
        try {
            const res = await cfg.fetch(current.query, current.page, current.opts);
            if (!current || seq !== reqSeq) return;
            current.pages = Math.max(1, cfg.pages(res) || 1);
            current.total = cfg.total(res) || 0;
            current.items = cfg.items(res);
            current.mode = 'list';
            renderList();
            if (typeof current.opts.onLoaded === 'function') current.opts.onLoaded(res);
        } catch (e) {
            if (!current || seq !== reqSeq) return;
            body.innerHTML = `<div class="ep-state ep-error">加载失败，请重试</div>`;
            updateFooter();
        }
    }

    function renderList() {
        if (!current) return;
        const cfg = TYPES[current.type];
        const body = overlay.querySelector('#ep-body');
        const rows = current.items || [];
        const canCreate = cfg.canCreate !== false;
        const head = canCreate ? `
            <button type="button" class="ep-create-row" onclick="EntityPicker.showCreateForm()">
                <span class="ep-create-plus">＋</span>
                <span>
                    <strong>${esc(cfg.addLabel)}</strong>
                    <small>没有合适的？先填最少信息，后续再补充</small>
                </span>
            </button>
        ` : '';

        if (!rows.length) {
            const q = current.query ? `「${esc(current.query)}」` : '';
            const tail = canCreate ? '，可直接自定义新增' : '';
            body.innerHTML = head + `<div class="ep-state">${q ? `没有找到${q}` : esc(cfg.empty)}${tail}</div>`;
            updateFooter();
            return;
        }

        body.innerHTML = head + rows.map((item, idx) => `
            <button type="button" class="ep-row" onclick="EntityPicker.pick(${idx})">
                <span class="ep-row-main">
                    <strong>${esc(cfg.titleOf(item))}${item.is_own_company ? ' <span class="ep-own-tag">本公司</span>' : ''}</strong>
                    <small>${esc(cfg.subOf(item))}</small>
                </span>
                <span class="ep-row-pick">选择 ›</span>
            </button>
        `).join('');
        updateFooter();
    }

    function updateFooter() {
        if (!current) return;
        const cfg = TYPES[current.type];
        const info = overlay.querySelector('#ep-info');
        const prev = overlay.querySelector('#ep-prev');
        const next = overlay.querySelector('#ep-next');
        const pager = overlay.querySelector('.ep-pager');
        const canCreate = cfg.canCreate !== false;
        const quick = ensureQuickCreate(cfg);

        if (current.mode === 'create') {
            info.textContent = '先填最少信息，其余内容后续补充';
            pager.classList.add('hidden');
            quick.classList.add('hidden');
            return;
        }
        pager.classList.remove('hidden');
        quick.classList.toggle('hidden', !canCreate);
        info.textContent = `共 ${current.total} 条 · 第 ${current.page} / ${current.pages} 页`;
        prev.disabled = current.page <= 1;
        next.disabled = current.page >= current.pages;
    }

    function ensureQuickCreate(cfg) {
        let btn = overlay.querySelector('.ep-quick-create');
        if (!btn) {
            btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'ep-quick-create';
            btn.onclick = () => showCreateForm();
            // 放在底栏最左边，和列表顶部的自定义新增入口呼应
            overlay.querySelector('.ep-foot').insertBefore(btn, overlay.querySelector('.ep-foot').firstChild);
        }
        btn.textContent = `＋ ${cfg.addLabel}`;
        return btn;
    }

    function prevPage() {
        if (!current || current.page <= 1) return;
        current.page -= 1;
        loadList();
    }

    function nextPage() {
        if (!current || current.page >= current.pages) return;
        current.page += 1;
        loadList();
    }

    function renderCreateForm() {
        if (!current) return;
        const cfg = TYPES[current.type];
        const body = overlay.querySelector('#ep-body');
        const prefill = Object.assign({}, current.opts.prefill || {});
        // 搜索框里已经输了名字，新增时直接带上，省得再敲一遍
        if (current.query && !prefill.name) prefill.name = current.query;

        body.innerHTML = `
            <form class="ep-form" id="ep-create-form" onsubmit="EntityPicker.submitCreate(event)">
                <div class="ep-form-tip">只填必要信息即可创建，其余内容稍后到对应页面补充。</div>
                ${cfg.fields.map(f => {
                    const val = prefill[f.key] != null ? prefill[f.key] : (f.value != null ? f.value : '');
                    return `
                    <div class="ep-form-group">
                        <label for="ep-f-${esc(f.key)}">${esc(f.label)}${f.required ? ' <span class="ep-required">*</span>' : ''}</label>
                        <input class="form-input" id="ep-f-${esc(f.key)}" data-ep-field="${esc(f.key)}"
                               type="${f.type === 'number' ? 'number' : 'text'}"
                               value="${esc(val)}"
                               placeholder="${esc(f.placeholder || '')}"
                               ${f.type === 'number' ? 'step="0.01" min="0"' : ''}
                               ${f.required ? 'required' : ''}>
                    </div>
                `;
                }).join('')}
                <div class="ep-form-actions">
                    <button type="button" class="btn" onclick="EntityPicker.backToList()">返回列表</button>
                    <button type="submit" class="btn btn-primary" id="ep-create-submit">创建并选择</button>
                </div>
            </form>
        `;
        updateFooter();
        const first = body.querySelector('[data-ep-field][required]') || body.querySelector('[data-ep-field]');
        if (first) setTimeout(() => first.focus(), 40);
    }

    function showCreateForm() {
        if (!current) return;
        if (TYPES[current.type].canCreate === false) return;
        // 用户可能刚输入完就点了新增（防抖还没触发），这里同步一下搜索词
        const input = overlay.querySelector('#ep-search-input');
        current.query = (input.value || '').trim();
        current.mode = 'create';
        renderCreateForm();
    }

    function backToList() {
        if (!current) return;
        current.mode = 'list';
        renderList();
    }

    async function submitCreate(event) {
        event.preventDefault();
        if (!current) return;
        const cfg = TYPES[current.type];
        const form = event.target;
        const values = {};
        let missing = null;
        cfg.fields.forEach(f => {
            const input = form.querySelector(`[data-ep-field="${f.key}"]`);
            values[f.key] = input ? input.value.trim() : '';
            if (f.required && !values[f.key]) missing = f.label;
        });
        if (missing) {
            showToast(`请填写${missing}`, 'error');
            return;
        }

        const btn = form.querySelector('#ep-create-submit');
        btn.disabled = true;
        btn.textContent = '创建中…';
        try {
            let item;
            if (current.opts.customAsText) {
                // 只把名称填回输入框，不额外落地记录（避免和正在编辑的表单重复）
                item = { name: values.name };
            } else {
                const res = await cfg.create(values);
                item = cfg.created(res);
                showToast(`已新增：${cfg.titleOf(item)}`, 'success');
            }
            const onSelect = current.onSelect;
            close();
            if (onSelect) onSelect(item);
        } catch (e) {
            btn.disabled = false;
            btn.textContent = '创建并选择';
            showToast((e && e.message) || '新增失败，请重试', 'error');
        }
    }

    function pick(index) {
        if (!current || !current.items) return;
        const item = current.items[index];
        if (!item) return;
        const onSelect = current.onSelect;
        close();
        if (onSelect) onSelect(item);
    }

    // 把选择结果写回原控件（select 或文本输入），并触发 change
    function applyTo(el, type, item) {
        const cfg = TYPES[type];
        if (el.tagName === 'SELECT') {
            const value = cfg.value(item);
            if (value === undefined || value === null || value === '') return;
            let opt = Array.from(el.options).find(o => String(o.value) === String(value));
            if (!opt) {
                opt = new Option(cfg.optionLabel ? cfg.optionLabel(item) : cfg.label(item), String(value));
                el.add(opt);
            } else if (cfg.optionLabel) {
                opt.textContent = cfg.optionLabel(item);
            }
            const ds = cfg.dataset ? cfg.dataset(item) : {};
            Object.entries(ds).forEach(([k, v]) => {
                if (v !== undefined && v !== null) opt.dataset[k] = String(v);
            });
            el.value = String(value);
            el.dispatchEvent(new Event('change', { bubbles: true }));
        } else {
            el.value = (cfg.textOf ? cfg.textOf(item) : item.name) || '';
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }

    // 给已有控件挂一个放大镜按钮
    function attach(el, type, opts) {
        if (!el || !TYPES[type]) return;
        if (el.dataset.epAttached === '1') return;
        el.dataset.epAttached = '1';
        el.classList.add('ep-has-btn');

        const wrap = document.createElement('div');
        wrap.className = 'ep-field';
        el.parentNode.insertBefore(wrap, el);
        wrap.appendChild(el);

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ep-btn';
        const label = type === 'customer' ? '客户' : type === 'product' ? '商品' : '公司';
        btn.title = `搜索或新增${label}`;
        btn.setAttribute('aria-label', `搜索或新增${label}`);
        btn.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"></circle><path d="M20 20l-4.2-4.2"></path></svg>';
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            open(type, (item) => {
                applyTo(el, type, item);
                if (opts && typeof opts.onSelect === 'function') opts.onSelect(item);
            }, opts);
        });
        wrap.appendChild(btn);
    }

    // 从按钮自身找到同组的 select / input 再打开
    function openFrom(btn, type) {
        const wrap = btn.closest('.ep-field');
        const target = wrap && wrap.querySelector('select, input');
        if (!target) return;
        open(type, (item) => applyTo(target, type, item));
    }

    window.EntityPicker = {
        open,
        close,
        attach,
        openFrom,
        pick,
        prevPage,
        nextPage,
        clearSearch,
        showCreateForm,
        backToList,
        submitCreate,
    };
})();

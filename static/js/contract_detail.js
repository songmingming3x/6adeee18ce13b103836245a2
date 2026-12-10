// ========== 合同详情 ==========

let _contractData = null;

function initContractDetailPage(url) {
    // 支持两种入口：整页加载（模板内联 window._contractDetailId）与 SPA 无刷新跳转（从 URL 解析）
    let contractId = window._contractDetailId;
    if (!contractId && url) {
        const m = String(url).match(/\/contracts\/(\d+)/);
        if (m) contractId = parseInt(m[1]);
    }
    if (!contractId) {
        const m2 = location.pathname.match(/\/contracts\/(\d+)/);
        if (m2) contractId = parseInt(m2[1]);
    }
    if (!contractId) return;
    window._contractDetailId = contractId;
    loadContractDetail(contractId);
}

async function loadContractDetail(id) {
    try {
        const c = await api(`/api/contracts/${id}`);
        _contractData = c;
        renderContractDetail();
    } catch(e) {
    document.getElementById('contract-detail-container').innerHTML = `
            <div class="empty-state" style="padding: 80px;">
                <div class="empty-state-icon">⚠️</div>
                <div class="empty-state-text">合同不存在或已被删除</div>
                <button class="btn btn-primary" style="margin-top: 16px;" onclick="spaNavigate('/contracts')">返回列表</button>
            </div>
        `;
    }
}

function numberToChineseCN(amount) {
    if (typeof numberToChinese === 'function') return numberToChinese(amount);
    const digits = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖'];
    const units = ['', '拾', '佰', '仟', '万', '拾', '佰', '仟', '亿'];
    let num = Math.round((Number(amount) || 0) * 100) / 100;
    if (!num) return '零元整';
    const intPart = Math.floor(num);
    const cents = Math.round((num - intPart) * 100);
    let n = intPart, i = 0, str = '';
    while (n > 0) {
        const d = n % 10;
        str = (d ? digits[d] + units[i] : (str && !str.startsWith('零') ? '零' : '')) + str;
        n = Math.floor(n / 10); i++;
    }
    str = (str || '零').replace(/零+/g, '零').replace(/零$/, '') + '元';
    if (!cents) return str + '整';
    const j = Math.floor(cents / 10), f = cents % 10;
    return str + (j ? digits[j] + '角' : '零') + (f ? digits[f] + '分' : '整');
}

function renderContractDetail() {
    const c = _contractData;
    const cust = c.customer || {};
    const status = c.status_info || {label: c.status, icon: '📝', color: '#666'};
    const start = c.start_date ? c.start_date.substring(0, 10) : '-';
    const end = c.end_date ? c.end_date.substring(0, 10) : '-';
    const signed = c.signed_date ? c.signed_date.substring(0, 10) : '-';

    // 是否可生成订单 + 到期提醒
    const canGenerateOrder = ['signed', 'executing'].includes(c.status);
    let expireBanner = '';
    if (canGenerateOrder && c.end_date) {
        const endDate = new Date(c.end_date);
        const daysLeft = Math.ceil((endDate - new Date()) / 86400000);
        if (daysLeft < 0) {
            expireBanner = `<div class="notice-bar notice-danger">⚠️ 该合同已于 ${end} 到期，请及时续签或归档。</div>`;
        } else if (daysLeft <= 30) {
            expireBanner = `<div class="notice-bar notice-warning">⏰ 该合同还有 <strong>${daysLeft}</strong> 天到期（${end}），建议提前续签。</div>`;
        }
    }

    let itemsHtml = '';
    if (c.items && c.items.length > 0) {
        itemsHtml = c.items.map((item) => `
            <tr>
                <td>${escapeHtml(item.name || '')}</td>
                <td style="text-align: center;">${item.quantity || 0}</td>
                <td>${escapeHtml(item.spec || '')}</td>
                <td style="text-align: right;">¥${formatMoney(item.price)}</td>
                <td style="text-align: right; font-weight: 600;">¥${formatMoney(item.subtotal)}</td>
                <td style="color: var(--text-tertiary);">${escapeHtml(item.note || '')}</td>
            </tr>
        `).join('');
    } else {
        itemsHtml = `<tr><td colspan="6" style="text-align: center; padding: 30px; color: var(--text-tertiary);">暂无商品明细</td></tr>`;
    }

    // 关联订单
    let ordersHtml = '';
    if (c.orders && c.orders.length > 0) {
        ordersHtml = c.orders.map(o => {
            const s = o.status_info || {label: o.status, icon: '📝', color: '#666'};
            return `
            <div class="order-card" onclick="spaNavigate('/orders/${o.id}')" style="padding: 12px; border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 8px; cursor: pointer;">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <span style="font-family: var(--font-mono); color: var(--text-primary); font-size: 13px;">${o.order_no}</span>
                    <span style="font-size: 12px; color: ${s.color};">${s.icon} ${s.label}</span>
                </div>
                <div style="margin-top: 4px; font-size: 13px;">
                    <span style="color: var(--red-ink); font-weight: 600;">¥${formatMoney(o.total_amount)}</span>
                    <span style="color: var(--text-tertiary); margin-left: 12px;">${o.item_count || 0} 件商品</span>
                </div>
            </div>
            `;
        }).join('');
    } else {
        ordersHtml = '<div style="color: var(--text-tertiary); font-size: 13px; padding: 20px; text-align: center;">暂无关联订单</div>';
    }

        // 合同条款（与新建表单的九条一一对应）
    const _t = c.terms || {};
    const _disputeMap = {
        negotiate: '双方协商解决或按相关合同法依法解决。',
        litigation_a: '双方协商解决；协商不成的，任何一方均可向甲方所在地人民法院提起诉讼。',
        litigation_b: '双方协商解决；协商不成的，任何一方均可向乙方所在地人民法院提起诉讼。',
        arbitration: '双方协商解决；协商不成的，提交双方约定的仲裁委员会仲裁。',
    };
    const _cnDigit = (n) => {
        const d = '零一二三四五六七八九';
        n = Number(n);
        if (!Number.isFinite(n)) return n;
        if (!Number.isInteger(n)) return n;
        if (n < 10) return d[n];
        if (n < 20) return '十' + (d[n % 10] || '');
        if (n < 100) return d[Math.floor(n / 10)] + '十' + (d[n % 10] || '');
        return n;
    };
    const _rate = _t.penalty_rate != null ? _t.penalty_rate : 5;
    const _supply = (_t.supply_days != null || _t.penalty_rate != null)
        ? `款到后 ${_t.supply_days != null ? _t.supply_days : 5} 日内将货物发出，到货时间以物流运输时间为准；`
          + `乙方逾期交货的，每逾期一天，应按合同总金额的万分之${_cnDigit(_rate)}向甲方支付违约金；`
          + '因物流运输导致的延期到货，乙方不承担违约责任。'
        : '';
    const _period = (c.start_date && c.end_date)
        ? `本合同有效期自 ${c.start_date} 至 ${c.end_date} 止。`
        : '';
    const _clauses = [
        ['一、订购产品', '详见上方商品明细表。'],
        ['二、质量标准', _t.quality],
        ['三、交（提）货地点', _t.delivery],
        ['四、结算方式', _t.settlement],
        ['五、供货时间', _supply],
        ['六、担保', _t.guarantee],
        ['七、解决合同纠纷的方式', _disputeMap[_t.dispute] || ''],
        ['八、合同有效期', _period],
        ['九、合同生效条件', _t.effective],
    ].filter(pair => pair[1]);
    const termsHtml = _clauses.length ? `
                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">合同条款</div>
                    <div class="contract-clauses">
                        ${_clauses.map(([title, body]) => `
                            <div class="clause-block">
                                <div class="clause-title">${escapeHtml(title)}</div>
                                <div class="clause-body">${escapeHtml(body)}</div>
                            </div>
                        `).join('')}
                    </div>
                </div>` : '';

    document.getElementById('contract-detail-container').innerHTML = `
        <div class="page-header">
            <div>
                <button class="btn btn-ghost btn-sm" onclick="spaNavigate('/contracts')" style="margin-bottom: 8px;">← 返回列表</button>
                <h1 class="page-title" style="font-size: 24px;">${escapeHtml(c.title)}</h1>
                <p class="page-subtitle">
                    合同编号：<span style="font-family: var(--font-mono); color: var(--text-primary);">${c.contract_no}</span>
                    &nbsp;·&nbsp;
                    <span style="color: ${status.color};">${status.icon} ${status.label}</span>
                </p>
            </div>
            <div style="display: flex; gap: 8px;">
                ${canGenerateOrder ? `<button class="btn btn-secondary" onclick="generateOrderFromContract(${c.id})">🧾 生成订单</button>` : ''}
                <button class="btn btn-secondary" onclick="exportContract(${c.id})">📄 导出Word</button>
                <button class="btn btn-primary" onclick="editContractFromDetail(${c.id})">✏️ 编辑</button>
            </div>
        </div>

        ${expireBanner}

        <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 16px;">
            <!-- 左侧：基本信息 + 商品明细 -->
            <div>
                <!-- 甲乙双方信息 -->
                <div class="card">
                    <div class="card-title">合同双方</div>
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px;">
                        <div>
                            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 4px;">甲方（需方）</div>
                            <div style="font-size: 16px; font-weight: 600; margin-bottom: 6px;">${escapeHtml(c.party_a_company || cust.name || '')}</div>
                            <div style="font-size: 13px; color: var(--text-secondary);">📞 ${escapeHtml(c.party_a_phone || cust.phone || '-')}</div>
                            ${c.party_a_tax_no ? `<div style="font-size: 12px; color: var(--text-tertiary); margin-top: 4px;">统一社会信用代码：${escapeHtml(c.party_a_tax_no)}</div>` : ''}
                            ${c.party_a_address ? `<div style="font-size: 12px; color: var(--text-tertiary); margin-top: 2px;">地址：${escapeHtml(c.party_a_address)}</div>` : ''}
                            <div style="font-size: 12px; color: var(--text-tertiary); margin-top: 4px;">签约人：${escapeHtml(c.party_a_signatory || '-')}</div>
                        </div>
                        <div>
                            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 4px;">乙方（供方）</div>
                            <div style="font-size: 16px; font-weight: 600; margin-bottom: 6px;">${escapeHtml(c.party_b_name || '本公司')}</div>
                            <div style="font-size: 13px; color: var(--text-secondary);">📞 ${escapeHtml(c.party_b_phone || '-')}</div>
                            ${c.party_b_tax_no ? `<div style="font-size: 12px; color: var(--text-tertiary); margin-top: 4px;">统一社会信用代码：${escapeHtml(c.party_b_tax_no)}</div>` : ''}
                            ${c.party_b_bank ? `<div style="font-size: 12px; color: var(--text-tertiary); margin-top: 2px;">${escapeHtml(c.party_b_bank)} ${escapeHtml(c.party_b_account || '')}</div>` : ''}
                            <div style="font-size: 12px; color: var(--text-tertiary); margin-top: 4px;">签约人：${escapeHtml(c.party_b_signatory || '-')}</div>
                        </div>
                    </div>
                </div>

                <!-- 商品明细 -->
                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">商品明细</div>
                    <div class="table-responsive">
                        <table class="data-table">
                            <thead>
                                <tr>
                                    <th>产品名称</th>
                                    <th style="text-align: center;">数量</th>
                                    <th>规格</th>
                                    <th style="text-align: right;">单价</th>
                                    <th style="text-align: right;">金额</th>
                                    <th>备注</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${itemsHtml}
                            </tbody>
                            <tfoot>
                                <tr>
                                    <td colspan="4" style="text-align: right; font-weight: 600;">合计金额：</td>
                                    <td style="text-align: right; font-size: 18px; font-weight: 700; color: var(--text-primary);">¥${formatMoney(c.total_amount)}</td>
                                    <td style="font-size: 13px; color: var(--text-secondary);">人民币（大写）：${numberToChineseCN(c.total_amount)}</td>
                                </tr>
                            </tfoot>
                        </table>
                    </div>
                </div>

                <!-- 合同条款（按「订购合同」模板九条顺序） -->
                ${termsHtml}

                <!-- 补充条款 -->
                ${c.notes ? `
                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">补充条款</div>
                    <div style="white-space: pre-wrap; font-size: 14px; line-height: 1.8; color: var(--text-primary);">${escapeHtml(c.notes)}</div>
                </div>
                ` : ''}
            </div>

            <!-- 右侧：信息栏 -->
            <div>
                <div class="card">
                    <div class="card-title">合同信息</div>
                    <div class="info-item">
                        <span class="info-label">合同编号</span>
                        <span class="info-value" style="font-family: var(--font-mono); color: var(--text-primary);">${c.contract_no}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">合同状态</span>
                        <span style="color: ${status.color};">${status.icon} ${status.label}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">开始日期</span>
                        <span class="info-value">${start}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">结束日期</span>
                        <span class="info-value">${end}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">签署日期</span>
                        <span class="info-value">${signed}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">归属销售</span>
                        <span class="info-value">${c.owner_name ? escapeHtml(c.owner_name) : '未分配'}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">合同金额</span>
                        <span class="info-value" style="color: var(--red-ink); font-size: 18px; font-weight: 700;">¥${formatMoney(c.total_amount)}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">商品项数</span>
                        <span class="info-value">${c.item_count || 0} 项</span>
                    </div>
                </div>

                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">💰 回款进度</div>
                    ${renderPaymentSummary(c)}
                </div>

                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">📎 附件 (${(c.attachments || []).length})</div>
                    <div class="attachment-list">
                        ${(c.attachments || []).map(a => `
                            <div class="attachment-item">
                                <div class="attachment-info">
                                    <span class="attachment-name" title="${escapeHtml(a.filename)}">${escapeHtml(a.filename)}</span>
                                    <span class="attachment-meta">${a.size_text} · ${String(a.uploaded_at || '').substring(0, 10)}</span>
                                </div>
                                <div class="attachment-actions">
                                    <button class="btn btn-xs" onclick="downloadAttachment(${a.id})">下载</button>
                                    <button class="btn btn-xs btn-danger" onclick="deleteAttachment(${a.id}, '${escapeHtml(a.filename).replace(/'/g, '')}')">删除</button>
                                </div>
                            </div>
                        `).join('') || '<div class="attachment-empty">还没有附件，可上传合同扫描件 / 补充协议</div>'}
                    </div>
                    <input type="file" id="attachment-input" class="hidden" onchange="uploadAttachment(this)">
                    <button class="btn btn-sm" style="margin-top: 10px;" onclick="document.getElementById('attachment-input').click()">＋ 上传附件</button>
                </div>

                <div class="card" style="margin-top: 16px;">
                    <div class="card-title">关联订单 (${(c.orders || []).length})</div>
                    ${ordersHtml}
                </div>
            </div>
        </div>
    `;
}

function renderPaymentSummary(c) {
    const p = c.payment_summary || {};
    const pct = p.progress || 0;
    return `
        <div class="payment-summary" style="grid-template-columns: repeat(2, 1fr);">
            <div><span>合同金额</span><strong>¥${formatMoney(p.contract_total)}</strong></div>
            <div><span>已回款</span><strong style="color: var(--text-primary);">¥${formatMoney(p.received)}</strong></div>
            <div><span>未回款</span><strong style="color: ${p.receivable > 0 ? '#8A6D00' : 'var(--text-muted)'};">¥${formatMoney(p.receivable)}</strong></div>
            <div><span>订单数</span><strong>${p.order_count || 0} 单</strong></div>
        </div>
        <div class="payment-bar" style="margin: 10px 0 6px;"><div style="width: ${pct}%; background: var(--neon-green);"></div></div>
        <div class="payment-meta" style="margin: 0;">
            <span>回款进度 ${pct}%</span>
            ${p.overdue > 0 ? `<span style="color: var(--red-ink);">逾期 ¥${formatMoney(p.overdue)}</span>` : '<span>无逾期</span>'}
        </div>
    `;
}

function downloadAttachment(id) {
    window.open(`/api/contracts/attachments/${id}/download`, '_blank');
}

function uploadAttachment(input) {
    const file = input.files && input.files[0];
    if (!file) return;
    if (file.size > 20 * 1024 * 1024) {
        showToast('文件超过 20MB', 'error');
        input.value = '';
        return;
    }
    const form = new FormData();
    form.append('file', file);
    const cid = _contractData ? _contractData.id : window._contractDetailId;
    showToast('上传中...', 'info');
    fetch(`/api/contracts/${cid}/attachments`, { method: 'POST', body: form, headers: operatorHeaders() })
        .then(async res => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || '上传失败');
            showToast('附件已上传', 'success');
            input.value = '';
            loadContractDetail(cid);
        })
        .catch(err => {
            showToast(err.message || '上传失败', 'error');
            input.value = '';
        });
}

function deleteAttachment(id, name) {
    if (!confirm(`删除附件「${name}」？`)) return;
    api(`/api/contracts/attachments/${id}`, { method: 'DELETE' })
        .then(() => {
            showToast('附件已删除', 'success');
            const cid = _contractData ? _contractData.id : window._contractDetailId;
            loadContractDetail(cid);
        })
        .catch(() => {});
}

function editContractFromDetail(id) {
    // 复用列表页的编辑函数
    if (window.editContract) {
        window.editContract(id);
    }
}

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

document.addEventListener('DOMContentLoaded', initContractDetailPage);
window.initContractDetailPage = initContractDetailPage;
window.downloadAttachment = downloadAttachment;
window.uploadAttachment = uploadAttachment;
window.deleteAttachment = deleteAttachment;
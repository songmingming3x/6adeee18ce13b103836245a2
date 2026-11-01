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
        itemsHtml = c.items.map((item, idx) => `
            <tr>
                <td>${idx + 1}</td>
                <td>${escapeHtml(item.name || '')}</td>
                <td>${escapeHtml(item.spec || '')}</td>
                <td style="text-align: center;">${item.quantity || 0}</td>
                <td style="text-align: right;">¥${formatMoney(item.price)}</td>
                <td style="text-align: right; font-weight: 600;">¥${formatMoney(item.subtotal)}</td>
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
                    <span style="font-family: var(--font-mono); color: var(--neon-cyan); font-size: 13px;">${o.order_no}</span>
                    <span style="font-size: 12px; color: ${s.color};">${s.icon} ${s.label}</span>
                </div>
                <div style="margin-top: 4px; font-size: 13px;">
                    <span style="color: var(--neon-pink); font-weight: 600;">¥${formatMoney(o.total_amount)}</span>
                    <span style="color: var(--text-tertiary); margin-left: 12px;">${o.item_count || 0} 件商品</span>
                </div>
            </div>
            `;
        }).join('');
    } else {
        ordersHtml = '<div style="color: var(--text-tertiary); font-size: 13px; padding: 20px; text-align: center;">暂无关联订单</div>';
    }

    document.getElementById('contract-detail-container').innerHTML = `
        <div class="page-header">
            <div>
                <button class="btn btn-ghost btn-sm" onclick="spaNavigate('/contracts')" style="margin-bottom: 8px;">← 返回列表</button>
                <h1 class="page-title" style="font-size: 24px;">${escapeHtml(c.title)}</h1>
                <p class="page-subtitle">
                    合同编号：<span style="font-family: var(--font-mono); color: var(--neon-cyan);">${c.contract_no}</span>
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
                            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 4px;">甲方（买方）</div>
                            <div style="font-size: 16px; font-weight: 600; margin-bottom: 6px;">${escapeHtml(cust.name || '')}</div>
                            <div style="font-size: 13px; color: var(--text-secondary);">📞 ${escapeHtml(cust.phone || '-')}</div>
                            <div style="font-size: 12px; color: var(--text-tertiary); margin-top: 4px;">签约人：${escapeHtml(c.party_a_signatory || '-')}</div>
                        </div>
                        <div>
                            <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 4px;">乙方（卖方）</div>
                            <div style="font-size: 16px; font-weight: 600; margin-bottom: 6px;">${escapeHtml(c.party_b_name || '本公司')}</div>
                            <div style="font-size: 13px; color: var(--text-secondary);">📞 ${escapeHtml(c.party_b_phone || '-')}</div>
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
                                    <th>序号</th>
                                    <th>产品名称</th>
                                    <th>规格</th>
                                    <th style="text-align: center;">数量</th>
                                    <th style="text-align: right;">单价</th>
                                    <th style="text-align: right;">小计</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${itemsHtml}
                            </tbody>
                            <tfoot>
                                <tr>
                                    <td colspan="5" style="text-align: right; font-weight: 600;">合计金额：</td>
                                    <td style="text-align: right; font-size: 18px; font-weight: 700; color: var(--neon-pink);">¥${formatMoney(c.total_amount)}</td>
                                </tr>
                            </tfoot>
                        </table>
                    </div>
                </div>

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
                        <span class="info-value" style="font-family: var(--font-mono); color: var(--neon-cyan);">${c.contract_no}</span>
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
                        <span class="info-value" style="color: var(--neon-pink); font-size: 18px; font-weight: 700;">¥${formatMoney(c.total_amount)}</span>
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
            <div><span>已回款</span><strong style="color: var(--neon-green);">¥${formatMoney(p.received)}</strong></div>
            <div><span>未回款</span><strong style="color: ${p.receivable > 0 ? 'var(--neon-yellow)' : 'var(--text-muted)'};">¥${formatMoney(p.receivable)}</strong></div>
            <div><span>订单数</span><strong>${p.order_count || 0} 单</strong></div>
        </div>
        <div class="payment-bar" style="margin: 10px 0 6px;"><div style="width: ${pct}%; background: var(--neon-green);"></div></div>
        <div class="payment-meta" style="margin: 0;">
            <span>回款进度 ${pct}%</span>
            ${p.overdue > 0 ? `<span style="color: var(--neon-pink);">逾期 ¥${formatMoney(p.overdue)}</span>` : '<span>无逾期</span>'}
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
    fetch(`/api/contracts/${cid}/attachments`, { method: 'POST', body: form })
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
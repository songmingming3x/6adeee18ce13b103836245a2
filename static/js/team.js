// ========== 团队 / 员工 / 薪酬 ==========

let _employees = [];
let _positions = [];
let _editingEmployeeId = null;
let _teamMeta = null;
let _currentMonth = '';

function initTeamPage() {
    const now = new Date();
    const pad = n => String(n).padStart(2, '0');
    _currentMonth = `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
    const input = document.getElementById('payroll-month');
    if (input && !input.value) input.value = _currentMonth;

    loadTeamMeta().then(() => {
        loadTeam();
        loadPayroll();
        loadApprovals();
    });
}

async function loadTeamMeta() {
    if (_teamMeta) return _teamMeta;
    try {
        _teamMeta = await api('/api/employees/positions');
        _positions = _teamMeta.positions || [];
        const sel = document.getElementById('emp-position');
        if (sel) {
            sel.innerHTML = _positions.map(p => `<option value="${p.key}">${p.icon} ${p.label}</option>`).join('');
        }
        return _teamMeta;
    } catch (e) {
        return null;
    }
}

function fmtMoney(n) {
    return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function compactMoney(n) {
    const num = Number(n || 0);
    if (num >= 10000) return (num / 10000).toFixed(1) + ' 万';
    return Number(num).toLocaleString('zh-CN', { maximumFractionDigits: 0 });
}

function setText(id, v) {
    const el = document.getElementById(id);
    if (el) el.textContent = v;
}

// ---------- 团队概况 + 员工 ----------

async function loadTeam(month) {
    const m = month || document.getElementById('payroll-month')?.value || _currentMonth;
    let data;
    try {
        data = await api(`/api/team/overview?month=${m}`);
    } catch (e) {
        return;
    }
    _employees = data.employees || [];
    const t = data.totals || {};

    setText('team-headcount', _employees.length);
    setText('team-unassigned', `未分配客户 ${data.unassigned_customers || 0}`);
    setText('team-signed', `¥${compactMoney(t.signed)}`);
    setText('team-month-label', `${data.month} 签约`);
    setText('team-received', `¥${compactMoney(t.received)}`);
    setText('team-receivable', `应收 ¥${compactMoney(t.receivable)}`);
    setText('team-approvals', data.pending_approvals || 0);
    setText('team-commission', `本月提成合计 ¥${fmtMoney(t.commission)}`);

    renderEmployees();
}

function renderEmployees() {
    const grid = document.getElementById('employee-grid');
    if (!grid) return;
    if (!_employees.length) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">👥</div>
                <div class="empty-state-text">还没有员工，点右上角「添加员工」开始</div>
            </div>`;
        return;
    }

    grid.innerHTML = _employees.map(e => {
        const pos = e.position_info || { icon: '👤', label: e.position, color: '#00f0ff' };
        const m = e.metrics || {};
        return `
        <div class="employee-card" style="--pos-color: ${pos.color};" onclick="openEmployeeModal(${e.id})">
            <div class="employee-card-top">
                <span class="employee-avatar" style="background: ${pos.color}18; color: ${pos.color};">${(e.name || '?').charAt(0)}</span>
                <div class="employee-name-block">
                    <div class="employee-name">${escapeHtml(e.name)}</div>
                    <div class="employee-pos">${pos.icon} ${pos.label}</div>
                </div>
                <span class="employee-rate">${e.commission_rate || 0}%</span>
            </div>
            <div class="employee-metrics">
                <div><span>本月回款</span><strong style="color: var(--neon-green);">¥${compactMoney(m.received_amount)}</strong></div>
                <div><span>本月签约</span><strong>¥${compactMoney(m.signed_amount)}</strong></div>
                <div><span>本月提成</span><strong style="color: var(--neon-yellow);">¥${fmtMoney(m.commission)}</strong></div>
                <div><span>名下客户</span><strong>${m.customer_count || 0}</strong></div>
            </div>
            <div class="employee-foot">
                <span>底薪 ¥${compactMoney(e.base_salary)}</span>
                <span style="color: ${(m.overdue || 0) > 0 ? 'var(--neon-pink)' : 'var(--text-muted)'};">
                    逾期 ¥${compactMoney(m.overdue)}
                </span>
            </div>
        </div>`;
    }).join('');
}

// ---------- 员工弹窗 ----------

async function openEmployeeModal(id) {
    await loadTeamMeta();
    _editingEmployeeId = id || null;
    const isEdit = !!id;
    document.getElementById('employee-modal-title').textContent = isEdit ? '✏️ 编辑员工' : '＋ 添加员工';

    let e = { name: '', phone: '', position: 'sales', base_salary: 0, commission_rate: 6, bonus: 0, status: 'active', notes: '', hire_date: null };
    if (isEdit) {
        e = _employees.find(x => x.id === id) || e;
    }
    document.getElementById('emp-name').value = e.name || '';
    document.getElementById('emp-phone').value = e.phone || '';
    document.getElementById('emp-position').value = e.position || 'sales';
    document.getElementById('emp-base').value = e.base_salary || 0;
    document.getElementById('emp-rate').value = e.commission_rate !== undefined ? e.commission_rate : 6;
    document.getElementById('emp-bonus').value = e.bonus || 0;
    document.getElementById('emp-status').value = e.status || 'active';
    document.getElementById('emp-notes').value = e.notes || '';
    document.getElementById('emp-hire-date').value = e.hire_date ? String(e.hire_date).substring(0, 10) : '';

    document.getElementById('emp-submit-btn').textContent = isEdit ? '保存修改' : '保存';
    document.getElementById('employee-modal').classList.remove('hidden');
}

function closeEmployeeModal() {
    document.getElementById('employee-modal').classList.add('hidden');
}

function onPositionChange() {
    const pos = document.getElementById('emp-position').value;
    const meta = _positions.find(p => p.key === pos);
    if (meta && !document.getElementById('emp-rate').value) {
        document.getElementById('emp-rate').value = meta.default_commission || 0;
    }
}

async function saveEmployee() {
    const name = document.getElementById('emp-name').value.trim();
    if (!name) { showToast('请填写员工姓名', 'error'); return; }

    const body = {
        name,
        phone: document.getElementById('emp-phone').value.trim(),
        position: document.getElementById('emp-position').value,
        base_salary: parseFloat(document.getElementById('emp-base').value || 0) || 0,
        commission_rate: parseFloat(document.getElementById('emp-rate').value || 0) || 0,
        bonus: parseFloat(document.getElementById('emp-bonus').value || 0) || 0,
        hire_date: document.getElementById('emp-hire-date').value || null,
        status: document.getElementById('emp-status').value,
        notes: document.getElementById('emp-notes').value.trim(),
    };

    const btn = document.getElementById('emp-submit-btn');
    btn.disabled = true;
    try {
        if (_editingEmployeeId) {
            await api(`/api/employees/${_editingEmployeeId}`, { method: 'PUT', body });
            showToast('员工信息已更新', 'success');
        } else {
            await api('/api/employees', { method: 'POST', body });
            showToast('员工已添加', 'success');
        }
        closeEmployeeModal();
        loadTeam();
        loadPayroll();
    } catch (e) {
    } finally {
        btn.disabled = false;
    }
}

// ---------- 工资单 ----------

async function loadPayroll() {
    const month = document.getElementById('payroll-month')?.value || _currentMonth;
    const tbody = document.getElementById('payroll-body');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color: var(--text-muted);">加载中...</td></tr>';

    let data;
    try {
        data = await api(`/api/payroll?month=${month}`);
    } catch (e) {
        return;
    }

    if (!data.rows.length) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color: var(--text-muted);">还没有员工</td></tr>';
        setText('payroll-total', '');
        return;
    }

    tbody.innerHTML = data.rows.map(r => `
        <tr>
            <td>${escapeHtml(r.employee.name)}</td>
            <td>${r.employee.position_info.icon} ${r.employee.position_info.label}</td>
            <td>¥${fmtMoney(r.base_salary)}</td>
            <td>¥${fmtMoney(r.metrics.received_amount)}</td>
            <td style="color: var(--neon-yellow);">¥${fmtMoney(r.commission)}</td>
            <td>¥${fmtMoney(r.bonus)}</td>
            <td style="color: var(--neon-green); font-weight: 600;">¥${fmtMoney(r.total)}</td>
        </tr>
    `).join('');

    const el = document.getElementById('payroll-total');
    if (el) el.innerHTML = `共 ${data.headcount} 人 · 应发合计 <strong style="color: var(--neon-green);">¥${fmtMoney(data.total)}</strong>`;
    loadTeam(month);
}

function exportPayroll() {
    const month = document.getElementById('payroll-month')?.value || _currentMonth;
    window.location.href = `/api/payroll/export?month=${month}`;
    showToast('工资单开始下载', 'success');
}

// ---------- 折扣审批 ----------

async function loadApprovals() {
    const box = document.getElementById('approval-list');
    if (!box) return;
    let data;
    try {
        data = await api('/api/approvals?status=pending');
    } catch (e) {
        return;
    }
    const items = data.approvals || [];
    setText('team-approvals', data.pending || 0);

    if (!items.length) {
        box.innerHTML = '<div style="padding: 20px; text-align: center; color: var(--text-muted); font-size: 12px;">没有待审批的折扣 👍</div>';
        return;
    }

    box.innerHTML = items.map(a => `
        <div class="approval-item">
            <div class="approval-main">
                <div class="approval-title">${escapeHtml(a.order_no || '')} · ${escapeHtml(a.customer_name || '')}</div>
                <div class="approval-sub">
                    折扣 ${a.discount_rate}% · ¥${fmtMoney(a.original_amount)} → ¥${fmtMoney(a.final_amount)}
                    ${a.employee_name ? ' · ' + escapeHtml(a.employee_name) : ''}
                </div>
            </div>
            <div class="approval-actions">
                <button class="btn btn-xs btn-primary" onclick="decideApproval(${a.id}, 'approved')">通过</button>
                <button class="btn btn-xs btn-danger" onclick="decideApproval(${a.id}, 'rejected')">驳回</button>
            </div>
        </div>
    `).join('');
}

async function decideApproval(id, status) {
    try {
        await api(`/api/approvals/${id}/decide`, { method: 'POST', body: { status, decided_by: '老板' } });
        showToast(status === 'approved' ? '已通过' : '已驳回', 'success');
        loadApprovals();
        loadTeam();
    } catch (e) {}
}

window.initTeamPage = initTeamPage;
window.openEmployeeModal = openEmployeeModal;
window.closeEmployeeModal = closeEmployeeModal;
window.onPositionChange = onPositionChange;
window.saveEmployee = saveEmployee;
window.loadPayroll = loadPayroll;
window.exportPayroll = exportPayroll;
window.decideApproval = decideApproval;

document.addEventListener('DOMContentLoaded', initTeamPage);

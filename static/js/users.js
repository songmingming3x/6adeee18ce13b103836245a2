(function () {
// ========== 用户管理页面 ==========

const ROLE_COLORS = {
    admin: '#C8102E',
    manager: '#0A84FF',
    staff: '#1B7F3B',
    viewer: '#5B6470',
};

let userState = { users: [], roles: [], statuses: [], currentUserId: null };

function initUsersPage() {
    loadUsers();
}

async function loadUsers() {
    const tbody = document.getElementById('users-tbody');
    if (!tbody) return;
    try {
        const data = await api('/api/users');
        userState.users = data.users || [];
        userState.roles = data.roles || [];
        userState.statuses = data.statuses || [];
        userState.currentUserId = data.current_user_id;
        renderUsers();
        renderRoleDesc();
    } catch (e) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:40px;color:var(--text-muted);">加载失败</td></tr>';
    }
}

function renderRoleDesc() {
    const el = document.getElementById('role-desc');
    if (!el) return;
    el.innerHTML = userState.roles.map(r =>
        `<span style="display:inline-block;margin-right:22px;">
            <span class="tag tag-sm" style="--tag-color:${ROLE_COLORS[r.key] || '#5B6470'};">${escapeHtml(r.label)}</span>
            <span style="margin-left:6px;">${escapeHtml(r.desc || '')}</span>
        </span>`
    ).join('');
}

function renderUsers() {
    const tbody = document.getElementById('users-tbody');
    if (!tbody) return;
    if (!userState.users.length) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:40px;color:var(--text-muted);">暂无账号</td></tr>';
        return;
    }

    tbody.innerHTML = userState.users.map(u => {
        const isSelf = u.id === userState.currentUserId;
        const role = u.role_info || {};
        const active = u.status === 'active';
        return `<tr>
            <td><strong>${escapeHtml(u.username)}</strong>${isSelf ? ' <span style="font-size:11px;color:var(--text-muted);">(当前账号)</span>' : ''}</td>
            <td>${escapeHtml(u.display_name || '-')}</td>
            <td><span class="tag tag-sm" style="--tag-color:${ROLE_COLORS[u.role] || '#5B6470'};">${escapeHtml(role.label || u.role)}</span></td>
            <td><span style="color:${active ? '#1B7F3B' : '#8a8a8e'};">${active ? '● 启用' : '○ 停用'}</span></td>
            <td>${u.last_login_at ? formatDate(u.last_login_at) : '-'}</td>
            <td>${u.created_at ? formatDate(u.created_at) : '-'}</td>
            <td style="text-align:right;white-space:nowrap;">
                <button class="btn btn-sm" onclick="openUserModal(${u.id})">编辑</button>
                <button class="btn btn-sm" onclick="openResetPasswordModal(${u.id})">重置密码</button>
                ${isSelf ? '' : `
                <button class="btn btn-sm" onclick="toggleUserStatus(${u.id})">${active ? '停用' : '启用'}</button>
                <button class="btn btn-sm" style="color:#D70015;" onclick="confirmDeleteUser(${u.id})">删除</button>`}
            </td>
        </tr>`;
    }).join('');
}

function buildRoleOptions(selected) {
    return userState.roles.map(r =>
        `<option value="${r.key}" ${r.key === selected ? 'selected' : ''}>${escapeHtml(r.label)}</option>`
    ).join('');
}

function buildStatusOptions(selected) {
    return userState.statuses.map(s =>
        `<option value="${s.key}" ${s.key === selected ? 'selected' : ''}>${escapeHtml(s.label)}</option>`
    ).join('');
}

function openUserModal(userId) {
    const user = userId ? userState.users.find(u => u.id === userId) : null;
    const isEdit = !!user;
    const body = `
        <div class="form-group">
            <label>用户名</label>
            <input class="form-input" id="user-username" value="${isEdit ? escapeHtml(user.username) : ''}"
                   placeholder="2-30 位字母、数字、下划线" ${isEdit ? 'disabled' : ''}>
        </div>
        <div class="form-group">
            <label>姓名</label>
            <input class="form-input" id="user-display-name" value="${isEdit ? escapeHtml(user.display_name || '') : ''}"
                   placeholder="显示在操作记录中的姓名">
        </div>
        ${isEdit ? '' : `
        <div class="form-group">
            <label>初始密码</label>
            <input class="form-input" id="user-password" type="password" placeholder="至少 6 位">
        </div>`}
        <div class="form-group">
            <label>角色</label>
            <select class="form-select" id="user-role">${buildRoleOptions(isEdit ? user.role : 'staff')}</select>
        </div>
        <div class="form-group">
            <label>状态</label>
            <select class="form-select" id="user-status">${buildStatusOptions(isEdit ? user.status : 'active')}</select>
        </div>
    `;
    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="submitUser(${isEdit ? user.id : 'null'})">保存</button>
    `;
    openModal(isEdit ? '编辑用户' : '新建用户', body, footer, { width: 460 });
}

async function submitUser(userId) {
    const username = (document.getElementById('user-username').value || '').trim();
    const displayName = (document.getElementById('user-display-name').value || '').trim();
    const role = document.getElementById('user-role').value;
    const status = document.getElementById('user-status').value;

    try {
        if (userId) {
            await api(`/api/users/${userId}`, {
                method: 'PUT',
                body: { display_name: displayName, role, status },
            });
            showToast('用户已更新', 'success');
        } else {
            const password = document.getElementById('user-password').value || '';
            if (username.length < 2) {
                showToast('请输入至少 2 位用户名', 'error');
                return;
            }
            if (password.length < 6) {
                showToast('初始密码至少 6 位', 'error');
                return;
            }
            await api('/api/users', {
                method: 'POST',
                body: { username, password, display_name: displayName, role, status },
            });
            showToast('用户已创建', 'success');
        }
        closeModal();
        loadUsers();
    } catch (e) {
        // api() 已统一提示错误
    }
}

function openResetPasswordModal(userId) {
    const user = userState.users.find(u => u.id === userId);
    if (!user) return;
    const body = `
        <div style="font-size:13px;color:var(--text-secondary);margin-bottom:12px;">
            为账号 <strong>${escapeHtml(user.username)}</strong> 设置新密码
        </div>
        <div class="form-group">
            <label>新密码</label>
            <input class="form-input" id="user-new-password" type="password" placeholder="至少 6 位">
        </div>
    `;
    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="resetUserPassword(${userId})">确认重置</button>
    `;
    openModal('重置密码', body, footer, { width: 420 });
}

async function resetUserPassword(userId) {
    const password = document.getElementById('user-new-password').value || '';
    if (password.length < 6) {
        showToast('密码至少 6 位', 'error');
        return;
    }
    try {
        await api(`/api/users/${userId}/password`, { method: 'POST', body: { password } });
        showToast('密码已重置', 'success');
        closeModal();
    } catch (e) {
        // api() 已统一提示错误
    }
}

async function toggleUserStatus(userId) {
    const user = userState.users.find(u => u.id === userId);
    if (!user) return;
    const next = user.status === 'active' ? 'disabled' : 'active';
    try {
        await api(`/api/users/${userId}`, { method: 'PUT', body: { status: next } });
        showToast(next === 'active' ? '账号已启用' : '账号已停用', 'success');
        loadUsers();
    } catch (e) {
        // api() 已统一提示错误
    }
}

function confirmDeleteUser(userId) {
    const user = userState.users.find(u => u.id === userId);
    if (!user) return;
    const body = `<div style="font-size:14px;line-height:1.8;">确定删除账号 <strong>${escapeHtml(user.username)}</strong> 吗？删除后该账号将无法登录，操作记录仍会保留。</div>`;
    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" style="background:#D70015;border-color:#D70015;" onclick="deleteUser(${userId})">确认删除</button>
    `;
    openModal('删除用户', body, footer, { width: 420 });
}

async function deleteUser(userId) {
    try {
        await api(`/api/users/${userId}`, { method: 'DELETE' });
        showToast('用户已删除', 'success');
        closeModal();
        loadUsers();
    } catch (e) {
        // api() 已统一提示错误
    }
}

window.initUsersPage = initUsersPage;
window.loadUsers = loadUsers;
window.openUserModal = openUserModal;
window.submitUser = submitUser;
window.openResetPasswordModal = openResetPasswordModal;
window.resetUserPassword = resetUserPassword;
window.toggleUserStatus = toggleUserStatus;
window.confirmDeleteUser = confirmDeleteUser;
window.deleteUser = deleteUser;
})();

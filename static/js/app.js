// ========== 通用工具函数 ==========

// HTML 转义
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// 颜色白名单：只接受 #RGB / #RRGGBB 或 rgb()/rgba() 数字形式，非法值回落默认色。
// 标签颜色来自用户输入，直接拼进 style 属性会有注入风险，统一走这里。
function safeColor(color, fallback = '#0071E3') {
    if (typeof color !== 'string') return fallback;
    const c = color.trim();
    if (/^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(c)) return c;
    if (/^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(?:,\s*(?:0|1|0?\.\d+)\s*)?\)$/.test(c)) return c;
    return fallback;
}

// 标签 chip 的统一输出：名称转义 + 颜色白名单
function tagChipHtml(tag, extraClass = 'tag-sm') {
    const name = escapeHtml((tag && tag.name) || '');
    let color = safeColor(tag && tag.color);
    if (/^#[0-9a-fA-F]{3}$/.test(color)) {
        color = '#' + color.slice(1).split('').map(ch => ch + ch).join('');
    }
    const bg = /^#[0-9a-fA-F]{6}$/.test(color) ? color + '20' : 'rgba(59, 130, 246, 0.13)';
    // 浅色毛玻璃主题：胶囊本身用中性底，颜色只落在左侧的小圆点上
    return `<span class="tag ${extraClass}" style="--tag-color: ${color};">${name}</span>`;
}

// 获取姓名首字
function getInitials(name) {
    if (!name) return '?';
    return name.charAt(0);
}

// 根据姓名生成头像颜色
function getAvatarColor(name) {
    if (!name) return '#5B6470';
    const colors = [
        '#D70015', '#f97316', '#B45309', '#84cc16',
        '#1B7F3B', '#14b8a6', '#06b6d4', '#0071E3',
        '#6366f1', '#6D28D9', '#a855f7', '#ec4899',
    ];
    let hash = 0;
    for (let i = 0; i < name.length; i++) {
        hash = name.charCodeAt(i) + ((hash << 5) - hash);
    }
    return colors[Math.abs(hash) % colors.length];
}

// API 请求封装
async function api(url, options = {}) {
    const defaultOptions = {
        headers: {
            'Content-Type': 'application/json',
        },
    };
    const opts = { ...defaultOptions, ...options };
    opts.headers = { ...(opts.headers || {}) };
    if (opts.body && typeof opts.body !== 'string') {
        opts.body = JSON.stringify(opts.body);
    }

    try {
        const res = await fetch(url, opts);
        // 登录失效：跳转登录页并带回跳地址
        if (res.status === 401) {
            const next = encodeURIComponent(location.pathname + location.search);
            window.location.href = '/login?next=' + next;
            throw new Error('登录已失效，请重新登录');
        }
        // 先检查 Content-Type，避免 HTML 页面被当 JSON 解析
        const contentType = res.headers.get('content-type') || '';
        if (!contentType.includes('application/json')) {
            const text = await res.text();
            const errMsg = res.ok ? '响应格式错误' : `请求失败 (${res.status})`;
            throw new Error(errMsg);
        }
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.error || '请求失败');
        }
        return data;
    } catch (err) {
        showToast(err.message, 'error');
        throw err;
    }
}

// SPA 路由跳转（内联 onclick 和代码中均可调用）
function spaNavigate(url) {
    if (window.SpaRouter) {
        window.SpaRouter.navigateTo(url);
    } else {
        window.location.href = url;
    }
}

// Toast 提示
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100%)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 2500);
}

// ========== 登录账号：退出 / 修改密码 ==========

function logoutUser() {
    openModal('退出登录', '<div style="font-size:14px;line-height:1.8;">确定退出当前账号吗？</div>',
        `<button class="btn" onclick="closeModal()">取消</button>
         <button class="btn btn-primary" onclick="doLogout()">退出登录</button>`,
        { width: 400 });
}

async function doLogout() {
    try {
        await fetch('/api/auth/logout', { method: 'POST' });
    } catch (e) {
        // 退出失败也回到登录页
    }
    window.location.href = '/login';
}

function openPasswordModal() {
    const body = `
        <div class="form-group">
            <label>原密码</label>
            <input class="form-input" id="pwd-old" type="password" autocomplete="current-password">
        </div>
        <div class="form-group">
            <label>新密码</label>
            <input class="form-input" id="pwd-new" type="password" placeholder="至少 6 位" autocomplete="new-password">
        </div>
        <div class="form-group">
            <label>确认新密码</label>
            <input class="form-input" id="pwd-confirm" type="password" autocomplete="new-password">
        </div>
    `;
    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="submitPasswordChange()">保存</button>
    `;
    openModal('修改密码', body, footer, { width: 420 });
}

async function submitPasswordChange() {
    const oldPassword = document.getElementById('pwd-old').value || '';
    const newPassword = document.getElementById('pwd-new').value || '';
    const confirmPassword = document.getElementById('pwd-confirm').value || '';
    if (!oldPassword) {
        showToast('请输入原密码', 'error');
        return;
    }
    if (newPassword.length < 6) {
        showToast('新密码至少 6 位', 'error');
        return;
    }
    if (newPassword !== confirmPassword) {
        showToast('两次输入的新密码不一致', 'error');
        return;
    }
    try {
        await api('/api/auth/password', {
            method: 'POST',
            body: { old_password: oldPassword, new_password: newPassword },
        });
        closeModal();
        showToast('密码已修改', 'success');
    } catch (e) {
        // api() 已统一提示错误
    }
}

// 弹窗
function openModal(title, contentHTML, footerHTML = '', options = {}) {
    const modalEl = document.querySelector('#modal-overlay .modal');
    if (modalEl) modalEl.style.maxWidth = options.width ? `${options.width}px` : '';
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = contentHTML + (footerHTML ? `<div class="modal-footer">${footerHTML}</div>` : '');
    document.getElementById('modal-overlay').classList.remove('hidden');
}

function closeModal(event) {
    if (event && event.target !== event.currentTarget) return;
    document.getElementById('modal-overlay').classList.add('hidden');
}

// 生成头像颜色
function getAvatarColor(name) {
    const colors = [
        '#0071E3', '#6D28D9', '#ec4899', '#f97316',
        '#1B7F3B', '#06b6d4', '#6366f1', '#f43f5e',
        '#84cc16', '#B45309'
    ];
    let hash = 0;
    for (let i = 0; i < name.length; i++) {
        hash = name.charCodeAt(i) + ((hash << 5) - hash);
    }
    return colors[Math.abs(hash) % colors.length];
}

// 获取首字母
function getInitials(name) {
    if (!name) return '?';
    const chars = name.trim().split(/\s+/);
    if (chars.length >= 2) {
        return chars[0][0] + chars[1][0];
    }
    return name[0];
}

// 格式化日期
function formatDate(dateStr) {
    if (!dateStr) return '-';
    // 后端统一存北京时间（naive），前端按本地时间直接解析即可
    const d = new Date(dateStr);
    const now = new Date();
    const diff = now - d;

    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + '分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + '小时前';
    if (diff < 604800000) return Math.floor(diff / 86400000) + '天前';

    return d.toLocaleDateString('zh-CN');
}

// 本地时间格式化（不能直接用 toISOString，它按 UTC 输出，北京时间会差 8 小时）
function localDateValue(date = new Date()) {
    const pad = n => String(n).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function localDateTimeValue(date = new Date()) {
    const pad = n => String(n).padStart(2, '0');
    return `${localDateValue(date)}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

// 加载统计数据
async function loadStats() {
    try {
        const stats = await api('/api/stats');
        const elC = document.getElementById('stat-customers');
        const elR = document.getElementById('stat-relationships');
        if (elC) elC.textContent = stats.total_customers;
        if (elR) elR.textContent = stats.total_relationships;
    } catch (e) {
        console.error('加载统计失败', e);
    }
}

// 页面加载时加载统计
document.addEventListener('DOMContentLoaded', () => {
    loadStats();
});

// ESC 关闭弹窗
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closeModal();
    }
});

// ========== 提醒中心 ==========

let _reminderData = null;

function reminderSeenKey() {
    const d = new Date();
    const pad = n => String(n).padStart(2, '0');
    return `crm:reminderSeen:${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function loadReminders(silent) {
    return fetch('/api/reminders')
        .then(res => res.json())
        .then(data => {
            _reminderData = data;
            updateReminderBadge(data);
            if (!silent) renderReminderPanel(data);
            return data;
        })
        .catch(() => null);
}

function updateReminderBadge(data) {
    const badge = document.getElementById('reminder-badge');
    const bell = document.getElementById('reminder-bell');
    if (!badge || !bell) return;
    const total = (data && data.total) || 0;
    if (total > 0) {
        badge.textContent = total > 99 ? '99+' : total;
        badge.classList.remove('hidden');
        bell.classList.add('has-reminder');
    } else {
        badge.classList.add('hidden');
        bell.classList.remove('has-reminder');
    }
}

function renderReminderPanel(data) {
    const body = document.getElementById('reminder-body');
    const totalEl = document.getElementById('reminder-total');
    const timeEl = document.getElementById('reminder-time');
    if (!body) return;

    const groups = ((data && data.groups) || []).filter(g => g.count > 0);
    const total = (data && data.total) || 0;
    if (timeEl) timeEl.textContent = data ? '数据更新于 ' + new Date().toLocaleTimeString('zh-CN') : '';

    if (!groups.length) {
        body.innerHTML = `
            <div style="padding: 40px 20px; text-align: center;">
                <div style="font-size: 40px; margin-bottom: 10px;">🎉</div>
                <div style="color: var(--text-secondary); font-size: 14px;">今天没有需要处理的提醒</div>
                <div style="color: var(--text-muted); font-size: 12px; margin-top: 6px;">逾期应收、今日待办、合同到期都会出现在这里</div>
            </div>
        `;
        return;
    }

    body.innerHTML = `
        <div class="reminder-summary">共 ${total} 项待处理 · 逾期应收 ${(groups.find(g => g.key === 'overdue_payment') || {}).count || 0} 项</div>
    ` + groups.map(g => `
        <div class="reminder-group">
            <div class="reminder-group-head" style="color: ${g.color};">
                <span>${g.icon} ${g.label}</span>
                <span class="reminder-group-count">${g.count} 项</span>
            </div>
            ${g.items.map(item => `
                <div class="reminder-item" onclick="goReminder('${item.link}')">
                    <div class="reminder-item-main">
                        <div class="reminder-item-title">${escapeHtml(item.title)}</div>
                        <div class="reminder-item-sub">${escapeHtml(item.sub)}</div>
                    </div>
                    <span class="reminder-item-arrow">›</span>
                </div>
            `).join('')}
            ${g.count > g.items.length ? `<div class="reminder-more">还有 ${g.count - g.items.length} 项，去列表查看</div>` : ''}
        </div>
    `).join('');
}

function openReminderPanel(auto) {
    document.getElementById('reminder-panel').classList.remove('hidden');
    if (_reminderData) {
        renderReminderPanel(_reminderData);
    } else {
        loadReminders(false);
    }
    try {
        localStorage.setItem(reminderSeenKey(), '1');
    } catch (e) {}
}

function closeReminderPanel() {
    document.getElementById('reminder-panel').classList.add('hidden');
}

function refreshReminders() {
    loadReminders(false);
}

function goReminder(link) {
    closeReminderPanel();
    if (typeof spaNavigate === 'function') {
        spaNavigate(link);
    } else {
        window.location.href = link;
    }
}

// 每天第一次进系统自动弹一次（有内容才弹）
function maybeAutoOpenReminders() {
    loadReminders(true).then(data => {
        if (!data || !data.total) return;
        let seen = null;
        try {
            seen = localStorage.getItem(reminderSeenKey());
        } catch (e) {}
        if (seen) return;
        setTimeout(() => {
            openReminderPanel(true);
        }, 900);
    });
}

document.addEventListener('DOMContentLoaded', () => {
    loadReminders(true);
    maybeAutoOpenReminders();
    // 每分钟刷新角标
    setInterval(() => loadReminders(true), 60000);
});

// ========== 移动端抽屉侧栏 ==========
function toggleSidebar() {
    const sidebar = document.getElementById('app-sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    if (!sidebar) return;
    const willOpen = !sidebar.classList.contains('open');
    sidebar.classList.toggle('open', willOpen);
    if (overlay) overlay.classList.toggle('open', willOpen);
    document.body.style.overflow = willOpen ? 'hidden' : '';
}

function closeSidebar() {
    const sidebar = document.getElementById('app-sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    if (sidebar) sidebar.classList.remove('open');
    if (overlay) overlay.classList.remove('open');
    document.body.style.overflow = '';
}

// 移动端点击任意菜单项后自动收起侧栏
document.addEventListener('click', (e) => {
    if (window.innerWidth > 768) return;
    if (e.target.closest('.sidebar .nav-item')) closeSidebar();
});

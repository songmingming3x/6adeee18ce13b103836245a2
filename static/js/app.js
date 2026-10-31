// ========== 通用工具函数 ==========

// HTML 转义
function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// 获取姓名首字
function getInitials(name) {
    if (!name) return '?';
    return name.charAt(0);
}

// 根据姓名生成头像颜色
function getAvatarColor(name) {
    if (!name) return '#6b7280';
    const colors = [
        '#ef4444', '#f97316', '#f59e0b', '#84cc16',
        '#10b981', '#14b8a6', '#06b6d4', '#3b82f6',
        '#6366f1', '#8b5cf6', '#a855f7', '#ec4899',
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
    if (opts.body && typeof opts.body !== 'string') {
        opts.body = JSON.stringify(opts.body);
    }

    try {
        const res = await fetch(url, opts);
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

// 弹窗
function openModal(title, contentHTML, footerHTML = '') {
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
        '#3b82f6', '#8b5cf6', '#ec4899', '#f97316',
        '#10b981', '#06b6d4', '#6366f1', '#f43f5e',
        '#84cc16', '#f59e0b'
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
    // 如果时间字符串没有时区标记，补上 Z 按 UTC 解析（后端用 datetime.utcnow() 存储）
    let str = dateStr;
    if (!/Z|[+-]\d{2}:?\d{2}$/.test(str)) {
        str += 'Z';
    }
    const d = new Date(str);
    const now = new Date();
    const diff = now - d;

    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + '分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + '小时前';
    if (diff < 604800000) return Math.floor(diff / 86400000) + '天前';

    return d.toLocaleDateString('zh-CN');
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
        closeResetModal();
    }
});

// ========== 系统重置 ==========

function openResetModal() {
    document.getElementById('reset-confirm-input').value = '';
    document.getElementById('reset-confirm-btn').disabled = true;
    document.getElementById('reset-modal').classList.remove('hidden');
    setTimeout(() => document.getElementById('reset-confirm-input').focus(), 100);
}

function closeResetModal() {
    document.getElementById('reset-modal').classList.add('hidden');
}

function checkResetConfirm() {
    const input = document.getElementById('reset-confirm-input').value.trim();
    const btn = document.getElementById('reset-confirm-btn');
    btn.disabled = input !== '重置所有数据';
}

async function confirmReset() {
    const btn = document.getElementById('reset-confirm-btn');
    if (btn.disabled) return;

    const confirmText = document.getElementById('reset-confirm-input').value.trim();
    if (confirmText !== '重置所有数据') {
        showToast('确认文字不正确', 'error');
        return;
    }

    btn.disabled = true;
    btn.textContent = '⏳ 重置中...';

    try {
        await api('/api/system/reset', {
            method: 'POST',
            body: { confirm_text: confirmText }
        });
        showToast('系统已重置，正在刷新...', 'success');
        closeResetModal();
        // 延迟一下再跳转，让用户看到提示
        setTimeout(() => {
            if (window.SpaRouter) { window.SpaRouter.navigateTo('/customers'); } else { window.location.href = '/customers'; }
        }, 1200);
    } catch (err) {
        btn.disabled = false;
        btn.textContent = '🔄 确认重置';
    }
}

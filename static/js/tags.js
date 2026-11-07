(function() {
// ========== 标签管理页面 ==========

let tags = [];
let _tagsInitialized = false;

function initTagsPage() {
    loadTags();
}

async function loadTags() {
    try {
        tags = await api('/api/tags');
        renderTags();
    } catch (e) {
        console.error('加载标签失败', e);
    }
}

function renderTags() {
    const grid = document.getElementById('tag-grid');
    if (!grid) return;
    if (tags.length === 0) {
        grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">🏷️</div>
                <div class="empty-state-text">暂无标签，点击右上角新建第一个</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = tags.map(t => `
        <div class="tag-card">
            <span class="tag" style="background: ${safeColor(t.color)}20; color: ${safeColor(t.color)}; font-size: 14px; padding: 4px 10px;">
                ${escapeHtml(t.name)}
            </span>
            <div class="flex items-center gap-2">
                <span class="tag-count">${t.customer_count} 客户</span>
                <button class="btn btn-icon btn-sm" onclick="openTagModal(${t.id})" title="编辑">✏️</button>
                <button class="btn btn-icon btn-sm" data-name="${escapeHtml(t.name)}"
                        onclick="deleteTag(${t.id}, this.dataset.name)" title="删除" style="color: #ef4444;">🗑️</button>
            </div>
        </div>
    `).join('');
}

function openTagModal(tagId = null) {
    const isEdit = !!tagId;
    const tag = isEdit ? tags.find(t => t.id === tagId) : null;

    const content = `
        <div class="form-group">
            <label class="form-label">标签名称 *</label>
            <input type="text" class="form-input" id="tag-name" value="${tag ? escapeHtml(tag.name) : ''}" placeholder="例如：重要客户">
        </div>
        <div class="form-group">
            <label class="form-label">标签颜色</label>
            <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                ${['#ef4444', '#f97316', '#f59e0b', '#84cc16', '#10b981', '#06b6d4', '#3b82f6', '#6366f1', '#8b5cf6', '#ec4899'].map(color => `
                    <button type="button" class="color-btn" data-color="${color}"
                            style="width: 28px; height: 28px; border-radius: 50%; border: 2px solid ${tag && safeColor(tag.color) === color ? '#1f2937' : 'transparent'}; background: ${color}; cursor: pointer;"
                            onclick="selectColor('${color}')"></button>
                `).join('')}
            </div>
            <input type="hidden" id="tag-color" value="${tag ? safeColor(tag.color) : '#3b82f6'}">
        </div>
    `;

    const footer = `
        <button class="btn" onclick="closeModal()">取消</button>
        <button class="btn btn-primary" onclick="saveTag(${tagId || 'null'})">保存</button>
    `;

    openModal(isEdit ? '编辑标签' : '新建标签', content, footer);
}

function selectColor(color) {
    document.getElementById('tag-color').value = color;
    document.querySelectorAll('.color-btn').forEach(btn => {
        btn.style.borderColor = btn.dataset.color === color ? '#1f2937' : 'transparent';
    });
}

function saveTag(tagId) {
    const name = document.getElementById('tag-name').value.trim();
    const color = document.getElementById('tag-color').value;

    if (!name) {
        showToast('请输入标签名称', 'error');
        return;
    }

    const url = tagId ? `/api/tags/${tagId}` : '/api/tags';
    const method = tagId ? 'PUT' : 'POST';

    api(url, { method, body: { name, color } }).then(() => {
        showToast(tagId ? '更新成功' : '创建成功', 'success');
        closeModal();
        loadTags();
        if (typeof loadStats === 'function') loadStats();
    }).catch(() => {});
}

function deleteTag(id, name) {
    if (!confirm(`确定要删除标签"${name}"吗？该标签将从所有关联客户中移除。`)) return;
    api(`/api/tags/${id}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        loadTags();
        if (typeof loadStats === 'function') loadStats();
    }).catch(() => {});
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

document.addEventListener('DOMContentLoaded', initTagsPage);

// SPA 路由切换时重新初始化 / 内联 onclick 调用
window.initTagsPage = initTagsPage;
window.openTagModal = openTagModal;
window.selectColor = selectColor;
window.saveTag = saveTag;
window.deleteTag = deleteTag;
})();

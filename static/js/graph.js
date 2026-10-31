(function() {
// ========== 关系图谱（Canvas 力导向图）==========

const canvas = document.getElementById('graph-canvas');
const ctx = canvas.getContext('2d');
const tooltip = document.getElementById('graph-tooltip');

let nodes = [];
let edges = [];
let allRelationshipTypes = [];

// 视图状态
let view = { x: 0, y: 0, scale: 1 };
let isDragging = false;
let dragStart = { x: 0, y: 0 };
let dragNode = null;
let hoveredNode = null;

// 力导向参数
const simulation = {
    alpha: 1,
    alphaDecay: 0.02,
    alphaMin: 0.001,
    velocityDecay: 0.6,
};

// 动画控制
let _graphAnimating = false;
let _graphEventsBound = false;

// 关系类型颜色映射
const relTypeColors = {
    colleague: '#3b82f6',
    manager: '#8b5cf6',
    subordinate: '#a78bfa',
    client: '#10b981',
    supplier: '#f59e0b',
    partner: '#06b6d4',
    friend: '#ec4899',
    spouse: '#f43f5e',
    couple: '#ec4899',
    sibling: '#f97316',
    sister: '#fb7185',
    family: '#f43f5e',
    classmate: '#84cc16',
    referrer: '#6366f1',
    competitor: '#ef4444',
};

// 初始化
async function initGraphPage() {
    resizeCanvas();

    // 只绑定一次事件（避免重复绑定）
    if (!_graphEventsBound) {
        window.addEventListener('resize', resizeCanvas);
        canvas.addEventListener('mousedown', onMouseDown);
        canvas.addEventListener('mousemove', onMouseMove);
        canvas.addEventListener('mouseup', onMouseUp);
        canvas.addEventListener('mouseleave', onMouseUp);
        canvas.addEventListener('wheel', onWheel, { passive: false });
        canvas.addEventListener('dblclick', onDoubleClick);
        _graphEventsBound = true;
    }

    // 加载数据
    try {
        const [graphData, relTypes] = await Promise.all([
            api('/api/graph-data'),
            api('/api/relationship-types'),
        ]);
        allRelationshipTypes = relTypes;
        nodes = graphData.nodes;
        edges = graphData.edges;

        // 初始化节点位置
        initNodePositions();

        // 填充筛选下拉
        const filterSelect = document.getElementById('filter-rel-type');
        if (filterSelect) {
            filterSelect.innerHTML = '<option value="">全部关系</option>';
            relTypes.forEach(t => {
                filterSelect.innerHTML += `<option value="${t.key}">${t.icon} ${t.label}</option>`;
            });
        }

        // 渲染图例
        renderLegend();

        // 重置模拟并启动动画
        simulation.alpha = 1;
        startGraphAnimation();
    } catch (e) {
        console.error('加载图谱数据失败', e);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    initGraphPage();
});

function resizeCanvas() {
    const container = canvas.parentElement;
    canvas.width = container.clientWidth;
    canvas.height = container.clientHeight;
}

function initNodePositions() {
    const cx = canvas.width / 2;
    const cy = canvas.height / 2;
    const radius = Math.min(canvas.width, canvas.height) * 0.3;

    nodes.forEach((node, i) => {
        if (!node.x) {
            const angle = (i / nodes.length) * Math.PI * 2;
            node.x = cx + Math.cos(angle) * radius + (Math.random() - 0.5) * 50;
            node.y = cy + Math.sin(angle) * radius + (Math.random() - 0.5) * 50;
        }
        node.vx = 0;
        node.vy = 0;
        // 优先级可能是字符串或数字，统一转为数字
        let prio = node.priority;
        if (typeof prio === 'string') {
            const prioMap = { high: 5, medium: 3, low: 1 };
            prio = prioMap[prio] || 3;
        }
        if (typeof prio !== 'number' || isNaN(prio)) prio = 3;
        node.radius = 20 + prio * 2;
    });
}

function renderLegend() {
    const container = document.getElementById('legend-items');
    container.innerHTML = allRelationshipTypes.map(t => `
        <div class="legend-item">
            <div class="legend-color" style="background: ${relTypeColors[t.key] || '#9ca3af'}"></div>
            <span>${t.icon} ${t.label}</span>
        </div>
    `).join('');
}

// 获取筛选后的边
function getFilteredEdges() {
    const typeFilter = document.getElementById('filter-rel-type').value;
    const minStrength = parseInt(document.getElementById('filter-strength').value);

    return edges.filter(e => {
        if (typeFilter && e.type !== typeFilter) return false;
        if (e.strength < minStrength) return false;
        return true;
    });
}

// 力导向模拟
function tick() {
    const filteredEdges = getFilteredEdges();
    if (simulation.alpha < simulation.alphaMin) return;

    // 节点度数
    const degree = {};
    nodes.forEach(n => degree[n.id] = 0);
    filteredEdges.forEach(e => {
        degree[e.source] = (degree[e.source] || 0) + 1;
        degree[e.target] = (degree[e.target] || 0) + 1;
    });

    // 库仑斥力
    for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
            const a = nodes[i];
            const b = nodes[j];
            let dx = b.x - a.x;
            let dy = b.y - a.y;
            let dist = Math.sqrt(dx * dx + dy * dy) || 1;
            const force = 2000 / (dist * dist);
            const fx = (dx / dist) * force;
            const fy = (dy / dist) * force;
            a.vx -= fx;
            a.vy -= fy;
            b.vx += fx;
            b.vy += fy;
        }
    }

    // 弹簧力（连线）
    filteredEdges.forEach(e => {
        const source = nodes.find(n => n.id === e.source);
        const target = nodes.find(n => n.id === e.target);
        if (!source || !target) return;

        let dx = target.x - source.x;
        let dy = target.y - source.y;
        let dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const idealDist = 100 + (5 - e.strength) * 20;
        const force = (dist - idealDist) * 0.05;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        source.vx += fx;
        source.vy += fy;
        target.vx -= fx;
        target.vy -= fy;
    });

    // 中心引力
    const cx = canvas.width / 2;
    const cy = canvas.height / 2;
    nodes.forEach(n => {
        n.vx += (cx - n.x) * 0.005;
        n.vy += (cy - n.y) * 0.005;
    });

    // 更新位置
    nodes.forEach(n => {
        if (n === dragNode) return;
        n.vx *= simulation.velocityDecay;
        n.vy *= simulation.velocityDecay;
        n.x += n.vx * simulation.alpha;
        n.y += n.vy * simulation.alpha;

        // 边界约束
        const margin = 50;
        n.x = Math.max(margin, Math.min(canvas.width - margin, n.x));
        n.y = Math.max(margin, Math.min(canvas.height - margin, n.y));
    });

    simulation.alpha -= simulation.alphaDecay;
}

// 渲染
function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // 绘制赛博朋克网格背景
    drawGrid();

    ctx.save();
    ctx.translate(view.x, view.y);
    ctx.scale(view.scale, view.scale);

    const filteredEdges = getFilteredEdges();
    const showLabels = document.getElementById('show-labels').checked;
    const showDirection = document.getElementById('show-direction').checked;

    // 找出 hover 节点的关联节点和边
    const relatedNodeIds = new Set();
    const relatedEdgeIds = new Set();
    if (hoveredNode) {
        filteredEdges.forEach((e, idx) => {
            if (e.source === hoveredNode.id || e.target === hoveredNode.id) {
                relatedNodeIds.add(e.source);
                relatedNodeIds.add(e.target);
                relatedEdgeIds.add(idx);
            }
        });
    }

    // 绘制边（非关联的先画，变暗）
    filteredEdges.forEach((e, idx) => {
        const source = nodes.find(n => n.id === e.source);
        const target = nodes.find(n => n.id === e.target);
        if (!source || !target) return;
        if (isNaN(source.x) || isNaN(source.y) || isNaN(target.x) || isNaN(target.y)) return;

        const color = relTypeColors[e.type] || '#9ca3af';
        const lineWidth = e.strength * 0.6;
        const isRelated = hoveredNode && relatedEdgeIds.has(idx);
        const isDimmed = hoveredNode && !isRelated;

        ctx.strokeStyle = color;
        ctx.lineWidth = isRelated ? lineWidth + 1 : lineWidth;
        ctx.globalAlpha = isDimmed ? 0.15 : 0.6;

        ctx.beginPath();
        ctx.moveTo(source.x, source.y);
        ctx.lineTo(target.x, target.y);
        ctx.stroke();

        // 绘制箭头（有向关系）
        if (showDirection && e.direction === 'directed') {
            drawArrow(source.x, source.y, target.x, target.y, color, source.radius, isDimmed);
        }

        ctx.globalAlpha = 1;
    });

    // 绘制关系线上的标签（关系类型）
    if (view.scale > 0.7) {  // 缩放足够大时才显示
        filteredEdges.forEach((e, idx) => {
            const source = nodes.find(n => n.id === e.source);
            const target = nodes.find(n => n.id === e.target);
            if (!source || !target) return;

            const color = relTypeColors[e.type] || '#9ca3af';
            const isRelated = hoveredNode && relatedEdgeIds.has(idx);
            const isDimmed = hoveredNode && !isRelated;

            const midX = (source.x + target.x) / 2;
            const midY = (source.y + target.y) / 2;

            const relType = allRelationshipTypes.find(t => t.key === e.type);
            const labelText = relType ? `${relType.icon} ${relType.label}` : e.type;

            ctx.globalAlpha = isDimmed ? 0.1 : 0.9;

            // 标签背景
            ctx.font = '10px sans-serif';
            const textWidth = ctx.measureText(labelText).width;
            const bgPadding = 4;
            const bgWidth = textWidth + bgPadding * 2;
            const bgHeight = 18;

            ctx.fillStyle = 'rgba(10, 10, 20, 0.85)';
            ctx.strokeStyle = color + '80';
            ctx.lineWidth = 1;

            // 赛博朋克切角矩形背景
            drawCutCornerRect(midX - bgWidth / 2, midY - bgHeight / 2, bgWidth, bgHeight, 3);
            ctx.fill();
            ctx.stroke();

            // 文字发光效果
            ctx.shadowColor = color;
            ctx.shadowBlur = isRelated ? 6 : 3;
            ctx.fillStyle = color;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(labelText, midX, midY);
            ctx.shadowBlur = 0;

            ctx.globalAlpha = 1;
        });
    }

    // 绘制节点（非关联的先画，变暗）
    const sortedNodes = [...nodes].sort((a, b) => {
        if (a === hoveredNode) return 1;
        if (b === hoveredNode) return -1;
        return 0;
    });

    sortedNodes.forEach(n => {
        const isHovered = n === hoveredNode;
        const isRelated = hoveredNode && relatedNodeIds.has(n.id) && !isHovered;
        const isDimmed = hoveredNode && !isHovered && !isRelated;
        const color = getNodeColor(n);
        const baseRadius = n.radius && n.radius > 0 ? n.radius : 20;
        const radius = isHovered ? baseRadius + 5 : baseRadius;

        // 防御性检查，避免 createRadialGradient 报错
        if (isNaN(n.x) || isNaN(n.y) || radius <= 0) return;

        ctx.globalAlpha = isDimmed ? 0.25 : 1;

        // 外发光光晕
        const glowRadius = Math.max(radius + 6, radius * 1.5);
        const glow = ctx.createRadialGradient(n.x, n.y, radius * 0.9, n.x, n.y, glowRadius);
        glow.addColorStop(0, color + '40');
        glow.addColorStop(1, color + '00');
        ctx.beginPath();
        ctx.arc(n.x, n.y, glowRadius, 0, Math.PI * 2);
        ctx.fillStyle = glow;
        ctx.fill();

        // 节点外圈（赛博朋克风格）
        ctx.beginPath();
        ctx.arc(n.x, n.y, radius, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = isHovered ? 3 : 2;
        ctx.stroke();

        // 内部装饰环
        ctx.beginPath();
        ctx.arc(n.x, n.y, radius - 4, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,255,255,0.2)';
        ctx.lineWidth = 1;
        ctx.stroke();

        // 节点内文字 - 完整姓名（自适应大小）
        const displayName = n.name;
        let fontSize = radius * 0.55;
        ctx.font = `bold ${fontSize}px "Microsoft YaHei", sans-serif`;
        let textW = ctx.measureText(displayName).width;

        // 如果名字太长，缩小字体
        const maxTextWidth = radius * 1.6;
        if (textW > maxTextWidth) {
            fontSize = fontSize * (maxTextWidth / textW);
            ctx.font = `bold ${fontSize}px "Microsoft YaHei", sans-serif`;
            textW = ctx.measureText(displayName).width;
        }

        // 文字发光
        ctx.shadowColor = 'rgba(0,0,0,0.8)';
        ctx.shadowBlur = 4;
        ctx.fillStyle = '#fff';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(displayName, n.x, n.y);
        ctx.shadowBlur = 0;

        // 节点下方标签（姓名+公司，带发光描边）
        if (showLabels) {
            const labelY = n.y + radius + 6;

            // 姓名标签 - 发光效果
            ctx.font = 'bold 12px "Microsoft YaHei", sans-serif';

            // 文字描边（增加可读性）
            ctx.strokeStyle = 'rgba(0, 0, 0, 0.9)';
            ctx.lineWidth = 3;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'top';
            ctx.strokeText(n.name, n.x, labelY);

            // 文字发光
            ctx.shadowColor = color;
            ctx.shadowBlur = 8;
            ctx.fillStyle = '#fff';
            ctx.fillText(n.name, n.x, labelY);
            ctx.shadowBlur = 0;

            // 公司标签
            if (n.company) {
                ctx.font = '11px "Microsoft YaHei", sans-serif';
                ctx.strokeStyle = 'rgba(0, 0, 0, 0.9)';
                ctx.lineWidth = 3;
                ctx.strokeText(n.company, n.x, labelY + 16);

                ctx.shadowColor = 'rgba(0, 240, 255, 0.6)';
                ctx.shadowBlur = 4;
                ctx.fillStyle = '#00f0ff';
                ctx.fillText(n.company, n.x, labelY + 16);
                ctx.shadowBlur = 0;
            }
        }

        ctx.globalAlpha = 1;
    });

    ctx.restore();
}

// 绘制切角矩形（赛博朋克风格）
function drawCutCornerRect(x, y, w, h, cutSize) {
    ctx.beginPath();
    ctx.moveTo(x + cutSize, y);
    ctx.lineTo(x + w - cutSize, y);
    ctx.lineTo(x + w, y + cutSize);
    ctx.lineTo(x + w, y + h - cutSize);
    ctx.lineTo(x + w - cutSize, y + h);
    ctx.lineTo(x + cutSize, y + h);
    ctx.lineTo(x, y + h - cutSize);
    ctx.lineTo(x, y + cutSize);
    ctx.closePath();
}

function drawArrow(x1, y1, x2, y2, color, sourceRadius, isDimmed) {
    // 防御性检查
    if (isNaN(x1) || isNaN(y1) || isNaN(x2) || isNaN(y2)) return;

    // 从源节点边缘开始
    const dx = x2 - x1;
    const dy = y2 - y1;
    const dist = Math.sqrt(dx * dx + dy * dy);
    if (!isFinite(sourceRadius) || sourceRadius <= 0) sourceRadius = 20;
    if (dist < sourceRadius + 10) return;

    // 箭头位置（距离目标节点一定距离）
    const targetRadius = 20;
    const ratio = (dist - targetRadius - 8) / dist;
    const ax = x1 + dx * ratio;
    const ay = y1 + dy * ratio;

    const angle = Math.atan2(dy, dx);
    const arrowSize = 7;

    ctx.fillStyle = color;
    ctx.globalAlpha = isDimmed ? 0.15 : 0.85;
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(
        ax - arrowSize * Math.cos(angle - Math.PI / 6),
        ay - arrowSize * Math.sin(angle - Math.PI / 6)
    );
    ctx.lineTo(
        ax - arrowSize * Math.cos(angle + Math.PI / 6),
        ay - arrowSize * Math.sin(angle + Math.PI / 6)
    );
    ctx.closePath();
    ctx.fill();
    ctx.globalAlpha = 1;
}

function getNodeColor(node) {
    // 根据优先级和状态确定颜色
    const statusColors = {
        active: '#3b82f6',
        potential: '#f59e0b',
        inactive: '#9ca3af',
    };
    if (node.tag_colors && node.tag_colors.length > 0) {
        return node.tag_colors[0];
    }
    return statusColors[node.status] || '#3b82f6';
}

// 动画循环
function animate() {
    if (!_graphAnimating) return;
    try {
        tick();
        render();
    } catch (e) {
        // 静默失败，避免单帧错误导致动画停止
        console.warn('Graph render error:', e.message);
    }
    requestAnimationFrame(animate);
}

function startGraphAnimation() {
    if (_graphAnimating) return;
    _graphAnimating = true;
    animate();
}

function stopGraphAnimation() {
    _graphAnimating = false;
}

// ========== 交互 ==========

function getMousePos(e) {
    const rect = canvas.getBoundingClientRect();
    return {
        x: (e.clientX - rect.left - view.x) / view.scale,
        y: (e.clientY - rect.top - view.y) / view.scale,
    };
}

function findNodeAt(pos) {
    for (let i = nodes.length - 1; i >= 0; i--) {
        const n = nodes[i];
        const r = n.radius && n.radius > 0 ? n.radius : 20;
        const dx = pos.x - n.x;
        const dy = pos.y - n.y;
        if (dx * dx + dy * dy <= r * r) {
            return n;
        }
    }
    return null;
}

function onMouseDown(e) {
    const pos = getMousePos(e);
    const node = findNodeAt(pos);

    if (node) {
        dragNode = node;
        node.vx = 0;
        node.vy = 0;
    } else {
        isDragging = true;
        dragStart = { x: e.clientX - view.x, y: e.clientY - view.y };
    }
}

function onMouseMove(e) {
    const pos = getMousePos(e);

    if (dragNode) {
        dragNode.x = pos.x;
        dragNode.y = pos.y;
        simulation.alpha = 0.3;
    } else if (isDragging) {
        view.x = e.clientX - dragStart.x;
        view.y = e.clientY - dragStart.y;
    } else {
        // hover 检测
        const node = findNodeAt(pos);
        hoveredNode = node;
        canvas.style.cursor = node ? 'pointer' : 'grab';

        if (node) {
            showTooltip(e, node);
        } else {
            hideTooltip();
        }
    }
}

function onMouseUp() {
    isDragging = false;
    dragNode = null;
    canvas.style.cursor = 'grab';
}

function onWheel(e) {
    e.preventDefault();
    const delta = e.deltaY > 0 ? 0.9 : 1.1;
    const newScale = Math.max(0.3, Math.min(3, view.scale * delta));

    // 以鼠标位置为中心缩放
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    view.x = mx - (mx - view.x) * (newScale / view.scale);
    view.y = my - (my - view.y) * (newScale / view.scale);
    view.scale = newScale;
}

function onDoubleClick(e) {
    const pos = getMousePos(e);
    const node = findNodeAt(pos);
    if (node) {
        if (window.SpaRouter) { window.SpaRouter.navigateTo(`/customers/${node.id}`); } else { window.location.href = `/customers/${node.id}`; }
    }
}

function showTooltip(e, node) {
    const rect = canvas.getBoundingClientRect();
    const container = canvas.parentElement.getBoundingClientRect();

    // 计算该节点的关系数
    const filteredEdges = getFilteredEdges();
    const relCount = filteredEdges.filter(
        e => e.source === node.id || e.target === node.id
    ).length;

    tooltip.innerHTML = `
        <div style="font-weight: 600; margin-bottom: 4px;">${escapeHtml(node.name)}</div>
        <div style="opacity: 0.8; font-size: 11px;">${escapeHtml(node.company || node.title || '—')}</div>
        <div style="margin-top: 4px; font-size: 11px;">
            优先级: ${getPriorityStars(node.priority)}<br>
            关系数: ${relCount}
        </div>
        <div style="margin-top: 6px; font-size: 10px; opacity: 0.7;">双击查看详情</div>
    `;
    tooltip.style.display = 'block';
    tooltip.style.left = (e.clientX - container.left + 12) + 'px';
    tooltip.style.top = (e.clientY - container.top + 12) + 'px';
}

function hideTooltip() {
    tooltip.style.display = 'none';
}

// ========== 控制按钮 ==========

function zoomIn() {
    view.scale = Math.min(3, view.scale * 1.2);
}

function zoomOut() {
    view.scale = Math.max(0.3, view.scale / 1.2);
}

function resetView() {
    view.x = 0;
    view.y = 0;
    view.scale = 1;
    simulation.alpha = 1;
}

function updateGraph() {
    simulation.alpha = 0.5;
}

// 绘制赛博朋克网格背景
function drawGrid() {
    const gridSize = 40;
    const w = canvas.width;
    const h = canvas.height;

    if (w <= 0 || h <= 0) return;

    // 径向渐变暗角
    const maxDim = Math.max(w, h);
    const gradient = ctx.createRadialGradient(w/2, h/2, 0, w/2, h/2, maxDim * 0.7);
    gradient.addColorStop(0, 'rgba(10, 10, 20, 0)');
    gradient.addColorStop(1, 'rgba(5, 5, 10, 0.8)');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, w, h);

    // 网格线
    ctx.strokeStyle = 'rgba(0, 240, 255, 0.06)';
    ctx.lineWidth = 1;

    // 竖线
    for (let x = 0; x < w; x += gridSize) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, h);
        ctx.stroke();
    }

    // 横线
    for (let y = 0; y < h; y += gridSize) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
    }

    // 中心十字线
    ctx.strokeStyle = 'rgba(255, 0, 255, 0.1)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(w / 2, 0);
    ctx.lineTo(w / 2, h);
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    ctx.stroke();
}

function getPriorityStars(priority) {
    let p = 3;
    if (typeof priority === 'number' && !isNaN(priority)) {
        p = priority;
    } else if (typeof priority === 'string') {
        const map = { high: 5, medium: 3, low: 1 };
        p = map[priority] || 3;
    }
    return '⭐'.repeat(Math.max(1, Math.min(5, p)));
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// SPA 路由切换时重新初始化/销毁 / 内联 onclick/onchange 调用
window.initGraphPage = initGraphPage;
window.destroyGraphPage = stopGraphAnimation;
window.zoomIn = zoomIn;
window.zoomOut = zoomOut;
window.resetView = resetView;
window.updateGraph = updateGraph;
})();

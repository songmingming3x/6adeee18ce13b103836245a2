(function() {
// ========== 产品管理页面 ==========

let allProducts = [];        // 全量产品数据（用于统计）
let filteredProducts = [];   // 筛选后的产品（用于列表显示）
let allCategories = [];
let allStatuses = [];
let allMovementTypes = [];
let currentProduct = null;
let currentMovementProductId = null;
let currentSalesPeriod = 'month';
let currentSalesData = null;

// 状态配置
const STATUS_CONFIG = {
    active: { label: '在售', icon: '🟢', color: 'var(--neon-green)' },
    out_of_stock: { label: '缺货', icon: '🔴', color: 'var(--neon-pink)' },
    discontinued: { label: '已下架', icon: '⚫', color: 'var(--text-muted)' },
};

// 变动类型配置
const MOVEMENT_CONFIG = {
    in: { label: '入库', icon: '📥', color: 'var(--neon-green)' },
    out: { label: '出库', icon: '📤', color: 'var(--neon-cyan)' },
    adjust: { label: '盘点调整', icon: '🔧', color: 'var(--neon-yellow)' },
    loss: { label: '损耗', icon: '💔', color: 'var(--neon-pink)' },
};

function initProductsPage() {
    loadAllData();
}

document.addEventListener('DOMContentLoaded', () => {
    initProductsPage();
});

async function loadAllData() {
    try {
        const [stats, categories, statuses, movementTypes, products] = await Promise.all([
            api('/api/products/stats').catch(() => null),
            api('/api/products/categories').catch(() => []),
            api('/api/product-status').catch(() => []),
            api('/api/stock-movement-types').catch(() => []),
            api('/api/products').catch(() => []),
        ]);

        allCategories = categories;
        allStatuses = statuses;
        allMovementTypes = movementTypes;
        allProducts = products;
        filteredProducts = products;

        populateCategoryFilter();
        populateStatusFilter();
        renderStats(stats);
        renderProducts();
        loadSalesRanking(currentSalesPeriod);
    } catch (err) {
        console.error(err);
    }
}

// ========== 统计数据 ==========

function renderStats(statsData) {
    const stats = statsData || computeStats(allProducts);

    // 第一行：核心指标
    const row1 = document.getElementById('stats-row');
    if (row1) {
        row1.innerHTML = [
            { label: '产品总数', value: stats.total_products || 0, icon: '📦', color: 'var(--neon-cyan)', sub: 'SKU COUNT' },
            { label: '总库存', value: formatNumber(stats.total_stock || 0), icon: '📊', color: 'var(--neon-magenta)', sub: 'TOTAL STOCK' },
            { label: '库存成本价值', value: '¥' + formatNumber(stats.total_stock_value || 0), icon: '💰', color: 'var(--neon-yellow)', sub: 'COST VALUE' },
            { label: '库存销售价值', value: '¥' + formatNumber(stats.total_stock_sales_value || 0), icon: '💎', color: 'var(--neon-green)', sub: 'SALES VALUE' },
        ].map(s => renderStatCard(s)).join('');
    }

    // 第二行：业务指标
    const row2 = document.getElementById('stats-row-2');
    if (row2) {
        row2.innerHTML = [
            { label: '累计出货量', value: formatNumber(stats.total_shipped_quantity || 0), icon: '📤', color: 'var(--neon-cyan)', sub: 'SHIPPED QTY' },
            { label: '累计出货金额', value: '¥' + formatNumber(stats.total_shipped_amount || 0), icon: '💵', color: 'var(--neon-magenta)', sub: 'SHIPPED AMOUNT' },
            { label: '平均毛利率', value: (stats.avg_gross_margin || 0).toFixed(1) + '%', icon: '📈', color: 'var(--neon-green)', sub: 'AVG MARGIN' },
            { label: '低库存预警', value: stats.low_stock_count || 0, icon: '⚠️', color: 'var(--neon-pink)', sub: 'LOW STOCK', pulse: (stats.low_stock_count || 0) > 0 },
        ].map(s => renderStatCard(s)).join('');
    }
}

function renderStatCard(stat) {
    const pulseStyle = stat.pulse ? 'animation: statPulse 1.5s ease-in-out infinite;' : '';
    return `
        <div class="card" style="padding: 16px 14px; cursor: pointer; transition: all 0.3s;"
             onmouseover="this.style.borderColor='${stat.color}'; this.style.boxShadow='0 0 20px ${stat.color}40, inset 0 1px 0 ${stat.color}30';"
             onmouseout="this.style.borderColor=''; this.style.boxShadow='';">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;">
                <div style="font-size: 22px; filter: drop-shadow(0 0 6px ${stat.color});">${stat.icon}</div>
                <div style="font-size: 9px; font-family: var(--font-mono); color: var(--text-muted); letter-spacing: 1px;">${stat.sub}</div>
            </div>
            <div style="font-family: var(--font-display); font-size: 26px; font-weight: 900; color: ${stat.color}; text-shadow: 0 0 8px ${stat.color}, 0 0 16px ${stat.color}60; line-height: 1; ${pulseStyle}">
                ${stat.value}
            </div>
            <div style="font-size: 11px; color: var(--text-secondary); letter-spacing: 0.5px; font-family: var(--font-display); margin-top: 8px; text-transform: uppercase;">
                ${stat.label}
            </div>
        </div>
    `;
}

function computeStats(products) {
    if (!products || products.length === 0) {
        return {
            total_products: 0,
            total_stock: 0,
            total_stock_value: 0,
            total_stock_sales_value: 0,
            total_shipped_quantity: 0,
            total_shipped_amount: 0,
            avg_gross_margin: 0,
            low_stock_count: 0,
        };
    }

    let totalStock = 0;
    let stockValue = 0;
    let stockSalesValue = 0;
    let totalShippedQty = 0;
    let totalShippedAmount = 0;
    let totalMargin = 0;
    let marginCount = 0;
    let lowStockCount = 0;

    products.forEach(p => {
        const stock = parseInt(p.stock) || 0;
        const safetyStock = parseInt(p.safety_stock) || 0;
        const costPrice = parseFloat(p.cost_price) || 0;
        const sellingPrice = parseFloat(p.selling_price) || 0;
        const discount = parseFloat(p.discount) || 0;
        const actualPrice = sellingPrice * (1 - discount / 100);

        totalStock += stock;
        stockValue += stock * costPrice;
        stockSalesValue += stock * actualPrice;
        totalShippedQty += parseInt(p.shipped_quantity) || 0;
        totalShippedAmount += parseFloat(p.shipped_amount) || 0;

        if (actualPrice > 0 && costPrice > 0) {
            const margin = ((actualPrice - costPrice) / actualPrice) * 100;
            totalMargin += margin;
            marginCount++;
        }

        if (stock <= safetyStock) {
            lowStockCount++;
        }
    });

    return {
        total_products: products.length,
        total_stock: totalStock,
        total_stock_value: stockValue,
        total_stock_sales_value: stockSalesValue,
        total_shipped_quantity: totalShippedQty,
        total_shipped_amount: totalShippedAmount,
        avg_gross_margin: marginCount > 0 ? totalMargin / marginCount : 0,
        low_stock_count: lowStockCount,
    };
}

// ========== 筛选器 ==========

function populateCategoryFilter() {
    const select = document.getElementById('category-filter');
    if (!select || !allCategories.length) return;
    allCategories.forEach(c => {
        const opt = document.createElement('option');
        opt.value = typeof c === 'object' ? (c.name || c.key || c) : c;
        opt.textContent = typeof c === 'object' ? (c.label || c.name || c.key || c) : c;
        select.appendChild(opt);
    });
}

function populateStatusFilter() {
    const select = document.getElementById('status-filter');
    if (!select) return;

    // 优先使用 API 返回的状态，否则使用默认配置
    const statusList = allStatuses.length > 0 ? allStatuses : Object.entries(STATUS_CONFIG).map(([key, val]) => ({
        key,
        label: val.label,
        icon: val.icon,
    }));

    statusList.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.key;
        opt.textContent = `${s.icon || ''} ${s.label}`;
        select.appendChild(opt);
    });
}

// ========== 产品列表 ==========

async function loadProducts() {
    const search = document.getElementById('search-input').value.trim().toLowerCase();
    const category = document.getElementById('category-filter').value;
    const status = document.getElementById('status-filter').value;
    const sortVal = document.getElementById('sort-select').value;

    // 基于全量数据做本地筛选
    let filtered = allProducts;

    // 状态筛选
    if (status) {
        filtered = filtered.filter(p => p.status === status);
    }

    // 分类筛选
    if (category) {
        filtered = filtered.filter(p =>
            (p.category || '').toLowerCase() === category.toLowerCase()
        );
    }

    // 搜索筛选
    if (search) {
        filtered = filtered.filter(p =>
            (p.sku || '').toLowerCase().includes(search) ||
            (p.name || '').toLowerCase().includes(search) ||
            (p.brand || '').toLowerCase().includes(search) ||
            (p.category || '').toLowerCase().includes(search) ||
            (p.barcode || '').toLowerCase().includes(search)
        );
    }

    // 排序
    const [sortField, sortOrder] = sortVal.split('_');
    filtered.sort((a, b) => {
        let valA, valB;
        switch (sortField) {
            case 'stock':
                valA = parseInt(a.stock) || 0;
                valB = parseInt(b.stock) || 0;
                break;
            case 'price':
                valA = parseFloat(a.selling_price) || 0;
                valB = parseFloat(b.selling_price) || 0;
                break;
            case 'name':
                valA = (a.name || '').toLowerCase();
                valB = (b.name || '').toLowerCase();
                break;
            case 'margin':
                valA = computeGrossMargin(a);
                valB = computeGrossMargin(b);
                break;
            case 'shipped':
                valA = parseInt(a.shipped_quantity) || 0;
                valB = parseInt(b.shipped_quantity) || 0;
                break;
            default:
                return 0;
        }
        if (typeof valA === 'string') {
            return sortOrder === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
        }
        return sortOrder === 'asc' ? valA - valB : valB - valA;
    });

    filteredProducts = filtered;
    renderStats(computeStats(filtered));
    renderProducts(filtered);
}

function computeGrossMargin(p) {
    const costPrice = parseFloat(p.cost_price) || 0;
    const sellingPrice = parseFloat(p.selling_price) || 0;
    const discount = parseFloat(p.discount) || 0;
    const actualPrice = sellingPrice * (1 - discount / 100);
    if (actualPrice <= 0) return 0;
    return ((actualPrice - costPrice) / actualPrice) * 100;
}

function renderProducts(products) {
    const container = document.getElementById('products-list');
    const list = products || filteredProducts;

    if (!list || list.length === 0) {
        container.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
                <div class="empty-state-icon">📦</div>
                <div class="empty-state-text">暂无产品记录</div>
                <button class="btn btn-primary" onclick="openCreateProduct()">创建第一个产品</button>
            </div>
        `;
        return;
    }

    container.innerHTML = list.map(p => renderProductCard(p)).join('');
}

function renderProductCard(p) {
    const statusKey = p.status || 'active';
    const statusInfo = STATUS_CONFIG[statusKey] || STATUS_CONFIG.active;

    const stock = parseInt(p.stock) || 0;
    const safetyStock = parseInt(p.safety_stock) || 0;
    const isLowStock = stock <= safetyStock;
    const costPrice = parseFloat(p.cost_price) || 0;
    const listPrice = parseFloat(p.list_price) || 0;
    const sellingPrice = parseFloat(p.selling_price) || 0;
    const discount = parseFloat(p.discount) || 0;
    const actualPrice = sellingPrice * (1 - discount / 100);
    const grossProfit = actualPrice - costPrice;
    const grossMargin = actualPrice > 0 ? (grossProfit / actualPrice * 100) : 0;
    const stockValue = stock * costPrice;
    const shippedQty = parseInt(p.shipped_quantity) || 0;
    const shippedAmount = parseFloat(p.shipped_amount) || 0;

    // 库存条颜色
    const stockPercent = safetyStock > 0 ? Math.min(100, (stock / (safetyStock * 3)) * 100) : 100;
    const stockColor = isLowStock ? 'var(--neon-pink)' : stockPercent < 50 ? 'var(--neon-yellow)' : 'var(--neon-green)';

    return `
        <div class="detail-section" style="margin-bottom: 0; cursor: pointer;" onclick="openProductDetail(${p.id})">
            <div class="detail-section-body" style="padding: 18px 20px;">
                <!-- 头部：SKU + 状态 + 操作 -->
                <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;">
                    <div style="font-family: var(--font-mono); font-size: 12px; color: var(--neon-cyan); text-shadow: 0 0 6px rgba(0,240,255,0.3); letter-spacing: 0.5px;">
                        ${escapeHtml(p.sku || 'N/A')}
                    </div>
                    <div style="display: flex; align-items: center; gap: 6px;">
                        <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}15; text-shadow: 0 0 4px ${statusInfo.color};">
                            ${statusInfo.icon} ${statusInfo.label}
                        </span>
                        <div style="display: flex; gap: 4px;">
                            <button class="btn btn-xs" onclick="event.stopPropagation(); openProductModal(${p.id})" title="编辑产品" style="padding: 2px 6px; font-size: 11px;">✏️</button>
                            <button class="btn btn-xs btn-danger" onclick="event.stopPropagation(); deleteProduct(${p.id}, '${escapeHtml(p.name || '')}')" title="删除产品" style="padding: 2px 6px; font-size: 11px;">🗑️</button>
                        </div>
                    </div>
                </div>

                <!-- 产品名称 + 分类品牌 -->
                <div style="margin-bottom: 12px;">
                    <div style="font-family: var(--font-display); font-size: 17px; font-weight: 700; color: var(--text-primary); margin-bottom: 4px; letter-spacing: 0.5px; line-height: 1.3;">
                        ${escapeHtml(p.name || '未命名产品')}
                    </div>
                    <div style="font-size: 11px; color: var(--text-secondary); font-family: var(--font-mono);">
                        <span style="color: var(--neon-magenta);">▸</span> ${escapeHtml(p.category || '未分类')}
                        ${p.brand ? ` · ${escapeHtml(p.brand)}` : ''}
                    </div>
                </div>

                <!-- 规格/颜色 -->
                ${p.spec || p.color ? `
                <div style="display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap;">
                    ${p.spec ? `<span class="tag tag-sm" style="color: var(--neon-cyan); border-color: rgba(0,240,255,0.4); background: rgba(0,240,255,0.05);">规格: ${escapeHtml(p.spec)}</span>` : ''}
                    ${p.color ? `<span class="tag tag-sm" style="color: var(--neon-magenta); border-color: rgba(255,0,255,0.4); background: rgba(255,0,255,0.05);">颜色: ${escapeHtml(p.color)}</span>` : ''}
                    ${p.unit ? `<span class="tag tag-sm" style="color: var(--neon-yellow); border-color: rgba(255,242,0,0.4); background: rgba(255,242,0,0.05);">单位: ${escapeHtml(p.unit)}</span>` : ''}
                </div>
                ` : ''}

                <!-- 库存 + 安全库存 -->
                <div style="margin-bottom: 14px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-display); letter-spacing: 1px; text-transform: uppercase;">库存</span>
                            ${isLowStock ? `<span style="font-size: 9px; color: var(--neon-pink); font-family: var(--font-display); animation: blink 1s infinite;">⚠ LOW STOCK</span>` : ''}
                        </div>
                        <div style="font-family: var(--font-mono); font-size: 13px; color: ${stockColor}; text-shadow: 0 0 4px ${stockColor};">
                            ${stock} ${p.unit || ''}
                        </div>
                    </div>
                    <div style="position: relative; height: 4px; background: rgba(255,255,255,0.05); overflow: hidden; clip-path: polygon(0 0, 100% 0, 99% 100%, 1% 100%);">
                        <div style="position: absolute; top: 0; left: 0; height: 100%; width: ${stockPercent}%;
                             background: ${stockColor};
                             box-shadow: 0 0 6px ${stockColor};
                             transition: width 0.5s ease;"></div>
                    </div>
                    <div style="display: flex; justify-content: space-between; margin-top: 4px; font-size: 10px; font-family: var(--font-mono); color: var(--text-muted);">
                        <span>安全库存: ${safetyStock}</span>
                        <span>价值: ¥${stockValue.toFixed(2)}</span>
                    </div>
                </div>

                <!-- 价格信息 -->
                <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(0,240,255,0.1); padding: 10px 12px; margin-bottom: 12px; clip-path: polygon(0 0, 100% 0, 98% 100%, 2% 100%);">
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; font-size: 11px; font-family: var(--font-mono);">
                        <div>
                            <span style="color: var(--text-muted);">成本价:</span>
                            <span style="color: var(--text-secondary); margin-left: 4px;">¥${costPrice.toFixed(2)}</span>
                        </div>
                        <div>
                            <span style="color: var(--text-muted);">定价:</span>
                            <span style="color: var(--text-secondary); margin-left: 4px; text-decoration: line-through;">¥${listPrice.toFixed(2)}</span>
                        </div>
                        <div>
                            <span style="color: var(--text-muted);">售价:</span>
                            <span style="color: var(--neon-cyan); margin-left: 4px; text-shadow: 0 0 4px rgba(0,240,255,0.3);">¥${sellingPrice.toFixed(2)}</span>
                        </div>
                        <div>
                            <span style="color: var(--text-muted);">折扣:</span>
                            <span style="color: var(--neon-yellow); margin-left: 4px;">${discount > 0 ? discount + '% OFF' : '无折扣'}</span>
                        </div>
                    </div>
                    <div style="margin-top: 8px; padding-top: 8px; border-top: 1px dashed rgba(0,240,255,0.1); display: flex; justify-content: space-between; align-items: center;">
                        <span style="font-size: 10px; color: var(--text-muted); font-family: var(--font-display); letter-spacing: 1px; text-transform: uppercase;">毛利率</span>
                        <span style="font-family: var(--font-display); font-size: 16px; font-weight: 900; color: ${grossMargin >= 30 ? 'var(--neon-green)' : grossMargin >= 15 ? 'var(--neon-yellow)' : 'var(--neon-pink)'}; text-shadow: 0 0 8px currentColor;">
                            ${grossMargin.toFixed(1)}%
                        </span>
                    </div>
                </div>

                <!-- 累计出货 -->
                <div style="display: flex; justify-content: space-between; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); margin-bottom: 14px; padding-bottom: 12px; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span>📤 出货: <span style="color: var(--neon-cyan);">${shippedQty}</span> ${p.unit || ''}</span>
                    <span>💰 金额: <span style="color: var(--neon-magenta);">¥${shippedAmount.toFixed(2)}</span></span>
                </div>

                <!-- 操作按钮 -->
                <div style="display: flex; gap: 8px;">
                    <button class="btn btn-sm" onclick="event.stopPropagation(); openProductDetail(${p.id})" style="flex: 1;">
                        👁 详情
                    </button>
                    <button class="btn btn-sm" onclick="event.stopPropagation(); openStockMovement(${p.id}, 'in')" style="flex: 1; border-color: var(--neon-green); color: var(--neon-green); background: rgba(5,255,161,0.05); text-shadow: 0 0 4px var(--neon-green);">
                        📥 入库
                    </button>
                    <button class="btn btn-sm btn-primary" onclick="event.stopPropagation(); openStockMovement(${p.id}, 'out')" style="flex: 1;">
                        📤 出库
                    </button>
                </div>
            </div>
        </div>
    `;
}

// ========== 产品详情 ==========

async function openProductDetail(id) {
    try {
        const product = await api(`/api/products/${id}`);
        currentProduct = product;
        renderProductDetail();
        document.getElementById('product-detail-modal').classList.remove('hidden');
        // 加载库存变动记录
        loadStockMovements(id);
    } catch (err) {}
}

function closeProductDetail() {
    document.getElementById('product-detail-modal').classList.add('hidden');
    currentProduct = null;
}

function renderProductDetail() {
    if (!currentProduct) return;
    const p = currentProduct;
    const statusKey = p.status || 'active';
    const statusInfo = STATUS_CONFIG[statusKey] || STATUS_CONFIG.active;

    const stock = parseInt(p.stock) || 0;
    const safetyStock = parseInt(p.safety_stock) || 0;
    const isLowStock = stock <= safetyStock;
    const costPrice = parseFloat(p.cost_price) || 0;
    const listPrice = parseFloat(p.list_price) || 0;
    const sellingPrice = parseFloat(p.selling_price) || 0;
    const discount = parseFloat(p.discount) || 0;
    const actualPrice = sellingPrice * (1 - discount / 100);
    const grossProfit = actualPrice - costPrice;
    const grossMargin = actualPrice > 0 ? (grossProfit / actualPrice * 100) : 0;
    const stockValue = stock * costPrice;
    const stockSalesValue = stock * actualPrice;
    const shippedQty = parseInt(p.shipped_quantity) || 0;
    const shippedAmount = parseFloat(p.shipped_amount) || 0;

    const container = document.getElementById('product-detail-content');
    if (!container) return;

    container.innerHTML = `
        <!-- 头部信息 -->
        <div style="margin-bottom: 20px;">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;">
                <div>
                    <div style="font-family: var(--font-mono); font-size: 13px; color: var(--neon-cyan); text-shadow: 0 0 6px rgba(0,240,255,0.3); letter-spacing: 1px; margin-bottom: 6px;">
                        SKU: ${escapeHtml(p.sku || 'N/A')}
                    </div>
                    <div style="font-family: var(--font-display); font-size: 22px; font-weight: 700; color: var(--text-primary); letter-spacing: 1px;">
                        ${escapeHtml(p.name || '未命名产品')}
                    </div>
                </div>
                <span class="tag" style="border-color: ${statusInfo.color}; color: ${statusInfo.color}; background: ${statusInfo.color}20; text-shadow: 0 0 6px ${statusInfo.color}; font-size: 11px; padding: 6px 14px;">
                    ${statusInfo.icon} ${statusInfo.label}
                </span>
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); font-family: var(--font-mono);">
                <span style="color: var(--neon-magenta);">▸</span> ${escapeHtml(p.category || '未分类')}
                ${p.brand ? ` · 品牌: ${escapeHtml(p.brand)}` : ''}
                ${p.supplier ? ` · 供应商: ${escapeHtml(p.supplier)}` : ''}
            </div>
        </div>

        <!-- 库存概览 -->
        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 20px;">
            <div style="padding: 14px; background: rgba(0,240,255,0.05); border: 1px solid rgba(0,240,255,0.2); text-align: center; clip-path: polygon(0 0, 100% 0, 95% 100%, 5% 100%);">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; font-family: var(--font-display);">📊 当前库存</div>
                <div style="font-family: var(--font-display); font-size: 22px; font-weight: 900; color: ${isLowStock ? 'var(--neon-pink)' : 'var(--neon-cyan)'}; text-shadow: 0 0 8px currentColor;">
                    ${stock} ${p.unit || ''}
                </div>
                ${isLowStock ? '<div style="font-size: 9px; color: var(--neon-pink); margin-top: 4px; animation: blink 1s infinite;">⚠ 低库存预警</div>' : ''}
            </div>
            <div style="padding: 14px; background: rgba(255,242,0,0.05); border: 1px solid rgba(255,242,0,0.2); text-align: center; clip-path: polygon(0 0, 100% 0, 95% 100%, 5% 100%);">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; font-family: var(--font-display);">🛡 安全库存</div>
                <div style="font-family: var(--font-display); font-size: 22px; font-weight: 900; color: var(--neon-yellow); text-shadow: 0 0 8px var(--neon-yellow);">
                    ${safetyStock} ${p.unit || ''}
                </div>
            </div>
            <div style="padding: 14px; background: rgba(5,255,161,0.05); border: 1px solid rgba(5,255,161,0.2); text-align: center; clip-path: polygon(0 0, 100% 0, 95% 100%, 5% 100%);">
                <div style="font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; font-family: var(--font-display);">💰 库存价值</div>
                <div style="font-family: var(--font-mono); font-size: 16px; font-weight: 700; color: var(--neon-green); text-shadow: 0 0 6px rgba(5,255,161,0.4);">
                    ¥${stockValue.toFixed(2)}
                </div>
                <div style="font-size: 10px; color: var(--text-muted); margin-top: 2px;">销售价: ¥${stockSalesValue.toFixed(2)}</div>
            </div>
        </div>

        <!-- 价格分析 -->
        <div style="margin-bottom: 20px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-yellow); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 10px;">
                💎 价格分析
            </div>
            <div style="background: rgba(255,242,0,0.03); border: 1px solid rgba(255,242,0,0.15); padding: 14px 16px;">
                <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 12px;">
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">成本价</div>
                        <div style="font-family: var(--font-mono); font-size: 15px; color: var(--text-secondary);">¥${costPrice.toFixed(2)}</div>
                    </div>
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">定价</div>
                        <div style="font-family: var(--font-mono); font-size: 15px; color: var(--text-secondary); text-decoration: line-through;">¥${listPrice.toFixed(2)}</div>
                    </div>
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">售价</div>
                        <div style="font-family: var(--font-mono); font-size: 15px; color: var(--neon-cyan); text-shadow: 0 0 4px rgba(0,240,255,0.3);">¥${sellingPrice.toFixed(2)}</div>
                    </div>
                </div>
                <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; padding-top: 12px; border-top: 1px dashed rgba(255,242,0,0.15);">
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">折扣</div>
                        <div style="font-family: var(--font-mono); font-size: 15px; color: var(--neon-yellow);">${discount > 0 ? discount + '% OFF' : '无折扣'}</div>
                    </div>
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">单位毛利</div>
                        <div style="font-family: var(--font-mono); font-size: 15px; color: var(--neon-green);">¥${grossProfit.toFixed(2)}</div>
                    </div>
                    <div>
                        <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">毛利率</div>
                        <div style="font-family: var(--font-display); font-size: 18px; font-weight: 900; color: ${grossMargin >= 30 ? 'var(--neon-green)' : grossMargin >= 15 ? 'var(--neon-yellow)' : 'var(--neon-pink)'}; text-shadow: 0 0 8px currentColor;">
                            ${grossMargin.toFixed(1)}%
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- 出货统计 -->
        <div style="margin-bottom: 20px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-magenta); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 10px;">
                📤 出货统计
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
                <div style="padding: 12px; background: rgba(255,0,255,0.05); border: 1px solid rgba(255,0,255,0.2);">
                    <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">累计出货量</div>
                    <div style="font-family: var(--font-display); font-size: 20px; font-weight: 700; color: var(--neon-magenta); text-shadow: 0 0 6px rgba(255,0,255,0.4);">
                        ${shippedQty} ${p.unit || ''}
                    </div>
                </div>
                <div style="padding: 12px; background: rgba(0,240,255,0.05); border: 1px solid rgba(0,240,255,0.2);">
                    <div style="font-size: 10px; color: var(--text-muted); margin-bottom: 4px; font-family: var(--font-display); letter-spacing: 1px;">累计出货金额</div>
                    <div style="font-family: var(--font-mono); font-size: 18px; font-weight: 700; color: var(--neon-cyan); text-shadow: 0 0 6px rgba(0,240,255,0.4);">
                        ¥${shippedAmount.toFixed(2)}
                    </div>
                </div>
            </div>
        </div>

        <!-- 库存变动记录（溯源） -->
        <div style="margin-bottom: 20px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-green); letter-spacing: 1.5px; text-transform: uppercase;">
                    📊 库存变动记录
                </div>
                <div style="font-size: 10px; color: var(--text-muted); font-family: var(--font-mono);" id="stock-movement-count">
                    加载中...
                </div>
            </div>
            <div id="stock-movement-timeline" style="max-height: 280px; overflow-y: auto; padding-right: 8px;">
                <div style="text-align: center; padding: 20px; color: var(--text-muted); font-size: 12px;">
                    加载中...
                </div>
            </div>
        </div>

        <!-- 基本信息 -->
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-cyan); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 10px;">
                📋 基本信息
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px 16px;">
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">规格</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.spec || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">颜色</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.color || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">单位</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.unit || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">条形码</span>
                    <span style="font-size: 12px; color: var(--neon-cyan); font-family: var(--font-mono);">${escapeHtml(p.barcode || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">重量</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${p.weight ? escapeHtml(p.weight) + ' kg' : '--'}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">尺寸</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.dimensions || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">产地</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.origin || '--')}</span>
                </div>
                <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed rgba(0,240,255,0.1);">
                    <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">供应商</span>
                    <span style="font-size: 12px; color: var(--text-primary);">${escapeHtml(p.supplier || '--')}</span>
                </div>
            </div>
        </div>

        <!-- 描述 -->
        ${p.description ? `
        <div style="margin-bottom: 16px;">
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-magenta); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 8px;">
                📝 产品描述
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); padding: 10px 14px; background: rgba(255,0,255,0.03); border-left: 2px solid var(--neon-magenta); line-height: 1.6;">
                ${escapeHtml(p.description)}
            </div>
        </div>
        ` : ''}

        <!-- 备注 -->
        ${p.notes ? `
        <div>
            <div style="font-family: var(--font-display); font-size: 11px; color: var(--neon-yellow); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 8px;">
                📌 备注
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); padding: 10px 14px; background: rgba(255,242,0,0.03); border-left: 2px solid var(--neon-yellow); line-height: 1.6;">
                ${escapeHtml(p.notes)}
            </div>
        </div>
        ` : ''}
    `;
}

// ========== 新建产品 ==========

function openCreateProduct() {
    const categoryOptions = allCategories.map(c => {
        const val = typeof c === 'object' ? (c.name || c.key || c) : c;
        const label = typeof c === 'object' ? (c.label || c.name || c.key || c) : c;
        return `<option value="${escapeHtml(val)}">${escapeHtml(label)}</option>`;
    }).join('');

    const statusOptions = Object.entries(STATUS_CONFIG).map(([key, val]) =>
        `<option value="${key}">${val.icon} ${val.label}</option>`
    ).join('');

    const content = `
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">产品编号 (SKU)</label>
                <input type="text" class="form-input" id="new-product-sku" placeholder="如：PRD-001">
            </div>
            <div class="form-group">
                <label class="form-label">产品名称</label>
                <input type="text" class="form-input" id="new-product-name" placeholder="产品名称">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">分类</label>
                <select class="form-select" id="new-product-category">
                    <option value="">选择分类</option>
                    ${categoryOptions}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label">品牌</label>
                <input type="text" class="form-input" id="new-product-brand" placeholder="品牌名称">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">规格</label>
                <input type="text" class="form-input" id="new-product-spec" placeholder="如：XL / 500ml">
            </div>
            <div class="form-group">
                <label class="form-label">颜色</label>
                <input type="text" class="form-input" id="new-product-color" placeholder="如：黑色">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">单位</label>
                <input type="text" class="form-input" id="new-product-unit" placeholder="如：件 / 个 / kg">
            </div>
            <div class="form-group">
                <label class="form-label">条形码</label>
                <input type="text" class="form-input" id="new-product-barcode" placeholder="条形码">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">成本价</label>
                <input type="number" class="form-input" id="new-product-cost" placeholder="0.00" step="0.01">
            </div>
            <div class="form-group">
                <label class="form-label">定价 (原价)</label>
                <input type="number" class="form-input" id="new-product-list-price" placeholder="0.00" step="0.01">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">售价</label>
                <input type="number" class="form-input" id="new-product-selling-price" placeholder="0.00" step="0.01">
            </div>
            <div class="form-group">
                <label class="form-label">折扣 (%)</label>
                <input type="number" class="form-input" id="new-product-discount" placeholder="0" min="0" max="100">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">初始库存</label>
                <input type="number" class="form-input" id="new-product-stock" placeholder="0" min="0">
            </div>
            <div class="form-group">
                <label class="form-label">安全库存</label>
                <input type="number" class="form-input" id="new-product-safety-stock" placeholder="10" min="0">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">状态</label>
                <select class="form-select" id="new-product-status">
                    ${statusOptions}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label">供应商</label>
                <input type="text" class="form-input" id="new-product-supplier" placeholder="供应商名称">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label class="form-label">重量 (kg)</label>
                <input type="number" class="form-input" id="new-product-weight" placeholder="0.00" step="0.01">
            </div>
            <div class="form-group">
                <label class="form-label">尺寸</label>
                <input type="text" class="form-input" id="new-product-dimensions" placeholder="如：20x15x10cm">
            </div>
        </div>
        <div class="form-group">
            <label class="form-label">产地</label>
            <input type="text" class="form-input" id="new-product-origin" placeholder="如：中国深圳">
        </div>
        <div class="form-group">
            <label class="form-label">产品描述</label>
            <textarea class="form-textarea" id="new-product-description" rows="2" placeholder="产品详细描述..."></textarea>
        </div>
        <div class="form-group">
            <label class="form-label">备注</label>
            <textarea class="form-textarea" id="new-product-notes" rows="2" placeholder="备注信息..."></textarea>
        </div>
    `;

    document.getElementById('create-product-content').innerHTML = content;
    // 确保按钮为新建模式
    editingProductId = null;
    const titleEl = document.getElementById('create-product-title');
    if (titleEl) titleEl.textContent = '🛒 新建产品';
    const submitBtn = document.getElementById('create-product-submit');
    if (submitBtn) {
        submitBtn.textContent = '创建产品';
        submitBtn.onclick = createProduct;
        submitBtn.disabled = false;
    }
    document.getElementById('create-product-modal').classList.remove('hidden');
}

function closeCreateProduct() {
    document.getElementById('create-product-modal').classList.add('hidden');
    // 重置为新建模式
    editingProductId = null;
    const titleEl = document.getElementById('create-product-title');
    if (titleEl) titleEl.textContent = '🛒 新建产品';
    const submitBtn = document.getElementById('create-product-submit');
    if (submitBtn) {
        submitBtn.textContent = '创建产品';
        submitBtn.onclick = createProduct;
    }
}

async function createProduct() {
    const name = document.getElementById('new-product-name').value.trim();
    if (!name) {
        showToast('请输入产品名称', 'error');
        return;
    }

    const data = {
        sku: document.getElementById('new-product-sku').value.trim(),
        name: name,
        category: document.getElementById('new-product-category').value,
        brand: document.getElementById('new-product-brand').value.trim(),
        spec: document.getElementById('new-product-spec').value.trim(),
        color: document.getElementById('new-product-color').value.trim(),
        unit: document.getElementById('new-product-unit').value.trim(),
        barcode: document.getElementById('new-product-barcode').value.trim(),
        cost_price: parseFloat(document.getElementById('new-product-cost').value) || 0,
        list_price: parseFloat(document.getElementById('new-product-list-price').value) || 0,
        selling_price: parseFloat(document.getElementById('new-product-selling-price').value) || 0,
        discount: parseFloat(document.getElementById('new-product-discount').value) || 0,
        stock: parseInt(document.getElementById('new-product-stock').value) || 0,
        safety_stock: parseInt(document.getElementById('new-product-safety-stock').value) || 0,
        status: document.getElementById('new-product-status').value,
        supplier: document.getElementById('new-product-supplier').value.trim(),
        weight: parseFloat(document.getElementById('new-product-weight').value) || null,
        dimensions: document.getElementById('new-product-dimensions').value.trim(),
        origin: document.getElementById('new-product-origin').value.trim(),
        description: document.getElementById('new-product-description').value.trim(),
        notes: document.getElementById('new-product-notes').value.trim(),
    };

    try {
        await api('/api/products', { method: 'POST', body: data });
        showToast('产品创建成功', 'success');
        closeCreateProduct();
        loadAllData();
    } catch (err) {}
}

// ========== 库存变动 ==========

function openStockMovement(productId, type) {
    currentMovementProductId = productId;
    const product = allProducts.find(p => p.id === productId);
    if (!product) return;

    document.getElementById('movement-product-name').textContent = `${product.sku || ''} - ${product.name || '未知产品'}`;
    document.getElementById('movement-type').value = type || 'in';
    document.getElementById('movement-quantity').value = '';
    document.getElementById('movement-notes').value = '';

    updateMovementModalTitle(type);
    document.getElementById('stock-movement-modal').classList.remove('hidden');
}

function openStockMovementFromDetail(type) {
    if (!currentProduct) return;
    openStockMovement(currentProduct.id, type);
    // 关闭详情弹窗
    closeProductDetail();
}

function updateMovementModalTitle(type) {
    const config = MOVEMENT_CONFIG[type] || MOVEMENT_CONFIG.in;
    document.getElementById('movement-modal-title').textContent = `${config.icon} ${config.label}`;
}

function closeStockMovement() {
    document.getElementById('stock-movement-modal').classList.add('hidden');
    currentMovementProductId = null;
}

// ========== 库存变动记录时间线 ==========

let currentStockMovements = [];

async function loadStockMovements(productId) {
    try {
        const movements = await api(`/api/products/${productId}/movements`);
        currentStockMovements = movements;
        renderStockMovementTimeline(movements);
    } catch (err) {
        document.getElementById('stock-movement-timeline').innerHTML =
            '<div style="text-align: center; padding: 20px; color: var(--text-muted); font-size: 12px;">加载失败</div>';
    }
}

function renderStockMovementTimeline(movements) {
    const container = document.getElementById('stock-movement-timeline');
    const countEl = document.getElementById('stock-movement-count');
    if (!container) return;

    if (countEl) {
        countEl.textContent = `共 ${movements.length} 条记录`;
    }

    if (!movements || movements.length === 0) {
        container.innerHTML = `
            <div style="text-align: center; padding: 24px 0;">
                <div style="font-size: 32px; margin-bottom: 8px; opacity: 0.3;">📊</div>
                <div style="font-size: 12px; color: var(--text-muted);">暂无库存变动记录</div>
            </div>
        `;
        return;
    }

    container.innerHTML = movements.map((m, idx) => {
        const typeConfig = MOVEMENT_CONFIG[m.movement_type] || { label: '变动', icon: '📦', color: '#888' };
        const isPositive = typeConfig.positive;
        const qtyPrefix = isPositive ? '+' : (isPositive === false ? '-' : '');
        const dateStr = formatDate(m.created_at);
        // 正确解析 UTC 时间为本地时间
        let timeStr = '';
        let fullDateStr = '';
        if (m.created_at) {
            let ts = m.created_at;
            if (!/Z|[+-]\d{2}:?\d{2}$/.test(ts)) ts += 'Z';
            const d = new Date(ts);
            timeStr = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false });
            fullDateStr = d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
        }

        return `
            <div class="stock-movement-item" style="position: relative; padding-left: 24px; padding-bottom: 14px; margin-bottom: 2px;">
                <!-- 时间线 -->
                ${idx < movements.length - 1 ? `
                    <div style="position: absolute; left: 7px; top: 22px; bottom: -4px; width: 1px;
                         background: linear-gradient(180deg, ${typeConfig.color}60, transparent);"></div>
                ` : ''}
                <!-- 节点 -->
                <div style="position: absolute; left: 0; top: 6px; width: 14px; height: 14px;
                     background: var(--bg-primary); border: 2px solid ${typeConfig.color};
                     transform: rotate(45deg); box-shadow: 0 0 6px ${typeConfig.color}80;"></div>

                <!-- 内容卡片 -->
                <div style="background: ${typeConfig.color}08; border: 1px solid ${typeConfig.color}30;
                     padding: 10px 12px; clip-path: polygon(0 0, calc(100% - 8px) 0, 100% 8px, 100% 100%, 8px 100%, 0 calc(100% - 8px));">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px;">
                        <div>
                            <span style="font-size: 11px; padding: 2px 8px; border: 1px solid ${typeConfig.color};
                                 color: ${typeConfig.color}; font-family: var(--font-display); letter-spacing: 0.5px;
                                 text-shadow: 0 0 4px ${typeConfig.color}; background: ${typeConfig.color}15;">
                                ${typeConfig.icon} ${m.movement_type_label || typeConfig.label}
                            </span>
                            <span style="font-family: var(--font-mono); font-size: 16px; font-weight: 700;
                                 color: ${typeConfig.color}; text-shadow: 0 0 6px ${typeConfig.color}80; margin-left: 10px;">
                                ${qtyPrefix}${m.quantity} ${currentProduct?.unit || ''}
                            </span>
                        </div>
                        <div style="text-align: right; font-family: var(--font-mono); font-size: 10px; color: var(--text-muted);" title="${dateStr}">
                            <div>${fullDateStr}</div>
                            <div style="color: var(--neon-cyan); text-shadow: 0 0 4px rgba(0,240,255,0.5);">${timeStr}</div>
                        </div>
                    </div>

                    <div style="font-size: 11px; color: var(--text-secondary); margin-bottom: 6px; font-family: var(--font-mono);">
                        变动前: <span style="color: var(--text-muted);">${m.before_stock}</span>
                        <span style="color: var(--neon-cyan); margin: 0 4px;">→</span>
                        变动后: <span style="color: var(--neon-green);">${m.after_stock}</span>
                        ${m.unit_price > 0 ? `<span style="margin-left: 10px;">单价: ¥${m.unit_price.toFixed(2)}</span>` : ''}
                        ${m.total_amount > 0 ? `<span style="color: var(--neon-yellow);"> 总额: ¥${m.total_amount.toFixed(2)}</span>` : ''}
                    </div>

                    ${m.reason ? `
                    <div style="font-size: 11px; color: var(--text-secondary);">
                        <span style="color: var(--neon-magenta);">▸</span> ${escapeHtml(m.reason)}
                    </div>
                    ` : ''}

                    <div style="display: flex; gap: 12px; margin-top: 6px; font-size: 10px; color: var(--text-muted); font-family: var(--font-mono);">
                        ${m.operator ? `<span>👤 ${escapeHtml(m.operator)}</span>` : ''}
                        ${m.reference_no ? `<span>📎 ${escapeHtml(m.reference_no)}</span>` : ''}
                    </div>
                </div>
            </div>
        `;
    }).join('');
}

async function submitStockMovement() {
    if (!currentMovementProductId) return;

    const quantity = parseInt(document.getElementById('movement-quantity').value);
    if (!quantity || quantity <= 0) {
        showToast('请输入有效的数量', 'error');
        return;
    }

    const type = document.getElementById('movement-type').value;
    const notes = document.getElementById('movement-notes').value.trim();

    try {
        await api(`/api/products/${currentMovementProductId}/movements`, {
            method: 'POST',
            body: {
                movement_type: type,
                quantity: quantity,
                reason: notes,
                operator: '管理员',
            }
        });
        showToast(`库存${MOVEMENT_CONFIG[type]?.label || '变动'}成功`, 'success');
        closeStockMovement();
        loadAllData();

        // 如果详情页打开了，也刷新详情和变动记录
        if (currentProduct && currentProduct.id === currentMovementProductId) {
            const updated = await api(`/api/products/${currentMovementProductId}`);
            currentProduct = updated;
            renderProductDetail();
            document.getElementById('product-detail-modal').classList.remove('hidden');
            // 刷新库存变动时间线
            loadStockMovements(currentMovementProductId);
        }
    } catch (err) {}
}

// ========== 工具函数 ==========

function formatNumber(num) {
    if (num === null || num === undefined) return '0';
    const n = Number(num);
    if (isNaN(n)) return '0';
    if (n >= 10000) {
        return (n / 10000).toFixed(2) + '万';
    }
    return n.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// ========== CSS 动画 ==========

const style = document.createElement('style');
style.textContent = `
    @keyframes blink {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.4; }
    }
    @keyframes statPulse {
        0%, 100% { text-shadow: 0 0 8px var(--neon-pink), 0 0 16px var(--neon-pink); }
        50% { text-shadow: 0 0 15px var(--neon-pink), 0 0 30px var(--neon-pink); }
    }

    /* 销售排行榜 */
    .ranking-panel {
        background: rgba(0, 0, 0, 0.3);
        border: 1px solid rgba(0, 240, 255, 0.15);
        clip-path: polygon(0 0, calc(100% - 12px) 0, 100% 12px, 100% 100%, 12px 100%, 0 calc(100% - 12px));
        padding: 14px;
        position: relative;
    }
    .ranking-panel::before {
        content: '';
        position: absolute;
        left: 0; top: 0; bottom: 0;
        width: 3px;
        background: linear-gradient(180deg, var(--neon-cyan), var(--neon-magenta));
        box-shadow: 0 0 8px var(--neon-cyan);
    }
    .ranking-panel-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-family: var(--font-display);
        font-size: 12px;
        letter-spacing: 1px;
        margin-bottom: 10px;
        padding-bottom: 8px;
        border-bottom: 1px dashed rgba(0, 240, 255, 0.2);
        text-shadow: 0 0 4px currentColor;
    }
    .ranking-panel-sub {
        font-size: 10px;
        color: var(--text-muted);
        font-family: var(--font-mono);
        text-shadow: none;
        letter-spacing: 0;
    }
    .ranking-list {
        max-height: 320px;
        overflow-y: auto;
    }
    .ranking-item {
        display: grid;
        grid-template-columns: 28px 1fr auto;
        gap: 10px;
        align-items: center;
        padding: 8px 6px;
        border-bottom: 1px dashed rgba(0, 240, 255, 0.08);
        transition: all 0.2s ease;
        cursor: pointer;
    }
    .ranking-item:hover {
        background: rgba(0, 240, 255, 0.06);
    }
    .ranking-rank {
        width: 24px;
        height: 24px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-family: var(--font-display);
        font-weight: 900;
        font-size: 11px;
        clip-path: polygon(30% 0%, 70% 0%, 100% 30%, 100% 70%, 70% 100%, 30% 100%, 0% 70%, 0% 30%);
        color: #fff;
        text-shadow: 0 0 4px rgba(0,0,0,0.5);
    }
    .ranking-rank.rank-1 { background: linear-gradient(135deg, #ffd700, #ff8c00); box-shadow: 0 0 8px #ffd700; }
    .ranking-rank.rank-2 { background: linear-gradient(135deg, #c0c0c0, #808080); box-shadow: 0 0 6px #c0c0c0; }
    .ranking-rank.rank-3 { background: linear-gradient(135deg, #cd7f32, #8b4513); box-shadow: 0 0 6px #cd7f32; }
    .ranking-rank.rank-normal { background: rgba(0, 240, 255, 0.2); color: var(--neon-cyan); }
    .ranking-rank.rank-low { background: rgba(255, 42, 109, 0.2); color: var(--neon-pink); }

    .ranking-info { min-width: 0; }
    .ranking-name {
        font-size: 12px;
        font-weight: 600;
        color: var(--text-primary);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        margin-bottom: 3px;
    }
    .ranking-sku {
        font-size: 10px;
        color: var(--neon-cyan);
        font-family: var(--font-mono);
        opacity: 0.7;
    }
    .ranking-stats {
        text-align: right;
        font-family: var(--font-mono);
    }
    .ranking-qty {
        font-size: 14px;
        font-weight: 700;
        margin-bottom: 2px;
    }
    .ranking-qty.top { color: var(--neon-green); text-shadow: 0 0 4px rgba(5, 255, 161, 0.4); }
    .ranking-qty.low { color: var(--neon-pink); text-shadow: 0 0 4px rgba(255, 42, 109, 0.4); }
    .ranking-amount {
        font-size: 10px;
        color: var(--neon-yellow);
    }
    .ranking-progress {
        grid-column: 2 / span 2;
        height: 3px;
        background: rgba(0, 240, 255, 0.1);
        margin-top: 4px;
        position: relative;
    }
    .ranking-progress-bar {
        position: absolute;
        left: 0; top: 0;
        height: 100%;
        box-shadow: 0 0 4px currentColor;
    }

    /* 周期切换按钮 */
    .ranking-period-tabs { display: flex; }
    .ranking-tab {
        padding: 5px 14px;
        font-size: 11px;
        font-family: var(--font-display);
        letter-spacing: 1px;
        background: transparent;
        border: none;
        color: var(--text-muted);
        cursor: pointer;
        transition: all 0.2s ease;
    }
    .ranking-tab:hover { color: var(--neon-cyan); }
    .ranking-tab.active {
        color: var(--neon-cyan);
        background: rgba(0, 240, 255, 0.15);
        text-shadow: 0 0 6px rgba(0, 240, 255, 0.5);
    }

    .zero-sale-badge {
        font-size: 9px;
        padding: 1px 5px;
        border: 1px solid var(--neon-pink);
        color: var(--neon-pink);
        font-family: var(--font-display);
        letter-spacing: 0.5px;
        margin-left: 6px;
        animation: blink 1.5s ease-in-out infinite;
    }
`;
document.head.appendChild(style);

// ========== 销售排行榜 ==========

function switchSalesPeriod(period) {
    currentSalesPeriod = period;
    document.querySelectorAll('.ranking-tab').forEach(tab => {
        tab.classList.toggle('active', tab.dataset.period === period);
    });
    loadSalesRanking(period);
}

async function loadSalesRanking(period) {
    try {
        const data = await api(`/api/products/sales-ranking?period=${period}`);
        currentSalesData = data;
        renderSalesRanking(data);
    } catch (err) {
        console.error('加载销售排行失败:', err);
    }
}

function renderSalesRanking(data) {
    const topList = document.getElementById('top-sellers-list');
    const lowList = document.getElementById('low-sellers-list');
    const topSub = document.getElementById('top-sellers-sub');
    const lowSub = document.getElementById('low-sellers-sub');

    if (!topList || !lowList) return;

    const topSellers = data.top_sellers || [];
    const lowSellers = data.low_sellers || [];
    const zeroSales = data.zero_sales || [];

    // 畅销榜副标题
    if (topSub) {
        topSub.textContent = `${data.total_quantity || 0} 件 / ¥${formatNumber(Math.round(data.total_amount || 0))}`;
    }
    // 滞销榜副标题
    if (lowSub) {
        const lowCount = lowSellers.length + zeroSales.length;
        lowSub.textContent = `${lowCount} 款需关注`;
    }

    // 计算最大销量用于进度条
    const maxQty = topSellers.length > 0 ? topSellers[0].quantity : 1;

    // 畅销榜
    if (topSellers.length === 0) {
        topList.innerHTML = `
            <div style="text-align: center; padding: 30px;">
                <div style="font-size: 32px; margin-bottom: 8px; opacity: 0.3;">📊</div>
                <div style="font-size: 12px; color: var(--text-muted);">暂无销售数据</div>
            </div>
        `;
    } else {
        topList.innerHTML = topSellers.map((p, idx) => {
            const rankClass = idx === 0 ? 'rank-1' : idx === 1 ? 'rank-2' : idx === 2 ? 'rank-3' : 'rank-normal';
            const progressPct = (p.quantity / maxQty * 100).toFixed(1);
            return `
                <div class="ranking-item" onclick="openProductDetail(${p.product_id})">
                    <div class="ranking-rank ${rankClass}">${idx + 1}</div>
                    <div class="ranking-info">
                        <div class="ranking-name">${escapeHtml(p.name)}</div>
                        <div class="ranking-sku">${escapeHtml(p.sku)} · ${escapeHtml(p.category || '未分类')}</div>
                    </div>
                    <div class="ranking-stats">
                        <div class="ranking-qty top">${p.quantity} <span style="font-size:10px; font-weight:400;">件</span></div>
                        <div class="ranking-amount">¥${formatNumber(Math.round(p.amount))}</div>
                    </div>
                    <div class="ranking-progress">
                        <div class="ranking-progress-bar" style="width: ${progressPct}%; background: linear-gradient(90deg, var(--neon-green), var(--neon-cyan)); color: var(--neon-green);"></div>
                    </div>
                </div>
            `;
        }).join('');
    }

    // 滞销榜：低销量 + 零销量
    const allLowItems = [];
    // 零销量的排在前面（按库存价值排序）
    zeroSales.forEach(p => {
        allLowItems.push({ ...p, is_zero: true });
    });
    // 然后是有销量但最低的
    lowSellers.forEach(p => {
        allLowItems.push({ ...p, is_zero: false });
    });

    if (allLowItems.length === 0) {
        lowList.innerHTML = `
            <div style="text-align: center; padding: 30px;">
                <div style="font-size: 32px; margin-bottom: 8px; opacity: 0.3;">✅</div>
                <div style="font-size: 12px; color: var(--text-muted);">暂无滞销产品</div>
            </div>
        `;
    } else {
        const displayItems = allLowItems.slice(0, 10);
        // 计算最大值用于进度条（零销量用库存价值对比）
        const maxInvValue = Math.max(...displayItems.map(p => p.is_zero ? p.inventory_value : 0)) || 1;

        lowList.innerHTML = displayItems.map((p, idx) => {
            const rankClass = 'rank-low';
            if (p.is_zero) {
                // 零销量产品
                return `
                    <div class="ranking-item" onclick="openProductDetail(${p.product_id})">
                        <div class="ranking-rank ${rankClass}">!</div>
                        <div class="ranking-info">
                            <div class="ranking-name">
                                ${escapeHtml(p.name)}
                                <span class="zero-sale-badge">零销量</span>
                            </div>
                            <div class="ranking-sku">${escapeHtml(p.sku)} · 库存 ${p.stock} 件</div>
                        </div>
                        <div class="ranking-stats">
                            <div class="ranking-qty low">0 <span style="font-size:10px; font-weight:400;">件</span></div>
                            <div class="ranking-amount" style="color: var(--neon-pink);">占用 ¥${formatNumber(Math.round(p.inventory_value))}</div>
                        </div>
                        <div class="ranking-progress">
                            <div class="ranking-progress-bar" style="width: ${(p.inventory_value / maxInvValue * 100).toFixed(1)}%; background: linear-gradient(90deg, var(--neon-pink), var(--neon-magenta)); color: var(--neon-pink);"></div>
                        </div>
                    </div>
                `;
            } else {
                // 低销量产品
                const maxLowQty = Math.max(...displayItems.filter(x => !x.is_zero).map(x => x.quantity)) || 1;
                return `
                    <div class="ranking-item" onclick="openProductDetail(${p.product_id})">
                        <div class="ranking-rank ${rankClass}">${idx + 1}</div>
                        <div class="ranking-info">
                            <div class="ranking-name">${escapeHtml(p.name)}</div>
                            <div class="ranking-sku">${escapeHtml(p.sku)} · ${escapeHtml(p.category || '未分类')}</div>
                        </div>
                        <div class="ranking-stats">
                            <div class="ranking-qty low">${p.quantity} <span style="font-size:10px; font-weight:400;">件</span></div>
                            <div class="ranking-amount">¥${formatNumber(Math.round(p.amount))}</div>
                        </div>
                        <div class="ranking-progress">
                            <div class="ranking-progress-bar" style="width: ${(p.quantity / maxLowQty * 100).toFixed(1)}%; background: linear-gradient(90deg, var(--neon-pink), var(--neon-magenta)); color: var(--neon-pink);"></div>
                        </div>
                    </div>
                `;
            }
        }).join('');
    }
}

// ========== 批量入库 ==========

let batchParseResult = { valid: [], errors: [], totalLines: 0, totalQty: 0, totalAmount: 0 };

function openBatchIn() {
    document.getElementById('batch-in-modal').classList.remove('hidden');
    document.getElementById('batch-input').value = '';
    batchParseResult = { valid: [], errors: [], totalLines: 0, totalQty: 0, totalAmount: 0 };
    updateBatchPreview();
    setTimeout(() => document.getElementById('batch-input').focus(), 100);
}

function closeBatchIn() {
    document.getElementById('batch-in-modal').classList.add('hidden');
}

function fillBatchExample() {
    // 用真实存在的 SKU 作为示例
    const examples = allProducts.slice(0, 4).map(p => `${p.sku} ${Math.floor(Math.random() * 20) + 5}`).join('\n');
    document.getElementById('batch-input').value = examples;
    parseBatchInput();
}

function parseBatchInput() {
    const text = document.getElementById('batch-input').value.trim();
    if (!text) {
        batchParseResult = { valid: [], errors: [], totalLines: 0, totalQty: 0, totalAmount: 0 };
        updateBatchPreview();
        return;
    }

    // 按分号、换行分割行
    const lines = text.split(/[;\n]+/).map(l => l.trim()).filter(l => l);
    const skuMap = {}; // sku -> quantity
    const errors = [];
    let totalQty = 0;
    let totalAmount = 0;
    const valid = [];

    lines.forEach((line, idx) => {
        // 尝试多种分隔符：冒号、等号、逗号、空格、制表符
        let parts = null;
        if (line.includes(':')) {
            parts = line.split(':');
        } else if (line.includes('=')) {
            parts = line.split('=');
        } else if (line.includes(',')) {
            parts = line.split(',');
        } else if (line.includes('\t')) {
            parts = line.split('\t');
        } else {
            // 空格分隔（取最后一个数字为数量，前面为 SKU）
            const match = line.match(/^(.+?)\s+(\d+)$/);
            if (match) {
                parts = [match[1], match[2]];
            }
        }

        if (!parts || parts.length < 2) {
            errors.push({ line: idx + 1, raw: line, error: '无法解析格式' });
            return;
        }

        const sku = parts[0].trim();
        const qtyStr = parts[1].trim();
        const qty = parseInt(qtyStr);

        if (!sku) {
            errors.push({ line: idx + 1, raw: line, error: 'SKU 不能为空' });
            return;
        }

        if (isNaN(qty) || qty <= 0) {
            errors.push({ line: idx + 1, raw: line, error: `数量 "${qtyStr}" 不合法` });
            return;
        }

        // 查找产品
        const product = allProducts.find(p => p.sku === sku || p.sku.toLowerCase() === sku.toLowerCase());
        if (!product) {
            errors.push({ line: idx + 1, sku: sku, quantity: qty, error: '产品不存在' });
            return;
        }

        // 同 SKU 累加
        if (sku in skuMap) {
            skuMap[sku].quantity += qty;
        } else {
            skuMap[sku] = { product, quantity: qty };
        }
    });

    // 构建有效列表
    Object.values(skuMap).forEach(item => {
        const unitPrice = item.product.cost_price || 0;
        const amount = item.quantity * unitPrice;
        valid.push({
            sku: item.product.sku,
            name: item.product.name,
            quantity: item.quantity,
            current_stock: item.product.stock,
            after_stock: item.product.stock + item.quantity,
            unit_price: unitPrice,
            total_amount: amount,
            category: item.product.category,
            // 警告：库存翻倍以上
            warning: item.quantity > item.product.stock && item.product.stock > 0 ? '入库量超过现有库存' : null,
        });
        totalQty += item.quantity;
        totalAmount += amount;
    });

    batchParseResult = {
        valid: valid,
        errors: errors,
        totalLines: lines.length,
        totalQty: totalQty,
        totalAmount: totalAmount,
    };

    updateBatchPreview();
}

function updateBatchPreview() {
    const summaryEl = document.getElementById('batch-parse-summary');
    const containerEl = document.getElementById('batch-preview-container');
    const tableEl = document.getElementById('batch-preview-table');
    const submitBtn = document.getElementById('batch-submit-btn');

    const { valid, errors, totalLines, totalQty, totalAmount } = batchParseResult;
    const hasContent = totalLines > 0;

    // 统计条
    if (summaryEl) {
        summaryEl.style.display = hasContent ? 'block' : 'none';
        document.getElementById('batch-total-lines').textContent = totalLines;
        document.getElementById('batch-valid-count').textContent = valid.length;
        document.getElementById('batch-total-qty').textContent = formatNumber(totalQty);
        document.getElementById('batch-total-amount').textContent = '¥' + formatNumber(Math.round(totalAmount));
        document.getElementById('batch-error-count').textContent = errors.length;
    }

    // 预览表格
    if (!hasContent || (valid.length === 0 && errors.length === 0)) {
        containerEl.style.display = 'none';
        submitBtn.disabled = true;
        return;
    }

    containerEl.style.display = 'block';

    let html = '';

    // 表头
    html += `
        <div style="display: grid; grid-template-columns: 40px 1fr 70px 80px 80px 90px 90px 70px;
             padding: 8px 10px; background: rgba(0,240,255,0.08); font-size: 10px;
             font-family: var(--font-display); letter-spacing: 0.5px; color: var(--neon-cyan);
             border-bottom: 1px solid rgba(0,240,255,0.2); position: sticky; top: 0; z-index: 1;">
            <div>状态</div>
            <div>产品 / SKU</div>
            <div style="text-align: right;">入库量</div>
            <div style="text-align: right;">当前库存</div>
            <div style="text-align: right;">入库后</div>
            <div style="text-align: right;">单价</div>
            <div style="text-align: right;">小计</div>
            <div style="text-align: center;">提示</div>
        </div>
    `;

    // 有效行
    valid.forEach((item, idx) => {
        const statusIcon = item.warning ? '⚠️' : '✅';
        const statusColor = item.warning ? 'var(--neon-yellow)' : 'var(--neon-green)';
        const rowBg = idx % 2 === 0 ? 'rgba(0,0,0,0.2)' : 'transparent';

        html += `
            <div style="display: grid; grid-template-columns: 40px 1fr 70px 80px 80px 90px 90px 70px;
                 padding: 8px 10px; font-size: 11px; align-items: center;
                 background: ${rowBg}; border-bottom: 1px solid rgba(0,240,255,0.06);">
                <div style="color: ${statusColor}; text-shadow: 0 0 4px ${statusColor};">${statusIcon}</div>
                <div>
                    <div style="color: var(--text-primary); font-weight: 600;">${escapeHtml(item.name)}</div>
                    <div style="font-size: 10px; color: var(--neon-cyan); font-family: var(--font-mono);">${escapeHtml(item.sku)}</div>
                </div>
                <div style="text-align: right; color: var(--neon-green); font-family: var(--font-mono); font-weight: 700;">+${item.quantity}</div>
                <div style="text-align: right; color: var(--text-secondary); font-family: var(--font-mono);">${item.current_stock}</div>
                <div style="text-align: right; color: var(--neon-cyan); font-family: var(--font-mono); font-weight: 600;">${item.after_stock}</div>
                <div style="text-align: right; color: var(--text-secondary); font-family: var(--font-mono);">¥${item.unit_price.toFixed(0)}</div>
                <div style="text-align: right; color: var(--neon-yellow); font-family: var(--font-mono); font-weight: 600;">¥${formatNumber(Math.round(item.total_amount))}</div>
                <div style="text-align: center; font-size: 10px; color: ${item.warning ? 'var(--neon-yellow)' : 'var(--text-muted)'};">
                    ${item.warning || '—'}
                </div>
            </div>
        `;
    });

    // 错误行
    errors.forEach(err => {
        html += `
            <div style="display: grid; grid-template-columns: 40px 1fr 70px 80px 80px 90px 90px 70px;
                 padding: 8px 10px; font-size: 11px; align-items: center;
                 background: rgba(255,42,109,0.08); border-bottom: 1px solid rgba(255,42,109,0.15);">
                <div style="color: var(--neon-pink); text-shadow: 0 0 4px var(--neon-pink);">❌</div>
                <div>
                    <div style="color: var(--neon-pink);">${escapeHtml(err.raw || err.sku || '未知')}</div>
                    <div style="font-size: 10px; color: var(--neon-pink); opacity: 0.7;">第 ${err.line} 行</div>
                </div>
                <div style="text-align: right; color: var(--neon-pink); font-family: var(--font-mono);">${err.quantity || '—'}</div>
                <div colspan="5" style="grid-column: 4 / span 5; color: var(--neon-pink); font-size: 10px;">
                    ⚠ ${err.error}
                </div>
            </div>
        `;
    });

    // 合计行
    html += `
        <div style="display: grid; grid-template-columns: 40px 1fr 70px 80px 80px 90px 90px 70px;
             padding: 10px; background: rgba(5,255,161,0.08); border-top: 1px solid rgba(5,255,161,0.3);
             font-size: 11px; font-weight: 700; position: sticky; bottom: 0;">
            <div></div>
            <div style="color: var(--neon-green); font-family: var(--font-display); letter-spacing: 0.5px;">合 计 (${valid.length} 项)</div>
            <div style="text-align: right; color: var(--neon-green); font-family: var(--font-mono);">+${formatNumber(totalQty)}</div>
            <div colspan="3"></div>
            <div style="text-align: right; color: var(--neon-yellow); font-family: var(--font-mono); text-shadow: 0 0 4px rgba(255,242,0,0.5);">¥${formatNumber(Math.round(totalAmount))}</div>
            <div></div>
        </div>
    `;

    tableEl.innerHTML = html;

    // 提交按钮状态：有错误就禁用
    submitBtn.disabled = valid.length === 0 || errors.length > 0;
    if (!submitBtn.disabled) {
        submitBtn.style.borderColor = 'var(--neon-green)';
        submitBtn.style.color = 'var(--neon-green)';
        submitBtn.style.boxShadow = '0 0 8px rgba(5,255,161,0.3)';
    } else {
        submitBtn.style.boxShadow = 'none';
    }
}

async function submitBatchIn() {
    const { valid } = batchParseResult;
    if (valid.length === 0) return;

    const reason = document.getElementById('batch-reason').value;
    const operator = document.getElementById('batch-operator').value;

    const btn = document.getElementById('batch-submit-btn');
    btn.disabled = true;
    btn.textContent = '⏳ 处理中...';

    try {
        const result = await api('/api/products/batch-in', {
            method: 'POST',
            body: {
                items: valid.map(v => ({ sku: v.sku, quantity: v.quantity })),
                reason: reason,
                operator: operator,
            }
        });

        showToast(`批量入库成功！${result.success.length} 项 / ${result.total_quantity} 件 / ¥${formatNumber(Math.round(result.total_amount))}`, 'success');

        // 显示结果
        const batchNo = result.batch_no;
        alert(`批量入库完成！\n\n批次号: ${batchNo}\n成功: ${result.success.length} 项\n总数量: ${result.total_quantity} 件\n总金额: ¥${formatNumber(Math.round(result.total_amount))}\n${result.failed.length > 0 ? '\n失败: ' + result.failed.length + ' 项' : ''}`);

        closeBatchIn();
        loadAllData();
    } catch (err) {
        showToast('批量入库失败: ' + (err.message || '未知错误'), 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = '📥 确认批量入库';
    }
}

// ========== 编辑产品（复用创建弹窗） ==========

let editingProductId = null;

function openProductModal(productId) {
    // 先打开弹窗（openCreateProduct 会重置为新建模式）
    openCreateProduct();
    // 然后再设置编辑状态（覆盖新建模式的重置）
    editingProductId = productId;

    // 修改弹窗标题
    const titleEl = document.getElementById('create-product-title');
    if (titleEl) titleEl.textContent = '✏️ 编辑产品';

    // 修改按钮：改为调用更新函数
    const submitBtn = document.getElementById('create-product-submit');
    if (submitBtn) {
        submitBtn.textContent = '💾 保存修改';
        submitBtn.onclick = updateProduct;
    }

    // 加载产品数据并填充表单
    api(`/api/products/${productId}`).then(p => {
        document.getElementById('new-product-sku').value = p.sku || '';
        document.getElementById('new-product-name').value = p.name || '';
        document.getElementById('new-product-category').value = p.category || '';
        document.getElementById('new-product-brand').value = p.brand || '';
        document.getElementById('new-product-spec').value = p.spec || '';
        document.getElementById('new-product-color').value = p.color || '';
        document.getElementById('new-product-unit').value = p.unit || '';
        document.getElementById('new-product-barcode').value = p.barcode || '';
        document.getElementById('new-product-cost').value = p.cost_price || 0;
        document.getElementById('new-product-list-price').value = p.list_price || 0;
        document.getElementById('new-product-selling-price').value = p.selling_price || 0;
        document.getElementById('new-product-discount').value = p.discount || 0;
        document.getElementById('new-product-stock').value = p.stock || 0;
        document.getElementById('new-product-safety-stock').value = p.safety_stock || 0;
        document.getElementById('new-product-status').value = p.status || 'active';
        document.getElementById('new-product-supplier').value = p.supplier || '';
        document.getElementById('new-product-weight').value = p.weight || 0;
        document.getElementById('new-product-dimensions').value = p.dimensions || '';
        document.getElementById('new-product-origin').value = p.origin || '';
        const descEl = document.getElementById('new-product-description');
        if (descEl) descEl.value = p.description || '';
        const notesEl = document.getElementById('new-product-notes');
        if (notesEl) notesEl.value = p.notes || '';
    }).catch(err => {
        console.error('加载产品失败', err);
        showToast('加载产品失败', 'error');
    });
}

// 保存编辑
async function updateProduct() {
    if (!editingProductId) return;

    const name = document.getElementById('new-product-name').value.trim();
    if (!name) {
        showToast('请输入产品名称', 'error');
        return;
    }

    const btn = document.getElementById('create-product-submit');
    btn.disabled = true;
    btn.textContent = '保存中...';

    try {
        const data = {
            sku: document.getElementById('new-product-sku').value.trim(),
            name: name,
            category: document.getElementById('new-product-category').value,
            brand: document.getElementById('new-product-brand').value.trim(),
            spec: document.getElementById('new-product-spec').value.trim(),
            color: document.getElementById('new-product-color').value.trim(),
            unit: document.getElementById('new-product-unit').value.trim(),
            barcode: document.getElementById('new-product-barcode').value.trim(),
            cost_price: parseFloat(document.getElementById('new-product-cost').value) || 0,
            list_price: parseFloat(document.getElementById('new-product-list-price').value) || 0,
            selling_price: parseFloat(document.getElementById('new-product-selling-price').value) || 0,
            discount: parseFloat(document.getElementById('new-product-discount').value) || 0,
            stock: parseInt(document.getElementById('new-product-stock').value) || 0,
            safety_stock: parseInt(document.getElementById('new-product-safety-stock').value) || 0,
            status: document.getElementById('new-product-status').value,
            supplier: document.getElementById('new-product-supplier').value.trim(),
            weight: parseFloat(document.getElementById('new-product-weight').value) || null,
            dimensions: document.getElementById('new-product-dimensions').value.trim(),
            origin: document.getElementById('new-product-origin').value.trim(),
            description: document.getElementById('new-product-description').value.trim(),
            notes: document.getElementById('new-product-notes').value.trim(),
        };
        await api(`/api/products/${editingProductId}`, { method: 'PUT', body: data });
        showToast('产品更新成功', 'success');
        closeCreateProduct();
        loadAllData();
    } catch (err) {
        showToast('保存失败', 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = '💾 保存修改';
    }
}

// ========== 删除产品 ==========

function deleteProduct(id, name) {
    if (!confirm(`确定要删除产品"${name}"吗？相关的库存记录也会被删除，此操作不可撤销。`)) {
        return;
    }
    api(`/api/products/${id}`, { method: 'DELETE' }).then(() => {
        showToast('删除成功', 'success');
        loadAllData();
    }).catch(err => {
        showToast('删除失败', 'error');
    });
}

// SPA 路由切换时重新初始化 / 内联 onclick/onchange 调用
window.initProductsPage = initProductsPage;
window.loadProducts = loadProducts;
window.openCreateProduct = openCreateProduct;
window.closeCreateProduct = closeCreateProduct;
window.createProduct = createProduct;
window.openProductModal = openProductModal;
window.updateProduct = updateProduct;
window.deleteProduct = deleteProduct;
window.openProductDetail = openProductDetail;
window.closeProductDetail = closeProductDetail;
window.openStockMovement = openStockMovement;
window.openStockMovementFromDetail = openStockMovementFromDetail;
window.closeStockMovement = closeStockMovement;
window.submitStockMovement = submitStockMovement;
window.openBatchIn = openBatchIn;
window.closeBatchIn = closeBatchIn;
window.fillBatchExample = fillBatchExample;
window.submitBatchIn = submitBatchIn;
window.switchSalesPeriod = switchSalesPeriod;
})();

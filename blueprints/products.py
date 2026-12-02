"""products 域接口蓝图（由 app.py 拆分而来）。"""
import math
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from models import CustomerPrice, Expense, OrderItem, PRODUCT_STATUS, Product, ReturnItem, STOCK_MOVEMENT_TYPES, StockMovement, db, now_cn
from blueprints.common import _apply_product_filters, _apply_stock_movement, _parse_amount

bp = Blueprint('products', __name__)

@bp.route('/api/products', methods=['GET'])
def get_products():
    """获取产品列表：带 page 参数返回分页结构，不带则返回完整数组（兼容旧调用）"""
    query = _apply_product_filters(Product.query)

    # 排序（带 id 兜底，保证分页时顺序稳定）
    sort_by = request.args.get('sort', 'updated_at')
    sort_order = request.args.get('order', 'desc')

    sort_map = {
        'name': Product.name,
        'sku': Product.sku,
        'stock': Product.stock,
        'selling_price': Product.selling_price,
        'cost_price': Product.cost_price,
        'created_at': Product.created_at,
        'updated_at': Product.updated_at,
        'gross_margin': Product.selling_price - Product.cost_price,
        'shipped_quantity': Product.shipped_quantity,
    }

    sort_col = sort_map.get(sort_by, Product.updated_at)
    if sort_order == 'desc':
        query = query.order_by(sort_col.desc(), Product.id.desc())
    else:
        query = query.order_by(sort_col.asc(), Product.id.asc())

    page = request.args.get('page', type=int)
    if page is None:
        products = query.all()
        return jsonify([p.to_dict() for p in products])

    page_size = request.args.get('page_size', default=48, type=int) or 48
    page_size = max(1, min(page_size, 200))
    page = max(1, page)
    total = query.order_by(None).count()
    products = query.offset((page - 1) * page_size).limit(page_size).all()
    return jsonify({
        'items': [p.to_dict() for p in products],
        'total': total,
        'page': page,
        'page_size': page_size,
        'pages': (total + page_size - 1) // page_size,
    })


@bp.route('/api/products/lookup', methods=['GET'])
def lookup_products():
    """按 SKU 批量反查产品（批量入库预览用，避免拉取全量产品）"""
    raw = (request.args.get('skus') or '').strip()
    if not raw:
        return jsonify({'items': []})
    skus = [s.strip().lower() for s in raw.replace('，', ',').split(',') if s.strip()][:2000]
    items = []
    for start in range(0, len(skus), 300):
        chunk = skus[start:start + 300]
        rows = Product.query.filter(db.func.lower(Product.sku).in_(chunk)).all()
        items.extend({
            'sku': p.sku,
            'name': p.name,
            'stock': p.stock,
            'cost_price': p.cost_price,
            'category': p.category,
        } for p in rows)
    return jsonify({'items': items})


@bp.route('/api/products/stats', methods=['GET'])
def get_product_stats():
    """产品统计概览（与产品列表使用同一套筛选条件）"""
    products = _apply_product_filters(Product.query).all()
    # 服务类没有实物库存，不计入库存数量/货值/低库存预警
    stock_products = [p for p in products if (p.category or '') != '服务']
    total_products = len(products)
    total_stock = sum(p.stock for p in stock_products)
    total_stock_value = sum(p.stock_value for p in stock_products)
    total_stock_sales_value = sum(p.stock_sales_value for p in stock_products)
    total_shipped_qty = sum(p.shipped_quantity for p in products)
    total_shipped_amount = sum(p.shipped_amount for p in products)
    low_stock_count = sum(1 for p in stock_products if p.safety_stock > 0 and p.stock <= p.safety_stock and p.status == 'active')
    active_count = sum(1 for p in products if p.status == 'active')
    out_of_stock_count = sum(1 for p in products if p.status == 'out_of_stock')
    discontinued_count = sum(1 for p in products if p.status == 'discontinued')

    # 分类统计
    categories = {}
    for p in products:
        if p.category:
            if p.category not in categories:
                categories[p.category] = {'count': 0, 'stock': 0, 'value': 0}
            categories[p.category]['count'] += 1
            if (p.category or '') != '服务':
                categories[p.category]['stock'] += p.stock
                categories[p.category]['value'] += p.stock_value

    # 平均毛利率
    avg_margin = 0
    priced_products = [p for p in products if p.selling_price > 0]
    if priced_products:
        avg_margin = round(sum(p.gross_margin for p in priced_products) / len(priced_products), 2)

    return jsonify({
        'total_products': total_products,
        'active_count': active_count,
        'out_of_stock_count': out_of_stock_count,
        'discontinued_count': discontinued_count,
        'total_stock': total_stock,
        'total_stock_value': total_stock_value,
        'total_stock_sales_value': total_stock_sales_value,
        'total_shipped_quantity': total_shipped_qty,
        'total_shipped_amount': total_shipped_amount,
        'low_stock_count': low_stock_count,
        'avg_margin': avg_margin,
        'categories': categories,
    })


@bp.route('/api/products/categories', methods=['GET'])
def get_product_categories():
    """获取所有产品分类"""
    categories = db.session.query(Product.category).filter(
        Product.category.isnot(None), Product.category != ''
    ).distinct().all()
    return jsonify([c[0] for c in categories])


@bp.route('/api/products/<int:product_id>', methods=['GET'])
def get_product(product_id):
    """获取产品详情"""
    product = Product.query.get_or_404(product_id)
    data = product.to_dict(include_stats=True)
    # 最近库存变动
    recent_movements = product.stock_movements.order_by(
        StockMovement.created_at.desc()
    ).limit(20).all()
    data['recent_movements'] = [m.to_dict() for m in recent_movements]
    return jsonify(data)


@bp.route('/api/products', methods=['POST'])
def create_product():
    """创建新产品"""
    data = request.get_json()

    if not (data.get('name') or '').strip():
        return jsonify({'error': '产品名称不能为空'}), 400

    money_labels = {
        'weight': '重量', 'cost_price': '成本价', 'list_price': '标价',
        'selling_price': '售价', 'discount': '折扣',
    }
    numeric = {}
    for field, label in money_labels.items():
        value = _parse_amount(data.get(field, 0) or 0)
        if value is None or value < 0:
            return jsonify({'error': f'{label}必须是非负数字'}), 400
        numeric[field] = value
    for field, label in (('stock', '库存'), ('safety_stock', '安全库存')):
        try:
            value = int(data.get(field, 0) or 0)
        except (TypeError, ValueError):
            return jsonify({'error': f'{label}必须是非负整数'}), 400
        if value < 0:
            return jsonify({'error': f'{label}不能为负数'}), 400
        numeric[field] = value

    # 自动生成 SKU（加随机后缀：同一秒内连续建多个产品时，纯时间戳会撞车）
    sku = (data.get('sku') or '').strip()
    if not sku:
        import secrets
        sku = f'PRD{datetime.now().strftime("%Y%m%d%H%M%S")}{secrets.token_hex(2).upper()}'

    # 检查 SKU 唯一性
    if Product.query.filter_by(sku=sku).first():
        return jsonify({'error': '产品编号已存在'}), 400

    product = Product(
        sku=sku,
        name=data.get('name', '').strip(),
        category=data.get('category', ''),
        brand=data.get('brand', ''),
        spec=data.get('spec', ''),
        color=data.get('color', ''),
        unit=data.get('unit', '件'),
        barcode=data.get('barcode', ''),
        weight=numeric['weight'],
        dimensions=data.get('dimensions', ''),
        origin=data.get('origin', ''),
        supplier=data.get('supplier', ''),
        cost_price=numeric['cost_price'],
        list_price=numeric['list_price'],
        selling_price=numeric['selling_price'],
        discount=numeric['discount'],
        stock=numeric['stock'],
        safety_stock=numeric['safety_stock'],
        status=data.get('status', 'active'),
        description=data.get('description', ''),
        notes=data.get('notes', ''),
        image_url=data.get('image_url', ''),
    )

    db.session.add(product)

    # 如果初始库存>0，添加一条入库记录
    if product.stock > 0:
        movement = StockMovement(
            product=product,
            movement_type='in',
            quantity=product.stock,
            before_stock=0,
            after_stock=product.stock,
            unit_price=product.cost_price,
            total_amount=product.stock * product.cost_price,
            reason='初始库存',
            operator='系统',
        )
        db.session.add(movement)

    db.session.commit()
    return jsonify(product.to_dict()), 201


@bp.route('/api/products/<int:product_id>', methods=['PUT'])
def update_product(product_id):
    """更新产品信息"""
    product = Product.query.get_or_404(product_id)
    data = request.get_json()

    # 更新字段
    for field in ['name', 'category', 'brand', 'spec', 'color', 'unit',
                  'barcode', 'dimensions', 'origin', 'supplier',
                  'status', 'description', 'notes', 'image_url']:
        if field in data:
            setattr(product, field, data[field])

    # 数字字段
    for field in ['cost_price', 'list_price', 'selling_price', 'discount', 'weight']:
        if field in data:
            value = _parse_amount(data[field] or 0)
            if value is None or value < 0:
                return jsonify({'error': f'{field} 必须是非负数字'}), 400
            setattr(product, field, value)

    # 整数字段
    for field in ['safety_stock']:
        if field in data:
            try:
                value = int(data[field] or 0)
            except (TypeError, ValueError):
                return jsonify({'error': '安全库存必须是非负整数'}), 400
            if value < 0:
                return jsonify({'error': '安全库存不能为负数'}), 400
            setattr(product, field, value)

    # SKU 检查
    if 'sku' in data and data['sku'] != product.sku:
        if Product.query.filter_by(sku=data['sku']).first():
            return jsonify({'error': '产品编号已存在'}), 400
        product.sku = data['sku']

    product.updated_at = now_cn()
    db.session.commit()
    return jsonify(product.to_dict())


@bp.route('/api/products/<int:product_id>', methods=['DELETE'])
def delete_product(product_id):
    """删除产品

    已产生订单明细/退货记录的产品禁止删除（那些是历史经营数据）；
    只有库存流水和支出单据引用时，允许删除并把支出上的商品引用置空。
    """
    product = Product.query.get_or_404(product_id)

    item_count = OrderItem.query.filter_by(product_id=product_id).count()
    return_count = ReturnItem.query.filter_by(product_id=product_id).count()
    if item_count or return_count:
        parts = []
        if item_count:
            parts.append(f'{item_count} 条订单明细')
        if return_count:
            parts.append(f'{return_count} 条退货记录')
        return jsonify({
            'error': f'该产品存在 {"、".join(parts)}，无法删除。'
                     '可把商品状态改为「停售」以保留历史数据。'
        }), 400

    # 支出流水保留金额，仅解除商品引用
    Expense.query.filter_by(product_id=product_id).update(
        {'product_id': None}, synchronize_session=False
    )
    CustomerPrice.query.filter_by(product_id=product_id).update(
        {'product_id': None}, synchronize_session=False
    )
    StockMovement.query.filter_by(product_id=product_id).delete()
    db.session.delete(product)
    db.session.commit()
    return jsonify({'message': '产品已删除'})


@bp.route('/api/products/<int:product_id>/movements', methods=['GET'])
def get_stock_movements(product_id):
    """获取产品库存变动记录"""
    product = Product.query.get_or_404(product_id)
    movement_type = request.args.get('type', '')

    query = product.stock_movements
    if movement_type:
        query = query.filter_by(movement_type=movement_type)

    movements = query.order_by(StockMovement.created_at.desc()).all()
    return jsonify([m.to_dict() for m in movements])


@bp.route('/api/products/<int:product_id>/movements', methods=['POST'])
def create_stock_movement(product_id):
    """创建库存变动（入库/出库/调整/损耗）"""
    product = Product.query.get_or_404(product_id)
    data = request.get_json()

    movement_type = data.get('movement_type', 'in')
    try:
        quantity = int(data.get('quantity', 0) or 0)
    except (TypeError, ValueError):
        return jsonify({'error': '数量必须是整数'}), 400
    unit_price = _parse_amount(data.get('unit_price', 0) or 0)
    if unit_price is None or unit_price < 0:
        return jsonify({'error': '单价必须是非负数字'}), 400
    reason = data.get('reason', '')
    operator = data.get('operator', '')
    reference_no = data.get('reference_no', '')

    if quantity <= 0:
        return jsonify({'error': '数量必须大于0'}), 400

    # 统一走 _apply_stock_movement：库存不足会抛出 ValueError（中文提示）
    try:
        movement = _apply_stock_movement(
            product, movement_type, quantity, unit_price,
            reason=reason, operator=operator,
            reference_no=reference_no, batch_no=data.get('batch_no', ''),
        )
    except ValueError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400

    db.session.commit()
    return jsonify(movement.to_dict()), 201


@bp.route('/api/products/batch-in', methods=['POST'])
def batch_stock_in():
    """批量入库
    请求体：{ items: [{sku, quantity, unit_price?, reason?}], reason, operator }
    """
    data = request.get_json()
    items = data.get('items', [])
    reason = data.get('reason', '批量入库')
    operator = data.get('operator', '')

    if not items or not isinstance(items, list):
        return jsonify({'error': '请提供入库商品列表'}), 400

    # 生成批量单号
    today_str = now_cn().strftime('%Y%m%d')
    prefix = f'BATCH-IN-{today_str}-'
    # 查今天的最后一个批次号
    last_batch = StockMovement.query.filter(
        StockMovement.batch_no.like(f'{prefix}%')
    ).order_by(StockMovement.id.desc()).first()

    seq = 1
    if last_batch and last_batch.batch_no:
        try:
            seq = int(last_batch.batch_no.split('-')[-1]) + 1
        except (ValueError, IndexError):
            seq = 1
    batch_no = f'{prefix}{seq:03d}'

    results = {
        'batch_no': batch_no,
        'success': [],
        'failed': [],
        'total_quantity': 0,
        'total_amount': 0,
    }

    # 先校验所有产品是否存在
    sku_map = {}
    for item in items:
        sku = (item.get('sku') or '').strip()
        try:
            qty = int(item.get('quantity', 0) or 0)
        except (TypeError, ValueError):
            qty = 0
        if not sku:
            results['failed'].append({
                'sku': sku,
                'quantity': qty,
                'error': '产品编号不能为空'
            })
            continue
        if qty <= 0:
            results['failed'].append({
                'sku': sku,
                'quantity': qty,
                'error': '数量必须大于0'
            })
            continue

        product = Product.query.filter_by(sku=sku).first()
        if not product:
            results['failed'].append({
                'sku': sku,
                'quantity': qty,
                'error': '产品不存在'
            })
            continue

        try:
            unit_price = float(item.get('unit_price', 0) or 0)
        except (TypeError, ValueError):
            unit_price = 0
        if not math.isfinite(unit_price) or unit_price < 0:
            results['failed'].append({
                'sku': sku,
                'quantity': qty,
                'error': '单价必须是非负数字'
            })
            continue

        if sku in sku_map:
            # 同 SKU 累加数量，单价以最后一条有效记录为准
            sku_map[sku]['quantity'] += qty
            sku_map[sku]['unit_price'] = unit_price
        else:
            sku_map[sku] = {'product': product, 'quantity': qty, 'unit_price': unit_price}

    # 执行入库
    for sku, info in sku_map.items():
        product = info['product']
        qty = info['quantity']
        unit_price = info['unit_price']

        try:
            movement = _apply_stock_movement(
                product=product,
                movement_type='in',
                quantity=qty,
                unit_price=unit_price if unit_price > 0 else product.cost_price,
                reason=reason,
                operator=operator,
                batch_no=batch_no,
            )
            results['success'].append({
                'sku': sku,
                'name': product.name,
                'quantity': qty,
                'before_stock': movement.before_stock,
                'after_stock': movement.after_stock,
                'unit_price': movement.unit_price,
                'total_amount': movement.total_amount,
            })
            results['total_quantity'] += qty
            results['total_amount'] += movement.total_amount
        except ValueError as e:
            results['failed'].append({
                'sku': sku,
                'name': product.name,
                'quantity': qty,
                'error': str(e)
            })

    db.session.commit()

    return jsonify(results), 200


@bp.route('/api/products/sales-ranking', methods=['GET'])
def get_sales_ranking():
    """产品销量排行（按出库/发货记录统计）
    参数: period=week|month|year|all (默认 month)
    """
    from datetime import timedelta

    period = request.args.get('period', 'month')
    now = now_cn()

    if period == 'week':
        start_date = now - timedelta(days=7)
    elif period == 'month':
        start_date = now - timedelta(days=30)
    elif period == 'quarter':
        start_date = now - timedelta(days=90)
    elif period == 'year':
        start_date = now - timedelta(days=365)
    else:  # all
        start_date = datetime(2000, 1, 1)

    # 查询所有出库记录，按产品分组统计
    movements = StockMovement.query.filter(
        StockMovement.movement_type == 'out',
        StockMovement.created_at >= start_date
    ).all()

    # 按产品汇总
    product_stats = {}
    for m in movements:
        pid = m.product_id
        if pid not in product_stats:
            product_stats[pid] = {
                'product_id': pid,
                'quantity': 0,
                'amount': 0,
            }
        product_stats[pid]['quantity'] += m.quantity
        product_stats[pid]['amount'] += m.total_amount

    # 补全产品信息
    result = []
    for pid, stats in product_stats.items():
        product = Product.query.get(pid)
        if product:
            profit = stats['amount'] - stats['quantity'] * product.cost_price
            result.append({
                'product_id': pid,
                'sku': product.sku,
                'name': product.name,
                'category': product.category,
                'quantity': stats['quantity'],
                'amount': stats['amount'],
                'unit_price': product.selling_price,
                'cost_price': product.cost_price,
                'profit': profit,
                'profit_margin': round(profit / stats['amount'] * 100, 1) if stats['amount'] > 0 else 0,
            })

    # 按销量排序
    result.sort(key=lambda x: x['quantity'], reverse=True)

    # 总体统计
    total_qty = sum(r['quantity'] for r in result)
    total_amount = sum(r['amount'] for r in result)
    total_profit = sum(r['profit'] for r in result)

    # 也包含零销量的产品（用于滞销分析，按当前库存排序）
    all_products = Product.query.filter_by(status='active').all()
    sold_ids = set(product_stats.keys())
    zero_sales = []
    for p in all_products:
        if (p.category or '') == '服务':
            continue  # 服务没有库存概念，不参与滞销分析
        if p.id not in sold_ids:
            # 库存高但零销量的是重点滞销品
            inventory_value = p.stock * p.cost_price
            zero_sales.append({
                'product_id': p.id,
                'sku': p.sku,
                'name': p.name,
                'category': p.category,
                'quantity': 0,
                'amount': 0,
                'profit': 0,
                'profit_margin': 0,
                'stock': p.stock,
                'inventory_value': inventory_value,
                'is_zero_sale': True,
            })
    zero_sales.sort(key=lambda x: x['inventory_value'], reverse=True)

    return jsonify({
        'period': period,
        'start_date': start_date.isoformat(),
        'end_date': now.isoformat(),
        'total_products': len(result),
        'total_quantity': total_qty,
        'total_amount': total_amount,
        'total_profit': total_profit,
        'top_sellers': result[:10],   # 畅销前10
        'low_sellers': result[-10:][::-1] if len(result) > 10 else list(reversed(result)),  # 销量最低
        'zero_sales': zero_sales[:10],  # 零销量滞销品（按库存价值排序）
    })


@bp.route('/api/product-status', methods=['GET'])
def get_product_statuses():
    """获取产品状态定义"""
    return jsonify(PRODUCT_STATUS)


@bp.route('/api/stock-movement-types', methods=['GET'])
def get_stock_movement_types():
    """获取库存变动类型"""
    return jsonify(STOCK_MOVEMENT_TYPES)

# ========== API: 订单管理 ==========

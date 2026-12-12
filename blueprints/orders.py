"""orders 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError
from models import Approval, BusinessCase, Customer, FundFlow, MEMBER_MAX_POINTS_RATIO, MEMBER_POINTS_TO_CASH, MemberTransaction, ORDER_STATUS, Order, OrderItem, PAYMENT_METHODS, PAYMENT_STATUS, Payment, Product, ReturnItem, Shipment, TrackingEvent, db, now_cn
from blueprints.common import _apply_stock_movement, _auto_create_contract_for_order, _award_order_points, _credit_due_date, _ensure_case_for_order, _member_add_transaction, _next_doc_no, _parse_amount, _parse_dt, _recalc_order_received, _sync_order_fund_flow, _sync_shipment_case

bp = Blueprint('orders', __name__)

@bp.route('/api/payment-methods', methods=['GET'])
def get_payment_methods():
    """收款方式 / 收款状态（元数据）"""
    return jsonify({'methods': PAYMENT_METHODS, 'statuses': PAYMENT_STATUS})


@bp.route('/api/order-status', methods=['GET'])
def get_order_statuses():
    """获取订单状态定义"""
    return jsonify(ORDER_STATUS)


@bp.route('/api/orders', methods=['GET'])
def get_orders():
    """获取订单列表，支持分页、筛选、搜索"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()
    customer_id = request.args.get('customer_id', type=int)
    sort_by = request.args.get('sort_by', 'created_at')
    sort_order = request.args.get('sort_order', 'desc')

    query = Order.query

    # 状态筛选
    if status:
        query = query.filter(Order.status == status)

    # 收款状态筛选
    payment = (request.args.get('payment') or '').strip()
    receivable_expr = Order.total_amount - db.func.coalesce(Order.received_amount, 0)
    if payment == 'unpaid':
        query = query.filter(receivable_expr > 0.01)
    elif payment == 'paid':
        query = query.filter(receivable_expr <= 0.01)
    elif payment == 'overdue':
        query = query.filter(
            Order.due_date.isnot(None),
            Order.due_date < now_cn(),
            receivable_expr > 0.01,
            Order.status != 'cancelled',
        )

    # 客户筛选
    if customer_id:
        query = query.filter(Order.customer_id == customer_id)

    # 搜索（订单号/客户名/手机号）
    if search:
        search_pattern = f'%{search}%'
        query = query.outerjoin(Customer).filter(
            db.or_(
                Order.order_no.like(search_pattern),
                Customer.name.like(search_pattern),
                Order.contact_phone.like(search_pattern),
            )
        )

    # 排序
    sort_map = {
        'id': Order.id,
        'order_no': Order.order_no,
        'created_at': Order.created_at,
        'order_date': Order.order_date,
        'total_amount': Order.total_amount,
        'status': Order.status,
        'updated_at': Order.updated_at,
    }
    sort_col = sort_map.get(sort_by, Order.created_at)
    if sort_order == 'asc':
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    orders = pagination.items

    return jsonify({
        'orders': [o.to_dict(include_items=False) for o in orders],
        'total': pagination.total,
        'page': pagination.page,
        'per_page': pagination.per_page,
        'pages': pagination.pages,
    })


@bp.route('/api/orders/<int:order_id>', methods=['GET'])
def get_order(order_id):
    """获取订单详情（含产品明细、关联物流、结算单/发票/资金流水）"""
    order = Order.query.get_or_404(order_id)
    data = order.to_dict(include_items=True, include_customer=True, include_shipment=True)
    case = BusinessCase.query.filter_by(order_id=order.id) \
        .order_by(BusinessCase.id.desc()).first()
    data['business_case'] = case.to_dict(include_details=True) if case else None
    data['fund_flows'] = [f.to_dict() for f in FundFlow.query.filter_by(order_id=order.id)
                          .order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()).limit(60).all()]
    return jsonify(data)


@bp.route('/api/orders/<int:order_id>/case', methods=['POST'])
def ensure_order_case(order_id):
    """幂等地为订单补建/刷新业务结算单（历史订单或手动触发用）。

    返回结算单详情（含四流明细），前端订单详情页据此展示完整链路。
    """
    order = Order.query.get_or_404(order_id)
    try:
        case, created = _ensure_case_for_order(order, commit=True)
    except Exception as exc:
        return jsonify({'error': f'生成结算单失败：{exc}'}), 500
    return jsonify({
        'success': True,
        'created': created,
        'case': case.to_dict(include_details=True),
    }), 201 if created else 200


@bp.route('/api/orders', methods=['POST'])
def create_order():
    """创建订单"""
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求数据不能为空'}), 400

    customer_id = data.get('customer_id')
    if not customer_id:
        return jsonify({'error': '客户ID不能为空'}), 400

    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({'error': '客户不存在'}), 404

    items_data = data.get('items', [])
    if not items_data:
        return jsonify({'error': '订单商品不能为空'}), 400

    # 生成订单号：ORD + 年月日 + 4位序号
    # 号段可能因删除订单出现空洞，因此不能依赖「字典序最大号」，
    # 这里用 _next_doc_no 取真实最大序号 +1，并在唯一索引冲突时重试。
    prefix = f'ORD{now_cn().strftime("%Y%m%d")}'

    discount = _parse_amount(data.get('discount', 0) or 0)
    shipping_fee = _parse_amount(data.get('shipping_fee', 0) or 0)
    if discount is None or discount < 0:
        return jsonify({'error': '折扣金额必须是非负数字'}), 400
    if shipping_fee is None or shipping_fee < 0:
        return jsonify({'error': '运费必须是非负数字'}), 400

    order = None
    for _attempt in range(5):
        order = Order(
            order_no=_next_doc_no(Order, 'order_no', prefix),
            customer_id=customer_id,
            contact_name=data.get('contact_name') or customer.name,
            contact_phone=data.get('contact_phone') or customer.phone,
            shipping_address=data.get('shipping_address') or customer.address,
            discount=discount,
            shipping_fee=shipping_fee,
            notes=data.get('notes', ''),
            status='pending',
            order_date=now_cn(),
            due_date=_credit_due_date(customer, now_cn()),
            owner_id=data.get('owner_id') or customer.owner_id,
        )
        db.session.add(order)
        try:
            db.session.flush()  # 获取订单ID，同时让唯一索引即时校验单号
            break
        except IntegrityError:
            db.session.rollback()
            order = None
    if order is None:
        return jsonify({'error': '订单号生成冲突，请重试'}), 500

    # 添加订单项并计算金额
    subtotal = 0
    item_count = 0
    for item_data in items_data:
        product_id = item_data.get('product_id')
        try:
            quantity = int(item_data.get('quantity', 1))
        except (TypeError, ValueError):
            db.session.rollback()
            return jsonify({'error': '商品数量必须是整数'}), 400
        if not product_id or quantity <= 0:
            continue

        product = Product.query.get(product_id)
        if not product:
            db.session.rollback()
            return jsonify({'error': f'产品ID {product_id} 不存在'}), 400

        # 使用传入的单价或产品售价
        unit_price = _parse_amount(item_data.get('unit_price', product.selling_price))
        if unit_price is None:
            unit_price = _parse_amount(product.selling_price)
        if unit_price is None or unit_price < 0:
            db.session.rollback()
            return jsonify({'error': '商品单价必须是非负数字'}), 400

        item_subtotal = round(unit_price * quantity, 2)
        subtotal = round(subtotal + item_subtotal, 2)

        order_item = OrderItem(
            order_id=order.id,
            product_id=product_id,
            product_name=product.name,
            product_sku=product.sku,
            product_spec=product.spec,
            quantity=quantity,
            unit_price=unit_price,
            subtotal=item_subtotal,
        )
        db.session.add(order_item)
        item_count += 1

    if not item_count:
        db.session.rollback()
        return jsonify({'error': '订单中至少需要一件有效商品'}), 400

    if order.discount > subtotal:
        db.session.rollback()
        return jsonify({'error': '折扣金额不能超过商品金额'}), 400

    # 计算总金额
    order.subtotal = subtotal
    order.total_amount = round(subtotal - order.discount + order.shipping_fee, 2)

    # 折扣超过 10% 自动生成审批记录（留痕）
    if order.discount and order.subtotal and order.discount / order.subtotal >= 0.10:
        db.session.add(Approval(
            type='discount',
            order_id=order.id,
            employee_id=order.owner_id,
            discount_amount=round(order.discount, 2),
            original_amount=round(order.subtotal, 2),
            final_amount=round(order.total_amount, 2),
            reason=f'整单折扣 {order.discount / order.subtotal * 100:.1f}%',
            status='pending',
        ))

    # 订单即业务主线：创建时同步建一张业务结算单，串起客户/合同/物流/资金/财务
    try:
        _ensure_case_for_order(order)
    except Exception as exc:
        db.session.rollback()
        print(f'[四流] 订单 {order.order_no} 自动建结算单失败：{exc}')
        return jsonify({'error': f'订单已创建但结算单生成失败：{exc}'}), 500

    db.session.commit()
    return jsonify(order.to_dict(include_items=True)), 201


@bp.route('/api/cashier/checkout', methods=['POST'])
def cashier_checkout():
    """收银台快速收款：创建订单 + 直接完成 + 扣减库存（支持会员折扣与余额支付）"""
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求数据不能为空'}), 400

    items_data = data.get('items', [])
    if not items_data:
        return jsonify({'error': '商品不能为空'}), 400

    # 客户ID可选（散客时用默认客户或新建散客）
    customer_id = data.get('customer_id')
    customer = None
    if customer_id:
        customer = Customer.query.get(customer_id)
        if not customer:
            return jsonify({'error': '客户不存在'}), 404
    else:
        # 散客模式：查找或创建"散客"客户
        customer = Customer.query.filter_by(name='散客').first()
        if not customer:
            customer = Customer(
                name='散客',
                phone='',
                status='active',
                sales_stage='customer',
            )
            db.session.add(customer)
            db.session.flush()

    # 会员卡：有卡自动享受等级折扣，可选余额支付
    member = customer.member_card if customer else None
    if member and member.status != 'active':
        member = None  # 冻结/失效卡不享受折扣，也不能用余额
    use_member_balance = bool(data.get('use_member_balance'))
    if use_member_balance and not member:
        return jsonify({'error': '该客户没有可用的会员卡，无法使用余额支付'}), 400

    # 生成订单号（唯一索引兜底，冲突时重试）
    prefix = f'ORD{now_cn().strftime("%Y%m%d")}'

    # 折扣处理（百分比）
    discount_percent = _parse_amount(data.get('discount_percent', 0) or 0)
    if discount_percent is None or not (0 <= discount_percent <= 100):
        return jsonify({'error': '整单折扣必须在 0-100 之间'}), 400

    # 创建订单（直接完成状态）
    order = None
    for _attempt in range(5):
        order = Order(
            order_no=_next_doc_no(Order, 'order_no', prefix),
            customer_id=customer.id,
            contact_name=customer.name,
            contact_phone=customer.phone or '',
            shipping_address='',
            discount=0,  # 用百分比方式计算
            shipping_fee=0,
            notes=data.get('notes', ''),
            status='completed',
            order_date=now_cn(),
            confirmed_at=now_cn(),
            completed_at=now_cn(),
            owner_id=customer.owner_id,
        )
        db.session.add(order)
        try:
            db.session.flush()
            break
        except IntegrityError:
            db.session.rollback()
            order = None
    if order is None:
        return jsonify({'error': '订单号生成冲突，请重试'}), 500
    order_no = order.order_no

    # 添加订单项 + 扣减库存 + 记录库存变动
    subtotal = 0
    item_count = 0
    for item_data in items_data:
        product_id = item_data.get('product_id')
        try:
            quantity = int(item_data.get('quantity', 1))
        except (TypeError, ValueError):
            db.session.rollback()
            return jsonify({'error': '商品数量必须是整数'}), 400
        if not product_id or quantity <= 0:
            continue

        product = Product.query.get(product_id)
        if not product:
            db.session.rollback()
            return jsonify({'error': f'产品ID {product_id} 不存在'}), 400

        unit_price = _parse_amount(item_data.get('unit_price', product.selling_price))
        if unit_price is None:
            unit_price = _parse_amount(product.selling_price)
        if unit_price is None or unit_price < 0:
            db.session.rollback()
            return jsonify({'error': '商品单价必须是非负数字'}), 400
        item_subtotal = round(unit_price * quantity, 2)
        subtotal = round(subtotal + item_subtotal, 2)

        order_item = OrderItem(
            order_id=order.id,
            product_id=product_id,
            product_name=product.name,
            product_sku=product.sku,
            product_spec=product.spec,
            quantity=quantity,
            unit_price=unit_price,
            subtotal=item_subtotal,
        )
        db.session.add(order_item)
        item_count += 1

        # 扣减库存：统一走 _apply_stock_movement（原子扣减，库存不足抛 ValueError）
        try:
            _apply_stock_movement(
                product, 'out', quantity,
                unit_price=unit_price,
                reason=f'收银台销售 - 订单 {order_no}',
                operator='收银台',
                reference_no=order_no,
            )
        except ValueError as exc:
            db.session.rollback()
            return jsonify({'error': str(exc)}), 400

    if not item_count:
        db.session.rollback()
        return jsonify({'error': '请至少选择一件有效商品'}), 400

    # 计算折扣金额和总金额（手动整单折扣 + 会员等级折扣）
    discount_amount = round(subtotal * discount_percent / 100, 2)
    after_manual = round(subtotal - discount_amount, 2)
    member_discount_rate = member.discount_rate if member else 1.0
    member_discount_amount = round(after_manual * (1 - member_discount_rate), 2)
    after_member = round(after_manual - member_discount_amount, 2)

    # 积分抵现：100 积分 = 1 元，单笔最多抵扣 30%
    points_used = 0
    points_discount = 0.0
    if data.get('use_points') and member and member.status == 'active':
        max_points = int(after_member * MEMBER_MAX_POINTS_RATIO * MEMBER_POINTS_TO_CASH)
        try:
            want = int(data.get('points_used') or max_points)
        except (TypeError, ValueError):
            db.session.rollback()
            return jsonify({'error': '使用积分必须是整数'}), 400
        points_used = max(0, min(int(member.points or 0), max_points, want))
        if points_used:
            points_discount = round(points_used / MEMBER_POINTS_TO_CASH, 2)
    total_amount = round(max(0.0, after_member - points_discount), 2)

    # 预付款抵扣（不足部分由所选支付方式补足）
    member_paid = 0.0
    if use_member_balance and member:
        member_paid = round(min(float(member.balance or 0), total_amount), 2)

    cash_due = round(total_amount - member_paid, 2)
    pay_method = data.get('pay_method', 'cash')
    if pay_method not in [m['key'] for m in PAYMENT_METHODS]:
        db.session.rollback()
        return jsonify({'error': '支付方式无效'}), 400
    cash_received = _parse_amount(data.get('cash_received', 0) or 0)
    if cash_received is None or cash_received < 0:
        db.session.rollback()
        return jsonify({'error': '实收金额必须是非负数字'}), 400

    if pay_method == 'cash' and cash_received + 0.001 < cash_due:
        db.session.rollback()
        return jsonify({'error': f'实收金额不足，本单还需收取 ¥{cash_due:.2f}'}), 400

    order.subtotal = subtotal
    order.discount = round(discount_amount + member_discount_amount + points_discount, 2)
    order.total_amount = total_amount
    order.pay_method = pay_method
    order.member_paid = member_paid

    # 积分抵扣流水
    if points_used > 0 and member:
        _member_add_transaction(
            member, 'redeem', 0, points_delta=-points_used,
            note=f'订单 {order_no} 积分抵现 ¥{points_discount:.2f}',
            operator='收银台', order=order,
        )

    # 预付款扣款流水
    if member_paid > 0 and member:
        member.total_consumed = round((member.total_consumed or 0) + member_paid, 2)
        _member_add_transaction(
            member, 'consume', -member_paid,
            note=f'收银台消费 - 订单 {order_no}', operator='收银台', order=order,
        )

    # 收款单：预付款抵扣 + 差额收款，分开记账便于对账
    if member_paid > 0:
        db.session.add(Payment(
            customer_id=customer.id, order_id=order.id, amount=member_paid,
            method='prepaid', note=f'收银台预付款抵扣 - {order_no}', operator='收银台',
        ))
    if cash_due > 0:
        db.session.add(Payment(
            customer_id=customer.id, order_id=order.id, amount=cash_due,
            method=pay_method, note=f'收银台结算 - {order_no}', operator='收银台',
        ))
    order.received_amount = round(member_paid + cash_due, 2)
    order.due_date = now_cn()

    # 订单完成：按等级倍率返积分 + 重算等级
    points_earned = _award_order_points(order, member)
    level_result = member.recalculate_level() if member else {'changed': False}

    db.session.commit()

    return jsonify({
        'order_no': order_no,
        'order_id': order.id,
        'total_amount': total_amount,
        'subtotal': subtotal,
        'discount_amount': round(discount_amount + member_discount_amount, 2),
        'member_discount': member_discount_amount,
        'member_paid': member_paid,
        'member_balance_after': round(member.balance or 0, 2) if member else None,
        'points_used': points_used,
        'points_discount': points_discount,
        'points_earned': points_earned,
        'member_points_after': (member.points or 0) if member else None,
        'level_up': bool(level_result.get('changed')),
        'member_level': member.get_level_info() if member else None,
        'cash_due': cash_due,
        'pay_method': pay_method,
        'cash_received': cash_received,
        'change': round(cash_received - cash_due, 2),
    }), 201

# ========== 合同管理 API ==========


@bp.route('/api/orders/<int:order_id>', methods=['PUT'])
def update_order(order_id):
    """更新订单"""
    order = Order.query.get_or_404(order_id)
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求数据不能为空'}), 400

    # 已发货/已完成/已取消的订单不能修改产品明细
    can_edit_items = order.status in ('pending', 'confirmed')
    # 已发货/已完成订单金额已进入账务，锁定折扣与运费，避免出现「已收 > 应收」的错账
    amount_locked = order.status in ('shipped', 'completed')
    if amount_locked and 'items' in data:
        return jsonify({'error': '已发货/已完成订单不能修改商品明细'}), 400

    # 更新基本信息
    if 'contact_name' in data:
        order.contact_name = data['contact_name']
    if 'contact_phone' in data:
        order.contact_phone = data['contact_phone']
    if 'shipping_address' in data:
        order.shipping_address = data['shipping_address']
    if 'discount' in data:
        discount = _parse_amount(data['discount'] or 0)
        if discount is None or discount < 0:
            return jsonify({'error': '折扣金额必须是非负数字'}), 400
        if amount_locked and abs(discount - float(order.discount or 0)) > 0.005:
            return jsonify({'error': '已发货/已完成订单不能修改折扣金额'}), 400
        order.discount = discount
    if 'shipping_fee' in data:
        shipping_fee = _parse_amount(data['shipping_fee'] or 0)
        if shipping_fee is None or shipping_fee < 0:
            return jsonify({'error': '运费必须是非负数字'}), 400
        if amount_locked and abs(shipping_fee - float(order.shipping_fee or 0)) > 0.005:
            return jsonify({'error': '已发货/已完成订单不能修改运费'}), 400
        order.shipping_fee = shipping_fee
    if 'notes' in data:
        order.notes = data['notes']

    # 金额已锁定：只允许改联系人/地址/备注，不再重算总额
    if amount_locked:
        order.updated_at = now_cn()
        db.session.commit()
        return jsonify(order.to_dict(include_items=True))

    # 更新产品明细（仅待确认/已确认状态可修改）
    if 'items' in data and can_edit_items:
        items_data = data['items']
        # 删除原有明细
        for item in order.items:
            db.session.delete(item)
        db.session.flush()

        # 添加新明细
        subtotal = 0
        item_count = 0
        for item_data in items_data:
            product_id = item_data.get('product_id')
            try:
                quantity = int(item_data.get('quantity', 1))
            except (TypeError, ValueError):
                db.session.rollback()
                return jsonify({'error': '商品数量必须是整数'}), 400
            if not product_id or quantity <= 0:
                continue

            product = Product.query.get(product_id)
            if not product:
                db.session.rollback()
                return jsonify({'error': f'产品ID {product_id} 不存在'}), 400

            unit_price = _parse_amount(item_data.get('unit_price', product.selling_price))
            if unit_price is None:
                unit_price = _parse_amount(product.selling_price)
            if unit_price is None or unit_price < 0:
                db.session.rollback()
                return jsonify({'error': '商品单价必须是非负数字'}), 400
            item_subtotal = round(unit_price * quantity, 2)
            subtotal = round(subtotal + item_subtotal, 2)

            order_item = OrderItem(
                order_id=order.id,
                product_id=product_id,
                product_name=product.name,
                product_sku=product.sku,
                product_spec=product.spec,
                quantity=quantity,
                unit_price=unit_price,
                subtotal=item_subtotal,
            )
            db.session.add(order_item)
            item_count += 1

        if not item_count:
            db.session.rollback()
            return jsonify({'error': '订单中至少需要一件有效商品'}), 400

        if order.discount > subtotal:
            db.session.rollback()
            return jsonify({'error': '折扣金额不能超过商品金额'}), 400

        order.subtotal = subtotal
        order.total_amount = round(subtotal - order.discount + order.shipping_fee, 2)
    elif 'items' in data and not can_edit_items:
        if order.discount > (order.subtotal or 0):
            return jsonify({'error': '折扣金额不能超过商品金额'}), 400
        # 不修改明细，但需要重新计算金额（如果折扣或运费变了）
        order.total_amount = round(order.subtotal - order.discount + order.shipping_fee, 2)
    else:
        if order.discount > (order.subtotal or 0):
            return jsonify({'error': '折扣金额不能超过商品金额'}), 400
        # 没有修改明细，重新计算总金额
        order.total_amount = round(order.subtotal - order.discount + order.shipping_fee, 2)

    order.updated_at = now_cn()
    db.session.commit()
    return jsonify(order.to_dict(include_items=True))


@bp.route('/api/orders/<int:order_id>', methods=['DELETE'])
def delete_order(order_id):
    """删除订单（只有待确认状态可以删除）"""
    order = Order.query.get_or_404(order_id)

    if order.status != 'pending':
        return jsonify({'error': '只有待确认状态的订单可以删除'}), 400

    # 连同收款记录一起删除，避免留下孤立收款影响回款统计
    Payment.query.filter_by(order_id=order.id).delete()
    # 退货单据随订单一起删除；审批/会员流水的订单引用置空（保留财务流水本身）
    ReturnItem.query.filter_by(order_id=order.id).delete()
    Approval.query.filter_by(order_id=order.id).update(
        {'order_id': None}, synchronize_session=False
    )
    MemberTransaction.query.filter_by(order_id=order.id).update(
        {'order_id': None}, synchronize_session=False
    )
    Shipment.query.filter_by(order_id=order.id).update(
        {'order_id': None}, synchronize_session=False
    )

    # 自动生成的结算单随订单删除，避免留下孤儿结算单阻塞客户删除。
    # 只清理草稿/部分完成、且未落入发票/垫付的单子；已结算/有关联单据的保留。
    from models import Advance, BusinessCase, GoodsFlow, Invoice
    cases = BusinessCase.query.filter(
        BusinessCase.order_id == order.id,
        BusinessCase.status.in_(['draft', 'partial']),
    ).all()
    for case in cases:
        has_invoice = Invoice.query.filter_by(case_id=case.id).count()
        has_advance = Advance.query.filter_by(case_id=case.id).count()
        if has_invoice or has_advance:
            case.order_id = None  # 保留人工录入的账务，仅解除订单引用
            continue
        GoodsFlow.query.filter_by(case_id=case.id).delete(synchronize_session=False)
        FundFlow.query.filter_by(case_id=case.id).delete(synchronize_session=False)
        db.session.delete(case)

    FundFlow.query.filter_by(order_id=order.id).update(
        {'order_id': None}, synchronize_session=False
    )
    db.session.delete(order)
    db.session.commit()
    return jsonify({'message': '删除成功'})


@bp.route('/api/orders/<int:order_id>/contract', methods=['POST'])
def create_order_contract(order_id):
    """为已完成订单补生成合同（历史订单 / 自动生成失败时手动补）"""
    order = Order.query.get_or_404(order_id)
    if order.status != 'completed':
        return jsonify({'error': '订单完成后才能生成合同'}), 400
    contract = _auto_create_contract_for_order(order)
    if not contract:
        db.session.rollback()
        return jsonify({'error': '合同生成失败，请重试'}), 500
    db.session.commit()
    return jsonify(contract.to_dict(include_items=True, include_customer=True)), 201


@bp.route('/api/orders/<int:order_id>/advance', methods=['POST'])
def advance_order(order_id):
    """推进订单状态：pending → confirmed → shipped → completed"""
    order = Order.query.get_or_404(order_id)
    data = request.get_json(silent=True) or {}

    # 状态流转映射
    next_status_map = {
        'pending': 'confirmed',
        'confirmed': 'shipped',
        'shipped': 'completed',
    }

    current_status = order.status
    if current_status not in next_status_map:
        return jsonify({'error': '当前状态无法推进'}), 400

    next_status = next_status_map[current_status]
    now = now_cn()

    # 原子抢占状态：并发请求里只有第一个能把订单从 current_status 推进走，
    # 其余请求影响行数为 0，直接返回 409，避免重复扣库存、重复建运单。
    claim = {'status': next_status, 'updated_at': now}
    if next_status == 'confirmed':
        claim['confirmed_at'] = now
    elif next_status == 'shipped':
        claim['shipped_at'] = now
    else:
        claim['completed_at'] = now

    claimed = Order.query.filter(
        Order.id == order_id, Order.status == current_status
    ).update(claim, synchronize_session=False)
    if not claimed:
        db.session.rollback()
        return jsonify({'error': '订单状态已被其他操作更新，请刷新后重试'}), 409

    # 条件更新绕过了 ORM，让当前对象重新从数据库加载最新状态
    db.session.expire(order)

    if next_status == 'confirmed':
        # 历史订单可能没有结算单，确认时幂等补建
        try:
            _ensure_case_for_order(order)
        except Exception as exc:
            print(f'[四流] 订单 {order.order_no} 补建结算单失败：{exc}')

    elif next_status == 'shipped':
        # 发货时：生成物流运单 + 扣减库存 + 更新产品出货统计

        # 自动生成物流单号
        tracking_number = data.get('tracking_number', '')
        if not tracking_number:
            tracking_prefix = f'WL{now.strftime("%Y%m%d")}'
            last_shipment = Shipment.query.filter(
                Shipment.tracking_number.like(f'{tracking_prefix}%')
            ).order_by(Shipment.id.desc()).first()
            if last_shipment:
                try:
                    seq = int(last_shipment.tracking_number[-4:]) + 1
                except (ValueError, IndexError):
                    seq = 1
            else:
                seq = 1
            tracking_number = f'{tracking_prefix}{seq:04d}'

        carrier = data.get('carrier', '系统发货')
        shipping_cost = _parse_amount(data.get('shipping_fee'))
        if shipping_cost is None:
            shipping_cost = _parse_amount(order.shipping_fee) or 0.0

        # 构建物流内容（产品列表）
        content_parts = []
        for item in order.items:
            content_parts.append(f'{item.product_name} x{item.quantity}')
        content = '；'.join(content_parts)

        # 创建物流运单
        shipment = Shipment(
            customer_id=order.customer_id,
            order_id=order.id,
            tracking_number=tracking_number,
            carrier=carrier,
            content=content,
            status='shipped',
            cost=shipping_cost,
            currency='CNY',
            shipped_at=now,
            estimated_arrival=now + timedelta(days=3),
            notes='订单发货自动生成',
        )
        db.session.add(shipment)
        db.session.flush()
        _sync_shipment_case(shipment)

        # 添加揽收物流轨迹
        pickup_event = TrackingEvent(
            shipment_id=shipment.id,
            location='发货仓库',
            description='订单已发货，正在准备配送',
            event_type='pickup',
            event_time=now,
        )
        db.session.add(pickup_event)

        # 扣减库存 + 生成库存变动记录 + 更新产品出货统计
        # 统一走 _apply_stock_movement：库存不足直接回滚并返回 400，
        # 不再用 max(0, ...) 静默截断成 0（那会造成账面有货、实际负库存）。
        try:
            for item in order.items:
                if not item.product:
                    continue
                _apply_stock_movement(
                    item.product, 'out', item.quantity,
                    unit_price=item.unit_price,
                    reason=f'订单发货-{order.order_no}',
                    reference_no=order.order_no,
                    operator='系统',
                )
        except ValueError as exc:
            db.session.rollback()
            return jsonify({'error': str(exc)}), 400

    elif next_status == 'completed':
        order.completed_at = now
        # 完成时才发积分，并重算会员等级（同一订单幂等）
        _award_order_points(order)
        member_card = order.customer.member_card if order.customer else None
        if member_card:
            member_card.recalculate_level()

    order.updated_at = now
    generated_contract = None
    if next_status == 'completed':
        # 订单完成即同步生成销售合同，合同页可直接编辑/导出
        generated_contract = _auto_create_contract_for_order(order)
        # 合同生成后回填结算单，合同流随之齐全（幂等）
        try:
            _ensure_case_for_order(order)
        except Exception as exc:
            print(f'[四流] 订单 {order.order_no} 回填合同到结算单失败：{exc}')

    db.session.commit()
    payload = order.to_dict(include_items=True, include_shipment=True)
    if generated_contract:
        payload['contract'] = generated_contract.to_dict(include_items=False)
    return jsonify(payload)


@bp.route('/api/orders/<int:order_id>/cancel', methods=['POST'])
def cancel_order(order_id):
    """取消订单（只有待确认/已确认的可以取消）"""
    order = Order.query.get_or_404(order_id)

    if order.status not in ('pending', 'confirmed'):
        return jsonify({'error': '只有待确认或已确认的订单可以取消'}), 400

    now = now_cn()
    # 条件更新：避免与发货操作并发时把已发货订单改成已取消
    claimed = Order.query.filter(
        Order.id == order_id, Order.status.in_(('pending', 'confirmed'))
    ).update(
        {'status': 'cancelled', 'cancelled_at': now, 'updated_at': now},
        synchronize_session=False,
    )
    if not claimed:
        db.session.rollback()
        return jsonify({'error': '订单状态已被其他操作更新，请刷新后重试'}), 409

    db.session.expire(order)
    db.session.commit()
    return jsonify(order.to_dict(include_items=False))


@bp.route('/api/orders/stats', methods=['GET'])
def get_order_stats():
    """订单统计：各状态订单数量、总金额、今日订单数等"""
    today = now_cn().date()

    # 各状态订单数
    status_counts = {}
    for s in ORDER_STATUS:
        count = Order.query.filter(Order.status == s['key']).count()
        status_counts[s['key']] = count

    # 总金额
    total_amount = db.session.query(db.func.sum(Order.total_amount)).filter(
        Order.status != 'cancelled'
    ).scalar() or 0

    # 今日订单数
    today_orders = Order.query.filter(
        db.func.date(Order.order_date) == today
    ).count()

    # 本月订单数和金额
    month_start = today.replace(day=1)
    month_orders = Order.query.filter(
        db.func.date(Order.order_date) >= month_start
    ).count()
    month_amount = db.session.query(db.func.sum(Order.total_amount)).filter(
        db.func.date(Order.order_date) >= month_start,
        Order.status != 'cancelled'
    ).scalar() or 0

    # 待处理订单数（待确认+已确认）
    pending_count = status_counts.get('pending', 0) + status_counts.get('confirmed', 0)

    return jsonify({
        'total_orders': Order.query.count(),
        'status_counts': status_counts,
        'total_amount': round(total_amount, 2),
        'today_orders': today_orders,
        'month_orders': month_orders,
        'month_amount': round(month_amount, 2),
        'pending_count': pending_count,
    })

# ========== API: 组织架构（上下级） ==========


@bp.route('/api/orders/<int:order_id>/payments', methods=['GET'])
def list_order_payments(order_id):
    order = Order.query.get_or_404(order_id)
    payments = Payment.query.filter_by(order_id=order.id).order_by(Payment.paid_at.asc(), Payment.id.asc()).all()
    returns = ReturnItem.query.filter_by(order_id=order.id).order_by(ReturnItem.id.asc()).all()
    return jsonify({
        'payments': [p.to_dict() for p in payments],
        'returns': [r.to_dict() for r in returns],
        'order': {
            'id': order.id,
            'order_no': order.order_no,
            'total_amount': round(order.total_amount or 0, 2),
            'received_amount': round(order.received_amount or 0, 2),
            'receivable': round((order.total_amount or 0) - (order.received_amount or 0), 2),
            'payment_status': order.payment_status,
            'payment_status_info': order.payment_status_info,
            'due_date': order.due_date.isoformat() if order.due_date else None,
            'overdue_days': order.overdue_days,
        },
    })


@bp.route('/api/orders/<int:order_id>/payments', methods=['POST'])
def create_order_payment(order_id):
    order = Order.query.get_or_404(order_id)
    data = request.get_json(silent=True) or {}

    if order.status == 'cancelled':
        return jsonify({'error': '已取消的订单不能登记收款'}), 400

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '收款金额必须大于 0'}), 400

    receivable = round((order.total_amount or 0) - (order.received_amount or 0), 2)
    if amount > receivable + 0.01:
        return jsonify({'error': f'收款金额超过未收金额（未收 ¥{receivable:.2f}）'}), 400

    method = (data.get('method') or 'transfer').strip()
    if method not in [m['key'] for m in PAYMENT_METHODS]:
        method = 'transfer'

    payment = Payment(
        customer_id=order.customer_id,
        order_id=order.id,
        contract_id=order.contract_id,
        amount=amount,
        method=method,
        paid_at=_parse_dt(data.get('paid_at'), now_cn()),
        note=(data.get('note') or '').strip() or None,
        operator=(data.get('operator') or '财务').strip(),
    )
    db.session.add(payment)
    db.session.flush()
    _recalc_order_received(order)

    # 收款即资金流：同步一条对公资金流水挂到结算单，订单→财务→资金自动串联（幂等）
    synced_flow = None
    try:
        synced_flow = _sync_order_fund_flow(payment)
    except Exception as exc:
        print(f'[四流] 收款 {payment.id} 同步资金流水失败：{exc}')

    db.session.commit()

    order = Order.query.get(order_id)
    return jsonify({
        'success': True,
        'message': f'已登记收款 ¥{amount:.2f}' + ('，已收清 🎉' if order.payment_status == 'paid' else ''),
        'payment': payment.to_dict(),
        'order': {
            'id': order.id,
            'total_amount': round(order.total_amount or 0, 2),
            'received_amount': round(order.received_amount or 0, 2),
            'receivable': round((order.total_amount or 0) - (order.received_amount or 0), 2),
            'payment_status': order.payment_status,
            'payment_status_info': order.payment_status_info,
        },
    }), 201


@bp.route('/api/orders/<int:order_id>/due-date', methods=['PUT'])
def update_order_due_date(order_id):
    """手动设置订单的账期到期日（B2B 合同约定的付款期限）"""
    order = Order.query.get_or_404(order_id)
    data = request.get_json(silent=True) or {}
    raw = data.get('due_date')
    if raw:
        parsed = _parse_dt(raw)
        if not parsed:
            return jsonify({'error': '到期日格式不正确'}), 400
        order.due_date = parsed
    else:
        order.due_date = None
    db.session.commit()
    return jsonify({
        'success': True,
        'due_date': order.due_date.isoformat() if order.due_date else None,
        'overdue_days': order.overdue_days,
        'message': '账期已更新' if order.due_date else '已清除账期',
    })


@bp.route('/api/payments/<int:payment_id>', methods=['DELETE'])
def delete_payment(payment_id):
    payment = Payment.query.get_or_404(payment_id)
    order = payment.order
    # 退货记录保留，仅解除收款引用（避免外键校验下删不掉收款）
    ReturnItem.query.filter_by(payment_id=payment_id).update(
        {'payment_id': None}, synchronize_session=False
    )
    db.session.delete(payment)
    db.session.flush()
    if order:
        received = _recalc_order_received(order)
        if received < 0:
            db.session.rollback()
            return jsonify({
                'error': '撤销后已收金额会变为负数，请先撤销该订单的退款记录'
            }), 400
    db.session.commit()
    return jsonify({'message': '收款记录已撤销'})


@bp.route('/api/orders/<int:order_id>/refunds', methods=['POST'])
def create_order_refund(order_id):
    """订单退款（冲减营收与已收金额）"""
    order = Order.query.get_or_404(order_id)
    data = request.get_json(silent=True) or {}

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '退款金额必须大于 0'}), 400
    if amount > round(order.received_amount or 0, 2) + 0.01:
        return jsonify({
            'error': f'退款金额超过已收金额（已收 ¥{order.received_amount or 0:.2f}）'
        }), 400

    method = (data.get('method') or 'transfer').strip()
    if method not in [m['key'] for m in PAYMENT_METHODS]:
        method = 'transfer'

    # 退货明细（可选）：客户把货退回来，库存要加回去
    return_lines = []
    for item in (data.get('items') or []):
        product_id = item.get('product_id')
        try:
            qty = int(item.get('quantity') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': '退货数量必须是整数'}), 400
        if not product_id or qty <= 0:
            continue
        order_item = next((oi for oi in order.items if oi.product_id == product_id), None)
        if not order_item:
            return jsonify({'error': '退款商品不在该订单里'}), 400
        returned = sum(r.quantity or 0 for r in
                       ReturnItem.query.filter_by(order_id=order.id, product_id=product_id).all())
        if returned + qty > order_item.quantity:
            return jsonify({
                'error': f'{order_item.product_name} 最多只能退 {order_item.quantity - returned} 件'
            }), 400
        return_lines.append((order_item, qty))

    payment = Payment(
        customer_id=order.customer_id,
        order_id=order.id,
        contract_id=order.contract_id,
        amount=amount,
        direction='out',
        method=method,
        paid_at=_parse_dt(data.get('paid_at'), now_cn()),
        note=(data.get('note') or '').strip() or f'订单 {order.order_no} 退款',
        operator=(data.get('operator') or '财务').strip(),
    )
    db.session.add(payment)
    db.session.flush()
    # 退款同样进入资金看板：生成一条 out 方向资金流水并挂回结算单
    _sync_order_fund_flow(payment)

    for order_item, qty in return_lines:
        product = Product.query.get(order_item.product_id)
        if product:
            # 退货入库也走统一入口（原子累加 + 自动修正库存状态）
            _apply_stock_movement(
                product, 'in', qty,
                unit_price=order_item.unit_price or 0,
                reason=f'销售退货入库 - {order.order_no}',
                reference_no=order.order_no,
                operator='财务',
            )
        db.session.add(ReturnItem(
            order_id=order.id,
            payment_id=payment.id,
            product_id=order_item.product_id,
            product_name=order_item.product_name,
            quantity=qty,
            unit_price=order_item.unit_price or 0,
        ))

    _recalc_order_received(order)
    # 退款同步冲减订单金额，否则「已收 < 应收」会把退款重复算成客户欠款
    order.total_amount = round(max(0.0, (order.total_amount or 0) - amount), 2)
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'已登记退款 ¥{amount:.2f}，订单已收金额更新为 ¥{order.received_amount:.2f}',
        'payment': payment.to_dict(),
        'returns': [r.to_dict() for r in
                    ReturnItem.query.filter_by(payment_id=payment.id).all()],
        'order': {
            'total_amount': round(order.total_amount or 0, 2),
            'received_amount': round(order.received_amount or 0, 2),
            'receivable': round((order.total_amount or 0) - (order.received_amount or 0), 2),
            'payment_status': order.payment_status,
            'payment_status_info': order.payment_status_info,
        },
    }), 201

"""members 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from models import Customer, MEMBER_GROWTH_WINDOW_DAYS, MEMBER_LEVELS, MEMBER_MAX_POINTS_RATIO, MEMBER_POINTS_PER_YUAN, MEMBER_POINTS_TO_CASH, MEMBER_SEGMENTS, MEMBER_STATUS, MEMBER_TRANSACTION_TYPES, Member, MemberTransaction, Order, RECHARGE_BONUS_TIERS, calc_recharge_bonus, db, get_member_level, now_cn
from blueprints.common import _gen_member_no, _member_add_transaction, _parse_amount

bp = Blueprint('members', __name__)

@bp.route('/api/member-levels', methods=['GET'])
def get_member_levels():
    """会员等级 / 分层 / 权益 / 积分规则（前端元数据）"""
    return jsonify({
        'levels': MEMBER_LEVELS,
        'statuses': MEMBER_STATUS,
        'segments': MEMBER_SEGMENTS,
        'bonus_tiers': RECHARGE_BONUS_TIERS,
        'transaction_types': MEMBER_TRANSACTION_TYPES,
        'points_per_yuan': MEMBER_POINTS_PER_YUAN,
        'points_to_cash': MEMBER_POINTS_TO_CASH,
        'max_points_ratio': MEMBER_MAX_POINTS_RATIO,
        'growth_window_days': MEMBER_GROWTH_WINDOW_DAYS,
    })


@bp.route('/api/members', methods=['GET'])
def list_members():
    """会员列表：搜索 / 等级 / 状态 / 分层筛选 + 分页

    分层（RFM）和成长值都是实时算出来的，带分层筛选或按成长值排序时
    在 Python 侧分页；其余情况走数据库分页。
    """
    page = request.args.get('page', 1, type=int) or 1
    per_page = request.args.get('per_page', 12, type=int) or 12
    keyword = (request.args.get('keyword') or '').strip()
    level = (request.args.get('level') or '').strip()
    status = (request.args.get('status') or '').strip()
    segment = (request.args.get('segment') or '').strip()
    sort = (request.args.get('sort') or 'recent').strip()

    query = Member.query.join(Customer, Member.customer_id == Customer.id)

    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(
            Member.member_no.like(like),
            Customer.name.like(like),
            Customer.phone.like(like),
            Customer.company.like(like),
        ))
    if level:
        query = query.filter(Member.level == level)
    if status:
        query = query.filter(Member.status == status)

    def _payload(items, total):
        return jsonify({
            'members': [m.to_dict(include_customer=True) for m in items],
            'total': total,
            'page': page,
            'per_page': per_page,
            'pages': max(1, -(-total // per_page)) if total else 0,
        })

    # 需要派生字段参与筛选/排序：内存分页
    if segment or sort in ('growth', 'points', 'retention'):
        members = query.all()
        if segment:
            members = [m for m in members if m.segment()['key'] == segment]

        if sort == 'growth':
            members.sort(key=lambda m: m.growth_stats()['amount'], reverse=True)
        elif sort == 'points':
            members.sort(key=lambda m: m.points or 0, reverse=True)
        elif sort == 'retention':
            members.sort(key=lambda m: (
                m.growth_stats()['days_since_last']
                if m.growth_stats()['days_since_last'] is not None else 9999
            ))
        else:
            members.sort(key=lambda m: m.created_at or datetime.min, reverse=True)

        total = len(members)
        start = (page - 1) * per_page
        return _payload(members[start:start + per_page], total)

    if sort == 'balance':
        query = query.order_by(Member.balance.desc())
    elif sort == 'recharge':
        query = query.order_by(Member.total_recharge.desc())
    else:
        query = query.order_by(Member.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return _payload(pagination.items, pagination.total)


@bp.route('/api/members', methods=['POST'])
def create_member():
    """为客户开通会员卡（按历史采购额自动定级）"""
    data = request.get_json(silent=True) or {}
    customer_id = data.get('customer_id')
    if not customer_id:
        return jsonify({'error': '请选择要开卡的客户'}), 400

    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({'error': '客户不存在'}), 404
    if customer.member_card:
        return jsonify({'error': f'客户「{customer.name}」已经是会员了'}), 400

    level = (data.get('level') or 'v1').strip()
    if level not in [l['key'] for l in MEMBER_LEVELS]:
        level = 'v1'

    member = Member(
        member_no=_gen_member_no(),
        customer_id=customer.id,
        level=level,
        status='active',
        balance=0,
        total_recharge=0,
        total_consumed=0,
        points=0,
        remark=(data.get('remark') or '').strip() or None,
    )
    db.session.add(member)
    db.session.flush()

    # 老客户开卡：历史采购额直接决定初始等级
    result = member.recalculate_level()
    db.session.commit()

    payload = member.to_dict(include_customer=True, include_transactions=True)
    if result.get('changed'):
        payload['level_up'] = True
        payload['level_reason'] = (
            f"历史采购 ¥{result.get('amount', 0):,.2f}，自动评 {member.get_level_info()['name']}"
        )
    return jsonify(payload), 201


@bp.route('/api/members/<int:member_id>', methods=['GET'])
def get_member(member_id):
    """会员详情（含最近流水）"""
    member = Member.query.get_or_404(member_id)
    return jsonify(member.to_dict(include_customer=True, include_transactions=True, tx_limit=30))


@bp.route('/api/members/<int:member_id>', methods=['PUT'])
def update_member(member_id):
    """修改会员：手动定级（会锁级）/ 解锁自动定级 / 状态 / 有效期 / 备注"""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(silent=True) or {}

    if 'level' in data:
        if data['level'] not in [l['key'] for l in MEMBER_LEVELS]:
            return jsonify({'error': '无效的会员等级'}), 400
        member.level = data['level']
        member.level_locked = True  # 手动调级后不再自动升降，避免被覆盖
    if data.get('unlock_level'):
        member.level_locked = False
        member.recalculate_level(force=True)
    if 'status' in data:
        if data['status'] not in [s['key'] for s in MEMBER_STATUS]:
            return jsonify({'error': '无效的会员状态'}), 400
        member.status = data['status']
    if 'expires_at' in data:
        if data['expires_at']:
            try:
                member.expires_at = datetime.strptime(data['expires_at'], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({'error': '有效期格式应为 YYYY-MM-DD'}), 400
        else:
            member.expires_at = None
    if 'remark' in data:
        member.remark = (data['remark'] or '').strip() or None

    db.session.commit()
    return jsonify(member.to_dict(include_customer=True, include_transactions=True))


@bp.route('/api/members/<int:member_id>/recalc', methods=['POST'])
def recalc_member_level(member_id):
    """按近 12 个月采购额重算等级"""
    member = Member.query.get_or_404(member_id)
    if member.level_locked:
        return jsonify({'error': '该会员等级已锁定，请先解锁自动定级'}), 400
    result = member.recalculate_level(force=True)
    db.session.commit()
    return jsonify({
        'changed': result['changed'],
        'from': result['from'],
        'to': result['to'],
        'amount': result['amount'],
        'message': (
            f"等级已更新：{get_member_level(result['from'])['name']} → "
            f"{get_member_level(result['to'])['name']}（近 12 个月采购 ¥{result['amount']:,.2f}）"
            if result['changed'] else
            f"等级未变，仍为 {member.get_level_info()['name']}（近 12 个月采购 ¥{result['amount']:,.2f}）"
        ),
        'member': member.to_dict(include_customer=True),
    })


@bp.route('/api/members/<int:member_id>', methods=['DELETE'])
def delete_member(member_id):
    """注销会员卡（有余额时不允许直接删除）"""
    member = Member.query.get_or_404(member_id)
    if round(member.balance or 0, 2) != 0:
        return jsonify({'error': f'该会员卡还有余额 ¥{member.balance:.2f}，请先退款清零后再注销'}), 400
    db.session.delete(member)
    db.session.commit()
    return jsonify({'message': '会员卡已注销'})


@bp.route('/api/members/<int:member_id>/recharge', methods=['POST'])
def recharge_member(member_id):
    """预付款充值：按档位赠送（充值不计入等级成长，等级只看采购额）"""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(silent=True) or {}

    if member.status != 'active':
        return jsonify({'error': '会员卡已冻结，无法充值'}), 403

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '充值金额必须大于 0'}), 400
    if amount > 5000000:
        return jsonify({'error': '单笔充值金额过大（上限 500 万）'}), 400

    bonus, tier = calc_recharge_bonus(amount)
    member.total_recharge = round((member.total_recharge or 0) + amount, 2)

    note = (data.get('note') or '').strip()
    if not note:
        note = f'预付款充值 ¥{amount:.2f}' + (f'，赠送 ¥{bonus:.2f}' if bonus else '')
    _member_add_transaction(member, 'recharge', amount, bonus=bonus, note=note,
                            operator=(data.get('operator') or '前台'))
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'充值成功，到账 ¥{amount + bonus:.2f}' + (f'（含赠送 ¥{bonus:.2f}）' if bonus else ''),
        'bonus': bonus,
        'bonus_tier': tier,
        'level_up': False,
        'member': member.to_dict(include_customer=True),
        'transaction': member.transactions.first().to_dict() if member.transactions.first() else None,
    }), 201


@bp.route('/api/members/<int:member_id>/consume', methods=['POST'])
def consume_member(member_id):
    """预付款抵扣（手工记账；订单结算的积分在订单完成时统一发放）"""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(silent=True) or {}

    if member.status != 'active':
        return jsonify({'error': '会员卡已冻结，无法消费'}), 403

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '消费金额必须大于 0'}), 400
    if round(member.balance or 0, 2) < amount:
        return jsonify({'error': f'预付款余额不足，当前余额 ¥{member.balance:.2f}，本次需要 ¥{amount:.2f}'}), 400

    order = None
    order_id = data.get('order_id')
    if order_id:
        order = Order.query.get(order_id)
        if not order:
            return jsonify({'error': '关联订单不存在'}), 404

    member.total_consumed = round((member.total_consumed or 0) + amount, 2)
    note = (data.get('note') or '').strip() or f'预付款抵扣 ¥{amount:.2f}'
    _member_add_transaction(member, 'consume', -amount, note=note,
                            operator=(data.get('operator') or '前台'), order=order)
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'扣款成功 ¥{amount:.2f}，余额 ¥{member.balance:.2f}',
        'points_earned': 0,
        'member': member.to_dict(include_customer=True),
        'transaction': member.transactions.first().to_dict() if member.transactions.first() else None,
    }), 201


@bp.route('/api/members/<int:member_id>/refund', methods=['POST'])
def refund_member(member_id):
    """消费退款：余额退回并扣减对应积分"""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(silent=True) or {}

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '退款金额必须大于 0'}), 400

    points = -int(amount * MEMBER_POINTS_PER_YUAN)
    member.total_consumed = round(max(0, (member.total_consumed or 0) - amount), 2)
    note = (data.get('note') or '').strip() or f'退款 ¥{amount:.2f}'
    _member_add_transaction(member, 'refund', amount, points_delta=points, note=note,
                            operator=(data.get('operator') or '前台'))
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'退款成功 ¥{amount:.2f}，余额 ¥{member.balance:.2f}',
        'member': member.to_dict(include_customer=True),
    }), 201


@bp.route('/api/members/<int:member_id>/adjust', methods=['POST'])
def adjust_member(member_id):
    """人工调整余额（可正可负，用于纠错 / 赠送）"""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(silent=True) or {}

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount == 0:
        return jsonify({'error': '调整金额不能为 0'}), 400
    new_balance = round((member.balance or 0) + amount, 2)
    if new_balance < 0:
        return jsonify({'error': f'调整后余额会变成负数（当前 ¥{member.balance:.2f}），请调整金额'}), 400

    note = (data.get('note') or '').strip()
    if not note:
        return jsonify({'error': '请填写调整原因'}), 400

    _member_add_transaction(member, 'adjust', amount, note=note,
                            operator=(data.get('operator') or '管理员'))
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'余额调整成功，当前余额 ¥{member.balance:.2f}',
        'member': member.to_dict(include_customer=True),
    }), 201


@bp.route('/api/members/<int:member_id>/transactions', methods=['GET'])
def member_transactions(member_id):
    """会员流水（分页）"""
    Member.query.get_or_404(member_id)
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    tx_type = (request.args.get('type') or '').strip()

    query = MemberTransaction.query.filter_by(member_id=member_id)
    if tx_type:
        query = query.filter(MemberTransaction.type == tx_type)
    pagination = query.order_by(MemberTransaction.id.desc()) \
        .paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'transactions': [t.to_dict() for t in pagination.items],
        'total': pagination.total,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
    })


@bp.route('/api/members/stats', methods=['GET'])
def member_stats():
    """会员经营看板：规模 / 采购贡献 / 积分池 / 分层分布 / 排行榜"""
    now = now_cn()
    month_start = datetime(now.year, now.month, 1)

    total = Member.query.count()
    active = Member.query.filter(Member.status == 'active').count()
    frozen = Member.query.filter(Member.status == 'frozen').count()

    balance_total = db.session.query(
        db.func.coalesce(db.func.sum(Member.balance), 0.0)).scalar() or 0.0
    points_total = db.session.query(
        db.func.coalesce(db.func.sum(Member.points), 0)).scalar() or 0

    month_recharge = db.session.query(
        db.func.coalesce(db.func.sum(MemberTransaction.amount), 0.0)
    ).filter(
        MemberTransaction.type == 'recharge',
        MemberTransaction.created_at >= month_start,
    ).scalar() or 0.0

    month_consume = abs(db.session.query(
        db.func.coalesce(db.func.sum(MemberTransaction.amount), 0.0)
    ).filter(
        MemberTransaction.type == 'consume',
        MemberTransaction.created_at >= month_start,
    ).scalar() or 0.0)

    # 会员整体的近 12 个月采购贡献
    since = now - timedelta(days=MEMBER_GROWTH_WINDOW_DAYS)
    member_ids = [m.customer_id for m in Member.query.all()]
    growth_total = 0.0
    if member_ids:
        growth_total = db.session.query(
            db.func.coalesce(db.func.sum(Order.total_amount), 0.0)
        ).filter(
            Order.customer_id.in_(member_ids),
            Order.status != 'cancelled',
            Order.order_date >= since,
        ).scalar() or 0.0

    by_level = []
    for level in MEMBER_LEVELS:
        count = Member.query.filter(Member.level == level['key']).count()
        balance = db.session.query(
            db.func.coalesce(db.func.sum(Member.balance), 0.0)
        ).filter(Member.level == level['key']).scalar() or 0.0
        by_level.append({'level': level, 'count': count, 'balance': round(balance, 2)})

    # 分层分布
    segment_counts = {s['key']: 0 for s in MEMBER_SEGMENTS}
    segment_amount = {s['key']: 0.0 for s in MEMBER_SEGMENTS}
    for m in Member.query.all():
        seg = m.segment()['key']
        segment_counts[seg] = segment_counts.get(seg, 0) + 1
        segment_amount[seg] = round(segment_amount.get(seg, 0) + m.growth_stats()['amount'], 2)
    by_segment = [
        dict(s, count=segment_counts.get(s['key'], 0), amount=segment_amount.get(s['key'], 0))
        for s in MEMBER_SEGMENTS
    ]

    top_members = sorted(Member.query.all(), key=lambda m: m.growth_stats()['amount'], reverse=True)[:5]
    recent = MemberTransaction.query.order_by(MemberTransaction.id.desc()).limit(8).all()

    return jsonify({
        'total': total,
        'active': active,
        'frozen': frozen,
        'balance_total': round(balance_total, 2),
        'points_total': int(points_total),
        'points_value_total': round(float(points_total) / MEMBER_POINTS_TO_CASH, 2),
        'growth_total': round(float(growth_total), 2),
        'growth_window_days': MEMBER_GROWTH_WINDOW_DAYS,
        'month_recharge': round(month_recharge, 2),
        'month_consume': round(month_consume, 2),
        'by_level': by_level,
        'by_segment': by_segment,
        'top_members': [m.to_dict(include_customer=True) for m in top_members],
        'recent_transactions': [
            dict(t.to_dict(), member={
                'id': t.member.id,
                'member_no': t.member.member_no,
                'customer_name': t.member.customer.name if t.member and t.member.customer else None,
            }) for t in recent
        ],
    })


@bp.route('/api/customers/<int:customer_id>/member', methods=['GET'])
def get_customer_member(customer_id):
    """按客户查会员卡（客户详情页 / 收银台用），无卡返回 member=null"""
    customer = Customer.query.get_or_404(customer_id)
    if not customer.member_card:
        return jsonify({'member': None})
    return jsonify({'member': customer.member_card.to_dict(include_customer=True)})

# ==========================================================
# ========== API: 合同 → 订单 & 到期提醒 ====================
# ==========================================================

"""operations 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import or_
from models import SHIPMENT_STATUS, OperationLog, Shipment, TrackingEvent, db, now_cn
from blueprints.common import OPERATION_ACTION_LABELS, OPERATION_MODULE_LABELS, _sync_shipment_case

bp = Blueprint('operations', __name__)

@bp.route('/api/shipments', methods=['GET'])
def get_shipments():
    """获取运单列表"""
    customer_id = request.args.get('customer_id', type=int)
    order_id = request.args.get('order_id', type=int)
    case_id = request.args.get('case_id', type=int)
    status = request.args.get('status', '').strip()

    query = Shipment.query
    if customer_id:
        query = query.filter_by(customer_id=customer_id)
    if order_id:
        query = query.filter_by(order_id=order_id)
    if case_id:
        query = query.filter_by(case_id=case_id)
    if status:
        query = query.filter_by(status=status)

    shipments = query.order_by(Shipment.created_at.desc()).all()
    return jsonify([s.to_dict(include_events=False) for s in shipments])


@bp.route('/api/shipments/<int:shipment_id>', methods=['GET'])
def get_shipment(shipment_id):
    """获取运单详情（含轨迹）"""
    shipment = Shipment.query.get_or_404(shipment_id)
    return jsonify(shipment.to_dict(include_events=True))


@bp.route('/api/shipments/<int:shipment_id>', methods=['PUT'])
def update_shipment(shipment_id):
    """更新运单"""
    shipment = Shipment.query.get_or_404(shipment_id)
    data = request.get_json()

    for field in ['tracking_number', 'carrier', 'content', 'status', 'notes', 'currency']:
        if field in data:
            setattr(shipment, field, data[field])

    if 'cost' in data:
        shipment.cost = float(data['cost'] or 0)

    # 时间字段
    for field in ['shipped_at', 'estimated_arrival', 'delivered_at']:
        if field in data:
            val = data[field]
            if val:
                setattr(shipment, field, datetime.fromisoformat(val.replace('Z', '+00:00')))
            else:
                setattr(shipment, field, None)

    shipment.updated_at = now_cn()
    _sync_shipment_case(shipment)
    db.session.commit()
    return jsonify(shipment.to_dict())


@bp.route('/api/shipments/<int:shipment_id>', methods=['DELETE'])
def delete_shipment(shipment_id):
    """删除运单"""
    shipment = Shipment.query.get_or_404(shipment_id)
    db.session.delete(shipment)
    db.session.commit()
    return jsonify({'message': '删除成功'})


@bp.route('/api/shipments/<int:shipment_id>/events', methods=['POST'])
def add_tracking_event(shipment_id):
    """添加物流轨迹节点"""
    shipment = Shipment.query.get_or_404(shipment_id)
    data = request.get_json()

    event = TrackingEvent(
        shipment_id=shipment_id,
        location=data.get('location', ''),
        description=data.get('description', ''),
        event_type=data.get('event_type', 'transit'),
    )
    event_time = data.get('event_time')
    if event_time:
        event.event_time = datetime.fromisoformat(event_time.replace('Z', '+00:00'))

    db.session.add(event)

    # 自动更新运单状态
    new_status = data.get('update_status')
    if new_status:
        shipment.status = new_status
        if new_status == 'delivered' and not shipment.delivered_at:
            shipment.delivered_at = now_cn()

    shipment.updated_at = now_cn()
    _sync_shipment_case(shipment)
    db.session.commit()
    return jsonify(event.to_dict()), 201


@bp.route('/api/shipments/<int:shipment_id>/advance', methods=['POST'])
def advance_shipment(shipment_id):
    """推进运单到下一个状态，自动生成轨迹记录"""
    shipment = Shipment.query.get_or_404(shipment_id)
    data = request.get_json(silent=True) or {}

    current_idx = None
    normal_statuses = [s for s in SHIPMENT_STATUS if s.get('step', -1) >= 0]

    for i, s in enumerate(normal_statuses):
        if s['key'] == shipment.status:
            current_idx = i
            break

    if current_idx is None or current_idx >= len(normal_statuses) - 1:
        return jsonify({'error': '已是最终状态，无法推进'}), 400

    next_status = normal_statuses[current_idx + 1]

    # 待发货 → 已发货：快递单号必填
    if shipment.status == 'pending' and next_status['key'] == 'shipped':
        tracking_number = (data.get('tracking_number') or '').strip()
        if not tracking_number:
            return jsonify({'error': '请输入快递单号'}), 400
        # 如果新单号和现有不同，更新
        if tracking_number != shipment.tracking_number:
            shipment.tracking_number = tracking_number

        # 承运商可选
        carrier = (data.get('carrier') or '').strip()
        if carrier:
            shipment.carrier = carrier

    shipment.status = next_status['key']

    # 根据状态自动设置时间
    now = now_cn()
    if next_status['key'] == 'shipped':
        shipment.shipped_at = now
        event_desc = '快件已揽收，正在发往下一站'
        event_location = '发货仓库'
        event_type = 'pickup'
    elif next_status['key'] == 'in_transit':
        event_desc = '快件到达转运中心，正在分拣中转'
        event_location = '转运中心'
        event_type = 'transit'
    elif next_status['key'] == 'out_for_delivery':
        event_desc = '快递员正在派送中，请保持电话畅通'
        event_location = '派送网点'
        event_type = 'out_for_delivery'
    elif next_status['key'] == 'delivered':
        shipment.delivered_at = now
        event_desc = '快件已签收，签收人：本人'
        event_location = '收件地址'
        event_type = 'delivery'
    else:
        event_desc = '状态更新'
        event_location = ''
        event_type = 'transit'

    # 添加轨迹节点
    event = TrackingEvent(
        shipment_id=shipment_id,
        location=event_location,
        description=event_desc,
        event_type=event_type,
        event_time=now,
    )
    db.session.add(event)

    shipment.updated_at = now
    _sync_shipment_case(shipment)
    db.session.commit()

    return jsonify(shipment.to_dict(include_events=True))


@bp.route('/api/shipment-status', methods=['GET'])
def get_shipment_statuses():
    """获取所有物流状态定义"""
    return jsonify(SHIPMENT_STATUS)


# ========== API: 操作记录 ==========

@bp.route('/api/operation-logs', methods=['GET'])
def get_operation_logs():
    """操作记录列表（服务端分页 + 模块/动作/操作人/关键字/日期筛选）"""
    page = max(request.args.get('page', 1, type=int) or 1, 1)
    per_page = request.args.get('per_page', 50, type=int) or 50
    per_page = min(max(per_page, 1), 200)

    module = (request.args.get('module') or '').strip()
    action = (request.args.get('action') or '').strip()
    operator = (request.args.get('operator') or '').strip()
    keyword = (request.args.get('keyword') or '').strip()
    start_dt = _parse_day(request.args.get('start'))
    end_dt = _parse_day(request.args.get('end'))

    query = OperationLog.query
    if module:
        query = query.filter(OperationLog.module == module)
    if action:
        query = query.filter(OperationLog.action == action)
    if operator:
        query = query.filter(OperationLog.operator.contains(operator))
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(or_(
            OperationLog.summary.like(like),
            OperationLog.path.like(like),
            OperationLog.detail.like(like),
            OperationLog.operator.like(like),
        ))
    if start_dt:
        query = query.filter(OperationLog.created_at >= start_dt)
    if end_dt:
        query = query.filter(OperationLog.created_at < end_dt + timedelta(days=1))

    pagination = query.order_by(
        OperationLog.created_at.desc(), OperationLog.id.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'items': [log.to_dict() for log in pagination.items],
        'total': pagination.total,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
        'module_options': [{'key': k, 'label': v} for k, v in OPERATION_MODULE_LABELS.items()],
        'action_options': [{'key': k, 'label': v} for k, v in OPERATION_ACTION_LABELS.items()],
    })


def _parse_day(text):
    """把 YYYY-MM-DD 解析为当天 00:00，格式不合法时忽略该条件。"""
    text = (text or '').strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], '%Y-%m-%d')
    except ValueError:
        return None

# ========== API: 产品管理 ==========

"""team 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request, session
from models import APPROVAL_STATUS, Approval, Contract, Customer, EMPLOYEE_POSITIONS, EMPLOYEE_STATUS, Employee, Order, db, now_cn
from blueprints.common import _csv_response, _employee_metrics, _month_range, _parse_amount

bp = Blueprint('team', __name__)

@bp.route('/api/employees/positions', methods=['GET'])
def get_employee_positions():
    return jsonify({
        'positions': EMPLOYEE_POSITIONS,
        'statuses': EMPLOYEE_STATUS,
        'approval_statuses': APPROVAL_STATUS,
    })


@bp.route('/api/employees', methods=['GET'])
def list_employees():
    include_inactive = request.args.get('all') == '1'
    query = Employee.query
    if not include_inactive:
        query = query.filter(Employee.status == 'active')
    employees = query.order_by(Employee.status.asc(), Employee.id.asc()).all()

    _, _, month = _month_range(request.args.get('month'))
    start, end, _ = _month_range(request.args.get('month'))

    # 员工列表也用于客户页的负责人下拉；非管理角色不返回薪资/提成等敏感字段
    can_view_salary = session.get('user_role') in ('admin', 'manager')

    rows = []
    for e in employees:
        data = e.to_dict()
        if can_view_salary:
            data['metrics'] = _employee_metrics(e, start, end)
            data['customer_total'] = Customer.query.filter_by(owner_id=e.id).count()
        else:
            for field in ('base_salary', 'commission_rate', 'bonus'):
                data.pop(field, None)
        rows.append(data)

    return jsonify({'employees': rows, 'month': month})


@bp.route('/api/employees', methods=['POST'])
def create_employee():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '请填写员工姓名'}), 400

    position = (data.get('position') or 'sales').strip()
    if position not in [p['key'] for p in EMPLOYEE_POSITIONS]:
        position = 'sales'

    hire_date = None
    if data.get('hire_date'):
        try:
            hire_date = datetime.strptime(str(data['hire_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            hire_date = None

    employee = Employee(
        name=name,
        phone=(data.get('phone') or '').strip() or None,
        position=position,
        base_salary=_parse_amount(data.get('base_salary')) or 0,
        commission_rate=_parse_amount(data.get('commission_rate')) or 0,
        bonus=_parse_amount(data.get('bonus')) or 0,
        hire_date=hire_date,
        status=(data.get('status') or 'active'),
        notes=(data.get('notes') or '').strip() or None,
    )
    db.session.add(employee)
    db.session.commit()
    return jsonify(employee.to_dict()), 201


@bp.route('/api/employees/<int:employee_id>', methods=['PUT'])
def update_employee(employee_id):
    employee = Employee.query.get_or_404(employee_id)
    data = request.get_json(silent=True) or {}

    if 'name' in data and (data['name'] or '').strip():
        employee.name = data['name'].strip()
    if 'phone' in data:
        employee.phone = (data['phone'] or '').strip() or None
    if 'position' in data:
        if data['position'] not in [p['key'] for p in EMPLOYEE_POSITIONS]:
            return jsonify({'error': '无效的岗位'}), 400
        employee.position = data['position']
    for field in ('base_salary', 'commission_rate', 'bonus'):
        if field in data:
            value = _parse_amount(data.get(field))
            if value is None or value < 0:
                return jsonify({'error': '金额/比例不能为负'}), 400
            setattr(employee, field, value)
    if 'hire_date' in data:
        if data['hire_date']:
            try:
                employee.hire_date = datetime.strptime(str(data['hire_date'])[:10], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({'error': '入职日期格式应为 YYYY-MM-DD'}), 400
        else:
            employee.hire_date = None
    if 'status' in data:
        if data['status'] not in [s['key'] for s in EMPLOYEE_STATUS]:
            return jsonify({'error': '无效的在职状态'}), 400
        employee.status = data['status']
    if 'notes' in data:
        employee.notes = (data['notes'] or '').strip() or None

    db.session.commit()
    return jsonify(employee.to_dict())


@bp.route('/api/employees/<int:employee_id>', methods=['DELETE'])
def delete_employee(employee_id):
    employee = Employee.query.get_or_404(employee_id)
    linked = Customer.query.filter_by(owner_id=employee.id).count() + \
        Order.query.filter_by(owner_id=employee.id).count() + \
        Contract.query.filter_by(owner_id=employee.id).count()
    if linked:
        return jsonify({
            'error': f'该员工名下还有 {linked} 条客户/订单/合同，不能直接删除；可把状态改为「离职」'
        }), 400
    # 审批记录保留，仅解除员工引用
    Approval.query.filter_by(employee_id=employee.id).update(
        {'employee_id': None}, synchronize_session=False
    )
    db.session.delete(employee)
    db.session.commit()
    return jsonify({'message': '已删除'})


@bp.route('/api/team/overview', methods=['GET'])
def team_overview():
    """团队看板：本月各人业绩 + 汇总"""
    start, end, month = _month_range(request.args.get('month'))
    employees = Employee.query.filter(Employee.status == 'active').all()

    rows = []
    totals = {'customers': 0, 'signed': 0.0, 'received': 0.0, 'receivable': 0.0, 'overdue': 0.0, 'commission': 0.0}
    for e in employees:
        m = _employee_metrics(e, start, end)
        rows.append(dict(e.to_dict(), metrics=m))
        totals['customers'] += m['customer_count']
        totals['signed'] += m['signed_amount']
        totals['received'] += m['received_amount']
        totals['receivable'] += m['receivable']
        totals['overdue'] += m['overdue']
        totals['commission'] += m['commission']

    unassigned_customers = Customer.query.filter(Customer.owner_id.is_(None)).count()
    return jsonify({
        'month': month,
        'start': start.isoformat(),
        'end': end.isoformat(),
        'employees': rows,
        'totals': {k: round(v, 2) if isinstance(v, float) else v for k, v in totals.items()},
        'unassigned_customers': unassigned_customers,
        'pending_approvals': Approval.query.filter_by(status='pending').count(),
    })


@bp.route('/api/payroll', methods=['GET'])
def get_payroll():
    """月度工资单：底薪 + 提成 + 奖金"""
    start, end, month = _month_range(request.args.get('month'))
    employees = Employee.query.filter(Employee.status == 'active') \
        .order_by(Employee.position.asc(), Employee.id.asc()).all()

    rows = []
    total = 0.0
    for e in employees:
        m = _employee_metrics(e, start, end)
        base = round(e.base_salary or 0, 2)
        commission = m['commission']
        bonus = round(e.bonus or 0, 2)
        pay = round(base + commission + bonus, 2)
        total += pay
        rows.append({
            'employee': e.to_dict(),
            'base_salary': base,
            'commission': commission,
            'bonus': bonus,
            'total': pay,
            'metrics': m,
        })

    return jsonify({
        'month': month,
        'rows': rows,
        'total': round(total, 2),
        'headcount': len(rows),
    })


@bp.route('/api/payroll/export', methods=['GET'])
def export_payroll():
    start, end, month = _month_range(request.args.get('month'))
    employees = Employee.query.filter(Employee.status == 'active').all()
    headers = ['姓名', '岗位', '底薪', '本月回款', '提成比例(%)', '提成', '奖金', '应发合计', '本月签约', '名下客户数']
    rows = []
    total = 0.0
    for e in employees:
        m = _employee_metrics(e, start, end)
        base = round(e.base_salary or 0, 2)
        commission = m['commission']
        bonus = round(e.bonus or 0, 2)
        pay = round(base + commission + bonus, 2)
        total += pay
        rows.append([
            e.name, e.get_position_info()['label'], base, m['received_amount'],
            round(e.commission_rate or 0, 2), commission, bonus, pay,
            m['signed_amount'], m['customer_count'],
        ])
    rows.append(['合计', '', '', '', '', '', '', round(total, 2), '', ''])
    return _csv_response(f'payroll-{month}.csv', headers, rows)


@bp.route('/api/approvals', methods=['GET'])
def list_approvals():
    status = (request.args.get('status') or 'pending').strip()
    query = Approval.query
    if status != 'all':
        query = query.filter(Approval.status == status)
    items = query.order_by(Approval.created_at.desc()).limit(100).all()
    return jsonify({
        'approvals': [a.to_dict() for a in items],
        'pending': Approval.query.filter_by(status='pending').count(),
    })


@bp.route('/api/approvals/<int:approval_id>/decide', methods=['POST'])
def decide_approval(approval_id):
    approval = Approval.query.get_or_404(approval_id)
    data = request.get_json(silent=True) or {}
    status = (data.get('status') or '').strip()
    if status not in ('approved', 'rejected'):
        return jsonify({'error': '请选择通过或驳回'}), 400
    if approval.status != 'pending':
        return jsonify({'error': '该审批已处理，不能重复操作'}), 400
    approval.status = status
    approval.decided_by = str(data.get('decided_by') or '老板').strip()
    approval.decided_at = now_cn()
    db.session.commit()
    return jsonify({'success': True, 'approval': approval.to_dict()})

# ==========================================================
# ========== 运营成本 / 收支 ===============================
# ==========================================================

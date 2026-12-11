"""finance 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request, session
from sqlalchemy.exc import IntegrityError
from models import ACCOUNT_HOLDERS, ACCOUNT_KINDS, ACCOUNT_TYPES, Account, Advance, Approval, Budget, BusinessCase, Customer, EXPENSE_CATEGORIES, Expense, FLOW_RECORD_STATUS, FUND_CATEGORIES, FUND_DIRECTIONS, FUND_METHODS, FUND_TYPES, FundFlow, MonthlyPlan, Order, PARTNER_ORG_TYPES, Payment, Product, RECONCILIATION_STATUS, StockMovement, db, now_cn
from blueprints.common import _account_balance, _account_sums, _apply_stock_movement, _budget_rows, _cash_in_between, _csv_response, _expense_summary, _month_bounds, _next_doc_no, _parse_amount, _parse_dt, _payroll_total, _period_bounds, _refunds_between, _revenue_between, _shift_month

bp = Blueprint('finance', __name__)

@bp.route('/api/accounts', methods=['GET'])
def list_accounts():
    accounts = Account.query.order_by(Account.kind.asc(), Account.id.asc()).all()
    own, external = [], []
    for acc in accounts:
        in_total, out_total = _account_sums(acc.id)
        balance = float(acc.opening_balance or 0) + in_total - out_total
        item = acc.to_dict(balance=balance, in_total=in_total, out_total=out_total)
        (own if acc.kind == 'own' else external).append(item)
    return jsonify({
        'own': own,
        'external': external,
        'own_total': round(sum(x['balance'] for x in own), 2),
        'meta': {
            'kinds': ACCOUNT_KINDS,
            'holders': ACCOUNT_HOLDERS,
            'account_types': ACCOUNT_TYPES,
            'partner_org_types': PARTNER_ORG_TYPES,
            'directions': FUND_DIRECTIONS,
            'categories': FUND_CATEGORIES,
            'methods': FUND_METHODS,
            'fund_types': FUND_TYPES,
            'reconciliation_statuses': RECONCILIATION_STATUS,
            'flow_statuses': FLOW_RECORD_STATUS,
        },
    })


@bp.route('/api/accounts', methods=['POST'])
def create_account():
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '账户名称不能为空'}), 400

    kind = data.get('kind') if data.get('kind') in ('own', 'external') else 'own'
    holder = data.get('holder') if data.get('holder') in ('company', 'personal') else 'company'
    account_type = data.get('account_type')
    if account_type not in ('public', 'private'):
        account_type = 'public' if holder == 'company' else 'private'
    holder = 'company' if account_type == 'public' else 'personal'

    customer_id = data.get('customer_id') or data.get('partner_org_id') or None
    customer = Customer.query.get(customer_id) if customer_id else None
    if customer_id and not customer:
        return jsonify({'error': '客户不存在'}), 400
    if customer:
        kind = 'external'
        customer_id = customer.id

    bank_name = (data.get('bank_name') or '').strip()
    account_no = (data.get('account_no') or '').strip()
    if customer_id:
        exists = Account.query.filter_by(customer_id=customer_id,
                                         bank_name=bank_name,
                                         account_no=account_no).first()
        if exists:
            return jsonify({'error': '该客户下已存在相同开户行+账号的账户'}), 400

    opening_balance = _parse_amount(data.get('opening_balance') or 0)
    if opening_balance is None:
        return jsonify({'error': '期初余额格式不正确'}), 400

    is_default = bool(data.get('is_default'))
    if is_default and customer_id:
        Account.query.filter_by(customer_id=customer_id, is_default=True) \
            .update({'is_default': False}, synchronize_session=False)

    account = Account(
        name=name,
        kind=kind,
        holder=holder,
        company_name=(data.get('company_name') or '').strip()
        or ((customer.company or customer.name) if customer else ''),
        bank_name=bank_name,
        bank_branch=(data.get('bank_branch') or '').strip(),
        account_no=account_no,
        account_type=account_type,
        customer_id=customer_id,
        is_default=is_default,
        attachments=(data.get('attachments') or '').strip(),
        contact=(data.get('contact') or '').strip(),
        opening_balance=opening_balance,
        status='active',
        notes=data.get('notes') or '',
    )
    db.session.add(account)
    db.session.commit()
    return jsonify(account.to_dict(balance=float(account.opening_balance or 0))), 201


@bp.route('/api/accounts/<int:account_id>', methods=['PUT'])
def update_account(account_id):
    account = Account.query.get_or_404(account_id)
    data = request.get_json() or {}
    for field in ('name', 'company_name', 'bank_name', 'bank_branch', 'account_no',
                  'contact', 'notes', 'attachments'):
        if field in data:
            setattr(account, field, (data[field] or '').strip())
    if data.get('holder') in ('company', 'personal'):
        account.holder = data['holder']
        account.account_type = 'public' if data['holder'] == 'company' else 'private'
    if data.get('account_type') in ('public', 'private'):
        account.account_type = data['account_type']
        account.holder = 'company' if account.account_type == 'public' else 'personal'
    if data.get('status') in ('active', 'archived'):
        account.status = data['status']
    if 'customer_id' in data or 'partner_org_id' in data:
        customer_id = data.get('customer_id') or data.get('partner_org_id') or None
        customer = Customer.query.get(customer_id) if customer_id else None
        if customer_id and not customer:
            return jsonify({'error': '客户不存在'}), 400
        account.customer_id = customer_id
        if customer:
            account.kind = 'external'
            account.company_name = account.company_name or customer.company or customer.name
    if 'is_default' in data:
        account.is_default = bool(data.get('is_default'))
        if account.is_default and account.customer_id:
            Account.query.filter(Account.customer_id == account.customer_id,
                                 Account.id != account.id, Account.is_default.is_(True)) \
                .update({'is_default': False}, synchronize_session=False)
    if account.customer_id:
        duplicate = Account.query.filter(
            Account.customer_id == account.customer_id,
            Account.bank_name == account.bank_name,
            Account.account_no == account.account_no,
            Account.id != account.id,
        ).first()
        if duplicate:
            return jsonify({'error': '该客户下已存在相同开户行+账号的账户'}), 400
    if 'opening_balance' in data:
        opening_balance = _parse_amount(data.get('opening_balance') or 0)
        if opening_balance is None:
            return jsonify({'error': '期初余额格式不正确'}), 400
        account.opening_balance = opening_balance
    account.updated_at = now_cn()
    db.session.commit()
    return jsonify(account.to_dict(balance=_account_balance(account)))


@bp.route('/api/accounts/<int:account_id>', methods=['DELETE'])
def delete_account(account_id):
    account = Account.query.get_or_404(account_id)
    used = FundFlow.query.filter(
        db.or_(FundFlow.from_account_id == account_id, FundFlow.to_account_id == account_id)
    ).count()
    if used:
        return jsonify({'error': f'该账户已有 {used} 笔流水，不能删除（可改为「停用」）'}), 400
    db.session.delete(account)
    db.session.commit()
    return jsonify({'message': '账户已删除'})


@bp.route('/api/fund-flows', methods=['GET'])
def list_fund_flows():
    query = FundFlow.query

    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    if date_from:
        query = query.filter(FundFlow.flow_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
    if date_to:
        query = query.filter(FundFlow.flow_date <= datetime.strptime(date_to, '%Y-%m-%d').date())

    account_id = request.args.get('account_id', type=int)
    if account_id:
        query = query.filter(db.or_(FundFlow.from_account_id == account_id,
                                    FundFlow.to_account_id == account_id))

    direction = request.args.get('direction')
    if direction in ('in', 'out', 'internal', 'external'):
        query = query.filter(FundFlow.direction == direction)

    fund_type = request.args.get('fund_type')
    if fund_type in {f['key'] for f in FUND_TYPES}:
        query = query.filter(FundFlow.fund_type == fund_type)

    case_id = request.args.get('case_id', type=int)
    if case_id:
        query = query.filter(FundFlow.case_id == case_id)

    customer_id = request.args.get('customer_id', type=int) \
        or request.args.get('partner_org_id', type=int)
    if customer_id:
        query = query.filter(FundFlow.customer_id == customer_id)

    status = request.args.get('status')
    if status in {s['key'] for s in FLOW_RECORD_STATUS}:
        query = query.filter(FundFlow.status == status)

    recon = request.args.get('reconciliation_status')
    if recon in {r['key'] for r in RECONCILIATION_STATUS}:
        query = query.filter(FundFlow.reconciliation_status == recon)

    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(FundFlow.note.like(like),
                                    FundFlow.reference_no.like(like),
                                    FundFlow.flow_no.like(like),
                                    FundFlow.bank_serial_no.like(like),
                                    FundFlow.payer_name.like(like),
                                    FundFlow.payee_name.like(like)))

    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(200, max(1, request.args.get('per_page', 30, type=int)))
    total = query.count()
    flows = query.order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()) \
        .offset((page - 1) * per_page).limit(per_page).all()

    # 选中过滤条件下的流入/流出合计
    all_rows = query.all()
    filtered_in = sum(f.amount or 0 for f in all_rows
                      if f.direction == 'in' and f.status != 'void')
    filtered_out = sum(f.amount or 0 for f in all_rows
                       if f.direction == 'out' and f.status != 'void')

    return jsonify({
        'flows': [f.to_dict() for f in flows],
        'total': total,
        'page': page,
        'pages': (total + per_page - 1) // per_page,
        'per_page': per_page,
        'sum_in': round(float(filtered_in), 2),
        'sum_out': round(float(filtered_out), 2),
    })


@bp.route('/api/fund-flows', methods=['POST'])
def create_fund_flow():
    data = request.get_json() or {}

    direction = data.get('direction')
    if direction not in ('in', 'out', 'internal', 'external'):
        return jsonify({'error': '请选择类型：收款 / 付款 / 内部调拨'}), 400

    amount = _parse_amount(data.get('amount'))
    if amount is None:
        return jsonify({'error': '金额格式不正确'}), 400
    if amount <= 0:
        return jsonify({'error': '金额必须大于 0'}), 400

    fund_type = data.get('fund_type')
    if fund_type not in {f['key'] for f in FUND_TYPES}:
        category = data.get('category')
        fund_type = 'corporate_payment' if category in ('sale', 'purchase') \
            else ('refund' if category == 'refund' else 'other')
    if fund_type in ('advance', 'advance_return'):
        return jsonify({'error': '个人垫付 / 垫付返还请在「垫付」页登记，系统会自动生成资金流水'}), 400

    from_id = data.get('from_account_id') or None
    to_id = data.get('to_account_id') or None
    if direction == 'in' and not to_id:
        return jsonify({'error': '请选择收款的「本公司账户」'}), 400
    if direction == 'out' and not from_id:
        return jsonify({'error': '请选择付款的「本公司账户」'}), 400
    if direction == 'internal' and (not from_id or not to_id):
        return jsonify({'error': '内部调拨需选择转出和转入账户'}), 400
    if direction == 'internal' and from_id == to_id:
        return jsonify({'error': '转出和转入不能是同一个账户'}), 400
    if direction == 'external':
        if not (data.get('payer_name') or '').strip() or not (data.get('payee_name') or '').strip():
            return jsonify({'error': '垫付/返还类流水需填写付款方和收款方'}), 400

    flow_date = now_cn().date()
    if data.get('flow_date'):
        try:
            flow_date = datetime.strptime(data['flow_date'], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': '日期格式应为 YYYY-MM-DD'}), 400

    bank_serial_no = (data.get('bank_serial_no') or '').strip()
    case = None
    contract_id = data.get('contract_id') or None
    order_id = data.get('order_id') or None

    if fund_type == 'corporate_payment':
        case_id = data.get('case_id')
        case = BusinessCase.query.get(case_id) if case_id else None
        if not case:
            return jsonify({'error': '对公货款必须关联业务结算单'}), 400
        if case.status in ('settled', 'archived', 'void'):
            return jsonify({'error': '该结算单已关闭，不能再记资金流水'}), 400
        if not case.contract_id or not case.order_id:
            return jsonify({'error': '业务结算单必须先绑定合同和订单'}), 400
        if direction not in ('in', 'out'):
            return jsonify({'error': '对公货款的资金方向只能是收款或付款'}), 400
        if not bank_serial_no:
            return jsonify({'error': '对公货款必须填写银行流水号'}), 400

        limit = float(case.contract.total_amount or 0) if case.contract else 0.0
        if limit <= 0:
            limit = float(case.total_amount or 0)
        used = sum(float(f.amount or 0) for f in FundFlow.query.filter(
            FundFlow.case_id == case.id,
            FundFlow.fund_type == 'corporate_payment',
            FundFlow.direction == direction,
            FundFlow.status != 'void',
        ).all())
        if limit <= 0:
            return jsonify({'error': '结算单金额为 0，请先补全合同金额'}), 400
        if used + amount > limit + 0.01:
            return jsonify({'error': f'累计金额 ¥{used + amount:.2f} 超过结算金额 ¥{limit:.2f}'}), 400

        contract_id = case.contract_id
        order_id = case.order_id
        if not (data.get('payer_name') or '').strip():
            data['payer_name'] = ((case.customer.company or case.customer.name)
                                  if case.customer else '') if direction == 'in' else ''
        if not (data.get('payee_name') or '').strip():
            data['payee_name'] = ((case.customer.company or case.customer.name)
                                  if case.customer else '') if direction == 'out' else ''
        if not data.get('manager_id'):
            data['manager_id'] = case.manager_id
        if not data.get('customer_id'):
            data['customer_id'] = case.partner_org_id

    if bank_serial_no and FundFlow.query.filter_by(bank_serial_no=bank_serial_no).first():
        return jsonify({'error': '银行流水号已存在'}), 400

    status = data.get('status') if data.get('status') in ('draft', 'confirmed') else 'confirmed'
    recon = data.get('reconciliation_status') \
        if data.get('reconciliation_status') in {r['key'] for r in RECONCILIATION_STATUS} \
        else 'unmatched'

    prefix = f'FF{flow_date.strftime("%Y%m%d")}'
    flow = None
    for _attempt in range(5):
        flow = FundFlow(
            flow_no=_next_doc_no(FundFlow, 'flow_no', prefix),
            flow_date=flow_date,
            direction=direction,
            amount=amount,
            from_account_id=from_id,
            to_account_id=to_id,
            category=data.get('category') or ('transfer' if direction == 'internal' else 'other'),
            method=data.get('method') or 'bank',
            customer_id=data.get('customer_id') or None,
            reference_no=(data.get('reference_no') or '').strip(),
            note=(data.get('note') or '').strip(),
            bank_serial_no=bank_serial_no or None,
            fund_type=fund_type,
            case_id=case.id if case else None,
            manager_id=data.get('manager_id') or None,
            payer_type=(data.get('payer_type') or '').strip(),
            payee_type=(data.get('payee_type') or '').strip(),
            payer_name=(data.get('payer_name') or '').strip(),
            payee_name=(data.get('payee_name') or '').strip(),
            contract_id=contract_id,
            order_id=order_id,
            status=status,
            reconciliation_status=recon,
            created_by=(session.get('user_name') or '系统')[:100],
            attachment=(data.get('attachment') or '').strip(),
        )
        db.session.add(flow)
        try:
            db.session.flush()
            break
        except IntegrityError:
            db.session.rollback()
            flow = None
    if flow is None:
        return jsonify({'error': '流水号生成冲突，请重试'}), 500

    if case:
        from blueprints.funds import _refresh_case
        _refresh_case(case)
    db.session.commit()
    return jsonify(flow.to_dict()), 201


@bp.route('/api/fund-flows/<int:flow_id>', methods=['DELETE'])
def delete_fund_flow(flow_id):
    flow = FundFlow.query.get_or_404(flow_id)
    if (flow.status or 'confirmed') != 'draft':
        return jsonify({'error': '已确认流水不能删除，请使用「红冲」'}), 400
    case_id = flow.case_id
    db.session.delete(flow)
    db.session.flush()
    if case_id:
        from blueprints.funds import _refresh_case
        _refresh_case(BusinessCase.query.get(case_id))
    db.session.commit()
    return jsonify({'message': '流水已删除'})


@bp.route('/api/finance/summary', methods=['GET'])
def finance_summary():
    """回款看板：本月回款 / 应收总额 / 逾期应收 / 欠款排行"""
    now = now_cn()
    month_start = datetime(now.year, now.month, 1)

    month_in = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(
        Payment.paid_at >= month_start, Payment.direction != 'out'
    ).scalar() or 0.0
    month_out = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(
        Payment.paid_at >= month_start, Payment.direction == 'out'
    ).scalar() or 0.0
    month_received = round(float(month_in) - float(month_out), 2)

    active_orders = Order.query.filter(Order.status != 'cancelled').all()
    receivable_total = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0) for o in active_orders
    ), 2)
    overdue_orders = [o for o in active_orders if o.overdue_days > 0]
    overdue_total = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0) for o in overdue_orders
    ), 2)

    by_customer = {}
    for o in active_orders:
        rest = round((o.total_amount or 0) - (o.received_amount or 0), 2)
        if rest <= 0.01:
            continue
        item = by_customer.setdefault(o.customer_id, {
            'customer_id': o.customer_id,
            'customer_name': o.customer.name if o.customer else '未知',
            'company': o.customer.company if o.customer else '',
            'amount': 0.0,
            'overdue': 0.0,
            'orders': 0,
        })
        item['amount'] = round(item['amount'] + rest, 2)
        item['orders'] += 1
        if o.overdue_days > 0:
            item['overdue'] = round(item['overdue'] + rest, 2)

    debtors = sorted(by_customer.values(), key=lambda x: x['amount'], reverse=True)[:8]
    recent_payments = Payment.query.order_by(Payment.paid_at.desc(), Payment.id.desc()).limit(8).all()

    return jsonify({
        'month_received': round(month_received, 2),
        'receivable_total': receivable_total,
        'overdue_total': overdue_total,
        'overdue_count': len(overdue_orders),
        'unpaid_order_count': len([o for o in active_orders if o.payment_status != 'paid']),
        'debtors': debtors,
        'recent_payments': [p.to_dict() for p in recent_payments],
        'overdue_orders': [{
            'id': o.id,
            'order_no': o.order_no,
            'customer_name': o.customer.name if o.customer else '',
            'receivable': round((o.total_amount or 0) - (o.received_amount or 0), 2),
            'overdue_days': o.overdue_days,
        } for o in sorted(overdue_orders, key=lambda x: x.overdue_days, reverse=True)[:6]],
    })

# ==========================================================
# ========== 跟进待办 ======================================
# ==========================================================


@bp.route('/api/budgets/<month_key>', methods=['GET'])
def get_budgets(month_key):
    start, end, key = _month_bounds(month_key)
    items = _budget_rows(key, start, end)
    total_budget = round(sum(i['budget'] for i in items), 2)
    total_actual = round(sum(i['actual'] for i in items), 2)
    return jsonify({
        'month': key,
        'items': items,
        'total_budget': total_budget,
        'total_actual': total_actual,
        'over_count': len([i for i in items if i['over']]),
    })


@bp.route('/api/budgets/<month_key>', methods=['PUT'])
def save_budgets(month_key):
    try:
        datetime.strptime(month_key + '-01', '%Y-%m-%d')
    except ValueError:
        return jsonify({'error': '月份格式应为 YYYY-MM'}), 400

    data = request.get_json(silent=True) or {}
    items = data.get('items') or []
    for item in items:
        category = (item.get('category') or '').strip()
        if not category:
            continue
        amount = _parse_amount(item.get('amount'))
        if amount is None or amount < 0:
            return jsonify({'error': '预算金额不能为负'}), 400
        budget = Budget.query.filter_by(month=month_key, category=category).first()
        if not budget:
            budget = Budget(month=month_key, category=category, amount=amount)
            db.session.add(budget)
        else:
            budget.amount = amount
    db.session.commit()
    return jsonify({'success': True, 'message': '预算已保存'})


@bp.route('/api/budgets', methods=['GET'])
def get_budgets_by_period():
    period = request.args.get('period', 'month')
    key = request.args.get('key', '')
    start, end, period_key = _period_bounds(period, key)
    items = _budget_rows(period_key, start, end)
    return jsonify({
        'period_type': (period or 'month').lower(),
        'period_key': period_key,
        'start': start.isoformat(),
        'end': end.isoformat(),
        'items': items,
        'total_budget': round(sum(i['budget'] for i in items), 2),
        'total_actual': round(sum(i['actual'] for i in items), 2),
        'over_count': len([i for i in items if i['over']]),
    })


@bp.route('/api/budgets', methods=['PUT'])
def save_budgets_by_period():
    data = request.get_json(silent=True) or {}
    period = (data.get('period') or 'month').lower()
    if period not in ('month', 'quarter', 'year'):
        return jsonify({'error': '周期只能是 month / quarter / year'}), 400
    start, end, period_key = _period_bounds(period, data.get('key'))

    for item in (data.get('items') or []):
        category = (item.get('category') or '').strip()
        if not category:
            continue
        amount = _parse_amount(item.get('amount'))
        if amount is None or amount < 0:
            return jsonify({'error': '预算金额不能为负'}), 400
        budget = Budget.query.filter_by(month=period_key, category=category).first()
        if not budget:
            budget = Budget(month=period_key, category=category, amount=amount, period_type=period)
            db.session.add(budget)
        else:
            budget.amount = amount
            budget.period_type = period
    db.session.commit()
    return jsonify({'success': True, 'message': '预算已保存', 'period_key': period_key})


@bp.route('/api/expenses', methods=['GET'])
def list_expenses():
    month = (request.args.get('month') or '').strip()
    category = (request.args.get('category') or '').strip()
    start, end, month_key = _month_bounds(month)

    query = Expense.query.filter(Expense.expense_date >= start, Expense.expense_date < end)
    if category:
        query = query.filter(Expense.category == category)
    items = query.order_by(Expense.expense_date.desc(), Expense.id.desc()).all()

    _, total, breakdown = _expense_summary(start, end)
    return jsonify({
        'month': month_key,
        'expenses': [e.to_dict() for e in items],
        'total': total,
        'breakdown': breakdown,
        'categories': EXPENSE_CATEGORIES,
    })


@bp.route('/api/expenses', methods=['POST'])
def create_expense():
    data = request.get_json(silent=True) or {}
    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '金额必须大于 0'}), 400

    category = (data.get('category') or 'other').strip()
    if category not in [c['key'] for c in EXPENSE_CATEGORIES]:
        category = 'other'

    expense_date = _parse_dt(data.get('expense_date'), now_cn())
    product_id = data.get('product_id') or None
    try:
        quantity = int(data.get('quantity') or 0)
    except (TypeError, ValueError):
        return jsonify({'error': '数量必须是整数'}), 400

    paid = data.get('paid')
    paid = True if paid is None else bool(paid)
    expense = Expense(
        category=category,
        amount=amount,
        expense_date=expense_date,
        note=(data.get('note') or '').strip() or None,
        supplier=(data.get('supplier') or '').strip() or None,
        product_id=product_id,
        quantity=quantity if product_id else 0,
        paid=paid,
        paid_at=now_cn() if paid else None,
    )
    db.session.add(expense)
    db.session.flush()  # 先拿到 expense.id，库存流水的 reference_no 才能反查

    # 进货关联了产品：同步入库
    if category == 'purchase' and product_id and quantity > 0:
        product = Product.query.get(product_id)
        if not product:
            db.session.rollback()
            return jsonify({'error': '产品不存在'}), 404
        # 进货入库统一走库存变动入口（原子累加）
        _apply_stock_movement(
            product, 'in', quantity,
            unit_price=round(amount / quantity, 2),
            reason='进货支出登记自动入库',
            reference_no=f'EXP{expense.id}',
            operator='财务',
        )

    db.session.commit()
    return jsonify(expense.to_dict()), 201


@bp.route('/api/expenses/<int:expense_id>', methods=['PUT'])
def update_expense(expense_id):
    expense = Expense.query.get_or_404(expense_id)
    data = request.get_json(silent=True) or {}

    if 'amount' in data:
        amount = _parse_amount(data.get('amount'))
        if amount is None or amount <= 0:
            return jsonify({'error': '金额必须大于 0'}), 400
        expense.amount = amount
    if 'category' in data and data['category'] in [c['key'] for c in EXPENSE_CATEGORIES]:
        expense.category = data['category']
    if 'expense_date' in data:
        expense.expense_date = _parse_dt(data['expense_date'], expense.expense_date)
    if 'note' in data:
        expense.note = (data['note'] or '').strip() or None
    if 'supplier' in data:
        expense.supplier = (data['supplier'] or '').strip() or None

    db.session.commit()
    return jsonify(expense.to_dict())


@bp.route('/api/expenses/<int:expense_id>/pay', methods=['POST'])
def pay_expense(expense_id):
    """标记支出已付款（应付账款结清）"""
    expense = Expense.query.get_or_404(expense_id)
    expense.paid = True
    expense.paid_at = now_cn()
    db.session.commit()
    return jsonify({'success': True, 'expense': expense.to_dict()})


@bp.route('/api/expenses/<int:expense_id>', methods=['DELETE'])
def delete_expense(expense_id):
    expense = Expense.query.get_or_404(expense_id)
    # 进货支出删除时回滚当初的自动入库，避免库存虚增
    # 只回滚本笔支出确实产生过的入库流水（历史数据可能没有关联流水）
    movement = StockMovement.query.filter_by(
        reference_no=f'EXP{expense.id}', product_id=expense.product_id
    ).first() if expense.category == 'purchase' else None
    if movement and (expense.quantity or 0) > 0:
        product = Product.query.get(expense.product_id)
        if product:
            try:
                _apply_stock_movement(
                    product, 'out', expense.quantity,
                    unit_price=round((expense.amount or 0) / expense.quantity, 2),
                    reason='删除进货支出回滚入库',
                    reference_no=f'EXP{expense.id}',
                    operator='财务',
                )
            except ValueError as exc:
                db.session.rollback()
                return jsonify({'error': f'无法删除：{exc}'}), 400
    db.session.delete(expense)
    db.session.commit()
    return jsonify({'message': '已删除'})


@bp.route('/api/finance/overview', methods=['GET'])
def finance_overview():
    """经营看板：收入 / 成本 / 利润 / 现金流 + 下月计划"""
    start, end, month_key = _month_bounds(request.args.get('month'))
    year_start = datetime(start.year, 1, 1)
    year_end = datetime(start.year + 1, 1, 1)

    revenue = _revenue_between(start, end)
    revenue_year = _revenue_between(year_start, year_end)
    cash_in = _cash_in_between(start, end)

    rows, expense_total, breakdown = _expense_summary(start, end)
    payroll = _payroll_total(start, end)
    cost_total = round(expense_total + payroll, 2)
    # 现金净额只扣减已付款支出，未付款的应付账款不应占用现金
    paid_expense_total = round(sum(
        (-(r.amount or 0) if r.category == 'purchase_refund' else (r.amount or 0))
        for r in rows if r.paid
    ), 2)
    cash_net = round(cash_in - paid_expense_total - payroll, 2)

    cost_breakdown = [dict(c, amount=0.0) for c in EXPENSE_CATEGORIES]
    cost_breakdown.append({'key': 'salary', 'label': '工资', 'icon': '👥', 'color': '#1B7F3B', 'amount': payroll})
    for item in cost_breakdown:
        if item['key'] != 'salary':
            for b in breakdown:
                if b['key'] == item['key']:
                    item['amount'] = b['amount']
    cost_breakdown = [c for c in cost_breakdown if c['amount'] > 0]
    cost_breakdown.sort(key=lambda x: x['amount'], reverse=True)

    # 上月对比
    prev_start, prev_end, prev_key = _month_bounds(_shift_month(month_key, -1))
    prev_revenue = _revenue_between(prev_start, prev_end)
    prev_payroll = _payroll_total(prev_start, prev_end)
    _, prev_expense_total, _ = _expense_summary(prev_start, prev_end)
    prev_cost = round(prev_payroll + prev_expense_total, 2)
    prev_profit = round(prev_revenue - prev_cost, 2)

    # 下月进货计划
    next_key = _shift_month(month_key, 1)
    next_plan = MonthlyPlan.query.filter_by(month=next_key).first()
    cur_plan = MonthlyPlan.query.filter_by(month=month_key).first()
    actual_purchase = round(sum(r.amount or 0 for r in rows if r.category == 'purchase'), 2)

    refunds = _refunds_between(start, end)
    # 退款已在 create_order_refund 中冲减 Order.total_amount，这里不再重复扣减
    net_revenue = revenue
    profit_net = round(net_revenue - cost_total, 2)

    unpaid = Expense.query.filter(
        Expense.paid.is_(False),
        Expense.expense_date < end,
    ).order_by(Expense.expense_date.asc()).all()
    payable_total = round(sum(e.amount or 0 for e in unpaid), 2)
    active_orders = Order.query.filter(Order.status != 'cancelled').all()
    receivable_total = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0) for o in active_orders
    ), 2)
    overdue_total = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0)
        for o in active_orders if o.overdue_days > 0
    ), 2)

    budget_items = _budget_rows(month_key, start, end)
    budget_total = round(sum(i['budget'] for i in budget_items), 2)
    budget_actual = round(sum(i['actual'] for i in budget_items), 2)

    return jsonify({
        'month': month_key,
        'revenue': revenue,
        'revenue_year': revenue_year,
        'refunds': refunds,
        'net_revenue': net_revenue,
        'cash_in': cash_in,
        'cost': cost_total,
        'payroll': payroll,
        'expense_total': expense_total,
        'profit': profit_net,
        'margin': round(profit_net / net_revenue * 100, 1) if net_revenue > 0 else 0,
        'cash_net': cash_net,
        'cost_breakdown': cost_breakdown,
        'payable': {
            'total': payable_total,
            'count': len(unpaid),
            'items': [e.to_dict() for e in unpaid[:6]],
        },
        'receivable': {
            'total': receivable_total,
            'overdue': overdue_total,
            'count': len([o for o in active_orders
                          if (o.total_amount or 0) - (o.received_amount or 0) > 0.01]),
        },
        'pending_approvals': Approval.query.filter_by(status='pending').count(),
        'budget': {
            'total_budget': budget_total,
            'total_actual': budget_actual,
            'over_count': len([i for i in budget_items if i['over']]),
            'items': [i for i in budget_items if i['budget'] > 0 or i['actual'] > 0],
        },
        'prev': {
            'month': prev_key,
            'revenue': prev_revenue,
            'cost': prev_cost,
            'profit': prev_profit,
        },
        'purchase': {
            'actual': actual_purchase,
            'plan': (cur_plan.to_dict() if cur_plan else None),
            'next_month': next_key,
            'next_plan': (next_plan.to_dict() if next_plan else None),
        },
    })


@bp.route('/api/finance/trend', methods=['GET'])
def finance_trend():
    """近 N 个月 收入/成本/利润"""
    months = request.args.get('months', 6, type=int) or 6
    months = max(1, min(24, months))
    _, _, current = _month_bounds(request.args.get('month'))

    points = []
    for i in range(months - 1, -1, -1):
        key = _shift_month(current, -i)
        s, e, _ = _month_bounds(key)
        rev = _revenue_between(s, e)
        refunds = _refunds_between(s, e)
        pay = _payroll_total(s, e)
        _, exp, _ = _expense_summary(s, e)
        cost = round(pay + exp, 2)
        points.append({
            'month': key,
            'revenue': rev,
            'refunds': refunds,
            'net_revenue': rev,
            'cost': cost,
            'payroll': pay,
            'expense': exp,
            'profit': round(rev - cost, 2),
        })
    return jsonify({'points': points})


@bp.route('/api/plans/<month_key>', methods=['GET'])
def get_month_plan(month_key):
    plan = MonthlyPlan.query.filter_by(month=month_key).first()
    return jsonify({'plan': plan.to_dict() if plan else None})


@bp.route('/api/plans/<month_key>', methods=['PUT'])
def save_month_plan(month_key):
    data = request.get_json(silent=True) or {}
    try:
        datetime.strptime(month_key + '-01', '%Y-%m-%d')
    except ValueError:
        return jsonify({'error': '月份格式应为 YYYY-MM'}), 400

    plan = MonthlyPlan.query.filter_by(month=month_key).first()
    if not plan:
        plan = MonthlyPlan(month=month_key)
        db.session.add(plan)

    for field in ('planned_purchase', 'planned_revenue'):
        if field in data:
            value = _parse_amount(data.get(field))
            if value is None or value < 0:
                return jsonify({'error': '金额不能为负'}), 400
            setattr(plan, field, value)
    if 'note' in data:
        plan.note = (data.get('note') or '').strip() or None

    db.session.commit()
    return jsonify(plan.to_dict())


@bp.route('/api/finance/export', methods=['GET'])
def export_expenses():
    start, end, month_key = _month_bounds(request.args.get('month'))
    rows, total, _ = _expense_summary(start, end)
    headers = ['日期', '类别', '金额', '供应商', '关联产品', '数量', '备注']
    data = []
    for r in sorted(rows, key=lambda x: x.expense_date or now_cn()):
        data.append([
            r.expense_date.strftime('%Y-%m-%d') if r.expense_date else '',
            r.get_category_info()['label'],
            round(r.amount or 0, 2),
            r.supplier or '',
            r.product.name if r.product else '',
            r.quantity or '',
            r.note or '',
        ])
    data.append(['合计', '', round(total, 2), '', '', '', ''])
    return _csv_response(f'expenses-{month_key}.csv', headers, data)

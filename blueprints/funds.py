"""资金账户 · 四流合一（合同流 / 发票流 / 资金流 / 货物流）。

本蓝图负责：
- 合作组织（及客户经理绑定关系）
- 业务结算单（四流聚合主档 + 关闭校验）
- 发票、垫付单、货物流
- 资金流水的四流字段校验、勾对、红冲

账户本身的 CRUD 仍在 blueprints/finance.py（保持 /api/accounts 兼容），
这里只做与四流相关的扩展校验。
"""
import json
import re
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request, session
from sqlalchemy.exc import IntegrityError

from models import (
    ACCOUNT_TYPES, ADVANCE_STATUS, Account, Advance, BUSINESS_CASE_STATUS,
    BusinessCase, Contract, Customer, CustomerManager, Employee,
    FLOW_RECORD_STATUS, FOUR_FLOW_ITEMS,
    FUND_CATEGORIES, FUND_DIRECTIONS, FUND_METHODS, FUND_PARTY_TYPES, FUND_TYPES,
    FundFlow, GOODS_FLOW_STATUS, GOODS_FLOW_TYPES, GoodsFlow, INVOICE_STATUS,
    INVOICE_TYPES, Invoice, Order, PARTNER_ORG_TYPES,
    RECONCILIATION_STATUS, db, now_cn,
)
from blueprints.common import (
    _account_balance, _next_doc_no, _parse_amount, _parse_dt,
)

bp = Blueprint('funds', __name__)

CREDIT_CODE_RE = re.compile(r'^[0-9A-Z]{18}$')


# ============================================================
# 通用小工具
# ============================================================

def _operator():
    return (session.get('user_name') or '系统')[:100]


def _parse_date(value, default=None):
    return _parse_dt(value, default=default).date() if _parse_dt(value) else default


def _json_load(text, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _json_dump(value):
    return json.dumps(value, ensure_ascii=False)


def _paginate(query, default_per_page=30):
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(200, max(1, request.args.get('per_page', default_per_page, type=int)))
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    return items, {
        'total': total,
        'page': page,
        'per_page': per_page,
        'pages': (total + per_page - 1) // per_page,
    }


def _flow_no(flow_date):
    return _next_doc_no(FundFlow, 'flow_no', f'FF{flow_date.strftime("%Y%m%d")}')


def _case_is_closed(case):
    return case.status in ('settled', 'archived', 'void')


# ============================================================
# 四流状态计算与校验
# ============================================================

def _case_metrics(case):
    """计算一张结算单的四流完成情况与金额汇总。"""
    flows = FundFlow.query.filter_by(case_id=case.id) \
        .filter(FundFlow.status != 'void').all()
    invoices = Invoice.query.filter_by(case_id=case.id) \
        .filter(Invoice.status.notin_(['void', 'red'])).all()
    goods = GoodsFlow.query.filter_by(case_id=case.id).all()

    corp_flows = [f for f in flows if f.fund_type == 'corporate_payment']
    fund_in = round(sum(float(f.amount or 0) for f in corp_flows if f.direction == 'in'), 2)
    fund_out = round(sum(float(f.amount or 0) for f in corp_flows if f.direction == 'out'), 2)
    invoice_total = round(sum(float(i.total_amount or 0) for i in invoices), 2)

    out_qty = sum(int(g.quantity or 0) for g in goods
                  if g.flow_type in ('outbound', 'inbound') and g.status != 'exception')
    receipt_qty = sum(int(g.quantity or 0) for g in goods
                      if g.flow_type == 'receipt' and g.status == 'received')
    has_receipt = any(g.flow_type == 'receipt' and g.status == 'received' for g in goods)

    contract_ok = bool(case.contract_id and case.order_id)
    invoice_ok = bool(invoices) and invoice_total > 0
    fund_ok = bool(corp_flows)
    goods_ok = has_receipt and out_qty > 0

    missing = []
    if not contract_ok:
        missing.append('合同流')
    if not invoice_ok:
        missing.append('发票流')
    if not fund_ok:
        missing.append('资金流')
    if not goods_ok:
        missing.append('货物流')

    return {
        'contract': contract_ok,
        'invoice': invoice_ok,
        'fund': fund_ok,
        'goods': goods_ok,
        'contract_id': case.contract_id,
        'contract_no': case.contract.contract_no if case.contract else '',
        'order_id': case.order_id,
        'invoice_total': invoice_total,
        'invoice_count': len(invoices),
        'fund_in': fund_in,
        'fund_out': fund_out,
        'fund_count': len(corp_flows),
        'goods_out_qty': out_qty,
        'receipt_qty': receipt_qty,
        'missing': missing,
        'checked_at': now_cn().isoformat(),
    }


def _refresh_case(case, commit=False):
    """重算结算单的四流状态、金额与进度状态（调用方负责 commit）。"""
    metrics = _case_metrics(case)
    case.four_flow_status = _json_dump(metrics)
    case.invoice_amount = metrics['invoice_total']
    case.fund_amount = round(metrics['fund_in'] + metrics['fund_out'], 2)

    if case.status not in ('settled', 'archived', 'void'):
        if all(metrics[k] for k in ('contract', 'invoice', 'fund', 'goods')):
            case.status = 'reconciling'
        elif metrics['invoice_count'] or metrics['fund_count'] or metrics['receipt_qty']:
            case.status = 'partial'
        else:
            case.status = 'draft'
    case.updated_at = now_cn()
    if commit:
        db.session.commit()
    return metrics


def _case_close_errors(case, metrics):
    """关闭结算单前的硬性校验。"""
    errors = []
    if metrics['missing']:
        errors.append('四流不完整：缺少' + '、'.join(metrics['missing']))

    limit = float(case.total_amount or 0)
    if case.contract and (case.contract.total_amount or 0) > 0:
        limit = float(case.contract.total_amount or 0)
    if limit <= 0:
        errors.append('结算单金额为 0，请先填写合同金额')
    if metrics['invoice_total'] > limit + 0.01:
        errors.append(f'开票累计 ¥{metrics["invoice_total"]:.2f} 超过合同金额 ¥{limit:.2f}')
    if metrics['fund_in'] > limit + 0.01:
        errors.append(f'对公收款 ¥{metrics["fund_in"]:.2f} 超过应收 ¥{limit:.2f}')
    if metrics['fund_out'] > limit + 0.01:
        errors.append(f'对公付款 ¥{metrics["fund_out"]:.2f} 超过应付 ¥{limit:.2f}')
    if metrics['receipt_qty'] > metrics['goods_out_qty']:
        errors.append('签收数量大于出库数量')

    advances = Advance.query.filter_by(case_id=case.id) \
        .filter(Advance.status != 'void').all()
    unfinished = [a.advance_no for a in advances if a.status != 'closed']
    if unfinished:
        errors.append('垫付单未完成结算/返还：' + '、'.join(unfinished[:5]))
    return errors


# ============================================================
# 元数据（下拉选项）
# ============================================================

def _customer_name(customer):
    """客户公司名优先；没有公司名时退回联系人姓名。"""
    if not customer:
        return ''
    return (customer.company or customer.name or '').strip()


@bp.route('/api/funds/meta', methods=['GET'])
def funds_meta():
    orgs = Customer.query.filter(
        Customer.status == 'active',
        db.or_(Customer.is_own_company.is_(False), Customer.is_own_company.is_(None)),
    ).order_by(Customer.company.asc(), Customer.name.asc()).all()
    own_accounts = Account.query.filter(Account.kind == 'own', Account.status == 'active') \
        .order_by(Account.id.asc()).all()
    employees = Employee.query.filter(Employee.status == 'active') \
        .order_by(Employee.name.asc()).all()
    contracts = Contract.query.order_by(Contract.created_at.desc()).limit(500).all()
    orders = Order.query.order_by(Order.created_at.desc()).limit(500).all()
    cases = BusinessCase.query.order_by(BusinessCase.created_at.desc()).limit(300).all()

    return jsonify({
        'enums': {
            'partner_org_types': PARTNER_ORG_TYPES,
            'account_types': ACCOUNT_TYPES,
            'fund_directions': FUND_DIRECTIONS,
            'fund_types': FUND_TYPES,
            'fund_party_types': FUND_PARTY_TYPES,
            'fund_categories': FUND_CATEGORIES,
            'fund_methods': FUND_METHODS,
            'reconciliation_statuses': RECONCILIATION_STATUS,
            'flow_statuses': FLOW_RECORD_STATUS,
            'case_statuses': BUSINESS_CASE_STATUS,
            'advance_statuses': ADVANCE_STATUS,
            'invoice_types': INVOICE_TYPES,
            'invoice_statuses': INVOICE_STATUS,
            'goods_flow_types': GOODS_FLOW_TYPES,
            'goods_flow_statuses': GOODS_FLOW_STATUS,
            'four_flow_items': FOUR_FLOW_ITEMS,
        },
        'partner_orgs': [{'id': o.id, 'name': _customer_name(o),
                          'credit_code': o.credit_code or o.tax_no or '',
                          'customer_id': o.id,
                          'manager_id': o.owner_id,
                          'manager_name': o.owner.name if o.owner else '',
                          'org_type': o.org_type or 'customer'} for o in orgs],
        'own_accounts': [{'id': a.id, 'name': a.name} for a in own_accounts],
        'accounts': [{'id': a.id, 'name': a.name, 'kind': a.kind,
                      'company_name': a.company_name or '',
                      'partner_org_id': a.customer_id,
                      'customer_id': a.customer_id,
                      'account_no_tail': (a.account_no or '')[-4:]} for a in
                     Account.query.filter(Account.status == 'active').order_by(Account.id.asc()).all()],
        'employees': [{'id': e.id, 'name': e.name, 'position': e.position} for e in employees],
        'contracts': [{'id': c.id, 'contract_no': c.contract_no, 'title': c.title,
                       'total_amount': round(float(c.total_amount or 0), 2),
                       'customer_id': c.customer_id} for c in contracts],
        'orders': [{'id': o.id, 'order_no': o.order_no, 'contract_id': o.contract_id,
                    'customer_id': o.customer_id,
                    'total_amount': round(float(o.total_amount or 0), 2)} for o in orders],
        'cases': [{'id': c.id, 'case_no': c.case_no, 'partner_org_id': c.partner_org_id,
                   'customer_id': c.partner_org_id,
                   'contract_id': c.contract_id, 'order_id': c.order_id,
                   'manager_id': c.manager_id,
                   'total_amount': round(float(c.total_amount or 0), 2),
                   'status': c.status} for c in cases],
    })


# ============================================================
# 合作组织
# ============================================================

def _org_to_dict(customer, include_accounts=False, include_managers=False):
    org_type_info = next((t for t in PARTNER_ORG_TYPES
                          if t['key'] == (customer.org_type or 'customer')),
                         PARTNER_ORG_TYPES[0])
    data = {
        'id': customer.id,
        'customer_id': customer.id,
        'org_code': customer.org_code or '',
        'name': _customer_name(customer),
        'contact_name': customer.name or '',
        'credit_code': customer.credit_code or customer.tax_no or '',
        'org_type': customer.org_type or 'customer',
        'org_type_label': org_type_info.get('label', ''),
        'manager_id': customer.owner_id,
        'manager_name': customer.owner.name if customer.owner else '',
        'legal_person': customer.legal_person or '',
        'tax_address': customer.tax_address or '',
        'tax_phone': customer.tax_phone or '',
        'status': customer.status,
        'status_label': '停用' if customer.status == 'inactive' else '启用',
        'remark': customer.notes or '',
        'account_count': customer.accounts.count() if customer.id else 0,
        'case_count': customer.business_cases.count() if customer.id else 0,
        'created_at': customer.created_at.isoformat() if customer.created_at else None,
    }
    if include_accounts:
        data['accounts'] = [a.to_dict(balance=None) for a in
                            customer.accounts.order_by(Account.id.asc()).all()]
    if include_managers:
        links = CustomerManager.query.filter_by(customer_id=customer.id) \
            .order_by(CustomerManager.is_primary.desc(), CustomerManager.id.asc()).all()
        data['managers'] = [m.to_dict() for m in links]
    return data


@bp.route('/api/partner-orgs', methods=['GET'])
def list_partner_orgs():
    """合作客户列表（原合作组织，合并后直接查询 customer）。"""
    query = Customer.query.filter(
        db.or_(Customer.is_own_company.is_(False), Customer.is_own_company.is_(None))
    )
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(
            Customer.company.like(like),
            Customer.name.like(like),
            Customer.credit_code.like(like),
            Customer.tax_no.like(like),
            Customer.org_code.like(like),
        ))
    org_type = request.args.get('org_type')
    if org_type in {o['key'] for o in PARTNER_ORG_TYPES}:
        query = query.filter(Customer.org_type == org_type)
    status = request.args.get('status')
    if status in ('active', 'inactive'):
        query = query.filter(Customer.status == status)

    query = query.order_by(Customer.created_at.desc())
    items, page = _paginate(query)
    return jsonify({
        'orgs': [_org_to_dict(o) for o in items],
        **page,
    })


@bp.route('/api/partner-orgs/<int:org_id>', methods=['GET'])
def get_partner_org(org_id):
    customer = Customer.query.get_or_404(org_id)
    data = _org_to_dict(customer, include_accounts=True, include_managers=True)
    data['cases'] = [c.to_dict() for c in
                     customer.business_cases.order_by(BusinessCase.id.desc()).limit(50).all()]
    return jsonify(data)


def _org_payload(data, customer=None):
    """校验并写入合作客户字段，返回 (customer, error)。"""
    name = (data.get('name') or '').strip()
    if not name:
        return None, '合作客户名称不能为空'
    credit_code = (data.get('credit_code') or '').strip().upper()
    if credit_code:
        if not CREDIT_CODE_RE.match(credit_code):
            return None, '统一社会信用代码应为 18 位数字或大写字母'
        exists = Customer.query.filter(db.or_(
            Customer.credit_code == credit_code,
            Customer.tax_no == credit_code,
        ))
        if customer:
            exists = exists.filter(Customer.id != customer.id)
        if exists.first():
            return None, '统一社会信用代码已存在'

    org_type = data.get('org_type') or 'customer'
    if org_type not in {o['key'] for o in PARTNER_ORG_TYPES}:
        org_type = 'customer'
    manager_id = data.get('manager_id') or None
    if manager_id and not db.session.get(Employee, manager_id):
        return None, '客户经理不存在'

    target = customer or Customer(sales_stage='won')
    old_company = (target.company or '').strip()
    target.company = name
    # 新建或原名称与公司名一致时同步联系人姓名；已有独立联系人则保留
    if not (target.name or '').strip() or (target.name or '').strip() == old_company:
        target.name = name
    target.credit_code = credit_code or None
    if credit_code:
        target.tax_no = credit_code
    target.org_type = org_type
    target.owner_id = manager_id
    target.legal_person = (data.get('legal_person') or '').strip()
    target.tax_address = (data.get('tax_address') or '').strip()
    target.tax_phone = (data.get('tax_phone') or '').strip()
    target.status = 'inactive' if data.get('status') == 'inactive' else 'active'
    target.notes = (data.get('remark') or '').strip()
    target.updated_at = now_cn()
    return target, None


@bp.route('/api/partner-orgs', methods=['POST'])
def create_partner_org():
    data = request.get_json(silent=True) or {}
    org, error = _org_payload(data)
    if error:
        return jsonify({'error': error}), 400

    prefix = f'PO{now_cn().strftime("%Y%m%d")}'
    org.org_code = _next_doc_no(Customer, 'org_code', prefix)
    db.session.add(org)
    db.session.flush()

    if org.owner_id:
        db.session.add(CustomerManager(
            customer_id=org.id, employee_id=org.owner_id,
            start_date=now_cn().date(), is_primary=True,
        ))
    db.session.commit()
    return jsonify(_org_to_dict(org)), 201


@bp.route('/api/partner-orgs/<int:org_id>', methods=['PUT'])
def update_partner_org(org_id):
    org = Customer.query.get_or_404(org_id)
    data = request.get_json(silent=True) or {}
    old_manager = org.owner_id
    org, error = _org_payload(data, org)
    if error:
        return jsonify({'error': error}), 400

    # 客户经理变更：结束旧的主绑定，写入新的历史绑定
    if org.owner_id and org.owner_id != old_manager:
        today = now_cn().date()
        for link in CustomerManager.query.filter_by(
                customer_id=org.id, is_primary=True, end_date=None).all():
            link.end_date = today
            link.is_primary = False
        db.session.add(CustomerManager(
            customer_id=org.id, employee_id=org.owner_id,
            start_date=today, is_primary=True,
        ))
    db.session.commit()
    return jsonify(_org_to_dict(org))


@bp.route('/api/partner-orgs/<int:org_id>', methods=['DELETE'])
def delete_partner_org(org_id):
    org = Customer.query.get_or_404(org_id)
    if org.accounts.count():
        return jsonify({'error': '该客户下还有资金账户，不能删除'}), 400
    if org.business_cases.count():
        return jsonify({'error': '该客户已有业务结算单，不能删除（可改为停用）'}), 400
    if org.advances.count():
        return jsonify({'error': '该客户已有垫付单，不能删除（可改为停用）'}), 400
    if org.orders.count() or Contract.query.filter_by(customer_id=org.id).first():
        return jsonify({'error': '该客户已有订单/合同，不能删除（可改为停用）'}), 400
    CustomerManager.query.filter_by(customer_id=org.id).delete()
    db.session.delete(org)
    db.session.commit()
    return jsonify({'message': '合作客户已删除'})


@bp.route('/api/partner-orgs/<int:org_id>/managers', methods=['POST'])
def bind_partner_manager(org_id):
    org = Customer.query.get_or_404(org_id)
    data = request.get_json(silent=True) or {}
    employee_id = data.get('employee_id')
    employee = db.session.get(Employee, employee_id) if employee_id else None
    if not employee:
        return jsonify({'error': '请选择客户经理'}), 400

    start_date = _parse_date(data.get('start_date'), now_cn().date())
    is_primary = bool(data.get('is_primary'))
    today = now_cn().date()

    if is_primary:
        for link in CustomerManager.query.filter_by(
                customer_id=org.id, is_primary=True, end_date=None).all():
            link.end_date = today
            link.is_primary = False
        org.owner_id = employee.id

    link = CustomerManager(customer_id=org.id, employee_id=employee.id,
                           start_date=start_date, is_primary=is_primary)
    db.session.add(link)
    db.session.commit()
    return jsonify(link.to_dict()), 201


@bp.route('/api/partner-orgs/<int:org_id>/managers/<int:link_id>', methods=['DELETE'])
def unbind_partner_manager(org_id, link_id):
    org = Customer.query.get_or_404(org_id)
    link = CustomerManager.query.filter_by(id=link_id, customer_id=org.id).first_or_404()
    link.end_date = now_cn().date()
    link.is_primary = False
    if org.owner_id == link.employee_id:
        replacement = CustomerManager.query.filter_by(
            customer_id=org.id, is_primary=True, end_date=None).first()
        org.owner_id = replacement.employee_id if replacement else None
    db.session.commit()
    return jsonify({'message': '已解除绑定'})


# ============================================================
# 业务结算单
# ============================================================

@bp.route('/api/business-cases', methods=['GET'])
def list_business_cases():
    query = BusinessCase.query
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.outerjoin(Customer, Customer.id == BusinessCase.partner_org_id) \
            .filter(db.or_(
                BusinessCase.case_no.like(like),
                Customer.company.like(like),
                Customer.name.like(like),
            ))
    partner_org_id = request.args.get('partner_org_id', type=int) \
        or request.args.get('customer_id', type=int)
    if partner_org_id:
        query = query.filter(BusinessCase.partner_org_id == partner_org_id)
    status = request.args.get('status')
    if status in {s['key'] for s in BUSINESS_CASE_STATUS}:
        query = query.filter(BusinessCase.status == status)
    four_flow = request.args.get('four_flow')
    if four_flow == 'incomplete':
        query = query.filter(BusinessCase.status.in_(['draft', 'partial']))
    elif four_flow == 'complete':
        query = query.filter(BusinessCase.status.in_(['reconciling', 'settled', 'archived']))

    query = query.order_by(BusinessCase.created_at.desc())
    items, page = _paginate(query)
    return jsonify({'cases': [c.to_dict() for c in items], **page})


@bp.route('/api/business-cases/<int:case_id>', methods=['GET'])
def get_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    _refresh_case(case, commit=True)
    return jsonify(case.to_dict(include_details=True))


def _case_payload(data, case=None):
    customer_id = data.get('customer_id') or data.get('partner_org_id') \
        or (case.partner_org_id if case else None)
    org = db.session.get(Customer, customer_id) if customer_id else None
    if not org:
        return None, '请选择合作客户'

    contract_id = data.get('contract_id') or (case.contract_id if case else None)
    order_id = data.get('order_id') or (case.order_id if case else None)
    contract = db.session.get(Contract, contract_id) if contract_id else None
    order = db.session.get(Order, order_id) if order_id else None
    if contract_id and not contract:
        return None, '合同不存在'
    if order_id and not order:
        return None, '订单不存在'
    if order and not contract_id and order.contract_id:
        contract = db.session.get(Contract, order.contract_id)
        contract_id = order.contract_id

    manager_id = data.get('manager_id') or (case.manager_id if case else None) or org.owner_id
    if manager_id and not db.session.get(Employee, manager_id):
        return None, '客户经理不存在'

    our_entity_id = data.get('our_entity_id') or (case.our_entity_id if case else None)
    if our_entity_id and not db.session.get(Account, our_entity_id):
        return None, '我方收付主体不存在'

    total_amount = data.get('total_amount')
    if total_amount in (None, ''):
        total_amount = (case.total_amount if case else None)
    if total_amount in (None, '', 0):
        total_amount = (contract.total_amount if contract else None) \
            or (order.total_amount if order else 0)
    total_amount = _parse_amount(total_amount or 0)
    if total_amount is None or total_amount < 0:
        return None, '结算金额格式不正确'

    target = case or BusinessCase()
    target.partner_org_id = org.id
    target.contract_id = contract_id
    target.order_id = order_id
    target.manager_id = manager_id
    target.our_entity_id = our_entity_id
    target.total_amount = total_amount
    target.remark = (data.get('remark') or '').strip()
    target.updated_at = now_cn()
    return target, None


@bp.route('/api/business-cases', methods=['POST'])
def create_business_case():
    data = request.get_json(silent=True) or {}
    case, error = _case_payload(data)
    if error:
        return jsonify({'error': error}), 400

    prefix = f'BC{now_cn().strftime("%Y%m%d")}'
    case.case_no = _next_doc_no(BusinessCase, 'case_no', prefix)
    case.status = 'draft'
    db.session.add(case)
    db.session.flush()
    _refresh_case(case)
    db.session.commit()
    return jsonify(case.to_dict()), 201


@bp.route('/api/business-cases/<int:case_id>', methods=['PUT'])
def update_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    if case.status in ('archived', 'void'):
        return jsonify({'error': '已归档/作废的结算单不能修改'}), 400
    data = request.get_json(silent=True) or {}
    case, error = _case_payload(data, case)
    if error:
        return jsonify({'error': error}), 400
    _refresh_case(case)
    db.session.commit()
    return jsonify(case.to_dict())


@bp.route('/api/business-cases/<int:case_id>', methods=['DELETE'])
def delete_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    if case.flows.count() or case.invoices.count() or case.goods_flows.count() or case.advances.count():
        return jsonify({'error': '结算单已关联四流单据，不能删除（可作废）'}), 400
    db.session.delete(case)
    db.session.commit()
    return jsonify({'message': '结算单已删除'})


@bp.route('/api/business-cases/<int:case_id>/close', methods=['POST'])
def close_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    if case.status in ('settled', 'archived'):
        return jsonify({'error': '结算单已关闭'}), 400
    if case.status == 'void':
        return jsonify({'error': '结算单已作废'}), 400

    metrics = _refresh_case(case)
    errors = _case_close_errors(case, metrics)
    if errors:
        db.session.commit()
        return jsonify({'error': '；'.join(errors), 'errors': errors, 'four_flow': metrics}), 400

    case.status = 'settled'
    case.closed_at = now_cn()
    db.session.commit()
    return jsonify(case.to_dict(include_details=True))


@bp.route('/api/business-cases/<int:case_id>/archive', methods=['POST'])
def archive_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    if case.status != 'settled':
        return jsonify({'error': '只有已结算的结算单才能归档'}), 400
    unmatched = case.flows.filter(
        FundFlow.status != 'void', FundFlow.reconciliation_status == 'unmatched'
    ).count()
    if unmatched:
        return jsonify({'error': f'还有 {unmatched} 笔资金流水未勾对，不能归档'}), 400
    case.status = 'archived'
    db.session.commit()
    return jsonify(case.to_dict())


@bp.route('/api/business-cases/<int:case_id>/void', methods=['POST'])
def void_business_case(case_id):
    case = BusinessCase.query.get_or_404(case_id)
    if case.status == 'archived':
        return jsonify({'error': '已归档结算单不能作废'}), 400
    if case.flows.filter(FundFlow.status.in_(['confirmed', 'reconciled'])).count():
        return jsonify({'error': '已有已确认资金流水，不能作废（请先红冲流水）'}), 400
    case.status = 'void'
    db.session.commit()
    return jsonify(case.to_dict())


# ============================================================
# 发票
# ============================================================

@bp.route('/api/invoices', methods=['GET'])
def list_invoices():
    query = Invoice.query
    case_id = request.args.get('case_id', type=int)
    if case_id:
        query = query.filter(Invoice.case_id == case_id)
    status = request.args.get('status')
    if status in {s['key'] for s in INVOICE_STATUS}:
        query = query.filter(Invoice.status == status)
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(
            Invoice.invoice_no.like(like),
            Invoice.seller_name.like(like),
            Invoice.buyer_name.like(like),
        ))
    query = query.order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
    items, page = _paginate(query)
    return jsonify({
        'invoices': [i.to_dict() for i in items],
        'sum_total': round(sum(float(i.total_amount or 0) for i in items), 2),
        **page,
    })


def _invoice_payload(data, invoice=None):
    invoice_no = (data.get('invoice_no') or '').strip()
    if not invoice_no:
        return None, '发票号码不能为空'
    exists = Invoice.query.filter(Invoice.invoice_no == invoice_no)
    if invoice:
        exists = exists.filter(Invoice.id != invoice.id)
    if exists.first():
        return None, '发票号码已存在'

    case = None
    case_id = data.get('case_id') or (invoice.case_id if invoice else None)
    if case_id:
        case = db.session.get(BusinessCase, case_id)
        if not case:
            return None, '业务结算单不存在'

    status = data.get('status') or (invoice.status if invoice else 'issued')
    if status not in {s['key'] for s in INVOICE_STATUS}:
        status = 'issued'
    invoice_type = data.get('invoice_type') or (invoice.invoice_type if invoice else 'special')
    if invoice_type not in {t['key'] for t in INVOICE_TYPES}:
        invoice_type = 'special'

    amount_excl = _parse_amount(data.get('amount_excl_tax') or 0)
    tax_rate = data.get('tax_rate')
    try:
        tax_rate = float(tax_rate) if tax_rate not in (None, '') else 0.0
    except (TypeError, ValueError):
        return None, '税率格式不正确'
    tax_amount = data.get('tax_amount')
    tax_amount = _parse_amount(tax_amount) if tax_amount not in (None, '') else None
    total_amount = data.get('total_amount')
    total_amount = _parse_amount(total_amount) if total_amount not in (None, '') else None

    if amount_excl is None or amount_excl < 0:
        return None, '不含税金额格式不正确'
    if tax_amount is None:
        tax_amount = round(amount_excl * tax_rate / 100, 2)
    if total_amount is None:
        total_amount = round(amount_excl + tax_amount, 2)
    if total_amount <= 0:
        return None, '价税合计必须大于 0'

    # 发票累计金额不得超过合同额（红冲/作废除外）
    if case and status not in ('red', 'void'):
        contract_amount = float(case.contract.total_amount or 0) if case.contract else 0.0
        limit = contract_amount or float(case.total_amount or 0)
        others = Invoice.query.filter(
            Invoice.case_id == case.id,
            Invoice.status.notin_(['red', 'void']),
        )
        if invoice:
            others = others.filter(Invoice.id != invoice.id)
        existing_total = sum(float(i.total_amount or 0) for i in others.all())
        if limit > 0 and existing_total + total_amount > limit + 0.01:
            return None, (f'开票累计 ¥{existing_total + total_amount:.2f} '
                          f'超过合同金额 ¥{limit:.2f}')

    target = invoice or Invoice()
    target.invoice_no = invoice_no
    target.invoice_code = (data.get('invoice_code') or '').strip()
    target.invoice_type = invoice_type
    target.invoice_date = _parse_date(data.get('invoice_date'), now_cn().date())
    target.seller_name = (data.get('seller_name') or '').strip()
    target.seller_credit_code = (data.get('seller_credit_code') or '').strip().upper()
    target.buyer_name = (data.get('buyer_name') or '').strip()
    target.buyer_credit_code = (data.get('buyer_credit_code') or '').strip().upper()
    target.amount_excl_tax = amount_excl
    target.tax_rate = tax_rate
    target.tax_amount = tax_amount
    target.total_amount = total_amount
    target.case_id = case.id if case else None
    target.contract_id = case.contract_id if case else (data.get('contract_id') or None)
    target.order_id = case.order_id if case else (data.get('order_id') or None)
    target.status = status
    target.red_offset_no = (data.get('red_offset_no') or '').strip()
    target.attachment = (data.get('attachment') or '').strip()
    target.remark = (data.get('remark') or '').strip()
    if status == 'verified':
        target.verified_at = target.verified_at or now_cn()
    target.updated_at = now_cn()
    return target, None


@bp.route('/api/invoices', methods=['POST'])
def create_invoice():
    data = request.get_json(silent=True) or {}
    invoice, error = _invoice_payload(data)
    if error:
        return jsonify({'error': error}), 400
    db.session.add(invoice)
    db.session.flush()
    if invoice.case_id:
        _refresh_case(db.session.get(BusinessCase, invoice.case_id))
    db.session.commit()
    return jsonify(invoice.to_dict()), 201


@bp.route('/api/invoices/<int:invoice_id>', methods=['PUT'])
def update_invoice(invoice_id):
    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.case and invoice.case.status in ('settled', 'archived', 'void'):
        return jsonify({'error': '结算单已关闭，发票不能修改'}), 400
    old_case_id = invoice.case_id
    data = request.get_json(silent=True) or {}
    invoice, error = _invoice_payload(data, invoice)
    if error:
        return jsonify({'error': error}), 400
    if old_case_id and old_case_id != invoice.case_id:
        case = db.session.get(BusinessCase, old_case_id)
        if case:
            _refresh_case(case)
    if invoice.case_id:
        _refresh_case(db.session.get(BusinessCase, invoice.case_id))
    db.session.commit()
    return jsonify(invoice.to_dict())


@bp.route('/api/invoices/<int:invoice_id>', methods=['DELETE'])
def delete_invoice(invoice_id):
    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.case and invoice.case.status in ('settled', 'archived', 'void'):
        return jsonify({'error': '结算单已关闭，发票不能删除'}), 400
    case_id = invoice.case_id
    db.session.delete(invoice)
    db.session.flush()
    if case_id:
        _refresh_case(db.session.get(BusinessCase, case_id))
    db.session.commit()
    return jsonify({'message': '发票已删除'})


# ============================================================
# 个人垫付
# ============================================================

@bp.route('/api/advances', methods=['GET'])
def list_advances():
    query = Advance.query
    partner_org_id = request.args.get('partner_org_id', type=int) \
        or request.args.get('customer_id', type=int)
    if partner_org_id:
        query = query.filter(Advance.partner_org_id == partner_org_id)
    manager_id = request.args.get('manager_id', type=int)
    if manager_id:
        query = query.filter(Advance.manager_id == manager_id)
    status = request.args.get('status')
    if status in {s['key'] for s in ADVANCE_STATUS}:
        query = query.filter(Advance.status == status)
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(
            Advance.advance_no.like(like),
            Advance.payee_name.like(like),
            Advance.proof.like(like),
        ))
    query = query.order_by(Advance.advance_date.desc(), Advance.id.desc())
    items, page = _paginate(query)
    return jsonify({
        'advances': [a.to_dict() for a in items],
        'sum_amount': round(sum(float(a.amount or 0) for a in items), 2),
        'sum_remaining': round(sum(a.remaining_amount for a in items), 2),
        **page,
    })


@bp.route('/api/advances', methods=['POST'])
def create_advance():
    data = request.get_json(silent=True) or {}
    case = db.session.get(BusinessCase, data.get('case_id')) if data.get('case_id') else None
    partner_org_id = data.get('partner_org_id') or data.get('customer_id') \
        or (case.partner_org_id if case else None)
    org = db.session.get(Customer, partner_org_id) if partner_org_id else None
    if not org:
        return jsonify({'error': '请选择合作客户'}), 400

    manager_id = data.get('manager_id') or (case.manager_id if case else None) or org.owner_id
    manager = db.session.get(Employee, manager_id) if manager_id else None
    if not manager:
        return jsonify({'error': '请选择垫付的客户经理'}), 400

    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '垫付金额必须大于 0'}), 400

    advance_date = _parse_date(data.get('advance_date'), now_cn().date())
    advance = Advance(
        advance_no=_next_doc_no(Advance, 'advance_no', f'AD{advance_date.strftime("%Y%m%d")}'),
        partner_org_id=org.id,
        manager_id=manager.id,
        case_id=case.id if case else None,
        contract_id=(case.contract_id if case else data.get('contract_id') or None),
        order_id=(case.order_id if case else data.get('order_id') or None),
        advance_date=advance_date,
        amount=amount,
        payee_name=(data.get('payee_name') or _customer_name(org)).strip(),
        pay_method=data.get('pay_method') or 'bank',
        status='advanced',
        expected_return_date=_parse_date(data.get('expected_return_date')),
        proof=(data.get('proof') or '').strip(),
        remark=(data.get('remark') or '').strip(),
    )
    db.session.add(advance)
    db.session.flush()

    # 垫付资金单独留一条账外流水，避免与对公货款混同
    flow = FundFlow(
        flow_no=_flow_no(advance_date),
        flow_date=advance_date,
        direction='external',
        amount=amount,
        category='other',
        method=advance.pay_method,
        fund_type='advance',
        advance_id=advance.id,
        case_id=advance.case_id,
        customer_id=org.id,
        manager_id=manager.id,
        payer_type='employee',
        payer_name=manager.name,
        payee_type='partner',
        payee_name=advance.payee_name,
        status='confirmed',
        reconciliation_status='unmatched',
        created_by=_operator(),
        note=f'个人垫付 {advance.advance_no}（{manager.name}）',
        reference_no=advance.advance_no,
    )
    db.session.add(flow)
    db.session.commit()
    return jsonify(advance.to_dict()), 201


@bp.route('/api/advances/<int:advance_id>', methods=['PUT'])
def update_advance(advance_id):
    advance = Advance.query.get_or_404(advance_id)
    if advance.status not in ('advanced', 'verified'):
        return jsonify({'error': '已结算/返还中的垫付单不能修改'}), 400
    data = request.get_json(silent=True) or {}

    if data.get('amount') not in (None, ''):
        amount = _parse_amount(data.get('amount'))
        if amount is None or amount <= 0:
            return jsonify({'error': '垫付金额必须大于 0'}), 400
        if amount < float(advance.returned_amount or 0):
            return jsonify({'error': '垫付金额不能小于已返还金额'}), 400
        advance.amount = amount
    if data.get('payee_name'):
        advance.payee_name = data['payee_name'].strip()
    if data.get('advance_date'):
        advance.advance_date = _parse_date(data.get('advance_date'), advance.advance_date)
    if data.get('expected_return_date'):
        advance.expected_return_date = _parse_date(data.get('expected_return_date'))
    if data.get('pay_method'):
        advance.pay_method = data['pay_method']
    if 'proof' in data:
        advance.proof = (data.get('proof') or '').strip()
    if 'remark' in data:
        advance.remark = (data.get('remark') or '').strip()
    advance.updated_at = now_cn()
    db.session.commit()
    return jsonify(advance.to_dict())


@bp.route('/api/advances/<int:advance_id>', methods=['DELETE'])
def delete_advance(advance_id):
    advance = Advance.query.get_or_404(advance_id)
    if advance.status != 'advanced' or advance.settlement_flow_id or (advance.returned_amount or 0) > 0:
        return jsonify({'error': '垫付单已进入结算/返还流程，不能删除（可作废）'}), 400
    FundFlow.query.filter_by(advance_id=advance.id, fund_type='advance').delete()
    db.session.delete(advance)
    db.session.commit()
    return jsonify({'message': '垫付单已删除'})


@bp.route('/api/advances/<int:advance_id>/verify', methods=['POST'])
def verify_advance(advance_id):
    advance = Advance.query.get_or_404(advance_id)
    if advance.status != 'advanced':
        return jsonify({'error': '只有已垫付的垫付单才能验收'}), 400
    data = request.get_json(silent=True) or {}
    proof = (data.get('proof') or '').strip()
    if not proof:
        return jsonify({'error': '请填写到货验收凭证'}), 400
    advance.status = 'verified'
    advance.proof = (advance.proof + '\n' if advance.proof else '') + '验收：' + proof
    db.session.commit()
    return jsonify(advance.to_dict())


@bp.route('/api/advances/<int:advance_id>/settle', methods=['POST'])
def settle_advance(advance_id):
    advance = Advance.query.get_or_404(advance_id)
    if advance.status not in ('advanced', 'verified'):
        return jsonify({'error': '当前垫付单状态不能对公结算'}), 400
    data = request.get_json(silent=True) or {}
    flow = db.session.get(FundFlow, data.get('settlement_flow_id')) \
        if data.get('settlement_flow_id') else None
    if not flow or flow.fund_type != 'corporate_payment' or flow.status == 'void':
        return jsonify({'error': '请选择一笔有效的对公货款流水'}), 400
    if flow.case_id and advance.case_id and flow.case_id != advance.case_id:
        return jsonify({'error': '对公流水与垫付单不属于同一结算单'}), 400
    proof = (data.get('proof') or '').strip()
    if not proof:
        return jsonify({'error': '请填写对公结算凭证编号/说明'}), 400

    # 有业务结算单时，必须完成货物验收签收
    case = advance.case or (db.session.get(BusinessCase, flow.case_id) if flow.case_id else None)
    if case:
        metrics = _refresh_case(case)
        if not metrics['goods']:
            db.session.commit()
            return jsonify({'error': '货物尚未验收签收，不能对公结算'}), 400
        advance.case_id = case.id
        advance.contract_id = advance.contract_id or case.contract_id
        advance.order_id = advance.order_id or case.order_id

    advance.settlement_flow_id = flow.id
    advance.status = 'settled'
    advance.proof = (advance.proof + '\n' if advance.proof else '') + '对公结算：' + proof
    advance.updated_at = now_cn()
    db.session.commit()
    return jsonify(advance.to_dict())


@bp.route('/api/advances/<int:advance_id>/return', methods=['POST'])
def return_advance(advance_id):
    advance = Advance.query.get_or_404(advance_id)
    if advance.status not in ('settled', 'returning'):
        return jsonify({'error': '垫付单尚未完成对公结算，不能返还'}), 400
    data = request.get_json(silent=True) or {}
    amount = _parse_amount(data.get('amount'))
    if amount is None or amount <= 0:
        return jsonify({'error': '返还金额必须大于 0'}), 400
    if amount > advance.remaining_amount + 0.01:
        return jsonify({'error': f'返还金额不能超过剩余垫付款 ¥{advance.remaining_amount:.2f}'}), 400
    proof = (data.get('proof') or '').strip()
    if not proof:
        return jsonify({'error': '请填写返还凭证编号/说明'}), 400

    flow_date = _parse_date(data.get('flow_date'), now_cn().date())
    flow = FundFlow(
        flow_no=_flow_no(flow_date),
        flow_date=flow_date,
        direction='external',
        amount=amount,
        category='other',
        method=data.get('method') or 'bank',
        fund_type='advance_return',
        advance_id=advance.id,
        case_id=advance.case_id,
        customer_id=advance.partner_org_id,
        manager_id=advance.manager_id,
        payer_type='partner',
        payer_name=_customer_name(advance.partner_org),
        payee_type='employee',
        payee_name=advance.manager.name if advance.manager else '',
        status='confirmed',
        reconciliation_status='unmatched',
        created_by=_operator(),
        attachment=proof,
        note=f'垫付返还 {advance.advance_no}',
        reference_no=advance.advance_no,
    )
    db.session.add(flow)
    db.session.flush()

    ids = _json_load(advance.return_flow_ids, [])
    ids.append(flow.id)
    advance.return_flow_ids = _json_dump(ids)
    advance.returned_amount = round(float(advance.returned_amount or 0) + amount, 2)
    advance.status = 'closed' if advance.remaining_amount <= 0.01 else 'returning'
    advance.proof = (advance.proof + '\n' if advance.proof else '') + '返还：' + proof
    advance.updated_at = now_cn()
    db.session.commit()
    return jsonify(advance.to_dict())


# ============================================================
# 货物流
# ============================================================

@bp.route('/api/goods-flows', methods=['GET'])
def list_goods_flows():
    query = GoodsFlow.query
    case_id = request.args.get('case_id', type=int)
    if case_id:
        query = query.filter(GoodsFlow.case_id == case_id)
    flow_type = request.args.get('flow_type')
    if flow_type in {t['key'] for t in GOODS_FLOW_TYPES}:
        query = query.filter(GoodsFlow.flow_type == flow_type)
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        like = f'%{keyword}%'
        query = query.filter(db.or_(
            GoodsFlow.goods_no.like(like),
            GoodsFlow.doc_no.like(like),
            GoodsFlow.tracking_no.like(like),
        ))
    query = query.order_by(GoodsFlow.id.desc())
    items, page = _paginate(query)
    return jsonify({'goods_flows': [g.to_dict() for g in items], **page})


def _goods_payload(data, goods=None):
    case_id = data.get('case_id') or (goods.case_id if goods else None)
    case = db.session.get(BusinessCase, case_id) if case_id else None
    if not case:
        return None, '请选择业务结算单'
    if case.status in ('settled', 'archived', 'void'):
        return None, '结算单已关闭，不能修改货物流'

    flow_type = data.get('flow_type') or (goods.flow_type if goods else 'outbound')
    if flow_type not in {t['key'] for t in GOODS_FLOW_TYPES}:
        return None, '无效的货物流类型'

    quantity = data.get('quantity')
    if quantity in (None, ''):
        quantity = goods.quantity if goods else 0
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        return None, '数量格式不正确'
    if flow_type in ('outbound', 'inbound', 'receipt') and quantity <= 0:
        return None, '数量必须大于 0'

    status = data.get('status') or (goods.status if goods else '')
    if status not in {s['key'] for s in GOODS_FLOW_STATUS}:
        status = {'outbound': 'shipped', 'receipt': 'received',
                  'logistics': 'in_transit', 'inbound': 'received'}.get(flow_type, 'pending')

    if flow_type == 'receipt':
        others = GoodsFlow.query.filter(
            GoodsFlow.case_id == case.id, GoodsFlow.flow_type == 'receipt',
            GoodsFlow.status == 'received',
        )
        if goods:
            others = others.filter(GoodsFlow.id != goods.id)
        received = sum(int(g.quantity or 0) for g in others.all())
        out_qty = sum(int(g.quantity or 0) for g in GoodsFlow.query.filter(
            GoodsFlow.case_id == case.id,
            GoodsFlow.flow_type.in_(['outbound', 'inbound']),
            GoodsFlow.status != 'exception',
        ).all())
        if received + quantity > out_qty:
            return None, f'签收数量超出出库数量（已签收 {received}，出库 {out_qty}）'
        status = data.get('status') or 'received'

    target = goods or GoodsFlow()
    target.case_id = case.id
    target.contract_id = case.contract_id
    target.order_id = case.order_id
    target.flow_type = flow_type
    target.doc_no = (data.get('doc_no') or '').strip()
    target.logistics_company = (data.get('logistics_company') or '').strip()
    target.tracking_no = (data.get('tracking_no') or '').strip()
    detail = data.get('goods_detail')
    if isinstance(detail, (list, dict)):
        target.goods_detail = _json_dump(detail)
    elif detail is not None:
        target.goods_detail = str(detail)
    target.quantity = quantity
    target.shipped_at = _parse_dt(data.get('shipped_at'),
                                  goods.shipped_at if goods else None)
    target.received_at = _parse_dt(data.get('received_at'),
                                   goods.received_at if goods else None)
    if flow_type == 'outbound' and not target.shipped_at:
        target.shipped_at = now_cn()
    if flow_type == 'receipt' and not target.received_at:
        target.received_at = now_cn()
    target.signed_by = (data.get('signed_by') or '').strip()
    target.status = status
    target.proof = (data.get('proof') or '').strip()
    target.remark = (data.get('remark') or '').strip()
    target.updated_at = now_cn()
    return target, None


@bp.route('/api/goods-flows', methods=['POST'])
def create_goods_flow():
    data = request.get_json(silent=True) or {}
    goods, error = _goods_payload(data)
    if error:
        return jsonify({'error': error}), 400
    goods.goods_no = _next_doc_no(GoodsFlow, 'goods_no', f'GD{now_cn().strftime("%Y%m%d")}')
    db.session.add(goods)
    db.session.flush()
    _refresh_case(db.session.get(BusinessCase, goods.case_id))
    db.session.commit()
    return jsonify(goods.to_dict()), 201


@bp.route('/api/goods-flows/<int:goods_id>', methods=['PUT'])
def update_goods_flow(goods_id):
    goods = GoodsFlow.query.get_or_404(goods_id)
    data = request.get_json(silent=True) or {}
    goods, error = _goods_payload(data, goods)
    if error:
        return jsonify({'error': error}), 400
    _refresh_case(db.session.get(BusinessCase, goods.case_id))
    db.session.commit()
    return jsonify(goods.to_dict())


@bp.route('/api/goods-flows/<int:goods_id>', methods=['DELETE'])
def delete_goods_flow(goods_id):
    goods = GoodsFlow.query.get_or_404(goods_id)
    if goods.case and goods.case.status in ('settled', 'archived', 'void'):
        return jsonify({'error': '结算单已关闭，货物流不能删除'}), 400
    case_id = goods.case_id
    db.session.delete(goods)
    db.session.flush()
    _refresh_case(db.session.get(BusinessCase, case_id))
    db.session.commit()
    return jsonify({'message': '货物流已删除'})


# ============================================================
# 资金流水：勾对 / 红冲（创建在 finance.py 中扩展）
# ============================================================

@bp.route('/api/fund-flows/<int:flow_id>/reconcile', methods=['POST'])
def reconcile_fund_flow(flow_id):
    flow = FundFlow.query.get_or_404(flow_id)
    if flow.status == 'void':
        return jsonify({'error': '已红冲流水不能勾对'}), 400
    data = request.get_json(silent=True) or {}
    status = data.get('status') or 'matched'
    if status not in {s['key'] for s in RECONCILIATION_STATUS}:
        return jsonify({'error': '无效的勾对状态'}), 400
    flow.reconciliation_status = status
    flow.reviewed_by = _operator()
    flow.updated_at = now_cn()
    db.session.commit()
    return jsonify(flow.to_dict())


@bp.route('/api/fund-flows/<int:flow_id>/void', methods=['POST'])
def void_fund_flow(flow_id):
    flow = FundFlow.query.get_or_404(flow_id)
    if flow.status == 'void':
        return jsonify({'error': '流水已红冲'}), 400
    if flow.advance and flow.advance.settlement_flow_id == flow.id:
        return jsonify({'error': '该流水是垫付单的对公结算凭证，不能直接红冲'}), 400
    flow.status = 'void'
    flow.reconciliation_status = 'diff'
    flow.reviewed_by = _operator()
    flow.updated_at = now_cn()
    if flow.case_id:
        _refresh_case(db.session.get(BusinessCase, flow.case_id))
    db.session.commit()
    return jsonify(flow.to_dict())


# ============================================================
# 汇总
# ============================================================

@bp.route('/api/funds/summary', methods=['GET'])
def funds_summary():
    now = now_cn()
    month_start = datetime(now.year, now.month, 1)
    month_end = datetime(now.year + 1, 1, 1) if now.month == 12 \
        else datetime(now.year, now.month + 1, 1)

    own_accounts = Account.query.filter(Account.kind == 'own').all()
    own_total = round(sum(_account_balance(a) for a in own_accounts), 2)

    month_flows = FundFlow.query.filter(
        FundFlow.flow_date >= month_start.date(),
        FundFlow.flow_date < month_end.date(),
        FundFlow.fund_type == 'corporate_payment',
        FundFlow.status != 'void',
    ).all()
    month_in = round(sum(float(f.amount or 0) for f in month_flows if f.direction == 'in'), 2)
    month_out = round(sum(float(f.amount or 0) for f in month_flows if f.direction == 'out'), 2)

    pending_cases = BusinessCase.query.filter(
        BusinessCase.status.in_(['draft', 'partial', 'reconciling'])).count()
    total_cases = BusinessCase.query.filter(BusinessCase.status != 'void').count()
    unmatched = FundFlow.query.filter(
        FundFlow.status != 'void', FundFlow.reconciliation_status == 'unmatched').count()
    open_advances = Advance.query.filter(Advance.status.notin_(['closed', 'void'])).all()
    advance_remaining = round(sum(a.remaining_amount for a in open_advances), 2)
    invoice_total = 0.0
    for inv in Invoice.query.filter(Invoice.status.notin_(['void', 'red'])).all():
        invoice_total += float(inv.total_amount or 0)

    return jsonify({
        'own_total': own_total,
        'month_in': month_in,
        'month_out': month_out,
        'pending_cases': pending_cases,
        'total_cases': total_cases,
        'unmatched_flows': unmatched,
        'open_advances': len(open_advances),
        'advance_remaining': advance_remaining,
        'invoice_total': round(invoice_total, 2),
        'partner_orgs': Customer.query.filter(
            db.or_(Customer.is_own_company.is_(False), Customer.is_own_company.is_(None))).count(),
        'accounts': Account.query.count(),
        'four_flow_complete': BusinessCase.query.filter(
            BusinessCase.status.in_(['reconciling', 'settled', 'archived'])).count(),
    })


# ============================================================
# 资金看板：月度 / 季度 / 年度 / 自定义 + 合作组织穿透
# ============================================================
#
# 口径说明：
# - 唯一事实源为 FundFlow（资金流水表），排除 status='void' 的红冲记录；
# - net = 收款(in) - 付款(out)，内部调拨/垫付返还单列，不混入净流入；
# - flow_date 为空时回退到 created_at 的日期；
# - 组织筛选同时看 FundFlow.customer_id、关联结算单的合作组织和关联订单客户，
#   避免早期单据只挂在订单/结算单上时漏查。

_FD_PERIODS = ('month', 'quarter', 'year', 'custom', 'all')


def _fd_int_arg(name, default, low, high):
    raw = request.args.get(name)
    if raw in (None, ''):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def _fd_parse_date(raw, default=None):
    if not raw:
        return default
    try:
        return datetime.strptime(str(raw)[:10], '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return default


def _fd_shift_month(year, month, delta):
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def _fd_month_bounds(year, month):
    start = date(year, month, 1)
    next_year, next_month = _fd_shift_month(year, month, 1)
    end = date(next_year, next_month, 1) - timedelta(days=1)
    return start, end


def _fd_period_config():
    period = (request.args.get('period') or 'month').strip().lower()
    if period not in _FD_PERIODS:
        period = 'month'
    now = now_cn().date()
    year = _fd_int_arg('year', now.year, 2000, 2100)

    if period == 'month':
        month = _fd_int_arg('month', now.month, 1, 12)
        start, end = _fd_month_bounds(year, month)
        prev_year, prev_month = _fd_shift_month(year, month, -1)
        prev_start, prev_end = _fd_month_bounds(prev_year, prev_month)
        granularity, label = 'day', f'{year}年{month}月'
    elif period == 'quarter':
        quarter = _fd_int_arg('quarter', (now.month - 1) // 3 + 1, 1, 4)
        start_month = (quarter - 1) * 3 + 1
        start, end = _fd_month_bounds(year, start_month)[0], _fd_month_bounds(year, start_month + 2)[1]
        if quarter == 1:
            prev_year, prev_quarter = year - 1, 4
        else:
            prev_year, prev_quarter = year, quarter - 1
        prev_month = (prev_quarter - 1) * 3 + 1
        prev_start = _fd_month_bounds(prev_year, prev_month)[0]
        prev_end = _fd_month_bounds(prev_year, prev_month + 2)[1]
        granularity, label = 'month', f'{year}年第{quarter}季度'
    elif period == 'year':
        start, end = date(year, 1, 1), date(year, 12, 31)
        prev_start, prev_end = date(year - 1, 1, 1), date(year - 1, 12, 31)
        granularity, label = 'month', f'{year}年'
    elif period == 'custom':
        start = _fd_parse_date(request.args.get('start_date'), date(year, 1, 1))
        end = _fd_parse_date(request.args.get('end_date'), now)
        if start > end:
            start, end = end, start
        span = (end - start).days + 1
        granularity = 'day' if span <= 62 else ('month' if span <= 1100 else 'year')
        prev_start, prev_end = start - timedelta(days=span), start - timedelta(days=1)
        label = f'{start.isoformat()} 至 {end.isoformat()}'
    else:
        start = end = prev_start = prev_end = None
        granularity, label = 'year', '全部时间'

    return {
        'period': period,
        'label': label,
        'year': year,
        'start': start,
        'end': end,
        'prev_start': prev_start,
        'prev_end': prev_end,
        'granularity': granularity,
    }


def _fd_flow_date(flow):
    if getattr(flow, 'flow_date', None):
        return flow.flow_date
    created = getattr(flow, 'created_at', None)
    return created.date() if created else None


def _fd_bucket_key(value, granularity):
    if granularity == 'day':
        return value.isoformat(), f'{value.month}/{value.day}'
    if granularity == 'month':
        return f'{value.year}-{value.month:02d}', f'{value.year}-{value.month:02d}'
    return str(value.year), f'{value.year}年'


def _fd_bucket_start(value, granularity):
    if granularity == 'day':
        return date(value.year, value.month, value.day)
    if granularity == 'month':
        return date(value.year, value.month, 1)
    return date(value.year, 1, 1)


def _fd_next_bucket(value, granularity):
    if granularity == 'day':
        return value + timedelta(days=1)
    if granularity == 'month':
        year, month = _fd_shift_month(value.year, value.month, 1)
        return date(year, month, 1)
    return date(value.year + 1, 1, 1)


def _fd_bucket_list(config, flows):
    granularity = config['granularity']
    if config['start'] and config['end']:
        cursor = _fd_bucket_start(config['start'], granularity)
        last = _fd_bucket_start(config['end'], granularity)
    else:
        dates = [d for d in (_fd_flow_date(f) for f in flows) if d]
        today = now_cn().date()
        cursor = _fd_bucket_start(min(dates) if dates else today, granularity)
        last = _fd_bucket_start(max(dates) if dates else today, granularity)

    buckets = []
    while cursor <= last and len(buckets) < 400:
        key, label = _fd_bucket_key(cursor, granularity)
        buckets.append((key, label))
        cursor = _fd_next_bucket(cursor, granularity)
    return buckets


def _fd_label_map(items):
    return {item['key']: item['label'] for item in (items or [])}


def _fd_money(value):
    return round(float(value or 0), 2)


def _fd_aggregate(flows):
    total_in = total_out = transfer = 0.0
    in_count = out_count = matched = unmatched = 0
    for flow in flows:
        amount = _fd_money(flow.amount)
        direction = (flow.direction or '').lower()
        if direction == 'in':
            total_in += amount
            in_count += 1
        elif direction == 'out':
            total_out += amount
            out_count += 1
        else:
            transfer += amount
        if (flow.reconciliation_status or '') == 'matched':
            matched += 1
        else:
            unmatched += 1
    return {
        'total_in': round(total_in, 2),
        'total_out': round(total_out, 2),
        'net': round(total_in - total_out, 2),
        'transfer_amount': round(transfer, 2),
        'count': len(flows),
        'in_count': in_count,
        'out_count': out_count,
        'matched_count': matched,
        'unmatched_count': unmatched,
    }


def _fd_change(current, previous):
    if not previous:
        return None if not current else 100.0
    return round((current - previous) / abs(previous) * 100, 1)


def _fd_dimension(flows, key_func, labels=None, top=None):
    labels = labels or {}
    buckets = {}
    for flow in flows:
        key = key_func(flow) or 'unlinked'
        row = buckets.setdefault(key, {
            'key': key, 'name': labels.get(key, str(key)),
            'total_in': 0.0, 'total_out': 0.0, 'net': 0.0, 'count': 0,
        })
        amount = _fd_money(flow.amount)
        row['count'] += 1
        if flow.direction == 'in':
            row['total_in'] += amount
            row['net'] += amount
        elif flow.direction == 'out':
            row['total_out'] += amount
            row['net'] -= amount
    rows = []
    for row in buckets.values():
        row['total_in'] = round(row['total_in'], 2)
        row['total_out'] = round(row['total_out'], 2)
        row['net'] = round(row['net'], 2)
        rows.append(row)
    rows.sort(key=lambda x: (abs(x['net']) + x['total_in'] + x['total_out']), reverse=True)
    return rows[:top] if top else rows


@bp.route('/api/funds/dashboard', methods=['GET'])
def funds_dashboard():
    """资金结算看板：按时间维度与合作组织穿透全部资金流水。"""
    config = _fd_period_config()
    now = now_cn().date()

    all_flows = FundFlow.query.filter(FundFlow.status != 'void') \
        .order_by(FundFlow.flow_date.asc(), FundFlow.id.asc()).all()
    case_map = {c.id: c for c in BusinessCase.query.all()}
    order_map = {o.id: o for o in Order.query.all()}
    account_map = {a.id: a for a in Account.query.all()}
    customer_map = {c.id: c for c in Customer.query.all()}

    def flow_customer_id(flow):
        if flow.customer_id:
            return flow.customer_id
        case = case_map.get(flow.case_id)
        if case and (case.partner_org_id or case.customer_id):
            return case.partner_org_id or case.customer_id
        order = order_map.get(flow.order_id)
        return order.customer_id if order else None

    raw_customer_id = request.args.get('customer_id', '').strip()
    try:
        customer_id = int(raw_customer_id) if raw_customer_id else None
    except ValueError:
        customer_id = None
    fund_type = (request.args.get('fund_type') or '').strip()
    direction = (request.args.get('direction') or '').strip()
    category = (request.args.get('category') or '').strip()
    method = (request.args.get('method') or '').strip()
    status = (request.args.get('status') or '').strip()
    keyword = (request.args.get('search') or '').strip().lower()

    def matches_common(flow):
        if customer_id and flow_customer_id(flow) != customer_id:
            return False
        if fund_type and (flow.fund_type or '') != fund_type:
            return False
        if direction and (flow.direction or '') != direction:
            return False
        if category and (flow.category or '') != category:
            return False
        if method and (flow.method or '') != method:
            return False
        if status and (flow.status or '') != status:
            return False
        if keyword:
            case = case_map.get(flow.case_id)
            haystack = ' '.join(str(x or '') for x in (
                flow.flow_no, flow.reference_no, flow.bank_serial_no,
                flow.note, flow.payer_name, flow.payee_name,
                case.case_no if case else '',
            )).lower()
            if keyword not in haystack:
                return False
        return True

    current_rows, previous_rows = [], []
    for flow in all_flows:
        if not matches_common(flow):
            continue
        flow_date = _fd_flow_date(flow)
        if config['start'] and config['end']:
            if flow_date and config['start'] <= flow_date <= config['end']:
                current_rows.append(flow)
            elif flow_date and config['prev_start'] <= flow_date <= config['prev_end']:
                previous_rows.append(flow)
        else:
            current_rows.append(flow)

    summary = _fd_aggregate(current_rows)
    previous = _fd_aggregate(previous_rows)
    comparison = {
        'total_in_change': _fd_change(summary['total_in'], previous['total_in']),
        'total_out_change': _fd_change(summary['total_out'], previous['total_out']),
        'net_change': _fd_change(summary['net'], previous['net']),
        'count_change': _fd_change(summary['count'], previous['count']),
        'previous': previous,
    }

    # 趋势：按月看每天，按季/年看每月，全部/长区间看每年
    trend_counts = {}
    for flow in current_rows:
        flow_date = _fd_flow_date(flow)
        if not flow_date:
            continue
        key, _ = _fd_bucket_key(flow_date, config['granularity'])
        row = trend_counts.setdefault(key, {'in': 0.0, 'out': 0.0, 'count': 0})
        row['count'] += 1
        if flow.direction == 'in':
            row['in'] += _fd_money(flow.amount)
        elif flow.direction == 'out':
            row['out'] += _fd_money(flow.amount)
    trend = []
    for key, label in _fd_bucket_list(config, current_rows):
        row = trend_counts.get(key, {'in': 0.0, 'out': 0.0, 'count': 0})
        trend.append({
            'key': key, 'label': label, 'count': row['count'],
            'total_in': round(row['in'], 2), 'total_out': round(row['out'], 2),
            'net': round(row['in'] - row['out'], 2),
        })

    customer_names = {cid: (c.company or c.name) for cid, c in customer_map.items()}
    account_names = {aid: a.name for aid, a in account_map.items()}

    def customer_key(flow):
        cid = flow_customer_id(flow)
        return cid or 'unlinked'

    def account_key(flow):
        if flow.direction == 'in':
            return flow.to_account_id
        if flow.direction == 'out':
            return flow.from_account_id
        return flow.to_account_id or flow.from_account_id

    distribution = {
        'fund_types': _fd_dimension(current_rows, lambda f: f.fund_type or 'other',
                                    _fd_label_map(FUND_TYPES)),
        'categories': _fd_dimension(current_rows, lambda f: f.category or 'other',
                                    _fd_label_map(FUND_CATEGORIES)),
        'methods': _fd_dimension(current_rows, lambda f: f.method or 'other',
                                 _fd_label_map(FUND_METHODS)),
        'directions': _fd_dimension(current_rows, lambda f: f.direction or 'other',
                                    _fd_label_map(FUND_DIRECTIONS)),
        'customers': _fd_dimension(current_rows, customer_key,
                                   dict(customer_names, unlinked='未关联组织'), top=12),
        'accounts': _fd_dimension(current_rows, account_key,
                                  dict(account_names, unlinked='未指定账户'), top=12),
    }

    # 本公司账户余额快照：按统计截止时间回算，避免“看历史却显示今天余额”
    own_accounts = [a for a in account_map.values()
                    if a.kind == 'own' and a.status != 'archived']
    balance_rows = FundFlow.query.filter(FundFlow.status != 'void').all()
    own_balances = {a.id: _fd_money(a.opening_balance) for a in own_accounts}
    for flow in balance_rows:
        flow_date = _fd_flow_date(flow)
        if config['end'] and flow_date and flow_date > config['end']:
            continue
        amount = _fd_money(flow.amount)
        if flow.direction == 'in' and flow.to_account_id in own_balances:
            own_balances[flow.to_account_id] += amount
        elif flow.direction == 'out' and flow.from_account_id in own_balances:
            own_balances[flow.from_account_id] -= amount
    own_balance_total = round(sum(own_balances.values()), 2)

    recent_flows = []
    for flow in sorted(current_rows,
                       key=lambda f: (_fd_flow_date(f) or date.min, f.id), reverse=True)[:15]:
        item = flow.to_dict()
        cid = flow_customer_id(flow)
        item['customer_name'] = customer_names.get(cid, '') if cid else ''
        case = case_map.get(flow.case_id)
        item['case_no'] = case.case_no if case else ''
        order = order_map.get(flow.order_id)
        item['order_no'] = order.order_no if order else ''
        recent_flows.append(item)

    customer_options = [
        {'id': cid, 'name': (c.company or c.name)}
        for cid, c in sorted(customer_map.items(), key=lambda kv: kv[0])
        if not c.is_own_company
    ]
    for cid, name in customer_names.items():
        if cid and cid not in {x['id'] for x in customer_options}:
            customer_options.append({'id': cid, 'name': name})

    return jsonify({
        'period': {
            'key': config['period'],
            'label': config['label'],
            'start': config['start'].isoformat() if config['start'] else None,
            'end': config['end'].isoformat() if config['end'] else None,
            'prev_start': config['prev_start'].isoformat() if config['prev_start'] else None,
            'prev_end': config['prev_end'].isoformat() if config['prev_end'] else None,
            'granularity': config['granularity'],
        },
        'filters': {
            'customer_id': customer_id,
            'fund_type': fund_type,
            'direction': direction,
            'category': category,
            'method': method,
            'status': status,
            'search': keyword,
        },
        'summary': dict(summary, own_balance=own_balance_total,
                        own_account_count=len(own_accounts)),
        'comparison': comparison,
        'trend': trend,
        'distribution': distribution,
        'recent_flows': recent_flows,
        'meta': {
            'customer_options': customer_options,
            'fund_types': FUND_TYPES,
            'fund_categories': FUND_CATEGORIES,
            'fund_methods': FUND_METHODS,
            'fund_directions': FUND_DIRECTIONS,
            'scope_note': '口径：全部未红冲资金流水；净流入=收款-付款，内部调拨与垫付返还单列。',
            'generated_at': now.isoformat(),
        },
    })

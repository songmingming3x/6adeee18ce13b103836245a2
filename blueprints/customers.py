"""customers 域接口蓝图（由 app.py 拆分而来）。"""
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy.orm import selectinload
from models import Account, Advance, BusinessCase, Career, Contact, CONTACT_ROLES, Contract, Customer, CustomerPrice, CustomerProfile, FundFlow, GoodsFlow, Interaction, Invoice, MEMBER_GROWTH_WINDOW_DAYS, Member, Order, OrderItem, Payment, PROFILE_GRADES, Product, RADAR_METRICS, RELATIONSHIP_TYPES, Relationship, ReturnItem, Shipment, Tag, TrackingEvent, db, now_cn
from blueprints.common import SALES_STAGES, _name_pinyin_key, _parse_amount, _sync_shipment_case

bp = Blueprint('customers', __name__)


def _customer_with_member(customer):
    """客户字典 + 轻量会员摘要（客户列表里展示会员等级/余额/积分）。"""
    data = customer.to_dict()
    card = customer.member_card
    if card:
        data['member'] = {
            'id': card.id,
            'member_no': card.member_no,
            'level': card.level,
            'level_info': card.get_level_info(),
            'status': card.status,
            'balance': round(card.balance or 0, 2),
            'points': card.points or 0,
        }
    else:
        data['member'] = None
    return data


@bp.route('/api/customers', methods=['GET'])
def get_customers():
    """获取客户列表，支持搜索、筛选、分页"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '').strip()
    tag_id = request.args.get('tag_id', type=int)
    status = request.args.get('status', '').strip()
    sales_stage = request.args.get('sales_stage', '').strip()
    member_level = (request.args.get('member_level') or '').strip()
    member_segment = (request.args.get('member_segment') or '').strip()
    sort_by = request.args.get('sort_by', 'updated_at')
    sort_order = request.args.get('sort_order', 'desc')

    query = Customer.query.options(selectinload(Customer.member_card))

    if search:
        search_pattern = f'%{search}%'
        query = query.filter(
            db.or_(
                Customer.name.like(search_pattern),
                Customer.company.like(search_pattern),
                Customer.email.like(search_pattern),
                Customer.phone.like(search_pattern),
            )
        )

    if tag_id:
        query = query.filter(Customer.tags.any(Tag.id == tag_id))

    if status:
        query = query.filter(Customer.status == status)

    if sales_stage:
        query = query.filter(Customer.sales_stage == sales_stage)

    # 本公司 / 客户公司过滤（客户管理页的类型筛选）
    own_company = (request.args.get('is_own_company') or '').strip().lower()
    if own_company in ('1', 'true', 'yes'):
        query = query.filter(Customer.is_own_company.is_(True))
    elif own_company in ('0', 'false', 'no'):
        query = query.filter(db.or_(Customer.is_own_company.is_(False), Customer.is_own_company.is_(None)))

    # 本公司优先（客户选择器里把本公司置顶，方便直接选）
    own_first = (request.args.get('own_first') or '').strip().lower() in ('1', 'true', 'yes')

    # 选择关联客户时排除当前客户本人
    exclude_id = request.args.get('exclude_id', type=int)
    if exclude_id:
        query = query.filter(Customer.id != exclude_id)

    # 是否已开会员卡：选择客户开卡时只列未开卡客户
    has_member = (request.args.get('has_member') or '').strip().lower()
    if has_member in ('1', 'true', 'yes'):
        query = query.filter(Customer.member_card.has())
    elif has_member in ('0', 'false', 'no'):
        query = query.filter(~Customer.member_card.has())

    # 会员等级筛选
    if member_level:
        query = query.filter(Customer.member_card.has(Member.level == member_level))

    # RFM 分层筛选：分层是按订单实时算的，先取出命中的客户 ID 再过滤
    if member_segment:
        member_ids = [m.customer_id for m in Member.query.all() if m.segment()['key'] == member_segment]
        if not member_ids:
            return jsonify({'customers': [], 'total': 0, 'page': page,
                            'per_page': per_page, 'pages': 0})
        query = query.filter(Customer.id.in_(member_ids))

    # 排序（白名单，避免把关系/查询属性传给 asc/desc 触发 500）
    sortable = {
        'id', 'name', 'company', 'status', 'sales_stage', 'priority',
        'estimated_value', 'created_at', 'updated_at', 'last_contact_at',
    }
    member_sort = sort_by in ('member_balance', 'member_growth')
    if member_sort:
        if sort_by == 'member_balance':
            query = query.outerjoin(Member, Member.customer_id == Customer.id)
            order_col = Member.balance.desc() if sort_order == 'desc' else Member.balance.asc()
        else:
            since = now_cn() - timedelta(days=MEMBER_GROWTH_WINDOW_DAYS)
            growth_sub = db.session.query(
                Order.customer_id.label('cid'),
                db.func.coalesce(db.func.sum(Order.total_amount), 0).label('amount'),
            ).filter(
                Order.status != 'cancelled',
                Order.order_date >= since,
            ).group_by(Order.customer_id).subquery()
            query = query.outerjoin(growth_sub, growth_sub.c.cid == Customer.id)
            amount_col = db.func.coalesce(growth_sub.c.amount, 0)
            order_col = amount_col.desc() if sort_order == 'desc' else amount_col.asc()
        query = query.order_by(order_col, Customer.id.desc())
    elif sort_by not in sortable:
        sort_by = 'created_at'
    if not member_sort and hasattr(Customer, sort_by):
        col = getattr(Customer, sort_by)
        order_col = col.asc() if sort_order == 'asc' else col.desc()
        if own_first:
            query = query.order_by(Customer.is_own_company.desc(), order_col)
        else:
            query = query.order_by(order_col)

    # 姓名排序特殊处理：用拼音排序（SQLite 中文排序不准）
    if sort_by == 'name':
        all_filtered = query.all()
        all_filtered.sort(key=_name_pinyin_key, reverse=(sort_order == 'desc'))
        if own_first:
            own_rows = [c for c in all_filtered if c.is_own_company]
            other_rows = [c for c in all_filtered if not c.is_own_company]
            all_filtered = own_rows + other_rows
        total = len(all_filtered)
        start = (page - 1) * per_page
        end = start + per_page
        customers = all_filtered[start:end]
        pages = (total + per_page - 1) // per_page if per_page > 0 else 0

        return jsonify({
            'customers': [_customer_with_member(c) for c in customers],
            'total': total,
            'page': page,
            'per_page': per_page,
            'pages': pages,
        })

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    customers = pagination.items

    return jsonify({
        'customers': [_customer_with_member(c) for c in customers],
        'total': pagination.total,
        'page': pagination.page,
        'per_page': pagination.per_page,
        'pages': pagination.pages,
    })


@bp.route('/api/companies', methods=['GET'])
def get_companies():
    """客户所属公司列表（按公司名去重，支持搜索分页）"""
    search = (request.args.get('search') or '').strip()
    page = max(1, request.args.get('page', 1, type=int) or 1)
    per_page = max(1, min(100, request.args.get('per_page', 20, type=int) or 20))

    query = db.session.query(
        Customer.company.label('name'),
        db.func.count(Customer.id).label('customer_count'),
    ).filter(
        Customer.company.isnot(None),
        db.func.trim(Customer.company) != '',
        # 本公司不是「客户所属公司」，不要出现在甲方公司下拉里
        db.or_(Customer.is_own_company.is_(False), Customer.is_own_company.is_(None)),
    )
    if search:
        query = query.filter(Customer.company.like(f'%{search}%'))

    query = query.group_by(Customer.company).order_by(Customer.company.asc())
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'items': [{'name': r.name, 'customer_count': r.customer_count} for r in rows],
        'total': total,
        'page': page,
        'per_page': per_page,
        'pages': (total + per_page - 1) // per_page,
    })


@bp.route('/api/companies', methods=['POST'])
def create_company():
    """快速新增公司：先建一个占位客户，后续可在客户页补齐联系人信息"""
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '公司名称不能为空'}), 400

    existing = Customer.query.filter(db.func.trim(Customer.company) == name).first()
    if existing:
        return jsonify({'name': name, 'id': existing.id, 'created': False})

    customer = Customer(
        name=name,
        company=name,
        status='active',
        sales_stage='lead',
        notes='通过快速选择新增的公司（待补充联系人信息）',
    )
    db.session.add(customer)
    db.session.commit()
    return jsonify({'name': name, 'id': customer.id, 'created': True}), 201


@bp.route('/api/customers/<int:customer_id>', methods=['GET'])
def get_customer(customer_id):
    """获取单个客户详情"""
    customer = Customer.query.get_or_404(customer_id)
    data = customer.to_dict(include_relationships=True, include_tags=True)

    # 最近10个订单简要信息
    recent_orders = Order.query.filter_by(customer_id=customer_id).order_by(
        Order.created_at.desc()
    ).limit(10).all()
    data['recent_orders'] = [o.to_dict(include_items=False) for o in recent_orders]
    data['order_count'] = customer.orders.count()

    return jsonify(data)


@bp.route('/api/customers', methods=['POST'])
def create_customer():
    """创建客户"""
    data = request.get_json()
    if not data or not data.get('name'):
        return jsonify({'error': '客户姓名不能为空'}), 400

    customer = Customer(
        name=data['name'],
        company=data.get('company', ''),
        tax_no=data.get('tax_no', ''),
        is_own_company=bool(data.get('is_own_company')),
        bank_name=data.get('bank_name', ''),
        bank_account=data.get('bank_account', ''),
        title=data.get('title', ''),
        phone=data.get('phone', ''),
        email=data.get('email', ''),
        address=data.get('address', ''),
        website=data.get('website', ''),
        notes=data.get('notes', ''),
        avatar=data.get('avatar', ''),
        priority=data.get('priority', 3),
        status=data.get('status', 'active'),
        sales_stage=data.get('sales_stage', 'lead'),
        estimated_value=data.get('estimated_value', 0),
        owner_id=data.get('owner_id') or None,
    )

    # 处理标签
    tag_ids = data.get('tag_ids', [])
    if tag_ids:
        tags = Tag.query.filter(Tag.id.in_(tag_ids)).all()
        customer.tags = tags

    db.session.add(customer)
    db.session.commit()
    return jsonify(customer.to_dict()), 201


@bp.route('/api/customers/<int:customer_id>', methods=['PUT'])
def update_customer(customer_id):
    """更新客户"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json()

    customer.name = data.get('name', customer.name)
    customer.company = data.get('company', customer.company)
    customer.tax_no = data.get('tax_no', customer.tax_no)
    if 'is_own_company' in data:
        customer.is_own_company = bool(data.get('is_own_company'))
    if 'bank_name' in data:
        customer.bank_name = data.get('bank_name') or ''
    if 'bank_account' in data:
        customer.bank_account = data.get('bank_account') or ''
    customer.title = data.get('title', customer.title)
    customer.phone = data.get('phone', customer.phone)
    customer.email = data.get('email', customer.email)
    customer.address = data.get('address', customer.address)
    customer.website = data.get('website', customer.website)
    customer.notes = data.get('notes', customer.notes)
    customer.avatar = data.get('avatar', customer.avatar)
    customer.priority = data.get('priority', customer.priority)
    customer.status = data.get('status', customer.status)
    customer.estimated_value = data.get('estimated_value', customer.estimated_value)
    if 'owner_id' in data:
        customer.owner_id = data.get('owner_id') or None
        # 客户分配给某人后，名下未归属的订单/合同一并归过去，业绩才算得上
        if customer.owner_id:
            Order.query.filter_by(customer_id=customer.id, owner_id=None) \
                .update({'owner_id': customer.owner_id}, synchronize_session=False)
            Contract.query.filter_by(customer_id=customer.id, owner_id=None) \
                .update({'owner_id': customer.owner_id}, synchronize_session=False)

    # 销售阶段变更
    if 'sales_stage' in data and data['sales_stage'] != customer.sales_stage:
        customer.sales_stage = data['sales_stage']
        customer.stage_changed_at = now_cn()

    # 处理标签
    if 'tag_ids' in data:
        tag_ids = data['tag_ids']
        tags = Tag.query.filter(Tag.id.in_(tag_ids)).all() if tag_ids else []
        customer.tags = tags

    customer.updated_at = now_cn()
    db.session.commit()
    return jsonify(customer.to_dict())


@bp.route('/api/customers/<int:customer_id>', methods=['DELETE'])
def delete_customer(customer_id):
    """删除客户

    有订单 / 合同 / 收款 / 退货 / 会员卡的客户禁止删除：
    直接级联删除会抹掉历史营收与回款记录，并且在开启外键校验后会留下孤儿收款。
    无依赖时才执行原有的级联清理（互动、履历、关系、标签等）。
    """
    customer = Customer.query.get_or_404(customer_id)

    order_count = Order.query.filter_by(customer_id=customer_id).count()
    contract_count = Contract.query.filter_by(customer_id=customer_id).count()
    payment_count = Payment.query.filter_by(customer_id=customer_id).count()
    return_count = ReturnItem.query.filter(
        ReturnItem.order_id.in_(db.session.query(Order.id).filter_by(customer_id=customer_id))
    ).count()
    has_member = Member.query.filter_by(customer_id=customer_id).first() is not None
    account_count = Account.query.filter_by(customer_id=customer_id).count()
    fund_flow_count = FundFlow.query.filter_by(customer_id=customer_id).count()
    # 四流单据（结算单/垫付）同样属于历史账务，禁止随客户一起抹掉；
    # 发票与货物流通过结算单间接关联，拦截结算单即可避免孤儿数据。
    case_count = BusinessCase.query.filter_by(partner_org_id=customer_id).count()
    advance_count = Advance.query.filter_by(partner_org_id=customer_id).count()

    blockers = []
    if order_count:
        blockers.append(f'{order_count} 笔订单')
    if contract_count:
        blockers.append(f'{contract_count} 份合同')
    if payment_count:
        blockers.append(f'{payment_count} 笔收款')
    if return_count:
        blockers.append(f'{return_count} 笔退货')
    if has_member:
        blockers.append('1 张会员卡')
    if account_count:
        blockers.append(f'{account_count} 个资金账户')
    if fund_flow_count:
        blockers.append(f'{fund_flow_count} 条资金流水')
    if case_count:
        blockers.append(f'{case_count} 张业务结算单')
    if advance_count:
        blockers.append(f'{advance_count} 笔垫付单')
    if blockers:
        return jsonify({
            'error': f'该客户存在 {"、".join(blockers)}，无法删除。'
                     '请先撤销相关单据，或把客户状态改为「停用」保留历史数据。'
        }), 400

    # 1. 清理物流轨迹事件（先于出货单）
    from models import TrackingEvent
    shipments = Shipment.query.filter_by(customer_id=customer_id).all()
    shipment_ids = [s.id for s in shipments]
    if shipment_ids:
        TrackingEvent.query.filter(TrackingEvent.shipment_id.in_(shipment_ids)).delete(synchronize_session=False)

    # 2. 清理出货单
    Shipment.query.filter_by(customer_id=customer_id).delete()

    # 3. 清理订单项（先于订单）
    from models import OrderItem
    orders = Order.query.filter_by(customer_id=customer_id).all()
    order_ids = [o.id for o in orders]
    if order_ids:
        OrderItem.query.filter(OrderItem.order_id.in_(order_ids)).delete(synchronize_session=False)

    # 4. 清理订单
    Order.query.filter_by(customer_id=customer_id).delete()

    # 5. 清理互动记录
    from models import Interaction
    Interaction.query.filter_by(customer_id=customer_id).delete()

    # 6. 清理职业履历
    from models import Career
    Career.query.filter_by(customer_id=customer_id).delete()

    # 7. 清理客户资料
    from models import CustomerProfile
    CustomerProfile.query.filter_by(customer_id=customer_id).delete()

    # 8. 清理关系（作为主动方和被动方都要清）
    from models import Relationship
    Relationship.query.filter(
        (Relationship.from_customer_id == customer_id) |
        (Relationship.to_customer_id == customer_id)
    ).delete(synchronize_session=False)

    # 9. 清理客户-标签关联（多对多）
    from models import customer_tags
    db.session.execute(customer_tags.delete().where(customer_tags.c.customer_id == customer_id))

    # 10. 解除下属客户的 manager 引用
    Customer.query.filter_by(manager_id=customer_id).update({Customer.manager_id: None})

    # 11. 最后删除客户
    db.session.delete(customer)
    db.session.commit()
    return jsonify({'message': '删除成功'})

# ========== API: 关系 ==========


@bp.route('/api/relationships', methods=['GET'])
def get_relationships():
    """获取所有关系（用于关系图谱）"""
    rels = Relationship.query.all()
    return jsonify([r.to_dict() for r in rels])


@bp.route('/api/customers/<int:customer_id>/relationships', methods=['GET'])
def get_customer_relationships(customer_id):
    """获取指定客户的所有关系"""
    customer = Customer.query.get_or_404(customer_id)
    rels = customer.all_relationships
    result = []
    for rel in rels:
        is_from = rel.from_customer_id == customer_id
        other_id = rel.to_customer_id if is_from else rel.from_customer_id
        other = Customer.query.get(other_id)
        result.append({
            'id': rel.id,
            'rel_type': rel.rel_type,
            'direction': rel.direction,
            'strength': rel.strength,
            'notes': rel.notes,
            'other_customer': {
                'id': other_id,
                'name': other.name if other else '未知',
                'company': other.company if other else '',
                'title': other.title if other else '',
            },
            'is_from': is_from,
        })
    return jsonify(result)


@bp.route('/api/relationships', methods=['POST'])
def create_relationship():
    """创建关系"""
    data = request.get_json()
    from_id = data.get('from_customer_id')
    to_id = data.get('to_customer_id')
    rel_type = data.get('rel_type')

    if not from_id or not to_id or not rel_type:
        return jsonify({'error': '缺少必要参数'}), 400

    if from_id == to_id:
        return jsonify({'error': '不能和自己建立关系'}), 400

    # 检查是否已存在相同关系
    existing = Relationship.query.filter_by(
        from_customer_id=from_id,
        to_customer_id=to_id,
        rel_type=rel_type
    ).first()
    if existing:
        return jsonify({'error': '该关系已存在'}), 400

    rel = Relationship(
        from_customer_id=from_id,
        to_customer_id=to_id,
        rel_type=rel_type,
        direction=data.get('direction', 'undirected'),
        strength=data.get('strength', 3),
        notes=data.get('notes', ''),
    )
    db.session.add(rel)
    db.session.commit()
    return jsonify(rel.to_dict()), 201


@bp.route('/api/relationships/<int:rel_id>', methods=['PUT'])
def update_relationship(rel_id):
    """更新关系"""
    rel = Relationship.query.get_or_404(rel_id)
    data = request.get_json()

    rel.rel_type = data.get('rel_type', rel.rel_type)
    rel.direction = data.get('direction', rel.direction)
    rel.strength = data.get('strength', rel.strength)
    rel.notes = data.get('notes', rel.notes)
    rel.updated_at = now_cn()

    db.session.commit()
    return jsonify(rel.to_dict())


@bp.route('/api/relationships/<int:rel_id>', methods=['DELETE'])
def delete_relationship(rel_id):
    """删除关系"""
    rel = Relationship.query.get_or_404(rel_id)
    db.session.delete(rel)
    db.session.commit()
    return jsonify({'message': '删除成功'})


@bp.route('/api/relationship-types', methods=['GET'])
def get_relationship_types():
    """获取所有关系类型定义"""
    return jsonify(RELATIONSHIP_TYPES)


# ========== API: 联系人（合作组织下属）==========

@bp.route('/api/contact-roles', methods=['GET'])
def get_contact_roles():
    """联系人角色下拉选项"""
    return jsonify(CONTACT_ROLES)


@bp.route('/api/customers/<int:customer_id>/contacts', methods=['GET'])
def get_customer_contacts(customer_id):
    """获取某合作组织下的所有联系人"""
    Customer.query.get_or_404(customer_id)
    contacts = Contact.query.filter_by(customer_id=customer_id) \
        .order_by(Contact.is_primary.desc(), Contact.id.asc()).all()
    return jsonify([c.to_dict() for c in contacts])


def _apply_contact_payload(contact, data):
    """把请求数据写入联系人对象；返回错误信息或 None。

    支持部分更新：只有请求里出现的字段才写入，便于「设为首要」等单点操作。
    """
    if 'name' in data:
        name = (data.get('name') or '').strip()
        if not name:
            return '联系人姓名不能为空'
        contact.name = name
    if not contact.name:
        return '联系人姓名不能为空'

    field_map = ('title', 'department', 'phone', 'mobile', 'email', 'wechat', 'notes')
    for field in field_map:
        if field in data:
            setattr(contact, field, (data.get(field) or '').strip())
    if 'role' in data:
        role = data.get('role') or 'business'
        contact.role = role if role in {r['key'] for r in CONTACT_ROLES} else 'business'
    if 'status' in data:
        status = data.get('status') or 'active'
        contact.status = status if status in ('active', 'inactive') else 'active'
    if 'is_primary' in data:
        contact.is_primary = bool(data.get('is_primary'))
    contact.updated_at = now_cn()
    return None


@bp.route('/api/customers/<int:customer_id>/contacts', methods=['POST'])
def create_customer_contact(customer_id):
    """为合作组织新增联系人"""
    Customer.query.get_or_404(customer_id)
    data = request.get_json(silent=True) or {}
    contact = Contact(customer_id=customer_id)
    error = _apply_contact_payload(contact, data)
    if error:
        return jsonify({'error': error}), 400
    # 首个联系人默认设为首要；新设为首要时取消同组织其他首要标记
    if not Contact.query.filter_by(customer_id=customer_id).first():
        contact.is_primary = True
    if contact.is_primary:
        Contact.query.filter_by(customer_id=customer_id).update(
            {'is_primary': False}, synchronize_session=False)
    db.session.add(contact)
    db.session.commit()
    return jsonify(contact.to_dict()), 201


@bp.route('/api/contacts/<int:contact_id>', methods=['PUT'])
def update_contact(contact_id):
    contact = Contact.query.get_or_404(contact_id)
    data = request.get_json(silent=True) or {}
    error = _apply_contact_payload(contact, data)
    if error:
        return jsonify({'error': error}), 400
    if contact.is_primary:
        Contact.query.filter(Contact.customer_id == contact.customer_id,
                             Contact.id != contact.id).update(
            {'is_primary': False}, synchronize_session=False)
    db.session.commit()
    return jsonify(contact.to_dict())


@bp.route('/api/contacts/<int:contact_id>', methods=['DELETE'])
def delete_contact(contact_id):
    contact = Contact.query.get_or_404(contact_id)
    was_primary = contact.is_primary
    customer_id = contact.customer_id
    db.session.delete(contact)
    db.session.flush()
    # 删掉首要联系人后，自动把剩下最早的一个顶上，保证组织始终有首要联系人
    if was_primary:
        replacement = Contact.query.filter_by(customer_id=customer_id) \
            .order_by(Contact.id.asc()).first()
        if replacement:
            replacement.is_primary = True
    db.session.commit()
    return jsonify({'message': '删除成功'})


# ========== API: 客户画像 ==========


@bp.route('/api/customers/<int:customer_id>/profile', methods=['GET'])
def get_customer_profile(customer_id):
    """获取客户画像（雷达图+应对策略）"""
    customer = Customer.query.get_or_404(customer_id)
    profile = customer.profile
    if not profile:
        # 创建默认画像
        profile = CustomerProfile(customer_id=customer_id)
        db.session.add(profile)
        db.session.commit()
    return jsonify({
        'profile': profile.to_dict(),
        'metrics': RADAR_METRICS,
        'grades': PROFILE_GRADES,
    })


@bp.route('/api/customers/<int:customer_id>/profile', methods=['PUT'])
def update_customer_profile(customer_id):
    """更新客户画像"""
    customer = Customer.query.get_or_404(customer_id)
    profile = customer.profile
    if not profile:
        profile = CustomerProfile(customer_id=customer_id)
        db.session.add(profile)

    data = request.get_json()

    # 更新八项指标
    for metric in RADAR_METRICS:
        key = metric['key']
        if key in data:
            val = max(1, min(10, int(data[key])))
            setattr(profile, key, val)

    # 综合评级：传 A-F 则手动锁定；传空/'auto' 则清除锁定、恢复按指标自动算
    if 'grade' in data:
        raw_grade = str(data.get('grade') or '').strip().upper()
        valid_keys = {g['key'] for g in PROFILE_GRADES}
        if raw_grade in valid_keys:
            profile.grade = raw_grade
            profile.grade_locked = True
        elif raw_grade in ('', 'AUTO', '自动'):
            profile.grade = ''
            profile.grade_locked = False
        # 其它非法值忽略，保持原状

    # 更新策略文本
    if 'strategy' in data:
        profile.strategy = data.get('strategy', '')
    if 'strengths' in data:
        profile.strengths = data.get('strengths', '')
    if 'weaknesses' in data:
        profile.weaknesses = data.get('weaknesses', '')

    profile.updated_at = now_cn()
    db.session.commit()
    return jsonify(profile.to_dict())

# ========== API: 销售阶段 ==========

@bp.route('/api/sales-stages', methods=['GET'])
def get_sales_stages():
    """获取销售阶段列表（元数据）"""
    return jsonify(SALES_STAGES)


@bp.route('/api/sales-funnel', methods=['GET'])
def get_sales_funnel():
    """获取销售漏斗统计数据"""
    stages = [s for s in SALES_STAGES if s['step'] >= 0]  # 排除流失
    counts = {}
    values = {}
    for s in SALES_STAGES:
        counts[s['key']] = 0
        values[s['key']] = 0

    # 统计每个阶段的客户数和预计成交金额
    from sqlalchemy import func
    results = db.session.query(
        Customer.sales_stage,
        func.count(Customer.id),
        func.sum(Customer.estimated_value)
    ).group_by(Customer.sales_stage).all()

    for stage, count, val in results:
        counts[stage] = count
        values[stage] = float(val or 0)

    funnel = []
    total = sum(counts[s['key']] for s in stages)  # 只算正常阶段的总数
    total_value = sum(values[s['key']] for s in stages)

    for s in stages:
        count = counts[s['key']]
        val = values[s['key']]
        conversion = 0
        value_conversion = 0
        prev_key = stages[s['step'] - 1]['key'] if s['step'] > 0 else None
        if prev_key and counts[prev_key] > 0:
            conversion = round(count / counts[prev_key] * 100, 1)
        if prev_key and values[prev_key] > 0:
            value_conversion = round(val / values[prev_key] * 100, 1)
        funnel.append({
            'key': s['key'],
            'label': s['label'],
            'step': s['step'],
            'color': s['color'],
            'icon': s['icon'],
            'count': count,
            'value': val,
            'conversion_from_prev': conversion,  # 从上一阶段的转化率（按数量）
            'value_conversion_from_prev': value_conversion,  # 从上一阶段的转化率（按金额）
            'ratio_of_total': round(count / total * 100, 1) if total > 0 else 0,  # 占总数比例
            'value_ratio_of_total': round(val / total_value * 100, 1) if total_value > 0 else 0,
        })

    # 流失单独放
    lost_count = counts.get('lost', 0)
    lost_value = values.get('lost', 0)

    return jsonify({
        'funnel': funnel,
        'lost': lost_count,
        'lost_value': lost_value,
        'total_active': total,
        'total_value': total_value,
        'won_value': values.get('won', 0),
    })


@bp.route('/api/customers/<int:customer_id>/stage', methods=['PUT'])
def update_customer_stage(customer_id):
    """更新客户销售阶段"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json(silent=True) or {}
    new_stage = data.get('sales_stage', '').strip()

    valid_stages = [s['key'] for s in SALES_STAGES]
    if new_stage not in valid_stages:
        return jsonify({'error': f'无效的销售阶段，有效值：{", ".join(valid_stages)}'}), 400

    old_stage = customer.sales_stage
    customer.sales_stage = new_stage
    customer.stage_changed_at = now_cn()
    customer.updated_at = now_cn()
    db.session.commit()

    return jsonify({
        'success': True,
        'old_stage': old_stage,
        'new_stage': new_stage,
        'customer': customer.to_dict(),
    })

# ========== API: 标签 ==========


@bp.route('/api/tags', methods=['GET'])
def get_tags():
    """获取所有标签"""
    tags = Tag.query.order_by(Tag.name).all()
    return jsonify([t.to_dict() for t in tags])


@bp.route('/api/tags', methods=['POST'])
def create_tag():
    """创建标签"""
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '标签名称不能为空'}), 400

    existing = Tag.query.filter_by(name=name).first()
    if existing:
        return jsonify({'error': '标签已存在'}), 400

    tag = Tag(name=name, color=data.get('color', '#0063CC'))
    db.session.add(tag)
    db.session.commit()
    return jsonify(tag.to_dict()), 201


@bp.route('/api/tags/<int:tag_id>', methods=['PUT'])
def update_tag(tag_id):
    """更新标签"""
    tag = Tag.query.get_or_404(tag_id)
    data = request.get_json()
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '标签名称不能为空'}), 400
    if name != tag.name and Tag.query.filter(Tag.name == name, Tag.id != tag_id).first():
        return jsonify({'error': '标签名称已存在'}), 400
    tag.name = name
    tag.color = data.get('color', tag.color)
    db.session.commit()
    return jsonify(tag.to_dict())


@bp.route('/api/tags/<int:tag_id>', methods=['DELETE'])
def delete_tag(tag_id):
    """删除标签（先解除客户关联，避免开启外键校验后删不掉）"""
    tag = Tag.query.get_or_404(tag_id)
    from models import customer_tags
    db.session.execute(customer_tags.delete().where(customer_tags.c.tag_id == tag_id))
    db.session.delete(tag)
    db.session.commit()
    return jsonify({'message': '删除成功'})

# ========== API: 物流 ==========


@bp.route('/api/customers/<int:customer_id>/shipments', methods=['GET'])
def get_customer_shipments(customer_id):
    """获取客户的所有运单"""
    customer = Customer.query.get_or_404(customer_id)
    shipments = customer.shipments.order_by(Shipment.created_at.desc()).all()
    return jsonify([s.to_dict(include_events=False) for s in shipments])


@bp.route('/api/customers/<int:customer_id>/company-shipments', methods=['GET'])
def get_company_shipments(customer_id):
    """获取同公司所有客户的运单"""
    customer = Customer.query.get_or_404(customer_id)
    if not customer.company:
        return jsonify([])

    # 找同公司所有客户ID
    company_customer_ids = [
        c.id for c in Customer.query.filter_by(company=customer.company).all()
    ]

    shipments = Shipment.query.filter(
        Shipment.customer_id.in_(company_customer_ids)
    ).order_by(Shipment.created_at.desc()).all()

    return jsonify([s.to_dict(include_events=False) for s in shipments])


@bp.route('/api/customers/<int:customer_id>/shipments', methods=['POST'])
def create_shipment(customer_id):
    """创建运单"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json()

    # 生成物流单号（如果没提供）
    tracking_number = data.get('tracking_number', '').strip()
    if not tracking_number:
        import secrets
        tracking_number = f"CRM{now_cn().strftime('%Y%m%d%H%M%S')}{customer_id}{secrets.token_hex(2).upper()}"

    cost = _parse_amount(data.get('cost', 0) or 0)
    if cost is None or cost < 0:
        return jsonify({'error': '运费必须是非负数字'}), 400

    shipment = Shipment(
        customer_id=customer_id,
        order_id=data.get('order_id') or None,
        tracking_number=tracking_number,
        carrier=data.get('carrier', ''),
        content=data.get('content', ''),
        status=data.get('status', 'pending'),
        cost=cost,
        currency=data.get('currency', 'CNY'),
        notes=data.get('notes', ''),
    )

    # 时间
    shipped_at = data.get('shipped_at')
    if shipped_at:
        shipment.shipped_at = datetime.fromisoformat(shipped_at.replace('Z', '+00:00'))
    estimated_arrival = data.get('estimated_arrival')
    if estimated_arrival:
        shipment.estimated_arrival = datetime.fromisoformat(estimated_arrival.replace('Z', '+00:00'))
    delivered_at = data.get('delivered_at')
    if delivered_at:
        shipment.delivered_at = datetime.fromisoformat(delivered_at.replace('Z', '+00:00'))

    db.session.add(shipment)

    # 如果有初始轨迹
    events = data.get('tracking_events', [])
    for ev in events:
        event = TrackingEvent(
            location=ev.get('location', ''),
            description=ev.get('description', ''),
            event_type=ev.get('event_type', 'transit'),
        )
        event_time = ev.get('event_time')
        if event_time:
            event.event_time = datetime.fromisoformat(event_time.replace('Z', '+00:00'))
        shipment.tracking_events.append(event)

    db.session.flush()
    _sync_shipment_case(shipment)
    db.session.commit()
    return jsonify(shipment.to_dict()), 201


@bp.route('/api/customers/<int:customer_id>/manager', methods=['PUT'])
def set_customer_manager(customer_id):
    """设置客户的上级"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json()
    manager_id = data.get('manager_id')

    if manager_id is not None and manager_id != 0:
        manager = Customer.query.get(manager_id)
        if not manager:
            return jsonify({'error': '上级不存在'}), 404
        if manager.id == customer.id:
            return jsonify({'error': '不能将自己设为上级'}), 400
        # 必须同公司
        if manager.company and customer.company and manager.company != customer.company:
            return jsonify({'error': '上级必须在同一公司'}), 400
        customer.manager_id = manager_id
    else:
        customer.manager_id = None  # 清除上级

    customer.updated_at = now_cn()
    db.session.commit()
    return jsonify(customer.to_dict(include_org=True))


@bp.route('/api/customers/<int:customer_id>/org-tree', methods=['GET'])
def get_customer_org_tree(customer_id):
    """获取同公司的组织架构树"""
    customer = Customer.query.get_or_404(customer_id)
    if not customer.company:
        return jsonify({'company': None, 'employees': [], 'top_managers': []})

    # 获取同公司所有员工
    employees = Customer.query.filter_by(company=customer.company).all()

    # 构建员工字典
    emp_dict = {e.id: e.to_dict(include_org=True) for e in employees}

    # 找顶层（没有上级的）
    top_managers = [
        emp_dict[e.id] for e in employees
        if e.manager_id is None or e.manager_id not in emp_dict
    ]

    # 按部门分组
    departments = {}
    for e in employees:
        dept = e.department or '未分配部门'
        if dept not in departments:
            departments[dept] = []
        departments[dept].append(emp_dict[e.id])

    return jsonify({
        'company': customer.company,
        'total_employees': len(employees),
        'top_managers': top_managers,
        'departments': departments,
        'employees': list(emp_dict.values()),
    })

# ========== API: 职业生涯 ==========


@bp.route('/api/customers/<int:customer_id>/careers', methods=['GET'])
def get_customer_careers(customer_id):
    """获取客户的职业生涯"""
    customer = Customer.query.get_or_404(customer_id)
    careers = customer.careers.all()
    return jsonify([c.to_dict() for c in careers])


@bp.route('/api/customers/<int:customer_id>/careers', methods=['POST'])
def create_career(customer_id):
    """创建职业生涯记录"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json()

    from datetime import date as date_type

    def parse_date(d):
        if not d:
            return None
        if isinstance(d, date_type):
            return d
        try:
            return datetime.strptime(d[:10], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    is_current = data.get('is_current', False)
    start_date = parse_date(data.get('start_date'))
    end_date = None if is_current else parse_date(data.get('end_date'))

    if not start_date:
        return jsonify({'error': '开始时间必填'}), 400

    career = Career(
        customer_id=customer.id,
        company=data.get('company', '').strip(),
        title=data.get('title', '').strip(),
        department=data.get('department', ''),
        start_date=start_date,
        end_date=end_date,
        is_current=is_current,
        location=data.get('location', ''),
        salary=_parse_amount(data.get('salary', 0) or 0) or 0,
        description=data.get('description', ''),
        achievements=data.get('achievements', ''),
        reason_for_leaving=data.get('reason_for_leaving', ''),
        manager_name=data.get('manager_name', ''),
        manager_contact=data.get('manager_contact', ''),
        colleague_names=data.get('colleague_names', ''),
    )

    db.session.add(career)

    # 如果设为当前工作，更新客户的公司和职位
    if is_current:
        # 取消其他当前在职的记录
        Career.query.filter_by(customer_id=customer.id, is_current=True).filter(
            Career.id != career.id
        ).update({'is_current': False})
        customer.company = career.company
        customer.title = career.title
        if career.department:
            customer.department = career.department

    customer.updated_at = now_cn()
    db.session.commit()
    return jsonify(career.to_dict()), 201


@bp.route('/api/careers/<int:career_id>', methods=['PUT'])
def update_career(career_id):
    """更新职业生涯记录"""
    career = Career.query.get_or_404(career_id)
    data = request.get_json()

    from datetime import date as date_type

    def parse_date(d):
        if not d:
            return None
        if isinstance(d, date_type):
            return d
        try:
            return datetime.strptime(d[:10], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    for field in ['company', 'title', 'department', 'location',
                  'description', 'achievements', 'reason_for_leaving',
                  'manager_name', 'manager_contact', 'colleague_names']:
        if field in data:
            setattr(career, field, data[field])

    if 'salary' in data:
        career.salary = float(data['salary'] or 0)

    if 'start_date' in data:
        d = parse_date(data['start_date'])
        if d:
            career.start_date = d

    if 'is_current' in data:
        career.is_current = data['is_current']

    if career.is_current:
        career.end_date = None
        # 取消其他当前在职的记录
        Career.query.filter_by(customer_id=career.customer_id, is_current=True).filter(
            Career.id != career.id
        ).update({'is_current': False})
    elif 'end_date' in data:
        career.end_date = parse_date(data['end_date'])

    career.updated_at = now_cn()
    db.session.commit()
    return jsonify(career.to_dict())


@bp.route('/api/careers/<int:career_id>', methods=['DELETE'])
def delete_career(career_id):
    """删除职业生涯记录"""
    career = Career.query.get_or_404(career_id)
    db.session.delete(career)
    db.session.commit()
    return jsonify({'message': '已删除'})

# ========== API: 互动记录 ==========


@bp.route('/api/customers/<int:customer_id>/interactions', methods=['GET'])
def get_interactions(customer_id):
    """获取客户的互动记录"""
    customer = Customer.query.get_or_404(customer_id)
    interactions = customer.interactions.order_by(Interaction.interaction_date.desc()).all()
    return jsonify([i.to_dict() for i in interactions])


@bp.route('/api/customers/<int:customer_id>/interactions', methods=['POST'])
def create_interaction(customer_id):
    """创建互动记录"""
    customer = Customer.query.get_or_404(customer_id)
    data = request.get_json()

    interaction = Interaction(
        customer_id=customer_id,
        type=data.get('type', 'note'),
        title=data.get('title', ''),
        content=data.get('content', ''),
    )
    if data.get('interaction_date'):
        try:
            interaction.interaction_date = datetime.fromisoformat(data['interaction_date'])
        except:
            pass

    db.session.add(interaction)
    db.session.commit()
    return jsonify(interaction.to_dict()), 201


@bp.route('/api/interactions/<int:interaction_id>', methods=['DELETE'])
def delete_interaction(interaction_id):
    """删除互动记录"""
    interaction = Interaction.query.get_or_404(interaction_id)
    db.session.delete(interaction)
    db.session.commit()
    return jsonify({'message': '删除成功'})

# ========== API: 统计 ==========


@bp.route('/api/stats', methods=['GET'])
def get_stats():
    """获取统计数据"""
    total_customers = Customer.query.count()
    total_relationships = Relationship.query.count()
    total_tags = Tag.query.count()

    status_counts = db.session.query(
        Customer.status, db.func.count(Customer.id)
    ).group_by(Customer.status).all()

    return jsonify({
        'total_customers': total_customers,
        'total_relationships': total_relationships,
        'total_tags': total_tags,
        'status_counts': {s: c for s, c in status_counts},
    })

# ==========================================================
# ========== API: 会员体系 ==================================
# ==========================================================


@bp.route('/api/customer-prices', methods=['GET'])
def list_customer_prices():
    query = CustomerPrice.query
    customer_id = request.args.get('customer_id', type=int)
    if customer_id:
        query = query.filter(CustomerPrice.customer_id == customer_id)
    product_id = request.args.get('product_id', type=int)
    if product_id:
        query = query.filter(CustomerPrice.product_id == product_id)
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        query = query.filter(CustomerPrice.product_name.like(f'%{keyword}%'))
    rows = query.order_by(CustomerPrice.product_name.asc()).all()
    return jsonify({'prices': [r.to_dict() for r in rows], 'total': len(rows)})


@bp.route('/api/customer-prices', methods=['POST'])
def create_customer_price():
    data = request.get_json() or {}
    customer_id = data.get('customer_id')
    if not customer_id or not Customer.query.get(customer_id):
        return jsonify({'error': '客户不存在'}), 404

    product_id = data.get('product_id') or None
    product = Product.query.get(product_id) if product_id else None
    name = (data.get('product_name') or (product.name if product else '') or '').strip()
    if not name:
        return jsonify({'error': '请选择或填写产品名称'}), 400

    price = _parse_amount(data.get('price'))
    if price is None:
        return jsonify({'error': '价格格式不正确'}), 400
    if price <= 0:
        return jsonify({'error': '专属价必须大于 0'}), 400

    spec = (data.get('spec') or (product.spec if product else '') or '').strip()

    # 同一客户 + 同一产品（或同名产品）只保留一条，重复提交视为改价
    existing = CustomerPrice.query.filter_by(customer_id=customer_id).filter(
        db.or_(CustomerPrice.product_id == product_id if product_id else False,
               CustomerPrice.product_name == name)
    ).first()
    if existing:
        existing.price = price
        existing.spec = spec or existing.spec
        existing.min_qty = int(data.get('min_qty') or existing.min_qty or 1)
        if data.get('note'):
            existing.note = data.get('note')
        existing.updated_at = now_cn()
        db.session.commit()
        return jsonify(existing.to_dict())

    row = CustomerPrice(
        customer_id=customer_id,
        product_id=product_id,
        product_name=name,
        spec=spec,
        price=price,
        min_qty=int(data.get('min_qty') or 1),
        note=(data.get('note') or '').strip(),
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@bp.route('/api/customer-prices/<int:price_id>', methods=['PUT'])
def update_customer_price(price_id):
    row = CustomerPrice.query.get_or_404(price_id)
    data = request.get_json() or {}
    if 'price' in data:
        price = _parse_amount(data.get('price'))
        if price is None:
            return jsonify({'error': '价格格式不正确'}), 400
        if price <= 0:
            return jsonify({'error': '专属价必须大于 0'}), 400
        row.price = price
    if 'min_qty' in data:
        row.min_qty = int(data.get('min_qty') or 1)
    if 'spec' in data:
        row.spec = data.get('spec') or ''
    if 'note' in data:
        row.note = data.get('note') or ''
    row.updated_at = now_cn()
    db.session.commit()
    return jsonify(row.to_dict())


@bp.route('/api/customer-prices/<int:price_id>', methods=['DELETE'])
def delete_customer_price(price_id):
    row = CustomerPrice.query.get_or_404(price_id)
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': '已删除'})


@bp.route('/api/customers/<int:customer_id>/statement', methods=['GET'])
def customer_statement(customer_id):
    """客户对账单：资金口径统一走 FundFlow，并聚合账户/结算单/发票/垫付/物流。"""
    customer = Customer.query.get_or_404(customer_id)

    orders = Order.query.filter(
        Order.customer_id == customer.id,
        Order.status != 'cancelled',
    ).order_by(Order.order_date.desc()).all()
    order_ids = [o.id for o in orders]

    contracts = Contract.query.filter_by(customer_id=customer.id) \
        .order_by(Contract.created_at.desc()).all()
    cases = BusinessCase.query.filter_by(partner_org_id=customer.id) \
        .order_by(BusinessCase.created_at.desc()).all()
    case_ids = [c.id for c in cases]

    # 已收口径：只认对公货款资金流水（红冲/作废不计）
    flow_filter = db.or_(
        FundFlow.customer_id == customer.id,
        FundFlow.case_id.in_(case_ids) if case_ids else db.false(),
        FundFlow.order_id.in_(order_ids) if order_ids else db.false(),
    )
    flows = FundFlow.query.filter(flow_filter, FundFlow.status != 'void') \
        .order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()).all()
    corp_in = [f for f in flows if f.fund_type == 'corporate_payment' and f.direction == 'in']
    received = round(sum(float(f.amount or 0) for f in corp_in), 2)

    invoice_filter = db.or_(
        Invoice.case_id.in_(case_ids) if case_ids else db.false(),
        Invoice.order_id.in_(order_ids) if order_ids else db.false(),
    )
    invoices = Invoice.query.filter(invoice_filter, Invoice.status.notin_(['void', 'red'])) \
        .order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all()
    invoice_total = round(sum(float(i.total_amount or 0) for i in invoices), 2)

    advances = Advance.query.filter_by(partner_org_id=customer.id) \
        .filter(Advance.status != 'void').order_by(Advance.advance_date.desc()).all()
    accounts = Account.query.filter_by(customer_id=customer.id) \
        .order_by(Account.is_default.desc(), Account.id.asc()).all()
    shipments = Shipment.query.filter_by(customer_id=customer.id) \
        .order_by(Shipment.created_at.desc()).limit(30).all()

    order_total = round(sum(o.total_amount or 0 for o in orders), 2)
    contract_total = round(sum(c.total_amount or 0 for c in contracts), 2)
    case_total = round(sum(float(c.total_amount or 0) for c in cases), 2)
    receivable_base = case_total if case_total > 0 else (contract_total if contract_total > 0 else order_total)
    overdue = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0)
        for o in orders if o.overdue_days > 0
    ), 2)

    def _amount(v):
        return round(float(v or 0), 2)

    member = customer.member_card
    return jsonify({
        'customer': {
            'id': customer.id,
            'name': customer.name,
            'company': customer.company,
            'phone': customer.phone,
            'credit_code': customer.credit_code or customer.tax_no or '',
        },
        'summary': {
            'order_total': order_total,
            'contract_total': contract_total,
            'case_total': case_total,
            'received': received,
            'receivable': round(max(receivable_base - received, 0), 2),
            'overdue': overdue,
            'order_count': len(orders),
            'unpaid_count': len([o for o in orders if o.payment_status != 'paid']),
            'case_count': len(cases),
            'open_case_count': len([c for c in cases if c.status not in ('settled', 'archived', 'void')]),
            'invoice_total': invoice_total,
            'invoice_count': len(invoices),
            'fund_in': received,
            'fund_out': round(sum(float(f.amount or 0) for f in flows
                                  if f.fund_type == 'corporate_payment' and f.direction == 'out'), 2),
            'advance_total': round(sum(_amount(a.amount) for a in advances), 2),
            'advance_remaining': round(sum(a.remaining_amount for a in advances), 2),
            'account_count': len(accounts),
            'shipment_count': len(shipments),
            'credit_limit': member.get_level_info().get('credit_limit', 0) if member else 0,
            'payment_days': member.get_level_info().get('payment_days', 0) if member else 0,
        },
        'accounts': [a.to_dict(balance=None) for a in accounts],
        'cases': [c.to_dict() for c in cases],
        'invoices': [i.to_dict() for i in invoices],
        'fund_flows': [f.to_dict() for f in flows[:80]],
        'advances': [a.to_dict() for a in advances],
        'shipments': [s.to_dict(include_events=False) for s in shipments],
        'orders': [{
            'id': o.id,
            'order_no': o.order_no,
            'order_date': o.order_date.isoformat() if o.order_date else None,
            'status': o.status,
            'status_info': o.get_status_info(),
            'total_amount': round(o.total_amount or 0, 2),
            'received_amount': round(o.received_amount or 0, 2),
            'receivable': round((o.total_amount or 0) - (o.received_amount or 0), 2),
            'payment_status': o.payment_status,
            'payment_status_info': o.payment_status_info,
            'due_date': o.due_date.isoformat() if o.due_date else None,
            'overdue_days': o.overdue_days,
        } for o in orders],
        # 订单级收款明细保留给收银/订单场景；对账单「已收」不再使用它
        'payments': [],
        'contracts': [{
            'id': c.id,
            'contract_no': c.contract_no,
            'title': c.title,
            'total_amount': round(c.total_amount or 0, 2),
            'status': c.status,
            'status_info': c.get_status_info(),
            'end_date': c.end_date.isoformat() if c.end_date else None,
        } for c in contracts],
    })

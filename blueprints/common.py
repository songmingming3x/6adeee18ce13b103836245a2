"""跨蓝图共享的合同常量与领域辅助函数。"""
import os
import math
import csv
import io
import json
from datetime import datetime, timedelta
from flask import current_app, request, Response, session
from sqlalchemy.exc import IntegrityError
from models import Budget, Contract, Customer, EXPENSE_CATEGORIES, Employee, Expense, FollowUp, FundFlow, MEMBER_POINTS_PER_YUAN, Member, MemberTransaction, OperationLog, Order, Payment, Product, StockMovement, db, now_cn
try:
    from pypinyin import pinyin, Style
    HAS_PINYIN = True
except ImportError:
    HAS_PINYIN = False

CONTRACT_TERMS_DEFAULTS = {
    'quality': (
        '1、乙方所供货品必须全新、无次品，选用面料的内在质量、外观质量均符合国家质量标准及服装行业现行规范。\n'
        '2、验收标准：乙方货物到达甲方时，甲方对货物的外观质量和包装进行检查；甲方根据产品质量规范标准验收，'
        '并及时（三个工作日内）提出异议（未提出异议则产品符合甲方要求），乙方在三个工作日内更换有质量问题的产品，'
        '如货品确有较大质量问题乙方需退回全部供货产品，并赔偿甲方相关经济损失。'
    ),
    'delivery': (
        '1、乙方以汽运方式发货至甲方指定地点，并负责相关运费。运输过程中货物毁损、灭失等各种风险均由乙方承担责任。'
    ),
    'settlement': (
        '合同生效后，甲方支付合同全款到乙方账户，乙方收到款项后安排发货，甲方货物验收后通知乙方开具发票给甲方。'
    ),
    'supply_days': 5,
    'penalty_rate': 5,
    'guarantee': '如需提供担保，另立合同担保书、作为本合同附件。',
    'dispute': 'negotiate',
    'effective': (
        '1、合同经双方签字盖章后生效，对双方均具法律效力；\n'
        '2、本合同未尽事宜有双方另行协商签订补充协议；\n'
        '3、本合同一式贰份，甲乙双方各执壹份，无合同副本。'
    ),
}

CONTRACT_DISPUTE_OPTIONS = [
    {'key': 'negotiate', 'label': '双方协商解决或按相关合同法依法解决',
     'text': '双方协商解决或按相关合同法依法解决。'},
    {'key': 'litigation_a', 'label': '向甲方所在地人民法院提起诉讼',
     'text': '双方协商解决；协商不成的，任何一方均可向甲方所在地人民法院提起诉讼。'},
    {'key': 'litigation_b', 'label': '向乙方所在地人民法院提起诉讼',
     'text': '双方协商解决；协商不成的，任何一方均可向乙方所在地人民法院提起诉讼。'},
    {'key': 'arbitration', 'label': '提交仲裁委员会仲裁',
     'text': '双方协商解决；协商不成的，提交双方约定的仲裁委员会仲裁。'},
]

# 销售阶段元数据（客户 / 漏斗 / 工作台共用）
SALES_STAGES = [
    {'key': 'lead',      'label': '线索',   'step': 0, 'color': '#5B6470', 'icon': '🎯'},
    {'key': 'interest',  'label': '意向',   'step': 1, 'color': '#0063CC', 'icon': '💡'},
    {'key': 'proposal',  'label': '方案',   'step': 2, 'color': '#6D28D9', 'icon': '📋'},
    {'key': 'quotation', 'label': '报价',   'step': 3, 'color': '#B45309', 'icon': '💰'},
    {'key': 'won',       'label': '成交',   'step': 4, 'color': '#1B7F3B', 'icon': '🎉'},
    {'key': 'lost',      'label': '流失',   'step': -1, 'color': '#D70015', 'icon': '💔'},
]


def _cn_number(n):
    """小整数转中文（0~99），用于「万分之五」这类条款文案。"""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    digits = '零一二三四五六七八九'
    if n < 10:
        return digits[n]
    if n < 20:
        return '十' + (digits[n % 10] if n % 10 else '')
    if n < 100:
        return digits[n // 10] + '十' + (digits[n % 10] if n % 10 else '')
    return str(n)

def _contract_terms_payload(raw):
    """把前端传来的条款数据先与默认值合并，再做类型收敛。"""
    terms = dict(CONTRACT_TERMS_DEFAULTS)
    if isinstance(raw, dict):
        for key in ('quality', 'delivery', 'settlement', 'guarantee', 'effective', 'dispute'):
            if raw.get(key) is not None:
                terms[key] = str(raw[key])
        for key, cast in (('supply_days', int), ('penalty_rate', float)):
            if raw.get(key) is not None:
                try:
                    terms[key] = cast(raw[key])
                except (TypeError, ValueError):
                    pass
    if terms.get('supply_days', 0) < 0:
        terms['supply_days'] = 0
    if terms.get('penalty_rate', 0) < 0:
        terms['penalty_rate'] = 0
    return terms


def _name_pinyin_key(customer):
    """生成客户姓名拼音排序键"""
    if not HAS_PINYIN or not customer.name:
        return customer.name or ''
    return ''.join([p[0] for p in pinyin(customer.name, style=Style.NORMAL)])


def num_to_chinese(amount):
    """金额转中文大写"""
    if amount is None:
        return ''
    digits = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖']
    units = ['', '拾', '佰', '仟', '万', '拾', '佰', '仟', '亿']
    
    num = round(float(amount), 2)
    if num == 0:
        return '零元整'
    
    # 整数部分
    int_part = int(num)
    int_str = ''
    if int_part == 0:
        int_str = '零'
    else:
        i = 0
        n = int_part
        zero_flag = False
        while n > 0:
            d = n % 10
            if d == 0:
                if zero_flag and i % 4 != 0:
                    pass  # 连续零只保留一个
                else:
                    int_str = digits[d] + int_str
                    zero_flag = True
            else:
                int_str = digits[d] + units[i] + int_str
                zero_flag = False
            n //= 10
            i += 1
        # 清理多余的零
        import re
        int_str = re.sub(r'零+', '零', int_str)
        int_str = re.sub(r'零万', '万', int_str)
        int_str = re.sub(r'零亿', '亿', int_str)
        int_str = int_str.rstrip('零')
    
    # 小数部分
    dec_part = round((num - int_part) * 100)
    if dec_part == 0:
        return int_str + '元整'
    else:
        jiao = dec_part // 10
        fen = dec_part % 10
        dec_str = ''
        if jiao > 0:
            dec_str += digits[jiao] + '角'
        if fen > 0:
            dec_str += digits[fen] + '分'
        return int_str + '元' + dec_str


def _is_api_request():
    return request.path.startswith('/api/')


def _template_exists(name):
    import os
    return os.path.exists(os.path.join(current_app.template_folder, name))


def _default_party_b():
    """合同乙方（供方/本公司）抬头，完全取自「客户管理」。

    取勾选了 is_own_company 的记录（可以有多条，默认取最早的一条）。
    一条都没有时返回空抬头，由前端提示去客户管理维护，不再内置任何写死的公司信息。
    """
    own = Customer.query.filter(Customer.is_own_company.is_(True)) \
        .order_by(Customer.id.asc()).first()
    if not own:
        return {
            'name': '', 'contact': '', 'phone': '', 'address': '',
            'tax_no': '', 'bank': '', 'account': '',
            'has_own_company': False,
        }
    return {
        # company 有值说明 name 存的是联系人姓名，否则 name 就是公司名
        'name': own.company or own.name or '',
        'contact': own.name if own.company else '',
        'phone': own.phone or '',
        'address': own.address or '',
        'tax_no': own.tax_no or '',
        'bank': own.bank_name or '',
        'account': own.bank_account or '',
        'has_own_company': True,
    }

# ========== 单号生成（订单号/合同号/物流单号/会员卡号） ==========


def _next_doc_no(model, field, prefix, width=4):
    """生成前缀 + 递增序号 的单号（如 ORD20261104 0001）。

    与旧实现「取字典序最大号 +1」的区别：
    - 解析前缀之后的所有序号并取最大值，删除中间单号（号段空洞）后不会撞号；
    - 真正的并发冲突由调用方捕获 IntegrityError 重试（数据库有唯一索引兜底）。
    """
    col = getattr(model, field)
    max_seq = 0
    for (value,) in db.session.query(col).filter(col.like(f'{prefix}%')).all():
        if not value:
            continue
        try:
            max_seq = max(max_seq, int(str(value)[len(prefix):]))
        except (TypeError, ValueError):
            continue  # 兼容历史脏单号
    return f'{prefix}{max_seq + 1:0{width}d}'

def _sync_shipment_case(shipment):
    """物流单直接挂业务结算单，并同步一条物流货物流记录。

    物流、结算单、货物流不再各说各话：订单发货后自动找到该订单的结算单，
    把 shipment.case_id 写上，并维护 GoodsFlow(flow_type='logistics')。
    """
    from models import BusinessCase, GoodsFlow

    if not shipment.order_id:
        return None
    case = BusinessCase.query.filter_by(order_id=shipment.order_id) \
        .order_by(BusinessCase.id.desc()).first()
    if not case:
        return None

    shipment.case_id = case.id
    status_map = {
        'pending': 'pending', 'shipped': 'shipped', 'in_transit': 'in_transit',
        'out_for_delivery': 'in_transit', 'delivered': 'received', 'exception': 'exception',
    }
    goods = GoodsFlow.query.filter_by(
        case_id=case.id, flow_type='logistics',
        tracking_no=shipment.tracking_number or '',
    ).first()
    if not goods:
        goods = GoodsFlow(
            goods_no=_next_doc_no(GoodsFlow, 'goods_no', f'GD{now_cn().strftime("%Y%m%d")}'),
            case_id=case.id,
        )
    goods.order_id = case.order_id
    goods.contract_id = case.contract_id
    goods.flow_type = 'logistics'
    goods.doc_no = shipment.tracking_number or ''
    goods.logistics_company = shipment.carrier or ''
    goods.tracking_no = shipment.tracking_number or ''
    if not goods.quantity and shipment.order:
        goods.quantity = sum(int(i.quantity or 0) for i in shipment.order.items)
    goods.shipped_at = shipment.shipped_at or goods.shipped_at
    goods.received_at = shipment.delivered_at or goods.received_at
    goods.status = status_map.get(shipment.status, 'pending')
    goods.remark = (goods.remark or '') or '物流运单自动同步'
    goods.updated_at = now_cn()
    db.session.add(goods)

    try:
        from blueprints.funds import _refresh_case
        _refresh_case(case)
    except Exception:
        pass
    return goods


def _ensure_case_for_order(order, commit=False):
    """以订单为锚点，幂等地维护一张「业务结算单」（四流合一主档）。

    这是把 客户/合同/订单/物流/资金/财务 串起来的关键：
    - 订单一旦产生结算单，发货时 _sync_shipment_case 会自动挂物流 + 货物流；
    - 登记收款时 _sync_order_fund_flow 会自动挂资金流；
    - 订单完成时自动生成的合同会回填 contract_id，合同流随之齐全。

    幂等：同一订单只保留一张结算单（取最早的一张，避免历史重复数据被放大）。
    已结算/归档/作废的单子不再改动金额与状态，避免覆盖人工结算结果。
    调用方负责 commit（或传 commit=True）。

    返回 (case, created)。
    """
    from sqlalchemy.exc import IntegrityError
    from models import Account, BusinessCase, Shipment

    case = BusinessCase.query.filter_by(order_id=order.id) \
        .order_by(BusinessCase.id.asc()).first()
    created = False
    if not case:
        # 单号冲突时用保存点重试，绝不把上层刚抢到的订单状态一起回滚掉
        for _attempt in range(5):
            candidate = BusinessCase(
                case_no=_next_doc_no(BusinessCase, 'case_no', f'BC{now_cn().strftime("%Y%m%d")}'),
                partner_org_id=order.customer_id,
                order_id=order.id,
                status='draft',
            )
            try:
                with db.session.begin_nested():
                    db.session.add(candidate)
                    db.session.flush()
                case = candidate
                created = True
                break
            except IntegrityError:
                continue
        if case is None:
            raise RuntimeError(f'订单 {order.order_no} 结算单号生成冲突')

    # 已人工结算的单子只补关联字段，不动金额与状态
    if case.status not in ('settled', 'archived', 'void'):
        case.total_amount = round(float(order.total_amount or 0), 2)
        if order.contract_id:
            case.contract_id = order.contract_id
        case.manager_id = order.owner_id or case.manager_id

    # 我方收付主体：默认取第一个启用的本公司账户（可手工改）
    if not case.our_entity_id:
        own = Account.query.filter(Account.kind == 'own', Account.status == 'active') \
            .order_by(Account.is_default.desc(), Account.id.asc()).first()
        if own:
            case.our_entity_id = own.id

    # 订单已经发货的，补挂已有物流单（兼容「先发货、后升级到本版本」的历史订单）
    shipment = Shipment.query.filter_by(order_id=order.id).first()
    if shipment:
        _sync_shipment_case(shipment)

    if commit:
        db.session.commit()
    return case, created


def _sync_order_fund_flow(payment, commit=False):
    """登记订单收款/退款时，自动同步一条资金流水并挂到结算单。

    这样「订单收了多少钱」与「资金结算里的资金流」是同一笔，不再两张皮。
    幂等：收款用 PAYMENT#<id>、退款用 REFUND#<id> 做 reference_no 去重。
    调用方负责 commit（或传 commit=True）。返回 FundFlow 或 None。
    """
    from sqlalchemy.exc import IntegrityError
    from models import FundFlow, BusinessCase

    if payment.direction not in ('in', 'out') or not payment.order_id:
        return None
    is_refund = payment.direction == 'out'
    marker = f'{"REFUND" if is_refund else "PAYMENT"}#{payment.id}'
    existing = FundFlow.query.filter(
        FundFlow.order_id == payment.order_id,
        FundFlow.reference_no.like(f'%{marker}%'),
    ).first()
    if existing:
        return existing

    case = BusinessCase.query.filter_by(order_id=payment.order_id) \
        .order_by(BusinessCase.id.asc()).first()
    if not case:
        return None

    customer = case.customer
    customer_name = (customer.company or customer.name) if customer else ''
    our_entity_name = case.our_entity.name if case.our_entity else ''
    flow_date = payment.paid_at.date() if payment.paid_at else None
    # 流水号唯一冲突时保存点重试，避免弄脏收付款事务
    flow = None
    for _attempt in range(5):
        candidate = FundFlow(
            flow_no=_next_doc_no(FundFlow, 'flow_no', f'FF{now_cn().strftime("%Y%m%d")}'),
            flow_date=flow_date,
            direction=payment.direction,
            amount=round(abs(float(payment.amount or 0)), 2),
            from_account_id=case.our_entity_id if is_refund else None,
            to_account_id=None if is_refund else case.our_entity_id,
            category='refund' if is_refund else 'sale',
            method=payment.method or 'transfer',
            customer_id=payment.customer_id,
            order_id=payment.order_id,
            contract_id=case.contract_id or payment.contract_id,
            case_id=case.id,
            reference_no=marker,
            note=(payment.note or '') + ('（订单退款自动同步）' if is_refund else '（订单收款自动同步）'),
            fund_type='refund' if is_refund else 'corporate_payment',
            payer_type='company' if is_refund else 'partner',
            payee_type='partner' if is_refund else 'company',
            payer_name=our_entity_name if is_refund else customer_name,
            payee_name=customer_name if is_refund else our_entity_name,
            manager_id=payment.order.owner_id if payment.order else None,
            reconciliation_status='unmatched',
            status='confirmed',
            created_by=payment.operator or '系统',
        )
        try:
            with db.session.begin_nested():
                db.session.add(candidate)
                db.session.flush()
            flow = candidate
            break
        except IntegrityError:
            continue
    if flow is None:
        return None

    try:
        from blueprints.funds import _refresh_case
        _refresh_case(case)
    except Exception:
        pass

    if commit:
        db.session.commit()
    return flow


# ========== API: 客户 ==========


def _apply_product_filters(query):
    """产品列表与产品统计共用的筛选条件"""
    search = request.args.get('search', '').strip()
    if search:
        like = f'%{search}%'
        query = query.filter(
            db.or_(
                Product.name.like(like),
                Product.sku.like(like),
                Product.brand.like(like),
                Product.category.like(like),
                Product.barcode.like(like),
            )
        )

    category = request.args.get('category', '')
    if category:
        query = query.filter(Product.category == category)

    status = request.args.get('status', '')
    if status:
        query = query.filter(Product.status == status)

    if request.args.get('low_stock') == 'true':
        query = query.filter(Product.stock <= Product.safety_stock, Product.safety_stock > 0)
    return query


def _apply_stock_movement(product, movement_type, quantity, unit_price=0, reason='',
                          operator='', reference_no='', batch_no=''):
    """应用库存变动（内部函数，不提交事务）。

    并发安全：出库/损耗使用「带库存下限条件的 UPDATE ... WHERE stock >= n」，
    条件不满足时更新 0 行，直接抛出 ValueError（由调用方转成 400 中文提示），
    因此不会出现两个请求同时把库存扣成负数（超卖）的情况。
    调用方负责 commit / rollback。
    """
    if quantity <= 0:
        raise ValueError('数量必须大于0')
    if movement_type not in ('in', 'out', 'adjust', 'loss'):
        raise ValueError(f'不支持的库存变动类型：{movement_type}')

    # 从库里重新取一次库存，避免使用 session 中的过期值
    before_stock = db.session.query(Product.stock).filter(Product.id == product.id).scalar()
    if before_stock is None:
        raise ValueError('商品不存在或已被删除')
    before_stock = int(before_stock or 0)

    unit_price = float(unit_price or 0)
    if unit_price == 0:
        unit_price = float(
            product.cost_price if movement_type in ('in', 'adjust', 'loss')
            else product.selling_price or 0
        )

    if movement_type == 'in':
        after_stock = before_stock + quantity
        db.session.query(Product).filter(Product.id == product.id).update({
            Product.stock: Product.stock + quantity,
            Product.updated_at: now_cn(),
        }, synchronize_session=False)
    elif movement_type == 'out':
        rows = db.session.query(Product).filter(
            Product.id == product.id, Product.stock >= quantity
        ).update({
            Product.stock: Product.stock - quantity,
            Product.shipped_quantity: Product.shipped_quantity + quantity,
            Product.shipped_amount: Product.shipped_amount + quantity * unit_price,
            Product.updated_at: now_cn(),
        }, synchronize_session=False)
        if rows == 0:
            raise ValueError(
                f'库存不足：商品「{product.name}」需要 {quantity} 件，当前可用 {before_stock} 件'
            )
        after_stock = before_stock - quantity
    elif movement_type == 'adjust':
        after_stock = quantity
        db.session.query(Product).filter(Product.id == product.id).update({
            Product.stock: quantity,
            Product.updated_at: now_cn(),
        }, synchronize_session=False)
    else:  # loss
        rows = db.session.query(Product).filter(
            Product.id == product.id, Product.stock >= quantity
        ).update({
            Product.stock: Product.stock - quantity,
            Product.updated_at: now_cn(),
        }, synchronize_session=False)
        if rows == 0:
            raise ValueError(
                f'损耗数量超出库存：商品「{product.name}」需要 {quantity} 件，当前可用 {before_stock} 件'
            )
        after_stock = before_stock - quantity

    total_amount = quantity * unit_price if movement_type != 'adjust' \
        else abs(after_stock - before_stock) * unit_price

    # 自动更新状态（读前先让 ORM 丢掉旧值，避免用过期库存写状态）
    db.session.expire(product, ['stock', 'shipped_quantity', 'shipped_amount', 'updated_at'])
    if after_stock == 0 and product.status == 'active':
        product.status = 'out_of_stock'
    elif after_stock > 0 and product.status == 'out_of_stock':
        product.status = 'active'

    movement = StockMovement(
        product_id=product.id,
        movement_type=movement_type,
        quantity=quantity,
        before_stock=before_stock,
        after_stock=after_stock,
        unit_price=unit_price,
        total_amount=total_amount,
        reason=reason,
        operator=operator,
        reference_no=reference_no,
        batch_no=batch_no,
    )
    db.session.add(movement)
    return movement


def _auto_create_contract_for_order(order):
    """订单完成时同步生成销售合同。

    幂等：订单已关联合同则直接返回；合同号冲突时用保存点重试，
    避免把刚抢到的订单状态（advance 的条件更新）一起回滚掉。
    """
    if order.contract_id:
        return Contract.query.get(order.contract_id)

    customer = order.customer
    if not customer:
        return None
    _party_b = _default_party_b()

    items = []
    for item in order.items:
        product = item.product
        items.append({
            'name': item.product_name or (product.name if product else ''),
            'spec': item.product_spec or (product.spec if product else '') or '',
            'unit': (product.unit if product else '') or '',
            'quantity': item.quantity,
            'price': round(float(item.unit_price or 0), 2),
            'subtotal': round(float(item.subtotal or 0), 2),
            'note': '',
        })

    start_date = (order.order_date or now_cn()).date()
    try:
        end_date = start_date.replace(year=start_date.year + 1)
    except ValueError:
        end_date = start_date.replace(year=start_date.year + 1, day=28)

    prefix = f'HT{now_cn().strftime("%Y%m%d")}'
    contract = None
    for _attempt in range(5):
        candidate = Contract(
            contract_no=_next_doc_no(Contract, 'contract_no', prefix),
            title=f'{customer.company or customer.name} 销售合同（{order.order_no}）',
            customer_id=order.customer_id,
            owner_id=order.owner_id or customer.owner_id,
            total_amount=round(float(order.total_amount or 0), 2),
            start_date=start_date,
            end_date=end_date,
            status='signed',
            signed_date=(order.completed_at or now_cn()).date(),
            party_a_company=customer.company or customer.name,
            party_a_phone=order.contact_phone or customer.phone or '',
            party_a_address=order.shipping_address or customer.address or '',
            party_a_tax_no=customer.tax_no or '',
            party_b_name=_party_b['name'],
            party_b_contact=_party_b['contact'],
            party_b_phone=_party_b['phone'],
            party_b_address=_party_b['address'],
            party_b_tax_no=_party_b['tax_no'],
            party_b_bank=_party_b['bank'],
            party_b_account=_party_b['account'],
            notes=f'订单 {order.order_no} 完成时自动生成',
        )
        candidate.items = items
        candidate.terms = _contract_terms_payload(None)
        try:
            with db.session.begin_nested():
                db.session.add(candidate)
                db.session.flush()
            contract = candidate
            break
        except IntegrityError:
            contract = None
            continue

    if contract is None:
        return None

    order.contract_id = contract.id
    return contract


def _gen_member_no():
    """生成会员卡号：HY + 年月日 + 4 位序号（取真实最大序号，删除中间卡号也不会撞号）"""
    prefix = f'HY{now_cn().strftime("%Y%m%d")}'
    return _next_doc_no(Member, 'member_no', prefix)


def _member_add_transaction(member, tx_type, amount, bonus=0.0, points_delta=0,
                            note=None, operator='系统', order=None):
    """更新会员余额/积分并写入流水（调用方负责 commit）。

    amount 为本金变动（正加负减），bonus 为充值时额外赠送的金额。
    """
    member.balance = round((member.balance or 0) + amount + bonus, 2)
    member.total_bonus = round((member.total_bonus or 0) + bonus, 2)
    member.points = max(0, (member.points or 0) + points_delta)
    tx = MemberTransaction(
        member_id=member.id,
        type=tx_type,
        amount=round(amount, 2),
        bonus=round(bonus, 2),
        balance_after=member.balance,
        points_delta=points_delta,
        points_after=member.points,
        order_id=order.id if order else None,
        order_no=order.order_no if order else None,
        note=note,
        operator=operator,
    )
    db.session.add(tx)
    return tx


def _award_order_points(order, member=None):
    """订单完成时按等级倍率发积分（幂等：同一订单只发一次）"""
    member = member or (order.customer.member_card if order.customer else None)
    if not member or member.status != 'active':
        return 0
    exists = MemberTransaction.query.filter_by(
        member_id=member.id, order_id=order.id, type='earn'
    ).first()
    if exists:
        return 0
    base = round((order.total_amount or 0) * MEMBER_POINTS_PER_YUAN)
    earn = int(base * member.points_rate)
    if earn <= 0:
        return 0
    _member_add_transaction(
        member, 'earn', 0, points_delta=earn,
        note=f'订单 {order.order_no} 采购返积分（{member.get_level_info()["name"]} ×{member.points_rate}）',
        operator='系统', order=order,
    )
    return earn


def _parse_amount(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount):
        return None
    return round(amount, 2)


def _csv_response(filename, headers, rows):
    """生成带 BOM 的 CSV 下载响应（Excel 直接双击不乱码）"""
    import csv
    import io

    def _safe(value):
        # 防止 CSV 公式注入：Excel 会把 = + - @ 开头的单元格当公式执行
        if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
            return "'" + value
        return value

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([_safe(c) for c in r])
    payload = '\ufeff' + buf.getvalue()
    return Response(
        payload,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


def _dt_text(value):
    return value.strftime('%Y-%m-%d %H:%M:%S') if value else ''


def _date_text(value):
    return value.strftime('%Y-%m-%d') if value else ''


def _account_sums(account_id):
    """返回 (流入合计, 流出合计)。"""
    def _sum(column):
        return float(db.session.query(
            db.func.coalesce(db.func.sum(FundFlow.amount), 0)
        ).filter(column == account_id).scalar() or 0)
    return _sum(FundFlow.to_account_id), _sum(FundFlow.from_account_id)


# ============================================================
# 操作记录：全站写操作自动留痕（由 app.py 的 after_request 调用）
# ============================================================

OPERATION_MODULE_LABELS = {
    'customers': '客户', 'companies': '公司', 'relationships': '客户关系',
    'tags': '标签', 'careers': '职业生涯', 'interactions': '互动记录',
    'customer-prices': '客户价格', 'shipments': '物流', 'products': '产品',
    'orders': '订单', 'cashier': '收银台', 'payments': '收款', 'contracts': '合同',
    'members': '会员', 'employees': '员工', 'approvals': '审批',
    'accounts': '资金账户', 'fund-flows': '资金流水', 'budgets': '预算',
    'partner-orgs': '合作组织', 'business-cases': '业务结算单',
    'invoices': '发票', 'advances': '垫付', 'goods-flows': '货物流',
    'funds': '资金账户',
    'expenses': '费用', 'plans': '经营计划', 'followups': '跟进',
    'import': '数据导入', 'data': '数据管理',
}

OPERATION_ACTION_LABELS = {
    'create': '新建', 'update': '更新', 'delete': '删除', 'advance': '推进',
    'cancel': '取消', 'ship': '发货', 'pay': '收付款', 'refund': '退款',
    'recharge': '充值', 'consume': '消费', 'adjust': '调整', 'recalc': '重算',
    'decide': '审批', 'checkout': '结算', 'movement': '库存变动',
    'batch_in': '批量入库', 'generate': '生成', 'upload': '上传附件',
    'event': '添加轨迹', 'import': '导入', 'save': '保存', 'set': '设置',
    'stage': '变更阶段', 'assign': '变更负责人', 'profile': '更新资料',
    'due_date': '修改账期', 'other': '操作',
}

_WRITE_METHOD_ACTIONS = {
    'POST': 'create', 'PUT': 'update', 'PATCH': 'update', 'DELETE': 'delete',
}

# 子资源路径（/api/orders/12/cancel）优先于请求方法判断动作
_SPECIAL_PATH_ACTIONS = {
    'advance': 'advance', 'cancel': 'cancel', 'ship': 'ship',
    'payments': 'pay', 'refunds': 'refund', 'recharge': 'recharge',
    'consume': 'consume', 'adjust': 'adjust', 'recalc': 'recalc',
    'decide': 'decide', 'checkout': 'checkout', 'movements': 'movement',
    'batch-in': 'batch_in', 'generate-order': 'generate',
    'attachments': 'upload', 'events': 'event', 'contract': 'generate',
    'stage': 'stage', 'manager': 'assign', 'profile': 'profile',
    'due-date': 'due_date',
}

# 路由函数名里的动词（按顺序匹配，如 create_order_refund 记为「退款」）
_ACTION_TOKEN_PRIORITY = [
    ('refund', 'refund'), ('cancel', 'cancel'), ('advance', 'advance'),
    ('ship', 'ship'), ('recharge', 'recharge'), ('consume', 'consume'),
    ('recalc', 'recalc'), ('decide', 'decide'), ('checkout', 'checkout'),
    ('import', 'import'), ('upload', 'upload'), ('generate', 'generate'),
    ('pay', 'pay'), ('adjust', 'adjust'), ('delete', 'delete'),
    ('remove', 'delete'), ('update', 'update'), ('edit', 'update'),
    ('save', 'save'), ('set', 'set'), ('create', 'create'), ('add', 'create'),
]


def _operation_meta(path, method, endpoint):
    """把请求路径 / 路由函数名解析成（模块、动作、实体 ID）。"""
    segments = [s for s in path.strip('/').split('/') if s]
    module = segments[1] if len(segments) > 1 else ''
    module_label = OPERATION_MODULE_LABELS.get(module, module or '系统')

    entity_id = None
    for seg in segments[2:]:
        if seg.isdigit():
            entity_id = int(seg)
            break

    action = ''
    tail = segments[-1] if len(segments) > 2 else ''
    if tail in _SPECIAL_PATH_ACTIONS:
        action = _SPECIAL_PATH_ACTIONS[tail]

    if not action:
        fn = (endpoint or '').rsplit('.', 1)[-1]
        tokens = set(fn.split('_'))
        for token, key in _ACTION_TOKEN_PRIORITY:
            if token in tokens:
                action = key
                break

    if not action:
        action = _WRITE_METHOD_ACTIONS.get(method, 'other')

    # 数据导入归类到对应业务模块，避免出现「数据导入 · 导入」这种重复表述
    if module == 'import':
        sub = segments[2] if len(segments) > 2 else ''
        module_label = {'customers': '客户', 'products': '产品'}.get(sub, '数据')
        action = 'import'

    return module, module_label, action, OPERATION_ACTION_LABELS.get(action, '操作'), entity_id


def _request_operator():
    """操作人：优先取登录账号姓名，其次请求体 operator / 请求头 X-Operator，默认「系统」。

    HTTP 头在 WSGI 层按 latin-1 解码，浏览器实际发送的是 UTF-8 字节，
    因此中文姓名会变成乱码，这里尝试按 latin-1 → UTF-8 还原。
    """
    name = (session.get('user_name') or '').strip()
    if name:
        return name[:100]
    data = request.get_json(silent=True)
    if isinstance(data, dict):
        op = str(data.get('operator') or '').strip()
        if op:
            return op[:100]
    op = (request.headers.get('X-Operator') or '').strip()
    if op:
        try:
            op = op.encode('latin-1').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        return op[:100]
    return '系统'


def _request_ip():
    forwarded = (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
    return (forwarded or request.remote_addr or '')[:60]


def _mask_sensitive(value):
    """日志脱敏：密码类字段一律不落库。"""
    if isinstance(value, dict):
        masked = {}
        for key, item in value.items():
            masked[key] = '******' if 'password' in str(key).lower() else _mask_sensitive(item)
        return masked
    if isinstance(value, list):
        return [_mask_sensitive(item) for item in value]
    return value


def _operation_payload():
    """请求内容摘要：JSON / 表单 / 上传文件名（不含文件内容），密码字段脱敏。"""
    try:
        if request.files:
            return {'files': [f.filename for f in request.files.values() if f and f.filename]}
        data = request.get_json(silent=True)
        if data is not None:
            return _mask_sensitive(data)
        if request.form:
            return _mask_sensitive({key: request.form.getlist(key) for key in request.form})
    except Exception:
        pass
    return None


def record_operation(response):
    """after_request 钩子：记录所有写接口调用，失败不影响正常响应。"""
    try:
        if not request.path.startswith('/api/'):
            return response
        if request.method not in _WRITE_METHOD_ACTIONS:
            return response
        # 登录 / 退出 / 修改密码属于账号操作，不写入业务操作记录
        if request.path.startswith('/api/auth/'):
            return response

        module, module_label, action, action_label, entity_id = _operation_meta(
            request.path, request.method, request.endpoint
        )
        # 新建类接口路径里没有 ID，从响应体补上新建记录的 ID
        if entity_id is None and response.is_json:
            try:
                resp_data = response.get_json(silent=True)
                if isinstance(resp_data, dict) and isinstance(resp_data.get('id'), int):
                    entity_id = resp_data['id']
            except Exception:
                pass

        summary = f'{module_label} · {action_label}'
        if entity_id:
            summary += f' #{entity_id}'

        status_code = response.status_code
        if status_code >= 400:
            summary = '失败：' + summary
        # 500 时业务事务可能已失败，先回滚让日志写入不被阻塞
        if status_code >= 500:
            try:
                db.session.rollback()
            except Exception:
                pass

        payload = _operation_payload()
        detail = ''
        if payload is not None:
            try:
                detail = json.dumps(payload, ensure_ascii=False, default=str)
            except Exception:
                detail = str(payload)

        db.session.add(OperationLog(
            operator=_request_operator(),
            module=module,
            module_label=module_label,
            action=action,
            action_label=action_label,
            method=request.method,
            path=request.path[:300],
            entity_id=entity_id,
            summary=summary[:300],
            detail=detail[:4000],
            ip=_request_ip(),
            status_code=status_code,
        ))
        db.session.commit()
    except Exception as exc:
        try:
            db.session.rollback()
        except Exception:
            pass
        print(f'[操作记录] 写入失败: {exc}')
    return response


def _account_balance(account):
    in_total, out_total = _account_sums(account.id)
    return float(account.opening_balance or 0) + in_total - out_total


def _norm_header(text):
    return (text or '').strip().lower().replace(' ', '').replace('_', '').replace('-', '')

MAX_IMPORT_ROWS = 60000


def _read_upload_xlsx(raw, sheet_hint=None):
    """读取 Excel：多工作表时默认取数据行最多的那张（库存导出常带透视表）"""
    import io

    try:
        import openpyxl
    except ImportError:
        return None, None, '服务器缺少 openpyxl，无法读取 Excel，请上传 CSV', {}

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:
        return None, None, '无法解析 Excel 文件，请确认是 .xlsx 格式', {}

    try:
        wanted = (sheet_hint or '').strip()
        if wanted:
            if wanted not in workbook.sheetnames:
                return None, None, f'找不到工作表「{wanted}」', {}
            worksheet = workbook[wanted]
        else:
            worksheet = max(workbook.worksheets, key=lambda s: s.max_row or 0)

        headers = None
        rows = []
        for values in worksheet.iter_rows(values_only=True):
            if headers is None:
                if not any(v not in (None, '') for v in values):
                    continue
                headers = [str(v).strip() if v not in (None, '') else f'列{i + 1}'
                           for i, v in enumerate(values)]
                continue
            if not any(v not in (None, '') for v in values):
                continue
            rows.append({headers[i]: values[i]
                         for i in range(min(len(headers), len(values)))})
            if len(rows) > MAX_IMPORT_ROWS:
                return None, None, f'单次最多导入 {MAX_IMPORT_ROWS} 行', {}
        if not headers:
            return None, None, 'Excel 没有表头', {}
        return headers, rows, None, {'sheet': worksheet.title}
    finally:
        workbook.close()


def _read_upload_table(upload, sheet_hint=None):
    """读取上传的 CSV / Excel，返回 (表头, 行字典, 错误, 附加信息)"""
    import csv
    import io

    raw = upload.read()
    if not raw:
        return None, None, '文件是空的', {}

    if (upload.filename or '').lower().endswith(('.xlsx', '.xlsm')):
        return _read_upload_xlsx(raw, sheet_hint)

    text = None
    for enc in ('utf-8-sig', 'utf-8', 'gbk', 'gb18030'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return None, None, '无法识别文件编码，请另存为 UTF-8 或 GBK 的 CSV', {}

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return None, None, 'CSV 没有表头', {}
    rows = list(reader)
    if len(rows) > MAX_IMPORT_ROWS:
        return None, None, f'单次最多导入 {MAX_IMPORT_ROWS} 行', {}
    return reader.fieldnames, rows, None, {'sheet': None}


def _map_headers(fieldnames, aliases):
    """把任意表头映射到标准字段名"""
    normalized = {canon: {_norm_header(x) for x in names} for canon, names in aliases.items()}
    mapping = {}
    for raw in fieldnames or []:
        h = _norm_header(raw)
        for canon, names in normalized.items():
            if h in names:
                mapping[raw] = canon
                break
    return mapping


def _cell(record, key):
    return str(record.get(key) or '').strip()


def _num(value, default=0.0):
    text = str(value or '').replace('¥', '').replace('￥', '').replace(',', '').strip()
    if not text:
        return default
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return round(number, 2)


def _parse_dt(value, default=None):
    """解析前端传来的时间字符串（YYYY-MM-DD 或 YYYY-MM-DDTHH:MM）"""
    if not value:
        return default
    text = str(value).strip().replace('Z', '')
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return default


def _recalc_order_received(order):
    """已收 = 收款合计 - 退款合计"""
    cash_in = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(Payment.order_id == order.id, Payment.direction != 'out').scalar() or 0.0
    cash_out = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(Payment.order_id == order.id, Payment.direction == 'out').scalar() or 0.0
    order.received_amount = round(float(cash_in) - float(cash_out), 2)
    return order.received_amount


def _credit_due_date(customer, base=None):
    """按会员等级账期计算应收到期日；无账期返回 None"""
    member = customer.member_card if customer else None
    if not member or member.status != 'active':
        return None
    days = int(member.get_level_info().get('payment_days') or 0)
    if days <= 0:
        return None
    return (base or now_cn()) + timedelta(days=days)


def _followup_summary():
    now = now_cn()
    today_end = datetime(now.year, now.month, now.day, 23, 59, 59)
    pending = FollowUp.query.filter(FollowUp.status == 'pending')
    return {
        'pending': pending.count(),
        'overdue': pending.filter(FollowUp.due_at.isnot(None), FollowUp.due_at < now).count(),
        'today': pending.filter(FollowUp.due_at.isnot(None), FollowUp.due_at <= today_end).count(),
    }


def _contract_upload_dir():
    path = os.path.join(current_app.config['DATA_DIR'], 'uploads', 'contracts')
    os.makedirs(path, exist_ok=True)
    return path


def _contract_payment_summary(contract):
    orders = contract.orders.all() if contract.orders else []
    total = round(sum(o.total_amount or 0 for o in orders), 2)
    received = round(sum(o.received_amount or 0 for o in orders), 2)
    contract_total = round(contract.total_amount or 0, 2)
    return {
        'order_count': len(orders),
        'order_total': total,
        'received': received,
        'receivable': round(total - received, 2),
        'contract_total': contract_total,
        'progress': round(received / contract_total * 100, 1) if contract_total > 0 else 0,
        'overdue': round(sum((o.total_amount or 0) - (o.received_amount or 0)
                             for o in orders if o.overdue_days > 0), 2),
    }

# ==========================================================
# ========== 团队 / 员工 / 薪酬 ============================
# ==========================================================


def _month_range(month_str):
    """'2026-11' -> (月初, 下月初, '2026-11')"""
    now = now_cn()
    y, m = now.year, now.month
    if month_str:
        try:
            y, m = [int(x) for x in str(month_str).split('-')[:2]]
        except (ValueError, TypeError):
            y, m = now.year, now.month
    if not (1 <= m <= 12):
        y, m = now.year, now.month
    start = datetime(y, m, 1)
    end = datetime(y + 1, 1, 1) if m == 12 else datetime(y, m + 1, 1)
    return start, end, f'{y}-{m:02d}'


def _employee_metrics(employee, start, end):
    """员工某月的业绩与提成"""
    customers = Customer.query.filter_by(owner_id=employee.id).count()
    orders = Order.query.filter(Order.owner_id == employee.id, Order.status != 'cancelled').all()

    signed = round(sum(
        (o.total_amount or 0) for o in orders
        if o.order_date and start <= o.order_date < end
    ), 2)

    receivable = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0) for o in orders
    ), 2)

    overdue = round(sum(
        (o.total_amount or 0) - (o.received_amount or 0) for o in orders if o.overdue_days > 0
    ), 2)

    received = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).join(Order, Payment.order_id == Order.id).filter(
        Order.owner_id == employee.id,
        Payment.direction != 'out',
        Payment.paid_at >= start,
        Payment.paid_at < end,
    ).scalar() or 0.0
    received = round(float(received), 2)

    commission = round(received * (employee.commission_rate or 0) / 100, 2)
    return {
        'employee_id': employee.id,
        'customer_count': customers,
        'order_count': len(orders),
        'signed_amount': signed,
        'received_amount': received,
        'receivable': receivable,
        'overdue': overdue,
        'commission': commission,
    }


def _month_bounds(month_str=None):
    now = now_cn()
    y, m = now.year, now.month
    if month_str:
        try:
            y, m = [int(x) for x in str(month_str).split('-')[:2]]
        except (ValueError, TypeError):
            y, m = now.year, now.month
    if not (1 <= m <= 12):
        y, m = now.year, now.month
    start = datetime(y, m, 1)
    end = datetime(y + 1, 1, 1) if m == 12 else datetime(y, m + 1, 1)
    return start, end, f'{y}-{m:02d}'


def _shift_month(month_str, delta):
    y, m = [int(x) for x in month_str.split('-')[:2]]
    m += delta
    while m > 12:
        m -= 12
        y += 1
    while m < 1:
        m += 12
        y -= 1
    return f'{y}-{m:02d}'


def _payroll_total(start, end):
    """区间内工资应发合计（底薪 + 提成 + 奖金）"""
    total = 0.0
    # start/end 都是月初，相差的月数即固定工资需要乘的倍数
    months = max(1, (end.year - start.year) * 12 + (end.month - start.month))
    for e in Employee.query.filter(Employee.status == 'active').all():
        # 入职前不计工资（按整月粗算，不按天折算）
        if e.hire_date and datetime.combine(e.hire_date, datetime.min.time()) >= end:
            continue
        m = _employee_metrics(e, start, end)
        total += ((e.base_salary or 0) + (e.bonus or 0)) * months + m['commission']
    return round(total, 2)


def _expense_summary(start, end):
    rows = Expense.query.filter(Expense.expense_date >= start, Expense.expense_date < end).all()
    total = 0.0
    by_cat = {}
    for r in rows:
        # 进货退货是冲减项，应按负数计入成本
        amount = -(r.amount or 0) if r.category == 'purchase_refund' else (r.amount or 0)
        total = round(total + amount, 2)
        by_cat.setdefault(r.category, 0)
        by_cat[r.category] = round(by_cat[r.category] + amount, 2)
    breakdown = []
    for c in EXPENSE_CATEGORIES:
        amt = by_cat.get(c['key'], 0)
        breakdown.append(dict(c, amount=amt))
    return rows, total, breakdown


def _revenue_between(start, end):
    value = db.session.query(
        db.func.coalesce(db.func.sum(Order.total_amount), 0.0)
    ).filter(
        Order.status != 'cancelled',
        Order.order_date >= start,
        Order.order_date < end,
    ).scalar() or 0.0
    return round(float(value), 2)


def _cash_in_between(start, end):
    """区间净流入：收款 - 退款"""
    cash_in = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(
        Payment.paid_at >= start, Payment.paid_at < end, Payment.direction != 'out'
    ).scalar() or 0.0
    cash_out = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(
        Payment.paid_at >= start, Payment.paid_at < end, Payment.direction == 'out'
    ).scalar() or 0.0
    return round(float(cash_in) - float(cash_out), 2)


def _period_bounds(period, key):
    """月 / 季 / 年 的起止时间与标准 key"""
    period = (period or 'month').lower()
    now = now_cn()

    if period == 'year':
        try:
            year = int(key) if (key and str(key).isdigit()) else now.year
        except (TypeError, ValueError):
            year = now.year
        year = min(9998, max(1, year))
        return datetime(year, 1, 1), datetime(year + 1, 1, 1), str(year)

    if period == 'quarter':
        text = (key or '').upper()
        if '-Q' in text:
            try:
                y_str, q_str = text.split('-Q')[:2]
                year, q = int(y_str), int(q_str)
            except (TypeError, ValueError):
                year, q = now.year, (now.month - 1) // 3 + 1
        else:
            year, q = now.year, (now.month - 1) // 3 + 1
        year = min(9998, max(1, year))
        q = min(4, max(1, q))
        start_month = (q - 1) * 3 + 1
        start = datetime(year, start_month, 1)
        end = datetime(year + 1, 1, 1) if start_month + 3 > 12 else datetime(year, start_month + 3, 1)
        return start, end, f'{year}-Q{q}'

    start, end, mkey = _month_bounds(key)
    return start, end, mkey


def _refunds_between(start, end):
    value = db.session.query(
        db.func.coalesce(db.func.sum(Payment.amount), 0.0)
    ).filter(
        Payment.direction == 'out',
        Payment.paid_at >= start,
        Payment.paid_at < end,
    ).scalar() or 0.0
    return round(float(value), 2)


def _budget_rows(month_key, start, end):
    """预算 vs 实际（含工资）"""
    saved = {b.category: (b.amount or 0) for b in Budget.query.filter_by(month=month_key).all()}
    rows, _, breakdown = _expense_summary(start, end)
    actual = {b['key']: b['amount'] for b in breakdown}
    payroll = _payroll_total(start, end)

    items = []
    for c in EXPENSE_CATEGORIES:
        if c['key'] == 'purchase_refund':
            continue
        budget = round(saved.get(c['key'], 0), 2)
        used = round(actual.get(c['key'], 0), 2)
        items.append(dict(c, budget=budget, actual=used,
                          over=bool(budget > 0 and used > budget),
                          percent=round(used / budget * 100) if budget > 0 else 0))
    items.append({
        'key': 'salary', 'label': '工资', 'icon': '👥', 'color': '#1B7F3B',
        'budget': round(saved.get('salary', 0), 2), 'actual': payroll,
        'over': bool(saved.get('salary', 0) > 0 and payroll > saved.get('salary', 0)),
        'percent': round(payroll / saved.get('salary', 1) * 100) if saved.get('salary', 0) > 0 else 0,
    })
    return items

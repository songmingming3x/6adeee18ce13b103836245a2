"""contracts 域接口蓝图（由 app.py 拆分而来）。"""
import os
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request, send_file
from sqlalchemy.exc import IntegrityError
from models import Contract, ContractAttachment, Customer, FundFlow, Order, OrderItem, Payment, Product, db, now_cn
from blueprints.common import CONTRACT_DISPUTE_OPTIONS, CONTRACT_TERMS_DEFAULTS, _cn_number, _contract_payment_summary, _contract_terms_payload, _contract_upload_dir, _credit_due_date, _default_party_b, _ensure_case_for_order, _next_doc_no, num_to_chinese

bp = Blueprint('contracts', __name__)

@bp.route('/api/contracts', methods=['GET'])
def list_contracts():
    """合同列表（分页+筛选）"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    keyword = request.args.get('keyword', '').strip()
    status = request.args.get('status', '').strip()
    customer_id = request.args.get('customer_id', type=int)

    query = Contract.query

    if keyword:
        query = query.filter(
            db.or_(
                Contract.contract_no.contains(keyword),
                Contract.title.contains(keyword),
            )
        )
    if status:
        query = query.filter(Contract.status == status)
    if customer_id:
        query = query.filter(Contract.customer_id == customer_id)

    query = query.order_by(Contract.created_at.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'contracts': [c.to_dict(include_items=False, include_customer=True) for c in pagination.items],
        'total': pagination.total,
        'page': page,
        'per_page': per_page,
        'pages': pagination.pages,
    })


@bp.route('/api/contracts/<int:contract_id>', methods=['GET'])
def get_contract(contract_id):
    """合同详情（含附件与回款进度）"""
    contract = Contract.query.get_or_404(contract_id)
    data = contract.to_dict(include_items=True, include_customer=True, include_orders=True)
    data['attachments'] = [a.to_dict() for a in
                           contract.attachments.order_by(ContractAttachment.id.desc()).all()]
    data['payment_summary'] = _contract_payment_summary(contract)
    return jsonify(data)


@bp.route('/api/contracts/defaults', methods=['GET'])
def contract_defaults():
    """新建合同时的默认值：乙方（供方）抬头、开户信息、条款文案。"""
    return jsonify({
        'party_b': _default_party_b(),
        'terms': CONTRACT_TERMS_DEFAULTS,
        'dispute_options': CONTRACT_DISPUTE_OPTIONS,
    })


@bp.route('/api/contracts', methods=['POST'])
def create_contract():
    """创建合同"""
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求数据不能为空'}), 400
    _party_b = _default_party_b()

    customer_id = data.get('customer_id')
    if not customer_id:
        return jsonify({'error': '请选择客户'}), 400

    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({'error': '客户不存在'}), 404

    title = data.get('title', '').strip()
    if not title:
        return jsonify({'error': '合同标题不能为空'}), 400

    # 生成合同编号：HT + 年月日 + 4位序号（唯一索引兜底，冲突重试）
    prefix = f'HT{now_cn().strftime("%Y%m%d")}'

    # 默认期限：一年（不依赖 python-dateutil，避免环境缺包时创建合同直接 500）
    start_str = data.get('start_date')
    if start_str:
        start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
    else:
        start_date = now_cn().date()

    end_str = data.get('end_date')
    if end_str:
        end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
    else:
        try:
            end_date = start_date.replace(year=start_date.year + 1)
        except ValueError:
            # 闰年 2 月 29 日 +1 年没有对应日期，退到 2 月 28 日
            end_date = start_date.replace(year=start_date.year + 1, day=28)

    # 商品明细
    items = data.get('items', [])
    total_amount = round(sum(float(i.get('subtotal', 0) or 0) for i in items), 2)

    contract = None
    for _attempt in range(5):
        contract = Contract(
            contract_no=_next_doc_no(Contract, 'contract_no', prefix),
            title=title,
            customer_id=customer_id,
            total_amount=total_amount,
            start_date=start_date,
            end_date=end_date,
            status=data.get('status', 'draft'),
            party_a_company=data.get('party_a_company') or customer.company or customer.name,
            party_a_phone=data.get('party_a_phone') or customer.phone or '',
            party_a_address=data.get('party_a_address') or customer.address or '',
            party_a_tax_no=data.get('party_a_tax_no', '') or '',
            party_b_name=data.get('party_b_name') or _party_b['name'],
            party_b_contact=data.get('party_b_contact') or _party_b['contact'],
            party_b_phone=data.get('party_b_phone') or _party_b['phone'],
            party_b_address=data.get('party_b_address') or _party_b['address'],
            party_b_tax_no=data.get('party_b_tax_no') or _party_b['tax_no'],
            party_b_bank=data.get('party_b_bank') or _party_b['bank'],
            party_b_account=data.get('party_b_account') or _party_b['account'],
            party_a_signatory=data.get('party_a_signatory', ''),
            party_b_signatory=data.get('party_b_signatory', ''),
            notes=data.get('notes', ''),
            owner_id=data.get('owner_id') or customer.owner_id,
        )
        contract.items = items
        contract.terms = _contract_terms_payload(data.get('terms'))

        # 签署日期
        signed_str = data.get('signed_date')
        if signed_str:
            contract.signed_date = datetime.strptime(signed_str, '%Y-%m-%d').date()

        db.session.add(contract)
        try:
            db.session.flush()
            break
        except IntegrityError:
            db.session.rollback()
            contract = None
    if contract is None:
        return jsonify({'error': '合同编号生成冲突，请重试'}), 500

    db.session.commit()

    return jsonify(contract.to_dict(include_items=True, include_customer=True)), 201


@bp.route('/api/contracts/<int:contract_id>', methods=['PUT'])
def update_contract(contract_id):
    """更新合同"""
    contract = Contract.query.get_or_404(contract_id)
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求数据不能为空'}), 400

    if 'title' in data:
        contract.title = data['title']
    if 'customer_id' in data:
        contract.customer_id = data['customer_id']
    if 'status' in data:
        contract.status = data['status']
    if 'start_date' in data and data['start_date']:
        contract.start_date = datetime.strptime(data['start_date'], '%Y-%m-%d').date()
    if 'end_date' in data and data['end_date']:
        contract.end_date = datetime.strptime(data['end_date'], '%Y-%m-%d').date()
    if 'signed_date' in data and data['signed_date']:
        contract.signed_date = datetime.strptime(data['signed_date'], '%Y-%m-%d').date()

    for field in ['party_a_company', 'party_a_phone', 'party_a_address', 'party_a_tax_no',
                  'party_b_name', 'party_b_contact', 'party_b_phone', 'party_b_address',
                  'party_b_tax_no', 'party_b_bank', 'party_b_account',
                  'party_a_signatory', 'party_b_signatory', 'notes']:
        if field in data:
            setattr(contract, field, data[field])

    if 'terms' in data:
        contract.terms = _contract_terms_payload(data['terms'])

    # 更新商品明细
    if 'items' in data:
        items = data['items']
        contract.items = items
        contract.total_amount = round(sum(float(i.get('subtotal', 0) or 0) for i in items), 2)

    db.session.commit()
    return jsonify(contract.to_dict(include_items=True, include_customer=True))


@bp.route('/api/contracts/<int:contract_id>', methods=['DELETE'])
def delete_contract(contract_id):
    """删除合同（已有收款记录时禁止删除，避免历史回款凭空消失）"""
    contract = Contract.query.get_or_404(contract_id)

    payment_count = Payment.query.filter_by(contract_id=contract_id).count()
    if payment_count:
        return jsonify({
            'error': f'该合同已有 {payment_count} 笔收款记录，无法删除；请先撤销收款或改为「已终止」'
        }), 400

    # 解除订单关联
    for order in contract.orders:
        order.contract_id = None
    # 资金流水保留金额，仅解除合同引用
    FundFlow.query.filter_by(contract_id=contract_id).update(
        {'contract_id': None}, synchronize_session=False
    )
    stored_names = [a.stored_name for a in contract.attachments.all()]
    db.session.delete(contract)
    db.session.commit()

    # 记录删除成功后再清理磁盘附件，避免 commit 失败导致文件丢失
    folder = _contract_upload_dir()
    for name in stored_names:
        try:
            path = os.path.join(folder, name)
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
    return jsonify({'message': '删除成功'})


@bp.route('/api/contracts/<int:contract_id>/export', methods=['GET'])
def export_contract(contract_id):
    """按「订购合同」模板导出 Word（九条条款 + 产品明细 + 双方落款）"""
    contract = Contract.query.get_or_404(contract_id)
    customer = contract.customer
    terms = contract.terms or {}

    from docx import Document
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml.ns import qn

    doc = Document()

    style = doc.styles['Normal']
    style.font.name = '宋体'
    style._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    style.font.size = Pt(11)

    def para(text='', bold=False, size=11, align=None, first_indent=False, after=4):
        p = doc.add_paragraph()
        if align is not None:
            p.alignment = align
        if first_indent:
            p.paragraph_format.first_line_indent = Pt(22)
        p.paragraph_format.space_after = Pt(after)
        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(size)
        run.font.name = '宋体'
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
        return p

    def clause(title, body):
        if not body:
            return
        para(title, bold=True, size=12, after=2)
        for line in str(body).split('\n'):
            if line.strip():
                para(line.strip(), first_indent=True, after=2)
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # ---------- 标题 ----------
    para(contract.title or '订 购 合 同', bold=True, size=20,
         align=WD_ALIGN_PARAGRAPH.CENTER, after=6)
    para(f'合同编号：{contract.contract_no}', size=10, align=WD_ALIGN_PARAGRAPH.RIGHT, after=12)

    # ---------- 双方 ----------
    party_a = contract.party_a_company or customer.company or customer.name or ''
    party_a_phone = contract.party_a_phone or customer.phone or ''
    party_a_addr = contract.party_a_address or customer.address or ''
    party_a_tax = contract.party_a_tax_no or ''

    para(f'甲方（需方）：{party_a}', bold=True, after=2)
    if party_a_phone:
        para(f'联系电话：{party_a_phone}', after=2)
    if party_a_addr:
        para(f'地址：{party_a_addr}', after=2)
    para(f'乙方（供方）：{contract.party_b_name or ""}', bold=True, after=2)
    if contract.party_b_phone:
        para(f'联系电话：{contract.party_b_phone}', after=2)
    if contract.party_b_address:
        para(f'地址：{contract.party_b_address}', after=2)

    para('经甲、乙双方友好协商，根据《中华人民共和国民法典》及相关法律法规的规定，同意按下列条款签订本合同，'
         '任何一方不能擅自违反合同条款，否则，违约方须赔偿对方一切有关之经济损失。',
         first_indent=True, after=10)

    # ---------- 一、订购产品 ----------
    para('一、订购产品：', bold=True, size=12, after=4)
    items = contract.items or []
    table = doc.add_table(rows=1, cols=6)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    headers = ['产品名称', '数量', '规格', '单价（元）', '金额（元）', '备注']
    for i, text in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ''
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
        run.font.size = Pt(10)

    for item in items:
        row = table.add_row().cells
        row[0].text = str(item.get('name', ''))
        row[1].text = str(item.get('quantity', ''))
        row[2].text = str(item.get('spec', '') or '')
        row[3].text = f"{float(item.get('price', 0) or 0):.2f}"
        row[4].text = f"{float(item.get('subtotal', 0) or 0):.2f}"
        row[5].text = str(item.get('note', '') or '')

    total_row = table.add_row().cells
    total_row[0].text = '总计金额'
    merged = total_row[1].merge(total_row[4])
    merged.text = f"大写：{num_to_chinese(contract.total_amount)}　小写：￥{contract.total_amount:.2f}"
    total_row[5].text = ''

    doc.add_paragraph()
    para(f'合计金额：人民币 {contract.total_amount:.2f} 元（大写：{num_to_chinese(contract.total_amount)}）',
         bold=True, after=10)

    # ---------- 二 ~ 七 ----------
    clause('二、质量标准：', terms.get('quality'))
    clause('三、交（提）货地点：', terms.get('delivery'))

    # 四、结算方式 + 收款账户 + 发票信息
    para('四、结算方式：', bold=True, size=12, after=2)
    if terms.get('settlement'):
        para(terms['settlement'], first_indent=True, after=4)
    if contract.party_b_name or contract.party_b_account:
        para('乙方收款账户：', after=2)
        para(f'公司名称：{contract.party_b_name or ""}', after=1)
        if contract.party_b_bank:
            para(f'开户银行：{contract.party_b_bank}', after=1)
        if contract.party_b_account:
            para(f'帐　　号：{contract.party_b_account}', after=1)
        if contract.party_b_tax_no:
            para(f'统一社会信用代码：{contract.party_b_tax_no}', after=6)
    if party_a or party_a_tax:
        para('甲方发票信息：', after=2)
        para(f'公司名称：{party_a}', after=1)
        if party_a_tax:
            para(f'统一社会信用代码：{party_a_tax}', after=6)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # 五、供货时间
    supply_days = terms.get('supply_days', 5)
    penalty_rate = terms.get('penalty_rate', 5)
    penalty_text = _cn_number(penalty_rate) if float(penalty_rate).is_integer() else penalty_rate
    clause('五、供货时间：',
           f'款到后 {supply_days} 日内将货物发出，到货时间以物流运输时间为准；'
           f'乙方逾期交货的，每逾期一天，应按合同总金额的万分之{penalty_text}向甲方支付违约金；'
           f'因物流运输导致的延期到货，乙方不承担违约责任。')

    if terms.get('guarantee'):
        para('六、' + terms['guarantee'], bold=True, size=12, after=8)

    dispute_text = {
        'negotiate': '双方协商解决或按相关合同法依法解决。',
        'litigation_a': '双方协商解决；协商不成的，任何一方均可向甲方所在地人民法院提起诉讼。',
        'litigation_b': '双方协商解决；协商不成的，任何一方均可向乙方所在地人民法院提起诉讼。',
        'arbitration': '双方协商解决；协商不成的，提交双方约定的仲裁委员会仲裁。',
    }.get(terms.get('dispute', 'negotiate'), '双方协商解决或按相关合同法依法解决。')
    para('七、解决合同纠纷的方式：' + dispute_text, bold=True, size=12, after=10)

    # ---------- 八、合同有效期 ----------
    para('八、合同有效期：', bold=True, size=12, after=2)
    start_str = contract.start_date.strftime('%Y年%m月%d日') if contract.start_date else ''
    end_str = contract.end_date.strftime('%Y年%m月%d日') if contract.end_date else ''
    para(f'本合同有效期自 {start_str} 至 {end_str} 止。', first_indent=True, after=10)

    # ---------- 九、生效条件 ----------
    para('九、合同生效条件', bold=True, size=12, after=2)
    for line in str(terms.get('effective') or '').split('\n'):
        if line.strip():
            para(line.strip(), first_indent=True, after=2)

    if contract.notes:
        doc.add_paragraph()
        para('补充说明：', bold=True, size=12, after=2)
        para(contract.notes, first_indent=True, after=6)

    # ---------- 落款 ----------
    doc.add_paragraph()
    sign_table = doc.add_table(rows=5, cols=2)
    sign_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    signed_str = contract.signed_date.strftime('%Y年%m月%d日') if contract.signed_date else ''

    rows = [
        ('甲方：（盖章）', '乙方：（盖章）'),
        (party_a, contract.party_b_name or ''),
        (f'代表人签字：{contract.party_a_signatory or ""}', f'代表人签字：{contract.party_b_signatory or ""}'),
        (f'电话：{party_a_phone}', f'电话：{contract.party_b_phone or ""}'),
        (f'日期：{signed_str}', f'日期：{signed_str}'),
    ]
    for r, (left, right) in enumerate(rows):
        sign_table.rows[r].cells[0].text = left
        sign_table.rows[r].cells[1].text = right

    import io

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    filename = f'{contract.contract_no}_{contract.title}.docx'
    return send_file(
        buffer,
        mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        as_attachment=True,
        download_name=filename,
    )


@bp.route('/api/contracts/expiring', methods=['GET'])
def expiring_contracts():
    """即将到期 / 已到期的合同（状态为已签署或执行中）"""
    days = request.args.get('days', 30, type=int)
    if days < 0:
        days = 30
    today = now_cn().date()
    deadline = today + timedelta(days=days)

    base = Contract.query.filter(
        Contract.status.in_(['signed', 'executing']),
        Contract.end_date.isnot(None),
    )
    expiring = base.filter(
        Contract.end_date >= today,
        Contract.end_date <= deadline,
    ).order_by(Contract.end_date.asc()).all()

    expired = base.filter(Contract.end_date < today) \
        .order_by(Contract.end_date.desc()).limit(20).all()

    def _brief(c):
        remain = (c.end_date - today).days
        data = c.to_dict(include_items=False, include_customer=True)
        data['days_left'] = remain
        return data

    return jsonify({
        'days': days,
        'today': today.isoformat(),
        'expiring': [_brief(c) for c in expiring],
        'expired': [_brief(c) for c in expired],
        'expiring_count': len(expiring),
        'expired_count': len(expired),
    })


@bp.route('/api/contracts/<int:contract_id>/generate-order', methods=['POST'])
def generate_order_from_contract(contract_id):
    """按合同商品明细一键生成订单（不扣库存，发货时才扣）"""
    contract = Contract.query.get_or_404(contract_id)

    if contract.status not in ('signed', 'executing'):
        return jsonify({'error': '只有「已签署」或「执行中」的合同才能生成订单，请先更新合同状态'}), 400

    items = contract.items or []
    if not items:
        return jsonify({'error': '合同没有商品明细，无法生成订单'}), 400

    data = request.get_json(silent=True) or {}
    resolved = []
    missing = []
    for item in items:
        product = None
        if item.get('product_id'):
            product = Product.query.get(item.get('product_id'))
        if not product and item.get('name'):
            product = Product.query.filter_by(name=item.get('name')).first()
        if not product:
            missing.append(item.get('name') or '未命名商品')
            continue

        quantity = int(item.get('quantity') or 1)
        if quantity <= 0:
            continue
        price = item.get('price')
        price = float(price) if price not in (None, '') else float(product.selling_price or 0)
        resolved.append((product, quantity, price))

    if missing:
        return jsonify({
            'error': '以下商品在商品库中找不到对应记录，请先在合同里重新选择商品：' + '、'.join(missing)
        }), 400
    if not resolved:
        return jsonify({'error': '合同商品明细为空或数量不合法'}), 400

    customer = contract.customer
    now = now_cn()
    prefix = f'ORD{now.strftime("%Y%m%d")}'
    last_order = Order.query.filter(Order.order_no.like(f'{prefix}%')) \
        .order_by(Order.order_no.desc()).first()
    try:
        seq = int(last_order.order_no[-4:]) + 1 if last_order else 1
    except (ValueError, IndexError):
        seq = 1
    order_no = f'{prefix}{seq:04d}'

    order = Order(
        order_no=order_no,
        customer_id=customer.id,
        contract_id=contract.id,
        contact_name=customer.name,
        contact_phone=customer.phone or '',
        shipping_address=data.get('shipping_address') or customer.address or '',
        status='pending',
        notes=(data.get('notes') or f'由合同 {contract.contract_no} 自动生成'),
        order_date=now,
        due_date=_credit_due_date(customer, now),
        owner_id=contract.owner_id or customer.owner_id,
    )
    db.session.add(order)
    db.session.flush()

    subtotal = 0.0
    for product, quantity, price in resolved:
        item_subtotal = round(price * quantity, 2)
        subtotal = round(subtotal + item_subtotal, 2)
        db.session.add(OrderItem(
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            product_sku=product.sku,
            product_spec=product.spec,
            quantity=quantity,
            unit_price=price,
            subtotal=item_subtotal,
        ))

    order.subtotal = subtotal
    order.discount = 0
    order.total_amount = subtotal

    # 合同状态推进到执行中
    contract.status = 'executing'
    contract.updated_at = now

    # 由合同生成的订单同样建结算单，合同流从一开始就挂上（幂等）
    try:
        _ensure_case_for_order(order)
    except Exception as exc:
        print(f'[四流] 合同订单 {order.order_no} 自动建结算单失败：{exc}')

    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'已生成订单 {order_no}，合同状态更新为「执行中」',
        'order': order.to_dict(include_items=True),
        'contract': contract.to_dict(include_items=False, include_customer=True),
    }), 201

# ==========================================================
# ========== API: 仪表盘 ====================================
# ==========================================================


@bp.route('/api/contracts/<int:contract_id>/attachments', methods=['GET'])
def list_contract_attachments(contract_id):
    Contract.query.get_or_404(contract_id)
    items = ContractAttachment.query.filter_by(contract_id=contract_id) \
        .order_by(ContractAttachment.id.desc()).all()
    return jsonify({'attachments': [a.to_dict() for a in items]})


@bp.route('/api/contracts/<int:contract_id>/attachments', methods=['POST'])
def upload_contract_attachment(contract_id):
    contract = Contract.query.get_or_404(contract_id)
    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify({'error': '请选择文件'}), 400

    filename = upload.filename
    ext = os.path.splitext(filename)[1].lower()
    allowed = {'.pdf', '.png', '.jpg', '.jpeg', '.doc', '.docx', '.xls', '.xlsx', '.zip'}
    if ext not in allowed:
        return jsonify({'error': f'不支持的文件类型 {ext}（支持 PDF/图片/Office/zip）'}), 400

    upload.seek(0, os.SEEK_END)
    size = upload.tell()
    upload.seek(0)
    if size > 20 * 1024 * 1024:
        return jsonify({'error': '文件超过 20MB'}), 400

    import uuid
    stored_name = f"{uuid.uuid4().hex}{ext}"
    upload.save(os.path.join(_contract_upload_dir(), stored_name))

    attachment = ContractAttachment(
        contract_id=contract.id,
        filename=filename,
        stored_name=stored_name,
        size=size,
        content_type=upload.content_type,
    )
    db.session.add(attachment)
    db.session.commit()
    return jsonify(attachment.to_dict()), 201


@bp.route('/api/contracts/attachments/<int:attachment_id>/download', methods=['GET'])
def download_contract_attachment(attachment_id):
    attachment = ContractAttachment.query.get_or_404(attachment_id)
    path = os.path.join(_contract_upload_dir(), attachment.stored_name)
    if not os.path.exists(path):
        return jsonify({'error': '文件已丢失'}), 404
    return send_file(path, as_attachment=True, download_name=attachment.filename or 'attachment')


@bp.route('/api/contracts/attachments/<int:attachment_id>', methods=['DELETE'])
def delete_contract_attachment(attachment_id):
    attachment = ContractAttachment.query.get_or_404(attachment_id)
    path = os.path.join(_contract_upload_dir(), attachment.stored_name)
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    db.session.delete(attachment)
    db.session.commit()
    return jsonify({'message': '附件已删除'})

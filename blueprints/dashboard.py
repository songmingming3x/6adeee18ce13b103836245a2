"""dashboard 域接口蓝图（由 app.py 拆分而来）。"""
import os
from datetime import datetime, timedelta
from flask import Blueprint, after_this_request, jsonify, request, send_file
from models import Contract, Customer, Expense, FOLLOWUP_STATUS, FUND_CATEGORIES, FUND_DIRECTIONS, FUND_METHODS, FollowUp, FundFlow, Interaction, Member, MemberTransaction, ORDER_STATUS, Order, Product, Shipment, Tag, db, from_timestamp_cn, now_cn
from blueprints.common import SALES_STAGES, _budget_rows, _cell, _csv_response, _date_text, _dt_text, _followup_summary, _map_headers, _month_bounds, _num, _parse_dt, _read_upload_table

bp = Blueprint('dashboard', __name__)

@bp.route('/api/dashboard/summary', methods=['GET'])
def dashboard_summary():
    """首页总览：客户 / 营收 / 订单 / 合同 / 物流 / 会员 / 待跟进 / 最近动态"""
    now = now_cn()
    today = now.date()
    month_start = datetime(now.year, now.month, 1)

    # ----- 客户 -----
    customer_total = Customer.query.count()
    customer_active = Customer.query.filter(Customer.status == 'active').count()
    customer_new_month = Customer.query.filter(Customer.created_at >= month_start).count()

    stage_map = {s['key']: s for s in SALES_STAGES}
    by_stage = []
    for key, info in stage_map.items():
        count = Customer.query.filter(Customer.sales_stage == key).count()
        by_stage.append({
            'key': key,
            'label': info['label'],
            'color': info['color'],
            'icon': info['icon'],
            'count': count,
        })

    # ----- 营收（排除已取消订单）-----
    valid_orders = Order.query.filter(Order.status != 'cancelled')
    revenue_total = db.session.query(
        db.func.coalesce(db.func.sum(Order.total_amount), 0.0)
    ).filter(Order.status != 'cancelled').scalar() or 0.0
    revenue_month = db.session.query(
        db.func.coalesce(db.func.sum(Order.total_amount), 0.0)
    ).filter(Order.status != 'cancelled', Order.order_date >= month_start).scalar() or 0.0

    # 近 6 个月趋势
    trend = []
    cursor_year, cursor_month = now.year, now.month
    for _ in range(6):
        start = datetime(cursor_year, cursor_month, 1)
        if cursor_month == 12:
            end = datetime(cursor_year + 1, 1, 1)
        else:
            end = datetime(cursor_year, cursor_month + 1, 1)
        amount = db.session.query(
            db.func.coalesce(db.func.sum(Order.total_amount), 0.0)
        ).filter(
            Order.status != 'cancelled',
            Order.order_date >= start,
            Order.order_date < end,
        ).scalar() or 0.0
        trend.append({'label': f'{start.month}月', 'key': start.strftime('%Y-%m'), 'amount': round(amount, 2)})
        cursor_month -= 1
        if cursor_month == 0:
            cursor_month = 12
            cursor_year -= 1
    trend.reverse()

    # ----- 订单 -----
    order_total = Order.query.count()
    order_pending = Order.query.filter(Order.status.in_(['pending', 'confirmed'])).count()
    order_today = Order.query.filter(Order.order_date >= datetime.combine(today, datetime.min.time())).count()
    order_month = Order.query.filter(Order.order_date >= month_start).count()

    # ----- 合同 -----
    contract_total = Contract.query.count()
    contract_active = Contract.query.filter(Contract.status.in_(['signed', 'executing'])).count()
    expire_deadline = today + timedelta(days=30)
    expiring = Contract.query.filter(
        Contract.status.in_(['signed', 'executing']),
        Contract.end_date.isnot(None),
        Contract.end_date >= today,
        Contract.end_date <= expire_deadline,
    ).order_by(Contract.end_date.asc()).all()

    # ----- 物流 -----
    shipment_in_transit = Shipment.query.filter(
        Shipment.status.in_(['pending', 'picked', 'shipped', 'in_transit', 'out_for_delivery'])
    ).count()
    shipment_exception = Shipment.query.filter(Shipment.status.in_(['exception', 'returned'])).count()

    # ----- 会员 -----
    member_total = Member.query.count()
    member_balance = db.session.query(
        db.func.coalesce(db.func.sum(Member.balance), 0.0)).scalar() or 0.0
    member_month_recharge = db.session.query(
        db.func.coalesce(db.func.sum(MemberTransaction.amount), 0.0)
    ).filter(
        MemberTransaction.type == 'recharge',
        MemberTransaction.created_at >= month_start,
    ).scalar() or 0.0

    # ----- 待跟进：销售阶段未成交且超过 14 天没互动 -----
    followup_deadline = now - timedelta(days=14)
    followups = []
    candidates = Customer.query.filter(
        Customer.sales_stage.in_(['lead', 'interest', 'proposal', 'quotation']),
        Customer.status == 'active',
    ).all()
    for c in candidates:
        last = c.interactions.order_by(Interaction.interaction_date.desc()).first()
        last_time = last.interaction_date if last else None
        if last_time is None or last_time < followup_deadline:
            days_since = (now - last_time).days if last_time else None
            followups.append({
                'id': c.id,
                'name': c.name,
                'company': c.company,
                'stage': stage_map.get(c.sales_stage, {}).get('label', c.sales_stage),
                'stage_color': stage_map.get(c.sales_stage, {}).get('color', '#5B6470'),
                'estimated_value': c.estimated_value or 0,
                'last_contact': last_time.isoformat() if last_time else None,
                'days_since': days_since,
            })
    # 按“越久没联系越靠前”，从未联系过的排最前
    followups.sort(key=lambda x: (x['days_since'] if x['days_since'] is not None else 9999), reverse=True)

    # ----- 最近动态（订单 / 合同 / 互动 混合）-----
    activity = []
    for o in Order.query.order_by(Order.created_at.desc()).limit(5).all():
        activity.append({
            'type': 'order',
            'icon': '🧾',
            'color': '#0071A8',
            'title': f'新订单 {o.order_no} · ¥{o.total_amount or 0:.2f}',
            'subtitle': o.customer.name if o.customer else '',
            'time': o.created_at.isoformat() if o.created_at else None,
            'link': f'/orders/{o.id}',
        })
    for c in Contract.query.order_by(Contract.created_at.desc()).limit(5).all():
        activity.append({
            'type': 'contract',
            'icon': '📄',
            'color': '#7B3FA0',
            'title': f'合同 {c.contract_no}',
            'subtitle': c.title,
            'time': c.created_at.isoformat() if c.created_at else None,
            'link': f'/contracts/{c.id}',
        })
    for i in Interaction.query.order_by(Interaction.created_at.desc()).limit(5).all():
        activity.append({
            'type': 'interaction',
            'icon': '💬',
            'color': '#1B7F3B',
            'title': f'跟进记录：{i.title or "互动"}',
            'subtitle': i.customer.name if i.customer else '',
            'time': i.created_at.isoformat() if i.created_at else None,
            'link': f'/customers/{i.customer_id}',
        })
    activity.sort(key=lambda x: x['time'] or '', reverse=True)

    return jsonify({
        'customers': {
            'total': customer_total,
            'active': customer_active,
            'new_this_month': customer_new_month,
            'by_stage': by_stage,
        },
        'revenue': {
            'total': round(revenue_total, 2),
            'this_month': round(revenue_month, 2),
            'trend': trend,
        },
        'orders': {
            'total': order_total,
            'pending': order_pending,
            'today': order_today,
            'this_month': order_month,
            'valid_total': valid_orders.count(),
        },
        'contracts': {
            'total': contract_total,
            'active': contract_active,
            'expiring_count': len(expiring),
            'expiring': [
                {
                    'id': c.id,
                    'contract_no': c.contract_no,
                    'title': c.title,
                    'customer_name': c.customer.name if c.customer else '',
                    'end_date': c.end_date.isoformat() if c.end_date else None,
                    'days_left': (c.end_date - today).days,
                    'total_amount': c.total_amount or 0,
                } for c in expiring[:5]
            ],
        },
        'shipments': {
            'in_transit': shipment_in_transit,
            'exception': shipment_exception,
        },
        'members': {
            'total': member_total,
            'balance_total': round(member_balance, 2),
            'month_recharge': round(member_month_recharge, 2),
        },
        'followups': followups[:6],
        'followup_total': len(followups),
        'activity': activity[:8],
    })

# ==========================================================
# ========== 数据备份 / 导出 / 导入 ========================
# ==========================================================


@bp.route('/api/data/overview', methods=['GET'])
def data_overview():
    """数据概览：各表条数 + 数据库文件大小"""
    db_path = db.engine.url.database
    size = os.path.getsize(db_path) if db_path and os.path.exists(db_path) else 0
    updated = from_timestamp_cn(os.path.getmtime(db_path)) if size else None
    return jsonify({
        'counts': {
            'customers': Customer.query.count(),
            'products': Product.query.count(),
            'orders': Order.query.count(),
            'contracts': Contract.query.count(),
            'shipments': Shipment.query.count(),
            'members': Member.query.count(),
            'tags': Tag.query.count(),
        },
        'db_size': size,
        'db_size_text': f'{size / 1024 / 1024:.2f} MB',
        'db_updated_at': _dt_text(updated),
        'db_path': db_path,
    })

# ==========================================================
# 资金账户 / 往来流水
# ==========================================================


@bp.route('/api/export/fund-flows.csv', methods=['GET'])
def export_fund_flows_csv():
    direction_map = {d['key']: d['label'] for d in FUND_DIRECTIONS}
    flows = FundFlow.query.order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()).limit(5000).all()
    headers = ['流水号', '日期', '类型', '金额', '转出账户', '转入账户', '分类', '方式', '关联客户', '对方单号', '备注']
    rows = [[f.flow_no,
             f.flow_date.isoformat() if f.flow_date else '',
             direction_map.get(f.direction, f.direction),
             round(float(f.amount or 0), 2),
             f.from_account.name if f.from_account else '',
             f.to_account.name if f.to_account else '',
             next((c['label'] for c in FUND_CATEGORIES if c['key'] == f.category), f.category),
             next((m['label'] for m in FUND_METHODS if m['key'] == f.method), f.method),
             f.customer.name if f.customer else '',
             f.reference_no or '',
             f.note or ''] for f in flows]
    return _csv_response(f'fund-flows-{datetime.now().strftime("%Y%m%d")}.csv', headers, rows)

# ==========================================================
# 客户专属价
# ==========================================================


@bp.route('/api/backup/db', methods=['GET'])
def backup_database():
    """在线备份 SQLite：用 sqlite3 backup API 生成一致性快照再下载"""
    import sqlite3
    import tempfile

    src_path = db.engine.url.database
    if not src_path or not os.path.exists(src_path):
        return jsonify({'error': '数据库文件不存在'}), 404

    fd, tmp_path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    try:
        src = sqlite3.connect(src_path)
        dst = sqlite3.connect(tmp_path)
        src.backup(dst)
        dst.close()
        src.close()
    except Exception as e:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return jsonify({'error': f'备份失败：{e}'}), 500

    @after_this_request
    def _cleanup(response):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return response

    name = f"crm-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    return send_file(tmp_path, as_attachment=True, download_name=name,
                     mimetype='application/octet-stream')


@bp.route('/api/export/customers.csv', methods=['GET'])
def export_customers_csv():
    stage_map = {s['key']: s['label'] for s in SALES_STAGES}
    status_map = {'active': '活跃', 'potential': '潜在', 'inactive': '不活跃'}
    headers = ['客户ID', '姓名', '公司', '统一社会信用代码', '职位', '电话', '邮箱', '地址', '网站',
               '状态', '销售阶段', '预计金额', '部门', '标签',
               '会员等级', '会员余额', '会员积分', '创建时间']
    rows = []
    for c in Customer.query.order_by(Customer.id.asc()).all():
        m = c.member_card
        rows.append([
            c.id, c.name, c.company or '', c.tax_no or '', c.title or '', c.phone or '', c.email or '',
            c.address or '', c.website or '',
            status_map.get(c.status, c.status or ''),
            stage_map.get(c.sales_stage, c.sales_stage or ''),
            round(c.estimated_value or 0, 2),
            c.department or '',
            '、'.join(t.name for t in c.tags),
            m.get_level_info()['name'] if m else '',
            round(m.balance or 0, 2) if m else '',
            m.points if m else '',
            _dt_text(c.created_at),
        ])
    return _csv_response(f'customers-{datetime.now().strftime("%Y%m%d")}.csv', headers, rows)


@bp.route('/api/export/orders.csv', methods=['GET'])
def export_orders_csv():
    status_map = {s['key']: s['label'] for s in ORDER_STATUS}
    pay_map = {'cash': '现金', 'wechat': '微信', 'alipay': '支付宝', 'card': '刷卡', 'member': '会员余额'}
    headers = ['订单号', '客户', '下单时间', '状态', '商品件数', '小计', '优惠', '运费',
               '实收金额', '支付方式', '会员余额抵扣', '备注']
    rows = []
    for o in Order.query.order_by(Order.id.asc()).all():
        rows.append([
            o.order_no,
            o.customer.name if o.customer else (o.contact_name or ''),
            _dt_text(o.order_date),
            status_map.get(o.status, o.status or ''),
            o.item_count,
            round(o.subtotal or 0, 2),
            round(o.discount or 0, 2),
            round(o.shipping_fee or 0, 2),
            round(o.total_amount or 0, 2),
            pay_map.get(o.pay_method or 'cash', o.pay_method or ''),
            round(o.member_paid or 0, 2),
            (o.notes or '').replace('\n', ' '),
        ])
    return _csv_response(f'orders-{datetime.now().strftime("%Y%m%d")}.csv', headers, rows)


@bp.route('/api/export/products.csv', methods=['GET'])
def export_products_csv():
    status_map = {'active': '在售', 'out_of_stock': '缺货', 'discontinued': '停产'}
    headers = ['SKU', '名称', '分类', '品牌', '规格', '单位', '成本价', '售价',
               '库存', '安全库存', '状态', '累计出货量', '累计出货金额']
    rows = []
    for p in Product.query.order_by(Product.id.asc()).all():
        rows.append([
            p.sku, p.name, p.category or '', p.brand or '', p.spec or '', p.unit or '',
            round(p.cost_price or 0, 2), round(p.selling_price or 0, 2),
            p.stock or 0, p.safety_stock or 0,
            status_map.get(p.status, p.status or ''),
            p.shipped_quantity or 0, round(p.shipped_amount or 0, 2),
        ])
    return _csv_response(f'products-{datetime.now().strftime("%Y%m%d")}.csv', headers, rows)


@bp.route('/api/export/members.csv', methods=['GET'])
def export_members_csv():
    headers = ['会员卡号', '客户', '电话', '公司', '等级', '余额', '累计充值',
               '累计赠送', '累计消费', '积分', '状态', '开卡时间', '有效期']
    rows = []
    for m in Member.query.order_by(Member.id.asc()).all():
        cust = m.customer
        rows.append([
            m.member_no,
            cust.name if cust else '',
            cust.phone if cust else '',
            cust.company if cust else '',
            m.get_level_info()['name'],
            round(m.balance or 0, 2),
            round(m.total_recharge or 0, 2),
            round(m.total_bonus or 0, 2),
            round(m.total_consumed or 0, 2),
            m.points or 0,
            m.get_status_info()['label'],
            _dt_text(m.joined_at),
            _date_text(m.expires_at),
        ])
    return _csv_response(f'members-{datetime.now().strftime("%Y%m%d")}.csv', headers, rows)

# 产品模板列与库存导出表（download 工作表）保持一致，导入时按列名自动映射
PRODUCT_TEMPLATE_HEADERS = [
    '实体仓编码', '店仓编码', '店仓名称', '品名', '大类', '款号.中类', '款号.小类',
    '条码', '款号', '款色', '性别', '颜色', '色号', '尺寸', '尺寸名', '吊牌价',
    '年份', '款号.季节', '款号.品牌', '库存数量', '可配数量',
]
PRODUCT_TEMPLATE_SAMPLE = [
    'A', 'A-SHARE', '伯希和总仓-共享', '女款长袖T恤', '服装', '长T恤', '立领长T',
    '12431538682405', '124315386', '124315386824', '女', '暖日白', '824', '05', 'XL', 330,
    '2024', '秋', 'PELLIOT伯希和', 158, 149,
]


@bp.route('/api/export/template/<kind>.csv', methods=['GET'])
def export_import_template(kind):
    """下载导入模板（表头 + 一行示例）"""
    if kind == 'customers':
        headers = ['姓名', '公司', '统一社会信用代码', '职位', '电话', '邮箱', '地址', '网站',
                   '状态', '销售阶段', '预计金额', '部门', '标签', '备注']
        sample = ['张三', '示例科技有限公司', '91310000MA1FL0000X', '采购经理', '13800000000',
                  'zhangsan@example.com', '上海市浦东新区', 'https://example.com',
                  '活跃', '意向', 50000, '采购部', '重要客户、待跟进', '通过展会认识']
        return _csv_response('customers-template.csv', headers, [sample])
    if kind == 'products':
        return _csv_response('products-template.csv', PRODUCT_TEMPLATE_HEADERS,
                             [PRODUCT_TEMPLATE_SAMPLE])
    return jsonify({'error': '未知模板类型'}), 404


@bp.route('/api/export/template/<kind>.xlsx', methods=['GET'])
def export_import_template_xlsx(kind):
    """下载 Excel 导入模板（产品模板与库存导出表列一致）"""
    import io

    if kind != 'products':
        return jsonify({'error': '该类型暂只支持 CSV 模板'}), 404

    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment
    except ImportError:
        return jsonify({'error': '服务器缺少 openpyxl，无法生成 Excel 模板'}), 500

    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = '产品导入'
    worksheet.append(PRODUCT_TEMPLATE_HEADERS)
    worksheet.append(PRODUCT_TEMPLATE_SAMPLE)

    for cell in worksheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal='center')
    worksheet.freeze_panes = 'A2'
    for idx, header in enumerate(PRODUCT_TEMPLATE_HEADERS, start=1):
        worksheet.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = 14

    buf = io.BytesIO()
    workbook.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='products-template.xlsx',
    )

# ---------- 导入 ----------


@bp.route('/api/import/customers', methods=['POST'])
def import_customers_csv():
    upload = request.files.get('file')
    if not upload:
        return jsonify({'error': '请上传 CSV 或 Excel 文件'}), 400

    fieldnames, rows, err, _info = _read_upload_table(upload, request.form.get('sheet'))
    if err:
        return jsonify({'error': err}), 400

    aliases = {
        'name': ['姓名', '客户姓名', '客户', 'name'],
        'company': ['公司', '公司名称', 'company'],
        'tax_no': ['统一社会信用代码', '信用代码', '税号', '公司税号', '纳税人识别号', 'taxno', 'tax_id'],
        'title': ['职位', 'title'],
        'phone': ['电话', '手机', '手机号', '联系电话', 'phone'],
        'email': ['邮箱', 'email'],
        'address': ['地址', 'address'],
        'website': ['网站', '网址', 'website'],
        'status': ['状态', 'status'],
        'sales_stage': ['销售阶段', '阶段', 'salesstage', 'stage'],
        'estimated_value': ['预计金额', '预计成交金额', 'estimatedvalue', 'value'],
        'department': ['部门', 'department'],
        'tags': ['标签', 'tags'],
        'notes': ['备注', 'notes'],
    }
    mapping = _map_headers(fieldnames, aliases)
    if 'name' not in mapping.values():
        return jsonify({'error': 'CSV 里找不到「姓名」列，请用模板表头'}), 400

    status_map = {'活跃': 'active', '潜在': 'potential', '不活跃': 'inactive'}
    stage_map = {s['label']: s['key'] for s in SALES_STAGES}
    stage_keys = {s['key'] for s in SALES_STAGES}
    tag_colors = ['#1B7F3B', '#0071A8', '#C8102E', '#8A6D00', '#7B3FA0', '#B25000']

    created = skipped = updated = 0
    errors = []
    for idx, row in enumerate(rows, start=2):
        record = {canon: row.get(raw) for raw, canon in mapping.items()}
        name = _cell(record, 'name')
        if not name:
            errors.append({'row': idx, 'message': '姓名为空'})
            continue

        phone = _cell(record, 'phone')
        exists = Customer.query.filter(Customer.name == name)
        if phone:
            exists = exists.filter(Customer.phone == phone)
        existing = exists.first()
        if existing:
            # 已存在：只在库里的税号为空、而 CSV 里有时补全，方便批量补税号
            row_tax = _cell(record, 'tax_no')
            if row_tax and not (existing.tax_no or '').strip():
                existing.tax_no = row_tax
                updated += 1
            else:
                skipped += 1
            continue

        value = _num(_cell(record, 'estimated_value'), 0)
        if value is None:
            errors.append({'row': idx, 'message': f'预计金额「{_cell(record, "estimated_value")}」不是数字'})
            continue

        status = _cell(record, 'status')
        status = status_map.get(status, status if status in status_map.values() else 'active')

        stage = _cell(record, 'sales_stage')
        stage = stage_map.get(stage, stage if stage in stage_keys else 'lead')

        customer = Customer(
            name=name,
            company=_cell(record, 'company') or None,
            tax_no=_cell(record, 'tax_no') or '',
            title=_cell(record, 'title') or None,
            phone=phone or None,
            email=_cell(record, 'email') or None,
            address=_cell(record, 'address') or None,
            website=_cell(record, 'website') or None,
            notes=_cell(record, 'notes') or None,
            status=status,
            sales_stage=stage,
            estimated_value=value,
            department=_cell(record, 'department') or None,
        )
        db.session.add(customer)
        db.session.flush()

        tag_text = _cell(record, 'tags')
        if tag_text:
            for raw_tag in tag_text.replace('，', '、').replace(',', '、').replace(';', '、').split('、'):
                tag_name = raw_tag.strip()
                if not tag_name:
                    continue
                tag = Tag.query.filter_by(name=tag_name).first()
                if not tag:
                    tag = Tag(name=tag_name, color=tag_colors[len(tag_name) % len(tag_colors)])
                    db.session.add(tag)
                    db.session.flush()
                if tag not in customer.tags:
                    customer.tags.append(tag)

        created += 1

    db.session.commit()
    return jsonify({
        'created': created,
        'updated': updated,
        'skipped': skipped,
        'total': len(rows),
        'errors': errors[:50],
        'error_count': len(errors),
        'message': f'导入完成：新增 {created} 条，补全信用代码 {updated} 条，跳过重复 {skipped} 条，失败 {len(errors)} 条',
    })


@bp.route('/api/import/products', methods=['POST'])
def import_products_csv():
    import time

    started = time.perf_counter()
    upload = request.files.get('file')
    if not upload:
        return jsonify({'error': '请上传 CSV 或 Excel 文件'}), 400

    fieldnames, rows, err, info = _read_upload_table(upload, request.form.get('sheet'))
    if err:
        return jsonify({'error': err}), 400

    # 兼容旧模板列名，同时支持库存导出表（条码/品名/大类/库存数量…）
    aliases = {
        'sku': ['sku', '条码', '条形码', 'barcode', '编码', '产品编码', '产品编号', '货号'],
        'name': ['名称', '产品名称', '品名', 'name'],
        'category': ['分类', '大类', 'category'],
        'brand': ['品牌', '款号.品牌', '款号品牌', 'brand'],
        'style_no': ['款号', '型号', 'style'],
        'style_color': ['款色', '款号.款色'],
        'sub_category': ['中类', '款号.中类'],
        'sub_type': ['小类', '款号.小类'],
        'spec': ['规格', 'spec'],
        'size_name': ['尺寸名', '尺码', 'size'],
        'color': ['颜色', 'color'],
        'gender': ['性别', 'gender'],
        'year': ['年份', 'year'],
        'season': ['季节', '款号.季节', 'season'],
        'warehouse': ['店仓名称', '仓库', 'warehouse', '实体仓编码', '店仓编码'],
        'cost_price': ['成本价', 'costprice', 'cost'],
        'selling_price': ['售价', '销售价', '吊牌价', '定价', 'sellingprice', 'price', 'listprice'],
        'stock': ['库存', '库存数量', 'stock'],
        'available': ['可配数量', 'available'],
        'unit': ['单位', 'unit'],
        'safety_stock': ['安全库存', 'safetystock'],
        'status': ['状态', 'status'],
        'description': ['描述', '说明', 'description'],
    }
    mapping = _map_headers(fieldnames, aliases)
    if 'name' not in mapping.values():
        return jsonify({'error': '文件里找不到「名称/品名」列，请用模板表头'}), 400

    status_map = {'在售': 'active', '缺货': 'out_of_stock', '停产': 'discontinued',
                  '已下架': 'discontinued'}
    errors = []
    items = {}
    merged_rows = 0

    for idx, row in enumerate(rows, start=2):
        record = {canon: row.get(raw) for raw, canon in mapping.items()}
        name = _cell(record, 'name')
        if not name:
            errors.append({'row': idx, 'message': '名称为空'})
            continue

        cost = _num(_cell(record, 'cost_price'), 0)
        price = _num(_cell(record, 'selling_price'), 0)
        if cost is None or price is None:
            errors.append({'row': idx, 'message': '成本价/售价包含非数字内容'})
            continue
        stock = _num(_cell(record, 'stock'), 0)
        safety = _num(_cell(record, 'safety_stock'), 0)
        if stock is None or safety is None:
            errors.append({'row': idx, 'message': '库存/安全库存包含非数字内容'})
            continue

        sku = _cell(record, 'sku')
        key = sku or f'#row{idx}'
        stock = int(stock)
        warehouse = _cell(record, 'warehouse')

        item = items.get(key)
        if item:
            # 同一 SKU 出现在多个仓库：库存合并相加，仓库明细留在描述里
            item['stock'] += stock
            item['rows'] += 1
            item['available'] += _num(_cell(record, 'available'), 0) or 0
            merged_rows += 1
            if warehouse:
                item['warehouses'].append(f'{warehouse} {stock}')
            continue

        status = _cell(record, 'status')
        status = status_map.get(status, status if status in status_map.values() else 'active')
        items[key] = {
            'sku': sku,
            'name': name,
            'category': _cell(record, 'category') or None,
            'brand': _cell(record, 'brand') or None,
            'spec': _cell(record, 'style_no') or _cell(record, 'spec') or None,
            'color': _cell(record, 'color') or None,
            'dimensions': _cell(record, 'size_name') or None,
            'unit': _cell(record, 'unit') or '件',
            'barcode': sku or None,
            'cost_price': cost,
            'list_price': price,
            'selling_price': price,
            'stock': stock,
            'safety_stock': int(safety),
            'status': status,
            'style_color': _cell(record, 'style_color'),
            'gender': _cell(record, 'gender'),
            'year': _cell(record, 'year'),
            'season': _cell(record, 'season'),
            'sub_category': _cell(record, 'sub_category'),
            'sub_type': _cell(record, 'sub_type'),
            'available': _num(_cell(record, 'available'), 0) or 0,
            'description': _cell(record, 'description'),
            'warehouses': [f'{warehouse} {stock}'] if warehouse else [],
            'rows': 1,
        }

    def _build_description(item):
        parts = []
        if item['sub_category'] or item['sub_type']:
            parts.append('/'.join(x for x in (item['sub_category'], item['sub_type']) if x))
        if item['style_color']:
            parts.append(f"款色 {item['style_color']}")
        if item['gender']:
            parts.append(item['gender'])
        if item['year'] or item['season']:
            parts.append(' '.join(x for x in (item['year'], item['season']) if x))
        if len(item['warehouses']) > 1:
            parts.append('仓库 ' + '，'.join(item['warehouses']))
        elif item['available']:
            parts.append(f'可配 {int(item["available"])}')
        return '；'.join(parts) or item['description'] or None

    existing_skus = set()
    sku_list = [it['sku'] for it in items.values() if it['sku']]
    for start in range(0, len(sku_list), 500):
        chunk = sku_list[start:start + 500]
        existing_skus.update(s for (s,) in db.session.query(Product.sku)
                             .filter(Product.sku.in_(chunk)).all())

    no_sku_items = [it for it in items.values() if not it['sku']]
    existing_names = set()
    name_list = [it['name'] for it in no_sku_items]
    for start in range(0, len(name_list), 500):
        chunk = name_list[start:start + 500]
        existing_names.update(n for (n,) in db.session.query(Product.name)
                              .filter(Product.name.in_(chunk)).all())

    used_skus = set(existing_skus)
    seq = Product.query.count() if no_sku_items else 0
    date_part = datetime.now().strftime('%Y%m%d')
    if no_sku_items:
        used_skus.update(s for (s,) in db.session.query(Product.sku)
                         .filter(Product.sku.like(f'IMP{date_part}%')).all())

    created = skipped = 0
    payload = []
    now = now_cn()
    for item in items.values():
        sku = item['sku']
        if sku:
            if sku in existing_skus:
                skipped += 1
                continue
        else:
            if item['name'] in existing_names:
                skipped += 1
                continue
            seq += 1
            sku = f'IMP{date_part}{seq:04d}'
            while sku in used_skus:
                seq += 1
                sku = f'IMP{date_part}{seq:04d}'
            used_skus.add(sku)

        payload.append({
            'sku': sku,
            'name': item['name'],
            'category': item['category'],
            'brand': item['brand'],
            'spec': item['spec'],
            'color': item['color'],
            'unit': item['unit'],
            'barcode': item['barcode'],
            'dimensions': item['dimensions'],
            'cost_price': item['cost_price'],
            'list_price': item['list_price'],
            'selling_price': item['selling_price'],
            'stock': item['stock'],
            'safety_stock': item['safety_stock'],
            'status': item['status'],
            'description': _build_description(item),
            'created_at': now,
            'updated_at': now,
        })
        created += 1

    try:
        if payload:
            db.session.bulk_insert_mappings(Product, payload)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        return jsonify({'error': f'写入数据库失败：{exc}'}), 500

    elapsed = round((time.perf_counter() - started) * 1000, 1)
    message = f'导入完成：新增 {created} 个产品'
    if merged_rows:
        message += f'（{merged_rows} 行同 SKU 多仓库存已合并）'
    message += f'，跳过已存在 {skipped} 个，失败 {len(errors)} 行，用时 {elapsed / 1000:.2f}s'
    return jsonify({
        'created': created,
        'skipped': skipped,
        'merged': merged_rows,
        'total': len(rows),
        'sheet': info.get('sheet'),
        'errors': errors[:50],
        'error_count': len(errors),
        'elapsed_ms': elapsed,
        'message': message,
    })

# ==========================================================
# ========== 收款 / 应收 / 对账 ============================
# ==========================================================


@bp.route('/api/followups', methods=['GET'])
def list_followups():
    scope = (request.args.get('scope') or 'pending').strip()
    status = (request.args.get('status') or '').strip()
    customer_id = request.args.get('customer_id', type=int)
    limit = request.args.get('limit', 50, type=int)

    query = FollowUp.query
    if customer_id:
        query = query.filter(FollowUp.customer_id == customer_id)
    if status:
        query = query.filter(FollowUp.status == status)
    elif scope != 'all':
        query = query.filter(FollowUp.status == 'pending')

    now = now_cn()
    today_end = datetime(now.year, now.month, now.day, 23, 59, 59)
    if scope == 'today':
        query = query.filter(FollowUp.due_at.isnot(None), FollowUp.due_at <= today_end)
    elif scope == 'overdue':
        query = query.filter(FollowUp.due_at.isnot(None), FollowUp.due_at < now)
    elif scope == 'week':
        query = query.filter(FollowUp.due_at.isnot(None),
                             FollowUp.due_at >= now,
                             FollowUp.due_at <= now + timedelta(days=7))

    if scope in ('overdue', 'today'):
        query = query.order_by(FollowUp.due_at.asc())
    elif scope == 'week':
        query = query.order_by(FollowUp.due_at.asc())
    else:
        query = query.order_by(FollowUp.due_at.is_(None), FollowUp.due_at.asc())

    items = query.limit(limit).all()
    return jsonify({
        'followups': [f.to_dict() for f in items],
        'summary': _followup_summary(),
    })


@bp.route('/api/followups', methods=['POST'])
def create_followup():
    data = request.get_json(silent=True) or {}
    customer_id = data.get('customer_id')
    if not customer_id:
        return jsonify({'error': '请选择客户'}), 400
    customer = Customer.query.get(customer_id)
    if not customer:
        return jsonify({'error': '客户不存在'}), 404

    title = (data.get('title') or '').strip()
    if not title:
        title = f'跟进 {customer.name}'

    followup = FollowUp(
        customer_id=customer.id,
        title=title,
        content=(data.get('content') or '').strip() or None,
        due_at=_parse_dt(data.get('due_at'), now_cn()),
        status='pending',
        source=(data.get('source') or 'manual').strip(),
    )
    db.session.add(followup)
    db.session.commit()
    return jsonify(followup.to_dict()), 201


@bp.route('/api/followups/<int:followup_id>', methods=['PUT'])
def update_followup(followup_id):
    followup = FollowUp.query.get_or_404(followup_id)
    data = request.get_json(silent=True) or {}

    if 'title' in data and (data['title'] or '').strip():
        followup.title = data['title'].strip()
    if 'content' in data:
        followup.content = (data['content'] or '').strip() or None
    if 'due_at' in data:
        followup.due_at = _parse_dt(data['due_at'], followup.due_at)
    if 'status' in data:
        if data['status'] not in [s['key'] for s in FOLLOWUP_STATUS]:
            return jsonify({'error': '无效的状态'}), 400
        followup.status = data['status']
        followup.done_at = now_cn() if data['status'] == 'done' else None

    db.session.commit()
    return jsonify(followup.to_dict())


@bp.route('/api/followups/<int:followup_id>', methods=['DELETE'])
def delete_followup(followup_id):
    followup = FollowUp.query.get_or_404(followup_id)
    db.session.delete(followup)
    db.session.commit()
    return jsonify({'message': '已删除'})

# ==========================================================
# ========== 提醒中心 ======================================
# ==========================================================


@bp.route('/api/reminders', methods=['GET'])
def get_reminders():
    """聚合提醒：逾期应收 / 今日待办 / 合同到期"""
    now = now_cn()
    today = now.date()
    today_end = datetime(now.year, now.month, now.day, 23, 59, 59)
    groups = []

    # 1) 逾期应收
    overdue_orders = Order.query.filter(
        Order.status != 'cancelled',
        Order.due_date.isnot(None),
        Order.due_date < now,
        Order.total_amount - db.func.coalesce(Order.received_amount, 0) > 0.01,
    ).order_by(Order.due_date.asc()).all()
    groups.append({
        'key': 'overdue_payment',
        'label': '逾期应收',
        'icon': '💰',
        'color': '#C8102E',
        'count': len(overdue_orders),
        'items': [{
            'id': o.id,
            'title': f"{(o.customer.name if o.customer else '未知')} · {o.order_no}",
            'sub': f"逾期 {o.overdue_days} 天 · 未收 ¥{(o.total_amount or 0) - (o.received_amount or 0):,.2f}",
            'link': f'/orders/{o.id}',
        } for o in overdue_orders[:6]],
    })

    # 2) 今日待办（含已逾期）
    followups = FollowUp.query.filter(
        FollowUp.status == 'pending',
        FollowUp.due_at.isnot(None),
        FollowUp.due_at <= today_end,
    ).order_by(FollowUp.due_at.asc()).all()
    groups.append({
        'key': 'followup',
        'label': '今日待办',
        'icon': '⏰',
        'color': '#B45309',
        'count': len(followups),
        'items': [{
            'id': f.id,
            'title': f.title,
            'sub': f"{(f.customer.name if f.customer else '')} · "
                   f"{'已逾期' if (f.due_at and f.due_at < now) else '今天'}"
                   f" · {f.due_at.strftime('%m-%d %H:%M')}",
            'link': f"/customers/{f.customer_id}",
        } for f in followups[:6]],
    })

    # 3) 合同到期（30 天内 + 已过期）
    deadline = today + timedelta(days=30)
    contracts = Contract.query.filter(
        Contract.status.in_(['signed', 'executing']),
        Contract.end_date.isnot(None),
        Contract.end_date <= deadline,
    ).order_by(Contract.end_date.asc()).all()
    groups.append({
        'key': 'contract_expiring',
        'label': '合同到期',
        'icon': '📄',
        'color': '#7B3FA0',
        'count': len(contracts),
        'items': [{
            'id': c.id,
            'title': f"{c.contract_no} · {c.title}",
            'sub': ('已过期 ' + str((today - c.end_date).days) + ' 天') if c.end_date < today
                   else f"还有 {(c.end_date - today).days} 天 · {c.end_date}",
            'link': f'/contracts/{c.id}',
        } for c in contracts[:6]],
    })

    # 4) 预算超支
    b_start, b_end, b_key = _month_bounds()
    budget_items = _budget_rows(b_key, b_start, b_end)
    over_items = [i for i in budget_items if i['over']]
    groups.append({
        'key': 'budget_over',
        'label': '预算超支',
        'icon': '📊',
        'color': '#B25000',
        'count': len(over_items),
        'items': [{
            'id': i['key'],
            'title': f"{i['label']} 超支 ¥{i['actual'] - i['budget']:,.2f}",
            'sub': f"预算 ¥{i['budget']:,.2f} · 已花 ¥{i['actual']:,.2f}",
            'link': '/finance',
        } for i in over_items[:5]],
    })

    # 5) 应付未付
    unpaid_expenses = Expense.query.filter(Expense.paid.is_(False))             .order_by(Expense.expense_date.asc()).all()
    groups.append({
        'key': 'payable',
        'label': '应付未付',
        'icon': '💳',
        'color': '#0071A8',
        'count': len(unpaid_expenses),
        'items': [{
            'id': e.id,
            'title': f"{(e.supplier or e.get_category_info()['label'])} · ¥{e.amount:,.2f}",
            'sub': f"{e.expense_date.strftime('%m-%d') if e.expense_date else ''} {e.note or ''}".strip(),
            'link': '/finance',
        } for e in unpaid_expenses[:5]],
    })

    total = sum(g['count'] for g in groups)
    return jsonify({
        'total': total,
        'groups': groups,
        'generated_at': now.isoformat(),
    })

# ==========================================================
# ========== 合同附件 ======================================
# ==========================================================

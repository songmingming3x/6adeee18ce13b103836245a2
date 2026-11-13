import os
import math
from datetime import datetime, timedelta
from flask import (Flask, render_template, request, jsonify,
                   Response, send_file, after_this_request)
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from config import Config
from migrate import run_startup_migrations
from models import db, Customer, Relationship, Tag, Interaction, RELATIONSHIP_TYPES, CustomerProfile, RADAR_METRICS, Shipment, TrackingEvent, SHIPMENT_STATUS, Product, StockMovement, PRODUCT_STATUS, STOCK_MOVEMENT_TYPES, Career, Order, OrderItem, ORDER_STATUS, Contract
from models import CustomerPrice
from models import (Account, FundFlow, ACCOUNT_KINDS, ACCOUNT_HOLDERS,
                    FUND_DIRECTIONS, FUND_CATEGORIES, FUND_METHODS)
from models import (now_cn, from_timestamp_cn, Member, MemberTransaction, MEMBER_LEVELS, MEMBER_STATUS,
                    Payment, FollowUp, ContractAttachment, PAYMENT_STATUS, PAYMENT_METHODS, FOLLOWUP_STATUS,
                    Employee, Approval, EMPLOYEE_POSITIONS, EMPLOYEE_STATUS, APPROVAL_STATUS,
                    Expense, MonthlyPlan, Budget, ReturnItem, EXPENSE_CATEGORIES,
                    MEMBER_TRANSACTION_TYPES, RECHARGE_BONUS_TIERS, MEMBER_POINTS_PER_YUAN,
                    MEMBER_POINTS_TO_CASH, MEMBER_MAX_POINTS_RATIO, MEMBER_GROWTH_WINDOW_DAYS,
                    MEMBER_SEGMENTS,
                    calc_recharge_bonus, get_member_level)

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


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # 数据目录（数据库 / 密钥 / 合同附件）刻意放在 App 包之外，
    # 这样「安装到应用程序」整包替换时不会连用户数据一起删掉。
    os.makedirs(app.config['DATA_DIR'], exist_ok=True)

    db.init_app(app)

    # 页面路由已拆到 blueprints/pages.py（纯渲染，无业务依赖）
    from blueprints.pages import pages_bp
    app.register_blueprint(pages_bp)

    with app.app_context():
        # SQLite 默认不校验外键，容易留下「孤儿收款 / 孤儿明细」。
        # 每条连接建立时都开启 PRAGMA foreign_keys=ON（必须逐连接设置，不能全局一次）。
        # 需在 db.create_all() 之前注册，保证首个连接也生效。
        if db.engine.url.get_backend_name() == 'sqlite':
            @event.listens_for(db.engine, 'connect')
            def _sqlite_enable_foreign_keys(dbapi_connection, _connection_record):
                try:
                    cursor = dbapi_connection.cursor()
                    cursor.execute('PRAGMA foreign_keys=ON')
                    cursor.close()
                except Exception as exc:  # 极少数驱动不支持，忽略即可
                    print(f'[启动] 开启外键校验失败: {exc}')

        db.create_all()

        # ===== 数据库自动迁移（给老表加新字段）=====
        from sqlalchemy import inspect
        inspector = inspect(db.engine)

        # customer 表添加 sales_stage 字段
        columns = [c['name'] for c in inspector.get_columns('customer')]
        if 'sales_stage' not in columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN sales_stage VARCHAR(20) DEFAULT 'lead'"))
        if 'stage_changed_at' not in columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN stage_changed_at DATETIME"))
        if 'estimated_value' not in columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN estimated_value FLOAT DEFAULT 0"))
        db.session.commit()

        # shipment 表添加 order_id 字段
        shipment_columns = [c['name'] for c in inspector.get_columns('shipment')]
        if 'order_id' not in shipment_columns:
            db.session.execute(db.text("ALTER TABLE shipment ADD COLUMN order_id INTEGER"))
            db.session.execute(db.text("CREATE INDEX IF NOT EXISTS ix_shipment_order_id ON shipment(order_id)"))
        db.session.commit()

        # orders 表添加支付相关字段（会员余额支付 / 支付方式留痕）
        order_columns = [c['name'] for c in inspector.get_columns('orders')]
        if 'pay_method' not in order_columns:
            db.session.execute(db.text("ALTER TABLE orders ADD COLUMN pay_method VARCHAR(20) DEFAULT 'cash'"))
        if 'member_paid' not in order_columns:
            db.session.execute(db.text("ALTER TABLE orders ADD COLUMN member_paid FLOAT DEFAULT 0"))
        # 应收管理：已收金额 / 账期到期日
        if 'received_amount' not in order_columns:
            db.session.execute(db.text("ALTER TABLE orders ADD COLUMN received_amount FLOAT DEFAULT 0"))
        if 'due_date' not in order_columns:
            db.session.execute(db.text("ALTER TABLE orders ADD COLUMN due_date DATETIME"))
        # 归属销售（负责人）
        if 'owner_id' not in order_columns:
            db.session.execute(db.text("ALTER TABLE orders ADD COLUMN owner_id INTEGER"))
        db.session.commit()

        # 收款方向（in=收款 / out=退款）
        payment_columns = [c['name'] for c in inspector.get_columns('payment')]
        if 'direction' not in payment_columns:
            db.session.execute(db.text("ALTER TABLE payment ADD COLUMN direction VARCHAR(10) DEFAULT 'in'"))
        # 支出付款状态（应付）
        expense_columns = [c['name'] for c in inspector.get_columns('expense')]
        if 'paid' not in expense_columns:
            db.session.execute(db.text("ALTER TABLE expense ADD COLUMN paid BOOLEAN DEFAULT 1"))
        if 'paid_at' not in expense_columns:
            db.session.execute(db.text("ALTER TABLE expense ADD COLUMN paid_at DATETIME"))
        db.session.commit()

        # 预算支持 月/季/年
        budget_columns = [c['name'] for c in inspector.get_columns('budget')]
        if 'period_type' not in budget_columns:
            db.session.execute(db.text("ALTER TABLE budget ADD COLUMN period_type VARCHAR(10) DEFAULT 'month'"))
        db.session.commit()

        # customer / contract 增加负责人
        customer_columns = [c['name'] for c in inspector.get_columns('customer')]
        if 'owner_id' not in customer_columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN owner_id INTEGER"))
        # 开票税号（可为空）
        if 'tax_no' not in customer_columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN tax_no VARCHAR(50) DEFAULT ''"))
        # 本公司标记 + 开户信息（合同乙方默认抬头）
        if 'is_own_company' not in customer_columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN is_own_company BOOLEAN DEFAULT 0"))
        if 'bank_name' not in customer_columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN bank_name VARCHAR(200) DEFAULT ''"))
        if 'bank_account' not in customer_columns:
            db.session.execute(db.text("ALTER TABLE customer ADD COLUMN bank_account VARCHAR(80) DEFAULT ''"))
        contract_columns = [c['name'] for c in inspector.get_columns('contract')]
        if 'owner_id' not in contract_columns:
            db.session.execute(db.text("ALTER TABLE contract ADD COLUMN owner_id INTEGER"))
        # 合同模板结构化：甲乙方抬头 + 开户信息 + 条款 JSON
        contract_new_cols = {
            'party_a_company': "VARCHAR(200) DEFAULT ''",
            'party_a_phone': "VARCHAR(50) DEFAULT ''",
            'party_a_address': "VARCHAR(500) DEFAULT ''",
            'party_a_tax_no': "VARCHAR(50) DEFAULT ''",
            'party_b_tax_no': "VARCHAR(50) DEFAULT ''",
            'party_b_bank': "VARCHAR(200) DEFAULT ''",
            'party_b_account': "VARCHAR(80) DEFAULT ''",
            'terms_json': "TEXT DEFAULT '{}'",
        }
        for col, ddl in contract_new_cols.items():
            if col not in contract_columns:
                db.session.execute(db.text(f"ALTER TABLE contract ADD COLUMN {col} {ddl}"))
        db.session.commit()

        # member 表：B2B 等级体系升级（v1~v5）+ 等级锁定字段
        member_columns = [c['name'] for c in inspector.get_columns('member')]
        if 'level_locked' not in member_columns:
            db.session.execute(db.text("ALTER TABLE member ADD COLUMN level_locked BOOLEAN DEFAULT 0"))
        # 老等级 key 平移：normal/silver/gold/diamond → v1/v2/v3/v4
        for old_key, new_key in (('normal', 'v1'), ('silver', 'v2'), ('gold', 'v3'), ('diamond', 'v4')):
            db.session.execute(db.text(
                f"UPDATE member SET level='{new_key}' WHERE level='{old_key}'"
            ))
        db.session.commit()

        # ===== 一次性数据迁移：历史数据从 UTC 平移到北京时间（+8 小时）=====
        # 老版本所有时间都用 datetime.utcnow() 写入；改成北京时间后，
        # 需要把已有记录整体 +8 小时，否则「今日/本月」统计会错 8 小时。
        # 用 SQLite 的 user_version 做标记，保证只执行一次。
        try:
            db_version = db.session.execute(db.text('PRAGMA user_version')).scalar() or 0
            if db_version < 1:
                shifted = 0
                for table_name in inspector.get_table_names():
                    if table_name.startswith('sqlite_'):
                        continue
                    dt_columns = [
                        c['name'] for c in inspector.get_columns(table_name)
                        if 'DATETIME' in str(c['type']).upper()
                    ]
                    for col in dt_columns:
                        result = db.session.execute(db.text(
                            f'UPDATE "{table_name}" SET "{col}" = datetime("{col}", \'+8 hours\') '
                            f'WHERE "{col}" IS NOT NULL'
                        ))
                        shifted += result.rowcount or 0
                db.session.execute(db.text('PRAGMA user_version = 1'))
                db.session.commit()
                if shifted:
                    print(f'[迁移] 已将 {shifted} 个历史时间字段从 UTC 平移为北京时间')
        except Exception as exc:  # 迁移失败不阻塞启动
            db.session.rollback()
            print(f'[迁移] 时区迁移跳过: {exc}')

        # ===== 一次性数据迁移 v2：金额字段规范化到 2 位小数（幂等）=====
        run_startup_migrations(db)

        # 如果没有标签，创建一些默认标签
        if Tag.query.count() == 0:
            default_tags = [
                {'name': '重要客户', 'color': '#D70015'},
                {'name': '潜在客户', 'color': '#B45309'},
                {'name': '合作伙伴', 'color': '#1B7F3B'},
                {'name': '待跟进', 'color': '#0063CC'},
                {'name': 'VIP', 'color': '#6D28D9'},
            ]
            for t in default_tags:
                tag = Tag(name=t['name'], color=t['color'])
                db.session.add(tag)
            db.session.commit()

    # ========== API 错误统一返回 JSON ==========

    def _is_api_request():
        return request.path.startswith('/api/')

    def _template_exists(name):
        import os
        return os.path.exists(os.path.join(app.template_folder, name))

    @app.template_global()
    def asset(path):
        """静态资源地址 + 文件修改时间做版本号，避免改完前端还吃浏览器缓存。"""
        full = os.path.join(app.static_folder, path.lstrip('/'))
        try:
            version = int(os.path.getmtime(full))
        except OSError:
            version = 1
        return f'/static/{path.lstrip("/")}?v={version}'

    @app.errorhandler(404)
    def not_found(e):
        if _is_api_request():
            return jsonify({'error': '资源不存在'}), 404
        return render_template('404.html') if _template_exists('404.html') else ('<h1>404 Not Found</h1>', 404)

    @app.errorhandler(405)
    def method_not_allowed(e):
        if _is_api_request():
            return jsonify({'error': '请求方法不允许'}), 405
        return ('<h1>405 Method Not Allowed</h1>', 405)

    @app.errorhandler(500)
    def server_error(e):
        if _is_api_request():
            return jsonify({'error': '服务器内部错误: ' + str(e)}), 500
        return ('<h1>500 Internal Server Error</h1>', 500)

    @app.errorhandler(400)
    def bad_request(e):
        if _is_api_request():
            return jsonify({'error': '请求参数错误'}), 400
        return ('<h1>400 Bad Request</h1>', 400)

    # ========== 合同乙方（本公司）默认抬头 ==========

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

    # ========== API: 客户 ==========

    @app.route('/api/customers', methods=['GET'])
    def get_customers():
        """获取客户列表，支持搜索、筛选、分页"""
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        search = request.args.get('search', '').strip()
        tag_id = request.args.get('tag_id', type=int)
        status = request.args.get('status', '').strip()
        sales_stage = request.args.get('sales_stage', '').strip()
        sort_by = request.args.get('sort_by', 'updated_at')
        sort_order = request.args.get('sort_order', 'desc')

        query = Customer.query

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

        # 排序（白名单，避免把关系/查询属性传给 asc/desc 触发 500）
        sortable = {
            'id', 'name', 'company', 'status', 'sales_stage', 'priority',
            'estimated_value', 'created_at', 'updated_at', 'last_contact_at',
        }
        if sort_by not in sortable:
            sort_by = 'created_at'
        if hasattr(Customer, sort_by):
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
                'customers': [c.to_dict() for c in customers],
                'total': total,
                'page': page,
                'per_page': per_page,
                'pages': pages,
            })

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        customers = pagination.items

        return jsonify({
            'customers': [c.to_dict() for c in customers],
            'total': pagination.total,
            'page': pagination.page,
            'per_page': pagination.per_page,
            'pages': pagination.pages,
        })

    @app.route('/api/companies', methods=['GET'])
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

    @app.route('/api/companies', methods=['POST'])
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

    @app.route('/api/customers/<int:customer_id>', methods=['GET'])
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

    @app.route('/api/customers', methods=['POST'])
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

    @app.route('/api/customers/<int:customer_id>', methods=['PUT'])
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

    @app.route('/api/customers/<int:customer_id>', methods=['DELETE'])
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

    @app.route('/api/relationships', methods=['GET'])
    def get_relationships():
        """获取所有关系（用于关系图谱）"""
        rels = Relationship.query.all()
        return jsonify([r.to_dict() for r in rels])

    @app.route('/api/customers/<int:customer_id>/relationships', methods=['GET'])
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

    @app.route('/api/relationships', methods=['POST'])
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

    @app.route('/api/relationships/<int:rel_id>', methods=['PUT'])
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

    @app.route('/api/relationships/<int:rel_id>', methods=['DELETE'])
    def delete_relationship(rel_id):
        """删除关系"""
        rel = Relationship.query.get_or_404(rel_id)
        db.session.delete(rel)
        db.session.commit()
        return jsonify({'message': '删除成功'})

    @app.route('/api/relationship-types', methods=['GET'])
    def get_relationship_types():
        """获取所有关系类型定义"""
        return jsonify(RELATIONSHIP_TYPES)

    # ========== API: 客户画像 ==========

    @app.route('/api/customers/<int:customer_id>/profile', methods=['GET'])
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
        })

    @app.route('/api/customers/<int:customer_id>/profile', methods=['PUT'])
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

    SALES_STAGES = [
        {'key': 'lead',      'label': '线索',   'step': 0, 'color': '#5B6470', 'icon': '🎯'},
        {'key': 'interest',  'label': '意向',   'step': 1, 'color': '#0063CC', 'icon': '💡'},
        {'key': 'proposal',  'label': '方案',   'step': 2, 'color': '#6D28D9', 'icon': '📋'},
        {'key': 'quotation', 'label': '报价',   'step': 3, 'color': '#B45309', 'icon': '💰'},
        {'key': 'won',       'label': '成交',   'step': 4, 'color': '#1B7F3B', 'icon': '🎉'},
        {'key': 'lost',      'label': '流失',   'step': -1, 'color': '#D70015', 'icon': '💔'},
    ]

    @app.route('/api/sales-stages', methods=['GET'])
    def get_sales_stages():
        """获取销售阶段列表（元数据）"""
        return jsonify(SALES_STAGES)

    @app.route('/api/sales-funnel', methods=['GET'])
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

    @app.route('/api/customers/<int:customer_id>/stage', methods=['PUT'])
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

    @app.route('/api/tags', methods=['GET'])
    def get_tags():
        """获取所有标签"""
        tags = Tag.query.order_by(Tag.name).all()
        return jsonify([t.to_dict() for t in tags])

    @app.route('/api/tags', methods=['POST'])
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

    @app.route('/api/tags/<int:tag_id>', methods=['PUT'])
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

    @app.route('/api/tags/<int:tag_id>', methods=['DELETE'])
    def delete_tag(tag_id):
        """删除标签（先解除客户关联，避免开启外键校验后删不掉）"""
        tag = Tag.query.get_or_404(tag_id)
        from models import customer_tags
        db.session.execute(customer_tags.delete().where(customer_tags.c.tag_id == tag_id))
        db.session.delete(tag)
        db.session.commit()
        return jsonify({'message': '删除成功'})

    # ========== API: 物流 ==========

    @app.route('/api/shipments', methods=['GET'])
    def get_shipments():
        """获取运单列表"""
        customer_id = request.args.get('customer_id', type=int)
        status = request.args.get('status', '').strip()

        query = Shipment.query
        if customer_id:
            query = query.filter_by(customer_id=customer_id)
        if status:
            query = query.filter_by(status=status)

        shipments = query.order_by(Shipment.created_at.desc()).all()
        return jsonify([s.to_dict(include_events=False) for s in shipments])

    @app.route('/api/shipments/<int:shipment_id>', methods=['GET'])
    def get_shipment(shipment_id):
        """获取运单详情（含轨迹）"""
        shipment = Shipment.query.get_or_404(shipment_id)
        return jsonify(shipment.to_dict(include_events=True))

    @app.route('/api/customers/<int:customer_id>/shipments', methods=['GET'])
    def get_customer_shipments(customer_id):
        """获取客户的所有运单"""
        customer = Customer.query.get_or_404(customer_id)
        shipments = customer.shipments.order_by(Shipment.created_at.desc()).all()
        return jsonify([s.to_dict(include_events=False) for s in shipments])

    @app.route('/api/customers/<int:customer_id>/company-shipments', methods=['GET'])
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

    @app.route('/api/customers/<int:customer_id>/shipments', methods=['POST'])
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

        db.session.commit()
        return jsonify(shipment.to_dict()), 201

    @app.route('/api/shipments/<int:shipment_id>', methods=['PUT'])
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
        db.session.commit()
        return jsonify(shipment.to_dict())

    @app.route('/api/shipments/<int:shipment_id>', methods=['DELETE'])
    def delete_shipment(shipment_id):
        """删除运单"""
        shipment = Shipment.query.get_or_404(shipment_id)
        db.session.delete(shipment)
        db.session.commit()
        return jsonify({'message': '删除成功'})

    @app.route('/api/shipments/<int:shipment_id>/events', methods=['POST'])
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
        db.session.commit()
        return jsonify(event.to_dict()), 201

    @app.route('/api/shipments/<int:shipment_id>/advance', methods=['POST'])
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
        db.session.commit()

        return jsonify(shipment.to_dict(include_events=True))

    @app.route('/api/shipment-status', methods=['GET'])
    def get_shipment_statuses():
        """获取所有物流状态定义"""
        return jsonify(SHIPMENT_STATUS)

    # ========== API: 产品管理 ==========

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

    @app.route('/api/products', methods=['GET'])
    def get_products():
        """获取产品列表：带 page 参数返回分页结构，不带则返回完整数组（兼容旧调用）"""
        query = _apply_product_filters(Product.query)

        # 排序（带 id 兜底，保证分页时顺序稳定）
        sort_by = request.args.get('sort', 'updated_at')
        sort_order = request.args.get('order', 'desc')

        sort_map = {
            'name': Product.name,
            'sku': Product.sku,
            'stock': Product.stock,
            'selling_price': Product.selling_price,
            'cost_price': Product.cost_price,
            'created_at': Product.created_at,
            'updated_at': Product.updated_at,
            'gross_margin': Product.selling_price - Product.cost_price,
            'shipped_quantity': Product.shipped_quantity,
        }

        sort_col = sort_map.get(sort_by, Product.updated_at)
        if sort_order == 'desc':
            query = query.order_by(sort_col.desc(), Product.id.desc())
        else:
            query = query.order_by(sort_col.asc(), Product.id.asc())

        page = request.args.get('page', type=int)
        if page is None:
            products = query.all()
            return jsonify([p.to_dict() for p in products])

        page_size = request.args.get('page_size', default=48, type=int) or 48
        page_size = max(1, min(page_size, 200))
        page = max(1, page)
        total = query.order_by(None).count()
        products = query.offset((page - 1) * page_size).limit(page_size).all()
        return jsonify({
            'items': [p.to_dict() for p in products],
            'total': total,
            'page': page,
            'page_size': page_size,
            'pages': (total + page_size - 1) // page_size,
        })

    @app.route('/api/products/lookup', methods=['GET'])
    def lookup_products():
        """按 SKU 批量反查产品（批量入库预览用，避免拉取全量产品）"""
        raw = (request.args.get('skus') or '').strip()
        if not raw:
            return jsonify({'items': []})
        skus = [s.strip().lower() for s in raw.replace('，', ',').split(',') if s.strip()][:2000]
        items = []
        for start in range(0, len(skus), 300):
            chunk = skus[start:start + 300]
            rows = Product.query.filter(db.func.lower(Product.sku).in_(chunk)).all()
            items.extend({
                'sku': p.sku,
                'name': p.name,
                'stock': p.stock,
                'cost_price': p.cost_price,
                'category': p.category,
            } for p in rows)
        return jsonify({'items': items})

    @app.route('/api/products/stats', methods=['GET'])
    def get_product_stats():
        """产品统计概览（与产品列表使用同一套筛选条件）"""
        products = _apply_product_filters(Product.query).all()
        # 服务类没有实物库存，不计入库存数量/货值/低库存预警
        stock_products = [p for p in products if (p.category or '') != '服务']
        total_products = len(products)
        total_stock = sum(p.stock for p in stock_products)
        total_stock_value = sum(p.stock_value for p in stock_products)
        total_stock_sales_value = sum(p.stock_sales_value for p in stock_products)
        total_shipped_qty = sum(p.shipped_quantity for p in products)
        total_shipped_amount = sum(p.shipped_amount for p in products)
        low_stock_count = sum(1 for p in stock_products if p.safety_stock > 0 and p.stock <= p.safety_stock and p.status == 'active')
        active_count = sum(1 for p in products if p.status == 'active')
        out_of_stock_count = sum(1 for p in products if p.status == 'out_of_stock')
        discontinued_count = sum(1 for p in products if p.status == 'discontinued')

        # 分类统计
        categories = {}
        for p in products:
            if p.category:
                if p.category not in categories:
                    categories[p.category] = {'count': 0, 'stock': 0, 'value': 0}
                categories[p.category]['count'] += 1
                if (p.category or '') != '服务':
                    categories[p.category]['stock'] += p.stock
                    categories[p.category]['value'] += p.stock_value

        # 平均毛利率
        avg_margin = 0
        priced_products = [p for p in products if p.selling_price > 0]
        if priced_products:
            avg_margin = round(sum(p.gross_margin for p in priced_products) / len(priced_products), 2)

        return jsonify({
            'total_products': total_products,
            'active_count': active_count,
            'out_of_stock_count': out_of_stock_count,
            'discontinued_count': discontinued_count,
            'total_stock': total_stock,
            'total_stock_value': total_stock_value,
            'total_stock_sales_value': total_stock_sales_value,
            'total_shipped_quantity': total_shipped_qty,
            'total_shipped_amount': total_shipped_amount,
            'low_stock_count': low_stock_count,
            'avg_margin': avg_margin,
            'categories': categories,
        })

    @app.route('/api/products/categories', methods=['GET'])
    def get_product_categories():
        """获取所有产品分类"""
        categories = db.session.query(Product.category).filter(
            Product.category.isnot(None), Product.category != ''
        ).distinct().all()
        return jsonify([c[0] for c in categories])

    @app.route('/api/products/<int:product_id>', methods=['GET'])
    def get_product(product_id):
        """获取产品详情"""
        product = Product.query.get_or_404(product_id)
        data = product.to_dict(include_stats=True)
        # 最近库存变动
        recent_movements = product.stock_movements.order_by(
            StockMovement.created_at.desc()
        ).limit(20).all()
        data['recent_movements'] = [m.to_dict() for m in recent_movements]
        return jsonify(data)

    @app.route('/api/products', methods=['POST'])
    def create_product():
        """创建新产品"""
        data = request.get_json()

        if not (data.get('name') or '').strip():
            return jsonify({'error': '产品名称不能为空'}), 400

        money_labels = {
            'weight': '重量', 'cost_price': '成本价', 'list_price': '标价',
            'selling_price': '售价', 'discount': '折扣',
        }
        numeric = {}
        for field, label in money_labels.items():
            value = _parse_amount(data.get(field, 0) or 0)
            if value is None or value < 0:
                return jsonify({'error': f'{label}必须是非负数字'}), 400
            numeric[field] = value
        for field, label in (('stock', '库存'), ('safety_stock', '安全库存')):
            try:
                value = int(data.get(field, 0) or 0)
            except (TypeError, ValueError):
                return jsonify({'error': f'{label}必须是非负整数'}), 400
            if value < 0:
                return jsonify({'error': f'{label}不能为负数'}), 400
            numeric[field] = value

        # 自动生成 SKU（加随机后缀：同一秒内连续建多个产品时，纯时间戳会撞车）
        sku = (data.get('sku') or '').strip()
        if not sku:
            import secrets
            sku = f'PRD{datetime.now().strftime("%Y%m%d%H%M%S")}{secrets.token_hex(2).upper()}'

        # 检查 SKU 唯一性
        if Product.query.filter_by(sku=sku).first():
            return jsonify({'error': '产品编号已存在'}), 400

        product = Product(
            sku=sku,
            name=data.get('name', '').strip(),
            category=data.get('category', ''),
            brand=data.get('brand', ''),
            spec=data.get('spec', ''),
            color=data.get('color', ''),
            unit=data.get('unit', '件'),
            barcode=data.get('barcode', ''),
            weight=numeric['weight'],
            dimensions=data.get('dimensions', ''),
            origin=data.get('origin', ''),
            supplier=data.get('supplier', ''),
            cost_price=numeric['cost_price'],
            list_price=numeric['list_price'],
            selling_price=numeric['selling_price'],
            discount=numeric['discount'],
            stock=numeric['stock'],
            safety_stock=numeric['safety_stock'],
            status=data.get('status', 'active'),
            description=data.get('description', ''),
            notes=data.get('notes', ''),
            image_url=data.get('image_url', ''),
        )

        db.session.add(product)

        # 如果初始库存>0，添加一条入库记录
        if product.stock > 0:
            movement = StockMovement(
                product=product,
                movement_type='in',
                quantity=product.stock,
                before_stock=0,
                after_stock=product.stock,
                unit_price=product.cost_price,
                total_amount=product.stock * product.cost_price,
                reason='初始库存',
                operator='系统',
            )
            db.session.add(movement)

        db.session.commit()
        return jsonify(product.to_dict()), 201

    @app.route('/api/products/<int:product_id>', methods=['PUT'])
    def update_product(product_id):
        """更新产品信息"""
        product = Product.query.get_or_404(product_id)
        data = request.get_json()

        # 更新字段
        for field in ['name', 'category', 'brand', 'spec', 'color', 'unit',
                      'barcode', 'dimensions', 'origin', 'supplier',
                      'status', 'description', 'notes', 'image_url']:
            if field in data:
                setattr(product, field, data[field])

        # 数字字段
        for field in ['cost_price', 'list_price', 'selling_price', 'discount', 'weight']:
            if field in data:
                value = _parse_amount(data[field] or 0)
                if value is None or value < 0:
                    return jsonify({'error': f'{field} 必须是非负数字'}), 400
                setattr(product, field, value)

        # 整数字段
        for field in ['safety_stock']:
            if field in data:
                try:
                    value = int(data[field] or 0)
                except (TypeError, ValueError):
                    return jsonify({'error': '安全库存必须是非负整数'}), 400
                if value < 0:
                    return jsonify({'error': '安全库存不能为负数'}), 400
                setattr(product, field, value)

        # SKU 检查
        if 'sku' in data and data['sku'] != product.sku:
            if Product.query.filter_by(sku=data['sku']).first():
                return jsonify({'error': '产品编号已存在'}), 400
            product.sku = data['sku']

        product.updated_at = now_cn()
        db.session.commit()
        return jsonify(product.to_dict())

    @app.route('/api/products/<int:product_id>', methods=['DELETE'])
    def delete_product(product_id):
        """删除产品

        已产生订单明细/退货记录的产品禁止删除（那些是历史经营数据）；
        只有库存流水和支出单据引用时，允许删除并把支出上的商品引用置空。
        """
        product = Product.query.get_or_404(product_id)

        item_count = OrderItem.query.filter_by(product_id=product_id).count()
        return_count = ReturnItem.query.filter_by(product_id=product_id).count()
        if item_count or return_count:
            parts = []
            if item_count:
                parts.append(f'{item_count} 条订单明细')
            if return_count:
                parts.append(f'{return_count} 条退货记录')
            return jsonify({
                'error': f'该产品存在 {"、".join(parts)}，无法删除。'
                         '可把商品状态改为「停售」以保留历史数据。'
            }), 400

        # 支出流水保留金额，仅解除商品引用
        Expense.query.filter_by(product_id=product_id).update(
            {'product_id': None}, synchronize_session=False
        )
        CustomerPrice.query.filter_by(product_id=product_id).update(
            {'product_id': None}, synchronize_session=False
        )
        StockMovement.query.filter_by(product_id=product_id).delete()
        db.session.delete(product)
        db.session.commit()
        return jsonify({'message': '产品已删除'})

    @app.route('/api/products/<int:product_id>/movements', methods=['GET'])
    def get_stock_movements(product_id):
        """获取产品库存变动记录"""
        product = Product.query.get_or_404(product_id)
        movement_type = request.args.get('type', '')

        query = product.stock_movements
        if movement_type:
            query = query.filter_by(movement_type=movement_type)

        movements = query.order_by(StockMovement.created_at.desc()).all()
        return jsonify([m.to_dict() for m in movements])

    @app.route('/api/products/<int:product_id>/movements', methods=['POST'])
    def create_stock_movement(product_id):
        """创建库存变动（入库/出库/调整/损耗）"""
        product = Product.query.get_or_404(product_id)
        data = request.get_json()

        movement_type = data.get('movement_type', 'in')
        try:
            quantity = int(data.get('quantity', 0) or 0)
        except (TypeError, ValueError):
            return jsonify({'error': '数量必须是整数'}), 400
        unit_price = _parse_amount(data.get('unit_price', 0) or 0)
        if unit_price is None or unit_price < 0:
            return jsonify({'error': '单价必须是非负数字'}), 400
        reason = data.get('reason', '')
        operator = data.get('operator', '')
        reference_no = data.get('reference_no', '')

        if quantity <= 0:
            return jsonify({'error': '数量必须大于0'}), 400

        # 统一走 _apply_stock_movement：库存不足会抛出 ValueError（中文提示）
        try:
            movement = _apply_stock_movement(
                product, movement_type, quantity, unit_price,
                reason=reason, operator=operator,
                reference_no=reference_no, batch_no=data.get('batch_no', ''),
            )
        except ValueError as exc:
            db.session.rollback()
            return jsonify({'error': str(exc)}), 400

        db.session.commit()
        return jsonify(movement.to_dict()), 201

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

    @app.route('/api/products/batch-in', methods=['POST'])
    def batch_stock_in():
        """批量入库
        请求体：{ items: [{sku, quantity, unit_price?, reason?}], reason, operator }
        """
        data = request.get_json()
        items = data.get('items', [])
        reason = data.get('reason', '批量入库')
        operator = data.get('operator', '')

        if not items or not isinstance(items, list):
            return jsonify({'error': '请提供入库商品列表'}), 400

        # 生成批量单号
        today_str = now_cn().strftime('%Y%m%d')
        prefix = f'BATCH-IN-{today_str}-'
        # 查今天的最后一个批次号
        last_batch = StockMovement.query.filter(
            StockMovement.batch_no.like(f'{prefix}%')
        ).order_by(StockMovement.id.desc()).first()

        seq = 1
        if last_batch and last_batch.batch_no:
            try:
                seq = int(last_batch.batch_no.split('-')[-1]) + 1
            except (ValueError, IndexError):
                seq = 1
        batch_no = f'{prefix}{seq:03d}'

        results = {
            'batch_no': batch_no,
            'success': [],
            'failed': [],
            'total_quantity': 0,
            'total_amount': 0,
        }

        # 先校验所有产品是否存在
        sku_map = {}
        for item in items:
            sku = (item.get('sku') or '').strip()
            try:
                qty = int(item.get('quantity', 0) or 0)
            except (TypeError, ValueError):
                qty = 0
            if not sku:
                results['failed'].append({
                    'sku': sku,
                    'quantity': qty,
                    'error': '产品编号不能为空'
                })
                continue
            if qty <= 0:
                results['failed'].append({
                    'sku': sku,
                    'quantity': qty,
                    'error': '数量必须大于0'
                })
                continue

            product = Product.query.filter_by(sku=sku).first()
            if not product:
                results['failed'].append({
                    'sku': sku,
                    'quantity': qty,
                    'error': '产品不存在'
                })
                continue

            try:
                unit_price = float(item.get('unit_price', 0) or 0)
            except (TypeError, ValueError):
                unit_price = 0
            if not math.isfinite(unit_price) or unit_price < 0:
                results['failed'].append({
                    'sku': sku,
                    'quantity': qty,
                    'error': '单价必须是非负数字'
                })
                continue

            if sku in sku_map:
                # 同 SKU 累加数量，单价以最后一条有效记录为准
                sku_map[sku]['quantity'] += qty
                sku_map[sku]['unit_price'] = unit_price
            else:
                sku_map[sku] = {'product': product, 'quantity': qty, 'unit_price': unit_price}

        # 执行入库
        for sku, info in sku_map.items():
            product = info['product']
            qty = info['quantity']
            unit_price = info['unit_price']

            try:
                movement = _apply_stock_movement(
                    product=product,
                    movement_type='in',
                    quantity=qty,
                    unit_price=unit_price if unit_price > 0 else product.cost_price,
                    reason=reason,
                    operator=operator,
                    batch_no=batch_no,
                )
                results['success'].append({
                    'sku': sku,
                    'name': product.name,
                    'quantity': qty,
                    'before_stock': movement.before_stock,
                    'after_stock': movement.after_stock,
                    'unit_price': movement.unit_price,
                    'total_amount': movement.total_amount,
                })
                results['total_quantity'] += qty
                results['total_amount'] += movement.total_amount
            except ValueError as e:
                results['failed'].append({
                    'sku': sku,
                    'name': product.name,
                    'quantity': qty,
                    'error': str(e)
                })

        db.session.commit()

        return jsonify(results), 200

    @app.route('/api/products/sales-ranking', methods=['GET'])
    def get_sales_ranking():
        """产品销量排行（按出库/发货记录统计）
        参数: period=week|month|year|all (默认 month)
        """
        from datetime import timedelta

        period = request.args.get('period', 'month')
        now = now_cn()

        if period == 'week':
            start_date = now - timedelta(days=7)
        elif period == 'month':
            start_date = now - timedelta(days=30)
        elif period == 'quarter':
            start_date = now - timedelta(days=90)
        elif period == 'year':
            start_date = now - timedelta(days=365)
        else:  # all
            start_date = datetime(2000, 1, 1)

        # 查询所有出库记录，按产品分组统计
        movements = StockMovement.query.filter(
            StockMovement.movement_type == 'out',
            StockMovement.created_at >= start_date
        ).all()

        # 按产品汇总
        product_stats = {}
        for m in movements:
            pid = m.product_id
            if pid not in product_stats:
                product_stats[pid] = {
                    'product_id': pid,
                    'quantity': 0,
                    'amount': 0,
                }
            product_stats[pid]['quantity'] += m.quantity
            product_stats[pid]['amount'] += m.total_amount

        # 补全产品信息
        result = []
        for pid, stats in product_stats.items():
            product = Product.query.get(pid)
            if product:
                profit = stats['amount'] - stats['quantity'] * product.cost_price
                result.append({
                    'product_id': pid,
                    'sku': product.sku,
                    'name': product.name,
                    'category': product.category,
                    'quantity': stats['quantity'],
                    'amount': stats['amount'],
                    'unit_price': product.selling_price,
                    'cost_price': product.cost_price,
                    'profit': profit,
                    'profit_margin': round(profit / stats['amount'] * 100, 1) if stats['amount'] > 0 else 0,
                })

        # 按销量排序
        result.sort(key=lambda x: x['quantity'], reverse=True)

        # 总体统计
        total_qty = sum(r['quantity'] for r in result)
        total_amount = sum(r['amount'] for r in result)
        total_profit = sum(r['profit'] for r in result)

        # 也包含零销量的产品（用于滞销分析，按当前库存排序）
        all_products = Product.query.filter_by(status='active').all()
        sold_ids = set(product_stats.keys())
        zero_sales = []
        for p in all_products:
            if (p.category or '') == '服务':
                continue  # 服务没有库存概念，不参与滞销分析
            if p.id not in sold_ids:
                # 库存高但零销量的是重点滞销品
                inventory_value = p.stock * p.cost_price
                zero_sales.append({
                    'product_id': p.id,
                    'sku': p.sku,
                    'name': p.name,
                    'category': p.category,
                    'quantity': 0,
                    'amount': 0,
                    'profit': 0,
                    'profit_margin': 0,
                    'stock': p.stock,
                    'inventory_value': inventory_value,
                    'is_zero_sale': True,
                })
        zero_sales.sort(key=lambda x: x['inventory_value'], reverse=True)

        return jsonify({
            'period': period,
            'start_date': start_date.isoformat(),
            'end_date': now.isoformat(),
            'total_products': len(result),
            'total_quantity': total_qty,
            'total_amount': total_amount,
            'total_profit': total_profit,
            'top_sellers': result[:10],   # 畅销前10
            'low_sellers': result[-10:][::-1] if len(result) > 10 else list(reversed(result)),  # 销量最低
            'zero_sales': zero_sales[:10],  # 零销量滞销品（按库存价值排序）
        })

    @app.route('/api/product-status', methods=['GET'])
    def get_product_statuses():
        """获取产品状态定义"""
        return jsonify(PRODUCT_STATUS)

    @app.route('/api/stock-movement-types', methods=['GET'])
    def get_stock_movement_types():
        """获取库存变动类型"""
        return jsonify(STOCK_MOVEMENT_TYPES)

    # ========== API: 订单管理 ==========

    @app.route('/api/payment-methods', methods=['GET'])
    def get_payment_methods():
        """收款方式 / 收款状态（元数据）"""
        return jsonify({'methods': PAYMENT_METHODS, 'statuses': PAYMENT_STATUS})

    @app.route('/api/order-status', methods=['GET'])
    def get_order_statuses():
        """获取订单状态定义"""
        return jsonify(ORDER_STATUS)

    @app.route('/api/orders', methods=['GET'])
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

    @app.route('/api/orders/<int:order_id>', methods=['GET'])
    def get_order(order_id):
        """获取订单详情（含产品明细、关联物流）"""
        order = Order.query.get_or_404(order_id)
        return jsonify(order.to_dict(include_items=True, include_customer=True, include_shipment=True))

    @app.route('/api/orders', methods=['POST'])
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

        db.session.commit()
        return jsonify(order.to_dict(include_items=True)), 201

    @app.route('/api/cashier/checkout', methods=['POST'])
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

    @app.route('/api/contracts', methods=['GET'])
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

    @app.route('/api/contracts/<int:contract_id>', methods=['GET'])
    def get_contract(contract_id):
        """合同详情（含附件与回款进度）"""
        contract = Contract.query.get_or_404(contract_id)
        data = contract.to_dict(include_items=True, include_customer=True, include_orders=True)
        data['attachments'] = [a.to_dict() for a in
                               contract.attachments.order_by(ContractAttachment.id.desc()).all()]
        data['payment_summary'] = _contract_payment_summary(contract)
        return jsonify(data)

    @app.route('/api/contracts/defaults', methods=['GET'])
    def contract_defaults():
        """新建合同时的默认值：乙方（供方）抬头、开户信息、条款文案。"""
        return jsonify({
            'party_b': _default_party_b(),
            'terms': CONTRACT_TERMS_DEFAULTS,
            'dispute_options': CONTRACT_DISPUTE_OPTIONS,
        })

    @app.route('/api/contracts', methods=['POST'])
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

    @app.route('/api/contracts/<int:contract_id>', methods=['PUT'])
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

    @app.route('/api/contracts/<int:contract_id>', methods=['DELETE'])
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

    @app.route('/api/contracts/<int:contract_id>/export', methods=['GET'])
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

    @app.route('/api/orders/<int:order_id>', methods=['PUT'])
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

    @app.route('/api/orders/<int:order_id>', methods=['DELETE'])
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
        FundFlow.query.filter_by(order_id=order.id).update(
            {'order_id': None}, synchronize_session=False
        )
        db.session.delete(order)
        db.session.commit()
        return jsonify({'message': '删除成功'})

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

    @app.route('/api/orders/<int:order_id>/contract', methods=['POST'])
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

    @app.route('/api/orders/<int:order_id>/advance', methods=['POST'])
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
            pass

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

        db.session.commit()
        payload = order.to_dict(include_items=True, include_shipment=True)
        if generated_contract:
            payload['contract'] = generated_contract.to_dict(include_items=False)
        return jsonify(payload)

    @app.route('/api/orders/<int:order_id>/cancel', methods=['POST'])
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

    @app.route('/api/orders/stats', methods=['GET'])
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

    @app.route('/api/customers/<int:customer_id>/manager', methods=['PUT'])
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

    @app.route('/api/customers/<int:customer_id>/org-tree', methods=['GET'])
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

    @app.route('/api/customers/<int:customer_id>/careers', methods=['GET'])
    def get_customer_careers(customer_id):
        """获取客户的职业生涯"""
        customer = Customer.query.get_or_404(customer_id)
        careers = customer.careers.all()
        return jsonify([c.to_dict() for c in careers])

    @app.route('/api/customers/<int:customer_id>/careers', methods=['POST'])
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

    @app.route('/api/careers/<int:career_id>', methods=['PUT'])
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

    @app.route('/api/careers/<int:career_id>', methods=['DELETE'])
    def delete_career(career_id):
        """删除职业生涯记录"""
        career = Career.query.get_or_404(career_id)
        db.session.delete(career)
        db.session.commit()
        return jsonify({'message': '已删除'})

    # ========== API: 互动记录 ==========

    @app.route('/api/customers/<int:customer_id>/interactions', methods=['GET'])
    def get_interactions(customer_id):
        """获取客户的互动记录"""
        customer = Customer.query.get_or_404(customer_id)
        interactions = customer.interactions.order_by(Interaction.interaction_date.desc()).all()
        return jsonify([i.to_dict() for i in interactions])

    @app.route('/api/customers/<int:customer_id>/interactions', methods=['POST'])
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

    @app.route('/api/interactions/<int:interaction_id>', methods=['DELETE'])
    def delete_interaction(interaction_id):
        """删除互动记录"""
        interaction = Interaction.query.get_or_404(interaction_id)
        db.session.delete(interaction)
        db.session.commit()
        return jsonify({'message': '删除成功'})

    # ========== API: 统计 ==========

    @app.route('/api/stats', methods=['GET'])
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

    @app.route('/api/member-levels', methods=['GET'])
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

    @app.route('/api/members', methods=['GET'])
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

    @app.route('/api/members', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>', methods=['GET'])
    def get_member(member_id):
        """会员详情（含最近流水）"""
        member = Member.query.get_or_404(member_id)
        return jsonify(member.to_dict(include_customer=True, include_transactions=True, tx_limit=30))

    @app.route('/api/members/<int:member_id>', methods=['PUT'])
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

    @app.route('/api/members/<int:member_id>/recalc', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>', methods=['DELETE'])
    def delete_member(member_id):
        """注销会员卡（有余额时不允许直接删除）"""
        member = Member.query.get_or_404(member_id)
        if round(member.balance or 0, 2) != 0:
            return jsonify({'error': f'该会员卡还有余额 ¥{member.balance:.2f}，请先退款清零后再注销'}), 400
        db.session.delete(member)
        db.session.commit()
        return jsonify({'message': '会员卡已注销'})

    @app.route('/api/members/<int:member_id>/recharge', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>/consume', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>/refund', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>/adjust', methods=['POST'])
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

    @app.route('/api/members/<int:member_id>/transactions', methods=['GET'])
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

    @app.route('/api/members/stats', methods=['GET'])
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

    @app.route('/api/customers/<int:customer_id>/member', methods=['GET'])
    def get_customer_member(customer_id):
        """按客户查会员卡（客户详情页 / 收银台用），无卡返回 member=null"""
        customer = Customer.query.get_or_404(customer_id)
        if not customer.member_card:
            return jsonify({'member': None})
        return jsonify({'member': customer.member_card.to_dict(include_customer=True)})

    # ==========================================================
    # ========== API: 合同 → 订单 & 到期提醒 ====================
    # ==========================================================

    @app.route('/api/contracts/expiring', methods=['GET'])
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

    @app.route('/api/contracts/<int:contract_id>/generate-order', methods=['POST'])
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

    @app.route('/api/dashboard/summary', methods=['GET'])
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

    @app.route('/api/data/overview', methods=['GET'])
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

    def _account_sums(account_id):
        """返回 (流入合计, 流出合计)。"""
        def _sum(column):
            return float(db.session.query(
                db.func.coalesce(db.func.sum(FundFlow.amount), 0)
            ).filter(column == account_id).scalar() or 0)
        return _sum(FundFlow.to_account_id), _sum(FundFlow.from_account_id)

    def _account_balance(account):
        in_total, out_total = _account_sums(account.id)
        return float(account.opening_balance or 0) + in_total - out_total

    @app.route('/api/accounts', methods=['GET'])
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
                'directions': FUND_DIRECTIONS,
                'categories': FUND_CATEGORIES,
                'methods': FUND_METHODS,
            },
        })

    @app.route('/api/accounts', methods=['POST'])
    def create_account():
        data = request.get_json() or {}
        name = (data.get('name') or '').strip()
        if not name:
            return jsonify({'error': '账户名称不能为空'}), 400

        kind = data.get('kind') if data.get('kind') in ('own', 'external') else 'own'
        holder = data.get('holder') if data.get('holder') in ('company', 'personal') else 'company'

        opening_balance = _parse_amount(data.get('opening_balance') or 0)
        if opening_balance is None:
            return jsonify({'error': '期初余额格式不正确'}), 400

        account = Account(
            name=name,
            kind=kind,
            holder=holder,
            company_name=(data.get('company_name') or '').strip(),
            bank_name=(data.get('bank_name') or '').strip(),
            account_no=(data.get('account_no') or '').strip(),
            contact=(data.get('contact') or '').strip(),
            customer_id=data.get('customer_id') or None,
            opening_balance=opening_balance,
            status='active',
            notes=data.get('notes') or '',
        )
        db.session.add(account)
        db.session.commit()
        return jsonify(account.to_dict(balance=float(account.opening_balance or 0))), 201

    @app.route('/api/accounts/<int:account_id>', methods=['PUT'])
    def update_account(account_id):
        account = Account.query.get_or_404(account_id)
        data = request.get_json() or {}
        for field in ('name', 'company_name', 'bank_name', 'account_no', 'contact', 'notes'):
            if field in data:
                setattr(account, field, (data[field] or '').strip())
        if data.get('holder') in ('company', 'personal'):
            account.holder = data['holder']
        if data.get('status') in ('active', 'archived'):
            account.status = data['status']
        if 'customer_id' in data:
            account.customer_id = data['customer_id'] or None
        if 'opening_balance' in data:
            opening_balance = _parse_amount(data.get('opening_balance') or 0)
            if opening_balance is None:
                return jsonify({'error': '期初余额格式不正确'}), 400
            account.opening_balance = opening_balance
        account.updated_at = now_cn()
        db.session.commit()
        return jsonify(account.to_dict(balance=_account_balance(account)))

    @app.route('/api/accounts/<int:account_id>', methods=['DELETE'])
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

    @app.route('/api/fund-flows', methods=['GET'])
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
        if direction in ('in', 'out', 'internal'):
            query = query.filter(FundFlow.direction == direction)

        keyword = (request.args.get('keyword') or '').strip()
        if keyword:
            like = f'%{keyword}%'
            query = query.filter(db.or_(FundFlow.note.like(like),
                                        FundFlow.reference_no.like(like),
                                        FundFlow.flow_no.like(like)))

        page = max(1, request.args.get('page', 1, type=int))
        per_page = min(200, max(1, request.args.get('per_page', 30, type=int)))
        total = query.count()
        flows = query.order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()) \
            .offset((page - 1) * per_page).limit(per_page).all()

        # 选中过滤条件下的流入/流出合计
        filtered_in = sum(f.amount or 0 for f in query.all() if f.direction == 'in')

        return jsonify({
            'flows': [f.to_dict() for f in flows],
            'total': total,
            'page': page,
            'pages': (total + per_page - 1) // per_page,
            'per_page': per_page,
            'sum_in': round(float(filtered_in), 2),
        })

    @app.route('/api/fund-flows', methods=['POST'])
    def create_fund_flow():
        data = request.get_json() or {}

        direction = data.get('direction')
        if direction not in ('in', 'out', 'internal'):
            return jsonify({'error': '请选择类型：收款 / 付款 / 内部调拨'}), 400

        amount = _parse_amount(data.get('amount'))
        if amount is None:
            return jsonify({'error': '金额格式不正确'}), 400
        if amount <= 0:
            return jsonify({'error': '金额必须大于 0'}), 400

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

        flow_date = now_cn().date()
        if data.get('flow_date'):
            try:
                flow_date = datetime.strptime(data['flow_date'], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({'error': '日期格式应为 YYYY-MM-DD'}), 400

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

        db.session.commit()
        return jsonify(flow.to_dict()), 201

    @app.route('/api/fund-flows/<int:flow_id>', methods=['DELETE'])
    def delete_fund_flow(flow_id):
        flow = FundFlow.query.get_or_404(flow_id)
        db.session.delete(flow)
        db.session.commit()
        return jsonify({'message': '流水已删除'})

    @app.route('/api/export/fund-flows.csv', methods=['GET'])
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

    @app.route('/api/customer-prices', methods=['GET'])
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

    @app.route('/api/customer-prices', methods=['POST'])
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

    @app.route('/api/customer-prices/<int:price_id>', methods=['PUT'])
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

    @app.route('/api/customer-prices/<int:price_id>', methods=['DELETE'])
    def delete_customer_price(price_id):
        row = CustomerPrice.query.get_or_404(price_id)
        db.session.delete(row)
        db.session.commit()
        return jsonify({'message': '已删除'})

    @app.route('/api/backup/db', methods=['GET'])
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

    @app.route('/api/export/customers.csv', methods=['GET'])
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

    @app.route('/api/export/orders.csv', methods=['GET'])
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

    @app.route('/api/export/products.csv', methods=['GET'])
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

    @app.route('/api/export/members.csv', methods=['GET'])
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

    @app.route('/api/export/template/<kind>.csv', methods=['GET'])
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

    @app.route('/api/export/template/<kind>.xlsx', methods=['GET'])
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

    @app.route('/api/import/customers', methods=['POST'])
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

    @app.route('/api/import/products', methods=['POST'])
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

    @app.route('/api/orders/<int:order_id>/payments', methods=['GET'])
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

    @app.route('/api/orders/<int:order_id>/payments', methods=['POST'])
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

    @app.route('/api/orders/<int:order_id>/due-date', methods=['PUT'])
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

    @app.route('/api/payments/<int:payment_id>', methods=['DELETE'])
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

    @app.route('/api/orders/<int:order_id>/refunds', methods=['POST'])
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

    @app.route('/api/customers/<int:customer_id>/statement', methods=['GET'])
    def customer_statement(customer_id):
        """客户对账单：应收 / 已收 / 逾期 + 订单与收款明细"""
        customer = Customer.query.get_or_404(customer_id)

        orders = Order.query.filter(
            Order.customer_id == customer.id,
            Order.status != 'cancelled',
        ).order_by(Order.order_date.desc()).all()

        payments = Payment.query.filter_by(customer_id=customer.id) \
            .order_by(Payment.paid_at.desc(), Payment.id.desc()).limit(50).all()

        contracts = Contract.query.filter_by(customer_id=customer.id) \
            .order_by(Contract.created_at.desc()).all()

        order_total = round(sum(o.total_amount or 0 for o in orders), 2)
        received = round(sum(o.received_amount or 0 for o in orders), 2)
        overdue = round(sum(
            (o.total_amount or 0) - (o.received_amount or 0)
            for o in orders if o.overdue_days > 0
        ), 2)

        member = customer.member_card
        return jsonify({
            'customer': {
                'id': customer.id,
                'name': customer.name,
                'company': customer.company,
                'phone': customer.phone,
            },
            'summary': {
                'order_total': order_total,
                'contract_total': round(sum(c.total_amount or 0 for c in contracts), 2),
                'received': received,
                'receivable': round(order_total - received, 2),
                'overdue': overdue,
                'order_count': len(orders),
                'unpaid_count': len([o for o in orders if o.payment_status != 'paid']),
                'credit_limit': member.get_level_info().get('credit_limit', 0) if member else 0,
                'payment_days': member.get_level_info().get('payment_days', 0) if member else 0,
            },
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
            'payments': [p.to_dict() for p in payments],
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

    @app.route('/api/finance/summary', methods=['GET'])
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

    @app.route('/api/followups', methods=['GET'])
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

    def _followup_summary():
        now = now_cn()
        today_end = datetime(now.year, now.month, now.day, 23, 59, 59)
        pending = FollowUp.query.filter(FollowUp.status == 'pending')
        return {
            'pending': pending.count(),
            'overdue': pending.filter(FollowUp.due_at.isnot(None), FollowUp.due_at < now).count(),
            'today': pending.filter(FollowUp.due_at.isnot(None), FollowUp.due_at <= today_end).count(),
        }

    @app.route('/api/followups', methods=['POST'])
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

    @app.route('/api/followups/<int:followup_id>', methods=['PUT'])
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

    @app.route('/api/followups/<int:followup_id>', methods=['DELETE'])
    def delete_followup(followup_id):
        followup = FollowUp.query.get_or_404(followup_id)
        db.session.delete(followup)
        db.session.commit()
        return jsonify({'message': '已删除'})

    # ==========================================================
    # ========== 提醒中心 ======================================
    # ==========================================================

    @app.route('/api/reminders', methods=['GET'])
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

    def _contract_upload_dir():
        path = os.path.join(app.config['DATA_DIR'], 'uploads', 'contracts')
        os.makedirs(path, exist_ok=True)
        return path

    @app.route('/api/contracts/<int:contract_id>/attachments', methods=['GET'])
    def list_contract_attachments(contract_id):
        Contract.query.get_or_404(contract_id)
        items = ContractAttachment.query.filter_by(contract_id=contract_id) \
            .order_by(ContractAttachment.id.desc()).all()
        return jsonify({'attachments': [a.to_dict() for a in items]})

    @app.route('/api/contracts/<int:contract_id>/attachments', methods=['POST'])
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

    @app.route('/api/contracts/attachments/<int:attachment_id>/download', methods=['GET'])
    def download_contract_attachment(attachment_id):
        attachment = ContractAttachment.query.get_or_404(attachment_id)
        path = os.path.join(_contract_upload_dir(), attachment.stored_name)
        if not os.path.exists(path):
            return jsonify({'error': '文件已丢失'}), 404
        return send_file(path, as_attachment=True, download_name=attachment.filename or 'attachment')

    @app.route('/api/contracts/attachments/<int:attachment_id>', methods=['DELETE'])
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

    @app.route('/api/employees/positions', methods=['GET'])
    def get_employee_positions():
        return jsonify({
            'positions': EMPLOYEE_POSITIONS,
            'statuses': EMPLOYEE_STATUS,
            'approval_statuses': APPROVAL_STATUS,
        })

    @app.route('/api/employees', methods=['GET'])
    def list_employees():
        include_inactive = request.args.get('all') == '1'
        query = Employee.query
        if not include_inactive:
            query = query.filter(Employee.status == 'active')
        employees = query.order_by(Employee.status.asc(), Employee.id.asc()).all()

        _, _, month = _month_range(request.args.get('month'))
        start, end, _ = _month_range(request.args.get('month'))

        rows = []
        for e in employees:
            data = e.to_dict()
            data['metrics'] = _employee_metrics(e, start, end)
            data['customer_total'] = Customer.query.filter_by(owner_id=e.id).count()
            rows.append(data)

        return jsonify({'employees': rows, 'month': month})

    @app.route('/api/employees', methods=['POST'])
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

    @app.route('/api/employees/<int:employee_id>', methods=['PUT'])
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

    @app.route('/api/employees/<int:employee_id>', methods=['DELETE'])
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

    @app.route('/api/team/overview', methods=['GET'])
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

    @app.route('/api/payroll', methods=['GET'])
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

    @app.route('/api/payroll/export', methods=['GET'])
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

    @app.route('/api/approvals', methods=['GET'])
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

    @app.route('/api/approvals/<int:approval_id>/decide', methods=['POST'])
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

    @app.route('/api/budgets/<month_key>', methods=['GET'])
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

    @app.route('/api/budgets/<month_key>', methods=['PUT'])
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

    @app.route('/api/budgets', methods=['GET'])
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

    @app.route('/api/budgets', methods=['PUT'])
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

    @app.route('/api/expenses', methods=['GET'])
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

    @app.route('/api/expenses', methods=['POST'])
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

    @app.route('/api/expenses/<int:expense_id>', methods=['PUT'])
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

    @app.route('/api/expenses/<int:expense_id>/pay', methods=['POST'])
    def pay_expense(expense_id):
        """标记支出已付款（应付账款结清）"""
        expense = Expense.query.get_or_404(expense_id)
        expense.paid = True
        expense.paid_at = now_cn()
        db.session.commit()
        return jsonify({'success': True, 'expense': expense.to_dict()})

    @app.route('/api/expenses/<int:expense_id>', methods=['DELETE'])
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

    @app.route('/api/finance/overview', methods=['GET'])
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

    @app.route('/api/finance/trend', methods=['GET'])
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

    @app.route('/api/plans/<month_key>', methods=['GET'])
    def get_month_plan(month_key):
        plan = MonthlyPlan.query.filter_by(month=month_key).first()
        return jsonify({'plan': plan.to_dict() if plan else None})

    @app.route('/api/plans/<month_key>', methods=['PUT'])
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

    @app.route('/api/finance/export', methods=['GET'])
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

    return app


if __name__ == '__main__':
    app = create_app()
    # 端口/调试可通过环境变量覆盖，默认保持原来的 5001 + debug
    port = int(os.environ.get('PORT', 5001))
    debug = os.environ.get('FLASK_DEBUG', '1') != '0'
    app.run(debug=debug, host=os.environ.get('HOST', '0.0.0.0'), port=port)

"""启动时执行的幂等数据迁移。

原则：
- 只在应用启动时跑一次，重复启动不会重复转换（用 SQLite 的 PRAGMA user_version 记录版本）；
- 只做「可重复执行且不丢数据」的原地转换，不做删表重建；
- 每一步失败只打印告警，不阻塞应用启动（与项目原有迁移风格保持一致）。

版本历史：
- v1：历史时间从 UTC 平移到北京时间（代码仍在 app.py 中）
- v2：金额字段统一四舍五入到 2 位小数（配合 models.Money 类型）
"""

from sqlalchemy import inspect, text
from sqlalchemy.schema import CreateTable

SCHEMA_VERSION = 2

# 需要做「2 位小数」规范化的金额列（与 models.py 中 Money 类型字段一一对应）
MONEY_COLUMNS = [
    ('customer', 'estimated_value'),
    ('shipment', 'cost'),
    ('career', 'salary'),
    ('product', 'cost_price'),
    ('product', 'list_price'),
    ('product', 'selling_price'),
    ('product', 'shipped_amount'),
    ('stock_movement', 'unit_price'),
    ('stock_movement', 'total_amount'),
    ('contract', 'total_amount'),
    ('orders', 'subtotal'),
    ('orders', 'discount'),
    ('orders', 'shipping_fee'),
    ('orders', 'total_amount'),
    ('orders', 'member_paid'),
    ('orders', 'received_amount'),
    ('order_item', 'unit_price'),
    ('order_item', 'subtotal'),
    ('member', 'balance'),
    ('member', 'total_recharge'),
    ('member', 'total_bonus'),
    ('member', 'total_consumed'),
    ('member_transaction', 'amount'),
    ('member_transaction', 'bonus'),
    ('member_transaction', 'balance_after'),
    ('payment', 'amount'),
    ('employee', 'base_salary'),
    ('employee', 'bonus'),
    ('approval', 'discount_amount'),
    ('approval', 'original_amount'),
    ('approval', 'final_amount'),
    ('expense', 'amount'),
    ('monthly_plan', 'planned_purchase'),
    ('monthly_plan', 'planned_revenue'),
    ('budget', 'amount'),
    ('return_item', 'unit_price'),
]


def get_schema_version(db):
    return db.session.execute(text('PRAGMA user_version')).scalar() or 0


def set_schema_version(db, version):
    db.session.execute(text(f'PRAGMA user_version = {int(version)}'))
    db.session.commit()


def round_money_columns(db, log=print):
    """把已有库里的金额列四舍五入到 2 位小数（原地 UPDATE，不丢数据）。"""
    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())
    updated = 0
    for table, column in MONEY_COLUMNS:
        if table not in existing_tables:
            continue
        cols = {c['name'] for c in inspector.get_columns(table)}
        if column not in cols:
            continue
        try:
            result = db.session.execute(text(
                f'UPDATE "{table}" SET "{column}" = ROUND("{column}", 2) '
                f'WHERE "{column}" IS NOT NULL'
            ))
            updated += result.rowcount or 0
        except Exception as exc:  # 单列失败不影响其它列
            db.session.rollback()
            log(f'[迁移] 金额规范化跳过 {table}.{column}: {exc}')
    db.session.commit()
    if updated:
        log(f'[迁移] 已把 {updated} 个金额值规范化为 2 位小数')
    return updated


def ensure_customer_merge_schema(db, log=print):
    """把原「合作组织 partner_org」并入客户 customer（幂等）。

    - customer 增补 org_code / credit_code / org_type / 法人 / 税务地址电话；
    - 把 partner_org 的历史记录匹配或新建为客户；
    - account.customer_id、business_case.partner_org_id、advance.partner_org_id
      统一回填为客户 ID；
    - 新建 customer_manager 承接原 partner_org_manager 的经理绑定；
    - shipment 增加 case_id，物流单直接挂业务结算单。
    """
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    if 'customer' not in tables:
        return

    # 迁移期间关闭外键校验：business_case/advance 的旧外键仍指向 partner_org
    try:
        db.session.execute(text('PRAGMA foreign_keys=OFF'))
        db.session.commit()
    except Exception as exc:
        log(f'[迁移] 关闭外键校验失败（继续）: {exc}')

    customer_columns = {
        'org_code': 'VARCHAR(50)',
        'credit_code': 'VARCHAR(18)',
        'org_type': "VARCHAR(20) DEFAULT 'customer'",
        'legal_person': "VARCHAR(100) DEFAULT ''",
        'tax_address': "VARCHAR(300) DEFAULT ''",
        'tax_phone': "VARCHAR(50) DEFAULT ''",
    }
    existing = {c['name'] for c in inspect(db.engine).get_columns('customer')}
    for name, ddl in customer_columns.items():
        if name in existing:
            continue
        try:
            db.session.execute(text(f'ALTER TABLE customer ADD COLUMN "{name}" {ddl}'))
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 补列跳过 customer.{name}: {exc}')
    db.session.commit()

    # 物流单挂结算单
    if 'shipment' in tables:
        shipment_cols = {c['name'] for c in inspect(db.engine).get_columns('shipment')}
        if 'case_id' not in shipment_cols:
            try:
                db.session.execute(text('ALTER TABLE shipment ADD COLUMN case_id INTEGER'))
            except Exception as exc:
                db.session.rollback()
                log(f'[迁移] 补列跳过 shipment.case_id: {exc}')
        db.session.commit()

    # 客户经理绑定关系表
    try:
        db.session.execute(text('''
            CREATE TABLE IF NOT EXISTS customer_manager (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                employee_id INTEGER NOT NULL,
                start_date DATE,
                end_date DATE,
                is_primary BOOLEAN DEFAULT 0,
                created_at DATETIME
            )
        '''))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        log(f'[迁移] 创建 customer_manager 失败: {exc}')

    # 历史合作组织 → 客户
    org_map = {}
    if 'partner_org' in tables:
        try:
            org_rows = db.session.execute(text('SELECT * FROM partner_org')).mappings().all()
        except Exception as exc:
            org_rows = []
            log(f'[迁移] 读取 partner_org 失败: {exc}')

        for row in org_rows:
            credit_code = (row.get('credit_code') or '').strip().upper()
            org_name = (row.get('name') or '').strip()
            customer_id = None
            if credit_code:
                found = db.session.execute(text(
                    'SELECT id FROM customer WHERE credit_code = :code OR tax_no = :code LIMIT 1'
                ), {'code': credit_code}).scalar()
                customer_id = found
            if not customer_id and org_name:
                found = db.session.execute(text(
                    'SELECT id FROM customer WHERE company = :name OR name = :name LIMIT 1'
                ), {'name': org_name}).scalar()
                customer_id = found

            if customer_id:
                db.session.execute(text('''
                    UPDATE customer SET
                        org_code = COALESCE(org_code, :org_code),
                        credit_code = COALESCE(credit_code, :credit_code),
                        org_type = COALESCE(org_type, :org_type),
                        legal_person = CASE WHEN legal_person IS NULL OR legal_person = ''
                                            THEN :legal_person ELSE legal_person END,
                        tax_address = CASE WHEN tax_address IS NULL OR tax_address = ''
                                           THEN :tax_address ELSE tax_address END,
                        tax_phone = CASE WHEN tax_phone IS NULL OR tax_phone = ''
                                         THEN :tax_phone ELSE tax_phone END,
                        owner_id = COALESCE(owner_id, :manager_id),
                        company = COALESCE(NULLIF(company, ''), :name)
                    WHERE id = :id
                '''), {
                    'org_code': row.get('org_code'), 'credit_code': credit_code or None,
                    'org_type': row.get('org_type') or 'customer',
                    'legal_person': row.get('legal_person') or '',
                    'tax_address': row.get('tax_address') or '',
                    'tax_phone': row.get('tax_phone') or '',
                    'manager_id': row.get('manager_id'), 'name': org_name,
                    'id': customer_id,
                })
            else:
                result = db.session.execute(text('''
                    INSERT INTO customer
                        (name, company, tax_no, org_code, credit_code, org_type,
                         legal_person, tax_address, tax_phone, owner_id, status,
                         sales_stage, notes, created_at, updated_at)
                    VALUES
                        (:name, :company, :tax_no, :org_code, :credit_code, :org_type,
                         :legal_person, :tax_address, :tax_phone, :manager_id, :status,
                         'won', :notes, :created_at, :updated_at)
                '''), {
                    'name': org_name, 'company': org_name,
                    'tax_no': credit_code or '',
                    'org_code': row.get('org_code'), 'credit_code': credit_code or None,
                    'org_type': row.get('org_type') or 'customer',
                    'legal_person': row.get('legal_person') or '',
                    'tax_address': row.get('tax_address') or '',
                    'tax_phone': row.get('tax_phone') or '',
                    'manager_id': row.get('manager_id'),
                    'status': 'inactive' if row.get('status') == 'inactive' else 'active',
                    'notes': row.get('remark') or '',
                    'created_at': row.get('created_at'), 'updated_at': row.get('updated_at'),
                })
                customer_id = result.lastrowid
            org_map[row['id']] = customer_id
        db.session.commit()

    # 回填外键：账户 / 结算单 / 垫付
    if org_map:
        for org_id, customer_id in org_map.items():
            if 'account' in tables:
                try:
                    db.session.execute(text(
                        'UPDATE account SET customer_id = :cid '
                        'WHERE partner_org_id = :oid AND (customer_id IS NULL OR customer_id = 0)'
                    ), {'cid': customer_id, 'oid': org_id})
                except Exception as exc:
                    log(f'[迁移] 回填 account 失败 org={org_id}: {exc}')
            if 'business_case' in tables:
                try:
                    db.session.execute(text(
                        'UPDATE business_case SET partner_org_id = :cid WHERE partner_org_id = :oid'
                    ), {'cid': customer_id, 'oid': org_id})
                except Exception as exc:
                    log(f'[迁移] 回填 business_case 失败 org={org_id}: {exc}')
            if 'advance' in tables:
                try:
                    db.session.execute(text(
                        'UPDATE advance SET partner_org_id = :cid WHERE partner_org_id = :oid'
                    ), {'cid': customer_id, 'oid': org_id})
                except Exception as exc:
                    log(f'[迁移] 回填 advance 失败 org={org_id}: {exc}')
        db.session.commit()

    # 历史经理绑定关系
    if 'partner_org_manager' in tables and org_map:
        try:
            links = db.session.execute(text('SELECT * FROM partner_org_manager')).mappings().all()
            for link in links:
                customer_id = org_map.get(link.get('partner_org_id'))
                if not customer_id:
                    continue
                exists = db.session.execute(text(
                    'SELECT id FROM customer_manager WHERE customer_id = :cid '
                    'AND employee_id = :eid AND start_date IS :sd LIMIT 1'
                ), {'cid': customer_id, 'eid': link.get('employee_id'),
                    'sd': link.get('start_date')}).scalar()
                if exists:
                    continue
                db.session.execute(text('''
                    INSERT INTO customer_manager
                        (customer_id, employee_id, start_date, end_date, is_primary, created_at)
                    VALUES (:cid, :eid, :start_date, :end_date, :is_primary, :created_at)
                '''), {
                    'cid': customer_id, 'eid': link.get('employee_id'),
                    'start_date': link.get('start_date'), 'end_date': link.get('end_date'),
                    'is_primary': link.get('is_primary') or 0,
                    'created_at': link.get('created_at'),
                })
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 迁移经理绑定失败: {exc}')

    # 索引
    indexes = [
        ('ix_customer_org_code', 'customer', 'org_code', False),
        ('ix_customer_credit_code', 'customer', 'credit_code', False),
        ('ix_customer_org_type', 'customer', 'org_type', False),
        ('ix_customer_manager_customer', 'customer_manager', 'customer_id', False),
        ('ix_customer_manager_employee', 'customer_manager', 'employee_id', False),
        ('ix_shipment_case_id', 'shipment', 'case_id', False),
        ('ix_account_customer_id', 'account', 'customer_id', False),
    ]
    refreshed = inspect(db.engine)
    current_tables = set(refreshed.get_table_names())
    for index_name, table, columns, unique in indexes:
        if table not in current_tables:
            continue
        try:
            db.session.execute(text(
                f'CREATE {"UNIQUE " if unique else ""}INDEX IF NOT EXISTS "{index_name}" '
                f'ON "{table}" ({columns})'
            ))
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 建索引跳过 {index_name}: {exc}')
    db.session.commit()

    # 恢复外键校验
    try:
        db.session.execute(text('PRAGMA foreign_keys=ON'))
        db.session.commit()
    except Exception as exc:
        log(f'[迁移] 恢复外键校验失败: {exc}')


def repair_legacy_partner_org_fks(db, log=print):
    """修复历史库里仍指向 partner_org 的旧外键（幂等、保留数据）。

    客户/合作组织合并后，business_case / advance / partner_org_manager 的
    partner_org_id 在模型里已改指向 customer(id)，但 SQLite 无法用 ALTER 改外键，
    老库物理表仍指向 partner_org(id)，代码写入 customer 的 id 就触发外键错误。
    用当前模型定义重建这三张表；仅检测到旧外键时才动手，重复执行无副作用。
    """
    from sqlalchemy.schema import CreateTable

    inspector = inspect(db.engine)
    existing = set(inspector.get_table_names())

    # 只处理这三张「合并前指向 partner_org、合并后应指向 customer」的表
    targets = ('business_case', 'advance', 'partner_org_manager')
    need_fix = []
    for name in targets:
        if name not in existing:
            continue
        row = db.session.execute(text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=:n"
        ), {'n': name}).fetchone()
        if row and row[0] and 'references partner_org' in row[0].lower():
            need_fix.append(name)
    if not need_fix:
        return

    log(f'[迁移] 检测到历史外键指向 partner_org 的旧表：{", ".join(need_fix)}，开始重建')

    # SQLite 必须在事务之外关闭外键，逐连接生效
    db.session.commit()
    db.session.execute(text('PRAGMA foreign_keys=OFF'))
    db.session.commit()
    try:
        for name in need_fix:
            table_obj = db.Model.metadata.tables.get(name)
            tmp = f'__migrate_{name}'
            if table_obj is None:
                # 模型已废弃该表（如 partner_org_manager），确认无数据后直接删
                cnt = db.session.execute(text(f'SELECT COUNT(*) FROM "{name}"')).scalar()
                if cnt:
                    log(f'[迁移] {name} 已废弃但仍有 {cnt} 条数据，跳过删除以免丢数据')
                    continue
                db.session.execute(text(f'DROP TABLE "{name}"'))
                log(f'[迁移] 已删除废弃空表 {name}')
                db.session.commit()
                continue

            old_cols = [c['name'] for c in inspector.get_columns(name)]
            # 用模型定义建临时表（外键已正确指向 customer）
            create_sql = str(CreateTable(table_obj).compile(db.engine))
            create_sql = create_sql.replace(f'CREATE TABLE {name}', f'CREATE TABLE {tmp}', 1)
            # 建表 SQL 里的索引名可能冲突，去掉内联 INDEX 由后面统一处理；此处模型无内联索引
            db.session.execute(text(f'DROP TABLE IF EXISTS "{tmp}"'))
            db.session.execute(text(create_sql))
            # 按交集列拷贝数据
            new_cols = {c['name'] for c in inspect(db.engine).get_columns(tmp)}
            common = [c for c in old_cols if c in new_cols]
            if common:
                cols = ', '.join(f'"{c}"' for c in common)
                db.session.execute(text(
                    f'INSERT INTO "{tmp}" ({cols}) SELECT {cols} FROM "{name}"'
                ))
            db.session.execute(text(f'DROP TABLE "{name}"'))
            db.session.execute(text(f'ALTER TABLE "{tmp}" RENAME TO "{name}"'))
            db.session.commit()
            log(f'[迁移] 已重建 {name}（{len(common)} 列，外键指向 customer）')
    except Exception as exc:
        db.session.rollback()
        log(f'[迁移] 重建外键失败（不阻塞启动）: {exc}')
    finally:
        try:
            db.session.execute(text('PRAGMA foreign_keys=ON'))
            db.session.commit()
        except Exception as exc:
            log(f'[迁移] 恢复外键校验失败: {exc}')


def run_startup_migrations(db, log=print):
    """在应用启动时调用（调用方需已进入 Flask app context）。"""
    try:
        version = get_schema_version(db)
    except Exception as exc:
        log(f'[迁移] 读取数据库版本失败，跳过: {exc}')
        return

    if version < 2:
        try:
            round_money_columns(db, log=log)
            set_schema_version(db, SCHEMA_VERSION)
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 金额规范化失败（不阻塞启动）: {exc}')


def ensure_funds_schema(db, log=print):
    """资金账户四流合一：给旧库补列并建索引（幂等，可重复执行）。

    db.create_all() 只会建新表，不会给已存在的 account / fund_flow 加列，
    所以旧库升级必须先补列，再创建索引。
    """
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    new_columns = {
        'account': {
            'partner_org_id': 'INTEGER',
            'bank_branch': "VARCHAR(200) DEFAULT ''",
            'account_type': "VARCHAR(20) DEFAULT 'public'",
            'is_default': 'BOOLEAN DEFAULT 0',
            'attachments': "TEXT DEFAULT ''",
        },
        'fund_flow': {
            'bank_serial_no': 'VARCHAR(100)',
            'fund_type': "VARCHAR(30) DEFAULT 'other'",
            'case_id': 'INTEGER',
            'advance_id': 'INTEGER',
            'payer_type': "VARCHAR(20) DEFAULT ''",
            'payee_type': "VARCHAR(20) DEFAULT ''",
            'payer_name': "VARCHAR(200) DEFAULT ''",
            'payee_name': "VARCHAR(200) DEFAULT ''",
            'manager_id': 'INTEGER',
            'reconciliation_status': "VARCHAR(20) DEFAULT 'unmatched'",
            'status': "VARCHAR(20) DEFAULT 'confirmed'",
            'created_by': "VARCHAR(100) DEFAULT ''",
            'reviewed_by': "VARCHAR(100) DEFAULT ''",
            'attachment': "TEXT DEFAULT ''",
            'updated_at': 'DATETIME',
        },
    }

    for table, columns in new_columns.items():
        if table not in tables:
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name in existing:
                continue
            try:
                db.session.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}'))
            except Exception as exc:
                db.session.rollback()
                log(f'[迁移] 补列跳过 {table}.{name}: {exc}')
        db.session.commit()

    indexes = [
        ('ix_account_partner_org_id', 'account', 'partner_org_id', False),
        ('uq_account_partner_bank_no', 'account', 'partner_org_id, bank_name, account_no', True),
        ('ix_fund_flow_case_id', 'fund_flow', 'case_id', False),
        ('ix_fund_flow_advance_id', 'fund_flow', 'advance_id', False),
        ('ix_fund_flow_manager_id', 'fund_flow', 'manager_id', False),
        ('ix_fund_flow_fund_type', 'fund_flow', 'fund_type', False),
        ('ix_fund_flow_reconciliation', 'fund_flow', 'reconciliation_status', False),
        ('ix_fund_flow_status', 'fund_flow', 'status', False),
        ('ix_fund_flow_bank_serial', 'fund_flow', 'bank_serial_no', True),
    ]
    refreshed = inspect(db.engine)
    for index_name, table, columns, unique in indexes:
        if table not in set(refreshed.get_table_names()):
            continue
        try:
            db.session.execute(text(
                f'CREATE {"UNIQUE " if unique else ""}INDEX IF NOT EXISTS "{index_name}" '
                f'ON "{table}" ({columns})'
            ))
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 建索引跳过 {index_name}: {exc}')
    db.session.commit()


def ensure_contacts_schema(db, log=print):
    """联系人：把老客户记录里的「人」信息迁移成首要联系人（幂等）。

    create_all() 会建 contact 表；这里负责把历史上混在 customer 表里的
    name/title/phone/email 拆成一条 Contact，避免老数据丢失。
    只对「尚无任何联系人」的客户迁移，重复执行不会重复生成。
    """
    from models import Contact, Customer

    inspector = inspect(db.engine)
    if 'contact' not in inspector.get_table_names():
        # 理论上 create_all 已建表；兜底跳过，避免误建
        return

    customers = Customer.query.all()
    migrated = 0
    for c in customers:
        if Contact.query.filter_by(customer_id=c.id).first():
            continue  # 已有联系人（含手工建的），不覆盖
        # 只有当这个客户确实带着人的信息时才迁移，避免生成一堆空壳联系人
        has_person = any([(c.name or '').strip(), (c.phone or '').strip(),
                          (c.mobile if hasattr(c, 'mobile') else '') and
                          str(getattr(c, 'mobile', '')).strip(),
                          (c.email or '').strip(), (c.title or '').strip()])
        if not has_person or not (c.name or '').strip():
            continue
        try:
            db.session.add(Contact(
                customer_id=c.id,
                name=c.name,
                title=(c.title or '').strip(),
                phone=(c.phone or '').strip(),
                email=(c.email or '').strip(),
                role='business',
                is_primary=True,
                notes='由原客户记录自动迁移',
            ))
            migrated += 1
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 客户 {c.id} 联系人迁移跳过: {exc}')
    try:
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        log(f'[迁移] 联系人迁移提交失败: {exc}')
        return
    if migrated:
        log(f'[迁移] 已从原客户记录迁移 {migrated} 条首要联系人')


def ensure_profile_grade_schema(db, log=print):
    """人物画像 A-F 评级：给旧库补 grade / grade_locked 列（幂等）。"""
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    table = 'customer_profile'
    if table not in tables:
        return
    existing = {c['name'] for c in inspector.get_columns(table)}
    new_columns = {
        'grade': "VARCHAR(2) DEFAULT ''",
        'grade_locked': 'BOOLEAN DEFAULT 0',
    }
    changed = False
    for name, ddl in new_columns.items():
        if name in existing:
            continue
        try:
            db.session.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}'))
            changed = True
        except Exception as exc:
            db.session.rollback()
            log(f'[迁移] 补列跳过 {table}.{name}: {exc}')
    if changed:
        db.session.commit()
        log('[迁移] 人物画像评级字段已补齐')

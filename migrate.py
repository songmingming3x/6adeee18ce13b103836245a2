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

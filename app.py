import os
from datetime import timedelta

from flask import Flask, g, jsonify, render_template
from sqlalchemy import event
from config import Config
from migrate import (ensure_contacts_schema, ensure_customer_merge_schema,
                     ensure_funds_schema, ensure_profile_grade_schema,
                     repair_legacy_partner_org_fks, run_startup_migrations)
from models import db, Tag, User

# 错误处理器（404/405/400/500）复用的判定小工具
from blueprints.common import _is_api_request, _template_exists, record_operation


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # 登录会话：仅服务端存储用户 ID，Cookie 不可被 JS 读取
    app.config.setdefault('SESSION_COOKIE_HTTPONLY', True)
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)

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

        # ===== 人物画像评级：补 grade / grade_locked 列（幂等）=====
        # 必须最先执行：Customer.profile 用 lazy='joined'，后续任何 Customer 查询
        # 都会 SELECT 这两列；老库若缺列会让整个迁移链崩溃。
        ensure_profile_grade_schema(db)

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

        # ===== 资金账户四流合一：旧库补列 / 建索引（幂等）=====
        ensure_funds_schema(db)

        # ===== 客户与合作组织合并：partner_org 并入 customer（幂等）=====
        ensure_customer_merge_schema(db)

        # ===== 修复历史外键：partner_org → customer（老库升级，幂等、保留数据）=====
        repair_legacy_partner_org_fks(db)

        # ===== 联系人：把老客户记录里的人信息拆成首要联系人（幂等）=====
        ensure_contacts_schema(db)

        # 首次启动创建默认管理员账号（放在时间迁移之后，避免创建时间被 +8 小时）
        if User.query.count() == 0:
            admin = User(username='admin', display_name='管理员', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
            print('[初始化] 已创建默认管理员账号：admin / admin123（请登录后尽快修改密码）')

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

    # ========== 注册各业务蓝图（路由实现在 blueprints/ 下） ==========

    from blueprints.auth import bp as auth_bp, can_access, get_current_user, register_guards, ROLE_LABELS
    from blueprints.contracts import bp as contracts_bp
    from blueprints.customers import bp as customers_bp
    from blueprints.dashboard import bp as dashboard_bp
    from blueprints.finance import bp as finance_bp
    from blueprints.funds import bp as funds_bp
    from blueprints.members import bp as members_bp
    from blueprints.operations import bp as operations_bp
    from blueprints.orders import bp as orders_bp
    from blueprints.products import bp as products_bp
    from blueprints.team import bp as team_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(contracts_bp)
    app.register_blueprint(customers_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(finance_bp)
    app.register_blueprint(funds_bp)
    app.register_blueprint(members_bp)
    app.register_blueprint(operations_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(team_bp)

    # 登录校验 + 模块权限守卫（页面重定向登录，接口返回 401/403）
    register_guards(app)

    @app.context_processor
    def inject_auth():
        """向模板注入当前登录用户，侧边栏按模块权限渲染。"""
        user = getattr(g, 'user', None) or get_current_user()
        return {
            'current_user': user.to_dict() if user else None,
            'current_role_label': ROLE_LABELS.get(user.role, '') if user else '',
            'can_access': can_access,
        }

    # 全站写操作自动留痕（POST/PUT/PATCH/DELETE），供「操作记录」页面查询
    app.after_request(record_operation)

    return app

if __name__ == '__main__':
    app = create_app()
    # 端口/调试可通过环境变量覆盖，默认保持原来的 5001 + debug
    port = int(os.environ.get('PORT', 5001))
    debug = os.environ.get('FLASK_DEBUG', '1') != '0'
    app.run(debug=debug, host=os.environ.get('HOST', '0.0.0.0'), port=port)

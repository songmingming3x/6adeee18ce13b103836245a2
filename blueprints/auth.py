"""登录认证与账号权限：登录 / 退出 / 修改密码 / 用户管理 + 全站访问守卫。"""
import re

from flask import Blueprint, Response, g, jsonify, redirect, render_template, request, session, url_for

from models import USER_ROLES, USER_STATUS, User, db, now_cn

bp = Blueprint('auth', __name__)

ROLE_LABELS = {r['key']: r['label'] for r in USER_ROLES}

# 模块定义：与页面/侧边栏一一对应
MODULES = {
    'dashboard': '工作台', 'customers': '客户列表',
    'funnel': '商机漏斗', 'leads': '获客步骤', 'orders': '订单管理',
    'contracts': '合同管理', 'cashier': '收银台', 'shipments': '物流跟踪',
    'products': '产品管理', 'tags': '标签管理', 'finance': '财务成本',
    'accounts': '资金账户', 'team': '团队管理', 'data': '数据管理',
    'operation-logs': '操作记录', 'users': '用户管理',
}

# 固定角色权限
ROLE_MODULES = {
    'admin': set(MODULES),
    'manager': set(MODULES) - {'users'},
    'staff': {
        'dashboard', 'customers', 'funnel', 'leads', 'orders',
        'contracts', 'cashier', 'shipments', 'products', 'tags',
    },
    'viewer': {
        'dashboard', 'customers', 'funnel', 'orders',
        'contracts', 'products', 'tags',
    },
}

# 页面端点 → 模块
PAGE_MODULES = {
    'pages.dashboard_page': 'dashboard',
    'pages.customers_page': 'customers',
    'pages.customer_detail_page': 'customers',
    'pages.data_page': 'data',
    'pages.operation_logs_page': 'operation-logs',
    'pages.team_page': 'team',
    'pages.finance_page': 'finance',
    'pages.accounts_page': 'accounts',
    'pages.funds_dashboard_page': 'accounts',
    'pages.tags_page': 'tags',
    'pages.funnel_page': 'funnel',
    'pages.shipments_page': 'shipments',
    'pages.products_page': 'products',
    'pages.orders_page': 'orders',
    'pages.order_detail_page': 'orders',
    'pages.cashier_page': 'cashier',
    'pages.contracts_page': 'contracts',
    'pages.contract_detail_page': 'contracts',
    'pages.leads_page': 'leads',
    'pages.users_page': 'users',
}

# API 前缀 → 模块（按最长前缀匹配）
API_MODULE_RULES = [
    ('/api/operation-logs', 'operation-logs'),
    ('/api/users', 'users'),
    ('/api/customers', 'customers'),
    ('/api/companies', 'customers'),
    ('/api/relationships', 'customers'),
    ('/api/relationship-types', 'customers'),
    ('/api/careers', 'customers'),
    ('/api/interactions', 'customers'),
    ('/api/customer-prices', 'customers'),
    ('/api/sales-stages', 'customers'),
    ('/api/sales-funnel', 'funnel'),
    ('/api/tags', 'tags'),
    ('/api/contracts', 'contracts'),
    ('/api/shipments', 'shipments'),
    ('/api/shipment-status', 'shipments'),
    ('/api/products', 'products'),
    ('/api/product-status', 'products'),
    ('/api/stock-movement-types', 'products'),
    ('/api/members', 'customers'),
    ('/api/member-levels', 'customers'),
    ('/api/orders', 'orders'),
    ('/api/order-status', 'orders'),
    ('/api/payment-methods', 'orders'),
    ('/api/payments', 'orders'),
    ('/api/cashier', 'cashier'),
    ('/api/employees', 'team'),
    ('/api/team', 'team'),
    ('/api/payroll', 'team'),
    ('/api/approvals', 'team'),
    ('/api/accounts', 'accounts'),
    ('/api/fund-flows', 'accounts'),
    ('/api/funds', 'accounts'),
    ('/api/partner-orgs', 'accounts'),
    ('/api/business-cases', 'accounts'),
    ('/api/invoices', 'accounts'),
    ('/api/advances', 'accounts'),
    ('/api/goods-flows', 'accounts'),
    ('/api/finance', 'finance'),
    ('/api/budgets', 'finance'),
    ('/api/expenses', 'finance'),
    ('/api/plans', 'finance'),
    ('/api/import', 'data'),
    ('/api/export', 'data'),
    ('/api/backup', 'data'),
    ('/api/data', 'data'),
    ('/api/dashboard', 'dashboard'),
    ('/api/followups', 'leads'),
]

# GET 也严格校验的模块（其余业务模块 GET 放行，便于跨模块下拉选择）
STRICT_GET_MODULES = {'operation-logs', 'users', 'accounts', 'finance', 'data'}
# 额外需要严格校验的 GET 前缀（薪资 / 团队 / 审批）
STRICT_GET_PREFIXES = ('/api/payroll', '/api/team', '/api/approvals')

_PUBLIC_ENDPOINTS = {'auth.login_page', 'auth.login_api', 'static'}

_WRITE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}

_USERNAME_RE = re.compile(r'^[A-Za-z0-9_.-]{2,30}$')


# ============================================================
# 当前登录用户与权限判断
# ============================================================

def get_current_user():
    """读取并校验会话中的登录用户；账号停用或删除时自动清除会话。"""
    user_id = session.get('user_id')
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    if not user or user.status != 'active':
        session.clear()
        return None
    # 角色/姓名可能在用户管理里被修改，每次请求同步一次会话
    session['user_role'] = user.role
    session['user_name'] = user.display_name or user.username
    return user


def can_access(module):
    """当前登录用户是否有权访问某个模块。"""
    role = session.get('user_role') or ''
    if not role:
        return False
    if role == 'admin':
        return True
    return module in ROLE_MODULES.get(role, set())


def current_user_dict():
    user = getattr(g, 'user', None)
    return user.to_dict() if user else None


def _resolve_api_module(path):
    best = None
    for prefix, module in API_MODULE_RULES:
        if path == prefix or path.startswith(prefix + '/') or path.startswith(prefix + '?'):
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, module)
    return best[1] if best else None


def _wants_json():
    return request.path.startswith('/api/')


def _forbidden_page():
    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<title>无权访问</title><style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#f4f6f9;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;color:#333}
.box{background:#fff;border-radius:12px;padding:40px 48px;box-shadow:0 8px 30px rgba(0,0,0,.08);text-align:center}
h1{font-size:20px;margin:0 0 12px}p{color:#777;font-size:14px;margin:0 0 20px}
a{display:inline-block;padding:9px 20px;background:#0063CC;color:#fff;border-radius:7px;text-decoration:none;font-size:14px}
</style></head><body><div class="box">
<h1>无权访问该页面</h1><p>当前账号的角色没有该模块的访问权限，请联系管理员开通。</p>
<a href="/dashboard">返回工作台</a></div></body></html>"""
    return Response(html, status=403, mimetype='text/html')


# ============================================================
# 全站访问守卫（在 create_app 中注册为 before_request）
# ============================================================

def register_guards(app):
    @app.before_request
    def _auth_guard():
        if request.endpoint in _PUBLIC_ENDPOINTS or request.path.startswith('/static/'):
            return None

        user = get_current_user()
        if not user:
            if _wants_json():
                return jsonify({'error': '请先登录'}), 401
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for('auth.login_page', next=next_url))

        g.user = user

        # 页面权限
        module = PAGE_MODULES.get(request.endpoint)
        if module and not can_access(module):
            return _forbidden_page()

        # 接口权限
        if _wants_json():
            module = _resolve_api_module(request.path)
            if not module:
                return None
            method = request.method.upper()

            if method in _WRITE_METHODS:
                if user.role == 'viewer':
                    return jsonify({'error': '只读账号不能执行写操作'}), 403
                if not can_access(module):
                    return jsonify({'error': f'当前账号无权操作「{MODULES.get(module, module)}」'}), 403
            elif module in STRICT_GET_MODULES or request.path.startswith(STRICT_GET_PREFIXES):
                if not can_access(module):
                    return jsonify({'error': f'当前账号无权查看「{MODULES.get(module, module)}」'}), 403
        return None


# ============================================================
# 登录 / 退出 / 当前用户 / 修改密码
# ============================================================

@bp.route('/login', methods=['GET'])
def login_page():
    if get_current_user():
        return redirect(url_for('pages.dashboard_page'))
    return render_template('login.html', next=request.args.get('next') or '')


@bp.route('/api/auth/login', methods=['POST'])
def login_api():
    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    if not username or not password:
        return jsonify({'error': '请输入用户名和密码'}), 400

    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        return jsonify({'error': '用户名或密码错误'}), 401
    if user.status != 'active':
        return jsonify({'error': '该账号已被停用，请联系管理员'}), 403

    user.last_login_at = now_cn()
    db.session.commit()

    session.clear()
    session.permanent = True
    session['user_id'] = user.id
    session['user_role'] = user.role
    session['user_name'] = user.display_name or user.username

    next_url = (data.get('next') or '').strip()
    if not next_url.startswith('/') or next_url.startswith('//'):
        next_url = '/dashboard'
    return jsonify({'user': user.to_dict(), 'permissions': sorted(ROLE_MODULES.get(user.role, set())),
                    'next': next_url})


@bp.route('/api/auth/logout', methods=['POST'])
def logout_api():
    session.clear()
    return jsonify({'ok': True})


@bp.route('/api/auth/me', methods=['GET'])
def me_api():
    user = getattr(g, 'user', None)
    if not user:
        return jsonify({'error': '请先登录'}), 401
    role = user.role
    return jsonify({
        'user': user.to_dict(),
        'permissions': sorted(MODULES) if role == 'admin' else sorted(ROLE_MODULES.get(role, set())),
        'modules': MODULES,
        'role_labels': ROLE_LABELS,
    })


@bp.route('/api/auth/password', methods=['POST'])
def change_password():
    user = getattr(g, 'user', None)
    data = request.get_json(silent=True) or {}
    old_password = data.get('old_password') or ''
    new_password = data.get('new_password') or ''
    if not user.check_password(old_password):
        return jsonify({'error': '原密码不正确'}), 400
    if len(new_password) < 6:
        return jsonify({'error': '新密码至少 6 位'}), 400
    if new_password == old_password:
        return jsonify({'error': '新密码不能与原密码相同'}), 400
    user.set_password(new_password)
    db.session.commit()
    return jsonify({'ok': True})


# ============================================================
# 用户管理（仅管理员）
# ============================================================

def _require_admin():
    user = getattr(g, 'user', None)
    if not user:
        return jsonify({'error': '请先登录'}), 401
    if user.role != 'admin':
        return jsonify({'error': '仅管理员可管理用户'}), 403
    return None


def _active_admin_count():
    return User.query.filter_by(role='admin', status='active').count()


@bp.route('/api/users', methods=['GET'])
def list_users():
    denied = _require_admin()
    if denied:
        return denied
    users = User.query.order_by(User.id.asc()).all()
    return jsonify({
        'users': [u.to_dict() for u in users],
        'roles': USER_ROLES,
        'statuses': USER_STATUS,
        'current_user_id': g.user.id,
    })


@bp.route('/api/users', methods=['POST'])
def create_user():
    denied = _require_admin()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    role = (data.get('role') or 'staff').strip()
    status = (data.get('status') or 'active').strip()

    if not _USERNAME_RE.match(username):
        return jsonify({'error': '用户名需为 2-30 位字母、数字、下划线、点或横线'}), 400
    if len(password) < 6:
        return jsonify({'error': '密码至少 6 位'}), 400
    if role not in ROLE_LABELS:
        return jsonify({'error': '无效的角色'}), 400
    if status not in {s['key'] for s in USER_STATUS}:
        status = 'active'
    if User.query.filter_by(username=username).first():
        return jsonify({'error': '用户名已存在'}), 400

    user = User(
        username=username,
        display_name=(data.get('display_name') or '').strip() or username,
        role=role,
        status=status,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify(user.to_dict()), 201


@bp.route('/api/users/<int:user_id>', methods=['PUT'])
def update_user(user_id):
    denied = _require_admin()
    if denied:
        return denied
    user = User.query.get_or_404(user_id)
    data = request.get_json(silent=True) or {}

    new_role = (data.get('role') or user.role).strip()
    new_status = (data.get('status') or user.status).strip()
    if new_role not in ROLE_LABELS:
        return jsonify({'error': '无效的角色'}), 400
    if new_status not in {s['key'] for s in USER_STATUS}:
        return jsonify({'error': '无效的状态'}), 400

    # 保护：不能停用自己；不能把最后一个可用管理员降级或停用
    if user.id == g.user.id and new_status != 'active':
        return jsonify({'error': '不能停用当前登录账号'}), 400
    if user.role == 'admin' and (new_role != 'admin' or new_status != 'active'):
        if _active_admin_count() <= 1 and user.status == 'active':
            return jsonify({'error': '系统至少需要保留一个启用的管理员账号'}), 400

    if 'display_name' in data:
        user.display_name = (data.get('display_name') or '').strip() or user.username
    user.role = new_role
    user.status = new_status
    db.session.commit()

    # 修改的是自己，同步刷新会话中的角色与姓名
    if user.id == g.user.id:
        session['user_role'] = user.role
        session['user_name'] = user.display_name or user.username
    return jsonify(user.to_dict())


@bp.route('/api/users/<int:user_id>/password', methods=['POST'])
def reset_password(user_id):
    denied = _require_admin()
    if denied:
        return denied
    user = User.query.get_or_404(user_id)
    data = request.get_json(silent=True) or {}
    password = data.get('password') or ''
    if len(password) < 6:
        return jsonify({'error': '密码至少 6 位'}), 400
    user.set_password(password)
    db.session.commit()
    return jsonify({'ok': True})


@bp.route('/api/users/<int:user_id>', methods=['DELETE'])
def delete_user(user_id):
    denied = _require_admin()
    if denied:
        return denied
    user = User.query.get_or_404(user_id)
    if user.id == g.user.id:
        return jsonify({'error': '不能删除当前登录账号'}), 400
    if user.role == 'admin' and user.status == 'active' and _active_admin_count() <= 1:
        return jsonify({'error': '系统至少需要保留一个启用的管理员账号'}), 400
    db.session.delete(user)
    db.session.commit()
    return jsonify({'ok': True})

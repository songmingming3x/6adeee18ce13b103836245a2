"""页面路由蓝图（只负责渲染模板，不含业务逻辑）。

拆分说明：app.py 目前仍是单文件，但先把「无业务依赖」的页面路由抽出来，
降低主文件体积；/api 路由依赖 create_app() 内的闭包辅助函数（now_cn、
_parse_amount、_apply_stock_movement 等），需要先把这些公共函数下沉到
services 模块，才能安全地按 customers / orders / contracts / members /
finance / team 继续拆成蓝图。
"""

from flask import Blueprint, redirect, render_template, url_for

pages_bp = Blueprint('pages', __name__)


@pages_bp.route('/')
def index():
    return redirect(url_for('pages.dashboard_page'))


@pages_bp.route('/dashboard')
def dashboard_page():
    return render_template('dashboard.html', active_page='dashboard')


@pages_bp.route('/customers')
def customers_page():
    return render_template('customers.html', active_page='customers')


@pages_bp.route('/customers/<int:customer_id>')
def customer_detail_page(customer_id):
    return render_template('customer_detail.html', active_page='customers', customer_id=customer_id)


@pages_bp.route('/members')
def members_page():
    # 会员管理已并入客户列表，旧入口重定向到「仅会员」视图
    return redirect('/customers?member=1')


@pages_bp.route('/data')
def data_page():
    return render_template('data.html', active_page='data')


@pages_bp.route('/operation-logs')
def operation_logs_page():
    return render_template('operation_logs.html', active_page='operation-logs')


@pages_bp.route('/team')
def team_page():
    return render_template('team.html', active_page='team')


@pages_bp.route('/finance')
def finance_page():
    return render_template('finance.html', active_page='finance')


@pages_bp.route('/accounts')
def accounts_page():
    return render_template('accounts.html', active_page='accounts')


@pages_bp.route('/funds/dashboard')
def funds_dashboard_page():
    return render_template('funds_dashboard.html', active_page='funds-dashboard')


@pages_bp.route('/tags')
def tags_page():
    return render_template('tags.html', active_page='tags')


@pages_bp.route('/funnel')
def funnel_page():
    return render_template('funnel.html', active_page='funnel')


@pages_bp.route('/shipments')
def shipments_page():
    return render_template('shipments.html', active_page='shipments')


@pages_bp.route('/products')
def products_page():
    return render_template('products.html', active_page='products')


@pages_bp.route('/orders')
def orders_page():
    return render_template('orders.html', active_page='orders')


@pages_bp.route('/orders/<int:order_id>')
def order_detail_page(order_id):
    return render_template('order_detail.html', active_page='orders', order_id=order_id)


@pages_bp.route('/cashier')
def cashier_page():
    return render_template('cashier.html', active_page='cashier')


@pages_bp.route('/contracts')
def contracts_page():
    return render_template('contracts.html', active_page='contracts')


@pages_bp.route('/contracts/<int:contract_id>')
def contract_detail_page(contract_id):
    return render_template('contract_detail.html', active_page='contracts', contract_id=contract_id)


@pages_bp.route('/leads')
def leads_page():
    return render_template('leads.html', active_page='leads')


@pages_bp.route('/users')
def users_page():
    return render_template('users.html', active_page='users')

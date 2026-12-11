"""pytest 公共夹具。

关键点：Config 在 import 时读取 DATABASE_URL，所以必须在 import app 之前
把数据库指向一个临时 sqlite 文件，避免测试碰到真实 instance/crm.db。
"""

import os
import tempfile

_TMP_DB = os.path.join(tempfile.gettempdir(), 'crm_pytest.db')
for _suffix in ('', '-wal', '-shm'):
    _p = _TMP_DB + _suffix
    if os.path.exists(_p):
        os.remove(_p)

os.environ['DATABASE_URL'] = 'sqlite:///' + _TMP_DB
os.environ['FLASK_DEBUG'] = '0'
os.environ.setdefault('SECRET_KEY', 'test-only-key')

import pytest

from app import create_app
from models import db as _db
from models import User


@pytest.fixture(scope='session')
def app():
    application = create_app()
    application.config.update(TESTING=True)
    return application


@pytest.fixture()
def db(app):
    """每个用例一份干净库（表结构 + 外键校验都按真实启动流程建立）。"""
    with app.app_context():
        _db.drop_all()
        _db.create_all()
        yield _db
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app, db):
    """接口测试统一以管理员身份登录，避免权限守卫拦截业务接口。"""
    test_client = app.test_client()
    admin = User(username='tester', display_name='测试管理员', role='admin')
    admin.set_password('test123')
    _db.session.add(admin)
    _db.session.commit()
    resp = test_client.post('/api/auth/login',
                            json={'username': 'tester', 'password': 'test123'})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return test_client


# ---------- 造数小工具 ----------

def create_customer(client, name='测试客户'):
    resp = client.post('/api/customers', json={'name': name, 'phone': '13800000000'})
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return resp.get_json()


def create_product(client, name='测试商品', price=100, stock=10, sku=None):
    resp = client.post('/api/products', json={
        'name': name,
        'sku': sku or f'TST-{name}-{stock}',
        'cost_price': 50,
        'selling_price': price,
        'stock': stock,
    })
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return resp.get_json()


def create_order(client, customer_id, product_id, quantity=1):
    resp = client.post('/api/orders', json={
        'customer_id': customer_id,
        'items': [{'product_id': product_id, 'quantity': quantity}],
    })
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return resp.get_json()

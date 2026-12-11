"""四流合一联动测试：客户/合同/订单/物流/资金/结算单自动串联。

覆盖本次补完的三个关键断点：
1. 订单创建/推进时自动建业务结算单（幂等）
2. 登记收款时自动同步对公资金流水（幂等）
3. 发货时结算单自动挂物流单与货物流

说明：fixture 的 db session 与 test_client 请求各自持有独立的 scoped session，
ORM 查询可能读到旧快照，因此统一通过 API（真实端到端）与原始 SQL 连接校验，
避免 session 缓存干扰。
"""
from sqlalchemy import text
from models import Account
from tests.conftest import create_customer, create_order, create_product


def _setup_account(db):
    db.session.add(Account(name='本公司公户', kind='own', holder='company',
                           account_type='public', is_default=True))
    db.session.commit()


def _raw(db, sql, params=None):
    """用引擎原始连接查询，绕开 scoped_session 的快照。"""
    return db.session.execute(text(sql), params or {}).fetchall()


def test_order_creates_case_automatically(client, db):
    """创建订单即自动生成结算单，挂上客户与金额。"""
    _setup_account(db)
    c = create_customer(client, '四流客户A')
    p = create_product(client, '四流商品A')
    order = create_order(client, c['id'], p['id'], quantity=2)

    detail = client.get(f"/api/orders/{order['id']}").get_json()
    case = detail.get('business_case')
    assert case is not None, '订单应自动生成结算单'
    assert case['customer_id'] == c['id']
    assert abs(float(case['total_amount']) - order['total_amount']) < 0.01
    assert case['case_no'].startswith('BC')

    # 我方收付主体已自动挂上
    row = _raw(db, 'SELECT our_entity_id FROM business_case WHERE order_id=:oid',
               {'oid': order['id']})
    assert row and row[0][0] is not None, '应自动挂上本公司默认账户'


def test_case_creation_is_idempotent(client, db):
    """重复补建结算单不应产生第二张。"""
    _setup_account(db)
    c = create_customer(client, '四流客户B')
    p = create_product(client, '四流商品B')
    order = create_order(client, c['id'], p['id'])

    resp = client.post(f"/api/orders/{order['id']}/case")
    assert resp.status_code in (200, 201)
    resp2 = client.post(f"/api/orders/{order['id']}/case")
    assert resp2.status_code == 200
    assert resp2.get_json().get('created') is False

    rows = _raw(db, 'SELECT COUNT(*) FROM business_case WHERE order_id=:oid',
                {'oid': order['id']})
    assert rows[0][0] == 1


def test_payment_syncs_fund_flow_once(client, db):
    """登记收款自动同步对公资金流水，且按 payment 幂等去重。"""
    _setup_account(db)
    c = create_customer(client, '四流客户C')
    p = create_product(client, '四流商品C', price=200)
    order = create_order(client, c['id'], p['id'], quantity=1)

    resp = client.post(f"/api/orders/{order['id']}/payments",
                       json={'amount': 200, 'method': 'transfer'})
    assert resp.status_code == 201, resp.get_data(as_text=True)

    detail = client.get(f"/api/orders/{order['id']}").get_json()
    case = detail['business_case']
    flows = detail.get('fund_flows') or []
    assert len(flows) == 1, '登记收款应同步一条资金流水'
    assert flows[0]['fund_type'] == 'corporate_payment'
    assert flows[0]['direction'] == 'in'
    assert abs(float(flows[0]['amount']) - 200) < 0.01
    assert 'PAYMENT#' in flows[0]['reference_no']

    # 结算单资金金额被刷新
    assert float(case['fund_amount']) > 0

    # 再登记一笔，应再同步一条（按 payment 去重，不是按订单去重）
    client.post(f"/api/orders/{order['id']}/payments",
                json={'amount': 0.01, 'method': 'transfer'})
    detail2 = client.get(f"/api/orders/{order['id']}").get_json()
    assert len(detail2['fund_flows']) == 2


def test_ship_links_case_and_goods_flow(client, db):
    """发货后结算单自动挂物流单与货物流记录。"""
    _setup_account(db)
    c = create_customer(client, '四流客户D')
    p = create_product(client, '四流商品D', stock=20)
    order = create_order(client, c['id'], p['id'], quantity=3)

    # pending → confirmed → shipped（发货时才建物流单）
    for _ in range(2):
        resp = client.post(f"/api/orders/{order['id']}/advance")
        assert resp.status_code == 200, resp.get_data(as_text=True)

    case = client.get(f"/api/orders/{order['id']}").get_json()['business_case']
    ship = _raw(db, 'SELECT id, case_id FROM shipment WHERE order_id=:oid',
                {'oid': order['id']})
    assert ship, '应生成物流单'
    assert ship[0][1] == case['id'], '物流单应挂到结算单'

    goods = _raw(db,
                 "SELECT quantity FROM goods_flow WHERE case_id=:cid AND flow_type='logistics'",
                 {'cid': case['id']})
    assert goods and goods[0][0] == 3, '应同步一条物流货物流'


def test_completed_order_fills_contract_into_case(client, db):
    """订单完成后自动生成合同并回填结算单，合同流齐全。"""
    _setup_account(db)
    c = create_customer(client, '四流客户E')
    p = create_product(client, '四流商品E', stock=10)
    order = create_order(client, c['id'], p['id'])

    for _ in range(3):
        resp = client.post(f"/api/orders/{order['id']}/advance")
        assert resp.status_code == 200, resp.get_data(as_text=True)

    detail = client.get(f"/api/orders/{order['id']}").get_json()
    assert detail['status'] == 'completed'
    assert detail.get('contract_id')

    case = detail['business_case']
    assert case['contract_id'] == detail['contract_id'], '合同应回填到结算单'
    flow_items = {i['key']: i['done'] for i in case['four_flow_items']}
    assert flow_items.get('contract') is True, '合同流应齐全'

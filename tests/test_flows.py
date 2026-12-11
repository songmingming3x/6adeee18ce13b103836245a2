"""核心业务主链路测试（pytest + 临时 sqlite）。

覆盖：
1. 下单 → 发货（含库存不足被拒）→ 收款 → 退款
2. 会员等级 / 统计重算
3. 删除有依赖的客户被拒绝
4. 金额精度（小数金额不出现浮点误差）
"""

from datetime import datetime, timedelta

from conftest import create_customer, create_product, create_order


def _advance(client, order_id):
    return client.post(f'/api/orders/{order_id}/advance', json={})


def test_order_ship_pay_refund(client, db):
    customer = create_customer(client, '链路客户')
    product = create_product(client, name='链路商品', price=100, stock=10, sku='TST-FLOW')
    order = create_order(client, customer['id'], product['id'], quantity=3)
    oid = order['id']

    # 确认 → 发货
    assert _advance(client, oid).status_code == 200
    resp = _advance(client, oid)
    assert resp.status_code == 200
    assert resp.get_json()['status'] == 'shipped'

    # 库存 10 - 3 = 7
    assert client.get(f'/api/products/{product["id"]}').get_json()['stock'] == 7

    # 收款 300
    pay = client.post(f'/api/orders/{oid}/payments', json={'amount': 300, 'method': 'cash'})
    assert pay.status_code == 201
    assert client.get(f'/api/orders/{oid}').get_json()['received_amount'] == 300.0

    # 退款 100，并退回 1 件（库存应回到 8）
    refund = client.post(f'/api/orders/{oid}/refunds', json={
        'amount': 100,
        'items': [{'product_id': product['id'], 'quantity': 1}],
    })
    assert refund.status_code == 201
    assert client.get(f'/api/products/{product["id"]}').get_json()['stock'] == 8
    assert client.get(f'/api/orders/{oid}').get_json()['received_amount'] == 200.0


def test_ship_rejected_when_stock_short(client, db):
    customer = create_customer(client, '缺货客户')
    product = create_product(client, name='稀缺商品', price=100, stock=2, sku='TST-SHORT')
    order = create_order(client, customer['id'], product['id'], quantity=5)
    oid = order['id']

    assert _advance(client, oid).status_code == 200  # 确认通过
    resp = _advance(client, oid)                     # 发货应当被拒
    assert resp.status_code == 400
    error = resp.get_json()['error']
    assert '库存不足' in error
    assert '稀缺商品' in error
    assert '5' in error and '2' in error

    # 库存与订单状态都不能被破坏（不能静默截断为 0）
    assert client.get(f'/api/products/{product["id"]}').get_json()['stock'] == 2
    assert client.get(f'/api/orders/{oid}').get_json()['status'] == 'confirmed'


def test_member_level_and_stats_recalc(client, db):
    from models import Order

    customer = create_customer(client, '会员客户')
    # 近 12 个月历史采购 2000 元
    db.session.add(Order(
        order_no='TST-MEMBER-1',
        customer_id=customer['id'],
        status='completed',
        subtotal=2000,
        total_amount=2000,
        order_date=datetime.now(),
    ))
    db.session.commit()

    created = client.post('/api/members', json={'customer_id': customer['id']})
    assert created.status_code == 201
    member_id = created.get_json()['id']

    recalc = client.post(f'/api/members/{member_id}/recalc')
    assert recalc.status_code == 200
    data = recalc.get_json()
    assert abs(data['amount'] - 2000) < 0.01
    assert data['member']['level']

    stats = client.get('/api/members/stats')
    assert stats.status_code == 200
    assert stats.get_json().get('total_members', 1) >= 1


def test_delete_customer_blocked_by_dependencies(client, db):
    customer = create_customer(client, '有单客户')
    product = create_product(client, name='有单商品', stock=5, sku='TST-DEL')
    order = create_order(client, customer['id'], product['id'], quantity=1)

    resp = client.delete(f'/api/customers/{customer["id"]}')
    assert resp.status_code == 400
    error = resp.get_json()['error']
    assert '无法删除' in error
    assert '订单' in error

    # 撤销唯一一笔订单后，客户才允许删除
    assert client.delete(f'/api/orders/{order["id"]}').status_code == 200
    assert client.delete(f'/api/customers/{customer["id"]}').status_code == 200


def test_money_precision(client, db):
    """19.99 × 3 应为 59.97，而不是 59.97000000000001。"""
    customer = create_customer(client, '金额客户')
    product = create_product(client, name='小额商品', price=19.99, stock=10, sku='TST-MONEY')
    order = create_order(client, customer['id'], product['id'], quantity=3)

    detail = client.get(f'/api/orders/{order["id"]}').get_json()
    assert detail['total_amount'] == 59.97
    assert detail['items'][0]['subtotal'] == 59.97


def test_order_rejects_invalid_input(client, db):
    customer = create_customer(client, '校验客户')
    product = create_product(client, name='校验商品', price=100, stock=10, sku='TST-VALID')

    # 全部明细非法时，不能落一张 0 元空订单
    resp = client.post('/api/orders', json={
        'customer_id': customer['id'],
        'items': [{'product_id': product['id'], 'quantity': 0}],
    })
    assert resp.status_code == 400

    # 负单价会把订单总额算成负数
    resp = client.post('/api/orders', json={
        'customer_id': customer['id'],
        'items': [{'product_id': product['id'], 'quantity': 1, 'unit_price': -50}],
    })
    assert resp.status_code == 400

    # 折扣不能为负，也不能超过商品金额
    resp = client.post('/api/orders', json={
        'customer_id': customer['id'],
        'items': [{'product_id': product['id'], 'quantity': 1}],
        'discount': -1,
    })
    assert resp.status_code == 400


def test_followups_endpoint_works(client, db):
    customer = create_customer(client, '跟进客户')

    created = client.post('/api/followups', json={
        'customer_id': customer['id'],
        'title': '电话回访',
    })
    assert created.status_code == 201, created.get_data(as_text=True)

    listed = client.get('/api/followups')
    assert listed.status_code == 200
    assert [f['title'] for f in listed.get_json()['followups']] == ['电话回访']


def test_batch_in_uses_each_items_unit_price(client, db):
    from models import StockMovement

    p1 = create_product(client, name='批量A', price=100, stock=0, sku='TST-BATCH-A')
    p2 = create_product(client, name='批量B', price=200, stock=0, sku='TST-BATCH-B')

    resp = client.post('/api/products/batch-in', json={'items': [
        {'sku': 'TST-BATCH-A', 'quantity': 2, 'unit_price': 10},
        {'sku': 'TST-BATCH-B', 'quantity': 3, 'unit_price': 100},
    ]})
    assert resp.status_code == 200, resp.get_data(as_text=True)

    movements = StockMovement.query.filter(
        StockMovement.product_id.in_([p1['id'], p2['id']])
    ).all()
    prices = {m.product_id: float(m.unit_price) for m in movements}
    assert prices == {p1['id']: 10.0, p2['id']: 100.0}


def test_concurrent_advance_deducts_stock_once(app, client, db):
    """两个并发发货请求，只能有一个成功，库存只扣一次、运单只建一张。"""
    import threading

    from models import Order, Shipment

    customer = create_customer(client, '并发客户')
    product = create_product(client, name='并发商品', price=100, stock=10, sku='TST-RACE')
    order = create_order(client, customer['id'], product['id'], quantity=3)
    oid = order['id']
    assert _advance(client, oid).status_code == 200  # pending -> confirmed

    barrier = threading.Barrier(2)
    results = []

    def worker():
        thread_client = app.test_client()
        # 并发线程用独立 client，需要手动补上登录会话（tester 是每个用例新建的第一个账号）
        with thread_client.session_transaction() as sess:
            sess['user_id'] = 1
        barrier.wait()
        results.append(thread_client.post(f'/api/orders/{oid}/advance', json={}).status_code)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == [200, 409], results
    assert client.get(f'/api/products/{product["id"]}').get_json()['stock'] == 7
    assert Order.query.get(oid).status == 'shipped'
    assert Shipment.query.filter_by(order_id=oid).count() == 1


def test_shipped_order_amount_is_locked(client, db):
    """已发货订单不能再改商品明细/折扣/运费，但联系人地址仍可修改。"""
    customer = create_customer(client, '锁单客户')
    product = create_product(client, name='锁单商品', price=100, stock=10, sku='TST-LOCK')
    order = create_order(client, customer['id'], product['id'], quantity=3)
    oid = order['id']
    assert _advance(client, oid).status_code == 200
    assert _advance(client, oid).status_code == 200  # 发货

    assert client.put(f'/api/orders/{oid}', json={'discount': 1}).status_code == 400
    assert client.put(f'/api/orders/{oid}', json={'shipping_fee': 5}).status_code == 400
    assert client.put(f'/api/orders/{oid}', json={
        'items': [{'product_id': product['id'], 'quantity': 1}],
    }).status_code == 400

    resp = client.put(f'/api/orders/{oid}', json={
        'shipping_address': '新地址', 'discount': 0, 'shipping_fee': 0,
    })
    assert resp.status_code == 200, resp.get_data(as_text=True)
    detail = client.get(f'/api/orders/{oid}').get_json()
    assert detail['shipping_address'] == '新地址'
    assert detail['total_amount'] == 300.0

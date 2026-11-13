"""订单完成 -> 同步生成销售合同。"""

from conftest import create_customer, create_product, create_order


def _advance_to_completed(client, order_id):
    """pending -> confirmed -> shipped -> completed，返回最后一次响应。"""
    resp = None
    for _ in range(3):
        resp = client.post(f'/api/orders/{order_id}/advance')
        assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp


def test_completed_order_generates_contract(client, db):
    customer = create_customer(client, name='合同客户')
    product = create_product(client, name='合同商品', price=88.5, stock=50)
    order = create_order(client, customer['id'], product['id'], quantity=2)

    resp = _advance_to_completed(client, order['id'])
    payload = resp.get_json()

    assert payload['status'] == 'completed'
    contract = payload.get('contract')
    assert contract, '订单完成时应返回自动生成的合同'
    assert contract['id']
    assert contract['contract_no'].startswith('HT')
    assert float(contract['total_amount']) == float(payload['total_amount']) == 177.0
    assert contract['status'] == 'signed'

    # 订单详情里带上 contract_id，合同详情可访问
    detail = client.get(f"/api/orders/{order['id']}").get_json()
    assert detail['contract_id'] == contract['id']

    full = client.get(f"/api/contracts/{contract['id']}")
    assert full.status_code == 200
    full_data = full.get_json()
    assert full_data['customer_id'] == customer['id']
    assert full_data['party_a_company'] == '合同客户'
    assert len(full_data['items']) == 1
    item = full_data['items'][0]
    assert item['name'] == '合同商品'
    assert item['quantity'] == 2
    assert float(item['price']) == 88.5
    assert float(item['subtotal']) == 177.0


def test_contract_generation_is_idempotent(client, db):
    customer = create_customer(client)
    product = create_product(client)
    order = create_order(client, customer['id'], product['id'])
    _advance_to_completed(client, order['id'])

    first = client.post(f"/api/orders/{order['id']}/contract")
    second = client.post(f"/api/orders/{order['id']}/contract")
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.get_json()['id'] == second.get_json()['id']


def test_manual_contract_for_completed_order_without_contract(client, db):
    from models import Order, db as _db

    customer = create_customer(client)
    product = create_product(client)
    order = create_order(client, customer['id'], product['id'])
    _advance_to_completed(client, order['id'])

    # 模拟历史订单：已完成但没有合同
    row = Order.query.get(order['id'])
    generated_id = row.contract_id
    row.contract_id = None
    _db.session.commit()

    resp = client.post(f"/api/orders/{order['id']}/contract")
    assert resp.status_code == 201
    contract = resp.get_json()
    assert contract['id'] != generated_id
    assert Order.query.get(order['id']).contract_id == contract['id']


def test_cannot_generate_contract_before_completed(client, db):
    customer = create_customer(client)
    product = create_product(client)
    order = create_order(client, customer['id'], product['id'])

    resp = client.post(f"/api/orders/{order['id']}/contract")
    assert resp.status_code == 400
    assert '完成' in resp.get_json()['error']

"""客户管理里的「本公司」标记 -> 合同乙方（供方）默认抬头。"""

from conftest import create_customer, create_product, create_order


def _mark_own(client, customer_id, **extra):
    payload = {'is_own_company': True}
    payload.update(extra)
    resp = client.put(f'/api/customers/{customer_id}', json=payload)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp.get_json()


def test_contract_defaults_follow_own_company(client, db):
    own = _mark_own(
        client,
        create_customer(client, name='张三')['id'],
        company='河南测试商贸有限公司',
        tax_no='91410100TEST00001X',
        phone='0371-88886666',
        address='郑州市金水区测试路 1 号',
        bank_name='平安银行郑州分行',
        bank_account='6222000011112222',
    )
    assert own['is_own_company'] is True
    assert own['bank_name'] == '平安银行郑州分行'

    defaults = client.get('/api/contracts/defaults').get_json()['party_b']
    assert defaults['name'] == '河南测试商贸有限公司'
    assert defaults['tax_no'] == '91410100TEST00001X'
    assert defaults['bank'] == '平安银行郑州分行'
    assert defaults['account'] == '6222000011112222'
    assert defaults['phone'] == '0371-88886666'
    assert defaults['address'] == '郑州市金水区测试路 1 号'
    # company 有值时 name 视为联系人
    assert defaults['contact'] == '张三'


def test_multiple_own_companies_allowed(client, db):
    """本公司可以有多条（集团多主体），默认抬头取最早的一条。"""
    first = create_customer(client, name='第一联系人')['id']
    second = create_customer(client, name='第二联系人')['id']
    _mark_own(client, first, company='第一家公司')
    _mark_own(client, second, company='第二家公司')

    rows = client.get('/api/customers?is_own_company=1&per_page=50').get_json()
    assert rows['total'] == 2
    assert {c['id'] for c in rows['customers']} == {first, second}

    # 乙方选择器用的就是这份数据源，两条都能选到
    assert {c['company'] for c in rows['customers']} == {'第一家公司', '第二家公司'}

    # 默认抬头取最早的（id 最小）本公司，表单里可以再通过放大镜切换
    defaults = client.get('/api/contracts/defaults').get_json()['party_b']
    assert defaults['name'] == '第一家公司'


def test_created_contract_uses_own_company(client, db):
    own = create_customer(client, name='李四')
    _mark_own(client, own['id'], company='供方有限公司', tax_no='TX-1',
              bank_name='招商银行', bank_account='6225', phone='13800001111',
              address='供方地址')
    buyer = create_customer(client, name='买方客户')

    resp = client.post('/api/contracts', json={
        'title': '测试合同',
        'customer_id': buyer['id'],
        'start_date': '2026-01-01',
        'end_date': '2026-12-31',
    })
    assert resp.status_code == 201, resp.get_data(as_text=True)
    contract = resp.get_json()
    assert contract['party_b_name'] == '供方有限公司'
    assert contract['party_b_bank'] == '招商银行'
    assert contract['party_b_account'] == '6225'
    assert contract['party_b_phone'] == '13800001111'
    assert contract['party_b_address'] == '供方地址'


def test_auto_contract_uses_own_company(client, db):
    own = create_customer(client, name='王五')
    _mark_own(client, own['id'], company='自动供方公司', bank_name='建设银行',
              bank_account='6217', tax_no='TX-2')
    buyer = create_customer(client, name='订单客户')
    product = create_product(client, name='自动商品', price=50, stock=20)
    order = create_order(client, buyer['id'], product['id'], quantity=2)

    for _ in range(3):
        resp = client.post(f"/api/orders/{order['id']}/advance")
        assert resp.status_code == 200, resp.get_data(as_text=True)

    contract = resp.get_json()['contract']
    full = client.get(f"/api/contracts/{contract['id']}").get_json()
    assert full['party_b_name'] == '自动供方公司'
    assert full['party_b_bank'] == '建设银行'
    assert full['party_b_tax_no'] == 'TX-2'


def test_own_company_first_in_customer_picker(client, db):
    own = create_customer(client, name='本公司')
    _mark_own(client, own['id'], company='本公司全称')
    normal = create_customer(client, name='普通客户')
    client.put(f"/api/customers/{normal['id']}", json={'name': '普通客户', 'company': '普通公司'})

    # 客户选择器：本公司排第一，其它客户随后
    picker = client.get('/api/customers?own_first=1&per_page=50').get_json()
    assert picker['customers'][0]['name'] == '本公司'
    assert picker['customers'][0]['is_own_company'] is True
    assert [c['name'] for c in picker['customers'][1:]] == ['普通客户']

    # 按姓名排序时也保持本公司置顶（拼音分支）
    by_name = client.get('/api/customers?own_first=1&sort_by=name&sort_order=asc&per_page=50').get_json()
    assert by_name['customers'][0]['name'] == '本公司'

    # 公司下拉：本公司不是客户公司
    companies = client.get('/api/companies?per_page=50').get_json()
    names = [c['name'] for c in companies['items']]
    assert '本公司全称' not in names
    assert '普通公司' in names


def test_defaults_empty_without_own_company(client, db):
    """没有标记本公司时不能再回退到写死的公司信息。"""
    create_customer(client, name='普通客户')
    party_b = client.get('/api/contracts/defaults').get_json()['party_b']
    assert party_b['name'] == ''
    assert party_b['bank'] == ''
    assert party_b['account'] == ''
    assert party_b['tax_no'] == ''
    assert party_b['has_own_company'] is False


def test_contract_without_own_company_keeps_party_b_blank(client, db):
    buyer = create_customer(client, name='无本公司客户')
    resp = client.post('/api/contracts', json={
        'title': '无本公司合同',
        'customer_id': buyer['id'],
        'start_date': '2026-01-01',
        'end_date': '2026-12-31',
    })
    assert resp.status_code == 201, resp.get_data(as_text=True)
    contract = resp.get_json()
    assert contract['party_b_name'] == ''
    assert contract['party_b_bank'] == ''

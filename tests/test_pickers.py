"""实体选择器相关接口测试。

覆盖放大镜选择依赖的服务端能力：
1. 客户 / 商品 / 公司列表都支持关键词搜索 + 分页（不再返回全量）
2. 开会员时只看未开卡客户（has_member）
3. 添加关系时排除当前客户（exclude_id）
4. 自定义新增：最少信息即可创建客户 / 商品 / 公司
"""

from conftest import create_customer, create_product


def test_customer_list_is_paginated_and_searchable(client, db):
    for i in range(25):
        create_customer(client, f'分页客户{i:02d}')

    first = client.get('/api/customers?page=1&per_page=10').get_json()
    assert first['total'] == 25
    assert first['pages'] == 3
    assert len(first['customers']) == 10

    last = client.get('/api/customers?page=3&per_page=10').get_json()
    assert len(last['customers']) == 5

    hit = client.get('/api/customers?search=分页客户07&page=1&per_page=10').get_json()
    assert hit['total'] == 1
    assert hit['customers'][0]['name'] == '分页客户07'


def test_customer_has_member_filter(client, db):
    member_customer = create_customer(client, '已有会员')
    create_customer(client, '普通客户')
    resp = client.post('/api/members', json={'customer_id': member_customer['id']})
    assert resp.status_code == 201, resp.get_data(as_text=True)

    without = client.get('/api/customers?has_member=0&per_page=50').get_json()
    assert [c['name'] for c in without['customers']] == ['普通客户']

    with_member = client.get('/api/customers?has_member=1&per_page=50').get_json()
    assert [c['name'] for c in with_member['customers']] == ['已有会员']


def test_customer_exclude_id_filter(client, db):
    a = create_customer(client, '关系客户A')
    create_customer(client, '关系客户B')

    data = client.get(f'/api/customers?exclude_id={a["id"]}&per_page=50').get_json()
    names = [c['name'] for c in data['customers']]
    assert '关系客户B' in names
    assert '关系客户A' not in names


def test_product_list_is_paginated_and_searchable(client, db):
    for i in range(23):
        create_product(client, name=f'分页商品{i:02d}', sku=f'PG-{i:02d}')

    page1 = client.get('/api/products?page=1&page_size=10&sort=name&order=asc').get_json()
    assert isinstance(page1, dict)          # 带 page 参数时必须返回分页对象
    assert page1['total'] == 23
    assert page1['pages'] == 3
    assert len(page1['items']) == 10

    by_name = client.get('/api/products?search=分页商品07&page=1&page_size=10').get_json()
    assert by_name['total'] == 1
    assert by_name['items'][0]['name'] == '分页商品07'

    # SKU 也能搜到，方便扫码/输入货号
    by_sku = client.get('/api/products?search=PG-07&page=1&page_size=10').get_json()
    assert by_sku['total'] == 1

    # 不传 page 时保持旧行为（数组），避免影响现有调用方
    legacy = client.get('/api/products?search=分页商品07').get_json()
    assert isinstance(legacy, list)


def test_company_list_and_quick_create(client, db):
    client.post('/api/customers', json={'name': '甲公司员工1', 'company': '甲公司'})
    client.post('/api/customers', json={'name': '甲公司员工2', 'company': '甲公司'})
    client.post('/api/customers', json={'name': '乙公司员工', 'company': '乙公司'})

    data = client.get('/api/companies?page=1&per_page=10').get_json()
    assert data['total'] == 2
    names = [i['name'] for i in data['items']]
    assert '甲公司' in names and '乙公司' in names
    jia = next(i for i in data['items'] if i['name'] == '甲公司')
    assert jia['customer_count'] == 2

    hit = client.get('/api/companies?search=乙').get_json()
    assert hit['total'] == 1

    # 自定义新增公司：先建占位客户；同名再次提交不重复建
    created = client.post('/api/companies', json={'name': '丙公司'}).get_json()
    assert created['created'] is True
    again = client.post('/api/companies', json={'name': '丙公司'}).get_json()
    assert again['created'] is False
    assert client.get('/api/customers?search=丙公司&per_page=10').get_json()['total'] == 1


def test_quick_create_with_minimal_fields(client, db):
    # 客户只填姓名
    resp = client.post('/api/customers', json={'name': '只填姓名的客户'})
    assert resp.status_code == 201
    assert resp.get_json()['name'] == '只填姓名的客户'

    # 商品只填名称，SKU 自动生成
    resp = client.post('/api/products', json={'name': '只填名称的商品'})
    assert resp.status_code == 201
    product = resp.get_json()
    assert product['name'] == '只填名称的商品'
    assert product['sku']
    assert product['stock'] == 0

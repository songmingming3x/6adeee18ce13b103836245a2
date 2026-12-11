"""合作组织下的联系人：一组织多联系人、首要联系人互斥与顶替、迁移。"""

from conftest import create_customer


def _add_contact(client, customer_id, name, **kwargs):
    payload = {'name': name}
    payload.update(kwargs)
    resp = client.post(f'/api/customers/{customer_id}/contacts', json=payload)
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return resp.get_json()


def test_first_contact_becomes_primary_automatically(client, db):
    """首个联系人自动成为首要联系人。"""
    org = create_customer(client, name='首要测试组织')
    c1 = _add_contact(client, org['id'], '张三')
    assert c1['is_primary'] is True
    assert c1['customer_id'] == org['id']

    listed = client.get(f"/api/customers/{org['id']}/contacts").get_json()
    assert len(listed) == 1
    assert listed[0]['name'] == '张三'


def test_one_org_many_contacts_and_single_primary(client, db):
    """一个组织可有多个联系人，首要联系人始终唯一。"""
    org = create_customer(client, name='多联系人组织')
    _add_contact(client, org['id'], '业务-李四', role='business')
    c2 = _add_contact(client, org['id'], '财务-王五', role='finance')
    c3 = _add_contact(client, org['id'], '负责人-赵六', role='boss', is_primary=True)

    listed = client.get(f"/api/customers/{org['id']}/contacts").get_json()
    assert len(listed) == 3
    # 只有最后设为首要的那个人是 primary
    primaries = [x for x in listed if x['is_primary']]
    assert len(primaries) == 1
    assert primaries[0]['name'] == '负责人-赵六'
    # 角色标签正确返回
    assert c2['role_label']
    assert c3['role'] == 'boss'


def test_set_primary_via_partial_update(client, db):
    """PUT 只传 is_primary 也能成功（部分更新，兼容「设为首要」单点操作）。"""
    org = create_customer(client, name='部分更新组织')
    c1 = _add_contact(client, org['id'], '甲')
    c2 = _add_contact(client, org['id'], '乙')

    resp = client.put(f"/api/contacts/{c2['id']}", json={'is_primary': True})
    assert resp.status_code == 200, resp.get_data(as_text=True)

    listed = client.get(f"/api/customers/{org['id']}/contacts").get_json()
    primaries = [x for x in listed if x['is_primary']]
    assert len(primaries) == 1
    assert primaries[0]['name'] == '乙'


def test_delete_primary_promotes_next_contact(client, db):
    """删除首要联系人后，自动把最早的一个顶上，组织始终有首要。"""
    org = create_customer(client, name='顶替测试组织')
    c1 = _add_contact(client, org['id'], '首要人')
    c2 = _add_contact(client, org['id'], '备用1')
    _add_contact(client, org['id'], '备用2')

    resp = client.delete(f"/api/contacts/{c1['id']}")
    assert resp.status_code == 200

    listed = client.get(f"/api/customers/{org['id']}/contacts").get_json()
    assert len(listed) == 2
    primaries = [x for x in listed if x['is_primary']]
    assert len(primaries) == 1
    assert primaries[0]['name'] == '备用1'


def test_empty_name_rejected(client, db):
    """姓名为空的联系人不被接受。"""
    org = create_customer(client, name='校验测试组织')
    resp = client.post(f"/api/customers/{org['id']}/contacts", json={'name': '   '})
    assert resp.status_code == 400
    assert '姓名' in resp.get_json()['error']


def test_contact_roles_endpoint(client, db):
    """角色下拉接口返回可用的角色定义。"""
    resp = client.get('/api/contact-roles')
    assert resp.status_code == 200
    roles = resp.get_json()
    assert isinstance(roles, list) and len(roles) > 0
    assert all('key' in r and 'label' in r for r in roles)


def test_contact_migration_from_legacy_customer(client, db):
    """迁移：把老客户记录里混着的人信息拆成一条首要联系人，且不重复迁移。"""
    from migrate import ensure_contacts_schema
    from models import Contact, Customer, db as _db

    # 模拟一条历史客户记录：带着姓名/电话/职位，但没有任何联系人
    legacy = Customer.query.filter_by(name='遗留客户').first()
    if not legacy:
        legacy = Customer(name='遗留客户', phone='13900000000', title='总经理',
                          company='遗留公司')
        _db.session.add(legacy)
        _db.session.commit()

    # 确保没有联系人
    Contact.query.filter_by(customer_id=legacy.id).delete()
    _db.session.commit()

    ensure_contacts_schema(_db, log=lambda *_: None)

    contacts = Contact.query.filter_by(customer_id=legacy.id).all()
    assert len(contacts) == 1
    assert contacts[0].name == '遗留客户'
    assert contacts[0].is_primary is True

    # 再跑一次不重复迁移
    ensure_contacts_schema(_db, log=lambda *_: None)
    assert Contact.query.filter_by(customer_id=legacy.id).count() == 1

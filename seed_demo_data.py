# -*- coding: utf-8 -*-
"""生成 5 条四流合一演示数据（走真实 HTTP 接口，触发全部自动联动逻辑）。

用法：
    /usr/bin/python3 seed_demo_data.py

说明：
- 连接真实数据库 ~/Library/Application Support/CRM/crm.db（不带 DATABASE_URL 时走默认路径）
- 所有演示客户/产品/结算单都带【演示】前缀，方便在界面识别与日后清理
- 生成前会提示已有演示数据；如需重跑，请先删除旧的【演示】客户及关联单据
- 数据库已在生成前手动备份（crm.db.before_seed_*）
"""
import os
import sys

os.environ.setdefault('FLASK_DEBUG', '0')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from models import Customer

app = create_app()
app.config['TESTING'] = True
client = app.test_client()

# 以内置 admin 身份建立会话（绕过密码，走真实接口与权限守卫）
with client.session_transaction() as sess:
    sess['user_id'] = 1
    sess['user_role'] = 'admin'
    sess['user_name'] = '演示数据'


def body(resp):
    try:
        return resp.get_json() or {}
    except Exception:
        return {}


def call(method, url, label, payload=None):
    resp = client.open(url, method=method, json=payload) if payload is not None \
        else client.open(url, method=method)
    data = body(resp)
    if resp.status_code >= 400 or data.get('error'):
        print(f'    ✗ {label}: HTTP {resp.status_code} {data.get("error", "")}')
        return None
    return data


def four_flow_line(case):
    flags = {i['key']: ('✅' if i['done'] else '❌') for i in case.get('four_flow_items', [])}
    return (f'状态={case.get("status_label")}  '
            f'合同{flags.get("contract")} 发票{flags.get("invoice")} '
            f'资金{flags.get("fund")} 货物{flags.get("goods")}')


# —— 防重复：已有【演示】客户则提示 ——
with app.app_context():
    if Customer.query.filter(Customer.name.like('【演示】%')).count():
        print('检测到已有【演示】数据，为避免重复，请先删除旧的演示客户及关联单据后再运行。')
        print('（如需重新生成，可先恢复备份 crm.db.before_seed_* 再运行本脚本）')
        raise SystemExit(0)

CUSTOMERS = [
    '【演示】华远科技有限公司',
    '【演示】鼎盛商贸集团',
    '【演示】蓝海电子股份公司',
    '【演示】宏图医疗器械公司',
    '【演示】星辰教育科技公司',
]

print('\n========== 开始生成 5 条四流合一演示数据 ==========\n')

# —— 1. 建演示产品（不碰真实库存）——
print('[准备] 创建演示产品…')
products = []
for idx, (name, sku, price) in enumerate([
    ('【演示】演示笔记本 Pro', 'DEMO-LAPTOP-PRO', 6400),
    ('【演示】演示办公显示器', 'DEMO-MONITOR-27', 4300),
    ('【演示】演示服务器主机', 'DEMO-SERVER-X1', 7000),
], 1):
    p = call('POST', '/api/products', f'产品 {name}', {
        'name': name, 'sku': sku, 'selling_price': price,
        'cost_price': round(price * 0.7, 2), 'stock': 200,
    })
    if p:
        products.append(p)

if len(products) < 3:
    print('产品创建不完整，终止。')
    raise SystemExit(1)
pl, pm, ps = products[0], products[1], products[2]

# —— 建本公司账户：结算单与收款流水要有明确的我方收付主体 ——
print('[本公司账户] 创建对公基本户与备用金户…')
own_main = call('POST', '/api/accounts', '本公司基本户', {
    'name': '本公司基本户', 'kind': 'own', 'holder': 'company',
    'account_type': 'public', 'bank_name': '招商银行深圳分行',
    'account_no': '755900000099', 'opening_balance': 500000,
    'is_default': True,
})
own_reserve = call('POST', '/api/accounts', '本公司备用金户', {
    'name': '本公司备用金户', 'kind': 'own', 'holder': 'company',
    'account_type': 'public', 'bank_name': '工商银行深圳分行',
    'account_no': '020000000099', 'opening_balance': 20000,
    'is_default': False,
})

cust_ids = []
for name in CUSTOMERS:
    c = call('POST', '/api/customers', f'客户 {name}', {
        'name': name, 'company': name.replace('【演示】', ''),
        'contact': '张经理', 'phone': '13800000000',
    })
    cust_ids.append(c['id'] if c else None)

if any(x is None for x in cust_ids):
    print('客户创建不完整，终止。')
    raise SystemExit(1)

# —— 给每个演示组织挂联系人，展示「一个合作组织多个联系人」——
# 联系人数据：姓名 / 职位 / 角色 / 手机 / 是否首要
CONTACTS_BY_ORG = [
    [('王建国', '采购经理', 'boss', '13800000001', True),
     ('李晓梅', '财务主管', 'finance', '13800000002', False)],
    [('陈志强', '业务总监', 'boss', '13800000003', True),
     ('刘敏', '跟单员', 'business', '13800000004', False)],
    [('赵鹏', '技术负责人', 'tech', '13800000005', True)],
    [('孙丽', '总经理', 'boss', '13800000006', True),
     ('周会计', '会计', 'finance', '13800000007', False)],
    [('吴老师', '校方负责人', 'boss', '13800000008', True)],
]
print('[联系人] 为各合作组织挂经办人 ...')
for cid, people in zip(cust_ids, CONTACTS_BY_ORG):
    for name, title, role, mobile, primary in people:
        call('POST', f'/api/customers/{cid}/contacts', '联系人 ' + name,
             {'name': name, 'title': title, 'role': role, 'mobile': mobile,
              'is_primary': primary})

# —— 给每个演示组织挂往来账户，让「往来账户与四流」板块不是空壳 ——
ACCOUNTS_BY_ORG = [
    ('华远科技-对公账户', '招商银行深圳分行', '755900000001', '李晓梅'),
    ('鼎盛商贸-对公账户', '工商银行北京分行', '020000000002', '刘敏'),
    ('蓝海电子-对公账户', '建设银行上海分行', '310000000003', '赵鹏'),
    ('宏图医疗-对公账户', '中国银行广州分行', '360000000004', '周会计'),
    ('星辰教育-对公账户', '农业银行杭州分行', '190000000005', '吴老师'),
]
print('[往来账户] 为各合作组织挂对公账户 ...')
for cid, (name, bank, account_no, contact) in zip(cust_ids, ACCOUNTS_BY_ORG):
    call('POST', '/api/accounts', '往来账户 ' + name, {
        'customer_id': cid, 'name': name, 'account_type': 'public',
        'bank_name': bank, 'account_no': account_no, 'contact': contact,
        'is_default': True,
    })


def create_order(customer_id, items, remark):
    return call('POST', '/api/orders', remark, {
        'customer_id': customer_id, 'items': items, 'notes': remark,
    })


def advance(order_id, times):
    for _ in range(times):
        r = call('POST', f'/api/orders/{order_id}/advance', '推进订单状态')
        if r is None:
            return False
    return True


def pay(order_id, amount, method='transfer'):
    return call('POST', f'/api/orders/{order_id}/payments', '登记收款', {
        'amount': amount, 'method': method,
        'note': '演示数据-货款回收',
    })


def detail(order_id):
    return call('GET', f'/api/orders/{order_id}', '读取订单详情')


def case_of(order_id):
    d = detail(order_id)
    return (d or {}).get('business_case')


def issue_invoice(case_id, no, amount, rate=13):
    tax = round(amount * rate / (100 + rate), 2)
    excl = round(amount - tax, 2)
    return call('POST', '/api/invoices', f'开票 {no}', {
        'case_id': case_id, 'invoice_no': no, 'invoice_type': 'special',
        'amount_excl_tax': excl, 'tax_rate': rate,
        'tax_amount': tax, 'total_amount': amount, 'status': 'issued',
    })


def add_goods(case_id, flow_type, qty, **extra):
    payload = {'case_id': case_id, 'flow_type': flow_type, 'quantity': qty}
    payload.update(extra)
    return call('POST', '/api/goods-flows', f'货物流 {flow_type}', payload)


# ===== 订单1：草稿（仅建单，四流全空）=====
print('\n[1/5] 草稿订单 —— 展示四流的起点（全部待办）')
o1 = create_order(cust_ids[0], [{'product_id': pl['id'], 'quantity': 2}], '演示1-草稿')
if o1:
    c1 = case_of(o1['id'])
    print(f'    订单 {o1["order_no"]} | 结算单 {c1["case_no"] if c1 else "-"} | {four_flow_line(c1) if c1 else "无结算单"}')

# ===== 订单2：资金流已通（建单 + 收款）=====
print('\n[2/5] 部分完成 —— 登记收款后资金流自动打通')
o2 = create_order(cust_ids[1], [{'product_id': pm['id'], 'quantity': 2}], '演示2-资金流')
if o2:
    pay(o2['id'], 8600)
    c2 = case_of(o2['id'])
    print(f'    订单 {o2["order_no"]} | 结算单 {c2["case_no"] if c2 else "-"} | {four_flow_line(c2) if c2 else "无结算单"}')

# ===== 订单3：合同+资金（推进到完成，自动生成合同回填）=====
print('\n[3/5] 部分完成 —— 订单完成后自动生成合同，合同流补齐')
o3 = create_order(cust_ids[2], [{'product_id': ps['id'], 'quantity': 5}], '演示3-合同+资金')
if o3:
    pay(o3['id'], 35000)
    advance(o3['id'], 3)  # pending → confirmed → shipped → completed
    c3 = case_of(o3['id'])
    print(f'    订单 {o3["order_no"]} | 结算单 {c3["case_no"] if c3 else "-"} | {four_flow_line(c3) if c3 else "无结算单"}')

# ===== 订单4：四流齐全（对账中）=====
print('\n[4/5] 四流齐全 —— 合同/发票/资金/货物全齐，进入对账中')
o4 = create_order(cust_ids[3], [{'product_id': pl['id'], 'quantity': 10}], '演示4-四流齐全')
if o4:
    pay(o4['id'], 64000)
    advance(o4['id'], 3)
    c4 = case_of(o4['id'])
    if c4:
        issue_invoice(c4['id'], 'DEMO-FP-0001', 56500, rate=13)
        add_goods(c4['id'], 'outbound', 10, doc_no='DEMO-CK-0001', remark='演示-仓库出库')
        add_goods(c4['id'], 'receipt', 10, signed_by='演示客户签收人', remark='演示-客户已签收')
        c4 = case_of(o4['id'])
    print(f'    订单 {o4["order_no"]} | 结算单 {c4["case_no"] if c4 else "-"} | {four_flow_line(c4) if c4 else "无结算单"}')

# ===== 订单5：已发货待签收（物流单联动）=====
print('\n[5/5] 已发货 —— 自动生成物流单并挂到结算单，等待客户签收')
o5 = create_order(cust_ids[4], [{'product_id': pm['id'], 'quantity': 5}], '演示5-已发货')
if o5:
    pay(o5['id'], 21500)
    advance(o5['id'], 2)  # pending → confirmed → shipped
    d5 = detail(o5['id'])
    c5 = (d5 or {}).get('business_case')
    ship = (d5 or {}).get('shipment') or {}
    print(f'    订单 {o5["order_no"]} | 结算单 {c5["case_no"] if c5 else "-"} | {four_flow_line(c5) if c5 else "无结算单"}')
    print(f'    物流单 {ship.get("tracking_number") or "-"}（承运：{ship.get("carrier") or "-"}）')

# —— 补充非货款往来，让资金看板同时展示付款与内部调拨 ——
print('\n[补充] 非货款资金往来（付款 / 内部调拨）')
if own_main:
    call('POST', '/api/fund-flows', '演示付款', {
        'direction': 'out', 'amount': 1280, 'from_account_id': own_main['id'],
        'category': 'other', 'method': 'bank', 'fund_type': 'other',
        'note': '演示-办公费用付款',
    })
if own_main and own_reserve:
    call('POST', '/api/fund-flows', '演示调拨', {
        'direction': 'internal', 'amount': 5000,
        'from_account_id': own_main['id'], 'to_account_id': own_reserve['id'],
        'category': 'transfer', 'method': 'bank', 'fund_type': 'other',
        'note': '演示-内部资金调拨',
    })

print('\n========== 生成完成 ==========')
print('查看方式：启动项目后，「合作组织」列表里有 5 条【演示】组织，点进详情页可看到「联系人」板块（多数组织有 2 个联系人）；')
print('          订单列表里有 5 条【演示】订单，点进来即可看到「四流与资金」板块；')
print('          左侧「资金结算 → 业务结算单」里有 5 张对应结算单，四流完成度各不相同。')
print('清理方式：恢复备份 ~/Library/Application Support/CRM/crm.db.before_seed_* 即可一键还原。\n')

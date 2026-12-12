"""资金结算看板测试：时间维度、组织筛选、统一资金流水口径。"""
from datetime import date, timedelta

from sqlalchemy import text

from models import Account, FundFlow, now_cn
from tests.conftest import create_customer, create_order, create_product


def _add_flow(db, flow_no, flow_date, direction, amount, customer_id,
              fund_type='corporate_payment', category='sale', status='confirmed'):
    db.session.add(FundFlow(
        flow_no=flow_no,
        flow_date=flow_date,
        direction=direction,
        amount=amount,
        category=category,
        method='bank',
        customer_id=customer_id,
        fund_type=fund_type,
        payer_type='partner',
        payee_type='company',
        payer_name='测试往来方',
        payee_name='本公司',
        reconciliation_status='unmatched',
        status=status,
        created_by='测试',
    ))


def _summary(resp):
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp.get_json()


def test_funds_dashboard_period_and_customer_filter(client, db):
    today = now_cn().date()
    month_start = date(today.year, today.month, 1)
    if today.month == 1:
        prev_month = date(today.year - 1, 12, 1)
    else:
        prev_month = date(today.year, today.month - 1, 1)

    org_a = create_customer(client, '看板组织A')
    org_b = create_customer(client, '看板组织B')

    _add_flow(db, 'DASH-F-001', month_start, 'in', 1000, org_a['id'])
    _add_flow(db, 'DASH-F-002', month_start + timedelta(days=1), 'out', 200,
              org_a['id'], category='purchase')
    _add_flow(db, 'DASH-F-003', month_start, 'in', 500, org_b['id'])
    _add_flow(db, 'DASH-F-004', prev_month, 'in', 300, org_a['id'])
    _add_flow(db, 'DASH-F-005', month_start, 'in', 999, org_a['id'], status='void')
    db.session.commit()

    month = _summary(client.get(
        f'/api/funds/dashboard?period=month&year={today.year}&month={today.month}'))
    s = month['summary']
    assert s['total_in'] == 1500
    assert s['total_out'] == 200
    assert s['net'] == 1300
    assert s['count'] == 3, '红冲流水不应进入看板'
    assert month['period']['granularity'] == 'day'
    assert len(month['trend']) >= 28

    names = {row['name']: row for row in month['distribution']['customers']}
    assert names['看板组织A']['total_in'] == 1000
    assert names['看板组织A']['total_out'] == 200
    assert names['看板组织B']['net'] == 500
    assert '看板组织A' not in {r['name'] for r in month['distribution']['customers'] if r['net'] == 999}

    org = _summary(client.get(
        f'/api/funds/dashboard?period=month&year={today.year}&month={today.month}'
        f'&customer_id={org_a["id"]}'))
    assert org['summary']['total_in'] == 1000
    assert org['summary']['total_out'] == 200
    assert org['summary']['count'] == 2

    year = _summary(client.get(f'/api/funds/dashboard?period=year&year={today.year}'))
    if prev_month.year == today.year:
        assert year['summary']['total_in'] == 1800
        assert year['summary']['total_out'] == 200
    assert year['period']['granularity'] == 'month'
    assert len(year['trend']) == 12

    custom = _summary(client.get(
        f'/api/funds/dashboard?period=custom&start_date={month_start}&end_date={month_start}'))
    assert custom['summary']['count'] == 2, '单日自定义区间应只含当天两笔收款'

    options = {o['id']: o['name'] for o in year['meta']['customer_options']}
    assert options[org_a['id']] == '看板组织A'
    assert options[org_b['id']] == '看板组织B'


def test_order_refund_syncs_fund_flow(client, db):
    db.session.add(Account(name='退款测试公户', kind='own', holder='company',
                           account_type='public', is_default=True))
    db.session.commit()
    org = create_customer(client, '退款客户')
    product = create_product(client, '退款商品', price=200)
    order = create_order(client, org['id'], product['id'], quantity=1)

    pay = client.post(f"/api/orders/{order['id']}/payments",
                      json={'amount': 200, 'method': 'bank'})
    assert pay.status_code == 201, pay.get_data(as_text=True)
    refund = client.post(f"/api/orders/{order['id']}/refunds",
                         json={'amount': 50, 'method': 'bank', 'note': '测试退款'})
    assert refund.status_code == 201, refund.get_data(as_text=True)

    rows = db.session.execute(text("""
        SELECT direction, amount, fund_type, reference_no
        FROM fund_flow WHERE order_id = :oid ORDER BY id
    """), {'oid': order['id']}).fetchall()
    assert len(rows) == 2, '退款应同步生成一笔资金流水'
    assert any(r[0] == 'out' and float(r[1]) == 50 and r[2] == 'refund'
               for r in rows)

    detail = client.get(f"/api/orders/{order['id']}").get_json()
    assert len(detail['fund_flows']) == 2

    dashboard = _summary(client.get('/api/funds/dashboard?period=all'))
    assert any(f.get('reference_no', '').startswith('REFUND#')
               and f.get('direction') == 'out' for f in dashboard['recent_flows'])

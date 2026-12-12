# -*- coding: utf-8 -*-
"""把演示组织里「迁移生成的伪联系人（公司名当人名）」修正为真实经办人，
并给部分组织补第二个联系人，展示「一个合作组织多个联系人」。

走真实 HTTP 接口，顺带验证联系人 PUT/POST 功能。可重复执行（幂等）。
"""
import os
import sys

os.environ.setdefault('FLASK_DEBUG', '0')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from models import Customer, Contact, db

app = create_app()
app.config['TESTING'] = True
client = app.test_client()
with client.session_transaction() as sess:
    sess['user_id'] = 1
    sess['user_role'] = 'admin'
    sess['user_name'] = '联系人修正'

# 组织名 -> [(姓名, 职位, 角色, 手机), ...]，第一个为首要联系人
PLAN = {
    '【演示】华远科技有限公司': [
        ('王建国', '采购经理', 'boss', '13800000001'),
        ('李晓梅', '财务主管', 'finance', '13800000002'),
    ],
    '【演示】鼎盛商贸集团': [
        ('陈志强', '业务总监', 'boss', '13800000003'),
        ('刘敏', '跟单员', 'business', '13800000004'),
    ],
    '【演示】蓝海电子股份公司': [
        ('赵鹏', '技术负责人', 'tech', '13800000005'),
    ],
    '【演示】宏图医疗器械公司': [
        ('孙丽', '总经理', 'boss', '13800000006'),
        ('周会计', '会计', 'finance', '13800000007'),
    ],
    '【演示】星辰教育科技公司': [
        ('吴老师', '校方负责人', 'boss', '13800000008'),
    ],
}


def is_pseudo(name, org_name):
    """迁移生成的伪联系人：名字就是公司名（含【演示】）"""
    return name == org_name or name.replace('【演示】', '') == org_name.replace('【演示】', '')


with app.app_context():
    for org in Customer.query.filter(Customer.name.like('【演示】%')).order_by(Customer.id).all():
        people = PLAN.get(org.name)
        if not people:
            continue

        existing = Contact.query.filter_by(customer_id=org.id).order_by(Contact.id).all()
        # 找到伪联系人（第一个即为首要的那个）
        pseudo = next((c for c in existing if is_pseudo(c.name or '', org.name)), None)

        # 已经有真实人名联系人 -> 视为已修正，跳过（幂等）
        if existing and not pseudo:
            names = [c.name for c in existing]
            print(f'SKIP [{org.id}] {org.name}: 已有真实联系人 {names}')
            continue

        # 删掉伪联系人，稍后按计划重建
        if pseudo:
            db.session.delete(pseudo)
            db.session.commit()

        for idx, (name, title, role, mobile) in enumerate(people):
            payload = {
                'name': name, 'title': title, 'role': role, 'mobile': mobile,
                'is_primary': (idx == 0),
            }
            resp = client.post(f'/api/customers/{org.id}/contacts', json=payload)
            if resp.status_code >= 400:
                print(f'ERR  {name}: HTTP {resp.status_code} {resp.get_data(as_text=True)[:120]}')
            else:
                print(f'OK   [{org.id}] {org.name} <- {name} ({title}/{role})')

        final = Contact.query.filter_by(customer_id=org.id) \
            .order_by(Contact.is_primary.desc(), Contact.id).all()
        print(f'     => 共 {len(final)} 人, 首要: {next((c.name for c in final if c.is_primary), "-")}')

print('\n完成。启动项目后在「合作组织」详情页可看到联系人板块。')

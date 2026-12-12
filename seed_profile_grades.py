# -*- coding: utf-8 -*-
"""给 5 个演示合作组织设置不同等级的画像（A-F 梯度），走真实接口。

各组织用 8 项雷达指标自动算出对应等级（不手动锁定），
启动时点开画像即可看到等级徽章与综合分。可重复执行（幂等）。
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
with client.session_transaction() as sess:
    sess['user_id'] = 1
    sess['user_role'] = 'admin'
    sess['user_name'] = '画像评级演示'

# 组织名 -> 目标等级对应的 8 项指标值（1-10）
# 8 项：决策力/影响力/专业度/技术认知/紧迫度/预算/意愿/关系紧密度
METRICS_KEYS = (
    'decision_power', 'influence', 'professionalism', 'tech_awareness',
    'urgency', 'budget', 'willingness', 'relationship_closeness',
)
PLAN = {
    '【演示】华远科技有限公司': (10, 9, 9, 9, 9, 10, 10, 9),   # A
    '【演示】鼎盛商贸集团':     (9, 8, 8, 7, 8, 8, 9, 8),       # B
    '【演示】蓝海电子股份公司': (7, 7, 7, 7, 6, 7, 7, 6),       # C
    '【演示】宏图医疗器械公司': (6, 5, 6, 5, 5, 6, 5, 5),       # D
    '【演示】星辰教育科技公司': (2, 2, 3, 2, 2, 2, 2, 2),       # F
}

STRATEGY = {
    'A': '高层定期对接，优先配置资源，推进年度框架协议。',
    'B': '固定节奏回访，补齐短板维度，争取升级 A 级。',
    'C': '按计划跟进，用成功案例培养需求，观察决策链。',
    'D': '标准化跟进，控制投入，等待明确采购信号再加码。',
    'F': '维持最低限度联系，列入长尾池定期筛选。',
}

with app.app_context():
    for org in Customer.query.filter(Customer.name.like('【演示】%')).order_by(Customer.id).all():
        values = PLAN.get(org.name)
        if not values:
            continue
        payload = {k: v for k, v in zip(METRICS_KEYS, values)}
        payload['grade'] = 'auto'  # 恢复自动评级
        payload['strategy'] = ''
        resp = client.put(f"/api/customers/{org.id}/profile", json=payload)
        if resp.status_code >= 400:
            print(f'ERR  {org.name}: HTTP {resp.status_code} {resp.get_data(as_text=True)[:120]}')
            continue
        data = resp.get_json()
        grade = data.get('grade')
        payload['strategy'] = STRATEGY.get(grade, '')
        # 补写经营建议文本（不传 grade，保持自动评级、不锁定）
        client.put(f"/api/customers/{org.id}/profile", json={'strategy': payload['strategy']})
        print(f'OK   {org.name}: 综合分 {data.get("score")} -> {grade} 级 ({data.get("grade_info", {}).get("name", "")})')

print('\n完成。启动项目后在任意演示组织的「人物画像」板块可看到 A-F 等级徽章。')

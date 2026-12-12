"""人物画像 A-F 综合评级：算法边界、A 最高 F 最低、手动覆盖、API 集成。"""

from conftest import create_customer
from models import PROFILE_GRADES, CustomerProfile, grade_from_score, get_profile_grade


def test_grade_order_is_a_to_f():
    """等级定义顺序：A 最高、F 最低，分数下限递减。"""
    keys = [g['key'] for g in PROFILE_GRADES]
    assert keys == ['A', 'B', 'C', 'D', 'E', 'F']
    mins = [g['min_score'] for g in PROFILE_GRADES]
    assert mins == sorted(mins, reverse=True), '分数下限应递减'
    assert mins[0] > mins[-1]


def test_grade_from_score_boundaries():
    """综合分映射边界：8.5→A、8.4→B，3.6→E，1.0→F。"""
    assert grade_from_score(10)['key'] == 'A'
    assert grade_from_score(8.5)['key'] == 'A'
    assert grade_from_score(8.49)['key'] == 'B'
    assert grade_from_score(7.2)['key'] == 'B'
    assert grade_from_score(6.0)['key'] == 'C'
    assert grade_from_score(4.8)['key'] == 'D'
    assert grade_from_score(3.6)['key'] == 'E'
    assert grade_from_score(1.0)['key'] == 'F'


def test_get_profile_grade_invalid_falls_back_to_f():
    assert get_profile_grade('Z')['key'] == 'F'
    assert get_profile_grade('A')['key'] == 'A'


def test_computed_grade_from_metrics(client, db):
    """指标全高→A；全低→F；默认中间值→D。"""
    org = create_customer(client, name='评级算法客户')
    profile = CustomerProfile(customer_id=org['id'])
    db.session.add(profile)
    db.session.commit()

    for key in ('decision_power', 'influence', 'professionalism', 'tech_awareness',
                'urgency', 'budget', 'willingness', 'relationship_closeness'):
        setattr(profile, key, 10)
    assert profile.computed_grade == 'A'

    for key in ('decision_power', 'influence', 'professionalism', 'tech_awareness',
                'urgency', 'budget', 'willingness', 'relationship_closeness'):
        setattr(profile, key, 1)
    assert profile.computed_grade == 'F'


def test_manual_grade_override(client, db):
    """手动锁定等级优先于自动计算。"""
    org = create_customer(client, name='手动评级客户')
    profile = CustomerProfile(customer_id=org['id'])
    db.session.add(profile)
    db.session.commit()

    for key in ('decision_power', 'willingness', 'budget', 'influence',
                'professionalism', 'relationship_closeness', 'urgency', 'tech_awareness'):
        setattr(profile, key, 10)
    db.session.commit()
    assert profile.effective_grade == 'A'

    profile.grade = 'C'
    profile.grade_locked = True
    db.session.commit()
    assert profile.effective_grade == 'C', '手动等级应覆盖自动结果'


def test_profile_api_returns_grade(client, db):
    """GET 画像接口返回等级与选项列表。"""
    org = create_customer(client, name='画像接口客户')
    resp = client.get(f"/api/customers/{org['id']}/profile")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['profile']['grade'] in {g['key'] for g in PROFILE_GRADES}
    assert data['profile']['grade_info']['key'] == data['profile']['grade']
    assert isinstance(data['profile']['score'], (int, float))
    assert len(data['grades']) == 6


def test_profile_api_manual_and_auto(client, db):
    """PUT 手动指定 A；再传 auto 恢复自动（低指标→F）。"""
    org = create_customer(client, name='画像API评级客户')
    resp = client.put(f"/api/customers/{org['id']}/profile", json={'grade': 'A'})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['grade'] == 'A'
    assert data['grade_manual'] is True

    resp2 = client.put(f"/api/customers/{org['id']}/profile", json={
        'grade': 'auto',
        'decision_power': 1, 'willingness': 1, 'budget': 1, 'influence': 1,
        'professionalism': 1, 'relationship_closeness': 1, 'urgency': 1, 'tech_awareness': 1,
    })
    assert resp2.status_code == 200
    data2 = resp2.get_json()
    assert data2['grade'] == 'F'
    assert data2['grade_manual'] is False

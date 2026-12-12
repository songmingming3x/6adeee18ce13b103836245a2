import json
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.types import TypeDecorator
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from zoneinfo import ZoneInfo
    CN_TZ = ZoneInfo('Asia/Shanghai')
except Exception:  # 极老版本 Python / 缺少 tzdata 时退回系统本地时间
    CN_TZ = None


def now_cn():
    """全站统一使用北京时间（naive datetime，便于 SQLite 存储和前端直接展示）。

    使用显式时区而不是 datetime.now()，这样即使系统时区被改成别的地区，
    统计口径仍然是北京时间。
    """
    if CN_TZ is not None:
        return datetime.now(CN_TZ).replace(tzinfo=None)
    return datetime.now()


def from_timestamp_cn(ts):
    """把 unix 时间戳转成北京时间（naive）"""
    if CN_TZ is not None:
        return datetime.fromtimestamp(ts, CN_TZ).replace(tzinfo=None)
    return datetime.fromtimestamp(ts)

db = SQLAlchemy()


class Money(TypeDecorator):
    """精确金额类型（SQLite 下最稳的折中方案）。

    设计取舍：
    - 底层用 NUMERIC(12, 2)，SQLite 没有原生 decimal，实际以 REAL 存储；
    - 写入时把任何数值（float/str/Decimal）统一 quantize 到 0.01（ROUND_HALF_UP），
      避免 0.1 + 0.2 这类二进制浮点误差被原样写进库；
    - 读取时仍返回 float，保证项目里现有的大量 float 运算、`round()` 调用
      以及 JSON 接口的数值形状完全不变（前端不需要改）。
    - 如果全站改用「分」存整数，需要改动所有业务代码和接口出参，风险远大于收益，
      因此选择「定点 2 位小数 + 读写两端都做量化」。
    """
    impl = db.Numeric(12, 2)
    cache_ok = True

    @staticmethod
    def _as_money(value):
        return Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        try:
            return self._as_money(value)
        except (ArithmeticError, ValueError, TypeError, AttributeError):
            # 脏数据（如空串、'abc'）写库时按 0 处理，避免整条业务 500
            return Decimal('0.00')

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        try:
            return float(self._as_money(value))
        except (ArithmeticError, ValueError, TypeError, AttributeError):
            return 0.0


# 客户-标签 多对多关联表
customer_tags = db.Table('customer_tags',
    db.Column('customer_id', db.Integer, db.ForeignKey('customer.id'), primary_key=True),
    db.Column('tag_id', db.Integer, db.ForeignKey('tag.id'), primary_key=True)
)


class Customer(db.Model):
    """客户模型"""
    __tablename__ = 'customer'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    company = db.Column(db.String(200), index=True)
    tax_no = db.Column(db.String(50), default='')  # 公司税号（开票用，可为空）
    # 本公司（供方）：勾选后作为合同乙方的默认抬头来源，全局只保留一条
    is_own_company = db.Column(db.Boolean, default=False, index=True)
    bank_name = db.Column(db.String(200), default='')   # 开户银行
    bank_account = db.Column(db.String(80), default='')  # 银行账号
    # 合作主体信息（原 PartnerOrg 合并：客户公司就是合作组织，不再单独建表）
    org_code = db.Column(db.String(50), unique=True, index=True)
    credit_code = db.Column(db.String(18), unique=True, index=True)  # 统一社会信用代码
    org_type = db.Column(db.String(20), default='customer', index=True)  # customer/supplier/both
    legal_person = db.Column(db.String(100), default='')
    tax_address = db.Column(db.String(300), default='')
    tax_phone = db.Column(db.String(50), default='')
    title = db.Column(db.String(100))  # 职位
    phone = db.Column(db.String(50))
    email = db.Column(db.String(200))
    address = db.Column(db.String(500))
    website = db.Column(db.String(200))
    notes = db.Column(db.Text)  # 备注
    avatar = db.Column(db.String(500))  # 头像URL
    priority = db.Column(db.Integer, default=3)  # 优先级 1-5
    status = db.Column(db.String(20), default='active')  # active, inactive, potential
    sales_stage = db.Column(db.String(20), default='lead')  # 销售阶段：lead, interest, proposal, quotation, won, lost
    stage_changed_at = db.Column(db.DateTime)  # 最近一次阶段变更时间
    estimated_value = db.Column(Money, default=0)  # 预计成交金额
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 归属销售（负责人）
    owner_id = db.Column(db.Integer, db.ForeignKey('employee.id'), index=True)

    # 组织架构：上级
    manager_id = db.Column(db.Integer, db.ForeignKey('customer.id'))
    department = db.Column(db.String(100))  # 部门

    # 关联
    tags = db.relationship('Tag', secondary=customer_tags, backref='customers')
    interactions = db.relationship('Interaction', backref='customer', lazy='dynamic',
                                    cascade='all, delete-orphan')
    careers = db.relationship('Career', backref='customer', lazy='dynamic',
                              cascade='all, delete-orphan',
                              order_by='Career.start_date.desc()')

    # 自引用：上级和下属
    manager = db.relationship('Customer', remote_side=[id], backref='subordinates')

    # 关系：作为关系起点和终点
    relationships_from = db.relationship(
        'Relationship',
        foreign_keys='Relationship.from_customer_id',
        backref='from_customer',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    relationships_to = db.relationship(
        'Relationship',
        foreign_keys='Relationship.to_customer_id',
        backref='to_customer',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    @property
    def all_relationships(self):
        """获取该客户的所有关系（双向）"""
        from_rels = self.relationships_from.all()
        to_rels = self.relationships_to.all()
        return from_rels + to_rels

    def to_dict(self, include_relationships=False, include_tags=True, include_org=False):
        # 老版本把优先级存成 high/medium/low 文本，这里统一规范成 1~5 的整数
        _priority_map = {'urgent': 5, 'high': 4, 'normal': 3, 'medium': 3, 'low': 2}
        try:
            _priority = int(self.priority)
            if not 1 <= _priority <= 5:
                _priority = 3
        except (TypeError, ValueError):
            _priority = _priority_map.get(str(self.priority or '').strip().lower(), 3)

        data = {
            'id': self.id,
            'name': self.name,
            'company': self.company,
            'tax_no': self.tax_no or '',
            'is_own_company': bool(self.is_own_company),
            'bank_name': self.bank_name or '',
            'bank_account': self.bank_account or '',
            'org_code': self.org_code or '',
            'credit_code': self.credit_code or self.tax_no or '',
            'org_type': self.org_type or 'customer',
            'org_type_label': _enum_info(PARTNER_ORG_TYPES, self.org_type or 'customer')['label'],
            'legal_person': self.legal_person or '',
            'tax_address': self.tax_address or '',
            'tax_phone': self.tax_phone or '',
            'title': self.title,
            'phone': self.phone,
            'email': self.email,
            'address': self.address,
            'website': self.website,
            'notes': self.notes,
            'avatar': self.avatar,
            'priority': _priority,
            'status': self.status,
            'sales_stage': self.sales_stage,
            'stage_changed_at': self.stage_changed_at.isoformat() if self.stage_changed_at else None,
            'estimated_value': self.estimated_value or 0,
            'department': self.department,
            'manager_id': self.manager_id,
            'owner_id': self.owner_id,
            'owner_name': self.owner.name if getattr(self, 'owner', None) else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_tags:
            data['tags'] = [tag.to_dict() for tag in self.tags]
        if include_relationships:
            rels = []
            for rel in self.all_relationships:
                is_from = rel.from_customer_id == self.id
                rels.append({
                    'id': rel.id,
                    'type': rel.rel_type,
                    'direction': rel.direction,
                    'strength': rel.strength,
                    'notes': rel.notes,
                    'related_customer': {
                        'id': rel.to_customer_id if is_from else rel.from_customer_id,
                        'name': rel.to_customer.name if is_from else rel.from_customer.name,
                        'company': rel.to_customer.company if is_from else rel.from_customer.company,
                        'title': rel.to_customer.title if is_from else rel.from_customer.title,
                    },
                    'is_outgoing': is_from,  # True=我发起的关系, False=对方指向我的关系
                    'created_at': rel.created_at.isoformat() if rel.created_at else None,
                })
            data['relationships'] = rels
        if include_org:
            # 上级信息
            if self.manager:
                data['manager'] = {
                    'id': self.manager.id,
                    'name': self.manager.name,
                    'title': self.manager.title,
                    'department': self.manager.department,
                }
            else:
                data['manager'] = None
            # 直接下属
            data['subordinates'] = [
                {
                    'id': sub.id,
                    'name': sub.name,
                    'title': sub.title,
                    'department': sub.department,
                }
                for sub in self.subordinates
            ]
            # 下属数量
            data['subordinate_count'] = len(self.subordinates)
        return data


class Relationship(db.Model):
    """客户关系模型 - 精确建模客户之间的关联"""
    __tablename__ = 'relationship'

    id = db.Column(db.Integer, primary_key=True)
    from_customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    to_customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)

    # 关系类型 - 预定义类型，也可自定义
    rel_type = db.Column(db.String(50), nullable=False, index=True)
    """
    常用关系类型：
    - colleague: 同事
    - manager: 上级 (有向: from是下属, to是上级)
    - subordinate: 下属 (有向: from是上级, to是下属)
    - client: 客户 (有向: from是我方, to是客户)
    - supplier: 供应商 (有向: from是我方, to是供应商)
    - partner: 合作伙伴
    - friend: 朋友
    - family: 家人
    - classmate: 同学
    - referrer: 引荐人 (有向: from是被引荐人, to是引荐人)
    - competitor: 竞争对手
    """

    # 方向性: directed(有向) / undirected(无向)
    direction = db.Column(db.String(20), default='undirected')

    # 关系强度: 1-5 (1=很弱, 5=很强)
    strength = db.Column(db.Integer, default=3)

    notes = db.Column(db.Text)  # 关系说明
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    __table_args__ = (
        db.Index('idx_relationship_pair', 'from_customer_id', 'to_customer_id'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'from_customer_id': self.from_customer_id,
            'to_customer_id': self.to_customer_id,
            'from_customer_name': self.from_customer.name if self.from_customer else None,
            'to_customer_name': self.to_customer.name if self.to_customer else None,
            'rel_type': self.rel_type,
            'direction': self.direction,
            'strength': self.strength,
            'notes': self.notes,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class Tag(db.Model):
    """标签模型 - 用于客户分类"""
    __tablename__ = 'tag'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False, unique=True, index=True)
    color = db.Column(db.String(20), default='#0063CC')  # 标签颜色
    created_at = db.Column(db.DateTime, default=now_cn)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'color': self.color,
            'customer_count': len(self.customers) if hasattr(self, 'customers') else 0,
        }


class CustomerProfile(db.Model):
    """客户画像 - 雷达图指标和应对策略"""
    __tablename__ = 'customer_profile'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, unique=True, index=True)

    # 雷达图八项指标 (1-10分)
    decision_power = db.Column(db.Integer, default=5)     # 决策力
    influence = db.Column(db.Integer, default=5)          # 影响力
    professionalism = db.Column(db.Integer, default=5)    # 专业度
    relationship_closeness = db.Column(db.Integer, default=3)  # 关系紧密度
    willingness = db.Column(db.Integer, default=5)        # 合作意愿
    budget = db.Column(db.Integer, default=5)             # 预算能力
    tech_awareness = db.Column(db.Integer, default=5)     # 技术认知
    urgency = db.Column(db.Integer, default=3)            # 紧迫程度

    # 综合评级（A-F，A 最高 F 最低；由八项指标自动算，可手动锁定覆盖）
    grade = db.Column(db.String(2), default='', index=True)        # A/B/C/D/E/F，空=按指标自动算
    grade_locked = db.Column(db.Boolean, default=False)            # 手动锁定等级后不再自动变

    # 应对策略
    strategy = db.Column(db.Text, default='')  # 应对策略/沟通技巧
    strengths = db.Column(db.Text, default='')  # 这个人的优势/特点
    weaknesses = db.Column(db.Text, default='') # 这个人的弱势/注意点

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 关联
    customer = db.relationship('Customer', backref=db.backref('profile', uselist=False, lazy='joined'))

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'decision_power': self.decision_power,
            'influence': self.influence,
            'professionalism': self.professionalism,
            'relationship_closeness': self.relationship_closeness,
            'willingness': self.willingness,
            'budget': self.budget,
            'tech_awareness': self.tech_awareness,
            'urgency': self.urgency,
            'grade': self.effective_grade,
            'grade_manual': bool(self.grade_locked and self.grade),
            'grade_info': get_profile_grade(self.effective_grade),
            'score': round(self.computed_score, 2),
            'strategy': self.strategy,
            'strengths': self.strengths,
            'weaknesses': self.weaknesses,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    @property
    def computed_score(self):
        """按八项雷达指标加权算综合分（1-10）。权重体现对成交的影响。"""
        weights = {
            'decision_power': 1.3,    # 决策力：能不能拍板
            'willingness': 1.3,       # 合作意愿
            'budget': 1.2,            # 预算能力
            'influence': 1.0,
            'professionalism': 0.9,
            'relationship_closeness': 0.9,
            'urgency': 1.0,
            'tech_awareness': 0.8,
        }
        total_w = 0.0
        total = 0.0
        for key, w in weights.items():
            total += (getattr(self, key, 5) or 5) * w
            total_w += w
        return total / total_w if total_w else 5.0

    @property
    def computed_grade(self):
        """按综合分自动映射等级（A 最高 F 最低）。"""
        return grade_from_score(self.computed_score)['key']

    @property
    def effective_grade(self):
        """当前生效等级：手动锁定优先，否则按指标自动算。"""
        if self.grade_locked and self.grade:
            return self.grade
        return self.computed_grade


# 雷达图指标定义
RADAR_METRICS = [
    {'key': 'decision_power', 'label': '决策力', 'icon': '⚡', 'color': '#C8102E'},
    {'key': 'influence', 'label': '影响力', 'icon': '👑', 'color': '#B25000'},
    {'key': 'professionalism', 'label': '专业度', 'icon': '🎓', 'color': '#7B3FA0'},
    {'key': 'tech_awareness', 'label': '技术认知', 'icon': '🔧', 'color': '#0071A8'},
    {'key': 'urgency', 'label': '紧迫程度', 'icon': '⏱️', 'color': '#8A6D00'},
    {'key': 'budget', 'label': '预算能力', 'icon': '💰', 'color': '#1B7F3B'},
    {'key': 'willingness', 'label': '合作意愿', 'icon': '🤝', 'color': '#0071A8'},
    {'key': 'relationship_closeness', 'label': '关系紧密度', 'icon': '❤️', 'color': '#A21CAF'},
]

# 人物画像综合评级：A 最高、F 最低，顺序递减；由八项指标算出，可手动锁定。
# min_score 为该档综合分下限（含）。颜色由暖到冷体现等级递减。
PROFILE_GRADES = [
    {'key': 'A', 'name': 'A 级 · 核心客户', 'min_score': 8.5, 'color': '#C8102E',
     'desc': '决策力、意愿、预算俱佳，重点维护对象',
     'advice': '高层对接，优先资源与年度框架协议，绑定长期合作'},
    {'key': 'B', 'name': 'B 级 · 重点客户', 'min_score': 7.2, 'color': '#D85A30',
     'desc': '整体优质，个别维度待提升',
     'advice': '固定节奏回访，补齐短板维度，争取升级 A 级'},
    {'key': 'C', 'name': 'C 级 · 潜力客户', 'min_score': 6.0, 'color': '#BA7517',
     'desc': '基础良好，仍有成长空间',
     'advice': '按计划跟进，用案例培养需求，观察决策链'},
    {'key': 'D', 'name': 'D 级 · 普通客户', 'min_score': 4.8, 'color': '#3B6D11',
     'desc': '各项中等，合作意愿一般',
     'advice': '标准化跟进，控制投入，等待明确信号再加码'},
    {'key': 'E', 'name': 'E 级 · 观察客户', 'min_score': 3.6, 'color': '#5F5E5A',
     'desc': '意愿或预算偏低，成交概率不高',
     'advice': '低成本触达，不投入专属资源，季度复盘一次'},
    {'key': 'F', 'name': 'F 级 · 低效客户', 'min_score': 0.0, 'color': '#888780',
     'desc': '多项指标偏低，短期难成交',
     'advice': '维持最低限度联系，列入长尾池定期筛选'},
]


def get_profile_grade(key):
    """按 key 取画像等级配置，非法 key 回退到最低档 F。"""
    for item in PROFILE_GRADES:
        if item['key'] == key:
            return item
    return PROFILE_GRADES[-1]


def grade_from_score(score):
    """按综合分（1-10）映射画像等级，A 最高 F 最低。"""
    try:
        s = float(score)
    except (TypeError, ValueError):
        s = 5.0
    for item in PROFILE_GRADES:
        if s >= item['min_score']:
            return item
    return PROFILE_GRADES[-1]


# 物流状态定义
SHIPMENT_STATUS = [
    {'key': 'pending', 'label': '待发货', 'icon': '📦', 'color': '#5B6470', 'step': 0},
    {'key': 'shipped', 'label': '已发货', 'icon': '🚚', 'color': '#0071A8', 'step': 1},
    {'key': 'in_transit', 'label': '运输中', 'icon': '🛰️', 'color': '#7B3FA0', 'step': 2},
    {'key': 'out_for_delivery', 'label': '派送中', 'icon': '📮', 'color': '#B25000', 'step': 3},
    {'key': 'delivered', 'label': '已签收', 'icon': '✅', 'color': '#1B7F3B', 'step': 4},
    {'key': 'exception', 'label': '异常', 'icon': '⚠️', 'color': '#C8102E', 'step': -1},
]


class Shipment(db.Model):
    """物流运单"""
    __tablename__ = 'shipment'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=True, index=True)  # 关联订单
    case_id = db.Column(db.Integer, db.ForeignKey('business_case.id'), nullable=True, index=True)  # 关联业务结算单

    # 运单基本信息
    tracking_number = db.Column(db.String(100), unique=True, index=True)  # 物流单号
    carrier = db.Column(db.String(50))  # 快递公司/承运商
    content = db.Column(db.Text)  # 物流内容/物品描述

    # 时间节点
    shipped_at = db.Column(db.DateTime)  # 发货时间
    estimated_arrival = db.Column(db.DateTime)  # 预计到达时间
    delivered_at = db.Column(db.DateTime)  # 实际签收时间

    # 状态
    status = db.Column(db.String(30), default='pending')  # pending, shipped, in_transit, out_for_delivery, delivered, exception

    # 物流费用
    cost = db.Column(Money, default=0)
    currency = db.Column(db.String(10), default='CNY')

    # 备注
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 关联
    customer = db.relationship('Customer', backref=db.backref('shipments', lazy='dynamic', cascade='all, delete-orphan'))
    case = db.relationship('BusinessCase', backref=db.backref('shipments', lazy='dynamic'))
    tracking_events = db.relationship('TrackingEvent', backref='shipment', lazy='dynamic',
                                       cascade='all, delete-orphan', order_by='TrackingEvent.event_time.asc()')

    def get_status_info(self):
        for s in SHIPMENT_STATUS:
            if s['key'] == self.status:
                return s
        return SHIPMENT_STATUS[0]

    def get_progress(self):
        """返回进度百分比 0-100"""
        status_info = self.get_status_info()
        step = status_info.get('step', 0)
        if step < 0:
            return 50  # 异常显示中间
        return int(step / 4 * 100)

    def to_dict(self, include_events=True):
        data = {
            'id': self.id,
            'customer_id': self.customer_id,
            'tracking_number': self.tracking_number,
            'carrier': self.carrier,
            'content': self.content,
            'shipped_at': self.shipped_at.isoformat() if self.shipped_at else None,
            'estimated_arrival': self.estimated_arrival.isoformat() if self.estimated_arrival else None,
            'delivered_at': self.delivered_at.isoformat() if self.delivered_at else None,
            'status': self.status,
            'status_info': self.get_status_info(),
            'progress': self.get_progress(),
            'cost': self.cost,
            'currency': self.currency,
            'notes': self.notes,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'customer_name': self.customer.name if self.customer else None,
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else None,
            'case_id': self.case_id,
            'case_no': self.case.case_no if self.case else None,
            'four_flow_status': self.case.status if self.case else None,
        }
        if include_events:
            data['tracking_events'] = [e.to_dict() for e in self.tracking_events]
        else:
            data['event_count'] = self.tracking_events.count()
        return data


class TrackingEvent(db.Model):
    """物流轨迹节点"""
    __tablename__ = 'tracking_event'

    id = db.Column(db.Integer, primary_key=True)
    shipment_id = db.Column(db.Integer, db.ForeignKey('shipment.id'), nullable=False, index=True)

    location = db.Column(db.String(200))  # 地点
    description = db.Column(db.String(500))  # 描述
    event_time = db.Column(db.DateTime, default=now_cn)  # 时间
    event_type = db.Column(db.String(50))  # 类型：pickup, transit, out_for_delivery, delivery, exception

    created_at = db.Column(db.DateTime, default=now_cn)

    def to_dict(self):
        return {
            'id': self.id,
            'shipment_id': self.shipment_id,
            'location': self.location,
            'description': self.description,
            'event_time': self.event_time.isoformat() if self.event_time else None,
            'event_type': self.event_type,
        }


class Interaction(db.Model):
    """互动/跟进记录"""
    __tablename__ = 'interaction'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)

    # 互动类型: call, email, meeting, note, task
    type = db.Column(db.String(20), default='note')
    title = db.Column(db.String(200))
    content = db.Column(db.Text)
    interaction_date = db.Column(db.DateTime, default=now_cn)
    created_at = db.Column(db.DateTime, default=now_cn)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'type': self.type,
            'title': self.title,
            'content': self.content,
            'interaction_date': self.interaction_date.isoformat() if self.interaction_date else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ========== 职业生涯 ==========

class Career(db.Model):
    """客户职业生涯/工作经历"""
    __tablename__ = 'career'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    company = db.Column(db.String(200), nullable=False)  # 公司名称
    title = db.Column(db.String(100), nullable=False)  # 职位
    department = db.Column(db.String(100))  # 部门
    start_date = db.Column(db.Date, nullable=False)  # 开始时间
    end_date = db.Column(db.Date)  # 结束时间（null 表示当前在职）
    is_current = db.Column(db.Boolean, default=False)  # 是否当前在职
    location = db.Column(db.String(100))  # 工作地点
    salary = db.Column(Money)  # 薪资（可选）
    description = db.Column(db.Text)  # 工作描述/职责
    achievements = db.Column(db.Text)  # 主要成就
    reason_for_leaving = db.Column(db.String(500))  # 离职原因
    manager_name = db.Column(db.String(100))  # 当时的上级姓名
    manager_contact = db.Column(db.String(200))  # 上级联系方式
    colleague_names = db.Column(db.String(500))  # 重要同事（逗号分隔）
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    @property
    def duration_years(self):
        """工作年限（年）"""
        end = self.end_date or now_cn().date()
        if not self.start_date:
            return 0
        delta = end - self.start_date
        return round(delta.days / 365.25, 1)

    @property
    def duration_months(self):
        """工作年限（月）"""
        end = self.end_date or now_cn().date()
        if not self.start_date:
            return 0
        months = (end.year - self.start_date.year) * 12 + (end.month - self.start_date.month)
        return max(1, months)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'company': self.company,
            'title': self.title,
            'department': self.department,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'is_current': self.is_current,
            'location': self.location,
            'salary': self.salary,
            'description': self.description,
            'achievements': self.achievements,
            'reason_for_leaving': self.reason_for_leaving,
            'manager_name': self.manager_name,
            'manager_contact': self.manager_contact,
            'colleague_names': self.colleague_names,
            'duration_years': self.duration_years,
            'duration_months': self.duration_months,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


# 预定义的关系类型常量
RELATIONSHIP_TYPES = [
    {'key': 'colleague', 'label': '同事', 'direction': 'undirected', 'icon': '👥'},
    {'key': 'manager', 'label': '上级', 'direction': 'directed', 'icon': '👔'},
    {'key': 'subordinate', 'label': '下属', 'direction': 'directed', 'icon': '💼'},
    {'key': 'client', 'label': '客户', 'direction': 'directed', 'icon': '🤝'},
    {'key': 'supplier', 'label': '供应商', 'direction': 'directed', 'icon': '📦'},
    {'key': 'partner', 'label': '合作伙伴', 'direction': 'undirected', 'icon': '🤝'},
    {'key': 'friend', 'label': '朋友', 'direction': 'undirected', 'icon': '😊'},
    {'key': 'spouse', 'label': '夫妻', 'direction': 'undirected', 'icon': '💑'},
    {'key': 'couple', 'label': '情侣', 'direction': 'undirected', 'icon': '💏'},
    {'key': 'sibling', 'label': '兄弟姐妹', 'direction': 'undirected', 'icon': '👫'},
    {'key': 'sister', 'label': '姐妹', 'direction': 'undirected', 'icon': '👭'},
    {'key': 'family', 'label': '家人', 'direction': 'undirected', 'icon': '👨‍👩‍👧'},
    {'key': 'classmate', 'label': '同学', 'direction': 'undirected', 'icon': '🎓'},
    {'key': 'referrer', 'label': '引荐人', 'direction': 'directed', 'icon': '📨'},
    {'key': 'competitor', 'label': '竞争对手', 'direction': 'undirected', 'icon': '⚔️'},
]


# ========== 产品管理 ==========

class Product(db.Model):
    """产品模型"""
    __tablename__ = 'product'

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(50), unique=True, nullable=False, index=True)  # 产品编号/SKU
    name = db.Column(db.String(200), nullable=False, index=True)  # 产品名称
    category = db.Column(db.String(100), index=True)  # 产品分类
    brand = db.Column(db.String(100))  # 品牌
    spec = db.Column(db.String(200))  # 规格/型号
    color = db.Column(db.String(50))  # 颜色
    unit = db.Column(db.String(20), default='件')  # 单位：件/箱/个/套/台
    barcode = db.Column(db.String(50))  # 条形码
    weight = db.Column(db.Float, default=0)  # 重量(kg)
    dimensions = db.Column(db.String(100))  # 尺寸
    origin = db.Column(db.String(100))  # 产地
    supplier = db.Column(db.String(200))  # 供应商

    # 价格体系
    cost_price = db.Column(Money, default=0)  # 成本价
    list_price = db.Column(Money, default=0)  # 定价（吊牌价/建议零售价）
    selling_price = db.Column(Money, default=0)  # 售价（实际售价）
    discount = db.Column(db.Float, default=0)  # 折扣率（0-1，如0.8表示8折）——比率，非金额，保持 Float

    # 库存
    stock = db.Column(db.Integer, default=0)  # 当前库存
    safety_stock = db.Column(db.Integer, default=0)  # 安全库存阈值
    shipped_quantity = db.Column(db.Integer, default=0)  # 累计出货量
    shipped_amount = db.Column(Money, default=0)  # 累计出货金额

    status = db.Column(db.String(20), default='active')  # active/discontinued/out_of_stock
    description = db.Column(db.Text)  # 产品描述
    notes = db.Column(db.Text)  # 备注
    image_url = db.Column(db.String(500))  # 产品图片

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 关联的库存变动记录
    stock_movements = db.relationship('StockMovement', backref='product', lazy='dynamic',
                                       cascade='all, delete-orphan')

    @property
    def gross_profit(self):
        """单件毛利"""
        return self.selling_price - self.cost_price

    @property
    def gross_margin(self):
        """毛利率（%）"""
        if self.selling_price == 0:
            return 0
        return round((self.selling_price - self.cost_price) / self.selling_price * 100, 2)

    @property
    def stock_value(self):
        """库存总价值（按成本）"""
        return self.stock * self.cost_price

    @property
    def stock_sales_value(self):
        """库存销售价值（按售价）"""
        return self.stock * self.selling_price

    @property
    def actual_selling_price(self):
        """实际折后售价"""
        if self.discount > 0:
            return round(self.selling_price * self.discount, 2)
        return self.selling_price

    def to_dict(self, include_stats=False):
        data = {
            'id': self.id,
            'sku': self.sku,
            'name': self.name,
            'category': self.category,
            'brand': self.brand,
            'spec': self.spec,
            'color': self.color,
            'unit': self.unit,
            'barcode': self.barcode,
            'weight': self.weight,
            'dimensions': self.dimensions,
            'origin': self.origin,
            'supplier': self.supplier,
            'cost_price': self.cost_price,
            'list_price': self.list_price,
            'selling_price': self.selling_price,
            'discount': self.discount,
            'stock': self.stock,
            'safety_stock': self.safety_stock,
            'shipped_quantity': self.shipped_quantity,
            'shipped_amount': self.shipped_amount,
            'status': self.status,
            'description': self.description,
            'notes': self.notes,
            'image_url': self.image_url,
            'gross_profit': self.gross_profit,
            'gross_margin': self.gross_margin,
            'stock_value': self.stock_value,
            'stock_sales_value': self.stock_sales_value,
            'actual_selling_price': self.actual_selling_price,
            'is_low_stock': self.stock <= self.safety_stock and self.safety_stock > 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_stats:
            data['movement_count'] = self.stock_movements.count()
        return data


class StockMovement(db.Model):
    """库存变动记录"""
    __tablename__ = 'stock_movement'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    movement_type = db.Column(db.String(20), nullable=False)  # in/out/adjust/loss
    quantity = db.Column(db.Integer, nullable=False)  # 变动数量（正数）
    before_stock = db.Column(db.Integer, default=0)  # 变动前库存
    after_stock = db.Column(db.Integer, default=0)  # 变动后库存
    unit_price = db.Column(Money, default=0)  # 单价（入库成本或出库售价）
    total_amount = db.Column(Money, default=0)  # 总金额
    reason = db.Column(db.String(200))  # 原因/备注
    operator = db.Column(db.String(50))  # 操作人
    reference_no = db.Column(db.String(100))  # 关联单号（运单号/采购单号等）
    batch_no = db.Column(db.String(50), index=True)  # 批量操作单号

    created_at = db.Column(db.DateTime, default=now_cn)

    def to_dict(self):
        type_labels = {
            'in': '入库',
            'out': '出库',
            'adjust': '盘点调整',
            'loss': '损耗',
        }
        return {
            'id': self.id,
            'product_id': self.product_id,
            'movement_type': self.movement_type,
            'movement_type_label': type_labels.get(self.movement_type, self.movement_type),
            'quantity': self.quantity,
            'before_stock': self.before_stock,
            'after_stock': self.after_stock,
            'unit_price': self.unit_price,
            'total_amount': self.total_amount,
            'reason': self.reason,
            'operator': self.operator,
            'reference_no': self.reference_no,
            'batch_no': self.batch_no,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# 订单状态定义
ORDER_STATUS = [
    {'key': 'pending', 'label': '待确认', 'icon': '⏳', 'color': '#B45309', 'step': 0},
    {'key': 'confirmed', 'label': '已确认', 'icon': '✅', 'color': '#0063CC', 'step': 1},
    {'key': 'shipped', 'label': '已发货', 'icon': '🚚', 'color': '#6D28D9', 'step': 2},
    {'key': 'completed', 'label': '已完成', 'icon': '🎉', 'color': '#1B7F3B', 'step': 3},
    {'key': 'cancelled', 'label': '已取消', 'icon': '❌', 'color': '#D70015', 'step': -1},
]


# 收款状态（应收）
PAYMENT_STATUS = [
    {'key': 'unpaid',  'label': '未收款', 'icon': '🔴', 'color': '#D70015'},
    {'key': 'partial', 'label': '部分收款', 'icon': '🟡', 'color': '#B45309'},
    {'key': 'paid',    'label': '已收清', 'icon': '🟢', 'color': '#1B7F3B'},
]

# 收款方式
PAYMENT_METHODS = [
    {'key': 'transfer', 'label': '银行转账', 'icon': '🏦'},
    {'key': 'cash',     'label': '现金',     'icon': '💵'},
    {'key': 'wechat',   'label': '微信',     'icon': '💚'},
    {'key': 'alipay',   'label': '支付宝',   'icon': '💙'},
    {'key': 'card',     'label': '刷卡',     'icon': '💳'},
    {'key': 'prepaid',  'label': '预付款抵扣', 'icon': '💰'},
]

# 跟进待办状态
FOLLOWUP_STATUS = [
    {'key': 'pending',   'label': '待跟进', 'icon': '⏳', 'color': '#B45309'},
    {'key': 'done',      'label': '已完成', 'icon': '✅', 'color': '#1B7F3B'},
    {'key': 'cancelled', 'label': '已取消', 'icon': '🚫', 'color': '#5B6470'},
]


CONTRACT_STATUS = [
    {'key': 'draft', 'label': '草拟中', 'icon': '📝', 'color': '#5B6470'},
    {'key': 'signed', 'label': '已签署', 'icon': '✍️', 'color': '#0063CC'},
    {'key': 'executing', 'label': '执行中', 'icon': '⚙️', 'color': '#6D28D9'},
    {'key': 'completed', 'label': '已完成', 'icon': '🎉', 'color': '#1B7F3B'},
    {'key': 'terminated', 'label': '已终止', 'icon': '⏹️', 'color': '#D70015'},
]


class Contract(db.Model):
    """合同模型"""
    __tablename__ = 'contract'

    id = db.Column(db.Integer, primary_key=True)
    contract_no = db.Column(db.String(50), unique=True, nullable=False, index=True)  # 合同编号
    title = db.Column(db.String(200), nullable=False)  # 合同标题
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)  # 关联客户
    owner_id = db.Column(db.Integer, db.ForeignKey('employee.id'), index=True)  # 归属销售

    # 合同金额
    total_amount = db.Column(Money, default=0)  # 合同总金额

    # 期限
    start_date = db.Column(db.Date)  # 开始日期
    end_date = db.Column(db.Date)  # 结束日期

    # 状态
    status = db.Column(db.String(30), default='draft')  # draft, signed, executing, completed, terminated

    # 甲方（需方）信息快照 —— 下单时的客户抬头，之后客户改名也不影响已签合同
    party_a_company = db.Column(db.String(200), default='')  # 公司名称
    party_a_phone = db.Column(db.String(50), default='')  # 联系电话
    party_a_address = db.Column(db.String(500), default='')  # 地址
    party_a_tax_no = db.Column(db.String(50), default='')  # 开票税号

    # 乙方信息（本公司 / 供方）
    party_b_name = db.Column(db.String(200), default='')  # 公司名称
    party_b_contact = db.Column(db.String(100), default='')  # 负责人
    party_b_phone = db.Column(db.String(50), default='')  # 联系电话
    party_b_address = db.Column(db.String(500), default='')  # 地址
    party_b_tax_no = db.Column(db.String(50), default='')  # 开票税号
    party_b_bank = db.Column(db.String(200), default='')  # 开户银行
    party_b_account = db.Column(db.String(80), default='')  # 银行账号

    # 合同条款（结构化 JSON：质量标准 / 交提货 / 结算 / 供货时限 / 违约金 / 担保 / 纠纷 / 生效）
    terms_json = db.Column(db.Text, default='{}')

    # 签署信息
    signed_date = db.Column(db.Date)  # 签署日期
    party_a_signatory = db.Column(db.String(100), default='')  # 甲方签约人
    party_b_signatory = db.Column(db.String(100), default='')  # 乙方签约人

    # 商品明细（JSON存储，灵活）
    items_json = db.Column(db.Text, default='[]')  # [{name, spec, unit, price, quantity, subtotal}]

    notes = db.Column(db.Text)  # 备注/合同条款

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 关联
    customer = db.relationship('Customer', backref=db.backref('contracts', lazy='dynamic', cascade='all, delete-orphan'))
    orders = db.relationship('Order', backref='contract', lazy='dynamic')  # 合同下的订单

    def get_status_info(self):
        for s in CONTRACT_STATUS:
            if s['key'] == self.status:
                return s
        return CONTRACT_STATUS[0]

    @property
    def items(self):
        """解析商品明细"""
        try:
            return json.loads(self.items_json or '[]')
        except (json.JSONDecodeError, TypeError):
            return []

    @items.setter
    def items(self, value):
        self.items_json = json.dumps(value, ensure_ascii=False)

    @property
    def item_count(self):
        """商品总件数"""
        return sum(i.get('quantity', 0) for i in self.items)

    @property
    def terms(self):
        """结构化合同条款"""
        try:
            value = json.loads(self.terms_json or '{}')
            return value if isinstance(value, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    @terms.setter
    def terms(self, value):
        self.terms_json = json.dumps(value or {}, ensure_ascii=False)

    def to_dict(self, include_items=True, include_customer=False, include_orders=False):
        data = {
            'id': self.id,
            'contract_no': self.contract_no,
            'title': self.title,
            'customer_id': self.customer_id,
            'total_amount': self.total_amount,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'status': self.status,
            'status_info': self.get_status_info(),
            'party_a_company': self.party_a_company,
            'party_a_phone': self.party_a_phone,
            'party_a_address': self.party_a_address,
            'party_a_tax_no': self.party_a_tax_no,
            'party_b_name': self.party_b_name,
            'party_b_contact': self.party_b_contact,
            'party_b_phone': self.party_b_phone,
            'party_b_address': self.party_b_address,
            'party_b_tax_no': self.party_b_tax_no,
            'party_b_bank': self.party_b_bank,
            'party_b_account': self.party_b_account,
            'signed_date': self.signed_date.isoformat() if self.signed_date else None,
            'party_a_signatory': self.party_a_signatory,
            'party_b_signatory': self.party_b_signatory,
            'notes': self.notes,
            'owner_id': self.owner_id,
            'owner_name': self.owner.name if getattr(self, 'owner', None) else None,
            'item_count': self.item_count,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_items:
            data['items'] = self.items
            data['terms'] = self.terms
        if include_customer and self.customer:
            data['customer'] = {
                'id': self.customer.id,
                'name': self.customer.name,
                'phone': self.customer.phone,
                'company': self.customer.company,
            }
        if include_orders:
            data['orders'] = [o.to_dict(include_items=False) for o in self.orders]
        return data


class Order(db.Model):
    """订单模型"""
    __tablename__ = 'orders'  # 用 orders 避免和 SQL 关键字冲突

    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(50), unique=True, nullable=False, index=True)  # 订单号
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('employee.id'), index=True)  # 归属销售
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), nullable=True)  # 关联合同
    
    # 收货信息（冗余存储，防止客户信息变动影响历史订单）
    contact_name = db.Column(db.String(100))
    contact_phone = db.Column(db.String(50))
    shipping_address = db.Column(db.String(500))
    
    # 金额
    subtotal = db.Column(Money, default=0)  # 商品小计
    discount = db.Column(Money, default=0)  # 折扣金额
    shipping_fee = db.Column(Money, default=0)  # 运费
    total_amount = db.Column(Money, default=0)  # 订单总金额
    
    # 状态
    status = db.Column(db.String(30), default='pending')  # pending, confirmed, shipped, completed, cancelled
    
    # 时间节点
    order_date = db.Column(db.DateTime, default=now_cn)  # 下单时间
    confirmed_at = db.Column(db.DateTime)  # 确认时间
    shipped_at = db.Column(db.DateTime)  # 发货时间
    completed_at = db.Column(db.DateTime)  # 完成时间
    cancelled_at = db.Column(db.DateTime)  # 取消时间
    
    notes = db.Column(db.Text)  # 备注

    # 支付信息
    pay_method = db.Column(db.String(20), default='cash')  # cash/wechat/alipay/card/member
    member_paid = db.Column(Money, default=0)  # 其中会员余额支付金额

    # 应收管理
    received_amount = db.Column(Money, default=0)   # 已收金额（收款单累计）
    due_date = db.Column(db.DateTime)                  # 应收到期日（按账期）

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)
    
    # 关联
    customer = db.relationship('Customer', backref=db.backref('orders', lazy='dynamic', cascade='all, delete-orphan'))
    items = db.relationship('OrderItem', backref='order', lazy='joined',
                            cascade='all, delete-orphan', order_by='OrderItem.id.asc()')
    shipment = db.relationship('Shipment', backref=db.backref('order', uselist=False), uselist=False)
    
    @property
    def payment_status(self):
        """收款状态：unpaid / partial / paid"""
        total = round(self.total_amount or 0, 2)
        received = round(self.received_amount or 0, 2)
        if total <= 0:
            return 'paid'
        if received <= 0:
            return 'unpaid'
        if received + 0.01 >= total:
            return 'paid'
        return 'partial'

    @property
    def payment_status_info(self):
        for item in PAYMENT_STATUS:
            if item['key'] == self.payment_status:
                return item
        return PAYMENT_STATUS[0]

    @property
    def overdue_days(self):
        """逾期天数（未收清且有到期日）"""
        if self.payment_status == 'paid' or not self.due_date:
            return 0
        delta = (now_cn() - self.due_date).days
        return delta if delta > 0 else 0

    def get_status_info(self):
        for s in ORDER_STATUS:
            if s['key'] == self.status:
                return s
        return ORDER_STATUS[0]
    
    def get_progress(self):
        """返回进度百分比 0-100"""
        status_info = self.get_status_info()
        step = status_info.get('step', 0)
        if step < 0:
            return 0
        return int(step / 3 * 100)
    
    @property
    def item_count(self):
        """商品总件数"""
        return sum(item.quantity for item in self.items)
    
    def to_dict(self, include_items=True, include_customer=False, include_shipment=False):
        data = {
            'id': self.id,
            'order_no': self.order_no,
            'customer_id': self.customer_id,
            'contract_id': self.contract_id,
            'contact_name': self.contact_name,
            'contact_phone': self.contact_phone,
            'shipping_address': self.shipping_address,
            'subtotal': self.subtotal or 0,
            'discount': self.discount or 0,
            'shipping_fee': self.shipping_fee or 0,
            'total_amount': self.total_amount or 0,
            'status': self.status,
            'status_info': self.get_status_info(),
            'progress': self.get_progress(),
            'item_count': self.item_count,
            'order_date': self.order_date.isoformat() if self.order_date else None,
            'confirmed_at': self.confirmed_at.isoformat() if self.confirmed_at else None,
            'shipped_at': self.shipped_at.isoformat() if self.shipped_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'notes': self.notes,
            'pay_method': self.pay_method or 'cash',
            'member_paid': round(self.member_paid or 0, 2),
            'received_amount': round(self.received_amount or 0, 2),
            'receivable': round((self.total_amount or 0) - (self.received_amount or 0), 2),
            'payment_status': self.payment_status,
            'payment_status_info': self.payment_status_info,
            'due_date': self.due_date.isoformat() if self.due_date else None,
            'overdue_days': self.overdue_days,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'customer_name': self.customer.name if self.customer else None,
            'customer_company': self.customer.company if self.customer else None,
            'owner_id': self.owner_id,
            'owner_name': self.owner.name if getattr(self, 'owner', None) else None,
        }
        if include_items:
            data['items'] = [item.to_dict() for item in self.items]
        if include_customer and self.customer:
            data['customer'] = self.customer.to_dict()
        if include_shipment and self.shipment:
            data['shipment'] = self.shipment.to_dict(include_events=False)
        return data


class OrderItem(db.Model):
    """订单项"""
    __tablename__ = 'order_item'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    
    # 产品快照（冗余存储，防止产品信息变动影响历史订单）
    product_name = db.Column(db.String(200), nullable=False)
    product_sku = db.Column(db.String(50))
    product_spec = db.Column(db.String(200))
    
    quantity = db.Column(db.Integer, default=1)  # 数量
    unit_price = db.Column(Money, default=0)  # 单价
    subtotal = db.Column(Money, default=0)  # 小计
    
    created_at = db.Column(db.DateTime, default=now_cn)
    
    # 关联
    product = db.relationship('Product', backref='order_items')
    
    def to_dict(self):
        return {
            'id': self.id,
            'order_id': self.order_id,
            'product_id': self.product_id,
            'product_name': self.product_name,
            'product_sku': self.product_sku,
            'product_spec': self.product_spec,
            'quantity': self.quantity,
            'unit_price': self.unit_price,
            'subtotal': self.subtotal,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# 产品状态常量
PRODUCT_STATUS = [
    {'key': 'active', 'label': '在售', 'color': '#1B7F3B', 'icon': '✅'},
    {'key': 'out_of_stock', 'label': '缺货', 'color': '#C8102E', 'icon': '⚠️'},
    {'key': 'discontinued', 'label': '停产', 'color': '#5B6470', 'icon': '🚫'},
]

# 库存变动类型
STOCK_MOVEMENT_TYPES = [
    {'key': 'in', 'label': '入库', 'color': '#1B7F3B', 'icon': '📥', 'positive': True},
    {'key': 'out', 'label': '出库', 'color': '#C8102E', 'icon': '📤', 'positive': False},
    {'key': 'adjust', 'label': '盘点调整', 'color': '#7B3FA0', 'icon': '🔄', 'positive': None},
    {'key': 'loss', 'label': '损耗', 'color': '#8A6D00', 'icon': '💔', 'positive': False},
]


# ============================================================
# 会员体系（B2B 采购成长版）
# ============================================================
# 设计要点：
# 1) 等级看「近 12 个月采购额」而不是累计充值 —— 奖励持续采购，不奖励囤钱
#    滚动窗口天然实现「保级/淘汰」：一年不采购自动掉级
# 2) 权益是组合拳：折扣 + 积分倍率 + 协议返点 + 账期 + 信用额度 + 服务
# 3) 积分可抵货款（100 积分 = 1 元，单笔最多抵 30%）
# 4) 会员按 RFM 自动分层：高价值 / 活跃 / 沉睡 / 流失 / 新会员 / 未首购

MEMBER_GROWTH_WINDOW_DAYS = 365  # 等级考核窗口：近 12 个月

MEMBER_LEVELS = [
    {
        'key': 'v1', 'name': '普通会员', 'icon': '🎫', 'color': '#5B6470',
        'threshold': 0, 'discount': 1.00, 'points_rate': 1.0, 'rebate_rate': 0.0,
        'payment_days': 0, 'credit_limit': 0,
        'perks': ['基础报价', '标准交付'],
        'desc': '开卡即享；近 12 个月采购满 5 万升银卡',
    },
    {
        'key': 'v2', 'name': '银卡会员', 'icon': '🥈', 'color': '#5B6470',
        'threshold': 50000, 'discount': 0.98, 'points_rate': 1.2, 'rebate_rate': 0.01,
        'payment_days': 15, 'credit_limit': 50000,
        'perks': ['98 折', '1% 返点', '15 天账期', '专属客服'],
        'desc': '近 12 个月采购满 15 万升金卡',
    },
    {
        'key': 'v3', 'name': '金卡会员', 'icon': '🥇', 'color': '#8A6D00',
        'threshold': 150000, 'discount': 0.95, 'points_rate': 1.5, 'rebate_rate': 0.02,
        'payment_days': 30, 'credit_limit': 150000,
        'perks': ['95 折', '2% 返点', '30 天账期', '优先发货', '免费实施'],
        'desc': '近 12 个月采购满 50 万升铂金',
    },
    {
        'key': 'v4', 'name': '铂金会员', 'icon': '💎', 'color': '#0071A8',
        'threshold': 500000, 'discount': 0.92, 'points_rate': 2.0, 'rebate_rate': 0.03,
        'payment_days': 45, 'credit_limit': 500000,
        'perks': ['92 折', '3% 返点', '45 天账期', '专属客户经理', '优先排期'],
        'desc': '近 12 个月采购满 150 万升战略伙伴',
    },
    {
        'key': 'v5', 'name': '战略伙伴', 'icon': '👑', 'color': '#C8102E',
        'threshold': 1500000, 'discount': 0.88, 'points_rate': 3.0, 'rebate_rate': 0.05,
        'payment_days': 60, 'credit_limit': 1500000,
        'perks': ['88 折', '5% 返点', '60 天账期', '年度框架协议', '定制开发支持'],
        'desc': '最高等级，享受年度框架价与联合方案',
    },
]

MEMBER_STATUS = [
    {'key': 'active', 'label': '正常',   'color': '#1B7F3B', 'icon': '✅'},
    {'key': 'frozen', 'label': '已冻结', 'color': '#C8102E', 'icon': '❄️'},
]

# 会员分层（RFM 简化版）—— 每层配一条营销动作建议
MEMBER_SEGMENTS = [
    {
        'key': 'high_value', 'label': '高价值', 'icon': '👑', 'color': '#C8102E',
        'desc': '近 12 个月采购额 ≥ 20 万且 ≥ 3 单',
        'advice': '安排客户经理回访，推年度框架协议 / 增购模块，优先给资源',
    },
    {
        'key': 'active', 'label': '活跃', 'icon': '🔥', 'color': '#1B7F3B',
        'desc': '最近 30 天内有采购',
        'advice': '保持交付节奏，做交叉销售（配套服务/培训）',
    },
    {
        'key': 'sleeping', 'label': '沉睡', 'icon': '😴', 'color': '#B45309',
        'desc': '31~90 天没有采购',
        'advice': '发送续约/升级方案，或安排一次免费巡检唤起需求',
    },
    {
        'key': 'lost', 'label': '流失预警', 'icon': '⚠️', 'color': '#D70015',
        'desc': '超过 90 天没有采购',
        'advice': '负责人上门回访，了解流失原因，给回归专享折扣',
    },
    {
        'key': 'new', 'label': '新会员', 'icon': '🌱', 'color': '#0063CC',
        'desc': '开卡 30 天内且还没首购',
        'advice': '首购礼包 + 产品培训，尽快完成第一单',
    },
    {
        'key': 'idle', 'label': '未首购', 'icon': '🧊', 'color': '#5B6470',
        'desc': '开卡超过 30 天仍无采购',
        'advice': '低成本触达（案例/白皮书），或由销售跟进试用',
    },
]

# 单笔充值赠送比例（取满足条件的最高档）—— 预付款充值场景
RECHARGE_BONUS_TIERS = [
    {'threshold': 20000, 'rate': 0.12, 'label': '满 20000 赠 12%'},
    {'threshold': 10000, 'rate': 0.08, 'label': '满 10000 赠 8%'},
    {'threshold': 5000,  'rate': 0.05, 'label': '满 5000 赠 5%'},
    {'threshold': 1000,  'rate': 0.03, 'label': '满 1000 赠 3%'},
]

# 会员流水类型
MEMBER_TRANSACTION_TYPES = [
    {'key': 'recharge', 'label': '充值',     'color': '#1B7F3B', 'icon': '💰', 'sign': 1},
    {'key': 'consume',  'label': '消费',     'color': '#C8102E', 'icon': '🛒', 'sign': -1},
    {'key': 'refund',   'label': '退款',     'color': '#0071A8', 'icon': '↩️', 'sign': 1},
    {'key': 'adjust',   'label': '调整',     'color': '#7B3FA0', 'icon': '🔧', 'sign': 0},
    {'key': 'earn',     'label': '积分获取', 'color': '#8A6D00', 'icon': '✨', 'sign': 0},
    {'key': 'redeem',   'label': '积分抵现', 'color': '#B25000', 'icon': '🎟️', 'sign': 0},
]

# 积分规则
MEMBER_POINTS_PER_YUAN = 1      # 基础：消费 1 元 = 1 积分（再乘等级倍率）
MEMBER_POINTS_TO_CASH = 100     # 100 积分 = 1 元
MEMBER_MAX_POINTS_RATIO = 0.30  # 单笔最多用积分抵扣 30%


def get_member_level(key):
    """按 key 取会员等级配置"""
    for level in MEMBER_LEVELS:
        if level['key'] == key:
            return level
    return MEMBER_LEVELS[0]


def get_member_level_by_amount(amount):
    """按近 12 个月采购额推算等级"""
    level = MEMBER_LEVELS[0]
    for item in MEMBER_LEVELS:
        if (amount or 0) >= item['threshold']:
            level = item
    return level


# 兼容旧调用（历史代码里叫 by_recharge）
def get_member_level_by_recharge(total_recharge):
    return get_member_level_by_amount(total_recharge)


def get_next_member_level(key):
    """取下一个等级配置，已是最高级返回 None"""
    keys = [l['key'] for l in MEMBER_LEVELS]
    if key not in keys:
        return None
    idx = keys.index(key)
    if idx + 1 < len(MEMBER_LEVELS):
        return MEMBER_LEVELS[idx + 1]
    return None


def get_member_segment(key):
    for seg in MEMBER_SEGMENTS:
        if seg['key'] == key:
            return seg
    return MEMBER_SEGMENTS[-1]


def calc_recharge_bonus(amount):
    """计算充值赠送金额与对应档位"""
    amount = float(amount or 0)
    for tier in RECHARGE_BONUS_TIERS:
        if amount >= tier['threshold']:
            return round(amount * tier['rate'], 2), tier
    return 0.0, None


def get_member_transaction_type(key):
    for t in MEMBER_TRANSACTION_TYPES:
        if t['key'] == key:
            return t
    return MEMBER_TRANSACTION_TYPES[0]


class Member(db.Model):
    """会员卡：与客户一对一，采购成长（等级）+ 预付款余额 + 积分"""
    __tablename__ = 'member'

    id = db.Column(db.Integer, primary_key=True)
    member_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), unique=True,
                            nullable=False, index=True)

    level = db.Column(db.String(20), default='v1', index=True)       # v1~v5
    level_locked = db.Column(db.Boolean, default=False)              # 锁定等级（不参与自动升降级）
    status = db.Column(db.String(20), default='active', index=True)  # active/frozen

    balance = db.Column(Money, default=0)             # 预付款余额（可抵扣货款）
    total_recharge = db.Column(Money, default=0)      # 累计充值
    total_bonus = db.Column(Money, default=0)         # 累计赠送
    total_consumed = db.Column(Money, default=0)      # 累计消费
    points = db.Column(db.Integer, default=0)         # 可用积分

    joined_at = db.Column(db.DateTime, default=now_cn)
    expires_at = db.Column(db.Date)                   # 有效期（空=长期有效）
    remark = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    # 关联
    customer = db.relationship(
        'Customer',
        backref=db.backref('member_card', uselist=False, cascade='all, delete-orphan'),
    )
    transactions = db.relationship(
        'MemberTransaction', backref='member', lazy='dynamic',
        cascade='all, delete-orphan', order_by='MemberTransaction.id.desc()',
    )

    # ---------- 业务方法 ----------

    def get_level_info(self):
        return get_member_level(self.level)

    def get_status_info(self):
        for s in MEMBER_STATUS:
            if s['key'] == self.status:
                return s
        return MEMBER_STATUS[0]

    @property
    def discount_rate(self):
        """会员折扣率，1.0 表示无折扣"""
        return float(self.get_level_info().get('discount', 1.0))

    @property
    def points_rate(self):
        return float(self.get_level_info().get('points_rate', 1.0))

    @property
    def points_value(self):
        """积分可抵扣金额（元）"""
        return round((self.points or 0) / MEMBER_POINTS_TO_CASH, 2)

    def benefits(self):
        """当前等级的全部权益"""
        lv = self.get_level_info()
        return {
            'discount': lv['discount'],
            'discount_text': f"{round(lv['discount'] * 10, 1)} 折" if lv['discount'] < 1 else '无折扣',
            'points_rate': lv['points_rate'],
            'rebate_rate': lv['rebate_rate'],
            'payment_days': lv['payment_days'],
            'credit_limit': lv['credit_limit'],
            'perks': lv['perks'],
        }

    def growth_stats(self, window_days=None):
        """近 N 个月采购统计（默认 12 个月），排除已取消订单"""
        from datetime import timedelta

        window_days = window_days or MEMBER_GROWTH_WINDOW_DAYS
        cache_key = f'_growth_cache_{window_days}'
        cached = getattr(self, cache_key, None)
        if cached is not None:
            return cached
        since = now_cn() - timedelta(days=window_days)
        stats = {
            'window_days': window_days,
            'amount': 0.0,
            'orders': 0,
            'avg_order': 0.0,
            'last_order_at': None,
            'days_since_last': None,
        }
        if not self.customer_id:
            return stats

        amount, orders = db.session.query(
            db.func.coalesce(db.func.sum(Order.total_amount), 0.0),
            db.func.count(Order.id),
        ).filter(
            Order.customer_id == self.customer_id,
            Order.status != 'cancelled',
            Order.order_date >= since,
        ).one()

        last = Order.query.filter(
            Order.customer_id == self.customer_id,
            Order.status != 'cancelled',
        ).order_by(Order.order_date.desc()).first()

        stats['amount'] = round(float(amount or 0), 2)
        stats['orders'] = int(orders or 0)
        stats['avg_order'] = round(stats['amount'] / stats['orders'], 2) if stats['orders'] else 0.0
        if last and last.order_date:
            stats['last_order_at'] = last.order_date.isoformat()
            stats['days_since_last'] = max(0, (now_cn() - last.order_date).days)
        setattr(self, cache_key, stats)
        return stats

    def segment(self):
        """RFM 简化分层"""
        stats = self.growth_stats()
        joined_days = (now_cn() - self.joined_at).days if self.joined_at else 9999
        d = stats['days_since_last']

        if stats['orders'] == 0:
            key = 'new' if joined_days <= 30 else 'idle'
        elif stats['amount'] >= 200000 and stats['orders'] >= 3 and (d is None or d <= 180):
            key = 'high_value'
        elif d is None or d <= 30:
            key = 'active'
        elif d <= 90:
            key = 'sleeping'
        else:
            key = 'lost'

        seg = dict(get_member_segment(key))
        seg['joined_days'] = joined_days
        return seg

    @property
    def computed_level_key(self):
        """按近 12 个月采购额算出来的等级"""
        return get_member_level_by_amount(self.growth_stats()['amount'])['key']

    def get_level_progress(self):
        """距离下一等级的进度（按近 12 个月采购额）"""
        current = self.get_level_info()
        nxt = get_next_member_level(self.level)
        amount = (self.growth_stats() or {}).get('amount', 0)
        if not nxt:
            return {'next_level': None, 'percent': 100, 'need': 0, 'current_amount': amount}
        span = float(nxt['threshold']) - float(current['threshold'])
        done = amount - float(current['threshold'])
        percent = 0 if span <= 0 else max(0, min(100, round(done / span * 100)))
        need = max(0, round(float(nxt['threshold']) - amount, 2))
        return {'next_level': nxt, 'percent': percent, 'need': need, 'current_amount': amount}

    def recalculate_level(self, force=False):
        """按近 12 个月采购额重算等级（有升有降，锁定等级时不处理）"""
        if self.level_locked and not force:
            return {'changed': False, 'from': self.level, 'to': self.level, 'reason': 'locked'}
        amount = self.growth_stats()['amount']
        target = get_member_level_by_amount(amount)
        old = self.level
        self.level = target['key']
        return {
            'changed': old != self.level,
            'from': old,
            'to': self.level,
            'amount': amount,
        }

    def to_dict(self, include_customer=False, include_transactions=False, tx_limit=20):
        level = self.get_level_info()
        status = self.get_status_info()
        progress = self.get_level_progress()
        growth = self.growth_stats()
        segment = self.segment()
        benefits = self.benefits()
        computed_level = self.computed_level_key
        data = {
            'id': self.id,
            'member_no': self.member_no,
            'customer_id': self.customer_id,
            'level': self.level,
            'level_info': level,
            'level_locked': bool(self.level_locked),
            'computed_level': computed_level,
            'level_stale': (not self.level_locked) and computed_level != self.level,
            'status': self.status,
            'status_info': status,
            'balance': round(self.balance or 0, 2),
            'total_recharge': round(self.total_recharge or 0, 2),
            'total_bonus': round(self.total_bonus or 0, 2),
            'total_consumed': round(self.total_consumed or 0, 2),
            'points': self.points or 0,
            'points_value': self.points_value,
            'discount_rate': self.discount_rate,
            'growth': growth,
            'segment': segment,
            'benefits': benefits,
            'level_progress': {
                'next_level': progress['next_level'],
                'percent': progress['percent'],
                'need': progress['need'],
                'current_amount': progress['current_amount'],
            },
            'joined_at': self.joined_at.isoformat() if self.joined_at else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'remark': self.remark,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_customer and self.customer:
            data['customer'] = {
                'id': self.customer.id,
                'name': self.customer.name,
                'phone': self.customer.phone,
                'company': self.customer.company,
                'sales_stage': self.customer.sales_stage,
            }
        if include_transactions:
            data['transactions'] = [
                t.to_dict() for t in self.transactions.limit(tx_limit).all()
            ]
        return data


class MemberTransaction(db.Model):
    """会员资金流水：充值 / 消费 / 退款 / 人工调整"""
    __tablename__ = 'member_transaction'

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey('member.id'), nullable=False, index=True)

    type = db.Column(db.String(20), default='recharge', index=True)
    amount = db.Column(Money, default=0)           # 余额变动（已含符号，正加负减）
    bonus = db.Column(Money, default=0)            # 本次赠送金额（充值时）
    balance_after = db.Column(Money, default=0)    # 变动后余额
    points_delta = db.Column(db.Integer, default=0)
    points_after = db.Column(db.Integer, default=0)

    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=True, index=True)
    order_no = db.Column(db.String(50))            # 冗余单号，便于展示
    note = db.Column(db.String(500))
    operator = db.Column(db.String(100), default='系统')

    created_at = db.Column(db.DateTime, default=now_cn, index=True)

    order = db.relationship('Order', backref=db.backref('member_transactions', lazy='dynamic'))

    def get_type_info(self):
        return get_member_transaction_type(self.type)

    def to_dict(self):
        t = self.get_type_info()
        return {
            'id': self.id,
            'member_id': self.member_id,
            'type': self.type,
            'type_info': t,
            'amount': round(self.amount or 0, 2),
            'bonus': round(self.bonus or 0, 2),
            'balance_after': round(self.balance_after or 0, 2),
            'points_delta': self.points_delta or 0,
            'points_after': self.points_after or 0,
            'order_id': self.order_id,
            'order_no': self.order_no,
            'note': self.note,
            'operator': self.operator,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Payment(db.Model):
    """收款单：一笔订单可以分多次收款（预付 + 尾款）"""
    __tablename__ = 'payment'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=True, index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), nullable=True, index=True)

    amount = db.Column(Money, default=0)
    direction = db.Column(db.String(10), default='in')  # in=收款 out=退款
    method = db.Column(db.String(20), default='transfer')
    paid_at = db.Column(db.DateTime, default=now_cn, index=True)
    note = db.Column(db.String(500))
    operator = db.Column(db.String(100), default='财务')
    created_at = db.Column(db.DateTime, default=now_cn)

    customer = db.relationship('Customer', backref=db.backref('payments', lazy='dynamic'))
    order = db.relationship('Order', backref=db.backref('payments', lazy='dynamic'))

    def get_method_info(self):
        for m in PAYMENT_METHODS:
            if m['key'] == self.method:
                return m
        return PAYMENT_METHODS[0]

    def to_dict(self, include_order=False):
        data = {
            'id': self.id,
            'customer_id': self.customer_id,
            'order_id': self.order_id,
            'contract_id': self.contract_id,
            'order_no': self.order.order_no if self.order else None,
            'customer_name': self.customer.name if self.customer else None,
            'amount': round(self.amount or 0, 2),
            'direction': self.direction or 'in',
            'method': self.method,
            'method_info': self.get_method_info(),
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'note': self.note,
            'operator': self.operator,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
        return data


class FollowUp(db.Model):
    """跟进待办：下次什么时候联系谁"""
    __tablename__ = 'followup'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text)
    due_at = db.Column(db.DateTime, index=True)
    status = db.Column(db.String(20), default='pending', index=True)
    source = db.Column(db.String(20), default='manual')  # manual / interaction / contract / member
    done_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customer = db.relationship('Customer', backref=db.backref(
        'followups', lazy='dynamic', cascade='all, delete-orphan'))

    def get_status_info(self):
        for s in FOLLOWUP_STATUS:
            if s['key'] == self.status:
                return s
        return FOLLOWUP_STATUS[0]

    def to_dict(self):
        now = now_cn()
        days_left = None
        overdue = False
        if self.due_at and self.status == 'pending':
            delta = (self.due_at - now).total_seconds() / 86400
            days_left = int(delta)
            overdue = self.due_at < now
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else None,
            'customer_company': self.customer.company if self.customer else None,
            'title': self.title,
            'content': self.content,
            'due_at': self.due_at.isoformat() if self.due_at else None,
            'status': self.status,
            'status_info': self.get_status_info(),
            'source': self.source,
            'done_at': self.done_at.isoformat() if self.done_at else None,
            'days_left': days_left,
            'overdue': overdue,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ContractAttachment(db.Model):
    """合同附件（扫描件 / 补充协议）"""
    __tablename__ = 'contract_attachment'

    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), nullable=False, index=True)
    filename = db.Column(db.String(300))
    stored_name = db.Column(db.String(300))
    size = db.Column(db.Integer, default=0)
    content_type = db.Column(db.String(100))
    uploaded_at = db.Column(db.DateTime, default=now_cn)

    contract = db.relationship('Contract', backref=db.backref(
        'attachments', lazy='dynamic', cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id': self.id,
            'contract_id': self.contract_id,
            'filename': self.filename,
            'size': self.size,
            'size_text': f'{(self.size or 0) / 1024:.0f} KB' if (self.size or 0) < 1024 * 1024
                         else f'{(self.size or 0) / 1024 / 1024:.1f} MB',
            'content_type': self.content_type,
            'uploaded_at': self.uploaded_at.isoformat() if self.uploaded_at else None,
        }


# ============================================================
# 团队 / 员工
# ============================================================

EMPLOYEE_POSITIONS = [
    {'key': 'sales',    'label': '销售/客户经理', 'icon': '💼', 'color': '#0071A8', 'default_commission': 6},
    {'key': 'delivery', 'label': '交付/实施',     'icon': '🛠️', 'color': '#1B7F3B', 'default_commission': 0},
    {'key': 'tech',     'label': '技术/开发',     'icon': '💻', 'color': '#7B3FA0', 'default_commission': 0},
    {'key': 'admin',    'label': '内勤/运营',     'icon': '📋', 'color': '#8A6D00', 'default_commission': 0},
    {'key': 'boss',     'label': '老板/负责人',   'icon': '👑', 'color': '#C8102E', 'default_commission': 0},
]

EMPLOYEE_STATUS = [
    {'key': 'active',   'label': '在职', 'color': '#1B7F3B', 'icon': '✅'},
    {'key': 'inactive', 'label': '离职', 'color': '#5B6470', 'icon': '🚪'},
]

APPROVAL_STATUS = [
    {'key': 'pending',  'label': '待审批', 'color': '#B45309', 'icon': '⏳'},
    {'key': 'approved', 'label': '已通过', 'color': '#1B7F3B', 'icon': '✅'},
    {'key': 'rejected', 'label': '已驳回', 'color': '#D70015', 'icon': '❌'},
]


class Employee(db.Model):
    """员工：底薪 + 提成率，负责客户/订单/合同"""
    __tablename__ = 'employee'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    phone = db.Column(db.String(50))
    position = db.Column(db.String(20), default='sales', index=True)
    base_salary = db.Column(Money, default=0)          # 月薪
    commission_rate = db.Column(db.Float, default=0)   # 提成比例（%），按回款——比率，非金额，保持 Float
    bonus = db.Column(Money, default=0)                # 月度奖金/补贴（手工）
    hire_date = db.Column(db.Date)
    status = db.Column(db.String(20), default='active', index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customers = db.relationship('Customer', backref='owner', foreign_keys='Customer.owner_id')
    orders = db.relationship('Order', backref='owner', foreign_keys='Order.owner_id')
    contracts = db.relationship('Contract', backref='owner', foreign_keys='Contract.owner_id')

    def get_position_info(self):
        for p in EMPLOYEE_POSITIONS:
            if p['key'] == self.position:
                return p
        return EMPLOYEE_POSITIONS[0]

    def get_status_info(self):
        for s in EMPLOYEE_STATUS:
            if s['key'] == self.status:
                return s
        return EMPLOYEE_STATUS[0]

    def to_dict(self):
        pos = self.get_position_info()
        status = self.get_status_info()
        return {
            'id': self.id,
            'name': self.name,
            'phone': self.phone,
            'position': self.position,
            'position_info': pos,
            'base_salary': round(self.base_salary or 0, 2),
            'commission_rate': round(self.commission_rate or 0, 2),
            'bonus': round(self.bonus or 0, 2),
            'hire_date': self.hire_date.isoformat() if self.hire_date else None,
            'status': self.status,
            'status_info': status,
            'notes': self.notes,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Approval(db.Model):
    """审批留痕：目前用于超折扣订单"""
    __tablename__ = 'approval'

    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(20), default='discount', index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=True, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employee.id'), nullable=True, index=True)
    discount_amount = db.Column(Money, default=0)
    original_amount = db.Column(Money, default=0)
    final_amount = db.Column(Money, default=0)
    reason = db.Column(db.String(300))
    status = db.Column(db.String(20), default='pending', index=True)
    decided_by = db.Column(db.String(100))
    decided_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=now_cn)

    order = db.relationship('Order', backref=db.backref('approvals', lazy='dynamic'))
    employee = db.relationship('Employee', backref=db.backref('approvals', lazy='dynamic'))

    def get_status_info(self):
        for s in APPROVAL_STATUS:
            if s['key'] == self.status:
                return s
        return APPROVAL_STATUS[0]

    def to_dict(self):
        return {
            'id': self.id,
            'type': self.type,
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else None,
            'customer_name': (self.order.customer.name if self.order and self.order.customer else None),
            'employee_id': self.employee_id,
            'employee_name': self.employee.name if self.employee else None,
            'discount_amount': round(self.discount_amount or 0, 2),
            'original_amount': round(self.original_amount or 0, 2),
            'final_amount': round(self.final_amount or 0, 2),
            'discount_rate': round((self.discount_amount or 0) / self.original_amount * 100, 1) if self.original_amount else 0,
            'reason': self.reason,
            'status': self.status,
            'status_info': self.get_status_info(),
            'decided_by': self.decided_by,
            'decided_at': self.decided_at.isoformat() if self.decided_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# 运营成本 / 收支
# ============================================================

EXPENSE_CATEGORIES = [
    {'key': 'purchase',  'label': '进货采购', 'icon': '📦', 'color': '#0071A8'},
    {'key': 'purchase_refund', 'label': '进货退货', 'icon': '↩️', 'color': '#0071A8'},
    {'key': 'rent',      'label': '房租水电', 'icon': '🏠', 'color': '#8A6D00'},
    {'key': 'marketing', 'label': '推广获客', 'icon': '📣', 'color': '#C8102E'},
    {'key': 'travel',    'label': '差旅招待', 'icon': '🚗', 'color': '#7B3FA0'},
    {'key': 'office',    'label': '办公杂费', 'icon': '🖇️', 'color': '#5B6470'},
    {'key': 'tax',       'label': '税费',     'icon': '🧾', 'color': '#B25000'},
    {'key': 'other',     'label': '其他',     'icon': '❓', 'color': '#5B6470'},
]


class Expense(db.Model):
    """运营支出：进货、房租、推广等（工资由工资单自动汇总，不手工录）"""
    __tablename__ = 'expense'

    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(20), default='other', index=True)
    amount = db.Column(Money, default=0)
    expense_date = db.Column(db.DateTime, default=now_cn, index=True)
    note = db.Column(db.String(300))
    supplier = db.Column(db.String(100))

    # 进货可选关联产品（会自动入库）
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=True)
    quantity = db.Column(db.Integer, default=0)

    paid = db.Column(db.Boolean, default=True)   # 是否已付款（False = 应付账款）
    paid_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=now_cn)

    product = db.relationship('Product', backref=db.backref('expenses', lazy='dynamic'))

    def get_category_info(self):
        for c in EXPENSE_CATEGORIES:
            if c['key'] == self.category:
                return c
        return EXPENSE_CATEGORIES[-1]

    def to_dict(self):
        cat = self.get_category_info()
        return {
            'id': self.id,
            'category': self.category,
            'category_info': cat,
            'amount': round(self.amount or 0, 2),
            'expense_date': self.expense_date.isoformat() if self.expense_date else None,
            'note': self.note,
            'supplier': self.supplier,
            'product_id': self.product_id,
            'product_name': self.product.name if self.product else None,
            'quantity': self.quantity or 0,
            'paid': bool(self.paid),
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class MonthlyPlan(db.Model):
    """月度计划：预计下月进货 / 营收目标"""
    __tablename__ = 'monthly_plan'

    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(7), unique=True, nullable=False, index=True)  # YYYY-MM
    planned_purchase = db.Column(Money, default=0)
    planned_revenue = db.Column(Money, default=0)
    note = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    def to_dict(self):
        return {
            'month': self.month,
            'planned_purchase': round(self.planned_purchase or 0, 2),
            'planned_revenue': round(self.planned_revenue or 0, 2),
            'note': self.note,
        }


class Budget(db.Model):
    """预算：按支出类别设上限，支持 月 / 季 / 年"""
    __tablename__ = 'budget'
    __table_args__ = (db.UniqueConstraint('month', 'category', name='uq_budget_month_category'),)

    id = db.Column(db.Integer, primary_key=True)
    period_type = db.Column(db.String(10), default='month', index=True)  # month/quarter/year
    month = db.Column(db.String(7), nullable=False, index=True)          # 周期 key：2026-11 / 2026-Q4 / 2026
    category = db.Column(db.String(20), nullable=False)
    amount = db.Column(Money, default=0)
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    def to_dict(self):
        return {
            'period_type': self.period_type or 'month',
            'period_key': self.month,
            'category': self.category,
            'amount': round(self.amount or 0, 2),
        }


class ReturnItem(db.Model):
    """销售退货明细：客户退回来的货，库存加回"""
    __tablename__ = 'return_item'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    payment_id = db.Column(db.Integer, db.ForeignKey('payment.id'), nullable=True, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    product_name = db.Column(db.String(200))
    quantity = db.Column(db.Integer, default=0)
    unit_price = db.Column(Money, default=0)
    created_at = db.Column(db.DateTime, default=now_cn)

    order = db.relationship('Order', backref=db.backref('return_items', lazy='dynamic'))
    product = db.relationship('Product')

    def to_dict(self):
        return {
            'id': self.id,
            'order_id': self.order_id,
            'payment_id': self.payment_id,
            'product_id': self.product_id,
            'product_name': self.product_name,
            'quantity': self.quantity or 0,
            'unit_price': round(self.unit_price or 0, 2),
            'amount': round((self.quantity or 0) * (self.unit_price or 0), 2),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ==========================================================
# 资金账户与往来流水
# ==========================================================

CONTACT_ROLES = [
    {'key': 'business', 'label': '业务对接', 'icon': '🤝'},
    {'key': 'finance', 'label': '财务对接', 'icon': '💰'},
    {'key': 'boss', 'label': '负责人', 'icon': '👔'},
    {'key': 'tech', 'label': '技术对接', 'icon': '🔧'},
    {'key': 'other', 'label': '其他', 'icon': '👤'},
]

ACCOUNT_KINDS = [
    {'key': 'own', 'label': '本公司账户', 'icon': '🏦'},
    {'key': 'external', 'label': '外部公司账户', 'icon': '🏢'},
]

ACCOUNT_HOLDERS = [
    {'key': 'company', 'label': '对公账户'},
    {'key': 'personal', 'label': '私人账户'},
]

ACCOUNT_TYPES = [
    {'key': 'public', 'label': '对公账户'},
    {'key': 'private', 'label': '私人账户'},
]

PARTNER_ORG_TYPES = [
    {'key': 'customer', 'label': '客户'},
    {'key': 'supplier', 'label': '供应商'},
    {'key': 'both', 'label': '客户兼供应商'},
]

FUND_DIRECTIONS = [
    {'key': 'in', 'label': '收款', 'icon': '⬇️', 'hint': '外部公司 → 本公司'},
    {'key': 'out', 'label': '付款', 'icon': '⬆️', 'hint': '本公司 → 外部公司'},
    {'key': 'internal', 'label': '内部调拨', 'icon': '🔁', 'hint': '本公司账户之间'},
    {'key': 'external', 'label': '垫付/返还', 'icon': '🤝', 'hint': '个人垫付或返还，不经过公司账户'},
]

FUND_TYPES = [
    {'key': 'corporate_payment', 'label': '对公货款', 'hint': '必须关联业务结算单'},
    {'key': 'advance', 'label': '个人垫付', 'hint': '客户经理个人先行垫付'},
    {'key': 'advance_return', 'label': '垫付返还', 'hint': '合作公司将垫付款返还给客户经理'},
    {'key': 'refund', 'label': '退款', 'hint': '退货或差错退款'},
    {'key': 'other', 'label': '其他', 'hint': '不属于以上分类的资金'},
]

FUND_PARTY_TYPES = [
    {'key': 'company', 'label': '公司'},
    {'key': 'employee', 'label': '员工'},
    {'key': 'partner', 'label': '合作组织'},
]

RECONCILIATION_STATUS = [
    {'key': 'unmatched', 'label': '未勾对', 'color': '#B45309'},
    {'key': 'matched', 'label': '已勾对', 'color': '#1B7F3B'},
    {'key': 'diff', 'label': '有差异', 'color': '#D70015'},
]

FLOW_RECORD_STATUS = [
    {'key': 'draft', 'label': '草稿', 'color': '#5B6470'},
    {'key': 'confirmed', 'label': '已确认', 'color': '#0063CC'},
    {'key': 'reconciled', 'label': '已核销', 'color': '#1B7F3B'},
    {'key': 'void', 'label': '已红冲', 'color': '#D70015'},
]

FOUR_FLOW_ITEMS = [
    {'key': 'contract', 'label': '合同流', 'icon': '📄'},
    {'key': 'invoice', 'label': '发票流', 'icon': '🧾'},
    {'key': 'fund', 'label': '资金流', 'icon': '💰'},
    {'key': 'goods', 'label': '货物流', 'icon': '📦'},
]

BUSINESS_CASE_STATUS = [
    {'key': 'draft', 'label': '草稿', 'color': '#5B6470'},
    {'key': 'partial', 'label': '部分完成', 'color': '#B45309'},
    {'key': 'reconciling', 'label': '对账中', 'color': '#0063CC'},
    {'key': 'settled', 'label': '已结算', 'color': '#1B7F3B'},
    {'key': 'archived', 'label': '已归档', 'color': '#5B6470'},
    {'key': 'void', 'label': '已作废', 'color': '#D70015'},
]

ADVANCE_STATUS = [
    {'key': 'advanced', 'label': '已垫付', 'color': '#B45309'},
    {'key': 'verified', 'label': '已验收', 'color': '#0063CC'},
    {'key': 'settled', 'label': '已对公结算', 'color': '#6D28D9'},
    {'key': 'returning', 'label': '返还中', 'color': '#0063CC'},
    {'key': 'closed', 'label': '已关闭', 'color': '#1B7F3B'},
    {'key': 'void', 'label': '已作废', 'color': '#D70015'},
]

INVOICE_TYPES = [
    {'key': 'special', 'label': '增值税专用发票'},
    {'key': 'normal', 'label': '增值税普通发票'},
    {'key': 'electronic', 'label': '电子发票'},
    {'key': 'other', 'label': '其他'},
]

INVOICE_STATUS = [
    {'key': 'issued', 'label': '已开具', 'color': '#0063CC'},
    {'key': 'received', 'label': '已收票', 'color': '#6D28D9'},
    {'key': 'verified', 'label': '已认证', 'color': '#1B7F3B'},
    {'key': 'red', 'label': '已红冲', 'color': '#D70015'},
    {'key': 'void', 'label': '已作废', 'color': '#5B6470'},
]

GOODS_FLOW_TYPES = [
    {'key': 'outbound', 'label': '出库'},
    {'key': 'inbound', 'label': '入库'},
    {'key': 'logistics', 'label': '物流'},
    {'key': 'receipt', 'label': '签收'},
]

GOODS_FLOW_STATUS = [
    {'key': 'pending', 'label': '待处理', 'color': '#B45309'},
    {'key': 'shipped', 'label': '已发货', 'color': '#0063CC'},
    {'key': 'in_transit', 'label': '运输中', 'color': '#6D28D9'},
    {'key': 'received', 'label': '已签收', 'color': '#1B7F3B'},
    {'key': 'exception', 'label': '异常', 'color': '#D70015'},
]

FUND_CATEGORIES = [
    {'key': 'sale', 'label': '货款收入'},
    {'key': 'purchase', 'label': '采购付款'},
    {'key': 'refund', 'label': '退款'},
    {'key': 'loan', 'label': '借还款'},
    {'key': 'transfer', 'label': '账户调拨'},
    {'key': 'other', 'label': '其他'},
]

FUND_METHODS = [
    {'key': 'bank', 'label': '银行转账'},
    {'key': 'cash', 'label': '现金'},
    {'key': 'wechat', 'label': '微信'},
    {'key': 'alipay', 'label': '支付宝'},
    {'key': 'other', 'label': '其他'},
]


class Account(db.Model):
    """资金账户：本公司的银行/私户，以及外部合作组织的对公/私人账户。"""
    __tablename__ = 'account'
    __table_args__ = (
        db.UniqueConstraint('customer_id', 'bank_name', 'account_no',
                            name='uq_account_customer_bank_no'),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)              # 账户简称，如「平安银行 尾号5997」
    kind = db.Column(db.String(20), default='own', index=True)    # own / external
    holder = db.Column(db.String(20), default='company')          # company / personal
    company_name = db.Column(db.String(200), default='')          # 外部账户对应的公司名
    bank_name = db.Column(db.String(200), default='')             # 开户行
    bank_branch = db.Column(db.String(200), default='')           # 开户支行
    account_no = db.Column(db.String(80), default='')             # 卡号/账号
    contact = db.Column(db.String(100), default='')               # 联系人
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), index=True)
    account_type = db.Column(db.String(20), default='public')     # public 对公 / private 私人
    is_default = db.Column(db.Boolean, default=False)             # 该组织的默认收付款账户
    attachments = db.Column(db.Text, default='')                  # 开户资料/附件说明
    opening_balance = db.Column(Money, default=0)                 # 期初余额（仅本公司账户有意义）
    status = db.Column(db.String(20), default='active')           # active / archived
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customer = db.relationship('Customer', backref=db.backref('accounts', lazy='dynamic'))

    def to_dict(self, balance=None, in_total=None, out_total=None):
        kind_info = next((k for k in ACCOUNT_KINDS if k['key'] == self.kind), ACCOUNT_KINDS[0])
        holder_info = next((h for h in ACCOUNT_HOLDERS if h['key'] == self.holder), ACCOUNT_HOLDERS[0])
        return {
            'id': self.id,
            'name': self.name,
            'kind': self.kind,
            'kind_label': kind_info['label'],
            'kind_icon': kind_info['icon'],
            'holder': self.holder,
            'holder_label': holder_info['label'],
            'company_name': self.company_name or '',
            'bank_name': self.bank_name or '',
            'bank_branch': self.bank_branch or '',
            'account_no': self.account_no or '',
            'account_no_tail': (self.account_no or '')[-4:],
            'account_type': self.account_type or ('company' if self.holder == 'company' else 'private'),
            # partner_org_id 为旧字段别名，合并后统一指向 customer_id
            'partner_org_id': self.customer_id,
            'partner_org_name': self.customer.name if self.customer else '',
            'partner_org_credit_code': (self.customer.credit_code or self.customer.tax_no) if self.customer else '',
            'is_default': bool(self.is_default),
            'attachments': self.attachments or '',
            'contact': self.contact or '',
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else None,
            'opening_balance': round(float(self.opening_balance or 0), 2),
            'balance': round(float(balance), 2) if balance is not None else None,
            'in_total': round(float(in_total), 2) if in_total is not None else None,
            'out_total': round(float(out_total), 2) if out_total is not None else None,
            'status': self.status,
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class FundFlow(db.Model):
    """资金往来流水：一笔钱从哪个账户到哪个账户。

    四流合一后新增：
    - fund_type 区分 对公货款 / 个人垫付 / 垫付返还，三类资金严格隔离；
    - case_id 把资金挂到业务结算单，实现合同→发票→资金→货物互相追溯；
    - bank_serial_no 为银行流水号，全局唯一，便于对账与税务稽查；
    - status 控制账务状态：草稿可删，已确认只能红冲，已勾对才允许归档。
    """
    __tablename__ = 'fund_flow'

    id = db.Column(db.Integer, primary_key=True)
    flow_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    flow_date = db.Column(db.Date, index=True)
    direction = db.Column(db.String(20), default='in', index=True)   # in / out / internal / external
    amount = db.Column(Money, default=0)
    from_account_id = db.Column(db.Integer, db.ForeignKey('account.id'), index=True)
    to_account_id = db.Column(db.Integer, db.ForeignKey('account.id'), index=True)
    category = db.Column(db.String(30), default='other')
    method = db.Column(db.String(20), default='bank')
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), index=True)
    reference_no = db.Column(db.String(100), default='')   # 对方单号/流水号
    note = db.Column(db.Text)

    # ===== 四流合一扩展 =====
    bank_serial_no = db.Column(db.String(100), unique=True, index=True)  # 银行流水号（唯一）
    fund_type = db.Column(db.String(30), default='other', index=True)    # corporate_payment/advance/advance_return/refund/other
    case_id = db.Column(db.Integer, db.ForeignKey('business_case.id'), index=True)
    advance_id = db.Column(db.Integer, db.ForeignKey('advance.id'), index=True)
    payer_type = db.Column(db.String(20), default='')   # company / employee / partner
    payee_type = db.Column(db.String(20), default='')
    payer_name = db.Column(db.String(200), default='')
    payee_name = db.Column(db.String(200), default='')
    manager_id = db.Column(db.Integer, db.ForeignKey('employee.id'), index=True)  # 客户经理
    reconciliation_status = db.Column(db.String(20), default='unmatched', index=True)  # unmatched/matched/diff
    status = db.Column(db.String(20), default='confirmed', index=True)  # draft/confirmed/reconciled/void
    created_by = db.Column(db.String(100), default='')
    reviewed_by = db.Column(db.String(100), default='')
    attachment = db.Column(db.Text, default='')          # 凭证附件标记/说明

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    from_account = db.relationship('Account', foreign_keys=[from_account_id])
    to_account = db.relationship('Account', foreign_keys=[to_account_id])
    customer = db.relationship('Customer')
    business_case = db.relationship('BusinessCase', backref=db.backref('flows', lazy='dynamic'))
    advance = db.relationship('Advance', foreign_keys=[advance_id],
                              backref=db.backref('fund_flows', lazy='dynamic'))
    manager = db.relationship('Employee', foreign_keys=[manager_id])

    def to_dict(self):
        direction_info = next((d for d in FUND_DIRECTIONS if d['key'] == self.direction), FUND_DIRECTIONS[0])
        category_info = next((c for c in FUND_CATEGORIES if c['key'] == self.category), None)
        method_info = next((m for m in FUND_METHODS if m['key'] == self.method), None)
        fund_type_info = next((f for f in FUND_TYPES if f['key'] == self.fund_type), None)
        recon_info = next((r for r in RECONCILIATION_STATUS if r['key'] == self.reconciliation_status), None)
        status_info = next((s for s in FLOW_RECORD_STATUS if s['key'] == self.status), None)
        case = self.business_case
        return {
            'id': self.id,
            'flow_no': self.flow_no,
            'flow_date': self.flow_date.isoformat() if self.flow_date else None,
            'direction': self.direction,
            'direction_label': direction_info['label'],
            'direction_icon': direction_info['icon'],
            'amount': round(float(self.amount or 0), 2),
            'from_account_id': self.from_account_id,
            'to_account_id': self.to_account_id,
            'from_account_name': self.from_account.name if self.from_account else '',
            'to_account_name': self.to_account.name if self.to_account else '',
            'from_company': (self.from_account.company_name or self.from_account.name) if self.from_account else (self.payer_name or ''),
            'to_company': (self.to_account.company_name or self.to_account.name) if self.to_account else (self.payee_name or ''),
            'category': self.category,
            'category_label': category_info['label'] if category_info else '其他',
            'method': self.method,
            'method_label': method_info['label'] if method_info else '其他',
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else '',
            'reference_no': self.reference_no or '',
            'note': self.note or '',
            'bank_serial_no': self.bank_serial_no or '',
            'fund_type': self.fund_type or 'other',
            'fund_type_label': fund_type_info['label'] if fund_type_info else '其他',
            'case_id': self.case_id,
            'case_no': case.case_no if case else '',
            'advance_id': self.advance_id,
            'advance_no': self.advance.advance_no if self.advance else '',
            'payer_type': self.payer_type or '',
            'payee_type': self.payee_type or '',
            'payer_name': self.payer_name or '',
            'payee_name': self.payee_name or '',
            'manager_id': self.manager_id,
            'manager_name': self.manager.name if self.manager else '',
            'reconciliation_status': self.reconciliation_status or 'unmatched',
            'reconciliation_label': recon_info['label'] if recon_info else '未勾对',
            'status': self.status or 'confirmed',
            'status_label': status_info['label'] if status_info else '已确认',
            'created_by': self.created_by or '',
            'reviewed_by': self.reviewed_by or '',
            'attachment': self.attachment or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class CustomerPrice(db.Model):
    """客户专属价：同一产品对不同客户可以有不同的协议价。"""
    __tablename__ = 'customer_price'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), index=True)
    product_name = db.Column(db.String(200), nullable=False)
    spec = db.Column(db.String(200), default='')
    price = db.Column(Money, default=0)
    min_qty = db.Column(db.Integer, default=1)
    note = db.Column(db.String(300), default='')
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customer = db.relationship('Customer', backref=db.backref('prices', lazy='dynamic', cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else '',
            'product_id': self.product_id,
            'product_name': self.product_name,
            'spec': self.spec or '',
            'price': round(float(self.price or 0), 2),
            'min_qty': self.min_qty or 1,
            'note': self.note or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Contact(db.Model):
    """联系人：隶属于合作组织（Customer）的具体经办人。

    一个合作组织（公司）下可以有多个联系人；组织是签约/下单/结算的主体，
    联系人是日常对接的人。这样把原来混在一条客户记录里的「公司信息」和
    「某个人的信息」拆开，信息架构更清晰、也符合真实业务的一对多关系。
    """
    __tablename__ = 'contact'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'),
                            nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False, index=True)  # 联系人姓名
    title = db.Column(db.String(100), default='')      # 职位
    department = db.Column(db.String(100), default='')  # 部门
    phone = db.Column(db.String(50), default='')
    mobile = db.Column(db.String(50), default='')
    email = db.Column(db.String(200), default='')
    wechat = db.Column(db.String(100), default='')
    role = db.Column(db.String(50), default='business')  # business 业务 / finance 财务 / boss 负责人 / tech 技术
    is_primary = db.Column(db.Boolean, default=False)   # 首要联系人
    status = db.Column(db.String(20), default='active')  # active / inactive
    notes = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customer = db.relationship('Customer', backref=db.backref(
        'contacts', lazy='dynamic', cascade='all, delete-orphan',
        order_by='Contact.is_primary.desc(), Contact.id.asc()'))

    def to_dict(self):
        role_info = next((r for r in CONTACT_ROLES if r['key'] == self.role), CONTACT_ROLES[0])
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else '',
            'name': self.name or '',
            'title': self.title or '',
            'department': self.department or '',
            'phone': self.phone or '',
            'mobile': self.mobile or '',
            'email': self.email or '',
            'wechat': self.wechat or '',
            'role': self.role or 'business',
            'role_label': role_info['label'],
            'is_primary': bool(self.is_primary),
            'status': self.status or 'active',
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class OperationLog(db.Model):
    """操作记录：所有写操作（新增 / 修改 / 删除）统一留痕。

    由 app.py 的 after_request 钩子自动写入，业务代码无需逐处调用；
    记录操作人、模块、动作、请求路径、实体 ID、请求内容、IP 与结果状态。
    """
    __tablename__ = 'operation_log'

    id = db.Column(db.Integer, primary_key=True)
    operator = db.Column(db.String(100), default='系统', index=True)
    module = db.Column(db.String(50), default='', index=True)
    module_label = db.Column(db.String(50), default='')
    action = db.Column(db.String(30), default='', index=True)
    action_label = db.Column(db.String(30), default='')
    method = db.Column(db.String(10), default='')
    path = db.Column(db.String(300), default='')
    entity_id = db.Column(db.Integer)
    summary = db.Column(db.String(300), default='')
    detail = db.Column(db.Text, default='')
    ip = db.Column(db.String(60), default='')
    status_code = db.Column(db.Integer, default=200)
    created_at = db.Column(db.DateTime, default=now_cn, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'operator': self.operator or '系统',
            'module': self.module or '',
            'module_label': self.module_label or self.module or '',
            'action': self.action or '',
            'action_label': self.action_label or '',
            'method': self.method or '',
            'path': self.path or '',
            'entity_id': self.entity_id,
            'summary': self.summary or '',
            'detail': self.detail or '',
            'ip': self.ip or '',
            'status_code': self.status_code,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# 登录账号与权限
# ============================================================

USER_ROLES = [
    {'key': 'admin',   'label': '管理员', 'desc': '全部功能 + 用户管理'},
    {'key': 'manager', 'label': '经理',   'desc': '除团队/数据/用户管理外的全部业务'},
    {'key': 'staff',   'label': '员工',   'desc': '客户、订单、合同、收银等日常业务'},
    {'key': 'viewer',  'label': '只读',   'desc': '仅查看，不能新增/修改/删除'},
]

USER_STATUS = [
    {'key': 'active',   'label': '启用', 'color': '#1B7F3B'},
    {'key': 'disabled', 'label': '停用', 'color': '#5B6470'},
]


class User(db.Model):
    """登录账号：用户名 + 密码哈希 + 固定角色权限。"""
    __tablename__ = 'app_user'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    display_name = db.Column(db.String(100), default='')
    role = db.Column(db.String(20), default='staff', index=True)
    status = db.Column(db.String(20), default='active', index=True)
    last_login_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    def set_password(self, raw_password):
        # 指定 pbkdf2：部分 Python 构建未编译 hashlib.scrypt，用 scrypt 会直接报错
        self.password_hash = generate_password_hash(raw_password, method='pbkdf2:sha256')

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    def get_role_info(self):
        for r in USER_ROLES:
            if r['key'] == self.role:
                return r
        return USER_ROLES[-1]

    def get_status_info(self):
        for s in USER_STATUS:
            if s['key'] == self.status:
                return s
        return USER_STATUS[0]

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'display_name': self.display_name or self.username,
            'role': self.role,
            'role_info': self.get_role_info(),
            'status': self.status,
            'status_info': self.get_status_info(),
            'last_login_at': self.last_login_at.isoformat() if self.last_login_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ==========================================================
# 四流合一：合作组织 / 业务结算单 / 发票 / 垫付 / 货物流
# ==========================================================

def _safe_json(text, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _enum_info(items, key, fallback=None):
    for item in items:
        if item['key'] == key:
            return item
    return fallback or (items[0] if items else {})


class CustomerManager(db.Model):
    """客户（合作组织）与客户经理的绑定关系（保留历史，可追溯交接）。"""
    __tablename__ = 'customer_manager'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'),
                            nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employee.id'),
                            nullable=False, index=True)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    is_primary = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=now_cn)

    customer = db.relationship('Customer', backref=db.backref('manager_links', lazy='dynamic'))
    employee = db.relationship('Employee', backref=db.backref('customer_manager_links', lazy='dynamic'))

    # 旧字段别名：接口层仍可能按 partner_org_id 读取
    partner_org_id = db.synonym('customer_id')

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'partner_org_id': self.customer_id,
            'employee_id': self.employee_id,
            'employee_name': self.employee.name if self.employee else '',
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'is_primary': bool(self.is_primary),
            'active': not self.end_date,
        }



class BusinessCase(db.Model):
    """业务结算单：四流合一的聚合主档（合同/发票/资金/货物都挂到它上面）。"""
    __tablename__ = 'business_case'

    id = db.Column(db.Integer, primary_key=True)
    case_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    partner_org_id = db.Column(db.Integer, db.ForeignKey('customer.id'),
                               nullable=False, index=True)
    # 合并后的语义别名：partner_org_id 现在就是客户 ID
    customer_id = db.synonym('partner_org_id')
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    manager_id = db.Column(db.Integer, db.ForeignKey('employee.id'), index=True)
    our_entity_id = db.Column(db.Integer, db.ForeignKey('account.id'), index=True)  # 我方收付主体
    total_amount = db.Column(Money, default=0)      # 合同/订单应收应付总额
    invoice_amount = db.Column(Money, default=0)    # 已开票金额（红冲除外）
    fund_amount = db.Column(Money, default=0)       # 对公资金已结算金额
    goods_amount = db.Column(Money, default=0)      # 货物金额（按签收/入库折算）
    four_flow_status = db.Column(db.Text, default='{}')  # JSON：四流是否齐全
    status = db.Column(db.String(20), default='draft', index=True)  # draft/partial/reconciling/settled/archived/void
    closed_at = db.Column(db.DateTime)
    remark = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    customer = db.relationship('Customer', backref=db.backref('business_cases', lazy='dynamic'))
    contract = db.relationship('Contract')
    order = db.relationship('Order')
    manager = db.relationship('Employee', foreign_keys=[manager_id])
    our_entity = db.relationship('Account', foreign_keys=[our_entity_id])

    @property
    def four_flow(self):
        return _safe_json(self.four_flow_status, {})

    def to_dict(self, include_details=False):
        status_info = _enum_info(BUSINESS_CASE_STATUS, self.status)
        data = {
            'id': self.id,
            'case_no': self.case_no,
            'customer_id': self.customer_id,
            'customer_name': self.customer.name if self.customer else '',
            'customer_credit_code': (self.customer.credit_code or self.customer.tax_no) if self.customer else '',
            # 兼容字段：旧页面仍按 partner_org_* 读取
            'partner_org_id': self.customer_id,
            'partner_org_name': self.customer.name if self.customer else '',
            'partner_org_credit_code': (self.customer.credit_code or self.customer.tax_no) if self.customer else '',
            'contract_id': self.contract_id,
            'contract_no': self.contract.contract_no if self.contract else '',
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else '',
            'manager_id': self.manager_id,
            'manager_name': self.manager.name if self.manager else '',
            'our_entity_id': self.our_entity_id,
            'our_entity_name': self.our_entity.name if self.our_entity else '',
            'total_amount': round(float(self.total_amount or 0), 2),
            'invoice_amount': round(float(self.invoice_amount or 0), 2),
            'fund_amount': round(float(self.fund_amount or 0), 2),
            'goods_amount': round(float(self.goods_amount or 0), 2),
            'four_flow': self.four_flow,
            'four_flow_items': [
                dict(item, done=bool(self.four_flow.get(item['key'])))
                for item in FOUR_FLOW_ITEMS
            ],
            'status': self.status,
            'status_label': status_info.get('label', self.status),
            'status_color': status_info.get('color', '#5B6470'),
            'closed_at': self.closed_at.isoformat() if self.closed_at else None,
            'remark': self.remark or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
        if include_details:
            data['flows'] = [f.to_dict() for f in
                             self.flows.order_by(FundFlow.flow_date.desc(), FundFlow.id.desc()).all()]
            data['invoices'] = [i.to_dict() for i in
                                Invoice.query.filter_by(case_id=self.id).order_by(Invoice.id.desc()).all()]
            data['goods_flows'] = [g.to_dict() for g in
                                   GoodsFlow.query.filter_by(case_id=self.id).order_by(GoodsFlow.id.desc()).all()]
            data['advances'] = [a.to_dict() for a in
                                Advance.query.filter_by(case_id=self.id).order_by(Advance.id.desc()).all()]
            data['shipments'] = [s.to_dict(include_events=False) for s in
                                 self.shipments.order_by(Shipment.id.desc()).all()]
        return data


class Advance(db.Model):
    """个人垫付单：客户经理垫付 → 到货验收 → 合作公司对公结算 → 返还垫付款。"""
    __tablename__ = 'advance'

    id = db.Column(db.Integer, primary_key=True)
    advance_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    partner_org_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False, index=True)
    customer_id = db.synonym('partner_org_id')
    manager_id = db.Column(db.Integer, db.ForeignKey('employee.id'), nullable=False, index=True)
    case_id = db.Column(db.Integer, db.ForeignKey('business_case.id'), index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    advance_date = db.Column(db.Date, index=True)
    amount = db.Column(Money, default=0)
    payee_name = db.Column(db.String(200), default='')   # 垫付收款方
    pay_method = db.Column(db.String(20), default='bank')
    status = db.Column(db.String(20), default='advanced', index=True)  # advanced/verified/settled/returning/closed/void
    # 对公结算流水 ID：不建数据库外键，避免 advance ↔ fund_flow 形成循环依赖
    settlement_flow_id = db.Column(db.Integer, index=True)
    returned_amount = db.Column(Money, default=0)
    return_flow_ids = db.Column(db.Text, default='[]')   # JSON 数组，返还流水 ID
    expected_return_date = db.Column(db.Date)
    proof = db.Column(db.Text, default='')               # 垫付/验收/结算/返还凭证说明
    remark = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    partner_org = db.relationship('Customer', backref=db.backref('advances', lazy='dynamic'))
    manager = db.relationship('Employee', foreign_keys=[manager_id])
    case = db.relationship('BusinessCase', backref=db.backref('advances', lazy='dynamic'))
    contract = db.relationship('Contract')
    order = db.relationship('Order')
    settlement_flow = db.relationship(
        'FundFlow',
        primaryjoin='Advance.settlement_flow_id == FundFlow.id',
        foreign_keys='Advance.settlement_flow_id',
        post_update=True,
    )

    @property
    def remaining_amount(self):
        return round(float(self.amount or 0) - float(self.returned_amount or 0), 2)

    def to_dict(self):
        status_info = _enum_info(ADVANCE_STATUS, self.status)
        return {
            'id': self.id,
            'advance_no': self.advance_no,
            'partner_org_id': self.partner_org_id,
            'partner_org_name': self.partner_org.name if self.partner_org else '',
            'manager_id': self.manager_id,
            'manager_name': self.manager.name if self.manager else '',
            'case_id': self.case_id,
            'case_no': self.case.case_no if self.case else '',
            'contract_id': self.contract_id,
            'contract_no': self.contract.contract_no if self.contract else '',
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else '',
            'advance_date': self.advance_date.isoformat() if self.advance_date else None,
            'amount': round(float(self.amount or 0), 2),
            'payee_name': self.payee_name or '',
            'pay_method': self.pay_method or 'bank',
            'status': self.status,
            'status_label': status_info.get('label', self.status),
            'status_color': status_info.get('color', '#B45309'),
            'settlement_flow_id': self.settlement_flow_id,
            'settlement_flow_no': self.settlement_flow.flow_no if self.settlement_flow else '',
            'returned_amount': round(float(self.returned_amount or 0), 2),
            'remaining_amount': self.remaining_amount,
            'return_flow_ids': _safe_json(self.return_flow_ids, []),
            'expected_return_date': self.expected_return_date.isoformat() if self.expected_return_date else None,
            'proof': self.proof or '',
            'remark': self.remark or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Invoice(db.Model):
    """发票：与业务结算单/合同/订单绑定，支持红冲。"""
    __tablename__ = 'invoice'

    id = db.Column(db.Integer, primary_key=True)
    invoice_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    invoice_code = db.Column(db.String(50), default='')
    invoice_type = db.Column(db.String(20), default='special')
    invoice_date = db.Column(db.Date, index=True)
    seller_name = db.Column(db.String(200), default='')
    seller_credit_code = db.Column(db.String(18), default='')
    buyer_name = db.Column(db.String(200), default='')
    buyer_credit_code = db.Column(db.String(18), default='')
    amount_excl_tax = db.Column(Money, default=0)
    tax_rate = db.Column(db.Float, default=0)        # 税率（%），比率非金额
    tax_amount = db.Column(Money, default=0)
    total_amount = db.Column(Money, default=0)       # 价税合计
    case_id = db.Column(db.Integer, db.ForeignKey('business_case.id'), index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    status = db.Column(db.String(20), default='issued', index=True)  # issued/received/verified/red/void
    red_offset_no = db.Column(db.String(50), default='')  # 红冲对应的原发票号
    attachment = db.Column(db.Text, default='')
    verified_at = db.Column(db.DateTime)
    remark = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    case = db.relationship('BusinessCase', backref=db.backref('invoices', lazy='dynamic'))
    contract = db.relationship('Contract')
    order = db.relationship('Order')

    def to_dict(self):
        type_info = _enum_info(INVOICE_TYPES, self.invoice_type)
        status_info = _enum_info(INVOICE_STATUS, self.status)
        return {
            'id': self.id,
            'invoice_no': self.invoice_no,
            'invoice_code': self.invoice_code or '',
            'invoice_type': self.invoice_type,
            'invoice_type_label': type_info['label'],
            'invoice_date': self.invoice_date.isoformat() if self.invoice_date else None,
            'seller_name': self.seller_name or '',
            'seller_credit_code': self.seller_credit_code or '',
            'buyer_name': self.buyer_name or '',
            'buyer_credit_code': self.buyer_credit_code or '',
            'amount_excl_tax': round(float(self.amount_excl_tax or 0), 2),
            'tax_rate': round(float(self.tax_rate or 0), 2),
            'tax_amount': round(float(self.tax_amount or 0), 2),
            'total_amount': round(float(self.total_amount or 0), 2),
            'case_id': self.case_id,
            'case_no': self.case.case_no if self.case else '',
            'contract_id': self.contract_id,
            'contract_no': self.contract.contract_no if self.contract else '',
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else '',
            'status': self.status,
            'status_label': status_info.get('label', self.status),
            'status_color': status_info.get('color', '#0063CC'),
            'red_offset_no': self.red_offset_no or '',
            'attachment': self.attachment or '',
            'verified_at': self.verified_at.isoformat() if self.verified_at else None,
            'remark': self.remark or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class GoodsFlow(db.Model):
    """货物流：出库 / 入库 / 物流 / 签收，签收数量不得超过出库数量。"""
    __tablename__ = 'goods_flow'

    id = db.Column(db.Integer, primary_key=True)
    goods_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    case_id = db.Column(db.Integer, db.ForeignKey('business_case.id'), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), index=True)
    flow_type = db.Column(db.String(20), default='outbound', index=True)  # outbound/inbound/logistics/receipt
    doc_no = db.Column(db.String(100), default='')        # 出库单/入库单/物流单/签收单号
    logistics_company = db.Column(db.String(100), default='')
    tracking_no = db.Column(db.String(100), default='')
    goods_detail = db.Column(db.Text, default='[]')       # JSON：[{name,spec,quantity,unit}]
    quantity = db.Column(db.Integer, default=0)
    shipped_at = db.Column(db.DateTime)
    received_at = db.Column(db.DateTime)
    signed_by = db.Column(db.String(100), default='')
    status = db.Column(db.String(20), default='pending', index=True)  # pending/shipped/in_transit/received/exception
    proof = db.Column(db.Text, default='')
    remark = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=now_cn)
    updated_at = db.Column(db.DateTime, default=now_cn, onupdate=now_cn)

    case = db.relationship('BusinessCase', backref=db.backref('goods_flows', lazy='dynamic'))
    contract = db.relationship('Contract')
    order = db.relationship('Order')

    def to_dict(self):
        type_info = _enum_info(GOODS_FLOW_TYPES, self.flow_type)
        status_info = _enum_info(GOODS_FLOW_STATUS, self.status)
        return {
            'id': self.id,
            'goods_no': self.goods_no,
            'case_id': self.case_id,
            'case_no': self.case.case_no if self.case else '',
            'order_id': self.order_id,
            'order_no': self.order.order_no if self.order else '',
            'contract_id': self.contract_id,
            'contract_no': self.contract.contract_no if self.contract else '',
            'flow_type': self.flow_type,
            'flow_type_label': type_info['label'],
            'doc_no': self.doc_no or '',
            'logistics_company': self.logistics_company or '',
            'tracking_no': self.tracking_no or '',
            'goods_detail': _safe_json(self.goods_detail, []),
            'quantity': int(self.quantity or 0),
            'shipped_at': self.shipped_at.isoformat() if self.shipped_at else None,
            'received_at': self.received_at.isoformat() if self.received_at else None,
            'signed_by': self.signed_by or '',
            'status': self.status,
            'status_label': status_info.get('label', self.status),
            'status_color': status_info.get('color', '#B45309'),
            'proof': self.proof or '',
            'remark': self.remark or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }

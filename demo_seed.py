"""系统重置（/api/system/reset）后使用的演示数据。

原先这段约 860 行的数据是内联在 app.py 的 system_reset() 里的，抽出来便于维护：
- seed_data.py 负责首次建库的种子数据；
- demo_seed.py 负责「重置所有数据」后重新生成同一口径的演示数据。

依赖（时间函数、会员辅助函数）由调用方以参数传入，避免与 app.py 循环导入。
"""

from datetime import datetime, timedelta

from models import (
    db, Tag, Customer, CustomerProfile, Career, Interaction, Relationship,
    Product, Order, OrderItem, Payment, Shipment, TrackingEvent, StockMovement,
    Member,
)


def seed_demo_data(now_cn, gen_member_no, member_add_transaction, calc_recharge_bonus):
    """生成演示数据（调用方需先清空所有表；本函数内部只 commit 一次）。

    返回各类数据的条数，供 reset 接口直接回显。
    """
    # ========== 1. 创建标签 ==========
    tags_data = [
        ('重要客户', '#05ffa1'),
        ('潜在客户', '#00f0ff'),
        ('高价值', '#ff2a6d'),
        ('需要跟进', '#fff200'),
        ('技术决策', '#b967ff'),
        ('长期合作', '#ff6b00'),
        ('新客户', '#ff9ff3'),
    ]
    tag_map = {}
    for name, color in tags_data:
        tag = Tag(name=name, color=color)
        db.session.add(tag)
        tag_map[name] = tag

    # ========== 2. 创建客户 ==========
    customers_data = [
        {
            'name': '张伟', 'company': '未来科技有限公司', 'title': 'CEO',
            'phone': '13800001001', 'email': 'zhangwei@futuretech.com',
            'address': '北京市朝阳区建国路88号', 'priority': 'high', 'status': 'active',
            'sales_stage': 'proposal',
            'estimated_value': 298000,
            'department': '总裁办', 'notes': '公司创始人，决策人，关系很好',
            'tags': ['重要客户', '高价值', '长期合作'],
            'profile': {
                'decision_power': 9, 'influence': 9, 'professionalism': 7,
                'tech_awareness': 6, 'urgency': 5, 'budget': 9,
                'willingness': 8, 'relationship_closeness': 8,
                'strengths': '决策力强，影响力大，预算充足',
                'weaknesses': '时间紧张，需要高效沟通',
                'strategy': '直接对接高层，提供战略层面的价值',
            },
            'careers': [
                ('未来科技有限公司', 'CEO', '2018-01-01', None, '创立公司，带领团队完成A轮融资'),
                ('创新集团', '技术总监', '2014-03-01', '2017-12-31', '负责技术团队管理'),
            ]
        },
        {
            'name': '李娜', 'company': '星辰数据科技', 'title': '采购总监',
            'phone': '13800001002', 'email': 'lina@stardata.com',
            'address': '上海市浦东新区张江高科技园区', 'priority': 'high', 'status': 'active',
            'sales_stage': 'quotation',
            'estimated_value': 128000,
            'department': '采购部', 'notes': '负责公司所有采购决策，价格敏感',
            'tags': ['重要客户', '需要跟进'],
            'profile': {
                'decision_power': 8, 'influence': 7, 'professionalism': 8,
                'tech_awareness': 5, 'urgency': 7, 'budget': 7,
                'willingness': 6, 'relationship_closeness': 6,
                'strengths': '专业度高，决策力强',
                'weaknesses': '价格敏感，喜欢比价',
                'strategy': '突出性价比，提供竞品对比分析',
            },
            'careers': [
                ('星辰数据科技', '采购总监', '2020-06-01', None, '管理5人采购团队'),
                ('云端科技', '采购经理', '2016-02-01', '2020-05-31', ''),
            ]
        },
        {
            'name': '王磊', 'company': '智联网络科技', 'title': '技术总监',
            'phone': '13800001003', 'email': 'wanglei@zhilian.com',
            'address': '深圳市南山区科技园', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'interest',
            'estimated_value': 88000,
            'department': '技术部', 'notes': '技术背景深厚，关注产品技术细节',
            'tags': ['技术决策', '潜在客户'],
            'profile': {
                'decision_power': 6, 'influence': 7, 'professionalism': 9,
                'tech_awareness': 9, 'urgency': 4, 'budget': 6,
                'willingness': 5, 'relationship_closeness': 4,
                'strengths': '技术能力强，专业度极高',
                'weaknesses': '决策偏保守，需要充分技术验证',
                'strategy': '提供详细技术方案，安排技术交流和POC测试',
            },
            'careers': [
                ('智联网络科技', '技术总监', '2019-09-01', None, '负责整体技术架构'),
                ('腾讯', '高级工程师', '2013-07-01', '2019-08-31', '微信团队核心开发'),
            ]
        },
        {
            'name': '陈静', 'company': '华美贸易集团', 'title': '副总经理',
            'phone': '13800001004', 'email': 'chenjing@huamei.com',
            'address': '广州市天河区珠江新城', 'priority': 'high', 'status': 'active',
            'sales_stage': 'proposal',
            'estimated_value': 156000,
            'department': '总经办', 'notes': '二把手，主抓运营，有采购建议权',
            'tags': ['重要客户', '高价值'],
            'profile': {
                'decision_power': 7, 'influence': 8, 'professionalism': 6,
                'tech_awareness': 4, 'urgency': 6, 'budget': 8,
                'willingness': 7, 'relationship_closeness': 7,
                'strengths': '影响力大，合作意愿高',
                'weaknesses': '技术认知一般，看重人际关系',
                'strategy': '建立良好私交，强调业务价值而非技术细节',
            },
            'careers': [
                ('华美贸易集团', '副总经理', '2017-03-01', None, '分管运营和采购'),
                ('盛世物流', '运营经理', '2012-01-01', '2017-02-28', ''),
            ]
        },
        {
            'name': '刘洋', 'company': '新锐传媒', 'title': '市场经理',
            'phone': '13800001005', 'email': 'liuyang@xinrui.com',
            'address': '杭州市西湖区文三路', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'lead',
            'estimated_value': 35000,
            'department': '市场部', 'notes': '对接人，负责收集需求和内部汇报',
            'tags': ['潜在客户', '新客户'],
            'profile': {
                'decision_power': 3, 'influence': 5, 'professionalism': 5,
                'tech_awareness': 5, 'urgency': 5, 'budget': 4,
                'willingness': 6, 'relationship_closeness': 5,
                'strengths': '愿意合作，沟通顺畅',
                'weaknesses': '决策权有限，需要向上汇报',
                'strategy': '提供好内部汇报材料，帮助其推动项目',
            },
            'careers': [
                ('新锐传媒', '市场经理', '2021-01-01', None, ''),
            ]
        },
        {
            'name': '赵明', 'company': '鼎盛实业', 'title': '董事长',
            'phone': '13800001006', 'email': 'zhaoming@dingsheng.com',
            'address': '成都市高新区天府大道', 'priority': 'high', 'status': 'active',
            'sales_stage': 'won',
            'estimated_value': 480000,
            'department': '董事长办公室', 'notes': '大老板，亲自拍板，喜欢爽快人',
            'tags': ['重要客户', '高价值', '长期合作'],
            'profile': {
                'decision_power': 10, 'influence': 10, 'professionalism': 5,
                'tech_awareness': 3, 'urgency': 6, 'budget': 10,
                'willingness': 8, 'relationship_closeness': 7,
                'strengths': '完全决策权，预算充足，做事爽快',
                'weaknesses': '技术不懂，只看结果和投入产出',
                'strategy': '直接讲结果、讲收益，少讲技术细节，建立信任',
            },
            'careers': [
                ('鼎盛实业', '董事长', '2010-01-01', None, '白手起家，企业规模500+人'),
            ]
        },
        {
            'name': '孙芳', 'company': '启航教育科技', 'title': '产品总监',
            'phone': '13800001007', 'email': 'sunfang@qihang.com',
            'address': '南京市鼓楼区中山路', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'interest',
            'estimated_value': 68000,
            'department': '产品部', 'notes': '产品负责人，需求把关人',
            'tags': ['技术决策', '潜在客户'],
            'profile': {
                'decision_power': 5, 'influence': 6, 'professionalism': 7,
                'tech_awareness': 6, 'urgency': 5, 'budget': 5,
                'willingness': 6, 'relationship_closeness': 4,
                'strengths': '产品思维好，需求把控能力强',
                'weaknesses': '流程长，需要多方评估',
                'strategy': '提供完善的产品方案和案例，配合其内部流程',
            },
            'careers': [
                ('启航教育科技', '产品总监', '2020-08-01', None, ''),
                ('学而思', '产品经理', '2016-05-01', '2020-07-31', ''),
            ]
        },
        {
            'name': '周杰', 'company': '恒信金融', 'title': '信息部主管',
            'phone': '13800001008', 'email': 'zhoujie@hengxin.com',
            'address': '上海市浦东新区陆家嘴', 'priority': 'medium', 'status': 'inactive',
            'sales_stage': 'lost',
            'estimated_value': 95000,
            'department': '信息技术部', 'notes': '金融行业，安全要求高，暂时无预算',
            'tags': ['潜在客户'],
            'profile': {
                'decision_power': 4, 'influence': 4, 'professionalism': 8,
                'tech_awareness': 8, 'urgency': 3, 'budget': 4,
                'willingness': 4, 'relationship_closeness': 3,
                'strengths': '技术专业，行业经验丰富',
                'weaknesses': '预算有限，决策流程长',
                'strategy': '保持联系，等待预算窗口期',
            },
            'careers': [
                ('恒信金融', '信息部主管', '2019-04-01', None, ''),
            ]
        },
        {
            'name': '吴涛', 'company': '蓝海电商', 'title': '运营总监',
            'phone': '13800001009', 'email': 'wutao@blueocean.com',
            'address': '杭州市余杭区未来科技城', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'lead',
            'estimated_value': 52000,
            'department': '运营部', 'notes': '刚接触，有CRM采购意向',
            'tags': ['新客户', '潜在客户'],
            'profile': {
                'decision_power': 5, 'influence': 6, 'professionalism': 6,
                'tech_awareness': 5, 'urgency': 4, 'budget': 5,
                'willingness': 5, 'relationship_closeness': 2,
                'strengths': '有明确需求，正在寻找供应商',
                'weaknesses': '接触时间短，信任度低',
                'strategy': '快速建立信任，提供行业案例参考',
            },
            'careers': [
                ('蓝海电商', '运营总监', '2022-03-01', None, ''),
            ]
        },
        {
            'name': '郑雪', 'company': '瑞华医疗', 'title': '信息科主任',
            'phone': '13800001010', 'email': 'zhengxue@ruihua.com',
            'address': '武汉市洪山区光谷大道', 'priority': 'high', 'status': 'active',
            'sales_stage': 'lead',
            'estimated_value': 180000,
            'department': '信息科', 'notes': '医疗行业，有信息化预算',
            'tags': ['潜在客户', '高价值'],
            'profile': {
                'decision_power': 7, 'influence': 6, 'professionalism': 7,
                'tech_awareness': 7, 'urgency': 3, 'budget': 8,
                'willingness': 4, 'relationship_closeness': 2,
                'strengths': '预算充足，决策权大',
                'weaknesses': '医疗行业流程长，审批慢',
                'strategy': '提前布局，配合院方采购流程',
            },
            'careers': [
                ('瑞华医疗', '信息科主任', '2021-06-01', None, ''),
            ]
        },
        {
            'name': '钱勇', 'company': '腾飞制造', 'title': '生产副总',
            'phone': '13800001011', 'email': 'qianyong@tengfei.com',
            'address': '苏州市工业园区', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'interest',
            'estimated_value': 98000,
            'department': '生产部', 'notes': '方案评估阶段，对比中',
            'tags': ['技术决策', '需要跟进'],
            'profile': {
                'decision_power': 6, 'influence': 7, 'professionalism': 6,
                'tech_awareness': 5, 'urgency': 6, 'budget': 6,
                'willingness': 6, 'relationship_closeness': 4,
                'strengths': '有实际需求，推进意愿强',
                'weaknesses': '多方比价，竞争激烈',
                'strategy': '突出差异化优势，提供POC测试',
            },
            'careers': [
                ('腾飞制造', '生产副总', '2020-01-01', None, ''),
            ]
        },
        {
            'name': '马丽', 'company': '锦绣文旅', 'title': '市场总监',
            'phone': '13800001012', 'email': 'mali@jinxiu.com',
            'address': '西安市曲江新区', 'priority': 'medium', 'status': 'active',
            'sales_stage': 'lead',
            'estimated_value': 42000,
            'department': '市场部', 'notes': '初步接触，了解产品中',
            'tags': ['新客户'],
            'profile': {
                'decision_power': 4, 'influence': 5, 'professionalism': 5,
                'tech_awareness': 4, 'urgency': 3, 'budget': 4,
                'willingness': 5, 'relationship_closeness': 2,
                'strengths': '态度积极，愿意了解',
                'weaknesses': '预算有限，决策权小',
                'strategy': '培养需求，从小项目切入',
            },
            'careers': [
                ('锦绣文旅', '市场总监', '2023-01-01', None, ''),
            ]
        },
    ]

    customer_map = {}
    for c_data in customers_data:
        customer = Customer(
            name=c_data['name'],
            company=c_data['company'],
            title=c_data['title'],
            phone=c_data['phone'],
            email=c_data['email'],
            address=c_data['address'],
            priority=c_data['priority'],
            status=c_data['status'],
            sales_stage=c_data.get('sales_stage', 'lead'),
            estimated_value=c_data.get('estimated_value', 0),
            department=c_data['department'],
            notes=c_data['notes'],
        )
        db.session.add(customer)
        customer_map[c_data['name']] = customer

    db.session.flush()  # 获取所有客户ID

    # ========== 3. 给客户打标签 + 创建画像 + 职业履历 ==========
    for c_data in customers_data:
        customer = customer_map[c_data['name']]

        # 标签
        for tag_name in c_data.get('tags', []):
            if tag_name in tag_map:
                customer.tags.append(tag_map[tag_name])

        # 画像
        p = c_data.get('profile', {})
        if p:
            profile = CustomerProfile(
                customer_id=customer.id,
                decision_power=p.get('decision_power', 5),
                influence=p.get('influence', 5),
                professionalism=p.get('professionalism', 5),
                tech_awareness=p.get('tech_awareness', 5),
                urgency=p.get('urgency', 5),
                budget=p.get('budget', 5),
                willingness=p.get('willingness', 5),
                relationship_closeness=p.get('relationship_closeness', 5),
                strengths=p.get('strengths', ''),
                weaknesses=p.get('weaknesses', ''),
                strategy=p.get('strategy', ''),
            )
            db.session.add(profile)

        # 职业履历
        for career_data in c_data.get('careers', []):
            from datetime import datetime as dt
            company, title, start, end, notes = career_data
            career = Career(
                customer_id=customer.id,
                company=company,
                title=title,
                start_date=dt.strptime(start, '%Y-%m-%d').date(),
                end_date=dt.strptime(end, '%Y-%m-%d').date() if end else None,
                description=notes,
            )
            db.session.add(career)

    # ========== 4. 创建客户关系网络 ==========
    relationships_data = [
        ('张伟', '李娜', 'partner', 'undirected', 4, '长期合作伙伴'),
        ('张伟', '王磊', 'referrer', 'from', 3, '王磊是张伟引荐的'),
        ('李娜', '陈静', 'colleague', 'undirected', 4, '私交很好'),
        ('陈静', '赵明', 'friend', 'undirected', 5, '大学同学，关系密切'),
        ('赵明', '张伟', 'business_partner', 'undirected', 4, '商业伙伴'),
        ('刘洋', '王磊', 'classmate', 'undirected', 3, '研究生同学'),
        ('孙芳', '李娜', 'friend', 'undirected', 3, '闺蜜'),
        ('周杰', '王磊', 'colleague', 'undirected', 2, '前同事'),
    ]

    for from_name, to_name, rel_type, direction, strength, notes in relationships_data:
        from_cust = customer_map.get(from_name)
        to_cust = customer_map.get(to_name)
        if from_cust and to_cust:
            rel = Relationship(
                from_customer_id=from_cust.id,
                to_customer_id=to_cust.id,
                rel_type=rel_type,
                direction=direction,
                strength=strength,
                notes=notes,
            )
            db.session.add(rel)

    # ========== 5. 创建产品数据 ==========
    from datetime import timedelta
    base_time = now_cn()

    products_data = [
        {'name': '智能CRM系统', 'sku': 'PROD-CRM-001', 'category': '软件',
         'selling_price': 29800.00, 'cost_price': 8000.00, 'stock': 150, 'unit': '套',
         'status': 'active', 'description': '企业级客户关系管理系统，支持私有化部署'},
        {'name': '数据分析平台', 'sku': 'PROD-DATA-002', 'category': '软件',
         'selling_price': 58000.00, 'cost_price': 15000.00, 'stock': 80, 'unit': '套',
         'status': 'active', 'description': '大数据分析和可视化平台'},
        {'name': 'AI客服机器人', 'sku': 'PROD-AI-003', 'category': '软件',
         'selling_price': 19800.00, 'cost_price': 6000.00, 'stock': 200, 'unit': '套',
         'status': 'active', 'description': '智能对话客服系统，7x24小时自动应答'},
        {'name': '企业微信SCRM', 'sku': 'PROD-WX-004', 'category': '软件',
         'selling_price': 12800.00, 'cost_price': 4000.00, 'stock': 300, 'unit': '套',
         'status': 'active', 'description': '基于企业微信的私域运营管理系统'},
        {'name': '项目管理系统', 'sku': 'PROD-PM-005', 'category': '软件',
         'selling_price': 25800.00, 'cost_price': 7000.00, 'stock': 120, 'unit': '套',
         'status': 'active', 'description': '敏捷项目管理和协作平台'},
        {'name': '人力资源系统', 'sku': 'PROD-HR-006', 'category': '软件',
         'selling_price': 35800.00, 'cost_price': 10000.00, 'stock': 60, 'unit': '套',
         'status': 'active', 'description': '一体化HR SaaS管理平台'},
        {'name': '实施服务包', 'sku': 'SVC-IMP-007', 'category': '服务',
         'selling_price': 15000.00, 'cost_price': 8000.00, 'stock': 999, 'unit': '次',
         'status': 'active', 'description': '专业团队上门实施部署服务'},
        {'name': '年度维护服务', 'sku': 'SVC-MNT-008', 'category': '服务',
         'selling_price': 8000.00, 'cost_price': 3000.00, 'stock': 999, 'unit': '年',
         'status': 'active', 'description': '7x12小时技术支持和版本升级服务'},
    ]

    product_map = {}
    for p_data in products_data:
        product = Product(
            name=p_data['name'],
            sku=p_data['sku'],
            category=p_data['category'],
            selling_price=p_data['selling_price'],
            cost_price=p_data['cost_price'],
            stock=p_data['stock'],
            unit=p_data['unit'],
            status=p_data['status'],
            description=p_data['description'],
        )
        db.session.add(product)
        product_map[p_data['name']] = product

    db.session.flush()

    # 为每个产品添加一条入库记录
    for p_data in products_data:
        product = product_map[p_data['name']]
        movement = StockMovement(
            product_id=product.id,
            movement_type='in',
            quantity=p_data['stock'],
            reason='初始库存',
            created_at=base_time - timedelta(days=30),
        )
        db.session.add(movement)

    # 再添加几笔出入库记录，让数据更真实
    stock_history = [
        ('智能CRM系统', 'in', 50, '采购入库', 20),
        ('数据分析平台', 'out', 10, '销售出库-未来科技', 10),
        ('AI客服机器人', 'out', 25, '销售出库-星辰数据', 15),
        ('智能CRM系统', 'out', 20, '销售出库-鼎盛实业', 5),
        ('企业微信SCRM', 'out', 30, '销售出库-华美贸易', 8),
        ('项目管理系统', 'in', 30, '采购入库', 12),
    ]
    for pname, mtype, qty, reason, days_ago in stock_history:
        product = product_map.get(pname)
        if product:
            movement = StockMovement(
                product_id=product.id,
                movement_type=mtype,
                quantity=qty,
                reason=reason,
                created_at=base_time - timedelta(days=days_ago),
            )
            db.session.add(movement)

    # ========== 6. 创建物流运单数据 ==========
    shipments_data = [
        {'customer': '张伟', 'tracking': 'SF202610250001', 'carrier': '顺丰速运',
         'content': '智能CRM系统软件及授权文件', 'status': 'delivered',
         'cost': 25.0, 'days_ago_shipped': 5, 'days_ago_delivered': 3,
         'has_events': True},
        {'customer': '李娜', 'tracking': 'JD202610260002', 'carrier': '京东物流',
         'content': 'AI客服机器人系统套装', 'status': 'in_transit',
         'cost': 18.0, 'days_ago_shipped': 1, 'days_ago_delivered': 0,
         'has_events': True},
        {'customer': '陈静', 'tracking': 'ZTO202610270003', 'carrier': '中通快递',
         'content': '企业微信SCRM实施服务合同', 'status': 'out_for_delivery',
         'cost': 12.0, 'days_ago_shipped': 2, 'days_ago_delivered': 0,
         'has_events': True},
        {'customer': '赵明', 'tracking': 'EMS202610280004', 'carrier': 'EMS',
         'content': '重要合同原件（保价）', 'status': 'shipped',
         'cost': 35.0, 'days_ago_shipped': 0, 'days_ago_delivered': 0,
         'has_events': True},
        {'customer': '刘洋', 'tracking': 'YTO202610280005', 'carrier': '圆通速递',
         'content': '产品宣传资料', 'status': 'pending',
         'cost': 8.0, 'days_ago_shipped': 0, 'days_ago_delivered': 0,
         'has_events': False},
        {'customer': '王磊', 'tracking': 'SF202610240006', 'carrier': '顺丰速运',
         'content': '数据分析平台部署文档', 'status': 'delivered',
         'cost': 22.0, 'days_ago_shipped': 7, 'days_ago_delivered': 6,
         'has_events': True},
    ]

    shipment_status_order = ['pending', 'shipped', 'in_transit', 'out_for_delivery', 'delivered']

    for s_data in shipments_data:
        customer = customer_map.get(s_data['customer'])
        if not customer:
            continue

        shipped_at = base_time - timedelta(days=s_data['days_ago_shipped']) if s_data['status'] != 'pending' else None
        delivered_at = base_time - timedelta(days=s_data['days_ago_delivered']) if s_data['status'] == 'delivered' else None
        estimated_arrival = (shipped_at + timedelta(days=4)) if shipped_at else (base_time + timedelta(days=3))

        shipment = Shipment(
            customer_id=customer.id,
            tracking_number=s_data['tracking'],
            carrier=s_data['carrier'],
            content=s_data['content'],
            status=s_data['status'],
            cost=s_data['cost'],
            currency='CNY',
            shipped_at=shipped_at,
            estimated_arrival=estimated_arrival,
            delivered_at=delivered_at,
            notes='示例运单数据',
        )
        db.session.add(shipment)
        db.session.flush()

        # 添加物流轨迹事件
        if s_data['has_events']:
            current_idx = shipment_status_order.index(s_data['status'])

            # 揽收事件
            if current_idx >= 1:  # shipped
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='发货仓库',
                    description='快件已揽收，正在发往下一站',
                    event_type='pickup',
                    event_time=shipped_at,
                )
                db.session.add(event)

            # 运输中事件
            if current_idx >= 2:  # in_transit
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='上海转运中心',
                    description='快件到达转运中心，正在分拣中转',
                    event_type='transit',
                    event_time=shipped_at + timedelta(days=1),
                )
                db.session.add(event)

            # 派送中事件
            if current_idx >= 3:  # out_for_delivery
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='目的地派送网点',
                    description='快递员正在派送中，请保持电话畅通',
                    event_type='out_for_delivery',
                    event_time=shipped_at + timedelta(days=2, hours=8),
                )
                db.session.add(event)

            # 签收事件
            if current_idx >= 4:  # delivered
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='收件地址',
                    description='快件已签收，签收人：本人',
                    event_type='delivery',
                    event_time=delivered_at,
                )
                db.session.add(event)

    # ========== 7. 添加互动记录 ==========
    interactions = [
        ('张伟', 'meeting', '2026-10-20', '季度业务回顾会议，确认Q4合作计划', 'office'),
        ('李娜', 'call', '2026-10-23', '电话跟进采购进展，预计下周定标', 'phone'),
        ('王磊', 'email', '2026-10-25', '发送技术方案文档，等待评估反馈', 'email'),
        ('陈静', 'meeting', '2026-10-18', '拜访客户，洽谈年度续约', 'office'),
        ('赵明', 'meeting', '2026-10-15', '董事长茶叙，确认战略合作方向', 'cafe'),
        ('刘洋', 'call', '2026-10-26', '初次沟通需求，准备方案', 'phone'),
        ('孙芳', 'email', '2026-10-24', '发送产品介绍和案例', 'email'),
    ]
    for cname, itype, date_str, content, channel in interactions:
        customer = customer_map.get(cname)
        if customer:
            d = dt.strptime(date_str, '%Y-%m-%d')
            interaction = Interaction(
                customer_id=customer.id,
                type=itype,
                title=content[:30] + '...' if len(content) > 30 else content,
                content=content,
                interaction_date=datetime(d.year, d.month, d.day, 10, 0, 0),
            )
            db.session.add(interaction)

    # ========== 8. 创建订单数据 ==========
    orders_data = [
        {
            'customer': '张伟',
            'order_no': 'ORD202610150001',
            'status': 'completed',
            'items': [
                ('智能CRM系统', 1, 29800),
                ('实施服务包', 1, 15000),
                ('年度维护服务', 1, 8000),
            ],
            'discount': 0,
            'shipping_fee': 0,
            'days_ago': 14,
            'notes': '老客户年度续约，含实施和维护服务',
        },
        {
            'customer': '李娜',
            'order_no': 'ORD202610250002',
            'status': 'shipped',
            'items': [
                ('数据分析平台', 1, 35000),
            ],
            'discount': 0,
            'shipping_fee': 0,
            'days_ago': 4,
            'notes': '星辰数据年度采购，大客户优惠价',
        },
        {
            'customer': '陈静',
            'order_no': 'ORD202610260003',
            'status': 'confirmed',
            'items': [
                ('AI客服机器人', 1, 19800),
                ('年度维护服务', 1, 8000),
            ],
            'discount': 0,
            'shipping_fee': 200,
            'days_ago': 3,
            'notes': '华美贸易新增客服系统',
        },
        {
            'customer': '赵明',
            'order_no': 'ORD202610280004',
            'status': 'pending',
            'items': [
                ('企业微信SCRM', 2, 12800),
                ('智能CRM系统', 1, 29800),
                ('实施服务包', 1, 15000),
            ],
            'discount': 2400,
            'shipping_fee': 0,
            'days_ago': 1,
            'notes': '鼎盛实业集团采购，待确认合同',
        },
        {
            'customer': '王磊',
            'order_no': 'ORD202610180005',
            'status': 'completed',
            'items': [
                ('项目管理系统', 1, 18000),
            ],
            'discount': 0,
            'shipping_fee': 0,
            'days_ago': 11,
            'notes': '智联网络项目管理工具采购',
        },
        {
            'customer': '孙芳',
            'order_no': 'ORD202610280006',
            'status': 'pending',
            'items': [
                ('人力资源系统', 1, 22000),
            ],
            'discount': 0,
            'shipping_fee': 0,
            'days_ago': 1,
            'notes': '启航教育HR系统，首单优惠',
        },
    ]

    order_map = {}
    for o_data in orders_data:
        customer = customer_map.get(o_data['customer'])
        if not customer:
            continue

        order_date = base_time - timedelta(days=o_data['days_ago'])

        # 计算金额
        subtotal = 0
        order_items = []
        for pname, qty, price in o_data['items']:
            product = product_map.get(pname)
            if not product:
                continue
            item_subtotal = round(price * qty, 2)
            subtotal = round(subtotal + item_subtotal, 2)
            order_items.append({
                'product': product,
                'quantity': qty,
                'unit_price': price,
                'subtotal': item_subtotal,
            })

        discount = o_data.get('discount', 0)
        shipping_fee = o_data.get('shipping_fee', 0)
        total_amount = round(subtotal - discount + shipping_fee, 2)

        # 设置各状态时间节点
        status = o_data['status']
        confirmed_at = None
        shipped_at = None
        completed_at = None
        cancelled_at = None

        if status in ('confirmed', 'shipped', 'completed'):
            confirmed_at = order_date + timedelta(hours=2)
        if status in ('shipped', 'completed'):
            shipped_at = order_date + timedelta(days=1)
        if status == 'completed':
            completed_at = order_date + timedelta(days=5)

        order = Order(
            order_no=o_data['order_no'],
            customer_id=customer.id,
            contact_name=customer.name,
            contact_phone=customer.phone,
            shipping_address=customer.address,
            subtotal=subtotal,
            discount=discount,
            shipping_fee=shipping_fee,
            total_amount=total_amount,
            status=status,
            order_date=order_date,
            confirmed_at=confirmed_at,
            shipped_at=shipped_at,
            completed_at=completed_at,
            cancelled_at=cancelled_at,
            notes=o_data.get('notes', ''),
            created_at=order_date,
            updated_at=completed_at or shipped_at or confirmed_at or order_date,
        )
        db.session.add(order)
        db.session.flush()

        # 示例数据：已完成的订单视为已收款，其余保留应收
        if status == 'completed':
            db.session.add(Payment(
                customer_id=customer.id,
                order_id=order.id,
                amount=total_amount,
                method='transfer',
                paid_at=completed_at or order_date,
                note='示例数据：订单完成并已收款',
                operator='系统',
            ))
            order.received_amount = total_amount
        elif status in ('shipped', 'confirmed'):
            order.due_date = order_date + timedelta(days=15)

        order_map[o_data['order_no']] = order

        # 添加订单项
        for item_info in order_items:
            product = item_info['product']
            order_item = OrderItem(
                order_id=order.id,
                product_id=product.id,
                product_name=product.name,
                product_sku=product.sku,
                product_spec=product.spec,
                quantity=item_info['quantity'],
                unit_price=item_info['unit_price'],
                subtotal=item_info['subtotal'],
                created_at=order_date,
            )
            db.session.add(order_item)

        # 已发货/已完成的订单：生成物流运单 + 扣减库存 + 库存变动记录 + 更新出货统计
        if status in ('shipped', 'completed'):
            # 生成物流运单
            tracking_no = f'WL{order_date.strftime("%Y%m%d")}{order.id:04d}'
            content_parts = [f'{item["product"].name} x{item["quantity"]}' for item in order_items]
            shipment = Shipment(
                customer_id=customer.id,
                order_id=order.id,
                tracking_number=tracking_no,
                carrier='顺丰速运' if status == 'completed' else '京东物流',
                content='；'.join(content_parts),
                status='delivered' if status == 'completed' else 'in_transit',
                cost=shipping_fee if shipping_fee > 0 else 25.0,
                currency='CNY',
                shipped_at=shipped_at,
                estimated_arrival=shipped_at + timedelta(days=3) if shipped_at else None,
                delivered_at=completed_at if status == 'completed' else None,
                notes='订单发货自动生成',
            )
            db.session.add(shipment)
            db.session.flush()

            # 添加物流轨迹事件
            shipment_status_order = ['pending', 'shipped', 'in_transit', 'out_for_delivery', 'delivered']
            current_idx = shipment_status_order.index(shipment.status)

            if current_idx >= 1:  # shipped
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='发货仓库',
                    description='快件已揽收，正在发往下一站',
                    event_type='pickup',
                    event_time=shipped_at,
                )
                db.session.add(event)

            if current_idx >= 2:  # in_transit
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='上海转运中心',
                    description='快件到达转运中心，正在分拣中转',
                    event_type='transit',
                    event_time=shipped_at + timedelta(days=1),
                )
                db.session.add(event)

            if current_idx >= 3:  # out_for_delivery
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='目的地派送网点',
                    description='快递员正在派送中，请保持电话畅通',
                    event_type='out_for_delivery',
                    event_time=shipped_at + timedelta(days=2, hours=8),
                )
                db.session.add(event)

            if current_idx >= 4:  # delivered
                event = TrackingEvent(
                    shipment_id=shipment.id,
                    location='收件地址',
                    description='快件已签收，签收人：本人',
                    event_type='delivery',
                    event_time=completed_at,
                )
                db.session.add(event)

            # 扣减库存 + 库存变动记录 + 更新产品出货统计
            for item_info in order_items:
                product = item_info['product']
                qty = item_info['quantity']
                before_stock = product.stock
                after_stock = max(0, before_stock - qty)
                product.stock = after_stock
                product.shipped_quantity += qty
                product.shipped_amount = round(product.shipped_amount + item_info['subtotal'], 2)

                movement = StockMovement(
                    product_id=product.id,
                    movement_type='out',
                    quantity=qty,
                    before_stock=before_stock,
                    after_stock=after_stock,
                    unit_price=item_info['unit_price'],
                    total_amount=item_info['subtotal'],
                    reason=f'订单发货-{order.order_no}',
                    reference_no=order.order_no,
                    operator='系统',
                    created_at=shipped_at,
                )
                db.session.add(movement)

    # ========== 会员示例数据 ==========
    member_seeds = [
        ('张伟', 12000.0),
        ('李娜', 6000.0),
        ('陈静', 30000.0),
    ]
    for name, amount in member_seeds:
        cust = customer_map.get(name)
        if not cust:
            continue
        member = Member(
            member_no=gen_member_no(),
            customer_id=cust.id,
            level='v1',
            status='active',
            joined_at=now_cn() - timedelta(days=60),
        )
        db.session.add(member)
        db.session.flush()

        bonus, _tier = calc_recharge_bonus(amount)
        member.total_recharge = amount
        member.recalculate_level()
        member_add_transaction(member, 'recharge', amount, bonus=bonus,
                                note='示例数据：会员开卡充值', operator='系统')
        spend = round(amount * 0.25, 2)
        member.total_consumed = spend
        member_add_transaction(member, 'consume', -spend, points_delta=int(spend),
                                note='示例数据：会员消费', operator='系统')

    db.session.commit()
    return {
        'customer_count': len(customers_data),
        'product_count': len(products_data),
        'tag_count': len(tags_data),
        'order_count': len(orders_data),
    }

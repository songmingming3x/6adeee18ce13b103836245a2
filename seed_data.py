"""
示例数据生成脚本
运行: python seed_data.py
"""
from app import create_app
from models import db, Customer, Relationship, Tag, Interaction
from datetime import datetime, timedelta
import random


def seed_data():
    app = create_app()

    with app.app_context():
        # 清空现有数据
        print("清空现有数据...")
        db.drop_all()
        db.create_all()

        # 创建标签
        print("创建标签...")
        tags_data = [
            {'name': '重要客户', 'color': '#ef4444'},
            {'name': '潜在客户', 'color': '#f59e0b'},
            {'name': '合作伙伴', 'color': '#10b981'},
            {'name': '待跟进', 'color': '#3b82f6'},
            {'name': 'VIP', 'color': '#8b5cf6'},
            {'name': '技术联系人', 'color': '#06b6d4'},
            {'name': '决策者', 'color': '#ec4899'},
        ]
        tags = []
        for t in tags_data:
            tag = Tag(**t)
            db.session.add(tag)
            tags.append(tag)
        db.session.commit()

        # 创建客户
        print("创建客户...")
        customers_data = [
            # 科技公司
            {'name': '张明', 'company': '科技创新有限公司', 'title': 'CEO', 'phone': '13800138001', 'email': 'zhangming@techcorp.com', 'priority': 5, 'status': 'active', 'tags': [0, 4, 6]},
            {'name': '李华', 'company': '科技创新有限公司', 'title': 'CTO', 'phone': '13800138002', 'email': 'lihua@techcorp.com', 'priority': 4, 'status': 'active', 'tags': [5, 6]},
            {'name': '王芳', 'company': '科技创新有限公司', 'title': '采购总监', 'phone': '13800138003', 'email': 'wangfang@techcorp.com', 'priority': 4, 'status': 'active', 'tags': [6]},
            {'name': '赵强', 'company': '科技创新有限公司', 'title': '技术经理', 'phone': '13800138004', 'email': 'zhaoqiang@techcorp.com', 'priority': 3, 'status': 'active', 'tags': [5]},

            # 互联网公司
            {'name': '陈静', 'company': '智慧互联网集团', 'title': '副总裁', 'phone': '13900139001', 'email': 'chenjing@smartinet.com', 'priority': 5, 'status': 'active', 'tags': [0, 4, 6]},
            {'name': '刘伟', 'company': '智慧互联网集团', 'title': '产品总监', 'phone': '13900139002', 'email': 'liuwei@smartinet.com', 'priority': 4, 'status': 'active', 'tags': [2]},
            {'name': '孙丽', 'company': '智慧互联网集团', 'title': '研发主管', 'phone': '13900139003', 'email': 'sunli@smartinet.com', 'priority': 3, 'status': 'active', 'tags': [5]},
            {'name': '周杰', 'company': '智慧互联网集团', 'title': '项目经理', 'phone': '13900139004', 'email': 'zhoujie@smartinet.com', 'priority': 3, 'status': 'potential', 'tags': [1, 3]},

            # 金融公司
            {'name': '吴敏', 'company': '恒信金融集团', 'title': 'CIO', 'phone': '13700137001', 'email': 'wumin@hengxin.com', 'priority': 5, 'status': 'active', 'tags': [0, 4]},
            {'name': '郑浩', 'company': '恒信金融集团', 'title': 'IT部门经理', 'phone': '13700137002', 'email': 'zhenghao@hengxin.com', 'priority': 4, 'status': 'active', 'tags': [6]},
            {'name': '马琳', 'company': '恒信金融集团', 'title': '系统架构师', 'phone': '13700137003', 'email': 'malin@hengxin.com', 'priority': 3, 'status': 'active', 'tags': [5]},

            # 制造业
            {'name': '杨帆', 'company': '鼎盛制造集团', 'title': '总经理', 'phone': '13600136001', 'email': 'yangfan@dingsheng.com', 'priority': 4, 'status': 'potential', 'tags': [1, 3]},
            {'name': '黄磊', 'company': '鼎盛制造集团', 'title': '信息化主管', 'phone': '13600136002', 'email': 'huanglei@dingsheng.com', 'priority': 3, 'status': 'potential', 'tags': [1, 5]},

            # 其他
            {'name': '林涛', 'company': '独立顾问', 'title': '企业咨询顾问', 'phone': '13500135001', 'email': 'lintao@consulting.com', 'priority': 3, 'status': 'active', 'tags': [2]},
            {'name': '徐娜', 'company': '创业孵化器', 'title': '投资经理', 'phone': '13500135002', 'email': 'xuna@incubator.com', 'priority': 2, 'status': 'inactive', 'tags': []},
            {'name': '何伟', 'company': '大学研究院', 'title': '研究员', 'phone': '13500135003', 'email': 'hewei@university.edu', 'priority': 2, 'status': 'active', 'tags': [2]},
        ]

        customers = []
        for c_data in customers_data:
            tag_indices = c_data.pop('tags', [])
            customer = Customer(**c_data)
            for idx in tag_indices:
                if idx < len(tags):
                    customer.tags.append(tags[idx])
            db.session.add(customer)
            customers.append(customer)
        db.session.commit()

        # 创建关系
        print("创建关系...")
        relationships_data = [
            # 科技创新内部关系
            (0, 1, 'colleague', 'undirected', 5, '联合创始人'),
            (0, 2, 'manager', 'directed', 4, '王芳向张明汇报'),
            (0, 3, 'manager', 'directed', 3, '赵强是张明下属'),
            (1, 3, 'manager', 'directed', 5, '技术线直属汇报'),
            (2, 3, 'colleague', 'undirected', 4, '跨部门协作'),

            # 智慧互联网内部关系
            (4, 5, 'manager', 'directed', 5, '陈静是副总裁，直管产品部'),
            (4, 6, 'manager', 'directed', 4, ''),
            (5, 7, 'manager', 'directed', 4, '项目经理向产品总监汇报'),
            (6, 7, 'colleague', 'undirected', 4, '研发与项目协作'),

            # 恒信金融内部关系
            (8, 9, 'manager', 'directed', 5, 'CIO直管IT部门'),
            (9, 10, 'manager', 'directed', 4, ''),

            # 鼎盛制造内部关系
            (11, 12, 'manager', 'directed', 5, ''),

            # 公司间关系（客户关系）
            (0, 4, 'partner', 'undirected', 4, '两家公司有战略合作'),
            (0, 8, 'client', 'directed', 5, '科技公司是金融集团的核心供应商'),
            (8, 2, 'client', 'directed', 4, '采购对接'),
            (1, 10, 'colleague', 'undirected', 3, '技术交流朋友'),
            (4, 11, 'client', 'directed', 3, '智慧互联网为制造集团提供服务'),
            (5, 12, 'colleague', 'undirected', 3, '产品和信息化对接'),

            # 个人关系
            (0, 13, 'friend', 'undirected', 4, '大学同学，多年好友'),
            (1, 15, 'classmate', 'undirected', 3, '研究生同学'),
            (4, 14, 'referrer', 'directed', 3, '徐娜引荐了陈静'),
            (13, 11, 'referrer', 'directed', 4, '林涛引荐了杨帆给我们'),
            (10, 15, 'colleague', 'undirected', 2, '曾在同一家公司工作'),
            (0, 14, 'friend', 'undirected', 3, '行业峰会认识'),

            # 竞争对手
            (4, 8, 'competitor', 'undirected', 2, '部分业务有竞争关系'),

            # 家庭/亲密关系
            (1, 6, 'spouse', 'undirected', 5, '李华与孙丽是夫妻'),
            (3, 10, 'couple', 'undirected', 4, '赵强和马琳是情侣'),
            (2, 14, 'sister', 'undirected', 5, '王芳和徐娜是亲姐妹'),
            (5, 7, 'sibling', 'undirected', 4, '刘伟和周杰是兄弟'),
        ]

        for from_idx, to_idx, rel_type, direction, strength, notes in relationships_data:
            if from_idx < len(customers) and to_idx < len(customers):
                rel = Relationship(
                    from_customer_id=customers[from_idx].id,
                    to_customer_id=customers[to_idx].id,
                    rel_type=rel_type,
                    direction=direction,
                    strength=strength,
                    notes=notes,
                )
                db.session.add(rel)
        db.session.commit()

        # 创建互动记录
        print("创建互动记录...")
        interaction_types = ['call', 'email', 'meeting', 'note']
        sample_contents = [
            ('初次电话沟通', '了解客户基本需求，约定下周面谈'),
            ('产品演示会议', '演示了核心功能模块，客户反馈积极，对数据分析模块特别感兴趣'),
            ('需求确认邮件', '发送了详细的需求确认文档，等待客户回复'),
            ('商务洽谈', '讨论了合作方案和报价，客户希望有一定折扣'),
            ('技术交流', '深入讨论了技术架构和集成方案，客户对安全性比较关注'),
            ('合同签订', '双方达成合作意向，合同已签署，项目即将启动'),
            ('项目启动会', '正式启动项目，明确了项目计划和里程碑'),
            ('跟进电话', '定期跟进，了解项目进展和客户满意度'),
            ('节日问候', '发送节日祝福，维护客户关系'),
            ('转介绍感谢', '感谢客户介绍了新的业务机会'),
        ]

        for i, customer in enumerate(customers):
            # 每个客户随机生成 2-5 条互动记录
            num_interactions = random.randint(2, 5)
            for j in range(num_interactions):
                idx = random.randint(0, len(sample_contents) - 1)
                title, content = sample_contents[idx]
                days_ago = random.randint(0, 90)
                hours_ago = random.randint(0, 23)
                interaction_date = datetime.utcnow() - timedelta(days=days_ago, hours=hours_ago)

                interaction = Interaction(
                    customer_id=customer.id,
                    type=random.choice(interaction_types),
                    title=title,
                    content=content,
                    interaction_date=interaction_date,
                )
                db.session.add(interaction)
        db.session.commit()

        print(f"\n✅ 示例数据创建完成！")
        print(f"   - 客户: {len(customers)} 个")
        print(f"   - 关系: {len(relationships_data)} 条")
        print(f"   - 标签: {len(tags)} 个")
        print(f"\n启动命令: python app.py")
        print(f"访问地址: http://localhost:5000")


if __name__ == '__main__':
    seed_data()

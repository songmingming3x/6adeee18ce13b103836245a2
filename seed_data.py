"""示例数据生成脚本（命令行入口）。

运行：python seed_data.py

历史原因这里曾有一份和 app.py 里 system_reset 完全重复的演示数据，
现在统一由 demo_seed.seed_demo_data() 生成，避免两份数据口径不一致：
本脚本只负责「清空并重建表」，具体的演示数据交给 reset 接口同一套逻辑。
"""

from app import create_app
from models import db

RESET_CONFIRM_TEXT = '重置所有数据'


def seed_data():
    app = create_app()

    with app.app_context():
        print('清空现有数据...')
        db.drop_all()
        db.create_all()

    with app.test_client() as client:
        resp = client.post('/api/system/reset', json={'confirm_text': RESET_CONFIRM_TEXT})
        if resp.status_code != 200:
            print(f'❌ 生成演示数据失败: {resp.status_code} {resp.get_data(as_text=True)[:300]}')
            return
        data = resp.get_json() or {}
        print('\n✅ 示例数据创建完成！')
        print(f"   - 客户: {data.get('customer_count')} 个")
        print(f"   - 产品: {data.get('product_count')} 个")
        print(f"   - 标签: {data.get('tag_count')} 个")
        print(f"   - 订单: {data.get('order_count')} 个")
        print('\n启动命令: python app.py')
        print('访问地址: http://localhost:5001')


if __name__ == '__main__':
    seed_data()

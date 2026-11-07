"""蓝图包：app.py 正在按域渐进拆分。

当前已拆出：
- pages：纯页面渲染路由

后续计划（需先把 create_app 内的公共闭包函数下沉到 services 模块）：
- customers：客户 CRUD / 标签 / 互动 / 关系
- orders：订单、发货、收银台
- contracts：合同及附件
- members：会员卡与余额流水
- finance：收款、退款、支出、预算
- team：员工、审批、绩效
"""

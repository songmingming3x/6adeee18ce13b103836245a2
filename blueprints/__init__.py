"""蓝图包：按业务域拆分 app.py 的路由。

- common：跨域共用的合同常量、单号生成、库存/会员/财务等辅助函数
- pages：纯页面渲染路由
- customers / products / orders / contracts / members / finance / team / operations / dashboard：
  各业务域的 /api 接口
"""

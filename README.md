# CRM 客户关系管理系统

一个面向个人/小团队的全功能 CRM，Flask + SQLite 单体应用，赛博朋克风格 UI，中文界面。
覆盖「客户 → 商机 → 合同 → 订单 → 收银 → 物流」的完整链路，并内置会员储值体系。

## 快速开始

```bash
# 安装依赖（需要 Python 3.10+）
pip install -r requirements.txt

# 启动（默认 5001 端口，debug 模式）
python3 app.py

# 自定义端口 / 关闭调试
PORT=5002 FLASK_DEBUG=0 python3 app.py
```

打开 http://127.0.0.1:5001 即可使用。

- 数据库：`instance/crm.db`（SQLite，首次启动自动建表 + 增量迁移老表）
- 密钥：优先读环境变量 `SECRET_KEY`，否则自动生成到 `instance/secret_key`
- 重置数据：侧边栏底部「重置所有数据」，会重建一整套演示数据（含会员）

## 功能模块

| 模块 | 说明 |
| --- | --- |
| 工作台 `/dashboard` | 本月营收、客户/订单/合同/物流/会员总览，营收趋势、阶段分布、待跟进、到期提醒、最近动态 |
| 客户管理 | 客户档案、标签、销售阶段漏斗、关系网络、人物画像雷达图、组织架构、职业履历、互动记录 |
| 会员管理 `/members` | 会员卡开卡、充值（自动赠送）、余额消费、等级折扣、积分、流水、冻结/注销、经营看板 |
| 商机漏斗 `/funnel` | 按销售阶段统计客户与预计金额 |
| 订单管理 `/orders` | 订单全生命周期（待确认→已确认→已发货→已完成），发货自动建运单并扣库存；应收/已收/未收、分次登记收款、逾期识别 |
| 合同管理 `/contracts` | 合同 CRUD、商品明细、Word 导出、到期提醒、一键生成订单、附件上传、回款进度 |
| 收银台 `/cashier` | 商品网格点单、整单折扣、会员折扣与余额支付、现金找零、实时扣库存 |
| 物流跟踪 `/shipments` | 运单与轨迹、状态推进 |
| 产品管理 `/products` | 产品、库存、出入库流水、批次入库、销售排行、滞销分析 |
| 标签管理 `/tags` | 标签 CRUD |
| 数据管理 `/data` | 一键备份数据库、CSV 导出（客户/订单/产品/会员）、CSV 导入（客户/产品，自动识别 UTF-8/GBK）|

## 会员体系规则（B2B 采购成长版）

**等级 = 近 12 个月采购额（滚动窗口）**，不是累计充值：

| 等级 | 近 12 月采购门槛 | 折扣 | 积分倍率 | 返点 | 账期 | 信用额度 |
| --- | --- | --- | --- | --- | --- | --- |
| 🎫 普通会员 | ¥0 | — | ×1.0 | 0% | — | — |
| 🥈 银卡会员 | ¥50,000 | 9.8 折 | ×1.2 | 1% | 15 天 | ¥5 万 |
| 🥇 金卡会员 | ¥150,000 | 9.5 折 | ×1.5 | 2% | 30 天 | ¥15 万 |
| 💎 铂金会员 | ¥500,000 | 9.2 折 | ×2.0 | 3% | 45 天 | ¥50 万 |
| 👑 战略伙伴 | ¥1,500,000 | 8.8 折 | ×3.0 | 5% | 60 天 | ¥150 万 |

- **升级/降级**：订单完成或手动「重算等级」时按滚动 12 个月采购额重算，有升有降（一年不采购会掉级）
- **手动定级**：手工指定等级会锁定，需点「解锁自动定级」才恢复自动计算
- **预付款**：充值是预付款（可抵扣货款，有赠送档位），但**不参与等级计算**
- **积分**：订单完成后按「实付金额 × 等级积分倍率」发放；**100 积分 = 1 元**，单笔最多抵 30%；收银台可勾选抵扣
- **客户分层（RFM）**：
  - 👑 高价值（近 12 月 ≥ ¥20 万且 ≥ 3 单）/ 🔥 活跃（30 天内有采购）/ 😴 沉睡（31–90 天）/ ⚠️ 流失预警（> 90 天）/ 🌱 新会员（开卡 30 天内未首购）/ 🧊 未首购
  - 每层都给出对应营销动作，会员列表可按分层筛选

## 主要接口

```
GET    /api/dashboard/summary                工作台汇总
GET    /api/members?keyword=&level=&status=  会员列表
POST   /api/members                          开卡 {customer_id}
POST   /api/members/<id>/recharge            充值 {amount, note}
POST   /api/members/<id>/consume             余额消费 {amount, note, order_id?}
POST   /api/members/<id>/refund              退款 {amount}
POST   /api/members/<id>/adjust              人工调账 {amount, note}
GET    /api/members/<id>/transactions        流水
GET    /api/members/stats                    会员经营数据
GET    /api/contracts/expiring?days=30       合同到期提醒
POST   /api/contracts/<id>/generate-order    合同生成订单
POST   /api/cashier/checkout                 收银（支持 use_member_balance）

GET    /api/data/overview                    数据概览（各表条数/库大小）
GET    /api/backup/db                        下载数据库一致性快照
GET    /api/export/{customers|orders|products|members}.csv   导出 CSV
GET    /api/export/template/{customers|products}.csv         导入模板
POST   /api/import/customers                 CSV 导入客户（multipart: file）
POST   /api/import/products                  CSV 导入产品（multipart: file）
```

## 目录结构

```
app.py                 全部路由与业务逻辑（create_app 内注册）
models.py              SQLAlchemy 模型（客户/订单/合同/会员…）
config.py              配置（密钥、数据库 URI、DEBUG）
seed_data.py           独立示例数据脚本
templates/             页面模板（Jinja2 + SPA 外壳）
static/js/             每页一个 js 模块
static/css/style.css   全局样式（赛博朋克主题）
instance/crm.db        SQLite 数据库
```

## 时间与统计口径

- 全站统一使用**北京时间**（`models.now_cn()`，显式 `Asia/Shanghai` 时区，不依赖本机时区设置）
- 「今日 / 本月 / 近 6 个月」等统计、订单号/合同号里的日期，都以北京时间为准
- 老版本用 UTC 写入的数据，首次启动时会自动 +8 小时平移一次（SQLite `user_version` 标记，只执行一次）
- 时间以 naive datetime 存 SQLite，前端直接按本地时间展示

## 开发约定

- 前端无构建：原生 JS + fetch，`api()` 统一封装请求与错误 toast
- SPA 路由：`spa-router.js` 拦截导航，页面需提供 `window.initXxxPage(url)` 初始化函数
- 新增表结构：模型里加字段后，在 `create_app()` 的「数据库自动迁移」区补 `ALTER TABLE`
- 版本控制：`git log` 查看改动；`instance/*.db` 已忽略，不会误提交数据

## 业务闭环

1. **钱闭环**：订单有应收/已收/未收，可多次登记收款（预付+尾款），支持按账期算到期日、逾期识别；客户有对账单（可导出 CSV）；工作台有回款看板（本月回款/应收/逾期/欠款 TOP）
2. **跟进闭环**：客户可以建跟进待办（时间、事项、备注），工作台「今日待办」一屏处理，逾期标红；完成/删除即时生效
3. **合同闭环**：合同可上传附件（PDF/图片/Office，20MB 内）、显示回款进度（按关联订单汇总）、到期提醒

## 变更记录

- **2026-11-01（三大闭环）**
  - 收款/应收：新增 Payment 模型、订单应收字段、分次收款、客户对账单、回款看板、手动设置账期到期日
  - 跟进待办：新增 FollowUp 模型，客户详情与工作台联动，逾期提醒
  - 合同：附件上传下载、回款进度汇总

- **2026-11-01（精简）**
  - 移除「关系图谱」页面及其接口 `/api/graph-data`、样式与脚本（客户详情里的「关系网络」「关系概览」保留，关系数据不受影响）

- **2026-11-01（会员 2.0 · B2B）**
  - 等级改为「近 12 个月采购额」滚动计算（v1~v5），充值不再参与定级
  - 等级权益升级为组合：折扣 + 积分倍率 + 协议返点 + 账期 + 信用额度 + 服务
  - 积分闭环：订单完成返积分（按倍率）、收银台积分抵现（100:1，单笔上限 30%）
  - 新增 RFM 客户分层（高价值/活跃/沉睡/流失/新会员/未首购）+ 分层筛选 + 营销建议
  - 会员开卡自动按历史采购额定级；手动调级锁定/解锁；等级与采购额不匹配时显示「待重算」

- **2026-11-01（北京时间）**
  - 全站时间从 UTC 改为北京时间：新增 `now_cn()`，替换 77 处 `datetime.utcnow()`
  - 历史数据自动 +8 小时平移（`PRAGMA user_version` 幂等标记，重复启动不会二次偏移）
  - 修复「今日 0 单 / 本月营收 0」的月末月初错位问题

- **2026-11-01（数据管理）**
  - 新增 `/data` 数据管理页：数据库备份、四类 CSV 导出、客户/产品 CSV 导入（含预览、判重、错误行提示）
  - 导入自动识别 UTF-8 / UTF-8-BOM / GBK / GB18030；导出带 BOM，Excel 直接打开不乱码
  - 备份走 SQLite backup API，服务运行中也能拿到一致性快照

- **2026-11-01**
  - 新增会员体系（等级/储值/充值赠送/积分/流水/冻结），收银台支持会员折扣与余额支付
  - 新增工作台首页，`/` 默认跳转；侧边栏新增「工作台」「会员管理」
  - 合同支持一键生成订单、到期提醒横幅
  - 修复：SPA 路由 detail 页被列表页前缀吞掉、`window.SpaRouter` 未挂载、合同页筛选栏样式缺失、一批未定义 CSS 变量、合同创建依赖 python-dateutil
  - 工程化：补齐 requirements、SECRET_KEY 落盘、PORT/FLASK_DEBUG 环境变量、git 基线

#!/usr/bin/env python3
"""CRM MCP Server —— 零依赖，纯 Python stdio JSON-RPC。

让任何支持 MCP 协议的 AI Agent（Trae / Claude Desktop / Cursor / DeepSeek Harness …）
通过 5 个工具调用本地 Flask CRM 的业务数据。

协议：MCP stdio 模式（JSON-RPC 2.0 over stdin/stdout，\\n\\n 分隔消息）
依赖：Python 3.9+ 标准库（urllib / json / os），**零第三方包**。

用法：
    1. 启动 Flask CRM（默认 http://localhost:5001）
    2. 在你的 MCP 客户端里注册本脚本（见 README 的各客户端配置示例）
    3. 跟 Agent 说 "帮我查低库存" → Agent 自动调这里的工具

环境变量：
    CRM_BASE_URL  覆盖 CRM 地址（默认 http://localhost:5001）
    CRM_TIMEOUT  请求超时秒数（默认 8）
    CRM_VERBOSE  日志级别（1=info, 2=debug，默认 1）
"""

import json
import os
import sys
import urllib.request
import urllib.parse
import urllib.error

__version__ = '0.2.0'
SERVER_NAME = 'crm-mcp'
PROTOCOL_VERSION = '2024-11-05'

CRM_BASE = os.environ.get('CRM_BASE_URL', 'http://localhost:5001').rstrip('/')
TIMEOUT = int(os.environ.get('CRM_TIMEOUT', '8'))
VERBOSE = int(os.environ.get('CRM_VERBOSE', '1'))


def _log(level, msg):
    """stderr 打日志，不污染 stdio（MCP 用 stdio 通信）。"""
    if level <= VERBOSE:
        sys.stderr.write(f'[CRM MCP v{__version__}] {msg}\n')
        sys.stderr.flush()


# ========== CRM API 封装 ==========

def crm_fetch(path, method='GET', body=None):
    url = f"{CRM_BASE}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={'Content-Type': 'application/json'} if data else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {'ok': True}
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors='replace')[:300]
        raise RuntimeError(f"CRM HTTP {e.code}: {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"CRM 连接失败（{CRM_BASE}）——Flask 启动了吗？\n"
            f"错误详情：{e}"
        )
    except Exception as e:
        raise RuntimeError(f"CRM 请求异常：{e}")


# ========== 工具实现 ==========

def tool_health():
    """健康检查——返回 CRM 版本、数据库统计、服务状态。"""
    stats = crm_fetch('/api/products/stats')
    return {
        'ok': True,
        'crm_base_url': CRM_BASE,
        'api_version': 'v1',
        'stats': stats,
    }


def tool_find_customer(keyword):
    p = urllib.parse.urlencode({'search': keyword, 'per_page': 20})
    data = crm_fetch(f'/api/customers?{p}')
    return {'count': data['total'], 'customers': [
        {'id': c['id'], 'name': c['name'], 'company': c.get('company'),
         'phone': c.get('phone'), 'email': c.get('email'),
         'sales_stage': c.get('sales_stage')}
        for c in data.get('customers', [])
    ]}


def tool_list_orders(status=None, search=None, payment=None):
    params = {}
    if status: params['status'] = status
    if search: params['search'] = search
    if payment: params['payment'] = payment
    params['per_page'] = 20
    p = urllib.parse.urlencode(params)
    data = crm_fetch(f'/api/orders?{p}')
    return {'count': data['total'], 'orders': [
        {'id': o['id'], 'order_no': o['order_no'],
         'customer_name': o.get('customer_name'), 'status': o['status'],
         'total_amount': o['total_amount'],
         'received_amount': o.get('received_amount', 0),
         'payment_status': o.get('payment_status')}
        for o in data.get('orders', [])
    ]}


def tool_advance_order(order_id):
    before = crm_fetch(f'/api/orders/{order_id}')
    after = crm_fetch(f'/api/orders/{order_id}/advance', method='POST', body={})
    return {'order_id': order_id, 'previous_status': before['status'],
            'current_status': after['status'],
            'message': f'订单 {order_id} 已从 {before["status"]} 推进到 {after["status"]}'}


def tool_charge_order(order_id, amount, method='wechat', note=''):
    resp = crm_fetch(f'/api/orders/{order_id}/payments', method='POST',
                    body={'amount': amount, 'method': method, 'note': note})
    order = resp.get('order') or crm_fetch(f'/api/orders/{order_id}')
    return {'ok': True, 'order_id': order_id,
            'order_total': order['total_amount'],
            'order_received': order['received_amount'],
            'order_payment_status': order['payment_status'],
            'message': resp.get('message')}


def tool_find_low_stock():
    data = crm_fetch('/api/products?low_stock=true&sort=stock&order=asc')
    lst = data if isinstance(data, list) else []
    return {'count': len(lst), 'products': [
        {'id': p['id'], 'sku': p.get('sku'), 'name': p['name'],
         'stock': p['stock'], 'safety_stock': p.get('safety_stock', 0),
         'selling_price': p['selling_price']}
        for p in lst
    ]}


# ========== 工具注册表 ==========

TOOLS = [
    {
        'name': 'crm_health_check',
        'description': '健康检查——返回 CRM 服务状态、活跃商品数、低库存预警数等统计。Agent 启动时建议先调一次。',
        'inputSchema': {'type': 'object', 'properties': {}},
        'handler': lambda: tool_health(),
    },
    {
        'name': 'crm_find_customer',
        'description': '在 CRM 里按姓名/公司/手机号/邮箱搜索客户。返回匹配列表（最多 20 条）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'keyword': {
                    'type': 'string',
                    'description': '搜索关键词（姓名 / 公司 / 手机号 / 邮箱的任意片段）',
                },
            },
            'required': ['keyword'],
        },
        'handler': lambda kw: tool_find_customer(kw),
    },
    {
        'name': 'crm_list_orders',
        'description': '查询 CRM 订单列表，可按状态 / 收款状态 / 关键词筛选。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'status': {
                    'type': 'string',
                    'enum': ['pending', 'confirmed', 'shipped', 'completed', 'cancelled'],
                    'description': '订单状态筛选（可选）',
                },
                'search': {
                    'type': 'string',
                    'description': '搜索关键词：订单号 / 客户名 / 手机号（可选）',
                },
                'payment': {
                    'type': 'string',
                    'enum': ['paid', 'unpaid', 'overdue'],
                    'description': '收款状态筛选（可选）',
                },
            },
        },
        'handler': lambda status=None, search=None, payment=None: tool_list_orders(status, search, payment),
    },
    {
        'name': 'crm_advance_order',
        'description': '推进订单状态（pending→confirmed→shipped→completed）。每次调用前进一格。shipped 会同时扣库存。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'order_id': {'type': 'integer', 'description': '要推进的订单 ID'},
            },
            'required': ['order_id'],
        },
        'handler': lambda oid: tool_advance_order(oid),
    },
    {
        'name': 'crm_charge_order',
        'description': '给订单登记一笔收款（微信/支付宝/现金/银行卡）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'order_id': {'type': 'integer', 'description': '订单 ID'},
                'amount': {'type': 'number', 'description': '收款金额（元）'},
                'method': {
                    'type': 'string',
                    'enum': ['cash', 'wechat', 'alipay', 'bank_transfer', 'card', 'other'],
                    'description': '收款方式，默认 wechat',
                },
                'note': {'type': 'string', 'description': '备注（可选）'},
            },
            'required': ['order_id', 'amount'],
        },
        'handler': lambda oid, amt, method='wechat', note='': tool_charge_order(oid, amt, method, note),
    },
    {
        'name': 'crm_find_low_stock',
        'description': '列出 CRM 里所有触发了安全库存预警的商品。',
        'inputSchema': {'type': 'object', 'properties': {}},
        'handler': lambda: tool_find_low_stock(),
    },
]
TOOL_MAP = {t['name']: t for t in TOOLS}


# ========== MCP 协议实现 ==========

def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + '\n\n')
    sys.stdout.flush()


def read_message():
    buf = ''
    while True:
        ch = sys.stdin.read(1)
        if not ch:
            return None
        buf += ch
        if buf.endswith('\n\n'):
            return buf[:-2]


def handle(msg):
    method = msg.get('method', '')
    params = msg.get('params', {})
    rid = msg.get('id')

    try:
        if method == 'initialize':
            _log(2, f'initialize from client={msg.get("params", {}).get("clientInfo")}')
            return {
                'jsonrpc': '2.0', 'id': rid,
                'result': {
                    'protocolVersion': PROTOCOL_VERSION,
                    'capabilities': {'tools': {'listChanged': True}},
                    'serverInfo': {'name': SERVER_NAME, 'version': __version__},
                },
            }

        elif method == 'notifications/initialized':
            _log(1, 'MCP 客户端握手完成 ✅')
            # 启动后自动跑一次健康检查（静默，只打日志）
            try:
                h = tool_health()
                _log(1, f'CRM 健康检查：活跃商品 {h["stats"].get("active_count", "?")} 个')
            except Exception as e:
                _log(1, f'CRM 健康检查失败（Flask 可能没启动）：{e}')
            return None

        elif method == 'tools/list':
            return {
                'jsonrpc': '2.0', 'id': rid,
                'result': {'tools': [
                    {'name': t['name'], 'description': t['description'],
                     'inputSchema': t['inputSchema']}
                    for t in TOOLS
                ]},
            }

        elif method == 'tools/call':
            tname = params.get('name', '')
            args = params.get('arguments', {})
            t = TOOL_MAP.get(tname)
            if not t:
                _log(1, f'未知工具请求：{tname}')
                return {
                    'jsonrpc': '2.0', 'id': rid,
                    'result': {'content': [
                        {'type': 'text', 'text': f'未知工具：{tname}'}
                    ], 'isError': True},
                }
            try:
                _log(2, f'调用工具 {tname}，参数 {args}')
                result = t['handler'](**args)
                text = json.dumps(result, ensure_ascii=False, indent=2)
                return {
                    'jsonrpc': '2.0', 'id': rid,
                    'result': {'content': [{'type': 'text', 'text': text}]},
                }
            except Exception as e:
                _log(1, f'工具 {tname} 执行错误：{e}')
                return {
                    'jsonrpc': '2.0', 'id': rid,
                    'result': {'content': [
                        {'type': 'text', 'text': f'工具执行错误：{e}'}
                    ], 'isError': True},
                }

        else:
            return {
                'jsonrpc': '2.0', 'id': rid,
                'error': {'code': -32601, 'message': f'未支持的方法：{method}'},
            }

    except Exception as e:
        return {
            'jsonrpc': '2.0', 'id': rid,
            'error': {'code': -32603, 'message': f'内部错误：{e}'},
        }


def main():
    _log(1, f'已启动，目标 {CRM_BASE}，Python {sys.version.split()[0]}，零依赖')
    while True:
        raw = read_message()
        if raw is None:
            _log(1, '客户端断开，退出')
            break
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            _log(1, f'收到非 JSON 消息：{raw[:80]}')
            continue
        if 'id' not in msg:
            handle(msg)
            continue
        resp = handle(msg)
        if resp is not None:
            send(resp)


if __name__ == '__main__':
    main()

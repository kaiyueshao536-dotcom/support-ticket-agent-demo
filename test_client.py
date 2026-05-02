from __future__ import annotations

import json
import urllib.request

payloads = [
    {
        "user_name": "张三",
        "email": "zhangsan@example.com",
        "channel": "web",
        "subject": "无法登录账号",
        "body": "我昨天还可以登录，今天提示验证码错误，重置密码也收不到邮件。请帮忙。",
        "user_plan": "pro",
    },
    {
        "user_name": "李四",
        "email": "lisi@example.com",
        "channel": "email",
        "subject": "重复扣款需要退款",
        "body": "我今天被扣了两次会员费，请帮我退款。订单号我稍后提供。",
        "user_plan": "pro",
    },
    {
        "user_name": "王五",
        "channel": "app",
        "subject": "导出报表时报 500",
        "body": "点击导出 CSV 后页面显示 500 error，换浏览器也一样。",
        "user_plan": "enterprise",
    },
]

for payload in payloads:
    req = urllib.request.Request(
        "http://127.0.0.1:8000/tickets",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("=" * 80)

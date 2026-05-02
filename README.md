# 客服 / 工单自动分流 Agent Demo

这是一个可运行的 FastAPI 项目，演示如何用 Agent + RAG 搭建客服工单自动分流系统。项目覆盖用户提交工单后的分类、知识库检索、自动回复、人工升级、工单存储和 FAQ 沉淀流程。

## 项目解决的核心痛点

传统客服 / 工单处理流程通常存在这些问题：

1. **重复咨询多**：登录、账单、导出、功能使用等问题反复出现，人工回复成本高。
2. **人工分流慢**：客服需要先判断问题类型，再转交技术、财务、产品或客户成功团队。
3. **信息收集不完整**：Bug、退款、账号异常等问题经常缺少订单号、截图、复现步骤、环境信息。
4. **知识库难沉淀**：人工处理完的问题没有自动总结成 FAQ，导致同类问题下次仍然重复处理。
5. **模型容易幻觉**：如果直接让大模型回答，可能编造退款承诺、技术结论或政策细节。

本项目通过「分类 Agent + 知识检索 Agent + 回复 Agent + 升级判断」形成闭环，减少重复客服工作，并把高风险问题交给人工处理。

## 核心逻辑流程

```text
用户提交工单
   ↓
RAG 知识库检索：从本地 FAQ / 规范文档中召回 top-k 相关片段
   ↓
工单分类 Agent：判断 category、priority、assigned_team、confidence、missing_fields
   ↓
回复生成 Agent：结合分类结果和知识库证据生成客服回复
   ↓
升级判断：低置信度、P0/P1、支付、Bug、安全风险等问题自动升级人工
   ↓
SQLite 存储：保存工单、分类、回复、状态和知识库引用
   ↓
FAQ 沉淀：已解决工单可总结成新的 FAQ
```

### 是否包含长链推理

包含。Agent 不是简单问答，而是按照「理解问题 → 检索知识 → 分类分流 → 判断置信度 → 生成回复 → 决定是否自动回复或升级人工 → 沉淀 FAQ」的链路进行多步决策。

### 是否包含多 Agent 协作

包含。项目中虽然统一封装在 `SupportAgent` 类里，但逻辑上拆成多个 Agent 角色：

- **知识检索 Agent / RAG 模块**：只召回与工单相关的 top-k 知识片段，避免把整库塞入上下文。
- **工单分类 Agent**：输出结构化 JSON，包含问题类型、优先级、负责团队、置信度和缺失字段。
- **客服回复 Agent**：根据分类结果和知识库证据生成可发送给用户的回复。
- **升级判断 Agent**：根据优先级、置信度和风险规则决定是否自动回复或转人工。
- **FAQ 沉淀 Agent**：把已解决工单总结成可复用的 FAQ。

## 功能特性

- FastAPI 后端接口
- SQLite 工单存储
- 本地 Markdown 知识库
- RAG 检索，支持 OpenAI embeddings
- MOCK 模式：不填 API Key 也能本地跑通流程
- 工单分类、优先级判断、负责团队分配
- 自动回复和人工升级
- FAQ 手动创建 / 从工单沉淀
- Token plan：只把 top-k 相关知识片段传给模型

## 目录结构

```text
support-ticket-agent-demo/
├── app.py
├── ingest.py
├── test_client.py
├── requirements.txt
├── .env.example
├── .gitignore
├── data/
│   └── kb/
│       ├── account_login.md
│       ├── billing_refund.md
│       ├── bug_report.md
│       ├── feature_request.md
│       └── how_to_export.md
└── support_agent/
    ├── __init__.py
    ├── config.py
    ├── llm.py
    ├── rag.py
    ├── schemas.py
    └── storage.py
```

## 安装

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，填入 `OPENAI_API_KEY`。

如果只是想看流程，不想调用模型，可以设置：

```env
MOCK_LLM=1
```

## 建立知识库索引

```bash
python ingest.py
```

## 启动服务

```bash
uvicorn app:app --reload --port 8000
```

打开接口文档：

```text
http://127.0.0.1:8000/docs
```

## 测试请求

```bash
python test_client.py
```

也可以直接 curl：

```bash
curl -X POST http://127.0.0.1:8000/tickets \
  -H "Content-Type: application/json" \
  -d '{
    "user_name": "张三",
    "email": "zhangsan@example.com",
    "channel": "web",
    "subject": "无法登录账号",
    "body": "我昨天还可以登录，今天提示验证码错误，重置密码也收不到邮件。请帮忙。",
    "user_plan": "pro"
  }'
```

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 健康检查 |
| POST | `/knowledge/ingest` | 重建知识库索引 |
| POST | `/tickets` | 创建并处理工单 |
| GET | `/tickets` | 查看工单列表 |
| GET | `/tickets/{ticket_id}` | 查看工单详情 |
| POST | `/tickets/{ticket_id}/resolve` | 标记工单已解决 |
| POST | `/tickets/{ticket_id}/faq` | 从已解决工单生成 FAQ |
| POST | `/faqs` | 手动创建 FAQ |

## Token plan / 成本控制

1. 分类前先用 RAG 召回 top-k 知识片段，而不是把完整知识库传给模型。
2. 分类输出使用结构化 JSON，减少无效文本生成。
3. 简单本地演示可以开启 `MOCK_LLM=1`，完全不消耗 API token。
4. 高风险工单不强行自动回复，而是提取信息后转人工，降低错误回复成本。

## 适合写进申请表的成果描述

我搭建了一个客服工单自动分流 Agent，用于解决客服团队重复咨询多、人工分流慢、问题信息不完整和知识库难沉淀的问题。用户提交工单后，系统会先通过 RAG 从 FAQ、账单政策和 Bug 处理规范中召回相关知识片段，再由分类 Agent 判断问题类型、优先级、置信度和负责团队。对于高置信度的常见问题，回复 Agent 会自动生成带知识库依据的客服回复；对于低置信度、P0/P1、支付异常、疑似 Bug 或安全风险问题，升级判断 Agent 会自动提取缺失字段、复现步骤、用户环境和影响范围，并转交对应人工团队。项目包含长链推理和多 Agent 协作，形成了「理解问题 → 检索知识 → 分类分流 → 生成回复 → 人工升级 → FAQ 沉淀」的完整闭环。为了控制 token 成本，我没有把完整知识库传给模型，而是只召回 top-k 相关片段，并支持 MOCK 模式进行本地演示。

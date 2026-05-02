from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from .config import settings
from .schemas import IncomingTicket, ReplyResult, RetrievedChunk, TriageResult

TRIAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "category": {
            "type": "string",
            "enum": [
                "account_login",
                "billing_payment",
                "bug_report",
                "how_to",
                "feature_request",
                "complaint",
                "security_risk",
                "other",
            ],
        },
        "priority": {"type": "string", "enum": ["P0", "P1", "P2", "P3"]},
        "assigned_team": {
            "type": "string",
            "enum": [
                "tech_support",
                "billing",
                "engineering",
                "product",
                "customer_success",
                "security",
                "manual_review",
            ],
        },
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "should_auto_reply": {"type": "boolean"},
        "missing_fields": {"type": "array", "items": {"type": "string"}},
        "extracted_facts": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
        "rationale": {"type": "string"},
    },
    "required": [
        "category",
        "priority",
        "assigned_team",
        "confidence",
        "should_auto_reply",
        "missing_fields",
        "extracted_facts",
        "rationale",
    ],
}

REPLY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "reply": {"type": "string"},
        "tone": {"type": "string", "enum": ["friendly", "apologetic", "formal"]},
        "kb_refs": {"type": "array", "items": {"type": "string"}},
        "needs_human_review": {"type": "boolean"},
    },
    "required": ["reply", "tone", "kb_refs", "needs_human_review"],
}


def _context_block(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "没有命中的知识库片段。"
    lines: list[str] = []
    for i, c in enumerate(chunks, start=1):
        lines.append(
            f"[KB{i}] doc_id={c.doc_id}; title={c.title}; score={c.score}; source={c.source}\n{c.content}"
        )
    return "\n\n".join(lines)


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end >= start:
        text = text[start : end + 1]
    return json.loads(text)


class SupportAgent:
    def __init__(self) -> None:
        self.client = None
        if settings.openai_api_key and not settings.mock_llm:
            self.client = OpenAI(api_key=settings.openai_api_key)

    def triage(self, ticket: IncomingTicket, chunks: list[RetrievedChunk]) -> TriageResult:
        if self.client is None:
            return self._mock_triage(ticket, chunks)

        prompt = f"""
你是客服工单分流 Agent。请根据用户工单和知识库片段，输出严格 JSON。

目标：
1. 判断工单 category、priority、assigned_team。
2. 判断是否可以自动回复。
3. 提取人工处理需要的关键信息。
4. 如果证据不足，降低 confidence 并 should_auto_reply=false。

优先级定义：
- P0：安全、资金大量损失、服务完全不可用、大面积故障。
- P1：付费客户关键流程阻塞、疑似严重 Bug、支付异常。
- P2：普通账号、使用问题、单个用户可绕过的问题。
- P3：功能咨询、建议、低影响问题。

自动回复规则：
- 只有当 confidence >= {settings.auto_reply_threshold} 且不是 P0/P1 且不是 security_risk 时，才建议自动回复。
- 需要排查日志、退款、权限变更、隐私安全、工程修复时，应升级人工。

用户工单：
姓名：{ticket.user_name}
邮箱：{ticket.email or "未提供"}
渠道：{ticket.channel.value}
主题：{ticket.subject}
正文：{ticket.body}
套餐：{ticket.user_plan or "未提供"}
模块：{ticket.product_area or "未提供"}
metadata：{json.dumps(ticket.metadata, ensure_ascii=False)}

知识库片段：
{_context_block(chunks)}
""".strip()

        data = self._call_json_model(prompt, TRIAGE_SCHEMA, "support_triage")
        result = TriageResult.model_validate(data)
        if result.confidence < settings.auto_reply_threshold or result.priority in {"P0", "P1"}:
            result.should_auto_reply = False
        return result

    def generate_reply(
        self,
        ticket: IncomingTicket,
        triage: TriageResult,
        chunks: list[RetrievedChunk],
    ) -> ReplyResult:
        if self.client is None:
            return self._mock_reply(ticket, triage, chunks)

        prompt = f"""
你是客服回复 Agent。请根据工单、分流结果和知识库片段，生成严格 JSON。

要求：
1. 如果 should_auto_reply=true：回复必须包含可执行步骤、礼貌语气、必要的限制说明。
2. 如果 should_auto_reply=false：不要假装已经解决；应说明已转人工，并列出还需要用户补充的信息。
3. 不要编造知识库没有支持的政策、退款承诺、赔偿承诺或技术结论。
4. kb_refs 填引用过的 doc_id。

工单：
主题：{ticket.subject}
正文：{ticket.body}

分流结果：
{triage.model_dump_json(indent=2)}

知识库片段：
{_context_block(chunks)}
""".strip()
        data = self._call_json_model(prompt, REPLY_SCHEMA, "support_reply")
        return ReplyResult.model_validate(data)

    def create_faq_from_ticket(self, subject: str, body: str, reply: str) -> dict[str, str]:
        if self.client is None:
            return {
                "question": subject,
                "answer": reply[:1200],
            }

        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "question": {"type": "string"},
                "answer": {"type": "string"},
            },
            "required": ["question", "answer"],
        }
        prompt = f"""
请把以下已解决工单沉淀成一条 FAQ。要求：
- question 要像真实用户会问的问题。
- answer 要简洁、可执行，不超过 300 字。
- 不要包含用户姓名、邮箱等隐私信息。

工单主题：{subject}
工单正文：{body}
客服回复：{reply}
""".strip()
        data = self._call_json_model(prompt, schema, "faq_item")
        return {"question": str(data["question"]), "answer": str(data["answer"])}

    def _call_json_model(self, prompt: str, schema: dict[str, Any], name: str) -> dict[str, Any]:
        assert self.client is not None
        try:
            response = self.client.responses.create(
                model=settings.llm_model,
                instructions="你是一个严谨的企业客服 Agent，只输出符合 schema 的 JSON。",
                input=prompt,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": name,
                        "strict": True,
                        "schema": schema,
                    }
                },
            )
            return _extract_json(response.output_text)
        except Exception as e:
            # 兼容某些旧 SDK 或模型不支持严格结构化输出的情况：退回 JSON-only prompt。
            fallback = self.client.responses.create(
                model=settings.llm_model,
                instructions=(
                    "你是一个严谨的企业客服 Agent。只输出 JSON，不要输出 Markdown。"
                    f"JSON schema: {json.dumps(schema, ensure_ascii=False)}"
                ),
                input=prompt,
            )
            try:
                return _extract_json(fallback.output_text)
            except Exception as parse_error:
                raise RuntimeError(
                    f"模型没有返回可解析 JSON。原始错误：{e}; 解析错误：{parse_error}; 输出：{fallback.output_text[:500]}"
                )

    def _mock_triage(self, ticket: IncomingTicket, chunks: list[RetrievedChunk]) -> TriageResult:
        text = f"{ticket.subject} {ticket.body}".lower()
        category = "other"
        team = "customer_success"
        priority = "P3"
        missing: list[str] = []

        if any(k in text for k in ["登录", "验证码", "密码", "login", "password"]):
            category, team, priority = "account_login", "tech_support", "P2"
            if not ticket.email:
                missing.append("账号邮箱")
        if any(k in text for k in ["付款", "支付", "扣款", "发票", "退款", "账单", "billing", "invoice"]):
            category, team, priority = "billing_payment", "billing", "P1"
            missing.append("订单号或支付流水号")
        if any(k in text for k in ["报错", "bug", "崩溃", "无法使用", "500", "error"]):
            category, team, priority = "bug_report", "engineering", "P1"
            missing.extend(["复现步骤", "浏览器/设备环境", "报错截图或日志"])
        if any(k in text for k in ["建议", "希望", "能不能", "feature"]):
            category, team, priority = "feature_request", "product", "P3"
        if any(k in text for k in ["泄露", "盗号", "安全", "security"]):
            category, team, priority = "security_risk", "security", "P0"

        confidence = 0.8 if chunks else 0.62
        should_auto = confidence >= settings.auto_reply_threshold and priority not in {"P0", "P1"}
        return TriageResult(
            category=category,  # type: ignore[arg-type]
            priority=priority,  # type: ignore[arg-type]
            assigned_team=team,  # type: ignore[arg-type]
            confidence=confidence,
            should_auto_reply=should_auto,
            missing_fields=sorted(set(missing)),
            extracted_facts={"subject": ticket.subject, "channel": ticket.channel.value},
            rationale="本地演示模式：根据关键词和知识库命中情况完成分流。",
        )

    def _mock_reply(
        self,
        ticket: IncomingTicket,
        triage: TriageResult,
        chunks: list[RetrievedChunk],
    ) -> ReplyResult:
        refs = [c.doc_id for c in chunks]
        if triage.should_auto_reply:
            kb_hint = "\n\n我参考到的帮助信息：\n" + "\n".join(
                f"- {c.title}: {c.content[:120]}..." for c in chunks[:2]
            ) if chunks else ""
            reply = (
                f"您好，{ticket.user_name}，感谢反馈。针对“{ticket.subject}”，您可以先按以下步骤处理：\n"
                "1. 确认账号邮箱是否正确，检查垃圾邮件箱。\n"
                "2. 重新发送验证码，并确保验证码在有效期内使用。\n"
                "3. 如仍失败，请补充账号邮箱、截图和发生时间，我们会继续排查。"
                f"{kb_hint}"
            )
            return ReplyResult(reply=reply, tone="friendly", kb_refs=refs, needs_human_review=False)

        missing = "、".join(triage.missing_fields) if triage.missing_fields else "相关截图、发生时间和账号信息"
        reply = (
            f"您好，{ticket.user_name}，我们已经收到您的反馈。这个问题需要进一步人工排查，"
            f"我已将工单升级给 {triage.assigned_team} 团队。为了加快处理，请您补充：{missing}。"
        )
        return ReplyResult(reply=reply, tone="apologetic", kb_refs=refs, needs_human_review=True)

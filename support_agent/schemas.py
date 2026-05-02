from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class Channel(str, Enum):
    web = "web"
    email = "email"
    app = "app"
    wechat = "wechat"
    other = "other"


class IncomingTicket(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=80)
    email: EmailStr | None = None
    channel: Channel = Channel.web
    subject: str = Field(..., min_length=1, max_length=200)
    body: str = Field(..., min_length=1, max_length=5000)
    user_plan: str | None = Field(None, description="例如 free/pro/enterprise")
    product_area: str | None = Field(None, description="用户自己选择的模块，可为空")
    metadata: dict[str, Any] = Field(default_factory=dict)


Category = Literal[
    "account_login",
    "billing_payment",
    "bug_report",
    "how_to",
    "feature_request",
    "complaint",
    "security_risk",
    "other",
]

Priority = Literal["P0", "P1", "P2", "P3"]
Team = Literal[
    "tech_support",
    "billing",
    "engineering",
    "product",
    "customer_success",
    "security",
    "manual_review",
]


class RetrievedChunk(BaseModel):
    doc_id: str
    title: str
    content: str
    score: float
    source: str = "local_kb"


class TriageResult(BaseModel):
    category: Category
    priority: Priority
    assigned_team: Team
    confidence: float = Field(..., ge=0, le=1)
    should_auto_reply: bool
    missing_fields: list[str] = Field(default_factory=list)
    extracted_facts: dict[str, str] = Field(default_factory=dict)
    rationale: str


class ReplyResult(BaseModel):
    reply: str
    tone: Literal["friendly", "apologetic", "formal"] = "friendly"
    kb_refs: list[str] = Field(default_factory=list)
    needs_human_review: bool = False


class TicketRecord(BaseModel):
    id: int
    user_name: str
    email: str | None = None
    channel: str
    subject: str
    body: str
    category: str
    priority: str
    assigned_team: str
    confidence: float
    status: Literal["auto_replied", "escalated", "resolved"]
    reply: str
    rationale: str
    kb_refs: list[str] = Field(default_factory=list)
    created_at: datetime

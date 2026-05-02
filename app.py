from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from support_agent.config import settings
from support_agent.llm import SupportAgent
from support_agent.rag import VectorStore
from support_agent.schemas import IncomingTicket, TicketRecord
from support_agent.storage import (
    create_faq,
    create_ticket_record,
    get_ticket,
    init_db,
    list_tickets,
    mark_resolved,
)

app = FastAPI(title="客服工单自动分流 Agent", version="1.0.0")
agent = SupportAgent()
store = VectorStore()


class TicketResponse(BaseModel):
    ticket: TicketRecord
    debug: dict = Field(default_factory=dict)


class ManualFAQRequest(BaseModel):
    question: str
    answer: str


@app.on_event("startup")
def startup() -> None:
    init_db()
    # 如果 index 不存在，首次启动时自动建立。生产环境建议放到独立任务中。
    store.load()


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "mock_llm": settings.mock_llm or not bool(settings.openai_api_key),
        "llm_model": settings.llm_model,
        "embed_model": settings.embed_model,
        "auto_reply_threshold": settings.auto_reply_threshold,
    }


@app.post("/knowledge/ingest")
def rebuild_knowledge_index() -> dict:
    count = store.build()
    return {"indexed_chunks": count}


@app.post("/tickets", response_model=TicketResponse)
def create_ticket(ticket: IncomingTicket) -> TicketResponse:
    query = f"{ticket.subject}\n{ticket.body}"
    chunks = store.search(query)
    triage = agent.triage(ticket, chunks)
    reply = agent.generate_reply(ticket, triage, chunks)
    record = create_ticket_record(ticket, triage, reply)
    return TicketResponse(
        ticket=record,
        debug={
            "retrieved_chunks": [c.model_dump() for c in chunks],
            "triage": triage.model_dump(),
        },
    )


@app.get("/tickets", response_model=list[TicketRecord])
def tickets(limit: int = 50) -> list[TicketRecord]:
    return list_tickets(limit=limit)


@app.get("/tickets/{ticket_id}", response_model=TicketRecord)
def ticket_detail(ticket_id: int) -> TicketRecord:
    record = get_ticket(ticket_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return record


@app.post("/tickets/{ticket_id}/resolve", response_model=TicketRecord)
def resolve_ticket(ticket_id: int) -> TicketRecord:
    record = mark_resolved(ticket_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return record


@app.post("/tickets/{ticket_id}/faq")
def create_faq_from_ticket(ticket_id: int) -> dict:
    record = get_ticket(ticket_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    item = agent.create_faq_from_ticket(record.subject, record.body, record.reply)
    return create_faq(item["question"], item["answer"], source_ticket_id=ticket_id)


@app.post("/faqs")
def create_manual_faq(req: ManualFAQRequest) -> dict:
    return create_faq(req.question, req.answer)

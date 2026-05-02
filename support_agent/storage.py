from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import DB_PATH
from .schemas import IncomingTicket, ReplyResult, TicketRecord, TriageResult


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_name TEXT NOT NULL,
                email TEXT,
                channel TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                assigned_team TEXT NOT NULL,
                confidence REAL NOT NULL,
                status TEXT NOT NULL,
                reply TEXT NOT NULL,
                rationale TEXT NOT NULL,
                kb_refs TEXT NOT NULL,
                raw_triage TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS faqs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                source_ticket_id INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _row_to_ticket(row: sqlite3.Row) -> TicketRecord:
    return TicketRecord(
        id=row["id"],
        user_name=row["user_name"],
        email=row["email"],
        channel=row["channel"],
        subject=row["subject"],
        body=row["body"],
        category=row["category"],
        priority=row["priority"],
        assigned_team=row["assigned_team"],
        confidence=row["confidence"],
        status=row["status"],
        reply=row["reply"],
        rationale=row["rationale"],
        kb_refs=json.loads(row["kb_refs"] or "[]"),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def create_ticket_record(
    incoming: IncomingTicket,
    triage: TriageResult,
    reply: ReplyResult,
) -> TicketRecord:
    init_db()
    status = "auto_replied" if triage.should_auto_reply and not reply.needs_human_review else "escalated"
    now = datetime.now(timezone.utc).isoformat()

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO tickets (
                user_name, email, channel, subject, body,
                category, priority, assigned_team, confidence, status,
                reply, rationale, kb_refs, raw_triage, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incoming.user_name,
                incoming.email,
                incoming.channel.value,
                incoming.subject,
                incoming.body,
                triage.category,
                triage.priority,
                triage.assigned_team,
                triage.confidence,
                status,
                reply.reply,
                triage.rationale,
                json.dumps(reply.kb_refs, ensure_ascii=False),
                triage.model_dump_json(),
                now,
            ),
        )
        conn.commit()
        ticket_id = int(cur.lastrowid)

    record = get_ticket(ticket_id)
    if record is None:
        raise RuntimeError("Ticket was inserted but could not be read back")
    return record


def get_ticket(ticket_id: int) -> TicketRecord | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return _row_to_ticket(row) if row else None


def list_tickets(limit: int = 50) -> list[TicketRecord]:
    init_db()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM tickets ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_row_to_ticket(row) for row in rows]


def mark_resolved(ticket_id: int) -> TicketRecord | None:
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE tickets SET status = 'resolved' WHERE id = ?", (ticket_id,))
        conn.commit()
    return get_ticket(ticket_id)


def create_faq(question: str, answer: str, source_ticket_id: int | None = None) -> dict:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO faqs (question, answer, source_ticket_id, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (question, answer, source_ticket_id, now),
        )
        conn.commit()
        faq_id = int(cur.lastrowid)
    return {
        "id": faq_id,
        "question": question,
        "answer": answer,
        "source_ticket_id": source_ticket_id,
        "created_at": now,
    }

"""Smart Trigger — Automated AI Workflow for incoming customer ticket messages.

Detects incoming customer messages (new tickets or follow-up customer replies),
runs Sentiment Analysis via the existing Google Gemini service, and flags tickets
when negative (Angry) sentiment is detected.

Design guarantees:
- Strictly backend-only; never exposes Gemini credentials.
- Never automatically sends replies to customers.
- Never raises exceptions that interrupt normal ticket creation or messaging.
- Deduplicates execution per (ticket_id, comment_id, message_hash) so the same
  message is never analyzed or triggered twice.
- Enforces company_id scoping on all ticket updates and audit logs.
"""

from __future__ import annotations

import sqlite3
from flask import current_app

from deskora.ai.sentiment import (
    VALID_SENTIMENTS,
    SentimentServiceError,
    analyze_message_sentiment,
    build_ticket_analysis_text,
    compute_message_hash,
)

EVENT_TICKET_CREATED = "ticket_created"
EVENT_CUSTOMER_MESSAGE = "customer_message"
VALID_EVENT_TYPES = (EVENT_TICKET_CREATED, EVENT_CUSTOMER_MESSAGE)

ANGRY_FLAG_REASON = "Angry customer sentiment detected by Smart Trigger"


def _already_processed(
    db: sqlite3.Connection,
    ticket_id: int,
    comment_id: int | None,
    message_hash: str,
) -> sqlite3.Row | None:
    """Return an existing completed trigger event for this exact message.

    - For customer follow-up messages (comment_id is set): deduplicate by
      (ticket_id, comment_id) so the same message is never processed twice,
      while a genuinely new follow-up message sent later can still re-flag
      the ticket even if the customer repeats similar wording after a flag
      was cleared.
    - For initial ticket creation (comment_id is None): deduplicate by
      (ticket_id, comment_id IS NULL, message_hash).
    """
    if comment_id is not None:
        return db.execute(
            """
            SELECT id, sentiment, action_taken, status, created_at
            FROM smart_trigger_events
            WHERE ticket_id = ? AND comment_id = ? AND status = 'completed'
            ORDER BY id DESC
            LIMIT 1
            """,
            (ticket_id, comment_id),
        ).fetchone()

    return db.execute(
        """
        SELECT id, sentiment, action_taken, status, created_at
        FROM smart_trigger_events
        WHERE ticket_id = ? AND comment_id IS NULL AND message_hash = ? AND status = 'completed'
        ORDER BY id DESC
        LIMIT 1
        """,
        (ticket_id, message_hash),
    ).fetchone()


def _record_event(
    db: sqlite3.Connection,
    *,
    ticket_id: int,
    comment_id: int | None,
    event_type: str,
    message_hash: str,
    company_id: str,
    sentiment: str | None = None,
    action_taken: str = "none",
    status: str = "completed",
    error_code: str | None = None,
) -> None:
    """Record a trigger execution outcome for auditability and deduplication."""
    db.execute(
        """
        INSERT INTO smart_trigger_events (
            ticket_id, comment_id, event_type, message_hash,
            sentiment, action_taken, status, error_code, company_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticket_id,
            comment_id,
            event_type,
            message_hash,
            sentiment,
            action_taken,
            status,
            error_code,
            company_id,
        ),
    )


def run_smart_trigger(
    db: sqlite3.Connection,
    *,
    ticket_id: int,
    message_text: str,
    event_type: str = EVENT_CUSTOMER_MESSAGE,
    comment_id: int | None = None,
) -> dict:
    """Execute the Smart Trigger workflow for an incoming customer message.

    Never raises to the caller — any AI, timeout, or database error is caught so
    ticket creation and customer messaging always succeed.
    """
    if event_type not in VALID_EVENT_TYPES:
        event_type = EVENT_CUSTOMER_MESSAGE

    cleaned = (message_text or "").strip()
    if not cleaned:
        return {"executed": False, "skipped": True, "reason": "empty_message", "flagged": False}

    try:
        ticket = db.execute(
            """
            SELECT id, subject, description, company_id, sentiment, sentiment_text_hash, is_flagged
            FROM tickets
            WHERE id = ?
            """,
            (ticket_id,),
        ).fetchone()
    except sqlite3.Error:
        if current_app:
            current_app.logger.error("Smart trigger failed to load ticket_id=%s", ticket_id)
        return {"executed": False, "skipped": False, "reason": "db_error", "flagged": False}

    if ticket is None:
        return {"executed": False, "skipped": True, "reason": "ticket_not_found", "flagged": False}

    company_id = ticket["company_id"] or "deskora"
    message_hash = compute_message_hash(cleaned)

    # Deduplication guard: never re-run the trigger for the same message.
    try:
        existing = _already_processed(db, ticket_id, comment_id, message_hash)
    except sqlite3.Error:
        existing = None

    if existing is not None:
        return {
            "executed": False,
            "skipped": True,
            "reason": "duplicate",
            "sentiment": existing["sentiment"],
            "flagged": existing["action_taken"] == "flagged",
        }

    # For initial ticket creation, reuse existing sentiment if text hash already matches.
    if (
        event_type == EVENT_TICKET_CREATED
        and ticket["sentiment"] in VALID_SENTIMENTS
        and ticket["sentiment_text_hash"] == message_hash
    ):
        sentiment = ticket["sentiment"]
    else:
        try:
            result = analyze_message_sentiment(cleaned)
            sentiment = result["sentiment"]
        except SentimentServiceError as exc:
            try:
                _record_event(
                    db,
                    ticket_id=ticket_id,
                    comment_id=comment_id,
                    event_type=event_type,
                    message_hash=message_hash,
                    company_id=company_id,
                    status="failed",
                    error_code=exc.code,
                )
                db.commit()
            except sqlite3.Error:
                pass
            if current_app:
                current_app.logger.warning(
                    "Smart trigger skipped/failed for ticket_id=%s (code=%s)",
                    ticket_id,
                    exc.code,
                )
            return {
                "executed": False,
                "skipped": False,
                "reason": exc.code,
                "flagged": False,
            }
        except Exception:
            try:
                _record_event(
                    db,
                    ticket_id=ticket_id,
                    comment_id=comment_id,
                    event_type=event_type,
                    message_hash=message_hash,
                    company_id=company_id,
                    status="failed",
                    error_code="unexpected_error",
                )
                db.commit()
            except sqlite3.Error:
                pass
            if current_app:
                current_app.logger.error("Unexpected Smart Trigger error for ticket_id=%s", ticket_id)
            return {
                "executed": False,
                "skipped": False,
                "reason": "unexpected_error",
                "flagged": False,
            }

    flagged = sentiment == "Angry"
    action_taken = "flagged" if flagged else "classified"

    # Compute the ticket's combined text hash so manual sentiment caching stays consistent
    # for initial ticket creation, while customer follow-up messages update latest sentiment too.
    stored_hash = (
        compute_message_hash(build_ticket_analysis_text(ticket["subject"], ticket["description"]))
        if event_type == EVENT_TICKET_CREATED
        else message_hash
    )

    try:
        if flagged:
            db.execute(
                """
                UPDATE tickets
                SET sentiment = ?,
                    sentiment_analyzed_at = datetime('now'),
                    sentiment_text_hash = ?,
                    is_flagged = 1,
                    flag_reason = ?,
                    flagged_at = datetime('now')
                WHERE id = ? AND company_id = ?
                """,
                (sentiment, stored_hash, ANGRY_FLAG_REASON, ticket_id, company_id),
            )
        else:
            db.execute(
                """
                UPDATE tickets
                SET sentiment = ?,
                    sentiment_analyzed_at = datetime('now'),
                    sentiment_text_hash = ?
                WHERE id = ? AND company_id = ?
                """,
                (sentiment, stored_hash, ticket_id, company_id),
            )

        _record_event(
            db,
            ticket_id=ticket_id,
            comment_id=comment_id,
            event_type=event_type,
            message_hash=message_hash,
            company_id=company_id,
            sentiment=sentiment,
            action_taken=action_taken,
            status="completed",
        )
        db.commit()
    except sqlite3.Error:
        if current_app:
            current_app.logger.error("Smart trigger failed to persist result for ticket_id=%s", ticket_id)
        return {
            "executed": False,
            "skipped": False,
            "reason": "db_write_error",
            "flagged": False,
        }

    return {
        "executed": True,
        "skipped": False,
        "sentiment": sentiment,
        "flagged": flagged,
        "action_taken": action_taken,
    }


def get_ticket_trigger_events(db: sqlite3.Connection, ticket_id: int, company_id: str) -> list:
    """Return Smart Trigger history for a ticket, strictly scoped to company_id."""
    return db.execute(
        """
        SELECT id, ticket_id, comment_id, event_type, sentiment, action_taken, status, error_code, created_at
        FROM smart_trigger_events
        WHERE ticket_id = ? AND company_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 10
        """,
        (ticket_id, company_id),
    ).fetchall()

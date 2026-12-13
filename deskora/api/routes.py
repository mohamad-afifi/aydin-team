from collections import defaultdict
import json
import time

from flask import Blueprint, current_app, g, jsonify, request
from deskora.ai.action_checklist import (
    ActionChecklistServiceError,
    generate_action_checklist,
)
from deskora.ai.autocategory import (
    VALID_AUTOCATEGORIES,
    AutoCategoryServiceError,
    classify_ticket_category,
)
from deskora.ai.draft_reply import (
    DraftReplyServiceError,
    generate_ticket_draft_reply,
)
from deskora.ai.sentiment import (
    VALID_SENTIMENTS,
    SentimentServiceError,
    analyze_message_sentiment,
    build_ticket_analysis_text,
    compute_message_hash,
)
from deskora.ai.smart_trigger import (
    EVENT_CUSTOMER_MESSAGE,
    EVENT_TICKET_CREATED,
    get_ticket_trigger_events,
    run_smart_trigger,
)
from deskora.ai.summary import (
    SummaryServiceError,
    build_ticket_summary_context,
    compute_summary_hash,
    parse_stored_key_points,
    summarize_text,
)
from deskora.ai.translate import (
    TranslationServiceError,
    translate_customer_message,
    translate_reply_for_customer,
)
from deskora.database import (
    generate_order_code,
    generate_ticket_code,
    get_db,
    get_public_ticket_comments,
    get_ticket_checklist_items,
    replace_ticket_checklist_items,
)

api_bp = Blueprint("api", __name__)

VALID_PRIORITIES = {"low", "medium", "high", "urgent"}
VALID_CATEGORIES = {"Technical", "Billing", "Delivery", "Account", "Other"}
_SENTIMENT_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_AUTOCATEGORY_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_TRANSLATE_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_DRAFT_REPLY_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_SUMMARY_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_ACTION_CHECKLIST_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)


def _check_rate_limit(log: dict[int, list[float]], config_key: str, user_id: int) -> bool:
    """Return True if the staff user is within the per-minute AI request limit."""
    limit = int(current_app.config.get(config_key, 20) or 0)
    if limit <= 0:
        return True
    now = time.monotonic()
    window_start = now - 60.0
    timestamps = [ts for ts in log[user_id] if ts >= window_start]
    if len(timestamps) >= limit:
        log[user_id] = timestamps
        return False
    timestamps.append(now)
    log[user_id] = timestamps
    return True


def _check_sentiment_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute sentiment request limit."""
    return _check_rate_limit(_SENTIMENT_REQUEST_LOG, "SENTIMENT_RATE_LIMIT_PER_MIN", user_id)


def _check_autocategory_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute auto-category request limit."""
    return _check_rate_limit(_AUTOCATEGORY_REQUEST_LOG, "AUTOCATEGORY_RATE_LIMIT_PER_MIN", user_id)


def _check_translate_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute translation request limit."""
    return _check_rate_limit(_TRANSLATE_REQUEST_LOG, "TRANSLATE_RATE_LIMIT_PER_MIN", user_id)


def _check_draft_reply_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute draft reply request limit."""
    return _check_rate_limit(_DRAFT_REPLY_REQUEST_LOG, "DRAFT_REPLY_RATE_LIMIT_PER_MIN", user_id)


def _check_summary_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute summary request limit."""
    return _check_rate_limit(_SUMMARY_REQUEST_LOG, "SUMMARY_RATE_LIMIT_PER_MIN", user_id)


def _check_action_checklist_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute action checklist request limit."""
    return _check_rate_limit(_ACTION_CHECKLIST_REQUEST_LOG, "ACTION_CHECKLIST_RATE_LIMIT_PER_MIN", user_id)


def _row_to_dict(row):
    return dict(row) if row is not None else None


@api_bp.route("/health", methods=["GET"])
def health():
    db = get_db()
    db.execute("SELECT 1").fetchone()
    return jsonify(
        {
            "status": "ok",
            "service": current_app.config["APP_NAME"],
            "version": current_app.config["APP_VERSION"],
        }
    )


@api_bp.route("/stats", methods=["GET"])
def stats():
    db = get_db()
    return jsonify(
        {
            "orders": {
                "total": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
                "pending": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'pending'").fetchone()[0],
                "processing": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'processing'").fetchone()[0],
                "completed": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'completed'").fetchone()[0],
            },
            "tickets": {
                "total": db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
                "open": db.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0],
                "in_progress": db.execute("SELECT COUNT(*) FROM tickets WHERE status = 'in_progress'").fetchone()[0],
                "resolved": db.execute(
                    "SELECT COUNT(*) FROM tickets WHERE status IN ('resolved', 'closed')"
                ).fetchone()[0],
            },
            "faqs": db.execute("SELECT COUNT(*) FROM faqs WHERE is_published = 1").fetchone()[0],
        }
    )


@api_bp.route("/orders", methods=["GET", "POST"])
def orders_collection():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        customer_name = str(data.get("customer_name", "")).strip()
        customer_email = str(data.get("customer_email", "")).strip().lower()
        customer_phone = str(data.get("customer_phone", "")).strip()
        service_item = str(data.get("service_item", "")).strip()
        details = str(data.get("details", "")).strip()
        priority = str(data.get("priority", "medium")).strip().lower()

        try:
            quantity = int(data.get("quantity", 1))
            if quantity < 1:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "quantity must be a positive integer"}), 400

        if not customer_name or not customer_email or "@" not in customer_email or not service_item:
            return jsonify({"error": "customer_name, valid customer_email, and service_item are required"}), 400

        if priority not in VALID_PRIORITIES:
            priority = "medium"

        order_code = generate_order_code(db)
        cursor = db.execute(
            """
            INSERT INTO orders (
                order_code, customer_id, customer_name, customer_email, customer_phone,
                service_item, quantity, details, priority, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                order_code,
                g.user["id"] if g.get("user") else None,
                customer_name,
                customer_email,
                customer_phone,
                service_item,
                quantity,
                details,
                priority,
            ),
        )
        db.commit()
        created = db.execute("SELECT * FROM orders WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return jsonify({"order": _row_to_dict(created)}), 201

    # GET requires staff role to list all customer orders
    if not g.get("user") or g.user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff authentication required"}), 403

    rows = db.execute("SELECT * FROM orders ORDER BY created_at DESC, id DESC").fetchall()
    return jsonify({"orders": [_row_to_dict(r) for r in rows]})


@api_bp.route("/tickets", methods=["GET", "POST"])
def tickets_collection():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        customer_name = str(data.get("customer_name", "")).strip()
        customer_email = str(data.get("customer_email", "")).strip().lower()
        order_code = str(data.get("order_code", "")).strip().upper()
        category = str(data.get("category", "Technical")).strip()
        priority = str(data.get("priority", "medium")).strip().lower()
        subject = str(data.get("subject", "")).strip()
        description = str(data.get("description", "")).strip()

        if not customer_name or not customer_email or "@" not in customer_email or not subject or not description:
            return (
                jsonify({"error": "customer_name, valid customer_email, subject, and description are required"}),
                400,
            )

        if category not in VALID_CATEGORIES:
            category = "Other"
        if priority not in VALID_PRIORITIES:
            priority = "medium"

        ticket_code = generate_ticket_code(db)
        cursor = db.execute(
            """
            INSERT INTO tickets (
                ticket_code, customer_id, customer_name, customer_email, order_code,
                category, priority, status, subject, description
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                ticket_code,
                g.user["id"] if g.get("user") else None,
                customer_name,
                customer_email,
                order_code,
                category,
                priority,
                subject,
                description,
            ),
        )
        db.commit()
        ticket_id = cursor.lastrowid

        # Smart Trigger: analyze incoming ticket message automatically without blocking creation.
        run_smart_trigger(
            db,
            ticket_id=ticket_id,
            message_text=build_ticket_analysis_text(subject, description),
            event_type=EVENT_TICKET_CREATED,
        )

        created = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        ticket_dict = _row_to_dict(created)
        is_staff = bool(g.get("user") and g.user["role"] in ("agent", "admin"))
        if not is_staff and ticket_dict is not None:
            for private_key in (
                "sentiment",
                "sentiment_analyzed_at",
                "sentiment_text_hash",
                "ai_summary",
                "ai_summary_key_points",
                "ai_summary_updated_at",
                "ai_summary_text_hash",
                "is_flagged",
                "flag_reason",
                "flagged_at",
            ):
                ticket_dict.pop(private_key, None)
        return jsonify({"ticket": ticket_dict}), 201

    if not g.get("user") or g.user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff authentication required"}), 403

    rows = db.execute("SELECT * FROM tickets ORDER BY created_at DESC, id DESC").fetchall()
    return jsonify({"tickets": [_row_to_dict(r) for r in rows]})


@api_bp.route("/faqs", methods=["GET"])
def faqs_collection():
    db = get_db()
    rows = db.execute(
        "SELECT id, question, answer, category, updated_at FROM faqs WHERE is_published = 1 ORDER BY id ASC"
    ).fetchall()
    return jsonify({"faqs": [_row_to_dict(r) for r in rows]})


@api_bp.route("/sentiment/analyze", methods=["POST"])
def analyze_sentiment():
    """Analyze customer message sentiment via Google Gemini (staff-only backend endpoint)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_sentiment_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many sentiment analysis requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    ticket_id_raw = data.get("ticket_id")
    force = bool(data.get("force", False))

    if ticket_id_raw is not None:
        try:
            ticket_id = int(ticket_id_raw)
            if ticket_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid ticket_id.", "code": "invalid_input"}), 400

        db = get_db()
        ticket = db.execute(
            """
            SELECT id, subject, description, company_id, sentiment, sentiment_analyzed_at, sentiment_text_hash
            FROM tickets
            WHERE id = ?
            """,
            (ticket_id,),
        ).fetchone()
        if ticket is None:
            return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
        if ticket["company_id"] != user["company_id"]:
            return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

        message_text = build_ticket_analysis_text(ticket["subject"], ticket["description"])
        if not message_text:
            return jsonify({"error": "Customer message cannot be empty.", "code": "empty_message"}), 400

        text_hash = compute_message_hash(message_text)
        if (
            not force
            and ticket["sentiment"] in VALID_SENTIMENTS
            and ticket["sentiment_text_hash"] == text_hash
        ):
            return jsonify(
                {
                    "sentiment": ticket["sentiment"],
                    "cached": True,
                    "analyzed_at": ticket["sentiment_analyzed_at"],
                    "ticket_id": ticket["id"],
                }
            )

        try:
            result = analyze_message_sentiment(message_text)
        except SentimentServiceError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
        except Exception:
            current_app.logger.error("Unexpected error during ticket sentiment analysis for ticket_id=%s", ticket_id)
            return (
                jsonify(
                    {
                        "error": "Unable to analyze sentiment right now. Please try again later.",
                        "code": "unexpected_error",
                    }
                ),
                500,
            )

        db.execute(
            """
            UPDATE tickets
            SET sentiment = ?, sentiment_analyzed_at = datetime('now'), sentiment_text_hash = ?
            WHERE id = ? AND company_id = ?
            """,
            (result["sentiment"], text_hash, ticket_id, user["company_id"]),
        )
        db.commit()
        updated = db.execute(
            "SELECT sentiment, sentiment_analyzed_at FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        return jsonify(
            {
                "sentiment": updated["sentiment"],
                "cached": False,
                "analyzed_at": updated["sentiment_analyzed_at"],
                "ticket_id": ticket_id,
            }
        )

    # Direct customer message analysis (staff-only)
    message = data.get("message", "")
    try:
        result = analyze_message_sentiment(message)
    except SentimentServiceError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.error("Unexpected error during direct sentiment analysis")
        return (
            jsonify(
                {
                    "error": "Unable to analyze sentiment right now. Please try again later.",
                    "code": "unexpected_error",
                }
            ),
            500,
        )

    return jsonify({"sentiment": result["sentiment"], "cached": False})


@api_bp.route("/autocategory/analyze", methods=["POST"])
def analyze_autocategory():
    """Classify a support ticket category via Google Gemini (staff-only backend endpoint)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_autocategory_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many auto-categorization requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    ticket_id_raw = data.get("ticket_id")
    force = bool(data.get("force", False))

    if ticket_id_raw is not None:
        try:
            ticket_id = int(ticket_id_raw)
            if ticket_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid ticket_id.", "code": "invalid_input"}), 400

        db = get_db()
        ticket = db.execute(
            """
            SELECT id, subject, description, company_id,
                   ai_category, ai_category_reason, ai_category_analyzed_at, ai_category_text_hash
            FROM tickets
            WHERE id = ?
            """,
            (ticket_id,),
        ).fetchone()
        if ticket is None:
            return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
        if ticket["company_id"] != user["company_id"]:
            return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

        message_text = build_ticket_analysis_text(ticket["subject"], ticket["description"])
        if not message_text:
            return jsonify({"error": "Ticket content cannot be empty.", "code": "empty_message"}), 400

        text_hash = compute_message_hash(message_text)
        if (
            not force
            and ticket["ai_category"] in VALID_AUTOCATEGORIES
            and ticket["ai_category_reason"]
            and ticket["ai_category_text_hash"] == text_hash
        ):
            return jsonify(
                {
                    "category": ticket["ai_category"],
                    "reason": ticket["ai_category_reason"],
                    "cached": True,
                    "analyzed_at": ticket["ai_category_analyzed_at"],
                    "ticket_id": ticket["id"],
                }
            )

        try:
            result = classify_ticket_category(message_text)
        except AutoCategoryServiceError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
        except Exception:
            current_app.logger.error("Unexpected error during ticket auto-categorization for ticket_id=%s", ticket_id)
            return (
                jsonify(
                    {
                        "error": "Unable to categorize ticket right now. Please try again later.",
                        "code": "unexpected_error",
                    }
                ),
                500,
            )

        db.execute(
            """
            UPDATE tickets
            SET ai_category = ?, ai_category_reason = ?, ai_category_analyzed_at = datetime('now'), ai_category_text_hash = ?
            WHERE id = ? AND company_id = ?
            """,
            (result["category"], result["reason"], text_hash, ticket_id, user["company_id"]),
        )
        db.commit()
        updated = db.execute(
            "SELECT ai_category, ai_category_reason, ai_category_analyzed_at FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        return jsonify(
            {
                "category": updated["ai_category"],
                "reason": updated["ai_category_reason"],
                "cached": False,
                "analyzed_at": updated["ai_category_analyzed_at"],
                "ticket_id": ticket_id,
            }
        )

    # Direct ticket text classification (staff-only)
    message = data.get("message", "")
    try:
        result = classify_ticket_category(message)
    except AutoCategoryServiceError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.error("Unexpected error during direct auto-categorization")
        return (
            jsonify(
                {
                    "error": "Unable to categorize ticket right now. Please try again later.",
                    "code": "unexpected_error",
                }
            ),
            500,
        )

    return jsonify({"category": result["category"], "reason": result["reason"], "cached": False})


@api_bp.route("/translate", methods=["POST"])
def translate_ticket_text():
    """Translate an agent's reply into the customer's language or translate a customer ticket (staff-only).

    Never posts or sends any reply automatically; a human agent always reviews and presses Send.
    """
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_translate_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many translation requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    ticket_id_raw = data.get("ticket_id")
    try:
        ticket_id = int(ticket_id_raw)
        if ticket_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "A valid ticket_id is required.", "code": "invalid_input"}), 400

    db = get_db()
    ticket = db.execute(
        """
        SELECT id, subject, description, company_id
        FROM tickets
        WHERE id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    mode = str(data.get("mode") or "reply").strip().lower()
    target_language = data.get("target_language")

    if mode == "reply":
        reply_text = data.get("reply_text", "")
        customer_text = build_ticket_analysis_text(ticket["subject"], ticket["description"])
        try:
            result = translate_reply_for_customer(
                customer_text=customer_text,
                reply_text=reply_text,
                target_language=target_language if target_language is not None else "auto",
            )
        except TranslationServiceError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
        except Exception:
            current_app.logger.error("Unexpected error during reply translation for ticket_id=%s", ticket_id)
            return (
                jsonify(
                    {
                        "error": "Unable to translate reply right now. Your text was kept—please try again later.",
                        "code": "unexpected_error",
                    }
                ),
                500,
            )

        return jsonify(
            {
                "mode": "reply",
                "ticket_id": ticket_id,
                "customer_language": result["customer_language"],
                "target_language": result["target_language"],
                "translated_text": result["translated_text"],
                "already_in_target_language": result["already_in_target_language"],
            }
        )

    if mode == "customer_message":
        try:
            result = translate_customer_message(
                subject=ticket["subject"],
                description=ticket["description"],
                target_language=target_language if target_language is not None else "English",
            )
        except TranslationServiceError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
        except Exception:
            current_app.logger.error("Unexpected error during customer message translation for ticket_id=%s", ticket_id)
            return (
                jsonify(
                    {
                        "error": "Unable to translate customer message right now. Please try again later.",
                        "code": "unexpected_error",
                    }
                ),
                500,
            )

        return jsonify(
            {
                "mode": "customer_message",
                "ticket_id": ticket_id,
                "source_language": result["source_language"],
                "target_language": result["target_language"],
                "translated_subject": result["translated_subject"],
                "translated_description": result["translated_description"],
                "already_in_target_language": result["already_in_target_language"],
            }
        )

    return jsonify({"error": "Invalid translation mode. Use 'reply' or 'customer_message'.", "code": "invalid_mode"}), 400


@api_bp.route("/tickets/<int:ticket_id>/messages", methods=["POST"])
def add_ticket_customer_message(ticket_id: int):
    """Receive a new customer message on an existing ticket and run the Smart Trigger workflow."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    body = str(data.get("message", "")).strip()
    if not body:
        return jsonify({"error": "Customer message cannot be empty.", "code": "empty_message"}), 400
    if len(body) > 4000:
        return jsonify({"error": "Message is too long (maximum 4000 characters).", "code": "message_too_long"}), 400

    db = get_db()
    ticket = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404

    is_staff = user["role"] in ("agent", "admin")
    if is_staff:
        if ticket["company_id"] != user["company_id"]:
            return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403
        author_id = ticket["customer_id"]
        author_name = str(data.get("customer_name") or ticket["customer_name"]).strip() or ticket["customer_name"]
    else:
        owns_ticket = (
            ticket["customer_id"] == user["id"]
            or ticket["customer_email"].lower() == user["email"].lower()
        )
        if not owns_ticket:
            return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403
        author_id = user["id"]
        author_name = user["full_name"]

    cursor = db.execute(
        """
        INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
        VALUES (?, ?, ?, 'customer', ?, 0)
        """,
        (ticket_id, author_id, author_name, body),
    )
    comment_id = cursor.lastrowid
    db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
    db.commit()

    # Smart Trigger executes safely after message persistence — AI errors never block messaging.
    trigger_result = run_smart_trigger(
        db,
        ticket_id=ticket_id,
        message_text=body,
        event_type=EVENT_CUSTOMER_MESSAGE,
        comment_id=comment_id,
    )

    created = db.execute(
        "SELECT id, ticket_id, author_name, author_role, body, created_at FROM ticket_comments WHERE id = ?",
        (comment_id,),
    ).fetchone()
    response_payload = {"message": _row_to_dict(created)}
    if is_staff:
        response_payload["smart_trigger"] = trigger_result
    return jsonify(response_payload), 201


@api_bp.route("/tickets/<int:ticket_id>/triggers", methods=["GET"])
def ticket_trigger_history(ticket_id: int):
    """Return Smart Trigger execution history for a ticket (staff-only, company-scoped)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    db = get_db()
    ticket = db.execute(
        "SELECT id, ticket_code, company_id, is_flagged, flag_reason, flagged_at, sentiment FROM tickets WHERE id = ?",
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    events = get_ticket_trigger_events(db, ticket_id, user["company_id"])
    return jsonify(
        {
            "ticket_id": ticket["id"],
            "ticket_code": ticket["ticket_code"],
            "is_flagged": bool(ticket["is_flagged"]),
            "flag_reason": ticket["flag_reason"],
            "flagged_at": ticket["flagged_at"],
            "sentiment": ticket["sentiment"],
            "events": [_row_to_dict(e) for e in events],
        }
    )


@api_bp.route("/draft-reply", methods=["POST"])
def generate_draft_reply():
    """Generate a suggested customer reply draft for a ticket via Google Gemini (staff-only).

    Only public ticket details and public comments are used (never internal notes).
    Never posts or sends a reply automatically; a human agent always reviews and presses Send.
    """
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_draft_reply_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many draft reply requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    ticket_id_raw = data.get("ticket_id")
    try:
        ticket_id = int(ticket_id_raw)
        if ticket_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "A valid ticket_id is required.", "code": "invalid_input"}), 400

    db = get_db()
    ticket = db.execute(
        """
        SELECT id, ticket_code, customer_name, order_code, category, priority, status,
               subject, description, company_id
        FROM tickets
        WHERE id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    public_comments = [dict(row) for row in get_public_ticket_comments(db, ticket_id)]
    tone = data.get("tone", "empathetic")

    try:
        result = generate_ticket_draft_reply(
            ticket=dict(ticket),
            public_comments=public_comments,
            tone=tone,
        )
    except DraftReplyServiceError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.error("Unexpected error during draft reply generation for ticket_id=%s", ticket_id)
        return (
            jsonify(
                {
                    "error": "Unable to generate a draft reply right now. Please write your reply manually.",
                    "code": "unexpected_error",
                }
            ),
            500,
        )

    return jsonify(
        {
            "ticket_id": ticket_id,
            "draft": result["draft"],
            "detected_language": result["detected_language"],
            "tone": result["tone"],
        }
    )


@api_bp.route("/summary/generate", methods=["POST"])
def generate_ticket_summary():
    """Generate or retrieve a cached AI ticket summary via Google Gemini (staff-only).

    Never posts or sends any reply to customers; summaries are internal agent aids only.
    """
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_summary_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many ticket summary requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    ticket_id_raw = data.get("ticket_id")
    force = bool(data.get("force", False))

    if ticket_id_raw is not None:
        try:
            ticket_id = int(ticket_id_raw)
            if ticket_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid ticket_id.", "code": "invalid_input"}), 400

        db = get_db()
        ticket = db.execute(
            """
            SELECT id, ticket_code, customer_name, order_code, category, priority, status,
                   subject, description, company_id,
                   ai_summary, ai_summary_key_points, ai_summary_updated_at, ai_summary_text_hash
            FROM tickets
            WHERE id = ?
            """,
            (ticket_id,),
        ).fetchone()
        if ticket is None:
            return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
        if ticket["company_id"] != user["company_id"]:
            return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

        comments = db.execute(
            """
            SELECT id, author_name, author_role, body, is_internal, created_at
            FROM ticket_comments
            WHERE ticket_id = ?
            ORDER BY created_at ASC, id ASC
            """,
            (ticket_id,),
        ).fetchall()

        context_text = build_ticket_summary_context(dict(ticket), [dict(c) for c in comments])
        if not context_text:
            return jsonify({"error": "Ticket content cannot be empty.", "code": "empty_message"}), 400

        context_hash = compute_summary_hash(context_text)
        cached_points = parse_stored_key_points(ticket["ai_summary_key_points"])
        if (
            not force
            and ticket["ai_summary"]
            and cached_points
            and ticket["ai_summary_text_hash"] == context_hash
        ):
            return jsonify(
                {
                    "summary": ticket["ai_summary"],
                    "key_points": cached_points,
                    "cached": True,
                    "updated_at": ticket["ai_summary_updated_at"],
                    "ticket_id": ticket["id"],
                }
            )

        try:
            result = summarize_text(context_text)
        except SummaryServiceError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
        except Exception:
            current_app.logger.error("Unexpected error during ticket summarization for ticket_id=%s", ticket_id)
            return (
                jsonify(
                    {
                        "error": "Unable to summarize ticket right now. Please try again later.",
                        "code": "unexpected_error",
                    }
                ),
                500,
            )

        db.execute(
            """
            UPDATE tickets
            SET ai_summary = ?,
                ai_summary_key_points = ?,
                ai_summary_updated_at = datetime('now'),
                ai_summary_text_hash = ?
            WHERE id = ? AND company_id = ?
            """,
            (
                result["summary"],
                json.dumps(result["key_points"], ensure_ascii=False),
                context_hash,
                ticket_id,
                user["company_id"],
            ),
        )
        db.commit()
        updated = db.execute(
            "SELECT ai_summary, ai_summary_key_points, ai_summary_updated_at FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        return jsonify(
            {
                "summary": updated["ai_summary"],
                "key_points": parse_stored_key_points(updated["ai_summary_key_points"]),
                "cached": False,
                "updated_at": updated["ai_summary_updated_at"],
                "ticket_id": ticket_id,
            }
        )

    # Direct text summarization (staff-only)
    message = data.get("message", "")
    try:
        result = summarize_text(message)
    except SummaryServiceError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.error("Unexpected error during direct ticket summarization")
        return (
            jsonify(
                {
                    "error": "Unable to summarize ticket right now. Please try again later.",
                    "code": "unexpected_error",
                }
            ),
            500,
        )

    return jsonify(
        {
            "summary": result["summary"],
            "key_points": result["key_points"],
            "cached": False,
        }
    )


@api_bp.route("/tickets/<int:ticket_id>/summary", methods=["GET"])
def get_ticket_summary(ticket_id: int):
    """Return the cached AI summary for a ticket if present (staff-only, company-scoped)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    db = get_db()
    ticket = db.execute(
        """
        SELECT id, ticket_code, company_id, ai_summary, ai_summary_key_points, ai_summary_updated_at
        FROM tickets
        WHERE id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    key_points = parse_stored_key_points(ticket["ai_summary_key_points"])
    has_summary = bool(ticket["ai_summary"] and key_points)
    return jsonify(
        {
            "ticket_id": ticket["id"],
            "ticket_code": ticket["ticket_code"],
            "has_summary": has_summary,
            "summary": ticket["ai_summary"] if has_summary else None,
            "key_points": key_points if has_summary else [],
            "updated_at": ticket["ai_summary_updated_at"] if has_summary else None,
        }
    )


def _build_checklist_response(ticket_id: int, items: list[dict]) -> dict:
    """Build a consistent JSON payload for ticket action checklist endpoints."""
    completed_count = sum(1 for item in items if item["done"])
    return {
        "ticket_id": ticket_id,
        "items": items,
        "completed_count": completed_count,
        "total_count": len(items),
    }


@api_bp.route("/tickets/<int:ticket_id>/checklist/generate", methods=["POST"])
def generate_ticket_checklist(ticket_id: int):
    """Generate or regenerate an internal agent action checklist for a ticket (staff-only)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    if not _check_action_checklist_rate_limit(user["id"]):
        return (
            jsonify(
                {
                    "error": "Too many checklist generation requests. Please wait a minute and try again.",
                    "code": "rate_limited",
                }
            ),
            429,
        )

    db = get_db()
    ticket = db.execute(
        """
        SELECT id, ticket_code, order_code, category, priority, status,
               subject, description, company_id
        FROM tickets
        WHERE id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    try:
        result = generate_action_checklist(dict(ticket))
    except ActionChecklistServiceError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code
    except Exception:
        current_app.logger.error("Unexpected error during action checklist generation for ticket_id=%s", ticket_id)
        return (
            jsonify(
                {
                    "error": "Unable to generate an action checklist right now. Please try again later.",
                    "code": "unexpected_error",
                }
            ),
            500,
        )

    saved_items = replace_ticket_checklist_items(db, ticket_id, result["items"])
    return jsonify(_build_checklist_response(ticket_id, saved_items))


@api_bp.route("/tickets/<int:ticket_id>/checklist/<int:item_id>", methods=["PATCH", "POST"])
def toggle_ticket_checklist_item(ticket_id: int, item_id: int):
    """Toggle or set the done state of a single ticket checklist item (staff-only)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required.", "code": "unauthenticated"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions are required.", "code": "forbidden"}), 403

    db = get_db()
    ticket = db.execute(
        "SELECT id, company_id FROM tickets WHERE id = ?",
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return jsonify({"error": "Ticket not found.", "code": "not_found"}), 404
    if ticket["company_id"] != user["company_id"]:
        return jsonify({"error": "You do not have access to this ticket.", "code": "forbidden"}), 403

    item = db.execute(
        "SELECT id, ticket_id, done FROM ticket_checklist_items WHERE id = ? AND ticket_id = ?",
        (item_id, ticket_id),
    ).fetchone()
    if item is None:
        return jsonify({"error": "Checklist item not found.", "code": "not_found"}), 404

    data = request.get_json(silent=True)
    if data is not None and not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body.", "code": "invalid_input"}), 400

    if isinstance(data, dict) and "done" in data:
        if not isinstance(data["done"], bool):
            return jsonify({"error": "'done' must be a boolean.", "code": "invalid_input"}), 400
        new_done = 1 if data["done"] else 0
    else:
        new_done = 0 if item["done"] else 1

    db.execute(
        """
        UPDATE ticket_checklist_items
        SET done = ?, updated_at = datetime('now')
        WHERE id = ? AND ticket_id = ?
        """,
        (new_done, item_id, ticket_id),
    )
    db.commit()

    items = get_ticket_checklist_items(db, ticket_id)
    updated_item = next((entry for entry in items if entry["id"] == item_id), None)
    payload = _build_checklist_response(ticket_id, items)
    payload["item"] = updated_item
    return jsonify(payload)

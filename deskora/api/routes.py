from collections import defaultdict
import time

from flask import Blueprint, current_app, g, jsonify, request
from deskora.ai.autocategory import (
    VALID_AUTOCATEGORIES,
    AutoCategoryServiceError,
    classify_ticket_category,
)
from deskora.ai.sentiment import (
    VALID_SENTIMENTS,
    SentimentServiceError,
    analyze_message_sentiment,
    build_ticket_analysis_text,
    compute_message_hash,
)
from deskora.database import generate_order_code, generate_ticket_code, get_db

api_bp = Blueprint("api", __name__)

VALID_PRIORITIES = {"low", "medium", "high", "urgent"}
VALID_CATEGORIES = {"Technical", "Billing", "Delivery", "Account", "Other"}
_SENTIMENT_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)
_AUTOCATEGORY_REQUEST_LOG: dict[int, list[float]] = defaultdict(list)


def _check_sentiment_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute sentiment request limit."""
    limit = int(current_app.config.get("SENTIMENT_RATE_LIMIT_PER_MIN", 20) or 0)
    if limit <= 0:
        return True
    now = time.monotonic()
    window_start = now - 60.0
    timestamps = [ts for ts in _SENTIMENT_REQUEST_LOG[user_id] if ts >= window_start]
    if len(timestamps) >= limit:
        _SENTIMENT_REQUEST_LOG[user_id] = timestamps
        return False
    timestamps.append(now)
    _SENTIMENT_REQUEST_LOG[user_id] = timestamps
    return True


def _check_autocategory_rate_limit(user_id: int) -> bool:
    """Return True if the staff user is within the per-minute auto-category request limit."""
    limit = int(current_app.config.get("AUTOCATEGORY_RATE_LIMIT_PER_MIN", 20) or 0)
    if limit <= 0:
        return True
    now = time.monotonic()
    window_start = now - 60.0
    timestamps = [ts for ts in _AUTOCATEGORY_REQUEST_LOG[user_id] if ts >= window_start]
    if len(timestamps) >= limit:
        _AUTOCATEGORY_REQUEST_LOG[user_id] = timestamps
        return False
    timestamps.append(now)
    _AUTOCATEGORY_REQUEST_LOG[user_id] = timestamps
    return True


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
        created = db.execute("SELECT * FROM tickets WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return jsonify({"ticket": _row_to_dict(created)}), 201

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

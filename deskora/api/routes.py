from flask import Blueprint, current_app, g, jsonify, request
from deskora.database import generate_order_code, generate_ticket_code, get_db

api_bp = Blueprint("api", __name__)

VALID_PRIORITIES = {"low", "medium", "high", "urgent"}
VALID_CATEGORIES = {"Technical", "Billing", "Delivery", "Account", "Other"}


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

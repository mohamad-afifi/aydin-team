from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from deskora.database import generate_order_code, generate_ticket_code, get_db

landing_bp = Blueprint("landing", __name__)

VALID_PRIORITIES = {"low", "medium", "high", "urgent"}
VALID_CATEGORIES = {"Technical", "Billing", "Delivery", "Account", "Other"}


@landing_bp.route("/")
def index():
    db = get_db()
    stats = {
        "total_orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "resolved_tickets": db.execute(
            "SELECT COUNT(*) FROM tickets WHERE status IN ('resolved', 'closed')"
        ).fetchone()[0],
        "active_tickets": db.execute(
            "SELECT COUNT(*) FROM tickets WHERE status IN ('open', 'in_progress')"
        ).fetchone()[0],
        "faq_count": db.execute("SELECT COUNT(*) FROM faqs WHERE is_published = 1").fetchone()[0],
    }
    featured_faqs = db.execute(
        "SELECT id, question, answer, category FROM faqs WHERE is_published = 1 ORDER BY id ASC LIMIT 3"
    ).fetchall()
    return render_template("landing/index.html", stats=stats, featured_faqs=featured_faqs)


@landing_bp.route("/submit-order", methods=["GET", "POST"])
def submit_order():
    if request.method == "POST":
        customer_name = request.form.get("customer_name", "").strip()
        customer_email = request.form.get("customer_email", "").strip().lower()
        customer_phone = request.form.get("customer_phone", "").strip()
        service_item = request.form.get("service_item", "").strip()
        quantity_raw = request.form.get("quantity", "1").strip()
        details = request.form.get("details", "").strip()
        priority = request.form.get("priority", "medium").strip().lower()

        error = None
        try:
            quantity = int(quantity_raw)
            if quantity < 1:
                raise ValueError
        except ValueError:
            quantity = 0
            error = "Quantity must be a positive whole number."

        if not error:
            if not customer_name:
                error = "Customer name is required."
            elif not customer_email or "@" not in customer_email:
                error = "A valid email address is required."
            elif not service_item:
                error = "Please specify the product or service you are ordering."
            elif priority not in VALID_PRIORITIES:
                priority = "medium"

        if error:
            flash(error, "danger")
            return render_template("landing/submit_order.html", form=request.form)

        db = get_db()
        order_code = generate_order_code(db)
        customer_id = g.user["id"] if g.get("user") else None

        db.execute(
            """
            INSERT INTO orders (
                order_code, customer_id, customer_name, customer_email, customer_phone,
                service_item, quantity, details, priority, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                order_code,
                customer_id,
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
        flash(f"Order received! Your tracking reference is {order_code}.", "success")
        return redirect(url_for("landing.track", code=order_code))

    return render_template("landing/submit_order.html", form={})


@landing_bp.route("/report-problem", methods=["GET", "POST"])
def report_problem():
    if request.method == "POST":
        customer_name = request.form.get("customer_name", "").strip()
        customer_email = request.form.get("customer_email", "").strip().lower()
        order_code = request.form.get("order_code", "").strip().upper()
        category = request.form.get("category", "Technical").strip()
        priority = request.form.get("priority", "medium").strip().lower()
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()

        error = None
        if not customer_name:
            error = "Your name is required."
        elif not customer_email or "@" not in customer_email:
            error = "A valid email address is required."
        elif not subject:
            error = "Please enter a brief subject for the problem."
        elif not description:
            error = "Please describe the problem so our support team can help."

        if category not in VALID_CATEGORIES:
            category = "Other"
        if priority not in VALID_PRIORITIES:
            priority = "medium"

        if error:
            flash(error, "danger")
            return render_template("landing/report_problem.html", form=request.form)

        db = get_db()
        ticket_code = generate_ticket_code(db)
        customer_id = g.user["id"] if g.get("user") else None

        db.execute(
            """
            INSERT INTO tickets (
                ticket_code, customer_id, customer_name, customer_email, order_code,
                category, priority, status, subject, description
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                ticket_code,
                customer_id,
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
        flash(f"Support ticket created! Your reference code is {ticket_code}.", "success")
        return redirect(url_for("landing.track", code=ticket_code))

    prefill_order = request.args.get("order_code", "").strip().upper()
    return render_template("landing/report_problem.html", form={"order_code": prefill_order})


@landing_bp.route("/track", methods=["GET"])
def track():
    code = request.args.get("code", "").strip().upper()
    record_type = None
    record = None
    comments = []
    not_found = False

    if code:
        db = get_db()
        if code.startswith("ORD-"):
            record = db.execute(
                """
                SELECT o.*, u.full_name AS assignee_name
                FROM orders o
                LEFT JOIN users u ON o.assigned_to = u.id
                WHERE UPPER(o.order_code) = ?
                """,
                (code,),
            ).fetchone()
            if record:
                record_type = "order"
            else:
                not_found = True
        elif code.startswith("TCK-"):
            record = db.execute(
                """
                SELECT t.*, u.full_name AS assignee_name
                FROM tickets t
                LEFT JOIN users u ON t.assigned_to = u.id
                WHERE UPPER(t.ticket_code) = ?
                """,
                (code,),
            ).fetchone()
            if record:
                record_type = "ticket"
                comments = db.execute(
                    """
                    SELECT author_name, author_role, body, created_at
                    FROM ticket_comments
                    WHERE ticket_id = ? AND is_internal = 0
                    ORDER BY created_at ASC
                    """,
                    (record["id"],),
                ).fetchall()
            else:
                not_found = True
        else:
            not_found = True

    return render_template(
        "landing/track.html",
        code=code,
        record_type=record_type,
        record=record,
        comments=comments,
        not_found=not_found,
    )

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from deskora.auth.decorators import staff_required
from deskora.database import get_db

dashboard_bp = Blueprint("dashboard", __name__)

ORDER_STATUSES = ("pending", "processing", "completed", "cancelled")
TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")
PRIORITIES = ("low", "medium", "high", "urgent")


def _get_staff_members(db):
    return db.execute(
        "SELECT id, full_name, email, role, department FROM users WHERE role IN ('agent', 'admin') ORDER BY full_name ASC"
    ).fetchall()


@dashboard_bp.route("/")
@staff_required
def overview():
    db = get_db()
    metrics = {
        "total_orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "pending_orders": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'pending'").fetchone()[0],
        "processing_orders": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'processing'").fetchone()[0],
        "completed_orders": db.execute("SELECT COUNT(*) FROM orders WHERE status = 'completed'").fetchone()[0],
        "total_tickets": db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
        "open_tickets": db.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0],
        "in_progress_tickets": db.execute("SELECT COUNT(*) FROM tickets WHERE status = 'in_progress'").fetchone()[0],
        "urgent_tickets": db.execute(
            "SELECT COUNT(*) FROM tickets WHERE priority = 'urgent' AND status IN ('open', 'in_progress')"
        ).fetchone()[0],
        "resolved_tickets": db.execute(
            "SELECT COUNT(*) FROM tickets WHERE status IN ('resolved', 'closed')"
        ).fetchone()[0],
        "faq_count": db.execute("SELECT COUNT(*) FROM faqs WHERE is_published = 1").fetchone()[0],
    }

    recent_orders = db.execute(
        """
        SELECT o.*, u.full_name AS assignee_name
        FROM orders o
        LEFT JOIN users u ON o.assigned_to = u.id
        ORDER BY o.created_at DESC, o.id DESC
        LIMIT 5
        """
    ).fetchall()

    recent_tickets = db.execute(
        """
        SELECT t.*, u.full_name AS assignee_name
        FROM tickets t
        LEFT JOIN users u ON t.assigned_to = u.id
        ORDER BY
            CASE t.priority
                WHEN 'urgent' THEN 1
                WHEN 'high' THEN 2
                WHEN 'medium' THEN 3
                ELSE 4
            END,
            t.created_at DESC
        LIMIT 5
        """
    ).fetchall()

    team_workload = db.execute(
        """
        SELECT
            u.id,
            u.full_name,
            u.role,
            u.department,
            (SELECT COUNT(*) FROM orders o WHERE o.assigned_to = u.id AND o.status IN ('pending', 'processing')) AS active_orders,
            (SELECT COUNT(*) FROM tickets t WHERE t.assigned_to = u.id AND t.status IN ('open', 'in_progress')) AS active_tickets
        FROM users u
        WHERE u.role IN ('agent', 'admin')
        ORDER BY u.full_name ASC
        """
    ).fetchall()

    return render_template(
        "dashboard/overview.html",
        metrics=metrics,
        recent_orders=recent_orders,
        recent_tickets=recent_tickets,
        team_workload=team_workload,
    )


@dashboard_bp.route("/orders")
@staff_required
def orders_list():
    db = get_db()
    status = request.args.get("status", "").strip().lower()
    priority = request.args.get("priority", "").strip().lower()
    search = request.args.get("q", "").strip()

    query = """
        SELECT o.*, u.full_name AS assignee_name
        FROM orders o
        LEFT JOIN users u ON o.assigned_to = u.id
        WHERE 1=1
    """
    params = []

    if status in ORDER_STATUSES:
        query += " AND o.status = ?"
        params.append(status)
    if priority in PRIORITIES:
        query += " AND o.priority = ?"
        params.append(priority)
    if search:
        query += " AND (LOWER(o.order_code) LIKE ? OR LOWER(o.customer_name) LIKE ? OR LOWER(o.service_item) LIKE ?)"
        like = f"%{search.lower()}%"
        params.extend([like, like, like])

    query += " ORDER BY o.created_at DESC, o.id DESC"
    orders = db.execute(query, params).fetchall()

    return render_template(
        "dashboard/orders.html",
        orders=orders,
        statuses=ORDER_STATUSES,
        priorities=PRIORITIES,
        filters={"status": status, "priority": priority, "q": search},
    )


@dashboard_bp.route("/orders/<int:order_id>", methods=["GET", "POST"])
@staff_required
def order_detail(order_id: int):
    db = get_db()
    order = db.execute(
        """
        SELECT o.*, u.full_name AS assignee_name
        FROM orders o
        LEFT JOIN users u ON o.assigned_to = u.id
        WHERE o.id = ?
        """,
        (order_id,),
    ).fetchone()

    if order is None:
        abort(404)

    if request.method == "POST":
        status = request.form.get("status", order["status"]).strip().lower()
        priority = request.form.get("priority", order["priority"]).strip().lower()
        assigned_to_raw = request.form.get("assigned_to", "").strip()
        staff_notes = request.form.get("staff_notes", "").strip()

        if status not in ORDER_STATUSES:
            status = order["status"]
        if priority not in PRIORITIES:
            priority = order["priority"]
        assigned_to = int(assigned_to_raw) if assigned_to_raw.isdigit() else None

        db.execute(
            """
            UPDATE orders
            SET status = ?, priority = ?, assigned_to = ?, staff_notes = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (status, priority, assigned_to, staff_notes, order_id),
        )
        db.commit()
        flash(f"Order {order['order_code']} updated.", "success")
        return redirect(url_for("dashboard.order_detail", order_id=order_id))

    related_tickets = db.execute(
        "SELECT * FROM tickets WHERE UPPER(order_code) = UPPER(?) ORDER BY created_at DESC",
        (order["order_code"],),
    ).fetchall()
    staff_members = _get_staff_members(db)

    return render_template(
        "dashboard/order_detail.html",
        order=order,
        related_tickets=related_tickets,
        staff_members=staff_members,
        statuses=ORDER_STATUSES,
        priorities=PRIORITIES,
    )


@dashboard_bp.route("/tickets")
@staff_required
def tickets_list():
    db = get_db()
    status = request.args.get("status", "").strip().lower()
    priority = request.args.get("priority", "").strip().lower()
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()

    query = """
        SELECT t.*, u.full_name AS assignee_name
        FROM tickets t
        LEFT JOIN users u ON t.assigned_to = u.id
        WHERE 1=1
    """
    params = []

    if status in TICKET_STATUSES:
        query += " AND t.status = ?"
        params.append(status)
    if priority in PRIORITIES:
        query += " AND t.priority = ?"
        params.append(priority)
    if category:
        query += " AND t.category = ?"
        params.append(category)
    if search:
        query += " AND (LOWER(t.ticket_code) LIKE ? OR LOWER(t.customer_name) LIKE ? OR LOWER(t.subject) LIKE ?)"
        like = f"%{search.lower()}%"
        params.extend([like, like, like])

    query += """
        ORDER BY
            CASE t.priority
                WHEN 'urgent' THEN 1
                WHEN 'high' THEN 2
                WHEN 'medium' THEN 3
                ELSE 4
            END,
            t.created_at DESC, t.id DESC
    """
    tickets = db.execute(query, params).fetchall()

    return render_template(
        "dashboard/tickets.html",
        tickets=tickets,
        statuses=TICKET_STATUSES,
        priorities=PRIORITIES,
        categories=("Technical", "Billing", "Delivery", "Account", "Other"),
        filters={"status": status, "priority": priority, "category": category, "q": search},
    )


@dashboard_bp.route("/tickets/<int:ticket_id>", methods=["GET", "POST"])
@staff_required
def ticket_detail(ticket_id: int):
    db = get_db()
    ticket = db.execute(
        """
        SELECT t.*, u.full_name AS assignee_name
        FROM tickets t
        LEFT JOIN users u ON t.assigned_to = u.id
        WHERE t.id = ?
        """,
        (ticket_id,),
    ).fetchone()

    if ticket is None:
        abort(404)

    if request.method == "POST":
        action = request.form.get("action", "update")
        if action == "comment":
            body = request.form.get("body", "").strip()
            is_internal = 1 if request.form.get("is_internal") == "on" else 0
            if not body:
                flash("Reply message cannot be empty.", "danger")
            else:
                db.execute(
                    """
                    INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (ticket_id, g.user["id"], g.user["full_name"], g.user["role"], body, is_internal),
                )
                db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
                db.commit()
                flash("Internal note added." if is_internal else "Reply sent to customer.", "success")
        else:
            status = request.form.get("status", ticket["status"]).strip().lower()
            priority = request.form.get("priority", ticket["priority"]).strip().lower()
            assigned_to_raw = request.form.get("assigned_to", "").strip()

            if status not in TICKET_STATUSES:
                status = ticket["status"]
            if priority not in PRIORITIES:
                priority = ticket["priority"]
            assigned_to = int(assigned_to_raw) if assigned_to_raw.isdigit() else None

            db.execute(
                """
                UPDATE tickets
                SET status = ?, priority = ?, assigned_to = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (status, priority, assigned_to, ticket_id),
            )
            db.commit()
            flash(f"Ticket {ticket['ticket_code']} updated.", "success")

        return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id))

    comments = db.execute(
        "SELECT * FROM ticket_comments WHERE ticket_id = ? ORDER BY created_at ASC, id ASC",
        (ticket_id,),
    ).fetchall()
    staff_members = _get_staff_members(db)

    related_order = None
    if ticket["order_code"]:
        related_order = db.execute(
            "SELECT * FROM orders WHERE UPPER(order_code) = UPPER(?)",
            (ticket["order_code"],),
        ).fetchone()

    return render_template(
        "dashboard/ticket_detail.html",
        ticket=ticket,
        comments=comments,
        related_order=related_order,
        staff_members=staff_members,
        statuses=TICKET_STATUSES,
        priorities=PRIORITIES,
    )

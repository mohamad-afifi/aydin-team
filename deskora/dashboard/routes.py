from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from deskora.ai.smart_trigger import get_ticket_trigger_events
from deskora.ai.summary import parse_stored_key_points
from deskora.auth.decorators import staff_required
from deskora.database import (
    get_db,
    get_internal_notes,
    get_public_ticket_comments,
    get_ticket_checklist_items,
)

dashboard_bp = Blueprint("dashboard", __name__)

ORDER_STATUSES = ("pending", "processing", "completed", "cancelled")
TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")
PRIORITIES = ("low", "medium", "high", "urgent")


def _get_staff_members(db, company_id: str | None = None):
    if company_id is not None:
        return db.execute(
            """
            SELECT id, full_name, email, role, department
            FROM users
            WHERE role IN ('agent', 'admin') AND company_id = ?
            ORDER BY full_name ASC
            """,
            (company_id,),
        ).fetchall()
    return db.execute(
        "SELECT id, full_name, email, role, department FROM users WHERE role IN ('agent', 'admin') ORDER BY full_name ASC"
    ).fetchall()


def _get_authorized_ticket(db, ticket_id: int):
    """Fetch a ticket and enforce company isolation for the current staff user."""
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
    if ticket["company_id"] != g.user["company_id"]:
        abort(403)
    return ticket


def _get_authorized_internal_note(db, ticket_id: int, note_id: int):
    """Fetch an internal note scoped to ticket and company."""
    note = db.execute(
        """
        SELECT tc.*, t.company_id
        FROM ticket_comments tc
        INNER JOIN tickets t ON tc.ticket_id = t.id
        WHERE tc.id = ? AND tc.ticket_id = ? AND tc.is_internal = 1
        """,
        (note_id, ticket_id),
    ).fetchone()
    if note is None:
        abort(404)
    if note["company_id"] != g.user["company_id"]:
        abort(403)
    return note


def _insert_ticket_comment(db, ticket_id: int, user, body: str, is_internal: int) -> None:
    """Insert a ticket reply or internal note and refresh ticket updated_at."""
    db.execute(
        """
        INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (ticket_id, user["id"], user["full_name"], user["role"], body, is_internal),
    )
    db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
    db.commit()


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
        "flagged_tickets": db.execute(
            "SELECT COUNT(*) FROM tickets WHERE is_flagged = 1 AND company_id = ?",
            (g.user["company_id"],),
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
        WHERE t.company_id = ?
        ORDER BY
            t.is_flagged DESC,
            CASE t.priority
                WHEN 'urgent' THEN 1
                WHEN 'high' THEN 2
                WHEN 'medium' THEN 3
                ELSE 4
            END,
            t.created_at DESC
        LIMIT 5
        """,
        (g.user["company_id"],),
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
    flagged = request.args.get("flagged", "").strip()
    search = request.args.get("q", "").strip()

    query = """
        SELECT t.*, u.full_name AS assignee_name
        FROM tickets t
        LEFT JOIN users u ON t.assigned_to = u.id
        WHERE t.company_id = ?
    """
    params = [g.user["company_id"]]

    if status in TICKET_STATUSES:
        query += " AND t.status = ?"
        params.append(status)
    if priority in PRIORITIES:
        query += " AND t.priority = ?"
        params.append(priority)
    if category:
        query += " AND t.category = ?"
        params.append(category)
    if flagged == "1":
        query += " AND t.is_flagged = 1"
    if search:
        query += " AND (LOWER(t.ticket_code) LIKE ? OR LOWER(t.customer_name) LIKE ? OR LOWER(t.subject) LIKE ?)"
        like = f"%{search.lower()}%"
        params.extend([like, like, like])

    query += """
        ORDER BY
            t.is_flagged DESC,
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
        filters={"status": status, "priority": priority, "category": category, "flagged": flagged, "q": search},
    )


@dashboard_bp.route("/tickets/<int:ticket_id>", methods=["GET", "POST"])
@staff_required
def ticket_detail(ticket_id: int):
    db = get_db()
    ticket = _get_authorized_ticket(db, ticket_id)

    if request.method == "POST":
        action = request.form.get("action", "update")
        if action in ("comment", "add_internal_note"):
            body = request.form.get("body", "").strip()
            is_internal = 1 if (action == "add_internal_note" or request.form.get("is_internal") == "on") else 0
            if not body:
                flash(
                    "Internal note cannot be empty." if is_internal else "Reply message cannot be empty.",
                    "danger",
                )
            else:
                _insert_ticket_comment(db, ticket_id, g.user, body, is_internal)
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
            if assigned_to is not None:
                valid_assignee = db.execute(
                    "SELECT id FROM users WHERE id = ? AND role IN ('agent', 'admin') AND company_id = ?",
                    (assigned_to, g.user["company_id"]),
                ).fetchone()
                if valid_assignee is None:
                    assigned_to = ticket["assigned_to"]

            db.execute(
                """
                UPDATE tickets
                SET status = ?, priority = ?, assigned_to = ?, updated_at = datetime('now')
                WHERE id = ? AND company_id = ?
                """,
                (status, priority, assigned_to, ticket_id, g.user["company_id"]),
            )
            db.commit()
            flash(f"Ticket {ticket['ticket_code']} updated.", "success")

        return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id))

    comments = get_public_ticket_comments(db, ticket_id)
    internal_notes = get_internal_notes(db, ticket_id, g.user["company_id"])
    checklist_items = get_ticket_checklist_items(db, ticket_id)
    staff_members = _get_staff_members(db, g.user["company_id"])
    trigger_events = get_ticket_trigger_events(db, ticket_id, g.user["company_id"])
    summary_key_points = parse_stored_key_points(ticket["ai_summary_key_points"])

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
        internal_notes=internal_notes,
        checklist_items=checklist_items,
        trigger_events=trigger_events,
        summary_key_points=summary_key_points,
        related_order=related_order,
        staff_members=staff_members,
        statuses=TICKET_STATUSES,
        priorities=PRIORITIES,
    )


@dashboard_bp.route("/tickets/<int:ticket_id>/clear-flag", methods=["POST"])
@staff_required
def clear_ticket_flag(ticket_id: int):
    """Clear an automatic Smart Trigger flag once support staff have reviewed the ticket."""
    db = get_db()
    ticket = _get_authorized_ticket(db, ticket_id)
    db.execute(
        """
        UPDATE tickets
        SET is_flagged = 0, flag_reason = NULL, flagged_at = NULL, updated_at = datetime('now')
        WHERE id = ? AND company_id = ?
        """,
        (ticket_id, g.user["company_id"]),
    )
    db.commit()
    flash(f"Urgent flag cleared for {ticket['ticket_code']}.", "info")
    return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id))


@dashboard_bp.route("/tickets/<int:ticket_id>/notes", methods=["POST"])
@staff_required
def add_internal_note(ticket_id: int):
    """Create a new internal team note on a ticket."""
    db = get_db()
    _get_authorized_ticket(db, ticket_id)

    body = request.form.get("body", "").strip()
    if not body:
        flash("Internal note cannot be empty.", "danger")
    else:
        _insert_ticket_comment(db, ticket_id, g.user, body, is_internal=1)
        flash("Internal note added.", "success")

    return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id) + "#internal-notes")


@dashboard_bp.route("/tickets/<int:ticket_id>/notes/<int:note_id>/edit", methods=["POST"])
@staff_required
def edit_internal_note(ticket_id: int, note_id: int):
    """Allow an agent to edit their own internal note."""
    db = get_db()
    _get_authorized_ticket(db, ticket_id)
    note = _get_authorized_internal_note(db, ticket_id, note_id)

    if note["author_id"] != g.user["id"]:
        abort(403)

    body = request.form.get("body", "").strip()
    if not body:
        flash("Internal note cannot be empty.", "danger")
        return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id) + "#internal-notes")

    db.execute(
        """
        UPDATE ticket_comments
        SET body = ?, updated_at = datetime('now')
        WHERE id = ? AND ticket_id = ? AND is_internal = 1
        """,
        (body, note_id, ticket_id),
    )
    db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
    db.commit()
    flash("Internal note updated.", "success")
    return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id) + "#internal-notes")


@dashboard_bp.route("/tickets/<int:ticket_id>/notes/<int:note_id>/delete", methods=["POST"])
@staff_required
def delete_internal_note(ticket_id: int, note_id: int):
    """Allow the note author or a same-company admin to delete an internal note."""
    db = get_db()
    _get_authorized_ticket(db, ticket_id)
    note = _get_authorized_internal_note(db, ticket_id, note_id)

    is_author = note["author_id"] == g.user["id"]
    is_company_admin = g.user["role"] == "admin"
    if not (is_author or is_company_admin):
        abort(403)

    db.execute(
        "DELETE FROM ticket_comments WHERE id = ? AND ticket_id = ? AND is_internal = 1",
        (note_id, ticket_id),
    )
    db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
    db.commit()
    flash("Internal note deleted.", "info")
    return redirect(url_for("dashboard.ticket_detail", ticket_id=ticket_id) + "#internal-notes")

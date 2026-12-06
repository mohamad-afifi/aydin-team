from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from deskora.database import get_db
from .decorators import login_required

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user"):
        return redirect(url_for("auth.profile"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        error = None
        if not full_name:
            error = "Full name is required."
        elif not email or "@" not in email:
            error = "A valid email address is required."
        elif len(password) < 6:
            error = "Password must be at least 6 characters long."
        elif password != confirm_password:
            error = "Passwords do not match."

        if error is None:
            db = get_db()
            existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing is not None:
                error = "An account with this email already exists."
            else:
                cursor = db.execute(
                    "INSERT INTO users (full_name, email, password_hash, role, department) VALUES (?, ?, ?, 'customer', 'Customer')",
                    (full_name, email, generate_password_hash(password)),
                )
                db.commit()
                session.clear()
                session["user_id"] = cursor.lastrowid
                flash(f"Welcome to DESKORA, {full_name}! Your account is ready.", "success")
                return redirect(url_for("auth.profile"))

        flash(error, "danger")

    return render_template("auth/register.html")


def _build_order_preview(order_row=None) -> dict:
    """Build compact order progress data from a real customer order when available,
    falling back to the prototype example for unauthenticated sign-in views."""
    if order_row is not None:
        status = order_row["status"]
        status_map = {
            "pending": ("Placed", 0),
            "processing": ("In progress", 1),
            "completed": ("Completed", 2),
            "cancelled": ("Cancelled", 0),
        }
        status_label, current_idx = status_map.get(status, ("In progress", 1))
        step_names = ["Placed", "In progress", "Completed"]
        milestones = [
            {
                "label": label,
                "state": "done" if idx < current_idx else ("current" if idx == current_idx else "upcoming"),
            }
            for idx, label in enumerate(step_names)
        ]
        return {
            "code": order_row["order_code"],
            "item": order_row["service_item"],
            "status": status_label,
            "milestones": milestones,
            "note": "A little more clarity at every step.",
            "is_real": True,
        }

    return {
        "code": "ORD-1048",
        "item": "Everyday essentials",
        "status": "On its way",
        "milestones": [
            {"label": "Placed", "state": "done"},
            {"label": "Packed", "state": "done"},
            {"label": "On its way", "state": "current"},
        ],
        "note": "A little more clarity at every step.",
        "is_real": False,
    }


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        if g.user["role"] in ("agent", "admin"):
            return redirect(url_for("dashboard.overview"))
        return redirect(url_for("auth.profile"))

    next_url = request.args.get("next") or request.form.get("next") or ""
    submitted_email = ""
    field_errors = {}

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        submitted_email = email

        if not email or "@" not in email:
            field_errors["email"] = "Please enter a valid email address."
        if not password:
            field_errors["password"] = "Please enter your password."

        if field_errors:
            flash("Please check your email and password.", "danger")
        else:
            db = get_db()
            user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

            if user is None or not check_password_hash(user["password_hash"], password):
                flash("Invalid email or password.", "danger")
                field_errors["credentials"] = "We couldn't match that email and password. Please try again."
            else:
                session.clear()
                session["user_id"] = user["id"]
                flash(f"Signed in as {user['full_name']}.", "success")
                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                if user["role"] in ("agent", "admin"):
                    return redirect(url_for("dashboard.overview"))
                return redirect(url_for("auth.profile"))

    # Use existing customer context when explicitly available (never leak arbitrary customer orders)
    order_preview = _build_order_preview(None)

    return render_template(
        "auth/login.html",
        next_url=next_url,
        submitted_email=submitted_email,
        field_errors=field_errors,
        order_preview=order_preview,
    )


@auth_bp.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("landing.index"))


@auth_bp.route("/profile")
@login_required
def profile():
    db = get_db()
    user = g.user

    my_orders = db.execute(
        """
        SELECT o.*, u.full_name AS assignee_name
        FROM orders o
        LEFT JOIN users u ON o.assigned_to = u.id
        WHERE o.customer_id = ? OR LOWER(o.customer_email) = LOWER(?)
        ORDER BY o.created_at DESC
        """,
        (user["id"], user["email"]),
    ).fetchall()

    my_tickets = db.execute(
        """
        SELECT t.*, u.full_name AS assignee_name
        FROM tickets t
        LEFT JOIN users u ON t.assigned_to = u.id
        WHERE t.customer_id = ? OR LOWER(t.customer_email) = LOWER(?)
        ORDER BY t.created_at DESC
        """,
        (user["id"], user["email"]),
    ).fetchall()

    return render_template("auth/profile.html", orders=my_orders, tickets=my_tickets)

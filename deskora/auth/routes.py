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


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        if g.user["role"] in ("agent", "admin"):
            return redirect(url_for("dashboard.overview"))
        return redirect(url_for("auth.profile"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.args.get("next") or request.form.get("next")

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Signed in as {user['full_name']}.", "success")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            if user["role"] in ("agent", "admin"):
                return redirect(url_for("dashboard.overview"))
            return redirect(url_for("auth.profile"))

    return render_template("auth/login.html")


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

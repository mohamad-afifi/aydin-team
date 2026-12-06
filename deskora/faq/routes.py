from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from deskora.auth.decorators import staff_required
from deskora.database import get_db

faq_bp = Blueprint("faq", __name__)

FAQ_CATEGORIES = ["General", "Orders", "Support & Problems", "Tracking", "Account", "Billing"]


@faq_bp.route("/")
def list_faqs():
    db = get_db()
    selected_category = request.args.get("category", "").strip()
    search_query = request.args.get("q", "").strip()

    query = "SELECT * FROM faqs WHERE is_published = 1"
    params = []

    if selected_category:
        query += " AND category = ?"
        params.append(selected_category)

    if search_query:
        query += " AND (LOWER(question) LIKE ? OR LOWER(answer) LIKE ?)"
        like = f"%{search_query.lower()}%"
        params.extend([like, like])

    query += " ORDER BY category ASC, id ASC"
    faqs = db.execute(query, params).fetchall()

    categories = [
        row["category"]
        for row in db.execute(
            "SELECT DISTINCT category FROM faqs WHERE is_published = 1 ORDER BY category ASC"
        ).fetchall()
    ]

    return render_template(
        "faq/list.html",
        faqs=faqs,
        categories=categories,
        selected_category=selected_category,
        search_query=search_query,
    )


@faq_bp.route("/manage")
@staff_required
def manage():
    db = get_db()
    faqs = db.execute(
        """
        SELECT f.*, u.full_name AS author_name
        FROM faqs f
        LEFT JOIN users u ON f.created_by = u.id
        ORDER BY f.updated_at DESC, f.id DESC
        """
    ).fetchall()
    return render_template("faq/manage.html", faqs=faqs, categories=FAQ_CATEGORIES)


@faq_bp.route("/create", methods=["POST"])
@staff_required
def create_faq():
    question = request.form.get("question", "").strip()
    answer = request.form.get("answer", "").strip()
    category = request.form.get("category", "General").strip() or "General"
    is_published = 1 if request.form.get("is_published") == "on" else 0

    if not question or not answer:
        flash("Both question and answer are required.", "danger")
        return redirect(url_for("faq.manage"))

    db = get_db()
    db.execute(
        "INSERT INTO faqs (question, answer, category, is_published, created_by) VALUES (?, ?, ?, ?, ?)",
        (question, answer, category, is_published, g.user["id"]),
    )
    db.commit()
    flash("FAQ entry created successfully.", "success")
    return redirect(url_for("faq.manage"))


@faq_bp.route("/<int:faq_id>/edit", methods=["POST"])
@staff_required
def edit_faq(faq_id: int):
    question = request.form.get("question", "").strip()
    answer = request.form.get("answer", "").strip()
    category = request.form.get("category", "General").strip() or "General"
    is_published = 1 if request.form.get("is_published") == "on" else 0

    if not question or not answer:
        flash("Both question and answer are required.", "danger")
        return redirect(url_for("faq.manage"))

    db = get_db()
    db.execute(
        """
        UPDATE faqs
        SET question = ?, answer = ?, category = ?, is_published = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (question, answer, category, is_published, faq_id),
    )
    db.commit()
    flash("FAQ entry updated.", "success")
    return redirect(url_for("faq.manage"))


@faq_bp.route("/<int:faq_id>/delete", methods=["POST"])
@staff_required
def delete_faq(faq_id: int):
    db = get_db()
    db.execute("DELETE FROM faqs WHERE id = ?", (faq_id,))
    db.commit()
    flash("FAQ entry deleted.", "info")
    return redirect(url_for("faq.manage"))

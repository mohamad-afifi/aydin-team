"""HTTP routes for the Unified Support Inbox (staff only)."""

from __future__ import annotations

import sqlite3

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from deskora.auth.decorators import staff_required
from deskora.database import get_db
from deskora.inbox import service

inbox_bp = Blueprint("inbox", __name__)

INBOX_PREFIX = "/dashboard/inbox"


def _safe_back(raw: str | None) -> str:
    """Only allow returning to an inbox list URL (prevents open redirects)."""
    raw = (raw or "").strip()
    if raw.startswith(INBOX_PREFIX) and "//" not in raw and "\\" not in raw:
        return raw
    return url_for("inbox.index")


def _views(filters: service.InboxFilters, user_id: int) -> list[dict]:
    """Saved-view tabs. Each tab sets type/assignment presets and keeps search + sort."""
    base = {"q": filters.q, "sort": filters.sort if filters.sort != service.DEFAULT_SORT else ""}
    tabs = [
        ("all", "All Requests", {}),
        ("orders", "Orders", {"type": "order"}),
        ("problems", "Problems", {"type": "ticket"}),
        ("unassigned", "Unassigned", {"assignment": "unassigned"}),
        ("mine", "My Assigned", {"agent": user_id}),
    ]
    current = {
        "type": filters.type,
        "assignment": filters.assignment,
        "agent": filters.agent,
    }
    out = []
    for key, label, preset in tabs:
        wanted = {"type": "", "assignment": "", "agent": None, **preset}
        params = {k: v for k, v in {**base, **preset}.items() if v not in ("", None)}
        out.append(
            {
                "key": key,
                "label": label,
                "url": url_for("inbox.index", **params),
                "active": wanted == current and not filters.status and not filters.priority,
            }
        )
    return out


@inbox_bp.route("/")
@staff_required
def index():
    filters = service.InboxFilters.from_args(request.args)
    db = get_db()
    error = None
    page = service.InboxPage(items=[], total=0, page=1, per_page=service.PER_PAGE)
    summary = None
    staff = []
    try:
        summary = service.get_summary(db)
        staff = service.get_staff_members(db)
        page = service.list_requests(db, filters)
    except sqlite3.Error:
        current_app.logger.exception("Unified inbox query failed")
        error = "We couldn't load the inbox right now. Please refresh or try again shortly."

    return render_template(
        "inbox/index.html",
        filters=filters,
        page=page,
        summary=summary,
        staff=staff,
        error=error,
        views=_views(filters, g.user["id"]),
        sort_options=service.SORT_OPTIONS,
        order_statuses=service.ORDER_STATUSES,
        ticket_statuses=service.TICKET_STATUSES,
        priorities=service.PRIORITIES,
        current_url=request.full_path.rstrip("?"),
    )


@inbox_bp.route("/<request_type>/<int:request_id>")
@staff_required
def detail(request_type: str, request_id: int):
    if request_type not in service.REQUEST_TYPES:
        abort(404)
    db = get_db()
    record = service.get_request(db, request_type, request_id)
    if record is None:
        abort(404)
    return render_template(
        "inbox/detail.html",
        record=record,
        staff=service.get_staff_members(db),
        status_options=service.allowed_statuses(request_type, record["status"]),
        priorities=service.PRIORITIES,
        back=_safe_back(request.args.get("back")),
    )


@inbox_bp.route("/<request_type>/<int:request_id>/update", methods=["POST"])
@staff_required
def update(request_type: str, request_id: int):
    if request_type not in service.REQUEST_TYPES:
        abort(404)
    back = _safe_back(request.form.get("back"))
    next_url = request.form.get("next", "detail")
    db = get_db()
    kwargs = {}
    if "status" in request.form:
        kwargs["status"] = request.form["status"]
    if "priority" in request.form:
        kwargs["priority"] = request.form["priority"]
    if "assigned_to" in request.form:
        kwargs["assigned_to"] = request.form["assigned_to"]
    if request_type == "order" and "staff_notes" in request.form:
        kwargs["staff_notes"] = request.form["staff_notes"]

    try:
        changes = service.update_request(db, request_type, request_id, **kwargs)
    except service.InboxError as exc:
        if str(exc) == "Request not found.":
            abort(404)
        flash(str(exc), "danger")
    else:
        record = service.get_request(db, request_type, request_id)
        ref = record["reference_code"] if record else ""
        if changes:
            flash(f"{ref} saved: {', '.join(changes)}.", "success")
        else:
            flash(f"No changes to save for {ref}.", "info")

    if next_url == "list":
        return redirect(back)
    return redirect(url_for("inbox.detail", request_type=request_type, request_id=request_id, back=back))


@inbox_bp.route("/<request_type>/<int:request_id>/assign-to-me", methods=["POST"])
@staff_required
def assign_to_me(request_type: str, request_id: int):
    if request_type not in service.REQUEST_TYPES:
        abort(404)
    back = _safe_back(request.form.get("back"))
    try:
        service.update_request(get_db(), request_type, request_id, assigned_to=g.user["id"])
    except service.InboxError as exc:
        if str(exc) == "Request not found.":
            abort(404)
        flash(str(exc), "danger")
    else:
        record = service.get_request(get_db(), request_type, request_id)
        flash(f"{record['reference_code']} is now assigned to you.", "success")
    return redirect(back)


@inbox_bp.route("/ticket/<int:ticket_id>/notes", methods=["POST"])
@staff_required
def add_note(ticket_id: int):
    back = _safe_back(request.form.get("back"))
    try:
        service.add_internal_note(get_db(), ticket_id, g.user, request.form.get("body", ""))
    except service.InboxError as exc:
        if str(exc) == "Request not found.":
            abort(404)
        flash(str(exc), "danger")
    else:
        flash("Internal note added (visible to the support team only).", "success")
    return redirect(url_for("inbox.detail", request_type="ticket", request_id=ticket_id, back=back))


@inbox_bp.route("/api/requests")
def api_requests():
    """JSON variant of the inbox list. Enforces staff auth server-side (no redirects)."""
    user = g.get("user")
    if user is None:
        return jsonify({"error": "Authentication required"}), 401
    if user["role"] not in ("agent", "admin"):
        return jsonify({"error": "Support staff permissions required"}), 403
    filters = service.InboxFilters.from_args(request.args)
    db = get_db()
    page = service.list_requests(db, filters)
    return jsonify(
        {
            "items": page.items,
            "total": page.total,
            "page": page.page,
            "pages": page.pages,
            "per_page": page.per_page,
            "summary": service.get_summary(db),
        }
    )

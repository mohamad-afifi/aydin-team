from functools import wraps
from flask import flash, g, redirect, request, url_for


def login_required(view):
    """Require an authenticated user session."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.get("user") is None:
            flash("Please sign in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def staff_required(view):
    """Require an authenticated support agent or admin session."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = g.get("user")
        if user is None:
            flash("Please sign in with a support team account to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if user["role"] not in ("agent", "admin"):
            flash("Support team permissions are required to access this area.", "danger")
            return redirect(url_for("landing.index"))
        return view(*args, **kwargs)

    return wrapped_view

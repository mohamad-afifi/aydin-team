"""Business logic for the Unified Support Inbox.

Orders and tickets remain separate tables. This module builds a read-only,
normalized UNION view over both so agents can work from one list, and routes
every write back to the original record (orders or tickets).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from math import ceil

from deskora.ai.summary import parse_stored_key_points

REQUEST_TYPES = ("order", "ticket")
PRIORITIES = ("low", "medium", "high", "urgent")
PRIORITY_RANK = {"urgent": 4, "high": 3, "medium": 2, "low": 1}

# Each request type keeps its own lifecycle (reused from the existing schema).
ORDER_STATUSES = ("pending", "processing", "completed", "cancelled")
TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")
STATUSES_BY_TYPE = {"order": ORDER_STATUSES, "ticket": TICKET_STATUSES}

ACTIVE_STATUSES = ("pending", "processing", "open", "in_progress")
RESOLVED_STATUSES = ("completed", "resolved", "closed")

# Permitted status transitions. Terminal states can be re-opened deliberately.
STATUS_TRANSITIONS = {
    "order": {
        "pending": {"processing", "cancelled"},
        "processing": {"pending", "completed", "cancelled"},
        "completed": {"processing"},
        "cancelled": {"pending"},
    },
    "ticket": {
        "open": {"in_progress", "resolved", "closed"},
        "in_progress": {"open", "resolved", "closed"},
        "resolved": {"in_progress", "closed"},
        "closed": {"open"},
    },
}

SORT_OPTIONS = {
    "newest": ("Newest first", "r.created_at DESC, r.request_type ASC, r.id DESC"),
    "oldest": ("Oldest first", "r.created_at ASC, r.request_type ASC, r.id ASC"),
    "priority_desc": ("Highest priority", "r.priority_rank DESC, r.created_at DESC, r.id DESC"),
    "priority_asc": ("Lowest priority", "r.priority_rank ASC, r.created_at DESC, r.id DESC"),
}
DEFAULT_SORT = "newest"
PER_PAGE = 15
MAX_NOTE_LENGTH = 4000

_PRIORITY_RANK_SQL = (
    "CASE {col} WHEN 'urgent' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END"
)

# Normalized view: one row per order or ticket. Nothing is copied or duplicated.
UNIFIED_SQL = f"""
    SELECT 'order' AS request_type, o.id AS id, o.order_code AS reference_code,
           o.customer_name, o.customer_email, o.service_item AS subject,
           o.service_item AS product, o.priority,
           {_PRIORITY_RANK_SQL.format(col='o.priority')} AS priority_rank,
           o.status, o.assigned_to, u.full_name AS assignee_name,
           0 AS is_flagged, '' AS flag_reason, NULL AS sentiment,
           o.created_at, o.updated_at
    FROM orders o LEFT JOIN users u ON u.id = o.assigned_to
    UNION ALL
    SELECT 'ticket', t.id, t.ticket_code,
           t.customer_name, t.customer_email, t.subject,
           t.category, t.priority,
           {_PRIORITY_RANK_SQL.format(col='t.priority')},
           t.status, t.assigned_to, u.full_name,
           COALESCE(t.is_flagged, 0), COALESCE(t.flag_reason, ''), t.sentiment,
           t.created_at, t.updated_at
    FROM tickets t LEFT JOIN users u ON u.id = t.assigned_to
"""


class InboxError(Exception):
    """Raised when a requested inbox change is invalid or cannot be saved."""


@dataclass
class InboxFilters:
    q: str = ""
    type: str = ""
    status: str = ""
    priority: str = ""
    agent: int | None = None
    assignment: str = ""  # "", "assigned", "unassigned"
    sort: str = DEFAULT_SORT
    page: int = 1

    @classmethod
    def from_args(cls, args) -> "InboxFilters":
        """Parse and sanitize query-string arguments. Invalid values are ignored."""
        q = " ".join(str(args.get("q", "")).split())[:200]
        rtype = str(args.get("type", "")).strip().lower()
        status = str(args.get("status", "")).strip().lower()
        priority = str(args.get("priority", "")).strip().lower()
        agent_raw = str(args.get("agent", "")).strip()
        assignment = str(args.get("assignment", "")).strip().lower()
        sort = str(args.get("sort", DEFAULT_SORT)).strip().lower()
        try:
            page = max(1, int(args.get("page", 1)))
        except (TypeError, ValueError):
            page = 1

        all_statuses = ORDER_STATUSES + TICKET_STATUSES
        return cls(
            q=q,
            type=rtype if rtype in REQUEST_TYPES else "",
            status=status if status in all_statuses else "",
            priority=priority if priority in PRIORITIES else "",
            agent=int(agent_raw) if agent_raw.isdigit() else None,
            assignment=assignment if assignment in ("assigned", "unassigned") else "",
            sort=sort if sort in SORT_OPTIONS else DEFAULT_SORT,
            page=page,
        )

    def to_params(self, **overrides) -> dict:
        """Return non-empty query params, so links preserve the active state."""
        data = {
            "q": self.q,
            "type": self.type,
            "status": self.status,
            "priority": self.priority,
            "agent": self.agent,
            "assignment": self.assignment,
            "sort": self.sort if self.sort != DEFAULT_SORT else "",
            "page": self.page if self.page > 1 else "",
        }
        data.update(overrides)
        return {k: v for k, v in data.items() if v not in ("", None)}

    @property
    def is_filtered(self) -> bool:
        return bool(
            self.q or self.type or self.status or self.priority or self.agent or self.assignment
        )


@dataclass
class InboxPage:
    items: list
    total: int
    page: int
    per_page: int
    pages: int = field(init=False)

    def __post_init__(self):
        self.pages = max(1, ceil(self.total / self.per_page)) if self.per_page else 1

    @property
    def start(self) -> int:
        return 0 if self.total == 0 else (self.page - 1) * self.per_page + 1

    @property
    def end(self) -> int:
        return min(self.page * self.per_page, self.total)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_where(filters: InboxFilters) -> tuple[str, list]:
    clauses, params = [], []
    if filters.q:
        like = f"%{_escape_like(filters.q.lower())}%"
        cols = ("reference_code", "customer_name", "customer_email", "subject", "product")
        clauses.append(
            "(" + " OR ".join(f"LOWER(COALESCE(r.{c}, '')) LIKE ? ESCAPE '\\'" for c in cols) + ")"
        )
        params.extend([like] * len(cols))
    if filters.type:
        clauses.append("r.request_type = ?")
        params.append(filters.type)
    if filters.status:
        clauses.append("r.status = ?")
        params.append(filters.status)
    if filters.priority:
        clauses.append("r.priority = ?")
        params.append(filters.priority)
    if filters.agent is not None:
        clauses.append("r.assigned_to = ?")
        params.append(filters.agent)
    if filters.assignment == "assigned":
        clauses.append("r.assigned_to IS NOT NULL")
    elif filters.assignment == "unassigned":
        clauses.append("r.assigned_to IS NULL")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def list_requests(db: sqlite3.Connection, filters: InboxFilters, per_page: int = PER_PAGE) -> InboxPage:
    """Return one page of normalized requests matching all active filters."""
    where, params = _build_where(filters)
    total = db.execute(f"SELECT COUNT(*) FROM ({UNIFIED_SQL}) r{where}", params).fetchone()[0]
    pages = max(1, ceil(total / per_page))
    page = min(filters.page, pages)
    order_by = SORT_OPTIONS[filters.sort][1]
    rows = db.execute(
        f"SELECT r.* FROM ({UNIFIED_SQL}) r{where} ORDER BY {order_by} LIMIT ? OFFSET ?",
        [*params, per_page, (page - 1) * per_page],
    ).fetchall()
    return InboxPage(items=[dict(r) for r in rows], total=total, page=page, per_page=per_page)


def get_summary(db: sqlite3.Connection) -> dict:
    """Live counters for the inbox summary cards (computed from stored data)."""
    active = ",".join("?" * len(ACTIVE_STATUSES))
    resolved = ",".join("?" * len(RESOLVED_STATUSES))
    row = db.execute(
        f"""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status IN ({active}) THEN 1 ELSE 0 END) AS open,
            SUM(CASE WHEN status IN ({active}) AND assigned_to IS NULL THEN 1 ELSE 0 END) AS unassigned,
            SUM(CASE WHEN status IN ({active}) AND priority IN ('high', 'urgent') THEN 1 ELSE 0 END) AS high_priority,
            SUM(CASE WHEN status IN ({resolved}) THEN 1 ELSE 0 END) AS resolved,
            SUM(CASE WHEN request_type = 'order' THEN 1 ELSE 0 END) AS orders,
            SUM(CASE WHEN request_type = 'ticket' THEN 1 ELSE 0 END) AS tickets
        FROM ({UNIFIED_SQL})
        """,
        [*ACTIVE_STATUSES, *ACTIVE_STATUSES, *ACTIVE_STATUSES, *RESOLVED_STATUSES],
    ).fetchone()
    return {k: int(row[k] or 0) for k in row.keys()}


def get_staff_members(db: sqlite3.Connection) -> list:
    return db.execute(
        "SELECT id, full_name, role FROM users WHERE role IN ('agent', 'admin') ORDER BY full_name ASC"
    ).fetchall()


def get_request(db: sqlite3.Connection, request_type: str, request_id: int) -> dict | None:
    """Fetch the full original record plus related context for the detail view."""
    if request_type == "order":
        row = db.execute(
            """SELECT o.*, u.full_name AS assignee_name FROM orders o
               LEFT JOIN users u ON u.id = o.assigned_to WHERE o.id = ?""",
            (request_id,),
        ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["reference_code"] = record["order_code"]
        record["related_tickets"] = [
            dict(r)
            for r in db.execute(
                """SELECT id, ticket_code, subject, status, priority FROM tickets
                   WHERE order_code != '' AND UPPER(order_code) = UPPER(?)
                   ORDER BY created_at DESC, id DESC""",
                (record["order_code"],),
            ).fetchall()
        ]
    elif request_type == "ticket":
        row = db.execute(
            """SELECT t.*, u.full_name AS assignee_name FROM tickets t
               LEFT JOIN users u ON u.id = t.assigned_to WHERE t.id = ?""",
            (request_id,),
        ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["reference_code"] = record["ticket_code"]
        record["related_order"] = None
        if record.get("order_code"):
            related = db.execute(
                "SELECT id, order_code, service_item, status FROM orders WHERE UPPER(order_code) = UPPER(?)",
                (record["order_code"],),
            ).fetchone()
            record["related_order"] = dict(related) if related else None
        record["comments"] = [
            dict(r)
            for r in db.execute(
                """SELECT id, author_name, author_role, body, is_internal, created_at
                   FROM ticket_comments WHERE ticket_id = ? ORDER BY created_at ASC, id ASC""",
                (request_id,),
            ).fetchall()
        ]
        record["summary_key_points"] = parse_stored_key_points(record.get("ai_summary_key_points"))
    else:
        return None
    record["request_type"] = request_type
    return record


def allowed_statuses(request_type: str, current: str) -> list[str]:
    """Current status first, followed by permitted next states in lifecycle order."""
    nxt = STATUS_TRANSITIONS[request_type].get(current, set())
    return [s for s in STATUSES_BY_TYPE[request_type] if s == current or s in nxt]


def _resolve_assignee(db: sqlite3.Connection, raw) -> int | None:
    raw = "" if raw is None else str(raw).strip()
    if raw == "":
        return None
    if not raw.isdigit():
        raise InboxError("Invalid agent selected.")
    row = db.execute(
        "SELECT id FROM users WHERE id = ? AND role IN ('agent', 'admin')", (int(raw),)
    ).fetchone()
    if row is None:
        raise InboxError("The selected agent does not exist or is not a support team member.")
    return row["id"]


def update_request(
    db: sqlite3.Connection,
    request_type: str,
    request_id: int,
    *,
    status: str | None = None,
    priority: str | None = None,
    assigned_to="__unchanged__",
    staff_notes: str | None = None,
) -> list[str]:
    """Validate and persist changes on the original order/ticket record.

    Returns a list of human-readable change descriptions (empty if nothing changed).
    Raises InboxError on validation or database failure; nothing is saved in that case.
    """
    if request_type not in REQUEST_TYPES:
        raise InboxError("Unknown request type.")
    table, code_col = ("orders", "order_code") if request_type == "order" else ("tickets", "ticket_code")
    current = db.execute(f"SELECT * FROM {table} WHERE id = ?", (request_id,)).fetchone()
    if current is None:
        raise InboxError("Request not found.")

    updates, changes = {}, []

    if status is not None:
        status = status.strip().lower()
        if status not in STATUSES_BY_TYPE[request_type]:
            raise InboxError(f"'{status}' is not a valid {('order' if request_type == 'order' else 'ticket')} status.")
        if status != current["status"]:
            if status not in STATUS_TRANSITIONS[request_type][current["status"]]:
                raise InboxError(
                    f"Cannot change status from {current['status'].replace('_', ' ')} "
                    f"to {status.replace('_', ' ')}."
                )
            updates["status"] = status
            changes.append(f"status → {status.replace('_', ' ')}")

    if priority is not None:
        priority = priority.strip().lower()
        if priority not in PRIORITIES:
            raise InboxError(f"'{priority}' is not a valid priority.")
        if priority != current["priority"]:
            updates["priority"] = priority
            changes.append(f"priority → {priority}")

    if assigned_to != "__unchanged__":
        new_assignee = _resolve_assignee(db, assigned_to)
        if new_assignee != current["assigned_to"]:
            updates["assigned_to"] = new_assignee
            changes.append("assignment updated" if new_assignee else "unassigned")

    if staff_notes is not None and request_type == "order":
        staff_notes = staff_notes.strip()
        if len(staff_notes) > MAX_NOTE_LENGTH:
            raise InboxError(f"Internal notes must be under {MAX_NOTE_LENGTH} characters.")
        if staff_notes != (current["staff_notes"] or ""):
            updates["staff_notes"] = staff_notes
            changes.append("internal notes updated")

    if not updates:
        return []

    assignments = ", ".join(f"{col} = ?" for col in updates)
    try:
        db.execute(
            f"UPDATE {table} SET {assignments}, updated_at = datetime('now') WHERE id = ?",
            [*updates.values(), request_id],
        )
        db.commit()
    except sqlite3.Error as exc:
        db.rollback()
        raise InboxError(f"Could not save changes to {current[code_col]}. Please try again.") from exc
    return changes


def add_internal_note(db: sqlite3.Connection, ticket_id: int, author, body: str) -> None:
    """Add a private, staff-only note to a ticket (never shown on customer tracking)."""
    body = (body or "").strip()
    if not body:
        raise InboxError("Internal note cannot be empty.")
    if len(body) > MAX_NOTE_LENGTH:
        raise InboxError(f"Internal note must be under {MAX_NOTE_LENGTH} characters.")
    if db.execute("SELECT 1 FROM tickets WHERE id = ?", (ticket_id,)).fetchone() is None:
        raise InboxError("Request not found.")
    try:
        db.execute(
            """INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
               VALUES (?, ?, ?, ?, ?, 1)""",
            (ticket_id, author["id"], author["full_name"], author["role"], body),
        )
        db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
        db.commit()
    except sqlite3.Error as exc:
        db.rollback()
        raise InboxError("Could not save the internal note. Please try again.") from exc

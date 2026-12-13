import os
import sqlite3
from pathlib import Path
from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db() -> sqlite3.Connection:
    """Return a request-scoped SQLite connection."""
    if "db" not in g:
        db_path = current_app.config["DATABASE"]
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


def close_db(e=None) -> None:
    """Close the request-scoped database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_column(db: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Safely add a missing column to an existing SQLite table."""
    existing_cols = {
        row["name"] for row in db.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in existing_cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    """Create database tables from schema.sql and apply safe column migrations."""
    db = get_db()
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    with open(schema_path, "r", encoding="utf-8") as f:
        db.executescript(f.read())
    _ensure_column(db, "users", "company_id", "TEXT NOT NULL DEFAULT 'deskora'")
    _ensure_column(db, "tickets", "company_id", "TEXT NOT NULL DEFAULT 'deskora'")
    _ensure_column(db, "tickets", "sentiment", "TEXT CHECK (sentiment IN ('Angry', 'Neutral', 'Happy'))")
    _ensure_column(db, "tickets", "sentiment_analyzed_at", "TEXT")
    _ensure_column(db, "tickets", "sentiment_text_hash", "TEXT")
    _ensure_column(
        db,
        "tickets",
        "ai_category",
        "TEXT CHECK (ai_category IN ('Billing', 'Delivery', 'Technical', 'Account', 'General'))",
    )
    _ensure_column(db, "tickets", "ai_category_reason", "TEXT")
    _ensure_column(db, "tickets", "ai_category_analyzed_at", "TEXT")
    _ensure_column(db, "tickets", "ai_category_text_hash", "TEXT")
    _ensure_column(db, "tickets", "ai_summary", "TEXT")
    _ensure_column(db, "tickets", "ai_summary_key_points", "TEXT")
    _ensure_column(db, "tickets", "ai_summary_updated_at", "TEXT")
    _ensure_column(db, "tickets", "ai_summary_text_hash", "TEXT")
    _ensure_column(db, "tickets", "is_flagged", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(db, "tickets", "flag_reason", "TEXT")
    _ensure_column(db, "tickets", "flagged_at", "TEXT")
    _ensure_column(db, "ticket_comments", "updated_at", "TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS idx_tickets_company ON tickets (company_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_tickets_flagged ON tickets (is_flagged)")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_ticket_checklist_ticket ON ticket_checklist_items (ticket_id, position, id)"
    )
    db.commit()


def get_public_ticket_comments(db: sqlite3.Connection, ticket_id: int):
    """Return only customer-visible comments (never internal notes) in chronological order."""
    return db.execute(
        """
        SELECT id, ticket_id, author_id, author_name, author_role, body, created_at, updated_at
        FROM ticket_comments
        WHERE ticket_id = ? AND is_internal = 0
        ORDER BY created_at ASC, id ASC
        """,
        (ticket_id,),
    ).fetchall()


def get_internal_notes(db: sqlite3.Connection, ticket_id: int, company_id: str):
    """Return internal team notes scoped to a ticket and company in chronological order."""
    return db.execute(
        """
        SELECT tc.id, tc.ticket_id, tc.author_id, tc.author_name, tc.author_role,
               tc.body, tc.is_internal, tc.created_at, tc.updated_at
        FROM ticket_comments tc
        INNER JOIN tickets t ON tc.ticket_id = t.id
        WHERE tc.ticket_id = ? AND tc.is_internal = 1 AND t.company_id = ?
        ORDER BY tc.created_at ASC, tc.id ASC
        """,
        (ticket_id, company_id),
    ).fetchall()


def get_ticket_checklist_items(db: sqlite3.Connection, ticket_id: int) -> list[dict]:
    """Return a ticket's internal action checklist items ordered by position."""
    rows = db.execute(
        """
        SELECT id, ticket_id, position, step, done, created_at, updated_at
        FROM ticket_checklist_items
        WHERE ticket_id = ?
        ORDER BY position ASC, id ASC
        """,
        (ticket_id,),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "ticket_id": row["ticket_id"],
            "position": row["position"],
            "step": row["step"],
            "done": bool(row["done"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def replace_ticket_checklist_items(
    db: sqlite3.Connection,
    ticket_id: int,
    items: list[dict[str, str]],
) -> list[dict]:
    """Replace all checklist items for a ticket with newly generated unchecked steps."""
    db.execute("DELETE FROM ticket_checklist_items WHERE ticket_id = ?", (ticket_id,))
    db.executemany(
        """
        INSERT INTO ticket_checklist_items (ticket_id, position, step, done)
        VALUES (?, ?, ?, 0)
        """,
        [(ticket_id, idx, item["step"]) for idx, item in enumerate(items)],
    )
    db.commit()
    return get_ticket_checklist_items(db, ticket_id)


def generate_order_code(db: sqlite3.Connection) -> str:
    """Generate the next sequential order code (e.g., ORD-1001)."""
    row = db.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM orders").fetchone()
    next_num = 1001 + int(row["max_id"])
    while db.execute("SELECT 1 FROM orders WHERE order_code = ?", (f"ORD-{next_num}",)).fetchone():
        next_num += 1
    return f"ORD-{next_num}"


def generate_ticket_code(db: sqlite3.Connection) -> str:
    """Generate the next sequential support ticket code (e.g., TCK-2001)."""
    row = db.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM tickets").fetchone()
    next_num = 2001 + int(row["max_id"])
    while db.execute("SELECT 1 FROM tickets WHERE ticket_code = ?", (f"TCK-{next_num}",)).fetchone():
        next_num += 1
    return f"TCK-{next_num}"


def seed_db() -> None:
    """Seed initial DESKORA team accounts, sample orders, problems, and FAQs if empty."""
    db = get_db()
    existing = db.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing > 0:
        return

    # Seed Aydin Team staff + demo customer
    users = [
        ("Mohamad Afifi", "mohamad@deskora.io", generate_password_hash("deskora123"), "admin", "Team Lead & Dashboard"),
        ("Ahmed Abdullah", "ahmed@deskora.io", generate_password_hash("deskora123"), "agent", "Backend & Auth"),
        ("Selim Ahmetoglu", "selim@deskora.io", generate_password_hash("deskora123"), "agent", "Knowledge & FAQ"),
        ("Abdullah F.", "abdullah@deskora.io", generate_password_hash("deskora123"), "agent", "Customer Onboarding"),
        ("Layla Hassan", "customer@example.com", generate_password_hash("customer123"), "customer", "Customer"),
    ]
    db.executemany(
        "INSERT INTO users (full_name, email, password_hash, role, department) VALUES (?, ?, ?, ?, ?)",
        users,
    )

    # Fetch user IDs for relationships
    mohamad_id = db.execute("SELECT id FROM users WHERE email = ?", ("mohamad@deskora.io",)).fetchone()["id"]
    ahmed_id = db.execute("SELECT id FROM users WHERE email = ?", ("ahmed@deskora.io",)).fetchone()["id"]
    selim_id = db.execute("SELECT id FROM users WHERE email = ?", ("selim@deskora.io",)).fetchone()["id"]
    abdullah_id = db.execute("SELECT id FROM users WHERE email = ?", ("abdullah@deskora.io",)).fetchone()["id"]
    customer_id = db.execute("SELECT id FROM users WHERE email = ?", ("customer@example.com",)).fetchone()["id"]

    # Seed realistic customer orders
    orders = [
        (
            "ORD-1001",
            customer_id,
            "Layla Hassan",
            "customer@example.com",
            "+90 555 010 1001",
            "DESKORA Enterprise Onboarding Pack",
            1,
            "Need setup for 15 support agents with SSO and custom SLA routing.",
            "high",
            "processing",
            mohamad_id,
            "Kickoff call scheduled for tomorrow morning.",
        ),
        (
            "ORD-1002",
            None,
            "Omar Yilmaz",
            "omar.yilmaz@acmecorp.com",
            "+90 555 010 2044",
            "Hardware Workstation Bundle",
            3,
            "Three dual-monitor support desk stations delivered to Istanbul office.",
            "medium",
            "pending",
            abdullah_id,
            "Awaiting warehouse confirmation.",
        ),
        (
            "ORD-1003",
            None,
            "Sara Kaya",
            "sara@novatech.io",
            "+90 555 010 3891",
            "Annual Priority Support License",
            1,
            "Renewal for 2026-2027 priority SLA support tier.",
            "low",
            "completed",
            ahmed_id,
            "Invoice paid and license activated.",
        ),
    ]
    db.executemany(
        """
        INSERT INTO orders (
            order_code, customer_id, customer_name, customer_email, customer_phone,
            service_item, quantity, details, priority, status, assigned_to, staff_notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        orders,
    )

    # Seed realistic customer problems/tickets
    tickets = [
        (
            "TCK-2001",
            customer_id,
            "Layla Hassan",
            "customer@example.com",
            "ORD-1001",
            "Account",
            "high",
            "Unable to invite secondary team members",
            "When adding a new agent email to our workspace, the confirmation email never arrives.",
            "in_progress",
            ahmed_id,
        ),
        (
            "TCK-2002",
            None,
            "Omar Yilmaz",
            "omar.yilmaz@acmecorp.com",
            "ORD-1002",
            "Delivery",
            "urgent",
            "Shipping address correction needed urgently",
            "We entered building B instead of building C on order ORD-1002. Please update before dispatch.",
            "open",
            mohamad_id,
        ),
        (
            "TCK-2003",
            None,
            "Dina Farouk",
            "dina@brightlabs.co",
            "",
            "Billing",
            "medium",
            "VAT number missing on monthly invoice",
            "Could the billing team regenerate our November invoice with our registered company VAT ID?",
            "open",
            selim_id,
        ),
        (
            "TCK-2004",
            None,
            "Sara Kaya",
            "sara@novatech.io",
            "ORD-1003",
            "Technical",
            "low",
            "Exporting monthly ticket metrics to CSV",
            "How can we export last quarter's resolved tickets report for our management meeting?",
            "resolved",
            selim_id,
        ),
    ]
    db.executemany(
        """
        INSERT INTO tickets (
            ticket_code, customer_id, customer_name, customer_email, order_code,
            category, priority, subject, description, status, assigned_to
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        tickets,
    )

    # Seed comments on sample tickets
    tck1_id = db.execute("SELECT id FROM tickets WHERE ticket_code = ?", ("TCK-2001",)).fetchone()["id"]
    tck4_id = db.execute("SELECT id FROM tickets WHERE ticket_code = ?", ("TCK-2004",)).fetchone()["id"]
    comments = [
        (
            tck1_id,
            ahmed_id,
            "Ahmed Abdullah",
            "agent",
            "Hi Layla, we are inspecting the SMTP delivery queue for your domain and will update you shortly.",
            0,
        ),
        (
            tck1_id,
            ahmed_id,
            "Ahmed Abdullah",
            "agent",
            "Internal check: SPF record on customer domain is missing our relay IP.",
            1,
        ),
        (
            tck4_id,
            selim_id,
            "Selim Ahmetoglu",
            "agent",
            "Hi Sara, you can query /api/tickets or use the Team Dashboard filter view. We also added this to our FAQ!",
            0,
        ),
    ]
    db.executemany(
        """
        INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        comments,
    )

    # Seed FAQs
    faqs = [
        (
            "How do I submit a new order to the DESKORA team?",
            "Click 'Place Order' in the top navigation bar, fill in your contact details, service or product item, quantity, and priority. You will immediately receive an order tracking code (e.g., ORD-1004).",
            "Orders",
            1,
            selim_id,
        ),
        (
            "How can I report a problem with an existing order?",
            "Use the 'Report Problem' page and include your order reference code (such as ORD-1001). Our support team will automatically link the ticket to your order and assign an agent.",
            "Support & Problems",
            1,
            selim_id,
        ),
        (
            "How do I track the status of my order or support ticket?",
            "Visit the 'Track Request' page and enter your reference code (ORD-xxxx or TCK-xxxx). You can see real-time status updates, assigned agent details, and team replies without needing to call support.",
            "Tracking",
            1,
            selim_id,
        ),
        (
            "What are DESKORA's support response times by priority?",
            "Urgent issues are prioritized within 1 hour, High priority within 4 hours, Medium within 1 business day, and Low priority within 2 business days.",
            "General",
            1,
            mohamad_id,
        ),
        (
            "Do I need an account to submit an order or ticket?",
            "No! Guests can submit orders and report problems immediately and track them with their reference code. Creating an account lets you view all your past orders and tickets in one profile page.",
            "Account",
            1,
            ahmed_id,
        ),
    ]
    db.executemany(
        """
        INSERT INTO faqs (question, answer, category, is_published, created_by)
        VALUES (?, ?, ?, ?, ?)
        """,
        faqs,
    )
    db.commit()


def init_app(app) -> None:
    """Register database teardown and CLI init command with the Flask app."""
    app.teardown_appcontext(close_db)

    @app.cli.command("init-db")
    def init_db_command():
        """Initialize the database and load seed data."""
        init_db()
        seed_db()
        print("DESKORA database initialized and seeded.")

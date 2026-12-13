-- DESKORA Support System - Version 0 Database Schema

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'agent', 'admin')),
    department TEXT DEFAULT 'General',
    company_id TEXT NOT NULL DEFAULT 'deskora',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT NOT NULL UNIQUE,
    customer_id INTEGER,
    customer_name TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    customer_phone TEXT DEFAULT '',
    service_item TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    details TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'cancelled')),
    assigned_to INTEGER,
    staff_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY (assigned_to) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_code TEXT NOT NULL UNIQUE,
    customer_id INTEGER,
    customer_name TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    order_code TEXT DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Technical' CHECK (category IN ('Technical', 'Billing', 'Delivery', 'Account', 'Other')),
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    assigned_to INTEGER,
    company_id TEXT NOT NULL DEFAULT 'deskora',
    sentiment TEXT CHECK (sentiment IN ('Angry', 'Neutral', 'Happy')),
    sentiment_analyzed_at TEXT,
    sentiment_text_hash TEXT,
    ai_category TEXT CHECK (ai_category IN ('Billing', 'Delivery', 'Technical', 'Account', 'General')),
    ai_category_reason TEXT,
    ai_category_analyzed_at TEXT,
    ai_category_text_hash TEXT,
    ai_summary TEXT,
    ai_summary_key_points TEXT,
    ai_summary_updated_at TEXT,
    ai_summary_text_hash TEXT,
    is_flagged INTEGER NOT NULL DEFAULT 0,
    flag_reason TEXT,
    flagged_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY (assigned_to) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS ticket_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    author_id INTEGER,
    author_name TEXT NOT NULL,
    author_role TEXT NOT NULL DEFAULT 'agent',
    body TEXT NOT NULL,
    is_internal INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT,
    FOREIGN KEY (ticket_id) REFERENCES tickets (id) ON DELETE CASCADE,
    FOREIGN KEY (author_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS faqs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'General',
    is_published INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS smart_trigger_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    comment_id INTEGER,
    event_type TEXT NOT NULL CHECK (event_type IN ('ticket_created', 'customer_message')),
    message_hash TEXT NOT NULL,
    sentiment TEXT CHECK (sentiment IN ('Angry', 'Neutral', 'Happy')),
    action_taken TEXT NOT NULL DEFAULT 'none',
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('completed', 'skipped', 'failed')),
    error_code TEXT,
    company_id TEXT NOT NULL DEFAULT 'deskora',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (ticket_id) REFERENCES tickets (id) ON DELETE CASCADE,
    FOREIGN KEY (comment_id) REFERENCES ticket_comments (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ticket_checklist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    step TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (ticket_id) REFERENCES tickets (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status);
CREATE INDEX IF NOT EXISTS idx_orders_code ON orders (order_code);
CREATE INDEX IF NOT EXISTS idx_orders_assigned ON orders (assigned_to);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets (status);
CREATE INDEX IF NOT EXISTS idx_tickets_code ON tickets (ticket_code);
CREATE INDEX IF NOT EXISTS idx_ticket_comments_ticket_internal ON ticket_comments (ticket_id, is_internal);
CREATE INDEX IF NOT EXISTS idx_tickets_assigned ON tickets (assigned_to);
CREATE INDEX IF NOT EXISTS idx_tickets_created ON tickets (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_smart_trigger_ticket ON smart_trigger_events (ticket_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ticket_checklist_ticket ON ticket_checklist_items (ticket_id, position, id);
CREATE INDEX IF NOT EXISTS idx_faqs_category ON faqs (category);

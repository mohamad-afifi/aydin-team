# DESKORA Support System (Version 0)

**Team:** Aydin Team  
A full-stack customer support & operations application built collaboratively on GitHub. **DESKORA** enables customers to submit orders and report problems while giving the support team a unified workspace to triage, assign, respond, and maintain a public FAQ knowledge base.

---

## Tech Stack & Architecture

- **Backend:** Python 3.11+ & Flask (App Factory + Modular Blueprints)
- **Database:** SQLite (`instance/deskora.db`) with relational schema (`users`, `orders`, `tickets`, `ticket_comments`, `faqs`)
- **Authentication:** Session-based auth with Werkzeug password hashing & role-based access (`customer`, `agent`, `admin`)
- **Frontend:** Server-rendered Jinja2 templates + responsive CSS design system + interactive JavaScript
- **API:** JSON REST endpoints under `/api/*`
- **Testing:** `pytest` automated end-to-end test suite

---

## Project Structure & Team Ownership

```text
aydin-team/
├── run.py                       # Application entry point
├── requirements.txt             # Python dependencies
├── pyproject.toml               # Project & pytest configuration
├── .env.example                 # Environment variable template
├── deskora/
│   ├── __init__.py              # Flask app factory & blueprint wiring
│   ├── config.py                # Development / Testing / Production configs
│   ├── database.py              # SQLite helpers, code generators, seed data
│   ├── schema.sql               # Database tables & indexes
│   ├── landing/                 # Landing Page & Order/Problem intake (Abdullah F.)
│   ├── auth/                    # User Authentication & Roles (Ahmed Abdullah)
│   ├── faq/                     # FAQ Help Center & Management (Selim Ahmetoğlu)
│   ├── dashboard/               # Team Dashboard: Orders & Problems (Mohamad Afifi)
│   ├── api/                     # JSON REST API (/api/health, /stats, /orders, /tickets, /faqs)
│   ├── templates/               # Jinja2 HTML views grouped by module
│   └── static/                  # CSS design system & client-side JavaScript
└── tests/                       # Automated pytest suite
```

---

## Quick Start (Local Development)

### 1. Create and activate the virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate   # macOS / Linux
# .venv\Scripts\activate    # Windows
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. (Optional) Configure environment variables
```bash
cp .env.example .env
```

### 4. Run the application
The SQLite database (`instance/deskora.db`) is automatically initialized and seeded on first startup:
```bash
python run.py
```
Open **http://127.0.0.1:5050** in your browser.

### 5. Run automated tests
```bash
pytest -v
```

---

## Demo Accounts (Version 0 Seed Data)

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| **Admin (Team Lead)** | Mohamad Afifi | `mohamad@deskora.io` | `deskora123` |
| **Support Agent** | Ahmed Abdullah | `ahmed@deskora.io` | `deskora123` |
| **Support Agent** | Selim Ahmetoğlu | `selim@deskora.io` | `deskora123` |
| **Support Agent** | Abdullah F. | `abdullah@deskora.io` | `deskora123` |
| **Customer** | Layla Hassan | `customer@example.com` | `customer123` |

---

## Key Routes & API Endpoints

- **Public Customer Portal:**
  - `GET /` — DESKORA Landing Page & live stats
  - `GET/POST /submit-order` — Submit a customer order (returns `ORD-xxxx`)
  - `GET/POST /report-problem` — Report a customer problem (returns `TCK-xxxx`)
  - `GET /track?code=ORD-1001` — Live tracking for orders & support tickets
  - `GET /faq/` — Searchable public FAQ Help Center
- **Authentication:**
  - `GET/POST /auth/login`, `/auth/register`, `/auth/logout`, `/auth/profile`
- **Support Team Dashboard (Agent/Admin):**
  - `GET /dashboard/` — Metrics overview & team workload
  - `GET/POST /dashboard/orders` & `/dashboard/orders/<id>` — Manage customer orders
  - `GET/POST /dashboard/tickets` & `/dashboard/tickets/<id>` — Triage problems, assign agents, post replies/internal notes
  - `GET/POST /faq/manage` — Create, edit, publish, and delete FAQs
- **JSON REST API:**
  - `GET /api/health` | `GET /api/stats` | `GET /api/faqs`
  - `GET/POST /api/orders` | `GET/POST /api/tickets`
  - `POST /api/sentiment/analyze` — Staff-only AI Sentiment Analysis powered by Google Gemini (see [docs/SENTIMENT_ANALYSIS.md](docs/SENTIMENT_ANALYSIS.md))

---

## Team Members

### Abdullah F.
- **Role:** Code Writing
- **Chosen Feature:** Landing Page (`deskora/landing/`, `deskora/templates/landing/`)

### Ahmed Abdullah
- **Role:** Backend Developer
- **Chosen Feature:** User Authentication (`deskora/auth/`, `deskora/templates/auth/`)

### Selim Ahmetoğlu
- **Role:** Developer
- **Chosen Feature:** FAQ Management (`deskora/faq/`, `deskora/templates/faq/`)

### Mohamad Afifi
- **Role:** Team Leader & Project Coordinator
- **Chosen Feature:** Team Dashboard (`deskora/dashboard/`, `deskora/templates/dashboard/`)

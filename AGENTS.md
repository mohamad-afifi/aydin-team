# AGENTS.md

## 1. Project Overview

DESKORA is a customer support and operations application. Customers can submit and track orders and support problems. Support staff can triage and assign requests, respond to tickets, and maintain a public FAQ.

**Confirmed technologies:** Python 3.11+, Flask, Werkzeug, SQLite, Jinja2 templates, CSS, browser-side JavaScript, and pytest. The pinned Python dependencies are listed in `requirements.txt`.

## 2. Architecture

**Confirmed architecture:** `deskora.create_app()` in `deskora/__init__.py` is the Flask application factory. It loads configuration, registers database lifecycle hooks, initializes and seeds the database, loads the current session user, and registers feature blueprints.

- Feature routes are organized as Flask blueprints under `deskora/`: `landing`, `auth`, `faq`, `dashboard`, `inbox`, and `api`. The inbox blueprint is mounted at `/dashboard/inbox`; JSON API routes are mounted at `/api`.
- The frontend uses server-rendered Jinja2 templates in `deskora/templates/`, with CSS and JavaScript assets in `deskora/static/`.
- Backend request handlers and inbox business logic are in Python. There is no separate frontend build system documented in the repository.
- The JSON API provides health, statistics, FAQ, order, and ticket endpoints. The inbox also provides staff-only JSON endpoints.
- SQLite access is implemented in `deskora/database.py`; table definitions and indexes are in `deskora/schema.sql`.
- Authentication uses Flask sessions, Werkzeug password hashing, and role checks for customers, agents, and admins.

## 3. Repository Structure

- `run.py` — loads optional local `.env` values, creates the app, and starts the development server.
- `pyproject.toml` — package metadata and pytest configuration.
- `requirements.txt` — pinned runtime and test dependencies.
- `.env.example` — environment variable names and example configuration; do not copy values into code or documentation.
- `deskora/__init__.py` — app factory and blueprint registration.
- `deskora/config.py` — development, testing, and production configuration classes.
- `deskora/database.py` and `deskora/schema.sql` — SQLite connection, initialization, seed helpers, schema, and indexes.
- `deskora/landing/` — public landing page, order submission, problem reporting, and tracking routes.
- `deskora/auth/` — registration, login, profile, and authorization decorators.
- `deskora/faq/` — public FAQ and staff FAQ management routes.
- `deskora/dashboard/` — staff dashboard and order/ticket management routes.
- `deskora/inbox/` — unified support inbox routes and service logic. Orders and tickets remain in their existing tables.
- `deskora/api/` — JSON API routes.
- `deskora/templates/` — shared and feature-specific Jinja2 pages, including inbox views.
- `deskora/static/` — CSS stylesheets and client-side JavaScript.
- `tests/conftest.py` — pytest app/client fixtures and login helper.
- `tests/test_deskora.py` and `tests/test_inbox.py` — application and inbox tests.
- `instance/` — local instance data, including the SQLite database; database files are ignored by Git.

## 4. Development Setup and Commands

**Documented project commands:**

```bash
python3 -m venv .venv
source .venv/bin/activate       # macOS / Linux
# .venv\Scripts\activate       # Windows
pip install -r requirements.txt
python run.py
pytest -v
```

The README documents the local server at `http://127.0.0.1:5050`. `run.py` defaults to port 5050 and reads `PORT` and `FLASK_DEBUG` from the environment. The README says SQLite is initialized and seeded on startup; the app factory confirms this. Do not include secret values in commands or committed files.

## 5. Coding Guidelines

**Recommendations based on existing code:**

- Use the existing Python style: four-space indentation, descriptive `snake_case` names, focused functions, and module docstrings where appropriate.
- Keep HTTP routes in their feature blueprint. Put reusable inbox business logic in its service module; keep database helpers in `deskora/database.py` when they are shared.
- Use parameterized SQLite queries, Flask request/config/session APIs, and `url_for` for internal route links.
- Render pages with the existing Jinja2 templates and shared base template. Keep styling in the existing CSS assets and client-side behavior in the existing JavaScript asset unless the feature requires otherwise.
- Preserve the current modular Flask architecture and conventions. Avoid adding a frontend framework or new layers without a demonstrated need.

## 6. Database Guidelines

**Confirmed behavior:** The application uses SQLite. `get_db()` creates a request-scoped connection, enables foreign keys, and sets rows to `sqlite3.Row`. `init_db()` applies `deskora/schema.sql` and includes limited safe column additions; the app factory initializes the database and seeds it at startup unless `SKIP_SEED` is set.

**Recommendations:** Preserve existing user and operational data. Avoid deleting, replacing, or reseeding a populated database as part of routine changes. Keep queries parameterized and maintain foreign-key and index conventions. Make schema changes only when needed, update initialization/migration handling deliberately, and consider existing database compatibility before changing tables. Use the testing configuration and temporary databases for tests.

## 7. Testing Guidelines

**Confirmed structure:** Tests use pytest. `tests/conftest.py` creates an app configured with a temporary SQLite database and provides a Flask test client. Tests are grouped into general application coverage and inbox coverage.

**Recommendation:** Add or update relevant pytest coverage for behavior changes, especially route permissions, persistence, validation, and public-versus-internal ticket content. Run `pytest -v` for the full suite and report which tests were run. Do not claim tests passed unless they were actually executed.

## 8. Security Guidelines

**Recommendations grounded in the current authentication model:**

- Preserve session-based authentication and the existing login/staff role checks. Apply staff authorization to staff-only routes and data.
- Continue storing password hashes using Werkzeug; never log or expose passwords, hashes, session secrets, or other credentials.
- Keep secrets out of source control and generated reports. Use environment configuration for local secrets; never reproduce secret values from `.env` or `.env.example`.
- Use parameterized SQL and keep internal ticket notes separate from customer-visible comments.
- Validate and constrain redirects and user-supplied values when handling them in routes.

## 9. Important Rules for AI Agents

- Inspect relevant code and documentation before making changes; use the repository as the source of truth.
- Do not assume undocumented features, architecture, or commands exist.
- Avoid introducing dependencies unless a change requires them.
- Do not modify unrelated files or overwrite existing data.
- Follow the project’s current architecture and conventions.
- Explain significant changes and report the tests or checks performed, including when none were run.

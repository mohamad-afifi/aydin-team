# Abdullah's AGENTS.md Contribution

This file contains only Abdullah's assigned contribution to the shared
Deskora `AGENTS.md`. It is intended to be reviewed and combined with the
other teammates' sections during the final merge.

## 1. Product

DESKORA is a customer support and operations application.

-   **Customers** can submit and track orders and support problems.
-   **Support staff** can manage orders and tickets, assign requests,
    send replies, add internal notes, and maintain FAQs.
-   The application brings customer requests and staff support work into
    one system.

**Target buyer:** The available project documentation does not
explicitly identify who purchases Deskora. Confirm this with the team
before the final `AGENTS.md` is merged; do not present an assumed buyer
as a confirmed fact.

## 4. Tech & Structure

### Technologies

Deskora uses:
- **Python 3.11+** — Main programming language.
- **Flask** — Backend web framework.
- **Werkzeug** — Authentication and web utilities.
- **SQLite** — Database.
- **Jinja2** — HTML templates.
- **CSS and JavaScript** — Frontend styling and browser-side behavior.
- **pytest** — Automated testing.

### Main project structure

- `run.py` — Starts the Flask application.
- `pyproject.toml` — Project metadata and pytest configuration.
- `requirements.txt` — Python dependencies.
- `.env.example` — Example environment variable names and configuration.
- `deskora/` — Main application package.
- `tests/` — Automated application tests.
- `instance/` — Local application data, including the SQLite database.

### Backend structure (`deskora/`)

- `__init__.py` — Creates the Flask application using `create_app()` and registers the feature blueprints.
- `config.py` — Contains application configuration for development, testing, and production.
- `database.py` — Handles SQLite connections, initialization, and seed data.
- `schema.sql` — Defines database tables and indexes.

Feature folders:

- `landing/` — Public landing page, order submission, problem reporting, and request tracking.
- `auth/` — Registration, login, logout, profiles, and authorization.
- `faq/` — Public FAQ and staff FAQ management.
- `dashboard/` — Staff dashboard and order/ticket management.
- `inbox/` — Unified Support Inbox routes and business logic.
- `api/` — JSON API endpoints.

### Frontend structure

- `deskora/templates/` — Jinja2 HTML templates, organized by application feature.
- `deskora/static/` — CSS and JavaScript files:
  - `style.css`
  - `landing.css`
  - `login.css`
  - `app.js`

### Database and data storage

- Deskora uses SQLite to store application data.
- `deskora/schema.sql` defines five tables: `users`, `orders`, `tickets`, `ticket_comments`, and `faqs`.
- `deskora/database.py` manages database connections and initialization.
- The default local database file is `instance/deskora.db`.
- Database files and the `instance/` directory are ignored by Git.

The Unified Support Inbox brings order and ticket records together for staff without replacing the existing database tables.

### Tests

- `tests/conftest.py` — Provides pytest fixtures and login helpers.
- `tests/test_deskora.py` — Tests general application functionality.
- `tests/test_inbox.py` — Tests Unified Support Inbox functionality.

The project uses pytest to run its automated tests.

## 7. Rules for the agent

-   Inspect the relevant repository files and documentation before
    planning or changing anything. Treat the repository as the source of
    truth.
-   If a requirement, feature, file location, or behavior is unclear,
    ask or investigate; do not invent project details.
-   Before making changes, explain the plan and identify the files
    likely to be affected. Wait for approval when the task or requested
    scope is unclear.
-   Make only the changes needed for the requested task. Do not modify
    unrelated files or overwrite existing user data.
-   Follow Deskora's existing Flask, blueprint, Jinja2, SQLite, CSS, and
    JavaScript structure and conventions. Do not introduce a new
    framework, layer, or dependency without a clear need.
-   Preserve authentication, authorization, data validation, and
    customer-versus-staff visibility rules. Keep internal notes private
    from customers.
-   Keep credentials and secret values out of source code,
    documentation, logs, and commits. Never copy secret values from
    `.env` or `.env.example`.
-   Use parameterized SQL queries; do not build SQL statements by
    inserting untrusted user input.
-   Add or update relevant tests when behavior changes. Run the
    appropriate checks when possible and clearly report exactly what was
    and was not run.
-   Do not claim that a change or test succeeded unless it has actually
    been verified.
-   Keep instructions and explanations concise, practical, and specific
    to the repository.

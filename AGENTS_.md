# Deskora AGENTS.md Contributions

This file combines the available contributions for the shared Deskora
`AGENTS.md`. Sections 3 and 5 are not yet provided and are marked as missing.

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

## 2. Users & Channels

### User Roles

Deskora supports three account roles:

- **Customer:** Can submit orders, report problems, track requests, view published FAQs, and access their account profile.
- **Agent:** Can manage orders and tickets, assign requests, update statuses and priorities, reply to tickets, add internal notes, and manage FAQs.
- **Admin:** Has the same core staff functionality as an agent, with additional permission to delete another staff member's internal ticket notes within their own company. Ticket access is company-scoped.

**Guests:** Visitors without an account can access public pages, submit orders and problem reports, track requests, browse FAQs, and access sign-in or registration.

### Communication Channels

- **Website portal:** Customers submit orders through `/submit-order`.
- **Report Problem form:** Customers create trackable support tickets through `/report-problem`.
- **Request tracking:** Customers check request status through `/track`.
- **In-app replies:** Staff can post public ticket replies visible to customers.
- **Internal notes:** Staff can communicate internally through private ticket notes.
- **JSON API:** Provides order and ticket operations and other application endpoints.

### Channels Not Implemented

- **Email:** Email addresses are collected and stored, but email delivery is not implemented.
- **WhatsApp:** No WhatsApp integration was found.

The Report Problem form serves as Deskora's implemented help/support form.

## 3. Missing

Section content has not yet been provided.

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

## 5. Missing

Section content has not yet been provided.

## 6. Team Workflow

Each team member works on their own branch and commits their changes to that branch:

- Mohamad Afifi (team leader) — `Afifi.agent.md`
- Abdullah — `Abdullah`
- Selim — `mohamad-afifi/selim`
- Ahmed — `docs/ahmed-on-abdullah`

The team reviews contributions before merging them into `main`. After merging, the team checks the final root `AGENTS.md` to ensure all seven assignment sections are included.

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

## 8. AI Features

All AI features in Deskora run strictly on the Flask backend (`deskora/ai/`), read API keys from `.env` (gitignored, never exposed to the browser), parse structured JSON responses from the AI provider, handle failures gracefully without crashing, and keep a human agent in control of sending customer replies.

| Feature | Built By | Branch | Provider & Model | Status / Shoot-out Outcome |
| :--- | :--- | :--- | :--- | :--- |
| **Sentiment Analysis** (Angry / Neutral / Happy badge) | Mohamad Afifi | `ai/sentiment-analysis` | Google Gemini (`gemini-3.5-flash-lite`) | Merged into `main` (no shoot-out) |
| **Auto-Category** (Billing, Delivery, Technical, Account, Other) | Ahmed Abdullah | `ai/ahmed-autocategory` | Google Gemini (`gemini-3.5-flash-lite`) | Merged into `main` (PR #6) |
| **Translate** (Reply in the customer's language + translate customer ticket) | Selim Ahmetoğlu | `ai/selim-translate` | Google Gemini (`gemini-3.5-flash-lite`) | Merged into `main` (PR #7) |
| **Draft Reply** (AI-suggested reply the agent edits before sending) | Selim Ahmetoğlu | `ai/selim-draft-reply` | Google Gemini (`gemini-3.5-flash-lite`) | Open PR into `main` |

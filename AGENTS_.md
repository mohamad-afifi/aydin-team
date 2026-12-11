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

# Smart Trigger — Automated AI Workflow

Deskora's **Smart Trigger** automatically detects incoming customer ticket messages, classifies their emotional sentiment using the existing **Google Gemini** Sentiment Analysis service, and flags tickets needing urgent staff attention whenever **Angry** sentiment is detected.

---

## How It Works

```text
Customer submits new ticket (/report-problem or POST /api/tickets)
   OR sends a follow-up message (/track/<code>/message or POST /api/tickets/<id>/messages)
  -> Ticket / message is saved & committed to SQLite first
  -> Backend Smart Trigger (deskora/ai/smart_trigger.py) checks deduplication table
  -> Calls deskora/ai/sentiment.py -> Google Gemini API (gemini-3.5-flash-lite)
  -> Updates tickets.sentiment + logs smart_trigger_events
  -> If sentiment == "Angry": sets is_flagged = 1, flag_reason, flagged_at
  -> Staff see "Flagged" badge across Dashboard, Tickets List (with Flagged filter), Ticket Detail, and Unified Inbox
```

---

## Key Guarantees & Rules

- **No automated customer replies:** Smart Trigger never sends replies to customers; human agents remain responsible for all customer communication.
- **Non-blocking reliability:** Ticket creation and customer messaging always commit first. If `GEMINI_API_KEY` is missing, Gemini times out, hits rate limits, or returns an error, the failure is safely recorded in `smart_trigger_events` (`status='failed'`) without interrupting the user's ticket or message.
- **Duplicate prevention:** Each `(ticket_id, comment_id, message_hash)` is checked against `smart_trigger_events` so the same message is never analyzed or triggered twice.
- **Staff-only & company-scoped:** Flag status (`is_flagged`, `flag_reason`, `flagged_at`) and trigger logs (`GET /api/tickets/<id>/triggers`) are enforced by `@staff_required` and `company_id` isolation, and are never shown on public `/track` pages.
- **Manual Sentiment Analysis preserved:** Existing manual **Analyze Sentiment** / **Re-analyze** (`POST /api/sentiment/analyze`) continues working as before, and staff can clear a flag (`POST /dashboard/tickets/<id>/clear-flag`) after addressing the customer.

---

## Key Files

- `deskora/ai/smart_trigger.py` — Smart Trigger engine, deduplication, safe error handling, and trigger audit log queries
- `deskora/schema.sql` & `deskora/database.py` — `is_flagged`, `flag_reason`, `flagged_at` on `tickets`, plus `smart_trigger_events` table
- `deskora/landing/routes.py` & `deskora/templates/landing/track.html` — Triggers on `/report-problem` and new customer follow-up messages (`/track/<ticket_code>/message`)
- `deskora/api/routes.py` — Triggers on `POST /api/tickets`, new `POST /api/tickets/<id>/messages`, and staff-only `GET /api/tickets/<id>/triggers`
- `deskora/dashboard/routes.py`, `deskora/inbox/service.py`, and staff templates — Flagged badges, `flagged=1` filter, urgent banner, and **Clear Flag** button
- `tests/test_smart_trigger.py` — Automated unit & integration tests

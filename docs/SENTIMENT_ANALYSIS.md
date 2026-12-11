# AI Sentiment Analysis (Google Gemini)

Deskora includes an AI-powered **Sentiment Analysis** assistant for support staff. It analyzes customer ticket messages using **Google Gemini** and classifies each message into one of three clear emotional categories:

- **Angry** (Red badge) — frustrated, dissatisfied, or complaining customers
- **Neutral** (Gray badge) — normal questions, status checks, or informational requests
- **Happy** (Green badge) — satisfied, appreciative, or positive customers

Sentiment Analysis is an **internal assistant for human support agents**. It never sends automated replies to customers and is never displayed on the public `/track` page.

---

## Architecture

All Gemini communication happens exclusively on the Flask backend:

```text
Browser UI (Ticket Detail / Unified Inbox)
  -> POST /api/sentiment/analyze (authenticated staff session)
  -> Deskora Backend (deskora/ai/sentiment.py + google-genai Python SDK)
  -> Google Gemini API (gemini-3.5-flash-lite with Flash fallbacks)
  -> Validated JSON stored in SQLite (tickets.sentiment)
  -> Browser UI updates badge
```

### Key Files
- `deskora/ai/sentiment.py` — Gemini SDK client, prompt-injection defense, structured JSON schema validation, model fallback, and error mapping
- `deskora/api/routes.py` — Staff-only `POST /api/sentiment/analyze` endpoint with company isolation, per-user rate limiting, and saved-result caching
- `deskora/schema.sql` & `deskora/database.py` — `sentiment`, `sentiment_analyzed_at`, and `sentiment_text_hash` columns on `tickets`
- `deskora/templates/dashboard/ticket_detail.html`, `deskora/templates/inbox/detail.html`, `deskora/templates/dashboard/tickets.html` — Sentiment badges and **Analyze Sentiment** / **Re-analyze** controls
- `deskora/static/css/style.css` & `deskora/static/js/app.js` — Badge styling, loading state, and backend API calls
- `tests/test_sentiment.py` — Automated test suite

---

## Obtaining & Configuring a Gemini API Key

1. Visit **Google AI Studio**: https://aistudio.google.com/api-keys
2. Sign in with your Google account and create an API key.
3. Copy `.env.example` to `.env` in the project root (if you do not already have a `.env` file):
   ```bash
   cp .env.example .env
   ```
4. Open `.env` and set your key:
   ```env
   GEMINI_API_KEY=your_real_gemini_api_key_here
   ```
   *(Optional)* You can override the Gemini Flash model with `GEMINI_MODEL=` (default: `gemini-3.5-flash-lite`, with automatic fallback to `gemini-2.5-flash-lite`, `gemini-2.5-flash`, and `gemini-3.8-flash` if a model code is unavailable).

---

## Running Locally

1. Activate the virtual environment and install dependencies:
   ```bash
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Start the Flask server:
   ```bash
   python run.py
   ```
3. Open **http://127.0.0.1:5050/auth/login** and sign in with a staff account (for example, `mohamad@deskora.io` / `deskora123`).
4. Open any ticket under **Problems & Tickets** (`/dashboard/tickets/1`) or **Unified Inbox** (`/dashboard/inbox/ticket/1`) and click **Analyze Sentiment**.
5. Once analyzed, the badge is saved in SQLite and reused automatically; click **Re-analyze** whenever you want a fresh Gemini check.

---

## Testing

### Automated Tests (Mocked Gemini Responses)
Run the full pytest suite (including all sentiment analysis unit, error-handling, caching, authorization, and security tests):

```bash
.venv/bin/pytest -v
```

### Live End-to-End Verification (Requires Real `GEMINI_API_KEY`)
Once you place a real key in `.env`:
1. Start the app (`python run.py`) and sign in as a staff agent.
2. Create or open tickets containing:
   - An angry message (e.g., *"I am extremely disappointed! My order has not arrived, and nobody is helping me."*) → expect **Angry** (Red)
   - A neutral message (e.g., *"Hello, I would like to know the status of my order."*) → expect **Neutral** (Gray)
   - A happy message (e.g., *"Thank you so much! Your service was excellent, and I am very happy."*) → expect **Happy** (Green)
   - A message in another language (e.g., Arabic, Turkish, or Spanish)
3. Open browser DevTools → Network tab and confirm requests go only to `/api/sentiment/analyze` and never expose `GEMINI_API_KEY`.

---

## Security Precautions

- **Backend-only key usage:** `GEMINI_API_KEY` is read strictly on the Python backend and is never sent to templates, static JS, JSON responses, or logs.
- **Git protection:** `.gitignore` excludes `.env` and `.env.*` while preserving `.env.example`. Never commit `.env` or paste real keys into code, docs, or issues.
- **Staff & company authorization:** `POST /api/sentiment/analyze` requires an authenticated `agent` or `admin` session and enforces `company_id` isolation on tickets.
- **Untrusted input protection:** Customer messages are length-limited (5,000 characters), delimiter-escaped, and classified with strict structured JSON output and no tool execution.
- **Abuse prevention:** Per-user request rate limiting (20 requests/minute) and text-hash caching prevent redundant Gemini API calls.

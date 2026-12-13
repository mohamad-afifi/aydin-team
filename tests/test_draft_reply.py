import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from deskora.api import routes as api_routes
from deskora.database import get_db
from tests.conftest import login


def _make_mock_client(return_text: str | None = None, side_effect=None):
    """Build a mock google.genai.Client returning controlled structured JSON or raising errors."""
    mock_client = MagicMock()
    if side_effect is not None:
        mock_client.models.generate_content.side_effect = side_effect
    else:
        mock_client.models.generate_content.return_value = SimpleNamespace(text=return_text)
    return mock_client


def _create_ticket(app, subject: str, description: str, company_id: str = "deskora") -> int:
    with app.app_context():
        db = get_db()
        cursor = db.execute(
            """
            INSERT INTO tickets (
                ticket_code, customer_name, customer_email, order_code,
                category, priority, status, subject, description, company_id
            ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
            """,
            (
                f"TCK-{abs(hash(subject + description)) % 8000 + 2000}",
                "Layla Hassan",
                "customer@example.com",
                "ORD-1001",
                "Delivery",
                "high",
                subject,
                description,
                company_id,
            ),
        )
        db.commit()
        return int(cursor.lastrowid)


def test_draft_reply_generates_json_and_never_auto_sends(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(
        app,
        subject="Order ORD-1001 is delayed",
        description="My shipment has been stuck for 4 days. Can you check what happened?",
    )
    login(client, "selim@deskora.io", "deskora123")

    with app.app_context():
        db = get_db()
        before_count = db.execute(
            "SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()[0]

    payload_json = json.dumps(
        {
            "draft": "Hello Layla, we apologize for the delay on order ORD-1001. Our team is checking with the carrier now and will update you as soon as possible.",
            "detected_language": "English",
            "tone": "empathetic",
        }
    )
    mock_client = _make_mock_client(payload_json)

    with patch("deskora.ai.draft_reply.genai.Client", return_value=mock_client) as client_cls:
        resp = client.post(
            "/api/draft-reply",
            json={"ticket_id": ticket_id, "tone": "empathetic"},
        )

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ticket_id"] == ticket_id
    assert data["detected_language"] == "English"
    assert data["tone"] == "empathetic"
    assert "ORD-1001" in data["draft"]
    assert "test-only-dummy-key" not in json.dumps(data)
    assert client_cls.call_args.kwargs["api_key"] == "test-only-dummy-key"

    # Human must still press Send — AI draft must never insert a comment.
    with app.app_context():
        db = get_db()
        after_count = db.execute(
            "SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()[0]
    assert after_count == before_count


def test_draft_reply_real_looking_ticket_scenarios(app, client):
    """Test angry, calm, long, and non-English ticket scenarios."""
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "selim@deskora.io", "deskora123")

    scenarios = [
        (
            "UNACCEPTABLE DELAY!",
            "This is ridiculous! I paid for express delivery on ORD-1001 and nobody replied for 5 days!",
            "empathetic",
            "English",
            "We sincerely apologize for the frustrating delay on ORD-1001.",
        ),
        (
            "Invoice copy please",
            "Hi team, could you send me a PDF copy of my invoice for ORD-1001? Thanks!",
            "concise",
            "English",
            "Of course, we are checking your invoice for ORD-1001 and will share it shortly.",
        ),
        (
            "Detailed delivery issue",
            ("We ordered 15 units for our office rollout and tracking stopped updating at the regional hub. " * 25),
            "professional",
            "English",
            "Thank you for sharing these details. Our team is reviewing your shipment status now.",
        ),
        (
            "تأخر وصول الطلب",
            "مرحباً، طلبي رقم ORD-1001 متأخر منذ أسبوع ولم أتلق أي تحديث.",
            "empathetic",
            "Arabic",
            "مرحباً ليلى، نعتذر عن التأخير في طلبك ORD-1001 ونتابع الشحنة حالياً.",
        ),
    ]

    for subject, description, tone, lang, draft_text in scenarios:
        ticket_id = _create_ticket(app, subject=subject, description=description)
        mock_client = _make_mock_client(
            json.dumps(
                {
                    "draft": draft_text,
                    "detected_language": lang,
                    "tone": tone,
                },
                ensure_ascii=False,
            )
        )
        with patch("deskora.ai.draft_reply.genai.Client", return_value=mock_client):
            resp = client.post(
                "/api/draft-reply",
                json={"ticket_id": ticket_id, "tone": tone},
            )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["detected_language"] == lang
        assert data["tone"] == tone
        assert data["draft"] == draft_text


def test_draft_reply_uses_public_comments_and_never_internal_notes(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Account login", description="Cannot sign in.")

    with app.app_context():
        db = get_db()
        db.execute(
            """
            INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
            VALUES (?, 1, 'Mohamad Afifi', 'admin', 'PUBLIC_FOLLOWUP_VISIBLE_TO_CUSTOMER', 0)
            """,
            (ticket_id,),
        )
        db.execute(
            """
            INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
            VALUES (?, 1, 'Mohamad Afifi', 'admin', 'SECRET_INTERNAL_NOTE_MUST_NEVER_BE_SENT', 1)
            """,
            (ticket_id,),
        )
        db.commit()

    login(client, "selim@deskora.io", "deskora123")
    mock_client = _make_mock_client(
        json.dumps(
            {
                "draft": "Thank you for the update. Let us continue troubleshooting your sign-in issue.",
                "detected_language": "English",
                "tone": "professional",
            }
        )
    )

    with patch("deskora.ai.draft_reply.genai.Client", return_value=mock_client):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id, "tone": "professional"})

    assert resp.status_code == 200
    sent_prompt = mock_client.models.generate_content.call_args.kwargs["contents"]
    assert "PUBLIC_FOLLOWUP_VISIBLE_TO_CUSTOMER" in sent_prompt
    assert "SECRET_INTERNAL_NOTE_MUST_NEVER_BE_SENT" not in sent_prompt


def test_draft_reply_requires_staff_auth(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Help", description="Need assistance.")

    resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 401
    assert resp.get_json()["code"] == "unauthenticated"

    login(client, "customer@example.com", "customer123")
    resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 403
    assert resp.get_json()["code"] == "forbidden"


def test_draft_reply_enforces_company_isolation_and_404(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    other_company_ticket_id = _create_ticket(
        app,
        subject="Other company ticket",
        description="Private.",
        company_id="other_corp",
    )
    login(client, "selim@deskora.io", "deskora123")

    with patch("deskora.ai.draft_reply.genai.Client") as client_cls:
        r_forbidden = client.post("/api/draft-reply", json={"ticket_id": other_company_ticket_id})
        assert r_forbidden.status_code == 403
        assert r_forbidden.get_json()["code"] == "forbidden"

        r_missing = client.post("/api/draft-reply", json={"ticket_id": 999999})
        assert r_missing.status_code == 404
        assert r_missing.get_json()["code"] == "not_found"
        client_cls.assert_not_called()


def test_draft_reply_input_validation(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Question", description="Hello there.")
    login(client, "selim@deskora.io", "deskora123")

    with patch("deskora.ai.draft_reply.genai.Client") as client_cls:
        r1 = client.post("/api/draft-reply", json={"ticket_id": "invalid"})
        assert r1.status_code == 400
        assert r1.get_json()["code"] == "invalid_input"

        r2 = client.post("/api/draft-reply", json={"ticket_id": ticket_id, "tone": "rude"})
        assert r2.status_code == 400
        assert r2.get_json()["code"] == "invalid_tone"

        client_cls.assert_not_called()


def test_draft_reply_handles_missing_key_and_ai_failures_gracefully(app, client):
    ticket_id = _create_ticket(app, subject="Help", description="Order delayed.")
    login(client, "selim@deskora.io", "deskora123")

    # 1) Missing API key -> 503
    app.config["GEMINI_API_KEY"] = ""
    with patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 503
    assert resp.get_json()["code"] == "missing_api_key"

    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    # 2) Timeout / network error -> 503 safe message
    timeout_client = _make_mock_client(side_effect=TimeoutError("Request timed out"))
    with patch("deskora.ai.draft_reply.genai.Client", return_value=timeout_client):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 503
    assert resp.get_json()["code"] == "service_unavailable"

    # 3) Malformed non-JSON response -> 502 safe message
    bad_json_client = _make_mock_client("not valid json")
    with patch("deskora.ai.draft_reply.genai.Client", return_value=bad_json_client):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 502
    assert resp.get_json()["code"] == "invalid_response"

    # 4) Rate limit from provider -> 429
    class RateLimitError(Exception):
        code = 429
        status = "RESOURCE_EXHAUSTED"

    rl_client = _make_mock_client(side_effect=RateLimitError("quota exceeded"))
    with patch("deskora.ai.draft_reply.genai.Client", return_value=rl_client):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 429
    assert resp.get_json()["code"] == "rate_limited"

    # 5) 404 model unavailable falls back cleanly to next Flash model
    class ModelNotFoundError(Exception):
        code = 404
        status = "NOT_FOUND"

    fallback_client = _make_mock_client(
        side_effect=[
            ModelNotFoundError("model is not found"),
            SimpleNamespace(
                text=json.dumps(
                    {
                        "draft": "We are reviewing your delayed order now.",
                        "detected_language": "English",
                        "tone": "empathetic",
                    }
                )
            ),
        ]
    )
    with patch("deskora.ai.draft_reply.genai.Client", return_value=fallback_client):
        resp = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
    assert resp.status_code == 200
    assert fallback_client.models.generate_content.call_count == 2


def test_draft_reply_rate_limiting(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    app.config["DRAFT_REPLY_RATE_LIMIT_PER_MIN"] = 2
    api_routes._DRAFT_REPLY_REQUEST_LOG.clear()

    ticket_id = _create_ticket(app, subject="Status", description="Where is my package?")
    login(client, "selim@deskora.io", "deskora123")

    mock_client = _make_mock_client(
        json.dumps(
            {
                "draft": "We are checking your package status.",
                "detected_language": "English",
                "tone": "empathetic",
            }
        )
    )
    with patch("deskora.ai.draft_reply.genai.Client", return_value=mock_client):
        assert client.post("/api/draft-reply", json={"ticket_id": ticket_id}).status_code == 200
        assert client.post("/api/draft-reply", json={"ticket_id": ticket_id}).status_code == 200
        third = client.post("/api/draft-reply", json={"ticket_id": ticket_id})
        assert third.status_code == 429
        assert third.get_json()["code"] == "rate_limited"

    api_routes._DRAFT_REPLY_REQUEST_LOG.clear()


def test_ticket_detail_renders_draft_reply_ui_without_exposing_key(app, client):
    secret_sentinel = "test-sentinel-must-not-leak"
    app.config["GEMINI_API_KEY"] = secret_sentinel
    ticket_id = _create_ticket(app, subject="Bonjour", description="Ma commande est en retard.")
    login(client, "selim@deskora.io", "deskora123")

    resp = client.get(f"/dashboard/tickets/{ticket_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "data-draft-reply-widget" in html
    assert "Generate Draft" in html
    assert "Send Public Reply" in html
    assert secret_sentinel not in html

    js_source = (Path(__file__).resolve().parent.parent / "deskora" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in js_source
    assert "generativelanguage.googleapis.com" not in js_source

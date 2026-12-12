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
                f"TCK-{abs(hash(subject + description)) % 9000 + 1000}",
                "Test Customer",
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


def test_translate_reply_auto_detect_and_never_auto_sends(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(
        app,
        subject="لم يصل طلبي حتى الآن",
        description="مرحبًا، طلبي ORD-1001 متأخر منذ أسبوع ولم أتلق أي تحديث.",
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
            "customer_language": "Arabic",
            "target_language": "Arabic",
            "translated_text": "نعتذر عن التأخير في طلبك ORD-1001. نحن نتابع الشحنة الآن وسنوافيك بالتحديث فورًا.",
            "already_in_target_language": False,
        },
        ensure_ascii=False,
    )
    mock_client = _make_mock_client(payload_json)

    with patch("deskora.ai.translate.genai.Client", return_value=mock_client) as client_cls:
        resp = client.post(
            "/api/translate",
            json={
                "ticket_id": ticket_id,
                "mode": "reply",
                "reply_text": "We apologize for the delay on ORD-1001. We are checking the shipment now and will update you shortly.",
                "target_language": "auto",
            },
        )

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["mode"] == "reply"
    assert data["ticket_id"] == ticket_id
    assert data["customer_language"] == "Arabic"
    assert data["target_language"] == "Arabic"
    assert "ORD-1001" in data["translated_text"]
    assert data["already_in_target_language"] is False
    assert "test-only-dummy-key" not in json.dumps(data)
    assert client_cls.call_args.kwargs["api_key"] == "test-only-dummy-key"

    # Human must still press Send — AI translation must never insert a comment.
    with app.app_context():
        db = get_db()
        after_count = db.execute(
            "SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()[0]
    assert after_count == before_count


def test_translate_customer_message_without_mutating_ticket(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    original_subject = "Mi pedido llegó dañado"
    original_description = "Hola, recibí el paquete ORD-1001 roto. Necesito ayuda por favor."
    ticket_id = _create_ticket(app, subject=original_subject, description=original_description)
    login(client, "selim@deskora.io", "deskora123")

    payload_json = json.dumps(
        {
            "source_language": "Spanish",
            "target_language": "English",
            "translated_subject": "My order arrived damaged",
            "translated_description": "Hello, I received package ORD-1001 broken. I need help please.",
            "already_in_target_language": False,
        }
    )
    mock_client = _make_mock_client(payload_json)

    with patch("deskora.ai.translate.genai.Client", return_value=mock_client):
        resp = client.post(
            "/api/translate",
            json={
                "ticket_id": ticket_id,
                "mode": "customer_message",
                "target_language": "English",
            },
        )

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["mode"] == "customer_message"
    assert data["source_language"] == "Spanish"
    assert data["target_language"] == "English"
    assert data["translated_subject"] == "My order arrived damaged"
    assert "ORD-1001" in data["translated_description"]

    # Stored ticket stays untouched in its original language
    with app.app_context():
        db = get_db()
        row = db.execute("SELECT subject, description FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    assert row["subject"] == original_subject
    assert row["description"] == original_description


def test_translate_real_looking_ticket_scenarios(app, client):
    """Test angry, calm, long, and foreign-language ticket scenarios."""
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "selim@deskora.io", "deskora123")

    scenarios = [
        (
            "Angry ticket",
            "UNACCEPTABLE DELAY!",
            "This is ridiculous! I paid for express delivery and nobody replied for 5 days!",
            "English",
        ),
        (
            "Calm ticket",
            "Quick question about invoice",
            "Hi team, could you please resend the PDF invoice for order ORD-1001 when convenient? Thanks!",
            "English",
        ),
        (
            "Long ticket",
            "Detailed delivery issue",
            ("We ordered 15 units for our office rollout and tracking stopped updating at the regional hub. " * 25),
            "English",
        ),
        (
            "Other language ticket",
            "Siparişim henüz ulaşmadı",
            "Merhaba, geçen hafta verdiğim sipariş hâlâ kargoda görünüyor. Bilgi alabilir miyim?",
            "Turkish",
        ),
    ]

    for _, subject, description, expected_lang in scenarios:
        ticket_id = _create_ticket(app, subject=subject, description=description)
        mock_client = _make_mock_client(
            json.dumps(
                {
                    "customer_language": expected_lang,
                    "target_language": expected_lang,
                    "translated_text": f"Translated reply in {expected_lang}.",
                    "already_in_target_language": False,
                }
            )
        )
        with patch("deskora.ai.translate.genai.Client", return_value=mock_client):
            resp = client.post(
                "/api/translate",
                json={
                    "ticket_id": ticket_id,
                    "mode": "reply",
                    "reply_text": "Thanks for reaching out. We are looking into your request right now.",
                    "target_language": "auto",
                },
            )
        assert resp.status_code == 200
        assert resp.get_json()["target_language"] == expected_lang


def test_translate_requires_staff_auth(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Help", description="Need assistance.")

    # Unauthenticated -> 401
    resp = client.post(
        "/api/translate",
        json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "Hello"},
    )
    assert resp.status_code == 401
    assert resp.get_json()["code"] == "unauthenticated"

    # Customer -> 403
    login(client, "customer@example.com", "customer123")
    resp = client.post(
        "/api/translate",
        json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "Hello"},
    )
    assert resp.status_code == 403
    assert resp.get_json()["code"] == "forbidden"


def test_translate_enforces_company_isolation_and_404(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    other_company_ticket_id = _create_ticket(
        app,
        subject="Private ticket",
        description="Belongs to another company.",
        company_id="other_corp",
    )
    login(client, "selim@deskora.io", "deskora123")

    with patch("deskora.ai.translate.genai.Client") as client_cls:
        resp_forbidden = client.post(
            "/api/translate",
            json={"ticket_id": other_company_ticket_id, "mode": "reply", "reply_text": "Hi"},
        )
        assert resp_forbidden.status_code == 403
        assert resp_forbidden.get_json()["code"] == "forbidden"

        resp_missing = client.post(
            "/api/translate",
            json={"ticket_id": 999999, "mode": "reply", "reply_text": "Hi"},
        )
        assert resp_missing.status_code == 404
        assert resp_missing.get_json()["code"] == "not_found"
        client_cls.assert_not_called()


def test_translate_never_sends_internal_notes_to_ai(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Need help", description="My order is late.")

    with app.app_context():
        db = get_db()
        db.execute(
            """
            INSERT INTO ticket_comments (ticket_id, author_id, author_name, author_role, body, is_internal)
            VALUES (?, 1, 'Mohamad Afifi', 'admin', 'CONFIDENTIAL_INTERNAL_NOTE_DO_NOT_LEAK', 1)
            """,
            (ticket_id,),
        )
        db.commit()

    login(client, "selim@deskora.io", "deskora123")
    mock_client = _make_mock_client(
        json.dumps(
            {
                "customer_language": "English",
                "target_language": "English",
                "translated_text": "We are checking your order now.",
                "already_in_target_language": True,
            }
        )
    )

    with patch("deskora.ai.translate.genai.Client", return_value=mock_client):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking your order now."},
        )

    assert resp.status_code == 200
    sent_prompt = mock_client.models.generate_content.call_args.kwargs["contents"]
    assert "CONFIDENTIAL_INTERNAL_NOTE_DO_NOT_LEAK" not in sent_prompt


def test_translate_input_validation(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    ticket_id = _create_ticket(app, subject="Question", description="Hello there.")
    login(client, "selim@deskora.io", "deskora123")

    with patch("deskora.ai.translate.genai.Client") as client_cls:
        # Empty reply text
        r1 = client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "   "})
        assert r1.status_code == 400
        assert r1.get_json()["code"] == "empty_text"

        # Reply text too long (> 5000)
        r2 = client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "a" * 5001})
        assert r2.status_code == 400
        assert r2.get_json()["code"] == "text_too_long"

        # Invalid mode
        r3 = client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "auto_send", "reply_text": "Hi"})
        assert r3.status_code == 400
        assert r3.get_json()["code"] == "invalid_mode"

        # Invalid ticket_id
        r4 = client.post("/api/translate", json={"ticket_id": "abc", "mode": "reply", "reply_text": "Hi"})
        assert r4.status_code == 400
        assert r4.get_json()["code"] == "invalid_input"

        client_cls.assert_not_called()


def test_translate_handles_missing_key_and_ai_failures_gracefully(app, client):
    ticket_id = _create_ticket(app, subject="Help", description="Order delayed.")
    login(client, "selim@deskora.io", "deskora123")

    # 1) Missing API key -> 503
    app.config["GEMINI_API_KEY"] = ""
    with patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking."},
        )
    assert resp.status_code == 503
    assert resp.get_json()["code"] == "missing_api_key"

    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    # 2) Slow / timeout -> 503 safe message
    timeout_client = _make_mock_client(side_effect=TimeoutError("Request timed out"))
    with patch("deskora.ai.translate.genai.Client", return_value=timeout_client):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking."},
        )
    assert resp.status_code == 503
    assert resp.get_json()["code"] == "service_unavailable"

    # 3) Malformed non-JSON AI response -> 502 safe message
    bad_json_client = _make_mock_client("not valid json at all")
    with patch("deskora.ai.translate.genai.Client", return_value=bad_json_client):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking."},
        )
    assert resp.status_code == 502
    assert resp.get_json()["code"] == "invalid_response"

    # 4) Rate limit from provider -> 429
    class RateLimitError(Exception):
        code = 429
        status = "RESOURCE_EXHAUSTED"

    rl_client = _make_mock_client(side_effect=RateLimitError("quota exceeded"))
    with patch("deskora.ai.translate.genai.Client", return_value=rl_client):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking."},
        )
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
                        "customer_language": "English",
                        "target_language": "English",
                        "translated_text": "We are checking.",
                        "already_in_target_language": True,
                    }
                )
            ),
        ]
    )
    with patch("deskora.ai.translate.genai.Client", return_value=fallback_client):
        resp = client.post(
            "/api/translate",
            json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "We are checking."},
        )
    assert resp.status_code == 200
    assert fallback_client.models.generate_content.call_count == 2


def test_translate_rate_limiting(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    app.config["TRANSLATE_RATE_LIMIT_PER_MIN"] = 2
    api_routes._TRANSLATE_REQUEST_LOG.clear()

    ticket_id = _create_ticket(app, subject="Status", description="Where is my package?")
    login(client, "selim@deskora.io", "deskora123")

    mock_client = _make_mock_client(
        json.dumps(
            {
                "customer_language": "English",
                "target_language": "English",
                "translated_text": "It is on the way.",
                "already_in_target_language": True,
            }
        )
    )
    with patch("deskora.ai.translate.genai.Client", return_value=mock_client):
        assert client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "Hi"}).status_code == 200
        assert client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "Hi"}).status_code == 200
        third = client.post("/api/translate", json={"ticket_id": ticket_id, "mode": "reply", "reply_text": "Hi"})
        assert third.status_code == 429
        assert third.get_json()["code"] == "rate_limited"

    api_routes._TRANSLATE_REQUEST_LOG.clear()


def test_ticket_detail_page_renders_translate_ui_without_exposing_api_key(app, client):
    secret_sentinel = "test-sentinel-must-not-leak"
    app.config["GEMINI_API_KEY"] = secret_sentinel
    ticket_id = _create_ticket(app, subject="Bonjour", description="Ma commande est en retard.")
    login(client, "selim@deskora.io", "deskora123")

    resp = client.get(f"/dashboard/tickets/{ticket_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "data-ticket-translate-widget" in html
    assert "data-reply-translate-widget" in html
    assert "Translate Reply" in html
    assert "Send Public Reply" in html
    assert secret_sentinel not in html

    js_source = (Path(__file__).resolve().parent.parent / "deskora" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in js_source
    assert "generativelanguage.googleapis.com" not in js_source

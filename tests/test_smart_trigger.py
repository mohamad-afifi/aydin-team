import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from deskora.ai.smart_trigger import (
    EVENT_CUSTOMER_MESSAGE,
    EVENT_TICKET_CREATED,
    run_smart_trigger,
)
from deskora.database import get_db
from tests.conftest import login


def _mock_gemini(sentiment: str | None = None, side_effect=None):
    mock_client = MagicMock()
    if side_effect is not None:
        mock_client.models.generate_content.side_effect = side_effect
    else:
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps({"sentiment": sentiment})
        )
    return mock_client


def test_new_angry_ticket_auto_analyzes_and_flags_without_auto_reply(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Angry")) as client_cls:
        resp = client.post(
            "/report-problem",
            data={
                "customer_name": "Nadia Ali",
                "customer_email": "nadia@example.com",
                "order_code": "ORD-1001",
                "category": "Delivery",
                "priority": "medium",
                "subject": "Order never arrived!",
                "description": "I am furious! My order is two weeks late and nobody is helping me.",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert client_cls.call_count == 1
        # Customer tracking page must NEVER show sentiment or staff flags
        track_html = resp.data.decode("utf-8")
        assert "badge-flagged" not in track_html
        assert "badge-sentiment-" not in track_html
        assert "Flagged for Urgent Attention" not in track_html

    with app.app_context():
        db = get_db()
        ticket = db.execute("SELECT * FROM tickets WHERE customer_email = 'nadia@example.com'").fetchone()
        assert ticket is not None
        assert ticket["sentiment"] == "Angry"
        assert ticket["is_flagged"] == 1
        assert ticket["flag_reason"]
        assert ticket["flagged_at"]
        # Must NOT automatically send any reply to customer
        replies = db.execute("SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?", (ticket["id"],)).fetchone()[0]
        assert replies == 0
        ticket_id = ticket["id"]

    # Staff sees Flagged badge across Overview, Tickets List, Flagged Filter, Ticket Detail, and Unified Inbox
    login(client, "mohamad@deskora.io", "deskora123")
    for path in (
        "/dashboard/",
        "/dashboard/tickets",
        "/dashboard/tickets?flagged=1",
        f"/dashboard/tickets/{ticket_id}",
        "/dashboard/inbox/",
        f"/dashboard/inbox/ticket/{ticket_id}",
    ):
        html = client.get(path).data.decode("utf-8")
        assert "badge-flagged" in html, f"Expected Flagged badge on {path}"
        assert "Order never arrived!" in html

    # Trigger history API exposes audit event to staff
    hist = client.get(f"/api/tickets/{ticket_id}/triggers")
    assert hist.status_code == 200
    hist_data = hist.get_json()
    assert hist_data["is_flagged"] is True
    assert hist_data["sentiment"] == "Angry"
    assert len(hist_data["events"]) == 1
    assert hist_data["events"][0]["action_taken"] == "flagged"
    assert hist_data["events"][0]["event_type"] == EVENT_TICKET_CREATED


def test_new_neutral_and_happy_tickets_do_not_flag(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    for email, subject, desc, expected in (
        ("neutral@example.com", "Order status check", "Hello, could you share the tracking status?", "Neutral"),
        ("happy@example.com", "Great delivery", "Thank you so much! Everything arrived perfectly.", "Happy"),
    ):
        with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini(expected)):
            resp = client.post(
                "/report-problem",
                data={
                    "customer_name": "Customer",
                    "customer_email": email,
                    "category": "Other",
                    "priority": "low",
                    "subject": subject,
                    "description": desc,
                },
                follow_redirects=False,
            )
            assert resp.status_code == 302

        with app.app_context():
            db = get_db()
            row = db.execute("SELECT sentiment, is_flagged FROM tickets WHERE customer_email = ?", (email,)).fetchone()
            assert row["sentiment"] == expected
            assert row["is_flagged"] == 0


def test_customer_followup_message_via_track_and_api_triggers_flagging(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    # 1. Customer sends angry follow-up via public /track/<ticket_code>/message (verified by email)
    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Angry")) as client_cls:
        resp = client.post(
            "/track/TCK-2001/message",
            data={
                "customer_email": "customer@example.com",
                "body": "Still waiting after days! This is completely unacceptable!",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Your follow-up message has been sent" in resp.data
        assert b"badge-flagged" not in resp.data
        assert client_cls.call_count == 1

    with app.app_context():
        db = get_db()
        t = db.execute("SELECT sentiment, is_flagged FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()
        assert t["sentiment"] == "Angry"
        assert t["is_flagged"] == 1

    # Wrong email rejected on /track/<ticket_code>/message
    with patch("deskora.ai.sentiment.genai.Client") as client_cls:
        bad = client.post(
            "/track/TCK-2001/message",
            data={"customer_email": "attacker@evil.com", "body": "Spoofed message"},
            follow_redirects=True,
        )
        assert b"Please enter the email address associated with this ticket" in bad.data
        client_cls.assert_not_called()

    # 2. Authenticated customer sends follow-up via POST /api/tickets/<id>/messages
    login(client, "customer@example.com", "customer123")
    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Happy")) as client_cls:
        api_resp = client.post(
            "/api/tickets/1/messages",
            json={"message": "Thanks for fixing it so quickly, much appreciated!"},
        )
        assert api_resp.status_code == 201
        payload = api_resp.get_json()
        assert payload["message"]["author_role"] == "customer"
        # Customer response must NOT include internal smart_trigger metadata
        assert "smart_trigger" not in payload
        assert client_cls.call_count == 1


def test_smart_trigger_prevents_duplicate_execution_for_same_message(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    with app.app_context():
        db = get_db()
        msg = "I am very upset that my package was damaged!"

        with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Angry")) as first_call:
            res1 = run_smart_trigger(
                db,
                ticket_id=2,
                message_text=msg,
                event_type=EVENT_CUSTOMER_MESSAGE,
                comment_id=None,
            )
            assert res1["executed"] is True
            assert res1["flagged"] is True
            assert first_call.call_count == 1

        # Re-running trigger for the exact same message must skip Gemini completely
        with patch("deskora.ai.sentiment.genai.Client") as second_call:
            res2 = run_smart_trigger(
                db,
                ticket_id=2,
                message_text=msg,
                event_type=EVENT_CUSTOMER_MESSAGE,
                comment_id=None,
            )
            assert res2["executed"] is False
            assert res2["skipped"] is True
            assert res2["reason"] == "duplicate"
            second_call.assert_not_called()


def test_ai_failures_and_timeouts_do_not_break_ticket_creation_or_messaging(app, client, monkeypatch):
    # 1. Missing API key does not block POST /api/tickets
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app.config["GEMINI_API_KEY"] = ""
    api_create = client.post(
        "/api/tickets",
        json={
            "customer_name": "Guest User",
            "customer_email": "guest@example.com",
            "category": "Technical",
            "priority": "medium",
            "subject": "App crash on login",
            "description": "The page froze when signing in.",
        },
    )
    assert api_create.status_code == 201
    created_ticket = api_create.get_json()["ticket"]
    assert created_ticket["ticket_code"].startswith("TCK-")
    # Public API response must not leak staff-only AI fields
    assert "is_flagged" not in created_ticket
    assert "sentiment" not in created_ticket

    # 2. Gemini timeout / network error does not block /report-problem or customer messaging
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    with patch(
        "deskora.ai.sentiment.genai.Client",
        return_value=_mock_gemini(side_effect=TimeoutError("Gemini request timed out")),
    ):
        form_resp = client.post(
            "/report-problem",
            data={
                "customer_name": "Timeout Tester",
                "customer_email": "timeout@example.com",
                "category": "Billing",
                "priority": "high",
                "subject": "Charged twice",
                "description": "I was charged twice on my card!",
            },
            follow_redirects=False,
        )
        assert form_resp.status_code == 302

        login(client, "customer@example.com", "customer123")
        msg_resp = client.post(
            "/api/tickets/1/messages",
            json={"message": "Checking again while AI times out."},
        )
        assert msg_resp.status_code == 201

    # Verify failure was logged safely without breaking ticket persistence
    with app.app_context():
        db = get_db()
        failed_event = db.execute(
            "SELECT status, error_code FROM smart_trigger_events WHERE status = 'failed' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert failed_event is not None
        assert failed_event["error_code"] == "service_unavailable"


def test_clear_flag_company_isolation_and_manual_sentiment_compatibility(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    with app.app_context():
        db = get_db()
        db.execute(
            "UPDATE tickets SET is_flagged = 1, flag_reason = 'Angry customer sentiment detected', flagged_at = datetime('now') WHERE id = 1"
        )
        db.execute(
            """
            INSERT INTO tickets (
                ticket_code, customer_name, customer_email, category, priority,
                status, subject, description, company_id, is_flagged
            ) VALUES ('TCK-8888', 'Other Co', 'co@beta.io', 'Billing', 'high',
                      'open', 'Urgent billing', 'Very angry', 'other-company', 1)
            """
        )
        db.commit()
        other_id = db.execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-8888'").fetchone()["id"]

    # Customer cannot clear flags or read trigger history
    login(client, "customer@example.com", "customer123")
    assert client.get("/api/tickets/1/triggers").status_code == 403
    assert client.post("/api/tickets/2/messages", json={"message": "Not my ticket"}).status_code == 403

    # Staff can clear own-company flag, blocked on cross-company ticket
    client.post("/auth/logout")
    login(client, "mohamad@deskora.io", "deskora123")
    assert client.get(f"/api/tickets/{other_id}/triggers").status_code == 403
    assert client.post(f"/dashboard/tickets/{other_id}/clear-flag").status_code == 403

    clear_resp = client.post("/dashboard/tickets/1/clear-flag", follow_redirects=True)
    assert clear_resp.status_code == 200
    assert b"Urgent flag cleared" in clear_resp.data

    with app.app_context():
        db = get_db()
        assert db.execute("SELECT is_flagged FROM tickets WHERE id = 1").fetchone()["is_flagged"] == 0

    # Existing manual sentiment analysis still works normally
    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Happy")):
        manual = client.post("/api/sentiment/analyze", json={"ticket_id": 1, "force": True})
        assert manual.status_code == 200
        assert manual.get_json()["sentiment"] == "Happy"


def test_reflag_after_clear_flag_and_preserve_audit_history(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    # 1. Initial Angry message flags Ticket #1 and records event #1
    login(client, "customer@example.com", "customer123")
    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Angry")) as first_ai:
        r1 = client.post(
            "/api/tickets/1/messages",
            json={"message": "This issue is still broken and very frustrating!"},
        )
        assert r1.status_code == 201
        assert first_ai.call_count == 1
        first_comment_id = r1.get_json()["message"]["id"]

    # Duplicate trigger call for the SAME comment_id must be skipped
    with app.app_context():
        db = get_db()
        with patch("deskora.ai.sentiment.genai.Client") as dup_ai:
            dup = run_smart_trigger(
                db,
                ticket_id=1,
                message_text="This issue is still broken and very frustrating!",
                event_type=EVENT_CUSTOMER_MESSAGE,
                comment_id=first_comment_id,
            )
            assert dup["skipped"] is True
            assert dup["reason"] == "duplicate"
            dup_ai.assert_not_called()

    # 2. Staff clears the flag; audit history MUST remain intact
    client.post("/auth/logout")
    login(client, "mohamad@deskora.io", "deskora123")
    clear_resp = client.post("/dashboard/tickets/1/clear-flag", follow_redirects=False)
    assert clear_resp.status_code == 302

    hist_after_clear = client.get("/api/tickets/1/triggers").get_json()
    assert hist_after_clear["is_flagged"] is False
    assert len(hist_after_clear["events"]) == 1
    assert hist_after_clear["events"][0]["action_taken"] == "flagged"

    # 3. A NEW Angry message arrives (even with identical wording!) -> ticket MUST be flagged again
    client.post("/auth/logout")
    login(client, "customer@example.com", "customer123")
    with patch("deskora.ai.sentiment.genai.Client", return_value=_mock_gemini("Angry")) as second_ai:
        r2 = client.post(
            "/api/tickets/1/messages",
            json={"message": "This issue is still broken and very frustrating!"},
        )
        assert r2.status_code == 201
        assert second_ai.call_count == 1

    client.post("/auth/logout")
    login(client, "mohamad@deskora.io", "deskora123")
    hist_after_reflag = client.get("/api/tickets/1/triggers").get_json()
    assert hist_after_reflag["is_flagged"] is True
    assert hist_after_reflag["sentiment"] == "Angry"
    assert len(hist_after_reflag["events"]) == 2
    assert all(e["action_taken"] == "flagged" for e in hist_after_reflag["events"])


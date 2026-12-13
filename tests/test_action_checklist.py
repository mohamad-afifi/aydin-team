import json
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


def test_generate_action_checklist_saves_items_and_renders_on_ticket_detail(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "mohamad@deskora.io", "deskora123")

    with app.app_context():
        db = get_db()
        ticket = db.execute("SELECT id, status FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()
        ticket_id = ticket["id"]
        initial_status = ticket["status"]
        initial_comments_count = db.execute(
            "SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()[0]

    checklist_payload = {
        "items": [
            {"step": "Verify customer domain SPF and DKIM records."},
            {"step": "Check SMTP delivery queue logs for bounced invite emails."},
            {"step": "Resend workspace invitation after confirming relay configuration."},
            {"step": "Escalate to infrastructure team if bounces persist."},
        ]
    }
    mock_client = _make_mock_client(json.dumps(checklist_payload))

    with patch("deskora.ai.action_checklist.genai.Client", return_value=mock_client) as client_cls:
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ticket_id"] == ticket_id
        assert data["total_count"] == 4
        assert data["completed_count"] == 0
        assert len(data["items"]) == 4
        assert all(item["done"] is False for item in data["items"])
        assert data["items"][0]["step"] == "Verify customer domain SPF and DKIM records."
        assert "test-only-dummy-key" not in json.dumps(data)
        assert client_cls.call_count == 1
        assert client_cls.call_args.kwargs["api_key"] == "test-only-dummy-key"

    # Human-in-the-loop: generating checklist must not auto-send replies or change ticket status
    with app.app_context():
        db = get_db()
        after_ticket = db.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        after_comments_count = db.execute(
            "SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()[0]
        assert after_ticket["status"] == initial_status
        assert after_comments_count == initial_comments_count

    # Rendered ticket detail page shows checklist items and progress count
    detail_resp = client.get(f"/dashboard/tickets/{ticket_id}")
    assert detail_resp.status_code == 200
    html = detail_resp.get_data(as_text=True)
    assert "Internal Action Checklist" in html
    assert "0 / 4 completed" in html
    assert "Verify customer domain SPF and DKIM records." in html


def test_regenerate_action_checklist_replaces_existing_items(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "ahmed@deskora.io", "deskora123")

    with app.app_context():
        ticket_id = get_db().execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2002'").fetchone()["id"]

    first_payload = {
        "items": [
            {"step": "Verify order ORD-1002 warehouse dispatch status."},
            {"step": "Update shipping destination to building C."},
            {"step": "Confirm courier pickup window."},
        ]
    }
    second_payload = {
        "items": [
            {"step": "Inspect carrier tracking for ORD-1002."},
            {"step": "Contact logistics partner to reroute package."},
            {"step": "Log updated tracking reference internally."},
        ]
    }

    with patch("deskora.ai.action_checklist.genai.Client", return_value=_make_mock_client(json.dumps(first_payload))):
        resp1 = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp1.status_code == 200
        first_id = resp1.get_json()["items"][0]["id"]

    # Mark first item done
    toggle_resp = client.patch(f"/api/tickets/{ticket_id}/checklist/{first_id}", json={"done": True})
    assert toggle_resp.status_code == 200
    assert toggle_resp.get_json()["completed_count"] == 1

    # Regenerating replaces old items and resets done state to false
    with patch("deskora.ai.action_checklist.genai.Client", return_value=_make_mock_client(json.dumps(second_payload))):
        resp2 = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp2.status_code == 200
        data2 = resp2.get_json()
        assert data2["total_count"] == 3
        assert data2["completed_count"] == 0
        assert [i["step"] for i in data2["items"]] == [i["step"] for i in second_payload["items"]]
        assert all(i["done"] is False for i in data2["items"])


def test_toggle_checklist_item_persists_across_page_reload(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "mohamad@deskora.io", "deskora123")

    with app.app_context():
        ticket_id = get_db().execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2003'").fetchone()["id"]

    payload = {
        "items": [
            {"step": "Check company VAT ID on billing profile."},
            {"step": "Regenerate November invoice PDF with VAT number."},
            {"step": "Verify billing contact email before sending."},
        ]
    }
    with patch("deskora.ai.action_checklist.genai.Client", return_value=_make_mock_client(json.dumps(payload))):
        gen_resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert gen_resp.status_code == 200
        items = gen_resp.get_json()["items"]

    # Check item 1 via PATCH with explicit boolean
    resp_patch = client.patch(f"/api/tickets/{ticket_id}/checklist/{items[0]['id']}", json={"done": True})
    assert resp_patch.status_code == 200
    patch_data = resp_patch.get_json()
    assert patch_data["item"]["done"] is True
    assert patch_data["completed_count"] == 1
    assert patch_data["total_count"] == 3

    # Toggle item 2 via POST without body
    resp_post = client.post(f"/api/tickets/{ticket_id}/checklist/{items[1]['id']}")
    assert resp_post.status_code == 200
    post_data = resp_post.get_json()
    assert post_data["item"]["done"] is True
    assert post_data["completed_count"] == 2
    assert post_data["total_count"] == 3

    # Reload ticket detail page -> checked state persists
    page_resp = client.get(f"/dashboard/tickets/{ticket_id}")
    assert page_resp.status_code == 200
    html = page_resp.get_data(as_text=True)
    assert "2 / 3 completed" in html

    # Uncheck item 1
    resp_uncheck = client.patch(f"/api/tickets/{ticket_id}/checklist/{items[0]['id']}", json={"done": False})
    assert resp_uncheck.status_code == 200
    assert resp_uncheck.get_json()["completed_count"] == 1

    # Invalid done value rejected cleanly
    bad_resp = client.patch(f"/api/tickets/{ticket_id}/checklist/{items[0]['id']}", json={"done": "yes"})
    assert bad_resp.status_code == 400
    assert bad_resp.get_json()["code"] == "invalid_input"


def test_action_checklist_strict_json_validation(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    login(client, "mohamad@deskora.io", "deskora123")

    with app.app_context():
        ticket_id = get_db().execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()["id"]

    bad_outputs = [
        "",
        "not valid json at all",
        json.dumps(["Verify something"]),
        json.dumps({"summary": "Customer cannot invite team members."}),
        json.dumps({"items": [{"step": "Only one step."}, {"step": "Only two steps."}]}),
        json.dumps(
            {
                "items": [
                    {"step": "Step 1"},
                    {"step": "Step 2"},
                    {"step": "Step 3"},
                    {"step": "Step 4"},
                    {"step": "Step 5"},
                    {"step": "Step 6"},
                ]
            }
        ),
        json.dumps({"items": [{"step": "Step 1"}, {"step": "Step 2"}, {"step": "   "}]}),
        json.dumps({"items": [{"step": "Step 1"}, {"step": "Step 2"}, {"action": "Wrong key"}]}),
    ]

    for raw_output in bad_outputs:
        with patch("deskora.ai.action_checklist.genai.Client", return_value=_make_mock_client(raw_output)):
            resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
            assert resp.status_code == 502
            data = resp.get_json()
            assert data["code"] == "invalid_response"
            assert data["error"]


def test_action_checklist_graceful_error_handling_and_model_fallback(app, client):
    login(client, "mohamad@deskora.io", "deskora123")

    with app.app_context():
        ticket_id = get_db().execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()["id"]

    # Missing API key returns 503 without crashing
    app.config["GEMINI_API_KEY"] = ""
    with patch("deskora.ai.action_checklist.genai.Client") as client_cls:
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 503
        assert resp.get_json()["code"] == "missing_api_key"
        client_cls.assert_not_called()

    # Timeout / network error returns 503
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"
    with patch(
        "deskora.ai.action_checklist.genai.Client",
        return_value=_make_mock_client(side_effect=TimeoutError("Gemini request timed out")),
    ):
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 503
        assert resp.get_json()["code"] == "service_unavailable"

    # Invalid API key error returns 502
    auth_exc = Exception("403 API_KEY_INVALID")
    auth_exc.code = 403
    with patch(
        "deskora.ai.action_checklist.genai.Client",
        return_value=_make_mock_client(side_effect=auth_exc),
    ):
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 502
        assert resp.get_json()["code"] == "invalid_api_key"

    # Rate limit returns 429
    rate_exc = Exception("429 RESOURCE_EXHAUSTED")
    rate_exc.code = 429
    with patch(
        "deskora.ai.action_checklist.genai.Client",
        return_value=_make_mock_client(side_effect=rate_exc),
    ):
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 429
        assert resp.get_json()["code"] == "rate_limited"

    # 404 on first model falls back to next Flash model
    not_found_exc = Exception("404 model not found")
    not_found_exc.code = 404
    valid_json = json.dumps(
        {
            "items": [
                {"step": "Verify customer workspace domain settings."},
                {"step": "Inspect mail relay logs."},
                {"step": "Re-trigger invite email."},
            ]
        }
    )
    fallback_client = MagicMock()
    fallback_client.models.generate_content.side_effect = [
        not_found_exc,
        SimpleNamespace(text=valid_json),
    ]
    with patch("deskora.ai.action_checklist.genai.Client", return_value=fallback_client):
        resp = client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={})
        assert resp.status_code == 200
        assert resp.get_json()["total_count"] == 3


def test_action_checklist_auth_and_company_scoping(app, client):
    app.config["GEMINI_API_KEY"] = "test-only-dummy-key"

    with app.app_context():
        db = get_db()
        ticket_id = db.execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()["id"]
        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, department, company_id)
            VALUES ('Other Agent', 'other@beta.io', 'hash', 'agent', 'Support', 'beta-corp')
            """
        )
        db.execute(
            """
            INSERT INTO tickets (ticket_code, customer_name, customer_email, category, priority, status, subject, description, company_id)
            VALUES ('TCK-9999', 'Beta User', 'beta@beta.io', 'Technical', 'medium', 'open', 'Beta issue', 'Cannot login', 'beta-corp')
            """
        )
        other_ticket_id = db.execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-9999'").fetchone()["id"]
        db.commit()

    # Unauthenticated
    assert client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={}).status_code == 401
    assert client.patch(f"/api/tickets/{ticket_id}/checklist/1", json={"done": True}).status_code == 401

    # Customer forbidden
    login(client, "customer@example.com", "customer123")
    assert client.post(f"/api/tickets/{ticket_id}/checklist/generate", json={}).status_code == 403
    assert client.patch(f"/api/tickets/{ticket_id}/checklist/1", json={"done": True}).status_code == 403

    # Staff from deskora cannot access beta-corp ticket
    client.get("/auth/logout", follow_redirects=True)
    login(client, "mohamad@deskora.io", "deskora123")
    assert client.post(f"/api/tickets/{other_ticket_id}/checklist/generate", json={}).status_code == 403
    assert client.patch(f"/api/tickets/{other_ticket_id}/checklist/1", json={"done": True}).status_code == 403

    # Non-existent ticket/item returns 404
    assert client.post("/api/tickets/999999/checklist/generate", json={}).status_code == 404
    assert client.patch(f"/api/tickets/{ticket_id}/checklist/999999", json={"done": True}).status_code == 404

    api_routes._ACTION_CHECKLIST_REQUEST_LOG.clear()

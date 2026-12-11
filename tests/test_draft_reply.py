"""Tests for AI-assisted ticket reply drafting without a live provider call."""

import json

import pytest

from deskora.dashboard import draft_reply
from deskora.database import get_db
from tests.conftest import login


EXAMPLES = [
    ("angry", "I have contacted support three times and nothing has been fixed!", "We understand how frustrating this is. We will review the details you shared."),
    ("calm", "Could you please explain why my invoice changed?", "Thanks for reaching out. We can help clarify the invoice details."),
    ("long", "The package arrived late, one item is missing, and I have attached the delivery timeline for reference. " * 20, "Thank you for sharing the details. We will review the delivery information and missing item."),
    ("Spanish", "El pago se realizó dos veces y necesito ayuda.", "Sentimos el inconveniente. Revisaremos el cobro duplicado contigo."),
    ("Arabic", "تم خصم المبلغ مرتين وأحتاج إلى المساعدة.", "نعتذر عن الإزعاج. سنراجع عملية الخصم المكررة معك."),
]


@pytest.mark.parametrize("tone,description,draft", EXAMPLES, ids=[row[0] for row in EXAMPLES])
def test_generates_json_draft_for_ticket_examples(monkeypatch, tone, description, draft):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps({"draft": draft})}}]}).encode()

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(draft_reply, "urlopen", fake_urlopen)
    output = draft_reply.generate_draft(
        {
            "customer_name": "PRIVATE NAME",
            "customer_email": "private@example.com",
            "description": description,
            "subject": "PRIVATE SUBJECT",
            "category": "Billing",
            "priority": "high",
        },
        [{"author_name": "PRIVATE AUTHOR", "body": "Public conversation"}],
        "test-key",
        "test-model",
    )

    assert output == draft
    payload = json.loads(captured["request"].data)
    sent = json.loads(payload["messages"][1]["content"])
    assert sent["description"] == description
    assert sent["public_conversation"] == ["Public conversation"]
    assert "PRIVATE NAME" not in json.dumps(sent)
    assert "private@example.com" not in json.dumps(sent)
    assert "PRIVATE SUBJECT" not in json.dumps(sent)
    assert "PRIVATE AUTHOR" not in json.dumps(sent)
    assert captured["timeout"] == 30


def test_draft_endpoint_returns_json_without_sending_or_saving(client, monkeypatch, app):
    from deskora.dashboard import routes

    _ = login(client, "ahmed@deskora.io", "deskora123")
    with app.app_context():
        db = get_db()
        ticket = db.execute("SELECT id FROM tickets WHERE ticket_code = 'TCK-2001'").fetchone()
        ticket_id = ticket["id"]
        before = db.execute("SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?", (ticket_id,)).fetchone()[0]

    monkeypatch.setattr(routes, "generate_draft", lambda *args: "Suggested reply for review")
    response = client.post(f"/dashboard/tickets/{ticket_id}/draft-reply")
    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {"draft": "Suggested reply for review"}
    with app.app_context():
        after = get_db().execute("SELECT COUNT(*) FROM ticket_comments WHERE ticket_id = ?", (ticket_id,)).fetchone()[0]
    assert after == before


def test_draft_endpoint_shows_manual_fallback_when_unconfigured(client):
    login(client, "ahmed@deskora.io", "deskora123")
    response = client.post("/dashboard/tickets/1/draft-reply")
    assert response.status_code == 503
    assert "write your reply manually" in response.get_json()["error"]


def test_provider_failure_returns_manual_fallback(monkeypatch):
    def fail_urlopen(*args, **kwargs):
        raise OSError("provider unavailable")

    monkeypatch.setattr(draft_reply, "urlopen", fail_urlopen)
    with pytest.raises(draft_reply.DraftReplyError, match="write your reply manually"):
        draft_reply.generate_draft({"description": "Help"}, [], "test-key", "test-model")

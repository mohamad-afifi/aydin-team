"""Tests for the Unified Support Inbox feature."""

from deskora import create_app
from deskora.database import get_db
from tests.conftest import login


def _login_agent(client):
    return login(client, "ahmed@deskora.io", "deskora123")


def test_inbox_requires_staff_auth(client):
    # Unauthenticated HTML access redirects to login
    resp = client.get("/dashboard/inbox/")
    assert resp.status_code == 302
    assert "/auth/login" in resp.headers["Location"]

    # Unauthenticated JSON API returns 401
    api_unauth = client.get("/dashboard/inbox/api/requests")
    assert api_unauth.status_code == 401

    # Unauthenticated POST update is blocked
    post_unauth = client.post(
        "/dashboard/inbox/order/1/update",
        data={"status": "processing"},
    )
    assert post_unauth.status_code == 302
    assert "/auth/login" in post_unauth.headers["Location"]

    # Customer account is denied access
    login(client, "customer@example.com", "customer123")
    cust_resp = client.get("/dashboard/inbox/")
    assert cust_resp.status_code == 302
    assert "/auth/login" not in cust_resp.headers["Location"]

    cust_api = client.get("/dashboard/inbox/api/requests")
    assert cust_api.status_code == 403

    cust_post = client.post(
        "/dashboard/inbox/order/1/update",
        data={"status": "processing"},
    )
    assert cust_post.status_code == 302


def test_new_order_and_problem_appear_in_unified_inbox(client):
    client.post(
        "/submit-order",
        data={
            "customer_name": "Zeynep Demir",
            "customer_email": "zeynep@example.com",
            "customer_phone": "+90 555 222 3333",
            "service_item": "Laptop Purchase",
            "quantity": "2",
            "priority": "high",
            "details": "Deliver to Ankara office.",
        },
        follow_redirects=True,
    )
    client.post(
        "/report-problem",
        data={
            "customer_name": "Tariq Haddad",
            "customer_email": "tariq@example.com",
            "order_code": "ORD-1004",
            "category": "Billing",
            "priority": "urgent",
            "subject": "Payment Failed on checkout",
            "description": "Card was charged twice.",
        },
        follow_redirects=True,
    )

    _login_agent(client)
    resp = client.get("/dashboard/inbox/")
    assert resp.status_code == 200
    html = resp.data.decode("utf-8")

    # Both reference codes preserved and visible together
    assert "ORD-1004" in html
    assert "Zeynep Demir" in html
    assert "Laptop Purchase" in html
    assert "TCK-2005" in html
    assert "Tariq Haddad" in html
    assert "Payment Failed on checkout" in html

    # Summary stats reflect 4 orders + 5 tickets = 9 total
    api_data = client.get("/dashboard/inbox/api/requests").get_json()
    assert api_data["summary"]["total"] == 9
    assert api_data["summary"]["orders"] == 4
    assert api_data["summary"]["tickets"] == 5
    # Newly submitted requests are unassigned and open
    assert api_data["summary"]["unassigned"] == 2


def test_search_case_insensitive_and_trimmed(client):
    _login_agent(client)

    # Search by reference code with whitespace and lowercase
    r1 = client.get("/dashboard/inbox/api/requests?q=%20ord-1001%20").get_json()
    assert [i["reference_code"] for i in r1["items"]] == ["ORD-1001"]

    # Search by customer email
    r2 = client.get("/dashboard/inbox/api/requests?q=sara@novatech.io").get_json()
    codes = {i["reference_code"] for i in r2["items"]}
    assert codes == {"ORD-1003", "TCK-2004"}

    # Search by subject
    r3 = client.get("/dashboard/inbox/api/requests?q=VAT+number").get_json()
    assert [i["reference_code"] for i in r3["items"]] == ["TCK-2003"]

    # No search results UI state
    page_resp = client.get("/dashboard/inbox/?q=nonexistent-xyz-999")
    assert page_resp.status_code == 200
    assert b"No results for" in page_resp.data


def test_combined_filters_and_sorting(client):
    # Add an unassigned high-priority order so we can test combined filters
    client.post(
        "/submit-order",
        data={
            "customer_name": "Unassigned Buyer",
            "customer_email": "buyer@example.com",
            "service_item": "Priority Add-on",
            "quantity": "1",
            "priority": "high",
        },
    )

    _login_agent(client)

    # Orders only
    orders = client.get("/dashboard/inbox/api/requests?type=order").get_json()
    assert all(i["request_type"] == "order" for i in orders["items"])
    assert orders["total"] == 4

    # Problems only
    tickets = client.get("/dashboard/inbox/api/requests?type=ticket").get_json()
    assert all(i["request_type"] == "ticket" for i in tickets["items"])
    assert tickets["total"] == 4

    # Combined: type=order + priority=high + assignment=unassigned + status=pending
    combo = client.get(
        "/dashboard/inbox/api/requests?type=order&priority=high&assignment=unassigned&status=pending"
    ).get_json()
    assert combo["total"] == 1
    assert combo["items"][0]["reference_code"] == "ORD-1004"

    # Sort highest priority first
    high_first = client.get("/dashboard/inbox/api/requests?sort=priority_desc").get_json()
    ranks = [i["priority_rank"] for i in high_first["items"]]
    assert ranks == sorted(ranks, reverse=True)

    # Sort lowest priority first
    low_first = client.get("/dashboard/inbox/api/requests?sort=priority_asc").get_json()
    ranks_asc = [i["priority_rank"] for i in low_first["items"]]
    assert ranks_asc == sorted(ranks_asc)


def test_pagination_preserves_filters(client):
    # Create 16 orders so total orders = 19 (> PER_PAGE=15)
    for idx in range(16):
        client.post(
            "/submit-order",
            data={
                "customer_name": f"Paginated User {idx}",
                "customer_email": f"page{idx}@example.com",
                "service_item": "Batch License",
                "quantity": "1",
                "priority": "medium",
            },
        )

    _login_agent(client)
    resp = client.get("/dashboard/inbox/?type=order&sort=priority_desc&page=2")
    assert resp.status_code == 200
    html = resp.data.decode("utf-8")
    assert "Page 2 of 2" in html
    assert "type=order" in html
    assert "sort=priority_desc" in html


def test_detail_pages_show_type_specific_fields(client):
    _login_agent(client)

    order_resp = client.get("/dashboard/inbox/order/1?back=/dashboard/inbox/?type=order")
    assert order_resp.status_code == 200
    order_html = order_resp.data.decode("utf-8")
    assert "ORD-1001" in order_html
    assert "DESKORA Enterprise Onboarding Pack" in order_html
    assert "Quantity" in order_html
    assert "TCK-2001" in order_html  # linked ticket
    assert "/dashboard/inbox/?type=order" in order_html

    ticket_resp = client.get("/dashboard/inbox/ticket/1")
    assert ticket_resp.status_code == 200
    ticket_html = ticket_resp.data.decode("utf-8")
    assert "TCK-2001" in ticket_html
    assert "Unable to invite secondary team members" in ticket_html
    assert "Account" in ticket_html
    assert "ORD-1001" in ticket_html  # linked order


def test_assignment_status_priority_and_internal_notes(client, app):
    # Create an unassigned order
    client.post(
        "/submit-order",
        data={
            "customer_name": "Mina Oz",
            "customer_email": "mina@example.com",
            "service_item": "Team Seat",
            "quantity": "1",
            "priority": "low",
        },
    )

    _login_agent(client)

    # Quick assign to me
    assign_resp = client.post(
        "/dashboard/inbox/order/4/assign-to-me",
        data={"back": "/dashboard/inbox/"},
        follow_redirects=True,
    )
    assert assign_resp.status_code == 200
    assert b"ORD-1004 is now assigned to you" in assign_resp.data

    # Update status (pending -> processing) and priority (low -> urgent)
    upd_resp = client.post(
        "/dashboard/inbox/order/4/update",
        data={
            "status": "processing",
            "priority": "urgent",
            "assigned_to": "1",
            "staff_notes": "VIP customer, expedite.",
            "back": "/dashboard/inbox/",
        },
        follow_redirects=True,
    )
    assert upd_resp.status_code == 200
    assert b"ORD-1004 saved" in upd_resp.data

    # Verify persistence in original orders table
    with app.app_context():
        row = get_db().execute("SELECT * FROM orders WHERE id = 4").fetchone()
        assert row["status"] == "processing"
        assert row["priority"] == "urgent"
        assert row["assigned_to"] == 1
        assert row["staff_notes"] == "VIP customer, expedite."

    # Invalid status transition (cannot jump directly from processing to completed? Wait: processing -> completed IS valid,
    # so test completed -> pending which is disallowed)
    client.post(
        "/dashboard/inbox/order/4/update",
        data={"status": "completed", "priority": "urgent", "assigned_to": "1"},
    )
    invalid_resp = client.post(
        "/dashboard/inbox/order/4/update",
        data={"status": "pending", "priority": "urgent", "assigned_to": "1"},
        follow_redirects=True,
    )
    assert b"Cannot change status" in invalid_resp.data

    # Invalid assignee (customer id=5 is not staff) must be rejected
    bad_agent = client.post(
        "/dashboard/inbox/order/4/update",
        data={"status": "completed", "priority": "urgent", "assigned_to": "5"},
        follow_redirects=True,
    )
    assert b"not a support team member" in bad_agent.data

    # Add private internal note to ticket 1 and verify it never leaks to customer /track
    note_resp = client.post(
        "/dashboard/inbox/ticket/1/notes",
        data={"body": "Secret internal triage note XYZ987", "back": "/dashboard/inbox/"},
        follow_redirects=True,
    )
    assert note_resp.status_code == 200
    assert b"Secret internal triage note XYZ987" in note_resp.data

    track_resp = client.get("/track?code=TCK-2001")
    assert track_resp.status_code == 200
    assert b"Secret internal triage note XYZ987" not in track_resp.data


def test_open_redirect_prevented_on_back_param(client):
    _login_agent(client)
    resp = client.get("/dashboard/inbox/order/1?back=https://evil.example.com")
    assert resp.status_code == 200
    assert b"https://evil.example.com" not in resp.data


def test_empty_inbox_state(tmp_path):
    from werkzeug.security import generate_password_hash

    db_file = tmp_path / "empty_inbox.db"
    application = create_app(
        "testing",
        test_config={
            "DATABASE": str(db_file),
            "SECRET_KEY": "test-secret",
            "SKIP_SEED": True,
        },
    )
    with application.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("Agent One", "agent@deskora.io", generate_password_hash("pass123"), "agent"),
        )
        db.commit()

    c = application.test_client()
    login(c, "agent@deskora.io", "pass123")
    resp = c.get("/dashboard/inbox/")
    assert resp.status_code == 200
    assert b"Your inbox is empty" in resp.data


def test_homepage_renders_for_agent_admin_and_customer(client):
    for email, password in [
        ("ahmed@deskora.io", "deskora123"),
        ("mohamad@deskora.io", "deskora123"),
        ("customer@example.com", "customer123"),
    ]:
        login(client, email, password)
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"DESKORA" in resp.data

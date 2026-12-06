from tests.conftest import login


def test_landing_page_renders(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"DESKORA" in resp.data
    assert b"Place a Customer Order" in resp.data
    assert b"Report a Problem" in resp.data


def test_submit_order_and_track(client):
    resp = client.post(
        "/submit-order",
        data={
            "customer_name": "Nadia Ali",
            "customer_email": "nadia@example.com",
            "customer_phone": "+90 555 111 2222",
            "service_item": "Cloud Helpdesk Setup",
            "quantity": "2",
            "priority": "high",
            "details": "Setup for two branches.",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"ORD-1004" in resp.data
    assert b"Cloud Helpdesk Setup" in resp.data

    # Track directly via code
    track_resp = client.get("/track?code=ORD-1004")
    assert track_resp.status_code == 200
    assert b"Nadia Ali" in track_resp.data
    assert b"pending" in track_resp.data


def test_report_problem_and_track(client):
    resp = client.post(
        "/report-problem",
        data={
            "customer_name": "Karim Mansour",
            "customer_email": "karim@example.com",
            "order_code": "ORD-1001",
            "category": "Technical",
            "priority": "urgent",
            "subject": "Cannot export tickets report",
            "description": "Clicking export returns an empty page.",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"TCK-2005" in resp.data
    assert b"Cannot export tickets report" in resp.data


def test_auth_register_and_role_protection(client):
    # Unauthenticated user redirected from dashboard
    unauth = client.get("/dashboard/")
    assert unauth.status_code == 302
    assert "/auth/login" in unauth.headers["Location"]

    # Register new customer
    reg = client.post(
        "/auth/register",
        data={
            "full_name": "Test Customer",
            "email": "newcustomer@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
        follow_redirects=True,
    )
    assert reg.status_code == 200
    assert b"Test Customer" in reg.data

    # Customer cannot access staff dashboard
    denied = client.get("/dashboard/", follow_redirects=True)
    assert denied.status_code == 200
    assert b"Support team permissions are required" in denied.data


def test_staff_dashboard_manage_order_and_ticket(client):
    res = login(client, "mohamad@deskora.io", "deskora123")
    assert res.status_code == 200
    assert b"Support Team Dashboard" in res.data

    # Update seeded order #1
    upd_order = client.post(
        "/dashboard/orders/1",
        data={
            "status": "completed",
            "priority": "high",
            "assigned_to": "1",
            "staff_notes": "Delivered and confirmed with customer.",
        },
        follow_redirects=True,
    )
    assert upd_order.status_code == 200
    assert b"Delivered and confirmed with customer." in upd_order.data

    # Reply and update status on seeded ticket #1
    reply_resp = client.post(
        "/dashboard/tickets/1",
        data={
            "action": "comment",
            "body": "We fixed your SPF relay settings and resent the invites.",
        },
        follow_redirects=True,
    )
    assert reply_resp.status_code == 200
    assert b"We fixed your SPF relay settings" in reply_resp.data

    # Internal note should NOT appear on public /track page
    client.post(
        "/dashboard/tickets/1",
        data={
            "action": "comment",
            "body": "SECRET INTERNAL NOTE",
            "is_internal": "on",
        },
        follow_redirects=True,
    )
    track = client.get("/track?code=TCK-2001")
    assert b"We fixed your SPF relay settings" in track.data
    assert b"SECRET INTERNAL NOTE" not in track.data


def test_faq_public_and_staff_crud(client):
    pub = client.get("/faq/")
    assert pub.status_code == 200
    assert b"How do I submit a new order" in pub.data

    # Staff creates a new FAQ
    login(client, "selim@deskora.io", "deskora123")
    create_resp = client.post(
        "/faq/create",
        data={
            "question": "Can I cancel a pending order?",
            "category": "Orders",
            "answer": "Yes, open a ticket referencing your order code before processing starts.",
            "is_published": "on",
        },
        follow_redirects=True,
    )
    assert create_resp.status_code == 200
    assert b"Can I cancel a pending order?" in create_resp.data

    # Verify visible on public FAQ search
    search = client.get("/faq/?q=cancel")
    assert search.status_code == 200
    assert b"Can I cancel a pending order?" in search.data


def test_rest_api_endpoints(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"
    assert health.get_json()["service"] == "DESKORA"

    stats = client.get("/api/stats")
    assert stats.status_code == 200
    assert stats.get_json()["orders"]["total"] >= 3

    # Create order via JSON API
    new_order = client.post(
        "/api/orders",
        json={
            "customer_name": "API Client",
            "customer_email": "api@client.io",
            "service_item": "API Integration Support",
            "quantity": 1,
            "priority": "medium",
        },
    )
    assert new_order.status_code == 201
    assert new_order.get_json()["order"]["order_code"].startswith("ORD-")

    # Create ticket via JSON API
    new_ticket = client.post(
        "/api/tickets",
        json={
            "customer_name": "API Client",
            "customer_email": "api@client.io",
            "category": "Technical",
            "priority": "high",
            "subject": "Webhook timeout",
            "description": "Webhook returns 504 on large payload.",
        },
    )
    assert new_ticket.status_code == 201
    assert new_ticket.get_json()["ticket"]["ticket_code"].startswith("TCK-")

    # Unauthenticated GET /api/orders returns 403
    assert client.get("/api/orders").status_code == 403

    # Authenticated staff GET /api/orders returns 200
    login(client, "mohamad@deskora.io", "deskora123")
    staff_orders = client.get("/api/orders")
    assert staff_orders.status_code == 200
    assert len(staff_orders.get_json()["orders"]) >= 4


def test_redesigned_login_page_and_next_redirect(client):
    # Render login page with ?next=/dashboard/
    resp = client.get("/auth/login?next=/dashboard/")
    assert resp.status_code == 200
    assert b"deskora" in resp.data
    assert b"Good to see you again." in resp.data
    assert b"ORD-1048" in resp.data
    assert b"Everyday essentials" in resp.data
    assert b"Continue" in resp.data
    assert b'name="next" value="/dashboard/"' in resp.data
    # Ensure no placeholder '#' links exist
    assert b'href="#"' not in resp.data

    # Invalid login preserves email & returns inline/flash error
    bad = client.post(
        "/auth/login?next=/dashboard/",
        data={"email": "wrong@example.com", "password": "badpassword", "next": "/dashboard/"},
        follow_redirects=True,
    )
    assert bad.status_code == 200
    assert b"Invalid email or password." in bad.data
    assert b'value="wrong@example.com"' in bad.data

    # Valid staff login honors next=/dashboard/ redirect
    good = client.post(
        "/auth/login?next=/dashboard/",
        data={"email": "mohamad@deskora.io", "password": "deskora123", "next": "/dashboard/"},
        follow_redirects=False,
    )
    assert good.status_code == 302
    assert good.headers["Location"].endswith("/dashboard/")


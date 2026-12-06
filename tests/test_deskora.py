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


def test_internal_notes_add_display_and_empty_validation(client):
    login(client, "selim@deskora.io", "deskora123")

    page = client.get("/dashboard/tickets/1")
    assert page.status_code == 200
    assert b"Internal Notes" in page.data
    assert b"Only visible to your team" in page.data
    assert b"Add Internal Note" in page.data

    # Empty / whitespace-only note must be rejected with validation message
    empty_resp = client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "   "},
        follow_redirects=True,
    )
    assert empty_resp.status_code == 200
    assert b"Internal note cannot be empty." in empty_resp.data

    # Add two internal notes and verify chronological display + metadata
    add1 = client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "First internal check: verified DNS logs."},
        follow_redirects=True,
    )
    assert add1.status_code == 200
    assert b"Internal note added." in add1.data
    assert b"First internal check: verified DNS logs." in add1.data
    assert b"Selim Ahmetoglu" in add1.data
    assert b"Internal Note" in add1.data

    add2 = client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "Second internal check: escalated to infra."},
        follow_redirects=True,
    )
    assert add2.status_code == 200
    pos1 = add2.data.index(b"First internal check: verified DNS logs.")
    pos2 = add2.data.index(b"Second internal check: escalated to infra.")
    assert pos1 < pos2

    # Same-company colleague can see the internal notes
    client.post("/auth/logout")
    login(client, "abdullah@deskora.io", "deskora123")
    colleague_page = client.get("/dashboard/tickets/1")
    assert colleague_page.status_code == 200
    assert b"First internal check: verified DNS logs." in colleague_page.data
    assert b"Second internal check: escalated to infra." in colleague_page.data


def test_internal_notes_hidden_from_customer_tracking_and_public_query(app, client):
    from deskora.database import get_db, get_public_ticket_comments

    login(client, "selim@deskora.io", "deskora123")
    client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "CONFIDENTIAL TEAM ONLY NOTE 991"},
        follow_redirects=True,
    )
    client.post("/auth/logout")

    # Unauthenticated customer tracking page must never show internal notes
    guest_track = client.get("/track?code=TCK-2001")
    assert guest_track.status_code == 200
    assert b"CONFIDENTIAL TEAM ONLY NOTE 991" not in guest_track.data

    # Authenticated customer tracking page must never show internal notes
    login(client, "customer@example.com", "customer123")
    customer_track = client.get("/track?code=TCK-2001")
    assert customer_track.status_code == 200
    assert b"CONFIDENTIAL TEAM ONLY NOTE 991" not in customer_track.data

    # Public comment query helper excludes internal notes at the database level
    with app.app_context():
        db = get_db()
        public_comments = get_public_ticket_comments(db, 1)
        bodies = [row["body"] for row in public_comments]
        assert "CONFIDENTIAL TEAM ONLY NOTE 991" not in bodies


def test_internal_notes_edit_delete_and_company_isolation(app, client):
    from werkzeug.security import generate_password_hash
    from deskora.database import get_db

    # Selim adds an internal note on ticket #1
    login(client, "selim@deskora.io", "deskora123")
    client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "Original private note by Selim"},
        follow_redirects=True,
    )

    with app.app_context():
        db = get_db()
        note_id = db.execute(
            "SELECT id FROM ticket_comments WHERE body = ? AND is_internal = 1",
            ("Original private note by Selim",),
        ).fetchone()["id"]

        # Create a staff agent in a different company
        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, department, company_id)
            VALUES (?, ?, ?, 'agent', 'Support', ?)
            """,
            ("External Agent", "external@otherco.io", generate_password_hash("secret123"), "other-company"),
        )
        db.commit()

    # Empty edit is rejected
    empty_edit = client.post(
        f"/dashboard/tickets/1/notes/{note_id}/edit",
        data={"body": "   "},
        follow_redirects=True,
    )
    assert empty_edit.status_code == 200
    assert b"Internal note cannot be empty." in empty_edit.data
    assert b"Original private note by Selim" in empty_edit.data

    # Author can edit their own note
    edit_resp = client.post(
        f"/dashboard/tickets/1/notes/{note_id}/edit",
        data={"body": "Edited private note by Selim"},
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert b"Internal note updated." in edit_resp.data
    assert b"Edited private note by Selim" in edit_resp.data

    # Another agent in same company cannot edit or delete Selim's note
    client.post("/auth/logout")
    login(client, "ahmed@deskora.io", "deskora123")
    assert client.post(
        f"/dashboard/tickets/1/notes/{note_id}/edit",
        data={"body": "Tampered"},
    ).status_code == 403
    assert client.post(f"/dashboard/tickets/1/notes/{note_id}/delete").status_code == 403

    # Cross-company agent is denied access to ticket, note listing, add, edit, and delete
    client.post("/auth/logout")
    login(client, "external@otherco.io", "secret123")
    tickets_page = client.get("/dashboard/tickets")
    assert tickets_page.status_code == 200
    assert b"TCK-2001" not in tickets_page.data
    assert client.get("/dashboard/tickets/1").status_code == 403
    assert client.post("/dashboard/tickets/1/notes", data={"body": "Cross-company"}).status_code == 403
    assert client.post(f"/dashboard/tickets/1/notes/{note_id}/edit", data={"body": "X"}).status_code == 403
    assert client.post(f"/dashboard/tickets/1/notes/{note_id}/delete").status_code == 403

    # Logged-in customer cannot add, edit, or delete internal notes
    client.post("/auth/logout")
    login(client, "customer@example.com", "customer123")
    cust_add = client.post(
        "/dashboard/tickets/1/notes",
        data={"body": "Customer attempt"},
        follow_redirects=True,
    )
    assert b"Support team permissions are required" in cust_add.data
    cust_del = client.post(
        f"/dashboard/tickets/1/notes/{note_id}/delete",
        follow_redirects=True,
    )
    assert b"Support team permissions are required" in cust_del.data

    # Unauthenticated user is redirected to login and note remains intact
    client.post("/auth/logout")
    unauth_del = client.post(f"/dashboard/tickets/1/notes/{note_id}/delete")
    assert unauth_del.status_code == 302
    assert "/auth/login" in unauth_del.headers["Location"]

    # Company admin can delete the internal note
    login(client, "mohamad@deskora.io", "deskora123")
    del_resp = client.post(
        f"/dashboard/tickets/1/notes/{note_id}/delete",
        follow_redirects=True,
    )
    assert del_resp.status_code == 200
    assert b"Internal note deleted." in del_resp.data
    assert b"Edited private note by Selim" not in del_resp.data


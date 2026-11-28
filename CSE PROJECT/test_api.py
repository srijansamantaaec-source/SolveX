import sqlite3
import time

import pytest
from werkzeug.security import generate_password_hash


@pytest.fixture
def app_ctx(tmp_path, monkeypatch):
    import server

    test_db = tmp_path / "test_solvex.db"
    monkeypatch.setattr(server, "DB_PATH", str(test_db))
    server.app.config["TESTING"] = True
    server.app.config["LOGIN_MAX_ATTEMPTS"] = 5
    server.clear_login_attempts()
    server.init_db()

    # Seed one admin directly in the isolated test DB (never hard-coded in app code)
    with server.get_db() as conn:
        conn.execute(
            """
            INSERT INTO users (name, email, password_hash, role, created_at)
            VALUES (?, ?, ?, 'admin', '2026-11-28 00:00:00 UTC')
            """,
            ("Test Admin", "admin@solvex.test", generate_password_hash("StrongAdminPass123!")),
        )

    yield server, test_db
    server.clear_login_attempts()


@pytest.fixture
def client(app_ctx):
    server, _ = app_ctx
    with server.app.test_client() as c:
        yield c


def register_customer(client, email="alice@example.com", name="Alice", password="password123"):
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201
    return res.get_json()["user"]


def login_admin(client):
    res = client.post(
        "/api/admin/login",
        json={"email": "admin@solvex.test", "password": "StrongAdminPass123!"},
    )
    assert res.status_code == 200
    return res.get_json()["user"]


def file_ticket(
    client,
    text="My card was charged twice today and my account looks locked!!",
    complaint_type="Billing & Payments",
    customer_tier="Enterprise",
    product_review="Helpful support experience overall.",
):
    res = client.post(
        "/api/predict",
        json={
            "text": text,
            "complaint_type": complaint_type,
            "customer_tier": customer_tier,
            "product_review": product_review,
            "file_ticket": True,
        },
    )
    assert res.status_code == 200
    return res.get_json()


def test_unauthenticated_gets_401_on_admin_and_customer_routes(client):
    admin_routes = [
        ("GET", "/api/admin/dashboard"),
        ("GET", "/api/admin/tickets"),
        ("GET", "/api/admin/tickets/export"),
        ("GET", "/api/admin/tickets/TKT-1001"),
        ("POST", "/api/admin/tickets/TKT-1001/action"),
        ("GET", "/api/admin/ratings"),
        ("GET", "/api/admin/activity"),
    ]
    for method, path in admin_routes:
        res = client.open(
            path,
            method=method,
            json={"action": "accept"} if method == "POST" else None,
        )
        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"

    assert client.post("/api/predict", json={"text": "Need help"}).status_code == 401
    assert client.get("/api/tickets").status_code == 401
    assert client.post("/api/tickets/TKT-1001/rating", json={"rating": 5}).status_code == 401
    assert client.post("/api/tickets/TKT-1001/cancel", json={"reason": "No longer needed"}).status_code == 401


def test_customer_gets_403_on_all_admin_routes(client):
    register_customer(client)
    admin_routes = [
        ("GET", "/api/admin/dashboard"),
        ("GET", "/api/admin/tickets"),
        ("GET", "/api/admin/tickets/export"),
        ("GET", "/api/admin/tickets/TKT-1001"),
        ("POST", "/api/admin/tickets/TKT-1001/action"),
        ("GET", "/api/admin/ratings"),
        ("GET", "/api/admin/activity"),
    ]
    for method, path in admin_routes:
        res = client.open(
            path,
            method=method,
            json={"action": "accept"} if method == "POST" else None,
        )
        assert res.status_code == 403, f"Expected 403 for {method} {path}, got {res.status_code}"


def test_role_login_separation_and_throttling(client):
    register_customer(client, email="cust@example.com")
    client.post("/api/auth/logout")

    # Customer cannot sign in via admin endpoint
    r_cust_as_admin = client.post(
        "/api/admin/login",
        json={"email": "cust@example.com", "password": "password123"},
    )
    assert r_cust_as_admin.status_code == 401
    assert r_cust_as_admin.get_json()["error"] == "Invalid email or password."

    # Admin cannot sign in via customer endpoint
    r_admin_as_cust = client.post(
        "/api/auth/login",
        json={"email": "admin@solvex.test", "password": "StrongAdminPass123!"},
    )
    assert r_admin_as_cust.status_code == 401
    assert r_admin_as_cust.get_json()["error"] == "Invalid email or password."

    # Throttling triggers after 5 failed attempts
    for _ in range(5):
        client.post("/api/admin/login", json={"email": "locked@solvex.test", "password": "wrong"})
    r_throttled = client.post(
        "/api/admin/login",
        json={"email": "locked@solvex.test", "password": "wrong"},
    )
    assert r_throttled.status_code == 429


def test_admin_idle_timeout_expires_session(app_ctx, client):
    server, _ = app_ctx
    login_admin(client)
    with client.session_transaction() as sess:
        sess["last_active"] = time.time() - (server.ADMIN_IDLE_TIMEOUT_SECONDS + 10)

    res = client.get("/api/admin/dashboard")
    assert res.status_code == 401


def test_input_validation_and_product_review_limits(client):
    # Non-string name & non-JSON body rejected without 500
    assert (
        client.post(
            "/api/auth/register",
            json={"name": 123, "email": "bad@example.com", "password": "password123"},
        ).status_code
        == 400
    )
    assert client.post("/api/auth/register", data="not json", content_type="text/plain").status_code == 400

    register_customer(client, email="val@example.com")

    # Product review over 500 chars rejected
    r_review = client.post(
        "/api/predict",
        json={
            "text": "Invoice download failed",
            "complaint_type": "Billing & Payments",
            "customer_tier": "Standard",
            "product_review": "a" * 501,
            "file_ticket": True,
        },
    )
    assert r_review.status_code == 400

    # Invalid category rejected
    r_cat = client.post(
        "/api/predict",
        json={
            "text": "Invoice download failed",
            "complaint_type": "<script>alert(1)</script>",
            "customer_tier": "Standard",
        },
    )
    assert r_cat.status_code == 400


def test_rating_validation_lock_and_ownership(app_ctx):
    server, _ = app_ctx
    owner_client = server.app.test_client()
    other_client = server.app.test_client()

    register_customer(owner_client, email="owner@example.com", name="Owner")
    filed = file_ticket(owner_client)
    tid = filed["ticket"]["ticket_id"]

    # Reject non-integers, out-of-range ints, booleans, and None
    for bad_rating in [0, 6, -1, 3.5, "5", True, False, None]:
        res = owner_client.post(f"/api/tickets/{tid}/rating", json={"rating": bad_rating})
        assert res.status_code == 400

    # Reject comment longer than 300 chars
    res_long = owner_client.post(
        f"/api/tickets/{tid}/rating",
        json={"rating": 4, "comment": "x" * 301},
    )
    assert res_long.status_code == 400

    # Another customer cannot rate owner's ticket
    register_customer(other_client, email="other@example.com", name="Other")
    res_other = other_client.post(f"/api/tickets/{tid}/rating", json={"rating": 5})
    assert res_other.status_code == 403

    # Owner submits valid rating -> succeeds once, then locked (409)
    res_ok = owner_client.post(
        f"/api/tickets/{tid}/rating",
        json={"rating": 5, "comment": "Fast and clear filing flow!"},
    )
    assert res_ok.status_code == 200
    ticket = res_ok.get_json()["ticket"]
    assert ticket["service_rating"] == 5
    assert ticket["rating_comment"] == "Fast and clear filing flow!"
    assert ticket["rated_at"] is not None

    res_dup = owner_client.post(f"/api/tickets/{tid}/rating", json={"rating": 2})
    assert res_dup.status_code == 409


def test_status_transitions_cancel_reason_audit_log_and_csv_export(app_ctx):
    server, _ = app_ctx
    cust = server.app.test_client()
    adm = server.app.test_client()

    register_customer(cust, email="maya@example.com", name="Maya")
    filed = file_ticket(
        cust,
        text="Minor alignment issue on settings page",
        complaint_type="Technical Issue",
        customer_tier="Standard",
        product_review="Great interface overall.",
    )
    tid = filed["ticket"]["ticket_id"]

    # Rebrand & plain-language checks on receipt email
    receipt = filed["email_receipt"]
    assert receipt["sender"] == "noreply@solvex.local"
    assert "SolveX" in receipt["subject"]
    assert "Complaint Shield" not in receipt["html_body"]
    assert "SLA" not in receipt["html_body"]
    assert "Great interface overall." in receipt["html_body"]

    login_admin(adm)

    # Accept: Open -> In Progress
    r_accept = adm.post(
        f"/api/admin/tickets/{tid}/action",
        json={
            "action": "accept",
            "admin_note": "Internal triage note only for staff",
            "customer_message": "We started reviewing your report.",
        },
    )
    assert r_accept.status_code == 200
    assert r_accept.get_json()["ticket"]["status"] == "In Progress"

    # Cannot accept again once In Progress
    assert adm.post(f"/api/admin/tickets/{tid}/action", json={"action": "accept"}).status_code == 400

    # Escalate: raises priority one level and sets status to Escalated
    prev_priority = r_accept.get_json()["ticket"]["priority"]
    r_esc = adm.post(f"/api/admin/tickets/{tid}/action", json={"action": "escalate"})
    assert r_esc.status_code == 200
    esc_ticket = r_esc.get_json()["ticket"]
    assert esc_ticket["status"] == "Escalated"
    expected_priority = {"Low": "Medium", "Medium": "High", "High": "High"}[prev_priority]
    assert esc_ticket["priority"] == expected_priority

    # Customer cannot see internal admin_note, sees customer_message & friendly status
    cust_list = cust.get("/api/tickets").get_json()["tickets"]
    assert "admin_note" not in cust_list[0]
    assert cust_list[0]["customer_message"] == "We started reviewing your report."
    assert cust_list[0]["status_label"] == "Escalated to senior team"

    # Customer cannot cancel once no longer Open
    assert (
        cust.post(f"/api/tickets/{tid}/cancel", json={"reason": "Changed my mind"}).status_code
        == 400
    )

    # Resolve is final — further actions must fail
    r_res = adm.post(f"/api/admin/tickets/{tid}/action", json={"action": "resolve"})
    assert r_res.status_code == 200
    assert r_res.get_json()["ticket"]["status"] == "Resolved"
    assert (
        adm.post(
            f"/api/admin/tickets/{tid}/action",
            json={"action": "cancel", "reason": "Too late to cancel"},
        ).status_code
        == 400
    )

    # Second ticket: test cancel reason validation (3-300 chars) + CSV formula neutralization
    filed2 = file_ticket(cust, text='=HYPERLINK("http://evil.local","click")')
    tid2 = filed2["ticket"]["ticket_id"]

    assert adm.post(f"/api/admin/tickets/{tid2}/action", json={"action": "cancel"}).status_code == 400
    assert (
        adm.post(f"/api/admin/tickets/{tid2}/action", json={"action": "cancel", "reason": "no"}).status_code
        == 400
    )
    assert (
        adm.post(
            f"/api/admin/tickets/{tid2}/action",
            json={"action": "cancel", "reason": "x" * 301},
        ).status_code
        == 400
    )

    r_cancel = adm.post(
        f"/api/admin/tickets/{tid2}/action",
        json={"action": "cancel", "reason": "Duplicate submission"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.get_json()["ticket"]["status"] == "Cancelled"

    # Audit log recorded all actions
    events = adm.get("/api/admin/activity").get_json()["events"]
    actions = {e["action"] for e in events}
    assert {"created", "accept", "escalate", "resolve", "cancel"}.issubset(actions)

    # Status-change emails delivered to customer mailbox
    emails = cust.get("/api/emails").get_json()["emails"]
    subjects = [e["subject"] for e in emails]
    assert any(f"Your SolveX ticket {tid} is now Being worked on" in s for s in subjects)
    assert any(f"Your SolveX ticket {tid} is now Escalated to senior team" in s for s in subjects)
    assert any(f"Your SolveX ticket {tid} is now Resolved" in s for s in subjects)

    # CSV export neutralizes leading formula characters
    csv_res = adm.get("/api/admin/tickets/export")
    assert csv_res.status_code == 200
    assert "'=HYPERLINK" in csv_res.get_data(as_text=True)


def test_customer_can_cancel_own_open_ticket(app_ctx):
    server, _ = app_ctx
    c1 = server.app.test_client()
    c2 = server.app.test_client()

    register_customer(c1, email="c1@example.com", name="Customer One")
    tid = file_ticket(c1)["ticket"]["ticket_id"]

    # Another customer cannot cancel c1's ticket
    register_customer(c2, email="c2@example.com", name="Customer Two")
    assert c2.post(f"/api/tickets/{tid}/cancel", json={"reason": "Not mine"}).status_code == 403

    # Owner can cancel while Open with valid reason
    assert c1.post(f"/api/tickets/{tid}/cancel", json={"reason": "ok"}).status_code == 400
    res = c1.post(f"/api/tickets/{tid}/cancel", json={"reason": "Issue resolved on my end"})
    assert res.status_code == 200
    assert res.get_json()["ticket"]["status"] == "Cancelled"


def test_migration_preserves_legacy_users_db_data(tmp_path, monkeypatch):
    import server

    legacy_db = tmp_path / "legacy_users.db"

    # Build a pre-SolveX schema with NOT NULL severity & urgency and no role/status/rating columns
    with sqlite3.connect(legacy_db) as conn:
        conn.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE complaints_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ticket_id TEXT NOT NULL,
                complaint_text TEXT NOT NULL,
                complaint_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                urgency TEXT NOT NULL,
                customer_tier TEXT NOT NULL,
                priority TEXT NOT NULL,
                sla_target TEXT NOT NULL,
                confidence REAL NOT NULL,
                needs_review INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO users (name, email, password_hash, created_at)
            VALUES (?, ?, ?, ?)
            """,
            ("Legacy User", "legacy@example.com", generate_password_hash("oldpass123"), "2026-10-01 10:00:00 UTC"),
        )
        conn.execute(
            """
            INSERT INTO complaints_log (
                user_id, ticket_id, complaint_text, complaint_type,
                severity, urgency, customer_tier, priority, sla_target,
                confidence, needs_review, created_at
            ) VALUES (
                1, 'TKT-1001', 'Legacy complaint text', 'Technical Issue',
                'High', 'Immediate', 'VIP', 'High', 'within 2 hours',
                0.85, 0, '2026-10-01 10:05:00 UTC'
            )
            """
        )

    monkeypatch.setattr(server, "DB_PATH", str(legacy_db))
    server.init_db()

    with server.get_db() as conn:
        user_row = conn.execute(
            "SELECT name, email, role FROM users WHERE email = 'legacy@example.com'"
        ).fetchone()
        assert user_row is not None
        assert user_row["name"] == "Legacy User"
        assert user_row["role"] == "customer"

        ticket_row = conn.execute(
            "SELECT * FROM complaints_log WHERE ticket_id = 'TKT-1001'"
        ).fetchone()
        assert ticket_row is not None
        assert ticket_row["complaint_text"] == "Legacy complaint text"
        assert ticket_row["status"] == "Open"

        cols = {r["name"] for r in conn.execute("PRAGMA table_info(complaints_log)").fetchall()}
        assert "severity" not in cols
        assert "urgency" not in cols
        for required_col in (
            "status",
            "product_review",
            "service_rating",
            "rating_comment",
            "rated_at",
            "admin_note",
            "cancel_reason",
            "updated_at",
        ):
            assert required_col in cols

        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "ticket_events" in tables
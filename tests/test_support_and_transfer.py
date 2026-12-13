from tests.conftest import register_and_login, auth_header


def test_transfer_ride_returns_virtual_account(client):
    rider = register_and_login(client, role="rider", email="vt-rider@example.com")
    driver = register_and_login(
        client, role="driver", email="vt-driver@example.com",
        bank_account_number="0123456789", vehicle_reg_number="VTA111ZZ",
    )

    r = client.post(
        "/api/rides",
        json={
            "driver_id": driver["id"], "distance_km": 5, "duration_minutes": 10,
            "payment_method": "transfer",
        },
        headers=auth_header(rider["access"]),
    )
    assert r.status_code == 201
    body = r.get_json()
    assert body["payment_method"] == "transfer"
    va = body["virtual_account"]
    assert va["bank"] == "RHPTPS Sandbox Bank"
    assert va["account_number"].startswith("00")
    assert len(va["account_number"]) == 10
    assert "test user" in va["account_name"].lower()


def test_card_ride_has_no_virtual_account(client):
    rider = register_and_login(client, role="rider", email="card-rider@example.com")
    driver = register_and_login(
        client, role="driver", email="card-driver@example.com",
        bank_account_number="0123456789", vehicle_reg_number="CDA111ZZ",
    )

    r = client.post(
        "/api/rides",
        json={"driver_id": driver["id"], "distance_km": 5, "duration_minutes": 10, "payment_method": "card"},
        headers=auth_header(rider["access"]),
    )
    body = r.get_json()
    assert "virtual_account" not in body


def test_submit_support_ticket_without_auth(client):
    r = client.post("/api/support", json={
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "reason": "suspended",
        "message": "My account got suspended and I don't know why.",
    })
    assert r.status_code == 201
    assert "ticket_id" in r.get_json()


def test_support_ticket_validation(client):
    r = client.post("/api/support", json={"full_name": "", "email": "not-an-email", "message": "hi"})
    assert r.status_code == 400
    errors = r.get_json()["errors"]
    assert any("full_name" in e for e in errors)
    assert any("email" in e for e in errors)


def test_admin_can_list_and_resolve_support_tickets(client, app):
    client.post("/api/support", json={
        "full_name": "Jane Doe", "email": "jane2@example.com", "reason": "payment",
        "message": "I was charged twice for one trip.",
    })

    from app.models import Admin
    from app.extensions import db
    with app.app_context():
        admin = Admin(full_name="Support Admin", email="supportadmin@example.com", role_level="support")
        admin.set_password("adminpass1")
        db.session.add(admin)
        db.session.commit()

    login = client.post("/api/auth/login", json={"email": "supportadmin@example.com", "password": "adminpass1"}).get_json()

    r = client.get("/api/admin/support-tickets", headers=auth_header(login["access"]))
    assert r.status_code == 200
    tickets = r.get_json()
    assert len(tickets) == 1
    ticket_id = tickets[0]["ticket_id"]

    r = client.patch(
        f"/api/admin/support-tickets/{ticket_id}",
        json={"status": "resolved"},
        headers=auth_header(login["access"]),
    )
    assert r.status_code == 200
    assert r.get_json()["status"] == "resolved"


def test_admin_can_reactivate_suspended_rider_via_support_ticket(client, app):
    from app.models import Admin, User
    from app.extensions import db

    rider = register_and_login(client, role="rider", email="suspended-rider@example.com")

    with app.app_context():
        db_rider = User.query.get(rider["id"])
        db_rider.is_suspended = True
        db_rider.suspended_reason = "Confirmed fraud on transaction xyz"
        db.session.commit()

        admin = Admin(full_name="Trust Admin", email="trustadmin@example.com", role_level="super-admin")
        admin.set_password("adminpass1")
        db.session.add(admin)
        db.session.commit()

    # suspended rider can't log in
    r = client.post("/api/auth/login", json={"email": "suspended-rider@example.com", "password": "supersecret1"})
    assert r.status_code == 403

    # they submit a support ticket
    ticket = client.post("/api/support", json={
        "full_name": "Suspended Rider", "email": "suspended-rider@example.com",
        "reason": "suspended", "message": "Please review my suspension, I think it was a mistake.",
    }).get_json()

    admin_login = client.post("/api/auth/login", json={"email": "trustadmin@example.com", "password": "adminpass1"}).get_json()

    r = client.patch(
        f"/api/admin/support-tickets/{ticket['ticket_id']}",
        json={"status": "resolved", "reactivate_rider": True},
        headers=auth_header(admin_login["access"]),
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["reactivation"]["found"] is True
    assert body["reactivation"]["was_suspended"] is True
    assert body["reactivation"]["reactivated"] is True

    # rider can log in again now
    r = client.post("/api/auth/login", json={"email": "suspended-rider@example.com", "password": "supersecret1"})
    assert r.status_code == 200

    with app.app_context():
        db_rider = User.query.filter_by(email="suspended-rider@example.com").first()
        assert db_rider.is_suspended is False
        assert db_rider.suspended_reason is None

        from app.models import EmailLog
        assert EmailLog.query.filter_by(to_email="suspended-rider@example.com").filter(
            EmailLog.subject.ilike("%reactivated%")
        ).count() == 1


def test_reactivate_no_matching_rider_reports_not_found(client, app):
    from app.models import Admin
    from app.extensions import db
    with app.app_context():
        admin = Admin(full_name="Trust Admin2", email="trustadmin2@example.com", role_level="super-admin")
        admin.set_password("adminpass1")
        db.session.add(admin)
        db.session.commit()
    admin_login = client.post("/api/auth/login", json={"email": "trustadmin2@example.com", "password": "adminpass1"}).get_json()

    ticket = client.post("/api/support", json={
        "full_name": "Nobody", "email": "no-such-rider@example.com",
        "reason": "suspended", "message": "please help me",
    }).get_json()

    r = client.patch(
        f"/api/admin/support-tickets/{ticket['ticket_id']}",
        json={"status": "resolved", "reactivate_rider": True},
        headers=auth_header(admin_login["access"]),
    )
    assert r.get_json()["reactivation"]["found"] is False

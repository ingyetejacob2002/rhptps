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

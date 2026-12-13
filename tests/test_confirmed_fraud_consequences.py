from tests.conftest import register_and_login, auth_header


def _trigger_fraud_alert(client):
    """Books two rapid same-location trips to clear the fraud threshold
    (mirrors tests/test_fraud.py), returns (rider, driver, alert_id)."""
    rider = register_and_login(client, role="rider", email="fraudee@example.com")
    driver = register_and_login(
        client, role="driver", email="fraudee-driver@example.com",
        bank_account_number="0123456789", vehicle_reg_number="FRD111ZZ",
    )

    for i in range(2):
        ride = client.post(
            "/api/rides",
            json={
                "driver_id": driver["id"], "distance_km": 12.0, "duration_minutes": 5,
                "pickup_location": "Same Spot", "dropoff_location": "same spot",
            },
            headers=auth_header(rider["access"]),
        ).get_json()
        client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": f"conf-fraud-key-{i}"},
            headers=auth_header(rider["access"]),
        )

    from app.models import FraudAlert
    alert = FraudAlert.query.order_by(FraudAlert.created_at.desc()).first()
    return rider, driver, alert.alert_id


def _seed_admin(app):
    from app.models import Admin
    from app.extensions import db
    with app.app_context():
        admin = Admin(full_name="Ada Admin", email="confirmadmin@example.com", role_level="super-admin")
        admin.set_password("adminpass1")
        db.session.add(admin)
        db.session.commit()


def test_confirming_fraud_suspends_rider_and_emails_them(client, app):
    rider, driver, alert_id = _trigger_fraud_alert(client)
    _seed_admin(app)
    admin_login = client.post(
        "/api/auth/login", json={"email": "confirmadmin@example.com", "password": "adminpass1"}
    ).get_json()

    r = client.patch(
        f"/api/admin/fraud-alerts/{alert_id}",
        json={"review_status": "confirmed_fraud"},
        headers=auth_header(admin_login["access"]),
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["consequences"]["rider_suspended"] is True
    assert body["consequences"]["driver_notified"] is True

    with app.app_context():
        from app.models import User, EmailLog
        db_rider = User.query.get(rider["id"])
        assert db_rider.is_suspended is True
        assert db_rider.suspended_at is not None

        email = EmailLog.query.filter_by(to_email="fraudee@example.com").first()
        assert email is not None
        assert "suspended" in email.subject.lower()


def test_confirming_fraud_notifies_driver(client, app):
    rider, driver, alert_id = _trigger_fraud_alert(client)
    _seed_admin(app)
    admin_login = client.post(
        "/api/auth/login", json={"email": "confirmadmin@example.com", "password": "adminpass1"}
    ).get_json()

    client.patch(
        f"/api/admin/fraud-alerts/{alert_id}",
        json={"review_status": "confirmed_fraud"},
        headers=auth_header(admin_login["access"]),
    )

    r = client.get("/api/notifications", headers=auth_header(driver["access"]))
    assert r.status_code == 200
    items = r.get_json()
    assert len(items) == 1
    assert "fraud" in items[0]["title"].lower()
    assert items[0]["is_read"] is False


def test_suspended_rider_cannot_log_in(client, app):
    rider, driver, alert_id = _trigger_fraud_alert(client)
    _seed_admin(app)
    admin_login = client.post(
        "/api/auth/login", json={"email": "confirmadmin@example.com", "password": "adminpass1"}
    ).get_json()
    client.patch(
        f"/api/admin/fraud-alerts/{alert_id}",
        json={"review_status": "confirmed_fraud"},
        headers=auth_header(admin_login["access"]),
    )

    r = client.post("/api/auth/login", json={"email": "fraudee@example.com", "password": "supersecret1"})
    assert r.status_code == 403
    assert "suspended" in r.get_json()["detail"].lower()


def test_suspended_rider_cannot_create_new_ride(client, app):
    rider, driver, alert_id = _trigger_fraud_alert(client)
    _seed_admin(app)
    admin_login = client.post(
        "/api/auth/login", json={"email": "confirmadmin@example.com", "password": "adminpass1"}
    ).get_json()
    client.patch(
        f"/api/admin/fraud-alerts/{alert_id}",
        json={"review_status": "confirmed_fraud"},
        headers=auth_header(admin_login["access"]),
    )

    # Their old access token is still cryptographically valid (short-lived
    # JWTs aren't revoked server-side), but the endpoint itself must
    # still refuse them now that they're suspended.
    r = client.post(
        "/api/rides",
        json={"driver_id": driver["id"], "distance_km": 5, "duration_minutes": 10},
        headers=auth_header(rider["access"]),
    )
    assert r.status_code == 403
    assert "suspended" in r.get_json()["detail"].lower()


def test_confirming_already_confirmed_alert_does_not_duplicate_email(client, app):
    rider, driver, alert_id = _trigger_fraud_alert(client)
    _seed_admin(app)
    admin_login = client.post(
        "/api/auth/login", json={"email": "confirmadmin@example.com", "password": "adminpass1"}
    ).get_json()

    for _ in range(2):
        client.patch(
            f"/api/admin/fraud-alerts/{alert_id}",
            json={"review_status": "confirmed_fraud"},
            headers=auth_header(admin_login["access"]),
        )

    with app.app_context():
        from app.models import EmailLog, Notification
        assert EmailLog.query.filter_by(to_email="fraudee@example.com").count() == 1
        assert Notification.query.filter_by(recipient_id=driver["id"]).count() == 1

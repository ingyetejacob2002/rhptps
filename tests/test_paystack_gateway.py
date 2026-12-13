from unittest.mock import patch, MagicMock

from tests.conftest import register_and_login, auth_header


def _paystack_ride(client, app, method="card"):
    app.config["PAYSTACK_SECRET_KEY"] = "sk_test_fake_key_for_tests"
    rider = register_and_login(client, role="rider", email="pstest-rider@example.com")
    driver = register_and_login(
        client, role="driver", email="pstest-driver@example.com",
        bank_account_number="0123456789", vehicle_reg_number="PST111ZZ",
    )
    ride = client.post(
        "/api/rides",
        json={"driver_id": driver["id"], "distance_km": 7.4, "duration_minutes": 18, "payment_method": method},
        headers=auth_header(rider["access"]),
    ).get_json()
    return rider, driver, ride


def _fake_response(json_body, ok=True):
    resp = MagicMock()
    resp.ok = ok
    resp.json.return_value = json_body
    return resp


def test_capture_redirects_to_paystack_when_configured(client, app):
    rider, driver, ride = _paystack_ride(client, app)

    fake_init_response = _fake_response({
        "status": True,
        "data": {
            "authorization_url": "https://checkout.paystack.com/abc123",
            "access_code": "abc123",
            "reference": "will-be-overwritten",
        },
    })

    with patch("app.paystack_gateway.requests.post", return_value=fake_init_response) as mock_post:
        r = client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": "ps-key-001"},
            headers=auth_header(rider["access"]),
        )

    assert r.status_code == 200
    body = r.get_json()
    assert body["mode"] == "redirect"
    assert body["authorization_url"] == "https://checkout.paystack.com/abc123"

    # Confirms we called Paystack with amount in kobo and the rider's email
    call_kwargs = mock_post.call_args
    assert call_kwargs.kwargs["json"]["amount"] == 113600  # \u20a61,136.00 -> kobo
    assert call_kwargs.kwargs["json"]["email"] == "pstest-rider@example.com"
    assert call_kwargs.kwargs["json"]["reference"] == "ps-key-001"

    with app.app_context():
        from app.models import Transaction
        txn = Transaction.query.filter_by(idempotency_key="ps-key-001").first()
        assert txn is not None
        assert txn.status == "pending"


def test_capture_falls_back_to_simulated_gateway_when_not_configured(client, app):
    # No PAYSTACK_SECRET_KEY set (TestConfig default) -> old simulated path
    rider = register_and_login(client, role="rider", email="sim-rider@example.com")
    driver = register_and_login(
        client, role="driver", email="sim-driver@example.com",
        bank_account_number="0123456789", vehicle_reg_number="SIM111ZZ",
    )
    ride = client.post(
        "/api/rides",
        json={"driver_id": driver["id"], "distance_km": 7.4, "duration_minutes": 18, "payment_method": "card"},
        headers=auth_header(rider["access"]),
    ).get_json()

    r = client.post(
        f"/api/payments/{ride['ride_id']}/capture",
        json={"idempotency_key": "sim-key-001"},
        headers=auth_header(rider["access"]),
    )
    body = r.get_json()
    assert "mode" not in body
    assert body["status"] in {"success", "failed"}


def test_callback_verifies_and_marks_transaction_successful(client, app):
    rider, driver, ride = _paystack_ride(client, app)

    with patch("app.paystack_gateway.requests.post", return_value=_fake_response({
        "status": True,
        "data": {"authorization_url": "https://checkout.paystack.com/xyz", "access_code": "xyz", "reference": "ps-key-002"},
    })):
        client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": "ps-key-002"},
            headers=auth_header(rider["access"]),
        )

    with patch("app.paystack_gateway.requests.get", return_value=_fake_response({
        "status": True,
        "data": {"status": "success", "amount": 113600, "gateway_response": "Approved", "reference": "ps-key-002"},
    })):
        r = client.get("/api/payments/callback?reference=ps-key-002", follow_redirects=False)

    assert r.status_code == 302
    assert "/payment-result?status=success" in r.headers["Location"]

    with app.app_context():
        from app.models import Transaction, Payment
        txn = Transaction.query.filter_by(idempotency_key="ps-key-002").first()
        assert txn.status == "success"
        assert txn.payment.payment_status == "captured"


def test_callback_marks_transaction_failed_on_declined_payment(client, app):
    rider, driver, ride = _paystack_ride(client, app)

    with patch("app.paystack_gateway.requests.post", return_value=_fake_response({
        "status": True,
        "data": {"authorization_url": "https://checkout.paystack.com/xyz2", "access_code": "xyz2", "reference": "ps-key-003"},
    })):
        client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": "ps-key-003"},
            headers=auth_header(rider["access"]),
        )

    with patch("app.paystack_gateway.requests.get", return_value=_fake_response({
        "status": True,
        "data": {"status": "failed", "amount": 113600, "gateway_response": "Declined", "reference": "ps-key-003"},
    })):
        r = client.get("/api/payments/callback?reference=ps-key-003", follow_redirects=False)

    assert "/payment-result?status=failed" in r.headers["Location"]
    with app.app_context():
        from app.models import Transaction
        txn = Transaction.query.filter_by(idempotency_key="ps-key-003").first()
        assert txn.status == "failed"
        assert txn.payment.payment_status == "failed"


def test_callback_with_unknown_reference_redirects_to_error(client, app):
    r = client.get("/api/payments/callback?reference=does-not-exist", follow_redirects=False)
    assert "/payment-result?status=error" in r.headers["Location"]


def test_repeated_capture_with_pending_transaction_returns_409(client, app):
    rider, driver, ride = _paystack_ride(client, app)

    with patch("app.paystack_gateway.requests.post", return_value=_fake_response({
        "status": True,
        "data": {"authorization_url": "https://checkout.paystack.com/rep", "access_code": "rep", "reference": "ps-key-004"},
    })):
        client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": "ps-key-004"},
            headers=auth_header(rider["access"]),
        )
        r2 = client.post(
            f"/api/payments/{ride['ride_id']}/capture",
            json={"idempotency_key": "ps-key-004"},
            headers=auth_header(rider["access"]),
        )
    assert r2.status_code == 409

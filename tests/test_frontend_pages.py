def test_root_renders_welcome_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"Get started" in r.data


def test_login_page_renders(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert b"Log in" in r.data


def test_register_page_renders(client):
    r = client.get("/register")
    assert r.status_code == 200
    assert b"Create account" in r.data


def test_support_page_renders(client):
    r = client.get("/support")
    assert r.status_code == 200
    assert b"Contact support" in r.data


def test_rider_pages_render(client):
    for path in ["/ride", "/receipts", "/history", "/payment-result"]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert b'meta name="required-role" content="rider"' in r.data


def test_driver_pages_render(client):
    for path in ["/driver", "/driver/trips"]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert b'meta name="required-role" content="driver"' in r.data


def test_admin_pages_render(client):
    for path in ["/admin", "/admin/fraud-alerts", "/admin/payouts", "/admin/transactions", "/admin/support-tickets"]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert b'meta name="required-role" content="admin"' in r.data

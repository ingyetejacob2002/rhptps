from tests.conftest import register_and_login, auth_header


def test_rider_can_list_drivers(client):
    rider = register_and_login(client, role="rider", email="lister@example.com")
    register_and_login(
        client, role="driver", email="listed-driver@example.com",
        full_name="Musa Driver", bank_account_number="0123456789", vehicle_reg_number="BEN123XY",
    )

    r = client.get("/api/drivers", headers=auth_header(rider["access"]))
    assert r.status_code == 200
    names = [d["full_name"] for d in r.get_json()]
    assert "Musa Driver" in names


def test_driver_list_empty_when_no_drivers_registered(client):
    rider = register_and_login(client, role="rider", email="lonely-rider@example.com")
    r = client.get("/api/drivers", headers=auth_header(rider["access"]))
    assert r.status_code == 200
    assert r.get_json() == []


def test_driver_cannot_list_drivers(client):
    driver = register_and_login(
        client, role="driver", email="not-allowed@example.com",
        bank_account_number="0123456789", vehicle_reg_number="XYZ999AA",
    )
    r = client.get("/api/drivers", headers=auth_header(driver["access"]))
    assert r.status_code == 403

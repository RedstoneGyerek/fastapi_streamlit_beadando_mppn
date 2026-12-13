from sqlalchemy.orm import Session

from backend_flask import Ugyfel, create_app


def test_customer_creation_round_trips_through_test_database(tmp_path):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'integration.db'}"
    app = create_app(database_url=database_url, secret_key="test-secret")
    app.config.update(TESTING=True)
    client = app.test_client()

    registration = client.post(
        "/users",
        json={"username": "integration-user", "password": "test-password-123"},
    )
    assert registration.status_code == 201
    login = client.post(
        "/sessions",
        json={"username": "integration-user", "password": "test-password-123"},
    )
    assert login.status_code == 201

    payload = {
        "vezeteknev": "Teszt",
        "keresztnev": "Anna",
        "email": "anna.integration@example.com",
        "szul": 1990,
    }
    created = client.post("/ugyfelek", json=payload)
    assert created.status_code == 201
    customer_id = created.get_json()["id"]

    duplicate_payload = {
        **payload,
        "keresztnev": "Bela",
        "email": "ANNA.INTEGRATION@example.com",
    }
    duplicate_created = client.post("/ugyfelek", json=duplicate_payload)
    assert duplicate_created.status_code == 201

    retrieved = client.get(f"/ugyfelek/{customer_id}")
    assert retrieved.status_code == 200
    assert {
        key: retrieved.get_json()[key]
        for key in ("vezeteknev", "keresztnev", "email", "szul")
    } == payload

    duplicates = client.get("/ugyfelek/duplikatumok")
    assert duplicates.status_code == 200
    assert duplicates.get_json() == [
        {
            "email": "anna.integration@example.com",
            "count": 2,
            "customer_ids": sorted([customer_id, duplicate_created.get_json()["id"]]),
        }
    ]

    engine = app.config["DATABASE_ENGINE"]
    with Session(engine) as database:
        stored = database.get(Ugyfel, customer_id)
        assert stored is not None
        assert stored.email == payload["email"]

    engine.dispose()

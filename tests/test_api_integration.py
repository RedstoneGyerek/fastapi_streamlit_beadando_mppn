import threading
import time
from concurrent.futures import ThreadPoolExecutor

from flask import request
from sqlalchemy.orm import Session

from backend_flask import Ugyfel, create_app
from backend_flask_render import create_app as create_render_app


def test_root_advertises_customer_creation_link(tmp_path):
    for name, app_factory in (
        ("default", create_app),
        ("render", create_render_app),
    ):
        database_url = f"sqlite+pysqlite:///{tmp_path / f'{name}.db'}"
        app = app_factory(database_url=database_url, secret_key="test-secret")
        app.config.update(TESTING=True)

        with app.test_client() as client:
            response = client.get("/")

        assert response.status_code == 200
        assert response.get_json()["_links"]["create-customer"] == {
            "href": "/ugyfelek",
            "method": "POST",
        }
        app.config["DATABASE_ENGINE"].dispose()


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


def test_snapshot_lock_blocks_database_writes_until_released(tmp_path):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'snapshot-lock.db'}"
    app = create_app(database_url=database_url, secret_key="test-secret")
    app.config.update(
        TESTING=True,
        SNAPSHOT_CONTROL_TOKEN="test-snapshot-control-token",
    )
    write_request_started = threading.Event()

    @app.before_request
    def observe_write_request():
        if request.path == "/users":
            write_request_started.set()

    client = app.test_client()
    control_headers = {
        "X-Snapshot-Control-Token": "test-snapshot-control-token"
    }
    locked = client.post("/maintenance/snapshot-lock", headers=control_headers)
    assert locked.status_code == 200
    lock_id = locked.get_json()["lock_id"]
    competing_lock = client.post(
        "/maintenance/snapshot-lock",
        headers=control_headers,
    )
    assert competing_lock.status_code == 409

    def create_user():
        with app.test_client() as write_client:
            return write_client.post(
                "/users",
                json={"username": "blocked-user", "password": "test-password-123"},
            )

    with ThreadPoolExecutor(max_workers=1) as executor:
        pending_write = executor.submit(create_user)
        try:
            assert write_request_started.wait(timeout=2)
            time.sleep(0.05)
            assert not pending_write.done()
        finally:
            unlocked = client.delete(
                "/maintenance/snapshot-lock",
                headers=control_headers,
                json={"lock_id": lock_id},
            )
            assert unlocked.status_code == 204
        assert pending_write.result(timeout=2).status_code == 201

    app.config["DATABASE_ENGINE"].dispose()

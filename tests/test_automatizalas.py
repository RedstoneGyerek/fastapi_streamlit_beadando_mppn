import asyncio
import json

import httpx
import pytest

import automatizalas
from automatizalas import collect_data, load_snapshot, save_snapshot


def test_collect_data_retries_temporary_backend_failure():
    root_requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal root_requests
        if request.url.path == "/":
            root_requests += 1
            if root_requests == 1:
                return httpx.Response(503)
            return httpx.Response(
                200,
                json={"_links": {"customers": {"href": "/ugyfelek"}}},
            )
        return httpx.Response(200, json=[])

    result = asyncio.run(collect_data(httpx.MockTransport(handler)))

    assert root_requests == 3
    assert result["ugyfelek"] == []
    assert result["recent"] == []


def test_load_snapshot_rejects_missing_and_malformed_files(tmp_path):
    missing = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        load_snapshot(missing)

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_snapshot(malformed)

    invalid_shape = tmp_path / "invalid-shape.json"
    invalid_shape.write_text(
        json.dumps({"updated_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="szerkezete"):
        load_snapshot(invalid_shape)

    invalid_timestamp = tmp_path / "invalid-timestamp.json"
    invalid_timestamp.write_text(json.dumps({"updated_at": "now"}), encoding="utf-8")
    with pytest.raises(ValueError, match="ISO"):
        load_snapshot(invalid_timestamp)

    invalid_row = tmp_path / "invalid-row.json"
    invalid_row.write_text(
        json.dumps(
            {
                "updated_at": "2026-01-01T00:00:00+00:00",
                "ugyfelek": [{}],
                "recent": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="szerkezete"):
        load_snapshot(invalid_row)


def test_save_snapshot_recovers_from_stale_temporary_file(tmp_path):
    output = tmp_path / "snapshot.json"
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text("partial previous write", encoding="utf-8")
    expected = {
        "updated_at": "2026-01-01T00:00:00+00:00",
        "ugyfelek": [],
        "recent": [],
    }

    save_snapshot(expected, output)

    assert load_snapshot(output) == expected
    assert not temporary.exists()


def test_refresh_holds_snapshot_lock_until_file_is_saved(tmp_path, monkeypatch):
    events = []
    expected = {
        "updated_at": "2026-01-01T00:00:00+00:00",
        "ugyfelek": [],
        "recent": [],
    }

    def handle_lock_request(request):
        events.append(request.method)
        assert request.headers["X-Snapshot-Control-Token"] == "test-token"
        if request.method == "POST":
            return httpx.Response(200, json={"lock_id": "test-lock"})
        return httpx.Response(204)

    original_client = httpx.Client
    transport = httpx.MockTransport(handle_lock_request)
    monkeypatch.setattr(
        automatizalas.httpx,
        "Client",
        lambda *args, **kwargs: original_client(
            *args,
            transport=transport,
            **kwargs,
        ),
    )
    monkeypatch.setattr(automatizalas, "SNAPSHOT_CONTROL_TOKEN", "test-token")

    async def collect():
        events.append("collect")
        return expected

    def save(data, output):
        events.append("save")
        save_snapshot(data, output)

    monkeypatch.setattr(automatizalas, "collect_data", collect)
    monkeypatch.setattr(automatizalas, "save_snapshot", save)
    output = tmp_path / "snapshot.json"

    assert automatizalas.refresh(output)
    assert events == ["POST", "collect", "save", "DELETE"]
    assert load_snapshot(output) == expected

import asyncio
import json

import httpx
import pytest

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

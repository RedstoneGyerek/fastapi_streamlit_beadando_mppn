"""Scheduled asynchronous customer-data snapshot collection."""

import argparse
import asyncio
import json
import logging
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv

load_dotenv()

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8001").strip().rstrip("/")
SNAPSHOT = Path(__file__).with_name("snapshot.json")
logger = logging.getLogger(__name__)
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
SNAPSHOT_CONTROL_TOKEN = os.environ.get("SNAPSHOT_CONTROL_TOKEN", "")


async def _get(
    client: httpx.AsyncClient,
    url: str,
    params: Mapping[str, int] | None = None,
) -> httpx.Response:
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = await client.get(url, params=params)
            if (
                response.status_code not in RETRYABLE_STATUSES
                or attempt == MAX_ATTEMPTS - 1
            ):
                response.raise_for_status()
            else:
                logger.warning(
                    "Átmeneti backend hiba; újrapróbálkozás: HTTP %s, kísérlet %s/%s",
                    response.status_code,
                    attempt + 1,
                    MAX_ATTEMPTS,
                )
                await asyncio.sleep(0.25 * (2**attempt))
                continue
            return response
        except httpx.TransportError:
            if attempt == MAX_ATTEMPTS - 1:
                raise
            logger.warning(
                "Átmeneti hálózati hiba; újrapróbálkozás: kísérlet %s/%s",
                attempt + 1,
                MAX_ATTEMPTS,
            )
            await asyncio.sleep(0.25 * (2**attempt))
    raise RuntimeError("A backend-kérés nem fejeződött be.")


async def fetch_ugyfelek(client: httpx.AsyncClient, szul: int) -> list[dict[str, Any]]:
    root_response = await _get(client, "/")
    root = root_response.json()
    if not isinstance(root, dict) or not isinstance(root.get("_links"), dict):
        raise ValueError("A backend nem küldött HATEOAS-hivatkozásokat.")
    customers_link = root["_links"].get("customers")
    if not isinstance(customers_link, dict) or not isinstance(
        customers_link.get("href"), str
    ):
        raise ValueError("A backend válaszából hiányzik az ügyféllista hivatkozása.")

    response = await _get(
        client,
        customers_link["href"],
        params={"szul": szul, "limit": 100},
    )
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict)
        or not {
            "id",
            "vezeteknev",
            "keresztnev",
            "email",
            "szul",
        } <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyféllistát küldte.")
    customer_fields = ("id", "vezeteknev", "keresztnev", "email", "szul")
    return [{field: row[field] for field in customer_fields} for row in rows]


async def collect_data(
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(
        base_url=API_URL,
        timeout=5,
        transport=transport,
    ) as client:
        results = await asyncio.gather(
            fetch_ugyfelek(client, 1930),
            fetch_ugyfelek(client, 1960),
            return_exceptions=True,
        )

    for label, result in zip(("ugyfelek", "recent"), results):
        if isinstance(result, Exception):
            logger.error(
                "Sikertelen részlekérés: %s (%s)",
                label,
                type(result).__name__,
            )
            raise result
    customers, recent = results
    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "ugyfelek": customers,
        "recent": recent,
    }


def save_snapshot(data: Mapping[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def load_snapshot(source: Path) -> dict[str, Any]:
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("A mentés nem érvényes UTF-8 JSON.") from error

    if not isinstance(data, dict) or not isinstance(data.get("updated_at"), str):
        raise ValueError("A mentés szerkezete nem megfelelő.")
    try:
        timestamp = datetime.fromisoformat(data["updated_at"].replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("A mentés időbélyege nem érvényes ISO-formátumú.") from error
    if timestamp.tzinfo is None:
        raise ValueError("A mentés időbélyegének időzónát kell tartalmaznia.")

    required_fields = {
        "id",
        "vezeteknev",
        "keresztnev",
        "email",
        "szul",
    }
    text_fields = required_fields - {"id", "szul"}
    for key in ("ugyfelek", "recent"):
        rows = data.get(key)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict)
            or not required_fields <= row.keys()
            or type(row["id"]) is not int
            or type(row["szul"]) is not int
            or any(not isinstance(row[field], str) for field in text_fields)
            for row in rows
        ):
            raise ValueError("A mentés szerkezete nem megfelelő.")
    return data


def refresh(output: Path = SNAPSHOT) -> bool:
    try:
        if not SNAPSHOT_CONTROL_TOKEN:
            raise RuntimeError("A SNAPSHOT_CONTROL_TOKEN nincs beállítva.")
        headers = {"X-Snapshot-Control-Token": SNAPSHOT_CONTROL_TOKEN}
        with httpx.Client(base_url=API_URL, timeout=60) as client:
            lock_response = client.post(
                "/maintenance/snapshot-lock",
                headers=headers,
            )
            lock_response.raise_for_status()
            lock_data = lock_response.json()
            lock_id = lock_data.get("lock_id") if isinstance(lock_data, dict) else None
            if not isinstance(lock_id, str):
                raise ValueError("A backend nem adott érvényes snapshot lock_id-t.")

            try:
                data = asyncio.run(collect_data())
                save_snapshot(data, output)
            finally:
                unlock_response = client.request(
                    "DELETE",
                    "/maintenance/snapshot-lock",
                    headers=headers,
                    json={"lock_id": lock_id},
                )
                unlock_response.raise_for_status()
    except (httpx.HTTPError, ValueError, OSError, RuntimeError):
        logger.exception(
            "Az adatfrissítés nem fejeződött be; a mentés vagy a zár feloldása sikertelen lehet."
        )
        return False
    logger.info(
        "Mentve: %s; betöltött ügyfelek: %s",
        output.name,
        len(data["ugyfelek"]),
    )
    return True


def make_scheduler(output: Path = SNAPSHOT, seconds: int = 3600):
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        refresh,
        trigger="interval",
        seconds=seconds,
        kwargs={"output": output},
        id="customer_snapshot",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
        next_run_time=datetime.now(timezone.utc),
    )
    return scheduler


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(
        description="Ügyféladatok időzített lekérése és atomikus JSON-mentése."
    )
    parser.add_argument("--schedule", action="store_true")
    parser.add_argument(
        "--interval",
        type=int,
        default=int(os.environ.get("MAINTENANCE_INTERVAL_SECONDS", "3600")),
    )
    parser.add_argument("--output", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("Az --interval értéke pozitív egész legyen.")

    if args.schedule:
        scheduler = make_scheduler(args.output, args.interval)
        try:
            scheduler.start()
        except KeyboardInterrupt:
            scheduler.shutdown(wait=True)
    else:
        raise SystemExit(0 if refresh(args.output) else 1)

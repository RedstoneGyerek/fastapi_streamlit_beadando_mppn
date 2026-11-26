import argparse
import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
import httpx
from apscheduler.schedulers.blocking import BlockingScheduler

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8001").strip().rstrip("/")
SNAPSHOT = Path(__file__).with_name("snapshot.json")
logger = logging.getLogger(__name__)

async def fetch_ugyfelek(client: httpx.AsyncClient, szul: int) -> list[dict]:
    root_response = await client.get("/")
    root_response.raise_for_status()
    root = root_response.json()
    if not isinstance(root, dict) or not isinstance(root.get("_links"), dict):
        raise ValueError("A backend nem küldött HATEOAS-hivatkozásokat.")
    customers_link = root["_links"].get("customers")
    if not isinstance(customers_link, dict) or not isinstance(
        customers_link.get("href"), str
    ):
        raise ValueError("A backend válaszából hiányzik az ügyféllista hivatkozása.")

    response = await client.get(
        customers_link["href"], params={"szul": szul, "limit": 100}
    )
    response.raise_for_status()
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
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    customer_fields = ("id", "vezeteknev", "keresztnev", "email", "szul")
    return [{field: row[field] for field in customer_fields} for row in rows]

async def collect_data() -> dict:
    async with httpx.AsyncClient(base_url=API_URL, timeout=5) as client:
        results = await asyncio.gather(fetch_ugyfelek(client, 1900), fetch_ugyfelek(client, 1960), return_exceptions=True)

    for label, result in zip(("ugyfelek", "recent"), results):
        if isinstance(result, Exception):
            logger.error("Sikertelen részlekérés: %s (%s)", label, type(result).__name__)
            raise result
    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "ugyfelek": results[0],
        "recent": results[1],
    }

def save_snapshot(data: dict, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)

def refresh(output: Path = SNAPSHOT) -> bool:
    try:
        data = asyncio.run(collect_data())
        save_snapshot(data, output)
    except (httpx.HTTPError, ValueError, OSError):
        logger.exception("Az adatfrissítés nem sikerült; a korábbi mentést nem cseréltük le.")
        return False
    logger.info("Mentve: %s; betöltött ügyfelek: %s", output.name, len(data["ugyfelek"]))
    return True

def make_scheduler(output: Path = SNAPSHOT, seconds: int = 60):
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        refresh,
        trigger="interval",
        seconds=seconds,
        kwargs={"output": output},
        id="book_snapshot",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
        next_run_time=datetime.now(timezone.utc)
    )
    return scheduler

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(description="Könyvadatok lekérése és JSON-mentése.")
    parser.add_argument("--schedule", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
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
# 8. hét – kibővített változat

# Egyszer: python automatizalas.py
# Ütemezve: python automatizalas.py --schedule --interval 60
# APScheduler 3.x: APScheduler>=3.10,<4. A 4.x más API-t használ.

import argparse
import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
import httpx
from apscheduler.schedulers.blocking import BlockingScheduler

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").strip().rstrip("/")
SNAPSHOT = Path(__file__).with_name("snapshot.json")
logger = logging.getLogger(__name__)

async def fetch_ugyfelek(client: httpx.AsyncClient, szul: int) -> list[dict]:
    response = await client.get("/ugyfelek", params={"szul": szul, "limit": 100})
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not {"id", "name", "email", "szul"} <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    return rows

async def collect_data() -> dict:
    # Egy kliens az adott futás feladataihoz, új kliens a következő asyncio.run hívásban.
    # Így nem próbálunk egy korábban bezárt eseményhurokhoz tartozó klienst újrahasználni.
    async with httpx.AsyncClient(base_url=API_URL, timeout=5) as client:
        # A gather együtt várja meg a feladatokat; a kérések I/O-várakozása átfedhet.
        # Ez nem teszi a CPU-igényes Python-számítást automatikusan párhuzamossá.
        results = await asyncio.gather(
            fetch_ugyfelek(client, 1900), fetch_ugyfelek(client, 1960), return_exceptions=True,
        )
        # return_exceptions=True: a hibák is eredményelemek lesznek, minden feladat lefut.
        # A közös kliens így csak a feladatok befejezése után záródik le.

    for label, result in zip(("ugyfelek", "recent"), results):
        if isinstance(result, Exception):
            logger.error("Sikertelen részlekérés: %s (%s)", label, type(result).__name__)
            raise result
    # A két HTTP-lekérés nem közös adatbázis-tranzakció.
    # Az eredmények az átadott feladatok sorrendjében állnak, nem érkezési sorrendben.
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
        temporary.replace(output)  # A kész fájl kerül a célhelyre, nem egy félig kiírt JSON.
    finally:
        temporary.unlink(missing_ok=True)  # Sikertelen íráskor se maradjon félkész fájl.

def refresh(output: Path = SNAPSHOT) -> bool:
    try:
        # Az asyncio.run eseményhurkot indít, lefuttatja a korutint, majd lezárja a hurkot.
        # Már futó eseményhurokban nem ezt hívjuk, hanem await collect_data()-t.
        data = asyncio.run(collect_data())
        save_snapshot(data, output)
    except (httpx.HTTPError, ValueError, OSError):
        # Hibás HTTP-válasz esetén a korábbi jó mentés változatlan marad.
        logger.exception("Az adatfrissítés nem sikerült; a korábbi mentést nem cseréltük le.")
        return False
    logger.info("Mentve: %s; betöltött ügyfelek: %s", output.name, len(data["ugyfelek"]))
    return True

def make_scheduler(output: Path = SNAPSHOT, seconds: int = 60):
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        refresh,
        trigger="interval",  # Ismétlődő időköz; cron triggerrel naptári időpont is megadható.
        seconds=seconds,
        kwargs={"output": output},  # Az ütemezett függvény kulcsszavas argumentuma.
        id="book_snapshot",
        max_instances=1,  # Egy korábbi futás mellé ne induljon új példány ebből a feladatból.
        coalesce=True,  # Több elmaradt esedékességet egyetlen pótló futássá von össze.
        misfire_grace_time=30,  # Ennél nagyobb késésnél az adott esedékesség kimarad.
        next_run_time=datetime.now(timezone.utc),
    )
    # Napi időpont alternatívája, nem az interval mellé:
    # scheduler.add_job(refresh, "cron", hour=8, minute=0, kwargs={"output": output})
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
            scheduler.start()  # Az ütemező életben tartja ezt a folyamatot.
        except KeyboardInterrupt:
            scheduler.shutdown(wait=True)  # A már futó feladat befejeződhet.
    else:
        raise SystemExit(0 if refresh(args.output) else 1)

# Egyszerűbb Python-alternatíva: schedule (külön telepítendő csomag).
# import schedule, time
# schedule.every(60).seconds.do(refresh)
# while True:
#     schedule.run_pending()
#     time.sleep(1)
# A schedule alapból egymás után futtatja a feladatokat; a folyamatnak futnia kell.

# Windows Feladatütemező: program = a .venv python.exe fájlja;
# argumentum = az automatizalas.py teljes útvonala, --schedule nélkül.
# cron: */5 * * * * /teljes/ut/.venv/bin/python /teljes/ut/automatizalas.py
# A külső ütemező az egyszer lefutó programot indítja. A teljes útvonalak fontosak.

# Ne indíts ütemezőt az app.py felső szintjén: a Streamlit újra és újra lefuttatná.
# Egy ilyen ütemező folyamatot indíts. A max_instances nem véd több külön folyamat között.
# A háttérfeladat nem használ st.* hívást, és nem üríti egy másik folyamat cache-ét.
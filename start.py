"""Start the Flask API, Streamlit UI, and scheduled snapshot job."""

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent
INTERVAL = os.environ.get("MAINTENANCE_INTERVAL_SECONDS", "3600")


def main() -> int:
    environment = os.environ.copy()
    environment.setdefault("SNAPSHOT_CONTROL_TOKEN", secrets.token_urlsafe(32))
    commands = [
        [sys.executable, "backend_flask.py"],
        [sys.executable, "-m", "streamlit", "run", "frontend.py"],
        [
            sys.executable,
            "automatizalas.py",
            "--schedule",
            "--interval",
            INTERVAL,
        ],
    ]
    processes: list[subprocess.Popen[bytes]] = []
    try:
        for command in commands:
            processes.append(subprocess.Popen(command, cwd=ROOT, env=environment))
        print(
            "Elindult a backend (http://127.0.0.1:8001), a Streamlit "
            "(http://localhost:8501) és az időzített adatellenőrzés."
        )
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        return next(
            (process.returncode or 1 for process in processes if process.poll() is not None),
            0,
        )
    except KeyboardInterrupt:
        return 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            if process.poll() is None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    raise SystemExit(main())

"""Cross-session launcher for Battle of Talingchan (BOT TCG) Deck Manager."""

from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _is_port_open(host: str = HOST, port: int = PORT, timeout: float = 0.5) -> bool:
    """Return True if a TCP server is already listening on (host, port)."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ensure_postgres() -> None:
    """Start Docker PostgreSQL container if available (non-fatal if already running)."""
    print("[1/3] Checking PostgreSQL container (docker compose up -d)...")
    try:
        subprocess.run(
            ["docker", "compose", "up", "-d"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except FileNotFoundError:
        print("[WARN] 'docker' command not found in PATH; assuming PostgreSQL is already running.")


def _open_browser_when_ready(timeout_seconds: float = 15.0) -> None:
    """Poll until the local server accepts connections, then open the default browser."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if _is_port_open(timeout=0.4):
            webbrowser.open(URL)
            return
        time.sleep(0.3)
    webbrowser.open(URL)


def main() -> int:
    _ensure_postgres()

    print(f"[2/3] Checking if BOT TCG Deck Manager is already running on {URL}...")
    if _is_port_open():
        print(f"[INFO] Server is already running on {URL} - opening browser.")
        webbrowser.open(URL)
        return 0

    print("[3/3] Starting BOT TCG Deck Manager...")
    print()
    print("=" * 72)
    print("  BOT TCG Deck Manager is running!")
    print(f"  URL: {URL}")
    print("  Keep this window open while using the app, or press Ctrl+C to stop.")
    print("=" * 72)
    print()

    thread = threading.Thread(target=_open_browser_when_ready, daemon=True)
    thread.start()

    try:
        uvicorn.run("app.server:app", host=HOST, port=PORT)
    except KeyboardInterrupt:
        print("\nStopped BOT TCG Deck Manager.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

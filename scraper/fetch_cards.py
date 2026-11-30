"""Polite fetcher and local cache for bottcg.com card data."""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

BASE_SITE_URL = "https://bottcg.com"
CARDS_PAGE_URL = f"{BASE_SITE_URL}/cards"
FALLBACK_CARDS_JSON_URL = "https://cdn.bottcg.com/data/cards.94240c40.json"
DEFAULT_RAW_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "bottcg_cards_raw.json"

_JS_SRC_RE = re.compile(r'src="([^"]+\.js[^"]*)"')
_CARDS_JSON_RE = re.compile(r"https://cdn\.bottcg\.com/data/cards\.[a-zA-Z0-9]+\.json")


def discover_cards_json_url(client: httpx.Client, request_delay: float = 0.1) -> str:
    """Discover the current CDN cards JSON URL from bottcg.com/cards JS chunks."""
    resp = client.get(CARDS_PAGE_URL)
    resp.raise_for_status()
    scripts = _JS_SRC_RE.findall(resp.text)

    for src in scripts:
        url = f"{BASE_SITE_URL}{src}" if src.startswith("/") else src
        if "bottcg.com" not in url:
            continue
        time.sleep(request_delay)
        chunk_resp = client.get(url)
        if chunk_resp.status_code != 200:
            continue
        match = _CARDS_JSON_RE.search(chunk_resp.text)
        if match:
            return match.group(0)

    return FALLBACK_CARDS_JSON_URL


def fetch_cards(
    force: bool = False,
    output_path: Path = DEFAULT_RAW_PATH,
    timeout: float = 30.0,
) -> list[dict[str, Any]]:
    """Return raw card dicts from local cache or fetch politely from bottcg.com."""
    if output_path.exists() and not force:
        return json.loads(output_path.read_text(encoding="utf-8"))

    headers = {"User-Agent": "TalingchanDB-Ingestor/1.0 (polite-cache)"}
    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
        data_url = discover_cards_json_url(client)
        time.sleep(0.2)
        resp = client.get(data_url)
        resp.raise_for_status()
        cards: list[dict[str, Any]] = resp.json()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    return cards


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and cache bottcg.com card data.")
    parser.add_argument("--force", action="store_true", help="Re-fetch even if cache exists.")
    parser.add_argument("--output", type=Path, default=DEFAULT_RAW_PATH, help="Output JSON path.")
    args = parser.parse_args()

    cards = fetch_cards(force=args.force, output_path=args.output)
    print(f"Cached {len(cards)} raw cards at {args.output}")


if __name__ == "__main__":
    main()

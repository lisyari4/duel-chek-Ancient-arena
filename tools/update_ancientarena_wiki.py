#!/usr/bin/env python3
"""Download the current Ancient Arena Wiki item/ability icon catalogs.

The official wiki lists 295 items and 494 abilities. Their page keys map to
stable image paths; WebP ability art is converted to PNG for the local matcher.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from PIL import Image

APP = Path(__file__).resolve().parents[1]
BASE = "https://ancientarena.pro"
OUT = APP / "data" / "icon_library"
CATALOG = APP / "data" / "wiki_catalog"


def fetch_bytes(url: str, timeout: int = 12, retries: int = 2) -> bytes:
    last = None
    for attempt in range(retries):
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; AncientArenaAI/0.9)"})
            with urlopen(request, timeout=timeout) as response:
                data = response.read()
            if len(data) < 100:
                raise ValueError(f"Small response: {len(data)} bytes")
            return data
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            last = exc
            time.sleep(0.35 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last}")


def _key_from_href(href: str, kind: str) -> str | None:
    match = re.search(rf"/wiki/{kind}/([a-z0-9_]+)", href or "", re.I)
    return match.group(1) if match else None


def parse_listing(html: str, kind: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    output: dict[str, dict] = {}
    route = "item" if kind == "item" else "ability"
    for anchor in soup.find_all("a", href=True):
        key = _key_from_href(anchor.get("href", ""), route)
        if not key:
            continue
        label = anchor.get_text(" ", strip=True)
        heading = anchor.find_previous(["h2", "h3"])
        category = heading.get_text(" ", strip=True) if heading else ""
        if kind == "item" and any(x in category.casefold() for x in ("not in the game", "не в игре")):
            continue
        price = None
        name = label
        if kind == "item":
            price_match = re.search(r"\s(\d[\d,]*)\s*$", label)
            if price_match:
                price = int(price_match.group(1).replace(",", ""))
                name = label[:price_match.start()].strip()
        output[key] = {
            "key": key,
            "name": name or key,
            "label": label,
            "category": category,
            "price": price,
            "page_url": urljoin(BASE, anchor.get("href", "")),
        }
    return list(output.values())


def image_candidates(record: dict, kind: str) -> list[str]:
    key = record["key"]
    if kind == "item":
        return [
            f"{BASE}/images/items/{key}.png",
            f"{BASE}/images/items/{key}.webp",
        ]
    return [
        f"{BASE}/images/abilities/webp/{key}.webp",
        f"{BASE}/images/abilities/{key}.png",
        f"{BASE}/images/abilities/{key}.webp",
    ]


def _download_one(record: dict, kind: str) -> tuple[str, bool, str | None]:
    folder = OUT / ("wiki_items" if kind == "item" else "wiki_abilities")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{record['key']}.png"
    if target.exists() and target.stat().st_size > 100:
        return record["key"], True, None
    errors = []
    for url in image_candidates(record, kind):
        try:
            raw = fetch_bytes(url)
            with Image.open(BytesIO(raw)) as image:
                image.convert("RGBA").save(target, format="PNG", optimize=True)
            record["image_url"] = url
            return record["key"], True, None
        except Exception as exc:
            errors.append(str(exc))
    # Fallback: inspect the item/ability page for its actual image link.
    try:
        html = fetch_bytes(record["page_url"]).decode("utf-8", errors="replace")
        soup = BeautifulSoup(html, "html.parser")
        image_url = None
        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "")
            if "/images/items/" in href or "/images/abilities/" in href:
                image_url = urljoin(BASE, href)
                break
        if not image_url:
            for image in soup.find_all("img", src=True):
                src = image.get("src", "")
                if "/images/items/" in src or "/images/abilities/" in src:
                    image_url = urljoin(BASE, src)
                    break
        if image_url:
            raw = fetch_bytes(image_url)
            with Image.open(BytesIO(raw)) as image:
                image.convert("RGBA").save(target, format="PNG", optimize=True)
            record["image_url"] = image_url
            return record["key"], True, None
    except Exception as exc:
        errors.append(str(exc))
    return record["key"], False, "; ".join(errors[-2:])


def parse_detail(html: str, record: dict, kind: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    content = soup.find("main") or soup.find("article") or soup.body or soup
    lines = [line.strip() for line in content.get_text("\n", strip=True).splitlines() if line.strip()]
    text = "\n".join(lines)
    record["page_title"] = soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else record.get("name", record["key"])
    record["details_text"] = text[:10000]
    stats = {}
    patterns = {
        "opponents_beaten_pct": r"Opponents beaten\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "final_build_pct": r"Final build\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "picked_in_game_pct": r"Picked in game\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "when_offered_pct": r"When offered\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "ban_rate_pct": r"Ban rate\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "first_place_pct": r"First place\s+([0-9]+(?:\.[0-9]+)?)\s*%",
        "picks": r"Picks\s+([0-9,]+)",
        "strength_rank": r"Strength\s+#?([0-9]+)\s+of\s+([0-9]+)",
        "picked_on_wave": r"Picked on wave\s+([0-9]+)",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.I)
        if match:
            if key == "strength_rank":
                stats[key] = int(match.group(1))
                stats["strength_total"] = int(match.group(2))
            elif key == "picks":
                stats[key] = int(match.group(1).replace(",", ""))
            elif key == "picked_on_wave":
                stats[key] = int(match.group(1))
            else:
                stats[key] = float(match.group(1))
    if stats:
        record["stats"] = stats
    if kind == "ability":
        related = []
        for anchor in soup.find_all("a", href=True):
            related_key = _key_from_href(anchor.get("href", ""), "ability")
            if related_key and related_key != record["key"] and related_key not in related:
                related.append(related_key)
        if related:
            record["related_abilities"] = related[:30]
    return record


def fetch_details(records: list[dict], kind: str, workers: int) -> tuple[int, list[dict]]:
    completed = 0
    errors = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 16))) as pool:
        futures = {pool.submit(fetch_bytes, record["page_url"]): record for record in records}
        for future in as_completed(futures):
            record = futures[future]
            completed += 1
            try:
                html = future.result().decode("utf-8", errors="replace")
                parse_detail(html, record, kind)
            except Exception as exc:
                record["details_error"] = str(exc)
                errors.append(record["key"])
            if completed % 50 == 0 or completed == len(futures):
                print(f"Wiki {kind} descriptions: {completed}/{len(futures)}", flush=True)
    return len(records) - len(errors), errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--details", action="store_true", help="also fetch item/ability descriptions and ability meta stats")
    args = parser.parse_args()

    CATALOG.mkdir(parents=True, exist_ok=True)
    item_html = fetch_bytes(f"{BASE}/wiki/items").decode("utf-8", errors="replace")
    ability_html = fetch_bytes(f"{BASE}/wiki/abilities").decode("utf-8", errors="replace")
    items = parse_listing(item_html, "item")
    abilities = parse_listing(ability_html, "ability")
    if args.dry_run:
        print(f"Official Wiki catalog: {len(items)} items, {len(abilities)} abilities")
        print("Item example:", items[0] if items else None)
        print("Ability example:", abilities[0] if abilities else None)
        return

    (CATALOG / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    (CATALOG / "abilities.json").write_text(json.dumps(abilities, ensure_ascii=False, indent=2), encoding="utf-8")

    jobs = [(record, kind) for kind, records in (("item", items), ("ability", abilities)) for record in records]
    completed = 0
    available = {"item": 0, "ability": 0}
    missing = []
    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 16))) as pool:
        futures = {pool.submit(_download_one, record, kind): (record, kind) for record, kind in jobs}
        for future in as_completed(futures):
            record, kind = futures[future]
            completed += 1
            try:
                key, ok, error = future.result()
            except Exception as exc:
                key, ok, error = record["key"], False, str(exc)
            if ok:
                available[kind] += 1
            else:
                missing.append({"kind": kind, "key": key, "error": error})
            if completed % 50 == 0 or completed == len(jobs):
                print(f"Wiki icons: {completed}/{len(jobs)}; items={available['item']}; abilities={available['ability']}", flush=True)

    details_counts = {"item": 0, "ability": 0}
    details_errors = {"item": [], "ability": []}
    if args.details:
        details_counts["item"], details_errors["item"] = fetch_details(items, "item", args.workers)
        details_counts["ability"], details_errors["ability"] = fetch_details(abilities, "ability", args.workers)

    # Persist the final image URLs and optional page details.
    (CATALOG / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    (CATALOG / "abilities.json").write_text(json.dumps(abilities, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "source": f"{BASE}/wiki/items and {BASE}/wiki/abilities",
        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "listed": {"items": len(items), "abilities": len(abilities)},
        "downloaded": available,
        "details_fetched": details_counts,
        "details_errors": details_errors,
        "missing_count": len(missing),
        "missing": missing[:300],
    }
    (CATALOG / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Ancient Arena Wiki catalog saved:", manifest["listed"], "downloaded:", available)
    if sum(available.values()) == 0:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

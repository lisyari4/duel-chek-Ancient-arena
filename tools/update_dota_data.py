#!/usr/bin/env python3
"""Refresh Dota 2 base data from the public OpenDota dotaconstants build.

The repository is generated from current Dota 2 game files. Ancient Arena's
custom KV records are merged over this base data by SourceDatabase.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "dota2_base"
BASE = "https://raw.githubusercontent.com/odota/dotaconstants/master/build"
FILES = ("abilities.json", "ability_ids.json", "items.json", "item_ids.json", "heroes.json")


def fetch_json(name: str, retries: int = 3) -> tuple[bytes, dict]:
    url = f"{BASE}/{name}"
    last = None
    for attempt in range(retries):
        try:
            request = Request(url, headers={"User-Agent": "AncientArenaAI/0.8 Dota data refresh"})
            with urlopen(request, timeout=30) as response:
                raw = response.read()
            if len(raw) < 100:
                raise ValueError(f"Unexpectedly small JSON response ({len(raw)} bytes)")
            value = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object")
            return raw, value
        except Exception as exc:
            last = exc
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url}: {last}")


def normalize_ability_ids(raw_ids: dict[str, str]) -> dict[str, str]:
    """Keep raw IDs and the Ancient Arena site's 5000-offset representation."""
    result: dict[str, str] = {}
    for raw_id, name in raw_ids.items():
        try:
            numeric = int(raw_id)
        except (TypeError, ValueError):
            continue
        result[str(numeric)] = str(name)
        if numeric >= 5000:
            result[str(numeric - 5000)] = str(name)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        for name in FILES:
            print(f"{name} <- {BASE}/{name}")
        print("ID mapping: raw IDs + (ID - 5000) aliases for IDs >= 5000")
        return

    manifest = {
        "source": "odota/dotaconstants",
        "source_branch": "master",
        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": {},
        "counts": {},
    }
    parsed: dict[str, dict] = {}
    for name in FILES:
        raw, value = fetch_json(name)
        target = OUT / name
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_bytes(raw)
        temp.replace(target)
        parsed[name] = value
        manifest["files"][name] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "url": f"{BASE}/{name}",
        }
        print(f"Загружен {name}: {len(raw):,} байт")

    normalized = normalize_ability_ids(parsed["ability_ids.json"])
    (OUT / "ability_id_to_name.json").write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "item_id_to_name.json").write_text(json.dumps(parsed["item_ids.json"], ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["counts"] = {
        "abilities": len(parsed["abilities.json"]),
        "ability_ids_raw": len(parsed["ability_ids.json"]),
        "ability_ids_normalized": len(normalized),
        "items": len(parsed["items.json"]),
        "item_ids": len(parsed["item_ids.json"]),
        "heroes": len(parsed["heroes.json"]),
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("База Dota 2 обновлена:", manifest["counts"])


if __name__ == "__main__":
    main()

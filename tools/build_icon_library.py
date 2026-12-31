from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.request import Request, urlopen

APP = Path(__file__).resolve().parents[1]
DB = APP / "data" / "source_db"
OUT = APP / "data" / "icon_library"
BASES = (
    "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react",
    "https://cdn.steamstatic.com/apps/dota2/images/dota_react",
)


def _texture(record, fallback: str) -> str:
    value = record.get("AbilityTextureName") if isinstance(record, dict) else None
    if not value:
        return fallback
    return str(value).replace("\\", "/").strip("/") or fallback


def collect_jobs():
    abilities = json.loads((DB / "abilities.json").read_text(encoding="utf-8"))["records"]
    items = json.loads((DB / "items.json").read_text(encoding="utf-8"))["records"]
    base_items_path = APP / "data" / "dota2_base" / "items.json"
    base_items = json.loads(base_items_path.read_text(encoding="utf-8")) if base_items_path.exists() else {}
    pool_path = DB / "hero_ability_pool.json"
    pickable = json.loads(pool_path.read_text(encoding="utf-8"))["pickable_abilities"] if pool_path.exists() else []

    ability_keys = sorted(set(abilities) | set(pickable))
    ability_jobs = []
    ability_texture_map = {}
    for key in ability_keys:
        if key.startswith("special_bonus_"):
            continue
        texture = _texture(abilities.get(key, {}), key)
        ability_texture_map[key] = texture
        ability_jobs.append(("ability", key, texture))

    item_jobs = []
    item_texture_map = {}
    combined_items = {key: record for key, record in items.items()}
    for key, record in base_items.items():
        full_key = key if key.startswith("item_") else f"item_{key}"
        combined_items.setdefault(full_key, record)
    for key, record in sorted(combined_items.items()):
        if key.startswith("item_recipe_"):
            continue
        texture = _texture(record, key.removeprefix("item_"))
        # The Dota CDN stores item art without the item_ prefix.
        texture = texture.split("/")[-1].removeprefix("item_")
        item_texture_map[key] = texture
        item_jobs.append(("item", key, texture))

    return ability_jobs + item_jobs, ability_texture_map, item_texture_map


def _candidate_paths(kind: str, key: str, texture: str):
    if kind == "ability":
        names = [texture, key]
        return [f"abilities/{name}.png" for name in dict.fromkeys(names)]
    names = [texture, key.removeprefix("item_")]
    return [f"items/{name.split('/')[-1].removeprefix('item_')}.png" for name in dict.fromkeys(names)]


def download(kind: str, key: str, texture: str):
    folder = OUT / ("abilities" if kind == "ability" else "items")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{key}.png"
    if target.exists() and target.stat().st_size > 100:
        return key, True, "cached", texture

    last = "not found"
    for relative in _candidate_paths(kind, key, texture):
        for base in BASES:
            try:
                request = Request(f"{base}/{relative}", headers={"User-Agent": "AncientArenaAI/0.8"})
                with urlopen(request, timeout=8) as response:
                    data = response.read()
                if len(data) < 100:
                    last = "empty response"
                    continue
                target.write_bytes(data)
                return key, True, "downloaded", texture
            except Exception as exc:
                last = str(exc)[:140]
    return key, False, last, texture


def main():
    parser = argparse.ArgumentParser(description="Build full Ancient Arena ability/item icon library")
    parser.add_argument("--dry-run", action="store_true", help="show coverage without downloading")
    args = parser.parse_args()

    jobs, ability_map, item_map = collect_jobs()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ability_texture_map.json").write_text(json.dumps(ability_map, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "item_texture_map.json").write_text(json.dumps(item_map, ensure_ascii=False, indent=2), encoding="utf-8")

    ability_count = sum(1 for x in jobs if x[0] == "ability")
    item_count = len(jobs) - ability_count
    print(f"Запрошено эталонов: {ability_count} способностей и {item_count} предметов.")
    print("Используются AbilityTextureName и полный пул выбираемых способностей, а не только KV-переопределения.")
    if args.dry_run:
        print("Режим проверки: загрузка не запускалась.")
        return

    results = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(download, *job) for job in jobs]
        for index, future in enumerate(as_completed(futures), 1):
            results.append(future.result())
            if index % 25 == 0 or index == len(futures):
                available = sum(1 for _, success, _, _ in results if success)
                print(f"{index}/{len(futures)} обработано; доступно {available}.")

    report = {
        "requested": len(jobs),
        "available": sum(1 for _, success, _, _ in results if success),
        "abilities_requested": ability_count,
        "items_requested": item_count,
        "missing": [
            {"key": key, "texture": texture, "reason": reason}
            for key, success, reason, texture in results if not success
        ],
    }
    (OUT / "download_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Готово: {report['available']} из {report['requested']} эталонов.")
    print(f"Отчёт: {OUT / 'download_report.json'}")


if __name__ == "__main__":
    main()

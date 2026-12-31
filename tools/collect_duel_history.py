#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from ancient_arena.match_history import MatchHistoryCollector, write_jsonl
from ancient_arena.source_data import SourceDatabase


def main():
    parser = argparse.ArgumentParser(description="Collect public Ancient Arena Season 4 duel outcomes")
    parser.add_argument("--pages", type=int, default=100, help="history pages to scan (20 players per page)")
    parser.add_argument("--matches", type=int, default=300, help="maximum match detail pages to collect")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    db = SourceDatabase(APP / "data" / "source_db")
    if not db.ability_ids:
        print("Обновляю справочник Dota 2 и числовые ID способностей...")
        updater = APP / "tools" / "update_dota_data.py"
        result = subprocess.run([sys.executable, str(updater)], cwd=APP)
        if result.returncode == 0:
            db = SourceDatabase(APP / "data" / "source_db")

    print(f"Сканирую историю Season 4: страниц={args.pages}, матчей до {args.matches}...")
    collector = MatchHistoryCollector(APP / "data" / "history_cache", workers=args.workers)
    samples = collector.collect(args.pages, args.matches, db.ability_ids)
    target = APP / "data" / "history_cache" / "player_duels.jsonl"
    candidate = target.with_name("player_duels_candidate.jsonl")
    existing = []
    if target.exists():
        from ancient_arena.duel_model import load_jsonl
        existing = load_jsonl(target)
    if len(samples) < 50:
        write_jsonl(samples, candidate)
        merged = existing
        collection_status = "insufficient_new_samples_previous_dataset_preserved" if existing else "insufficient_new_samples_no_dataset"
    else:
        combined = {(x.match_id, x.player_name.casefold()): x for x in existing}
        combined.update({(x.match_id, x.player_name.casefold()): x for x in samples})
        merged = list(combined.values())
        write_jsonl(merged, target)
        collection_status = "updated"
    total_duels = sum(x.duel_wins + x.duel_losses for x in merged)
    total_wins = sum(x.duel_wins for x in merged)
    report = {
        "collected_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "history_pages_requested": args.pages,
        "match_pages_limit": args.matches,
        "match_count": len(set(x.match_id for x in merged)),
        "new_player_samples": len(samples),
        "player_samples": len(merged),
        "duel_outcomes": total_duels,
        "duel_wins": total_wins,
        "collection_status": collection_status,
        "duel_losses": total_duels - total_wins,
        "parser_diagnostics": collector.stats,
    }
    (target.parent / "collector_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Новых игроков с дуэлями: {len(samples)}; в локальной базе: {len(merged)}")
    print(f"Матчей в локальной базе: {len(set(x.match_id for x in merged))}")
    print(f"Отдельных результатов дуэлей в агрегате: {total_duels}; побед: {total_wins}")
    print(f"Статус сбора: {collection_status}")
    print(f"Данные: {target if collection_status == 'updated' else candidate}")


if __name__ == "__main__":
    main()

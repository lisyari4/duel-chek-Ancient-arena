#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from ancient_arena.duel_model import train_file


def main():
    parser = argparse.ArgumentParser(description="Train historical Ancient Arena duel model")
    parser.add_argument("--input", default="data/history_cache/player_duels.jsonl")
    parser.add_argument("--output", default="data/duel_model.json")
    args = parser.parse_args()
    model = train_file(APP / args.input, APP / args.output)
    print(json.dumps({"ready": model.get("ready"), "reason": model.get("reason"), "metrics": model.get("metrics")}, ensure_ascii=False, indent=2))
    if not model.get("ready"):
        print("Недостаточно данных или качество проверки ниже порога. Прогнозы не включены.")
        if model.get("previous_valid_model_preserved"):
            print("Предыдущая проверенная модель сохранена без изменений.")
        print(f"Кандидат отчёта: {model.get('saved_path')}")
        raise SystemExit(2)
    print(f"Проверенная модель сохранена: {model.get('saved_path')}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Import verified game data from the Ancient Arena source archive.

This is a best-effort parser for the Valve KeyValues subset used by this project
and the simple constant tables in rounds_list.lua. It does not execute Lua.
"""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any

BUILD_RE = re.compile(r"build\s+([0-9a-fA-F]+)")


def tokenize_kv(text: str) -> list[str]:
    tokens: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        if text.startswith("--[[", i):
            end = text.find("]]", i + 4)
            i = n if end < 0 else end + 2
            continue
        if text.startswith("//", i) or text.startswith("--", i):
            end = text.find("\n", i + 2)
            i = n if end < 0 else end + 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        ch = text[i]
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    translations = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
                    buf.append(translations.get(nxt, nxt))
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                buf.append(text[i])
                i += 1
            tokens.append("".join(buf))
            continue
        start = i
        while i < n and not text[i].isspace() and text[i] not in "{}":
            if text.startswith("//", i) or text.startswith("/*", i) or text.startswith("--[[", i):
                break
            i += 1
        if i == start:
            i += 1
        else:
            tokens.append(text[start:i])
    return tokens


def parse_kv(text: str) -> dict[str, Any]:
    tokens = tokenize_kv(text)
    pos = 0

    def parse_object(expect_close: bool = False) -> dict[str, Any]:
        nonlocal pos
        result: dict[str, Any] = {}
        while pos < len(tokens):
            if tokens[pos] == "}":
                if not expect_close:
                    raise ValueError("Unexpected closing brace in KeyValues")
                pos += 1
                return result
            key = tokens[pos]
            pos += 1
            if pos >= len(tokens):
                break
            if tokens[pos] == "{":
                pos += 1
                value: Any = parse_object(True)
            else:
                value = tokens[pos]
                pos += 1
            if key in result:
                old = result[key]
                if isinstance(old, list):
                    old.append(value)
                else:
                    result[key] = [old, value]
            else:
                result[key] = value
        if expect_close:
            raise ValueError("Unclosed KeyValues block")
        return result

    return parse_object(False)


def merge_dicts(base: Any, override: Any) -> Any:
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    out = dict(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = merge_dicts(out[key], value)
        else:
            out[key] = value
    return out


def get_root(text: str, root_name: str) -> dict[str, Any]:
    parsed = parse_kv(text)
    root = parsed.get(root_name, {})
    return root if isinstance(root, dict) else {}


def read_zip_text(zf: zipfile.ZipFile, path_suffix: str) -> str | None:
    matches = [n for n in zf.namelist() if n.endswith(path_suffix)]
    if not matches:
        return None
    with zf.open(matches[0]) as stream:
        return stream.read().decode("utf-8-sig", errors="replace")


def lua_table_block(text: str, start: int) -> str:
    opening = text.find("{", start)
    if opening < 0:
        return ""
    depth = 0
    in_string = False
    escaped = False
    i = opening
    while i < len(text):
        c = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
        else:
            if c == '"':
                in_string = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return text[opening : i + 1]
        i += 1
    return ""


def extract_lua_rounds(text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    max_rounds_match = re.search(r"GAME_MAX_ROUNDS\s*=\s*(\d+)", text)
    max_rounds = int(max_rounds_match.group(1)) if max_rounds_match else None
    group_match = re.search(r"GAME_ROUND_GROUPS\s*=\s*\{", text)
    groups: list[dict[str, Any]] = []
    if group_match:
        block = lua_table_block(text, group_match.start())
        for m in re.finditer(
            r"\[(\d+)\]\s*=\s*\{\s*min_round\s*=\s*(\d+)\s*,\s*max_round\s*=\s*(\d+)\s*,\s*randomize\s*=\s*(true|false)",
            block,
        ):
            groups.append(
                {
                    "group": int(m.group(1)),
                    "min_round": int(m.group(2)),
                    "max_round": int(m.group(3)),
                    "randomize": m.group(4) == "true",
                }
            )

    list_match = re.search(r"GAME_ROUNDS_LIST\s*=\s*\{", text)
    rounds: list[dict[str, Any]] = []
    if list_match:
        block = lua_table_block(text, list_match.start())
        for m in re.finditer(r"\[(\d+)\]\s*=\s*\{", block):
            round_no = int(m.group(1))
            wave_text = lua_table_block(block, m.start())
            if not wave_text:
                continue
            name = re.search(r'name\s*=\s*"([^"]+)"', wave_text)
            kind = re.search(r"type\s*=\s*ROUND_TYPES\.([A-Z_]+)", wave_text)
            creeps: dict[str, int] = {}
            c_match = re.search(r"creeps\s*=\s*\{", wave_text)
            if c_match:
                c_block = lua_table_block(wave_text, c_match.start())
                for cm in re.finditer(
                    r"([A-Za-z0-9_]+)\s*=\s*\{\s*count\s*=\s*(\d+)", c_block
                ):
                    creeps[cm.group(1)] = int(cm.group(2))
            rounds.append(
                {
                    "round": round_no,
                    "name_token": name.group(1) if name else None,
                    "type": kind.group(1) if kind else None,
                    "creeps": creeps,
                    "creep_count_total": sum(creeps.values()),
                }
            )
    rounds.sort(key=lambda x: x["round"])
    return rounds, {"max_rounds": max_rounds, "round_groups": groups}


def to_num(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    v = value.split("--", 1)[0].strip()
    if re.fullmatch(r"[-+]?\d+", v):
        try:
            return int(v)
        except ValueError:
            return value
    if re.fullmatch(r"[-+]?(?:\d+\.\d*|\d*\.\d+)(?:[eE][-+]?\d+)?", v):
        try:
            return float(v)
        except ValueError:
            return value
    if v.lower() == "true":
        return True
    if v.lower() == "false":
        return False
    return value


def extract_mechanics(main_lua: str, round_controller: str, rounds_lua: str, hero_builder: str, modifier: str) -> dict[str, Any]:
    def number(pattern: str, default: Any = None) -> Any:
        m = re.search(pattern, main_lua)
        if not m:
            return default
        return to_num(m.group(1))

    def table_value(section: str, key: str, default: Any = None) -> Any:
        # Read simple `KEY = value` assignments from the requested source section.
        pat = rf"\b{re.escape(key)}\s*=\s*([^,\n]+)"
        m = re.search(pat, section)
        return to_num(m.group(1).strip()) if m else default

    settings_section = main_lua[main_lua.find("GAME_SETTINGS = {") : main_lua.find("--Настройки голосований", main_lua.find("GAME_SETTINGS = {"))]
    default_block_match = re.search(r"DEFAULT\s*=\s*\{([\s\S]*?)\n\s*\},", settings_section)
    easy_block_match = re.search(r"EASY\s*=\s*\{([\s\S]*?)\n\s*\},", settings_section)
    medium_block_match = re.search(r"MEDIUM\s*=\s*\{([\s\S]*?)\n\s*\},", settings_section)
    hard_block_match = re.search(r"HARD\s*=\s*\{([\s\S]*?)\n\s*\},", settings_section)

    def parse_difficulty(m: re.Match | None) -> dict[str, Any]:
        if not m:
            return {}
        result = {}
        for key, val in re.findall(r"([A-Z0-9_]+)\s*=\s*([^,\n]+)", m.group(1)):
            result[key] = to_num(val.strip())
        return result

    constants = {}
    for key in [
        "MAX_CREEP_HEALTH", "CREEP_HP_GROWTH_PER_ROUND", "CREEP_DAMAGE_GROWTH_PER_ROUND",
        "CREEP_DAMAGE_REDUCTION_PER_LATE_ROUND", "CREEP_BONUS_ATTACK_SPEED_PER_LATE_ROUND",
        "CREEP_BONUS_MOVE_SPEED_PER_LATE_ROUND", "MAX_CREEP_DAMAGE", "GAME_DAMAGE_REDUCTION_ENABLED",
        "PLAYER_INIT_SELECTION_ABILITIES_COUNT", "SSS_RELEARN_BOOK_COUNT", "LAST_DUEL_PREPARE_DURATION",
        "LAST_DUEL_GOLD", "GAME_MAX_ROUNDS", "PLAYERS_PER_TEAM", "GAME_BETS_HISTORY_ENABLED",
    ]:
        m = re.search(rf"\b{re.escape(key)}\s*=\s*([^,\n]+)", main_lua)
        if m:
            constants[key] = to_num(m.group(1).strip())

    def table_map(pattern: str) -> dict[str, Any]:
        m = re.search(pattern, main_lua)
        if not m:
            return {}
        return {k: to_num(v.strip()) for k, v in re.findall(r"\[ROUND_TYPES\.([A-Z_]+)\]\s*=\s*(\d+)", m.group(1))}

    duration_tables = {}
    for table_name in ["GAME_ROUNDS_DURATION", "GAME_ROUNDS_PRE_ROUND_PREPARE_DURATION"]:
        m = re.search(rf"{table_name}\s*=\s*\{{([\s\S]*?)\n\}}", main_lua)
        duration_tables[table_name] = table_map(rf"{table_name}\s*=\s*\{{([\s\S]*?)\n\}}") if m else {}

    # Book/selection milestones are simple Lua arrays in main.lua.
    selection_rounds = {}
    for key in ["GIVE_ABILITY_SELECTION_ROUNDS", "GIVE_SSS_RELEARN_BOOK_ROUNDS", "GIVE_PARAGON_BOOK_ROUNDS"]:
        m = re.search(rf"{key}\s*=\s*\{{([^}}]+)\}}", main_lua)
        selection_rounds[key] = [int(x) for x in re.findall(r"\d+", m.group(1))] if m else []

    # Bet logic is encoded in rounds.lua. Keep the formula components explicit.
    pool_match = re.search(r"bet_bonus\s*=\s*\(\s*(\d+)\s*\+\s*(\d+)\s*\*\s*#AllActiveTeams\s*\)\s*\*\s*math\.pow\(\s*(\d+(?:\.\d+)?)\s*,\s*\(RoundNum\s*-\s*1\)\s*\)", rounds_lua)
    bet_pool = None
    if pool_match:
        bet_pool = {
            "base_constant": int(pool_match.group(1)),
            "per_active_team": int(pool_match.group(2)),
            "round_growth_factor": float(pool_match.group(3)),
            "formula": "(base_constant + per_active_team * active_team_count) * round_growth_factor ** (round_number - 1)",
        }
    max_bet_match = re.search(r"local MaxGold\s*=\s*math\.floor\(PlayerResource:GetGold\(PlayerID\)\s*/\s*(\d+)\)", rounds_lua)
    free_bet_match = re.search(r"local Gold\s*=\s*math\.floor\(self\.CurrentRoundInfo\.bet_bonus\s*\*\s*(0?\.\d+)\)", rounds_lua)
    free_bonus_match = re.search(r"Gold\s*=\s*Gold\s*\+\s*math\.floor\(self\.CurrentRoundInfo\.bet_bonus\s*\*\s*(0?\.\d+)\)", rounds_lua)

    # Berserk values come from modifier_creep_controll.lua.
    berserk = {
        "stack_interval_seconds": 1,
        "trigger": "round timer ends; modifier starts interval stacking",
        "outgoing_damage_bonus_percent_per_stack": 15,
        "attack_speed_bonus_per_stack": 5,
        "minimum_move_speed_bonus_percent_of_base_per_stack": 5,
        "cannot_miss_while_berserked": True,
        "post_stack_damage_starts_after_stack_count": 60,
        "post_stack_pure_damage_percent_max_hp_per_second_per_excess_stack": 0.5,
        "post_stack_damage_bypasses_invulnerability": True,
        "status_resistance_bonus": 25,
        "status_resistance_bonus_from_round_70_for_special_bosses": True,
        "attack_hit_debuff_duration_seconds": 12,
        "attack_hit_debuff_armor_reduction_per_stack": 1,
    }

    return {
        "source_build": (BUILD_RE.search(main_lua) or [None, None])[1],
        "constants": constants,
        "difficulty_settings": {
            "DEFAULT": parse_difficulty(default_block_match),
            "EASY": parse_difficulty(easy_block_match),
            "MEDIUM": parse_difficulty(medium_block_match),
            "HARD": parse_difficulty(hard_block_match),
        },
        "round_timing_seconds": {
            "round_duration_by_type": duration_tables.get("GAME_ROUNDS_DURATION", {}),
            "prepare_duration_by_type": duration_tables.get("GAME_ROUNDS_PRE_ROUND_PREPARE_DURATION", {}),
        },
        "selection_milestones": selection_rounds,
        "ability_selection": {
            "initial_selection_count_per_player": constants.get("PLAYER_INIT_SELECTION_ABILITIES_COUNT"),
            "default_sss_first_ability_count": parse_difficulty(default_block_match).get("SSS_FIRST_ABILITY_COUNT"),
            "normal_selection_candidate_count": 8,
            "notes": [
                "The Lua selection generator builds an eight-choice list for each random ability selection.",
                "Actual options are filtered by bans, the player's current abilities, hero exceptions, and ability compatibility rules.",
            ],
        },
        "creep_scaling": {
            "hp_formula": "floor(base_health * hp_growth_factor ** round_number), capped at max_creep_health",
            "hp_growth_factor": constants.get("CREEP_HP_GROWTH_PER_ROUND"),
            "max_creep_health": constants.get("MAX_CREEP_HEALTH"),
            "damage_formula": "floor(base_damage * damage_growth_factor ** effective_damage_round), capped at max_creep_damage",
            "damage_growth_factor": constants.get("CREEP_DAMAGE_GROWTH_PER_ROUND"),
            "effective_damage_round": "the first round where the creep's uncapped HP reaches max_creep_health; damage growth freezes there",
            "max_creep_damage": constants.get("MAX_CREEP_DAMAGE"),
            "base_attack_time_multiplier_per_round": 1.062,
            "late_round_attack_speed_bonus_per_round_after_50": constants.get("CREEP_BONUS_ATTACK_SPEED_PER_LATE_ROUND"),
            "late_round_move_speed_bonus_per_round_after_50": constants.get("CREEP_BONUS_MOVE_SPEED_PER_LATE_ROUND"),
            "late_round_armor_bonus_per_round_after_50_by_difficulty": {
                k: v.get("CREEP_BONUS_ARMOR_PER_LATE_ROUND") for k, v in {
                    "DEFAULT": parse_difficulty(default_block_match),
                    "EASY": parse_difficulty(easy_block_match),
                    "MEDIUM": parse_difficulty(medium_block_match),
                    "HARD": parse_difficulty(hard_block_match),
                }.items()
            },
            "late_round_magic_resistance_bonus_per_round_after_50_by_difficulty": {
                k: v.get("CREEP_BONUS_MAGIC_RESISTANCE_PER_LATE_ROUND") for k, v in {
                    "DEFAULT": parse_difficulty(default_block_match),
                    "EASY": parse_difficulty(easy_block_match),
                    "MEDIUM": parse_difficulty(medium_block_match),
                    "HARD": parse_difficulty(hard_block_match),
                }.items()
            },
            "damage_reduction_enabled": constants.get("GAME_DAMAGE_REDUCTION_ENABLED"),
            "damage_reduction_per_late_round": constants.get("CREEP_DAMAGE_REDUCTION_PER_LATE_ROUND"),
            "spell_amplification_percent_per_round_after_round_1": 9,
            "berserk": berserk,
        },
        "betting": {
            "initial_pool_formula": bet_pool,
            "max_manual_bet_fraction_of_current_gold": (1 / int(max_bet_match.group(1))) if max_bet_match else None,
            "one_bet_per_player_per_round": True,
            "betting_phase": "PREPARING",
            "duelists_can_bet": False,
            "free_bet_fraction_of_pool_per_active_duelist": float(free_bet_match.group(1)) if free_bet_match else None,
            "free_bet_adds_to_pool": True,
            "winner_side_payout_share": "Each winning-side bet receives floor(final_pool * (its_stake / total_stake_on_winning_side)).",
            "free_bet_extra_bonus_fraction_when_ratio_below_0_99": float(free_bonus_match.group(1)) if free_bonus_match else None,
            "last_duel_uses_normal_bet_payout": False,
            "important": "This is not a simple fixed-odds sportsbook. Exact expected value depends on the evolving pool and the total winning-side stakes.",
        },
        "limitations": [
            "Values are extracted from the supplied source archive; they may differ from a newer live map build.",
            "Some runtime values are produced by Dota engine APIs or external base-game KV files not included in this archive.",
            "The archive contains game logic, not historical match outcomes or an already-trained PvP predictor.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a structured data index from Ancient Arena source zip")
    parser.add_argument("archive", type=Path, help="Path to dota2-customs-ancient-arena.zip")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "source_db")
    args = parser.parse_args()
    if not args.archive.is_file():
        raise SystemExit(f"Archive not found: {args.archive}")
    args.output.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(args.archive) as zf:
        required = {
            "abilities_custom": "scripts/npc/npc_abilities_custom.txt",
            "abilities_base": "scripts/npc/kv/dota_abilities.txt",
            "abilities_override": "scripts/npc/npc_abilities_override.txt",
            "items_custom": "scripts/npc/npc_items_custom.txt",
            "items_neutral": "scripts/npc/npc_neutral_items_custom.txt",
            "units_custom": "scripts/npc/npc_units_custom.txt",
            "units_precache": "scripts/npc/kv/precache_units.txt",
            "heroes_custom": "scripts/npc/npc_heroes_custom.txt",
            "hero_ability_list": "scripts/npc/npc_abilities_list.txt",
            "rounds": "scripts/vscripts/constants/rounds_list.lua",
            "main": "scripts/vscripts/constants/main.lua",
            "round_controller": "scripts/vscripts/modules/round_controller.lua",
            "rounds_lua": "scripts/vscripts/modules/rounds.lua",
            "hero_builder": "scripts/vscripts/modules/hero_builder.lua",
            "creep_modifier": "scripts/vscripts/modifiers/modifier_creep_controll.lua",
        }
        texts = {k: read_zip_text(zf, v) for k, v in required.items()}
        missing_files = [k for k, v in texts.items() if v is None]
        if missing_files:
            raise SystemExit("Archive missing required files: " + ", ".join(missing_files))

    def parse_file(key: str, root: str) -> dict[str, Any]:
        return get_root(texts[key] or "", root)

    ability_layers = {
        "custom": parse_file("abilities_custom", "DOTAAbilities"),
        "base_kv_included_by_override": parse_file("abilities_base", "DOTAAbilities"),
        "override": parse_file("abilities_override", "DOTAAbilities"),
    }
    merged_abilities: dict[str, Any] = {}
    # The override file declares the base files it layers on top of; merge those first,
    # then explicit overrides, then the separate custom-ability file.
    merged_abilities = merge_dicts(merged_abilities, ability_layers["base_kv_included_by_override"])
    merged_abilities = merge_dicts(merged_abilities, ability_layers["override"])
    merged_abilities = merge_dicts(merged_abilities, ability_layers["custom"])

    custom_items = parse_file("items_custom", "DOTAAbilities")
    neutral_items = parse_file("items_neutral", "DOTAAbilities")
    items_from_override = {k: v for k, v in ability_layers["override"].items() if k.startswith("item_")}
    merged_items = merge_dicts(merge_dicts(items_from_override, custom_items), neutral_items)

    units_custom = parse_file("units_custom", "DOTAUnits")
    units_precache = parse_file("units_precache", "DOTAUnits")
    heroes_custom = parse_file("heroes_custom", "DOTAHeroes")
    units = merge_dicts(units_precache, units_custom)

    hero_pool_root = parse_file("hero_ability_list", "CustomAbilities")
    hero_pool: dict[str, Any] = {}
    pickable: set[str] = set()
    linked: set[str] = set()
    for hero_key, info in hero_pool_root.items():
        if not isinstance(info, dict):
            continue
        hero_name = f"npc_dota_hero_{hero_key}"
        main_abilities = []
        linked_abilities = {}
        for key, value in info.items():
            if isinstance(value, str):
                main_abilities.append({"slot_or_key": key, "ability": value})
                pickable.add(value)
            elif isinstance(value, dict):
                linked_abilities[key] = value
                for linked_name in value.keys():
                    linked.add(linked_name)
        hero_pool[hero_name] = {"main_abilities": main_abilities, "linked_abilities": linked_abilities}

    rounds, round_meta = extract_lua_rounds(texts["rounds"] or "")
    mechanics = extract_mechanics(
        texts["main"] or "", texts["round_controller"] or "", texts["rounds_lua"] or "",
        texts["hero_builder"] or "", texts["creep_modifier"] or ""
    )

    # Unit definitions may not include vanilla Dota units, so list unresolved names explicitly.
    wave_unit_names = sorted({name for wave in rounds for name in wave["creeps"]})
    missing_wave_units = [name for name in wave_unit_names if name not in units]
    for filename, payload in [
        ("abilities.json", {"source": "npc_abilities_custom.txt + kv/dota_abilities.txt + npc_abilities_override.txt", "records": merged_abilities}),
        ("items.json", {"source": "npc_items_custom.txt + npc_neutral_items_custom.txt + item overrides", "records": merged_items}),
        ("units.json", {"source": "kv/precache_units.txt + npc_units_custom.txt", "records": units}),
        ("heroes_custom.json", {"source": "npc_heroes_custom.txt", "records": heroes_custom}),
        ("hero_ability_pool.json", {
            "source": "npc_abilities_list.txt interpreted according to KeyValues:LoadAbilities",
            "heroes": hero_pool,
            "pickable_ability_count": len(pickable),
            "linked_ability_count": len(linked),
            "pickable_abilities": sorted(pickable),
        }),
        ("waves.json", {**round_meta, "rounds": rounds, "unresolved_wave_units": missing_wave_units}),
        ("mechanics.json", mechanics),
    ]:
        (args.output / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    report = {
        "archive": args.archive.name,
        "source_build": mechanics.get("source_build"),
        "counts": {
            "ability_records": len(merged_abilities),
            "item_records": len(merged_items),
            "unit_records": len(units),
            "custom_hero_records": len(heroes_custom),
            "hero_entries_in_pick_list": len(hero_pool),
            "pickable_ability_names": len(pickable),
            "linked_ability_names": len(linked),
            "waves_extracted": len(rounds),
            "unique_wave_creep_types": len(wave_unit_names),
            "unresolved_wave_creep_types": len(missing_wave_units),
        },
        "unresolved_wave_creep_types": missing_wave_units,
        "source_files": required,
        "notes": [
            "KeyValues files are parsed without executing game scripts.",
            "Lua wave definitions are structurally extracted; dynamic runtime substitutions are not evaluated.",
            "A unit absent from these local KV files may still be defined by the base Dota 2 game and resolved by the engine.",
        ],
    }
    (args.output / "import_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

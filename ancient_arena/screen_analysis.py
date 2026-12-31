"""Ancient Arena duel HUD reader calibrated from the supplied 1920x1080 capture.

Reads only a few fixed text strips, extracts ability/item icon crops using the
HUD slot geometry declared in duel_info.xml/duel_info.css, and never injects
input into Dota 2. Icon crops are not automatically assigned names unless an
exact reference library is available; no winner probability is fabricated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
import re
import shutil
import unicodedata
from typing import Any
from functools import lru_cache
import numpy as np


@dataclass
class IconSlotObservation:
    kind: str
    slot_id: str
    occupied: bool
    path: str | None = None
    variance: float = 0.0
    saturation_ratio: float = 0.0
    matched_name: str | None = None
    match_confidence: float | None = None


@dataclass
class PlayerObservation:
    side: str
    hero_id: str | None = None
    hero_name: str | None = None
    hero_confidence: float = 0.0
    rating: int | None = None
    total_games: int | None = None
    season_games: int | None = None
    hero_level: int | None = None
    gold: int | None = None
    y_center: int = 0
    raw_lines: list[str] = field(default_factory=list)
    abilities: list[IconSlotObservation] = field(default_factory=list)
    items: list[IconSlotObservation] = field(default_factory=list)
    innate: IconSlotObservation | None = None
    neutral_item: IconSlotObservation | None = None
    smoke_item: IconSlotObservation | None = None
    card_crop_path: str | None = None
    contact_sheet_path: str | None = None

    @property
    def ability_count(self) -> int:
        return sum(1 for x in self.abilities if x.occupied)

    @property
    def item_count(self) -> int:
        return sum(1 for x in self.items if x.occupied) + int(bool(self.neutral_item and self.neutral_item.occupied)) + int(bool(self.smoke_item and self.smoke_item.occupied))


@dataclass
class ScreenAnalysis:
    players: list[PlayerObservation]
    betting_ui_detected: bool
    ocr_text: str
    rating_favorite_side: str | None
    probability_a: float | None
    confidence: str
    summary: str
    factors: list[str] = field(default_factory=list)
    capture_dir: str | None = None
    layout_name: str = "duel_info_build_1a5b3bb_1920x1080"


HERO_DISPLAY_OVERRIDES = {
    "npc_dota_hero_nevermore": "Shadow Fiend",
    "npc_dota_hero_skeleton_king": "Wraith King",
    "npc_dota_hero_obsidian_destroyer": "Outworld Destroyer",
    "npc_dota_hero_antimage": "Anti-Mage",
    "npc_dota_hero_zuus": "Zeus",
    "npc_dota_hero_rattletrap": "Clockwerk",
    "npc_dota_hero_magnataur": "Magnus",
    "npc_dota_hero_windrunner": "Windranger",
    "npc_dota_hero_shredder": "Timbersaw",
    "npc_dota_hero_abyssal_underlord": "Underlord",
    "npc_dota_hero_queenofpain": "Queen of Pain",
    "npc_dota_hero_doom_bringer": "Doom",
    "npc_dota_hero_vengefulspirit": "Vengeful Spirit",
    "npc_dota_hero_life_stealer": "Lifestealer",
    "npc_dota_hero_treant": "Treant Protector",
    "npc_dota_hero_wisp": "Io",
    "npc_dota_hero_ember_spirit": "Ember Spirit",
    "npc_dota_hero_void_spirit": "Void Spirit",
    "npc_dota_hero_primal_beast": "Primal Beast",
    "npc_dota_hero_ringmaster": "Ringmaster",
    "npc_dota_hero_centaur": "Centaur Warrunner",
}

# Geometry calibrated against the user's full-resolution screenshot and cross-
# checked against duel_info.xml / duel_info.css from source build 1a5b3bb.
# Coordinates are Dota HUD pixels at 1920x1080; scaled to the captured display.
BASE_LAYOUT = {
    "player_a": {
        "header": (0, 215, 340, 265),
        "hero_title": (0, 264, 340, 302),
        "gold_title": (165, 264, 340, 303),
        "card": (0, 205, 370, 490),
        "item_grid_y": 347,
        "ability_y": 415,
    },
    "player_b": {
        "header": (0, 531, 340, 581),
        "hero_title": (0, 580, 340, 615),
        "gold_title": (165, 580, 340, 620),
        "card": (0, 521, 370, 807),
        "item_grid_y": 663,
        "ability_y": 731,
    },
    "innate_x": 97,
    "items_x": 134,
    "item_col_step": 33,
    "item_row_step": 24,
    "item_w": 32,
    "item_h": 23,
    "backpack_y_offset": 48,
    "backpack_h": 18,
    "special_x": 236,
    "special_size": 32,
    "smoke_y_offset": 35,
    "ability_x": 5,
    "ability_step_x": 30,
    "ability_step_y": 34,
    "ability_w": 28,
    "ability_h": 28,
    "ability_columns": 8,
    "ability_rows": 2,
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).casefold()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("-", " ").replace("'", "")
    text = re.sub(r"[^a-z0-9а-яё ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _display_name(hero_id: str) -> str:
    if hero_id in HERO_DISPLAY_OVERRIDES:
        return HERO_DISPLAY_OVERRIDES[hero_id]
    base = hero_id.removeprefix("npc_dota_hero_")
    return base.replace("_", " ").title()


def _hero_aliases(hero_id: str) -> list[str]:
    labels = [_display_name(hero_id), hero_id.removeprefix("npc_dota_hero_").replace("_", " ")]
    extra = {
        "npc_dota_hero_faceless_void": ["faceless void"],
        "npc_dota_hero_alchemist": ["alchemist"],
        "npc_dota_hero_centaur": ["centaur warrunner", "centaur"],
        "npc_dota_hero_outworld_destroyer": ["outworld destroyer", "obsidian destroyer"],
        "npc_dota_hero_nevermore": ["shadow fiend", "nevermore"],
        "npc_dota_hero_skeleton_king": ["wraith king", "skeleton king"],
        "npc_dota_hero_windrunner": ["windranger", "wind runner"],
    }
    labels.extend(extra.get(hero_id, []))
    return list(dict.fromkeys(_normalize(x) for x in labels if x))


def _line_match(alias: str, line: str) -> float:
    nline = _normalize(line)
    if not alias or not nline:
        return 0.0
    if alias in nline:
        return 1.0
    words = nline.split()
    aw = alias.split()
    best = 0.0
    for n in {max(1, len(aw) - 1), len(aw), len(aw) + 1}:
        for start in range(max(1, len(words) - n + 1)):
            part = " ".join(words[start:start+n])
            best = max(best, SequenceMatcher(None, alias, part).ratio())
    return best


def _setup_tesseract():
    try:
        import pytesseract
    except Exception as exc:
        raise RuntimeError("Не установлен pytesseract. Запусти run_windows.bat и проверь requirements.txt.") from exc
    if not shutil.which("tesseract"):
        for candidate in (
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        ):
            if candidate.exists():
                pytesseract.pytesseract.tesseract_cmd = str(candidate)
                break
    return pytesseract


def _scaled_box(image, box: tuple[int, int, int, int]):
    sx = image.width / 1920.0
    sy = image.height / 1080.0
    x0, y0, x1, y1 = box
    return (
        max(0, int(x0 * sx)), max(0, int(y0 * sy)),
        min(image.width, int(x1 * sx)), min(image.height, int(y1 * sy)),
    )


def _ocr_crop(image, box, psm: int, scale: float = 2.0) -> str:
    from PIL import ImageEnhance, ImageFilter
    pytesseract = _setup_tesseract()
    crop = image.crop(_scaled_box(image, box)).convert("RGB")
    if scale != 1.0:
        crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))))
    crop = ImageEnhance.Contrast(crop).enhance(1.55)
    crop = ImageEnhance.Sharpness(crop).enhance(1.25)
    try:
        return pytesseract.image_to_string(
            crop, lang="eng", config=f"--oem 1 --psm {psm}", timeout=5
        ).strip()
    except Exception as exc:
        if "timeout" in str(exc).lower():
            raise RuntimeError("Распознавание текста превысило 5 секунд на одном фрагменте. Проверь нагрузку ПК и режим окна без рамки.") from exc
        if "not found" in str(exc).lower() or "not installed" in str(exc).lower():
            raise RuntimeError("Не найден Tesseract OCR. Установи Tesseract для Windows с английским языком (eng): https://github.com/UB-Mannheim/tesseract/wiki") from exc
        raise RuntimeError(f"Ошибка Tesseract OCR: {exc}") from exc


def _match_hero(text: str, hero_ids: list[str]) -> tuple[str | None, float]:
    best_id = None
    best_score = 0.0
    for hero_id in hero_ids:
        aliases = _hero_aliases(hero_id)
        score = max((_line_match(alias, text) for alias in aliases), default=0.0)
        if score > best_score:
            best_id, best_score = hero_id, score
    if best_score < 0.78:
        return None, best_score
    return best_id, best_score


def _parse_rating(text: str) -> int | None:
    normalized = _normalize(text)
    # Prefer the number directly following an OCR rendering of "rating".
    patterns = [r"(?:rating|reiting|pewuur|рейтинг|peи?тинг)\D{0,14}(\d{3,5})"]
    for pat in patterns:
        m = re.search(pat, normalized, re.I)
        if m:
            value = int(m.group(1))
            if 100 <= value <= 6500:
                return value
    # The profile strip also contains rank and games played. The rank icon's
    # displayed place is >6,500 in the supplied capture, so exclude it.
    candidates = [int(x) for x in re.findall(r"(?<!\d)\d{3,4}(?!\d)", text)]
    # The profile strip also contains total/season games (often 2–3 digits).
    # In the tested UI ratings are 4 digits; prefer those over game counters.
    four_digit = [x for x in candidates if 1000 <= x <= 6500]
    if four_digit:
        return four_digit[0]
    candidates = [x for x in candidates if 500 <= x <= 6500]
    return candidates[0] if candidates else None


def _parse_level_gold(text: str) -> tuple[int | None, int | None]:
    nums = [int(x) for x in re.findall(r"(?<!\d)\d{1,5}(?!\d)", text)]
    levels = [x for x in nums if 1 <= x <= 30]
    gold = [x for x in nums if 100 <= x <= 6500]
    return (levels[0] if levels else None, gold[-1] if gold else None)


def _slot_stats(crop) -> tuple[float, float]:
    pixels = np.asarray(crop.convert("RGB"), dtype=np.uint8)
    variance = float(pixels.var(axis=(0, 1)).mean())
    saturation_ratio = float(np.mean((pixels.max(axis=2) - pixels.min(axis=2)) > 40))
    return variance, saturation_ratio


def _occupied(variance: float, saturation_ratio: float) -> bool:
    # Empty Panorama slot backgrounds have low variance and almost no colour.
    # This high threshold avoids calling empty/dark backpack cells "items".
    return variance > 650 and (saturation_ratio > 0.08 or variance > 1400)


def _crop_scaled(image, x: int, y: int, w: int, h: int, offset: int):
    sx = image.width / 1920.0
    sy = image.height / 1080.0
    box = (
        int(x * sx), int((y + offset) * sy),
        int((x + w) * sx), int((y + offset + h) * sy),
    )
    box = (max(0, box[0]), max(0, box[1]), min(image.width, box[2]), min(image.height, box[3]))
    return image.crop(box).convert("RGB")


def _save_icon_slot(image, player_dir: Path, side: str, kind: str, slot_id: str,
                    x: int, y: int, w: int, h: int, offset: int) -> IconSlotObservation:
    crop = _crop_scaled(image, x, y, w, h, offset)
    variance, saturation = _slot_stats(crop)
    occupied = _occupied(variance, saturation)
    path = player_dir / f"{kind}_{slot_id}.png" if occupied else None
    if path is not None:
        crop.save(path)
    return IconSlotObservation(
        kind=kind, slot_id=slot_id, occupied=occupied, path=str(path) if path else None,
        variance=variance, saturation_ratio=saturation,
    )


def _make_contact_sheet(player_dir: Path, slots: list[IconSlotObservation], side: str) -> str | None:
    from PIL import Image, ImageDraw
    active = [s for s in slots if s.occupied and s.path]
    if not active:
        return None
    cell_w, cell_h, label_h, cols = 100, 92, 20, 4
    rows = (len(active) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + label_h)), (27, 27, 32))
    draw = ImageDraw.Draw(sheet)
    for idx, slot in enumerate(active):
        crop = Image.open(slot.path).convert("RGB")
        crop.thumbnail((cell_w - 8, cell_h - 8))
        x = (idx % cols) * cell_w
        y = (idx // cols) * (cell_h + label_h)
        sheet.paste(crop, (x + (cell_w - crop.width)//2, y + (cell_h - crop.height)//2))
        draw.text((x + 4, y + cell_h), f"{slot.kind}:{slot.slot_id}", fill=(235, 235, 235))
    path = player_dir / f"player_{side}_icons_contact_sheet.png"
    sheet.save(path)
    return str(path)


def _extract_player_visuals(image, player: PlayerObservation, capture_dir: Path | None, offset: int):
    if capture_dir is None:
        return
    player_dir = capture_dir / f"player_{player.side}"
    player_dir.mkdir(parents=True, exist_ok=True)
    card_box = BASE_LAYOUT["player_a" if player.side == "A" else "player_b"]["card"]
    player.card_crop_path = str(player_dir / "card.png")
    image.crop(_scaled_box(image, card_box)).save(player.card_crop_path)

    slots_for_sheet: list[IconSlotObservation] = []
    # Six inventory slots, followed by three backpack slots (DOTAItemImage ids
    # item_slot_0..item_slot_8 in duel_info.xml).
    for idx in range(9):
        row = idx // 3
        col = idx % 3
        y_offset = row * BASE_LAYOUT["item_row_step"]
        height = BASE_LAYOUT["item_h"]
        if idx >= 6:
            y_offset = BASE_LAYOUT["backpack_y_offset"]
            height = BASE_LAYOUT["backpack_h"]
        slot = _save_icon_slot(
            image, player_dir, player.side, "item", str(idx),
            BASE_LAYOUT["items_x"] + col * BASE_LAYOUT["item_col_step"],
            BASE_LAYOUT["player_a"]["item_grid_y"] + y_offset,
            BASE_LAYOUT["item_w"], height, offset,
        )
        player.items.append(slot)
        slots_for_sheet.append(slot)

    player.innate = _save_icon_slot(
        image, player_dir, player.side, "innate", "0",
        BASE_LAYOUT["innate_x"], BASE_LAYOUT["player_a"]["item_grid_y"], 28, 28, offset,
    )
    player.neutral_item = _save_icon_slot(
        image, player_dir, player.side, "neutral", "0",
        BASE_LAYOUT["special_x"], BASE_LAYOUT["player_a"]["item_grid_y"],
        BASE_LAYOUT["special_size"], BASE_LAYOUT["special_size"], offset,
    )
    player.smoke_item = _save_icon_slot(
        image, player_dir, player.side, "smoke", "0",
        BASE_LAYOUT["special_x"], BASE_LAYOUT["player_a"]["item_grid_y"] + BASE_LAYOUT["smoke_y_offset"],
        BASE_LAYOUT["special_size"], BASE_LAYOUT["special_size"], offset,
    )
    slots_for_sheet.extend([player.innate, player.neutral_item, player.smoke_item])

    # Duel info exposes up to 16 ability panels in two rows of eight.
    for idx in range(BASE_LAYOUT["ability_columns"] * BASE_LAYOUT["ability_rows"]):
        row = idx // BASE_LAYOUT["ability_columns"]
        col = idx % BASE_LAYOUT["ability_columns"]
        slot = _save_icon_slot(
            image, player_dir, player.side, "ability", str(idx),
            BASE_LAYOUT["ability_x"] + col * BASE_LAYOUT["ability_step_x"],
            BASE_LAYOUT["player_a"]["ability_y"] + row * BASE_LAYOUT["ability_step_y"],
            BASE_LAYOUT["ability_w"], BASE_LAYOUT["ability_h"], offset,
        )
        player.abilities.append(slot)
        slots_for_sheet.append(slot)

    player.contact_sheet_path = _make_contact_sheet(player_dir, slots_for_sheet, player.side)


@lru_cache(maxsize=1)
def _get_icon_matcher(library_dir: str):
    from ancient_arena.icon_matcher import IconMatcher
    return IconMatcher(library_dir)

def analyze_screenshot(image, db, capture_dir: str | Path | None = None) -> ScreenAnalysis:
    """Analyse a duel screen and export the detected icon slot crops.

    OCR runs on four targeted crops (profile and hero title for each player)
    in parallel, not on the full left 1/3 of the screen. Gold is not OCRed in the
    fast duel path because it is not required for the matchup estimate. The exact coordinates are calibrated
    for the user's 1920x1080 16:9 screenshot and scale proportionally.
    """
    if image.width < 1000 or image.height < 650:
        raise RuntimeError("Снимок слишком маленький для калибровки HUD. Используй полноэкранный скриншот игры, желательно 1920×1080 или выше.")
    capture_path = Path(capture_dir) if capture_dir else None
    if capture_path:
        capture_path.mkdir(parents=True, exist_ok=True)

    hero_pool = getattr(db, "hero_pool", {}) or {}
    hero_ids = list(hero_pool.keys())
    if not hero_ids:
        hero_ids = [k for k in getattr(db, "heroes", {}).keys() if k.startswith("npc_dota_hero_")]

    players: list[PlayerObservation] = []
    ocr_parts: list[str] = []
    regions = [
        ("A", BASE_LAYOUT["player_a"], 0),
        ("B", BASE_LAYOUT["player_b"], 316),
    ]
    # Launch only the four text crops required for hero/rating recognition.
    # Skipping gold OCR reduces latency during the short betting countdown.
    from concurrent.futures import ThreadPoolExecutor
    jobs = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for side, layout, _offset in regions:
            hero_box = layout["hero_title"]
            tight_hero_box = (hero_box[0], hero_box[1] + 2, hero_box[2], hero_box[3] - 8)
            jobs[(side, "header")] = pool.submit(_ocr_crop, image, layout["header"], 6, 1.5)
            jobs[(side, "hero")] = pool.submit(_ocr_crop, image, tight_hero_box, 7, 1.75)
        ocr_texts = {key: future.result() for key, future in jobs.items()}

    for side, layout, offset in regions:
        header = ocr_texts[(side, "header")]
        hero_text = ocr_texts[(side, "hero")]
        if not hero_text.strip():
            # A second tight pass handles cards where the hero-name baseline is
            # slightly displaced by HUD scaling / antialiasing.
            tight_box = (0, layout["hero_title"][1] + 2, layout["hero_title"][2], layout["hero_title"][3] - 8)
            hero_text = _ocr_crop(image, tight_box, psm=7, scale=3.0)
        gold_text = ""
        ocr_parts.extend([f"[{side} PROFILE]\n{header}", f"[{side} HERO]\n{hero_text}"])
        hero_id, hero_conf = _match_hero(hero_text, hero_ids)
        obs = PlayerObservation(
            side=side,
            hero_id=hero_id,
            hero_name=_display_name(hero_id) if hero_id else None,
            hero_confidence=hero_conf,
            rating=_parse_rating(header),
            y_center=int((276 if side == "A" else 592) * image.height / 1080.0),
            raw_lines=[header, hero_text],
        )
        obs.hero_level, _title_gold = _parse_level_gold(hero_text)
        obs.gold = _title_gold
        _extract_player_visuals(image, obs, capture_path, offset)
        players.append(obs)

    # Match crops only when a local reference library has been downloaded.
    from ancient_arena.icon_matcher import match_player_icons
    library_dir = str(Path(__file__).resolve().parent.parent / "data" / "icon_library")
    matcher = _get_icon_matcher(library_dir)
    if matcher.ready:
        for player in players:
            match_player_icons(player, matcher)

    a, b = players
    rating_favorite_side = None
    probability_a = None
    factors: list[str] = []
    if a.rating is not None and b.rating is not None:
        diff = a.rating - b.rating
        if diff > 0:
            rating_favorite_side = "A"
        elif diff < 0:
            rating_favorite_side = "B"
        factors.append(f"Рейтинг профиля: {a.rating} против {b.rating} (разница {diff:+d}).")

    from ancient_arena.duel import DuelAnalyzer
    model_path = Path(__file__).resolve().parent.parent / "data" / "duel_model.json"
    duel_analyzer = DuelAnalyzer(model_path, db)
    prediction = duel_analyzer.predict(a, b) if a.hero_name and b.hero_name else None
    if prediction:
        probability_a = prediction.probability_a
        favorite = a if probability_a >= 0.5 else b
        favorite_probability = max(probability_a, 1.0 - probability_a)
        if abs(probability_a - 0.5) < 0.02:
            summary = "Историческая модель не видит явного преимущества: оценка близка к 50/50."
        else:
            summary = (f"Историческая модель оценивает преимущество {favorite.hero_name or 'игрока ' + favorite.side}: "
                       f"{favorite_probability:.0%} против {1.0-favorite_probability:.0%}.")
        confidence = (f"{prediction.model_quality}; качество данных {prediction.confidence:.0%}; "
                      f"AUC {duel_analyzer.model.metrics.get('test_auc', 0):.2f}; "
                      f"прирост признаков билда/героя {duel_analyzer.model.metrics.get('build_lift', 0):+.2f}")
        factors.append(f"Историческая модель: {duel_analyzer.model.metrics.get('samples', 0)} игроков, "
                       f"{duel_analyzer.model.metrics.get('duels', 0)} учтённых результатов дуэлей, "
                       f"AUC {duel_analyzer.model.metrics.get('test_auc', 0):.2f}; "
                       f"прирост признаков билда/героя {duel_analyzer.model.metrics.get('build_lift', 0):+.2f}.")
        factors.append(f"Покрытие признаков билда: A — {prediction.coverage_a:.0%}; B — {prediction.coverage_b:.0%}.")
        if prediction.factors_a:
            factors.append("Факторы A (исторические ассоциации): " + "; ".join(prediction.factors_a))
        if prediction.factors_b:
            factors.append("Факторы B (исторические ассоциации): " + "; ".join(prediction.factors_b))
        factors.append(prediction.note)
    else:
        confidence = "Прогноз не рассчитан: нет прошедшей проверку исторической модели или недостаточно распознанных данных."
        if a.rating is not None and b.rating is not None:
            higher = a if a.rating > b.rating else b if b.rating > a.rating else None
            if higher:
                summary = (f"По рейтингу профиля выше {higher.hero_name or 'игрок ' + higher.side} ({higher.rating}), "
                           "но вероятность победы не рассчитана.")
            else:
                summary = "Рейтинги профилей равны; вероятность победы не рассчитана."
        elif a.hero_name and b.hero_name:
            summary = "Оба героя распознаны, но рейтинги или историческая модель недоступны. Вероятность победы не рассчитана."
        else:
            summary = "Не удалось надёжно распознать обоих героев. Проверь, что окно подготовки к дуэли полностью видно и не перекрыто."

    if a.hero_name and b.hero_name:
        factors.insert(0, f"Распознаны герои: A — {a.hero_name}; B — {b.hero_name}.")
    if a.hero_level is not None and b.hero_level is not None:
        factors.append(f"Уровни героев: {a.hero_level} против {b.hero_level}.")
    factors.append(f"Иконки способностей извлечены: A — {a.ability_count}, B — {b.ability_count}.")
    factors.append(f"Предметы и расходники извлечены: A — {a.item_count}, B — {b.item_count}.")
    if matcher.ready:
        for player in players:
            found = [s.matched_name for s in player.abilities + player.items if s.occupied and s.matched_name]
            if player.innate and player.innate.matched_name:
                found.append(player.innate.matched_name)
            if player.neutral_item and player.neutral_item.matched_name:
                found.append(player.neutral_item.matched_name)
            factors.append(f"Сопоставлено иконок у игрока {player.side}: {len(found)}. Названия-кандидаты: {', '.join(found) if found else 'нет надёжных совпадений'}.")
        factors.append("Распознавание иконок использует локальные визуальные эталоны; неоднозначные совпадения не называются.")
    else:
        factors.append("Библиотека эталонных изображений отсутствует. Запусти build_icon_library.bat, затем перезапусти приложение.")

    if capture_path:
        # Save a machine-readable manifest so the visual dataset can be reviewed
        # without repeating capture/OCR.
        import json
        manifest = {
            "source_layout": "duel_info.xml / duel_info.css, source build 1a5b3bb",
            "screenshot_size": [image.width, image.height],
            "players": [
                {
                    "side": p.side,
                    "hero_id": p.hero_id,
                    "hero_name": p.hero_name,
                    "rating": p.rating,
                    "hero_level": p.hero_level,
                    "gold": p.gold,
                    "ability_slots": [s.__dict__ for s in p.abilities],
                    "item_slots": [s.__dict__ for s in p.items],
                    "innate": p.innate.__dict__ if p.innate else None,
                    "neutral_item": p.neutral_item.__dict__ if p.neutral_item else None,
                    "smoke_item": p.smoke_item.__dict__ if p.smoke_item else None,
                    "card_crop_path": p.card_crop_path,
                    "contact_sheet_path": p.contact_sheet_path,
                }
                for p in players
            ],
        }
        (capture_path / "analysis_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return ScreenAnalysis(
        players=players,
        betting_ui_detected=bool(a.hero_name and b.hero_name),
        ocr_text="\n\n".join(ocr_parts),
        rating_favorite_side=rating_favorite_side,
        probability_a=probability_a,
        confidence=confidence,
        summary=summary,
        factors=factors,
        capture_dir=str(capture_path) if capture_path else None,
    )


def capture_primary_screen():
    try:
        import mss
        from PIL import Image
    except Exception as exc:
        raise RuntimeError("Для захвата экрана нужны библиотеки mss и Pillow. Выполни: pip install -r requirements.txt") from exc
    try:
        with mss.mss() as sct:
            monitor = sct.monitors[1]
            shot = sct.grab(monitor)
            return Image.frombytes("RGB", shot.size, shot.rgb)
    except Exception as exc:
        raise RuntimeError(f"Не удалось получить снимок основного монитора: {exc}") from exc


def detect_betting_screen_fast(image) -> tuple[bool, tuple[float, float]]:
    """Fast colour check for the two green confirm-bet buttons.

    This is designed as a lightweight pre-filter for automatic screen watching;
    it does not OCR or click the controls. Both confirm panels must be visible.
    """
    boxes = ((420, 399, 622, 435), (420, 711, 622, 747))
    ratios: list[float] = []
    sx = image.width / 1920.0
    sy = image.height / 1080.0
    for x0, y0, x1, y1 in boxes:
        box = (int(x0*sx), int(y0*sy), int(x1*sx), int(y1*sy))
        crop = np.asarray(image.crop(box).convert("RGB"), dtype=np.int16)
        red, green, blue = crop[..., 0], crop[..., 1], crop[..., 2]
        mask = (green > 75) & (green - red > 22) & (green - blue > 12) & (green > red * 1.12)
        ratios.append(float(mask.mean()))
    detected = len(ratios) == 2 and min(ratios) >= 0.52
    return detected, (ratios[0], ratios[1])

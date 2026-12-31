"""Parser and collector for public Ancient Arena Season 4 match history."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
import json
import re
import time

from bs4 import BeautifulSoup

BASE_URL = "https://ancientarena.pro"


@dataclass
class HistoryPlayerRef:
    match_id: str
    player_name: str
    hero_name: str | None


@dataclass
class PlayerDuelSample:
    match_id: str
    player_name: str
    hero_name: str | None
    rating: int | None
    duel_wins: int
    duel_losses: int
    ability_ids: list[int]
    abilities: list[str]
    items: list[str]
    item_labels: list[str]
    wave: int | None
    time: str | None


def _text(node) -> str:
    return node.get_text(" ", strip=True) if node else ""


def _match_id_from_href(href: str | None) -> str | None:
    if not href:
        return None
    match = re.search(r"/match/(\d+)", href)
    return match.group(1) if match else None


def _player_name_from_cell(cell) -> str | None:
    if not cell:
        return None
    for anchor in cell.find_all("a", href=True):
        href = anchor.get("href", "")
        if "/match/" not in href:
            name = _text(anchor)
            if name and name.casefold() not in {"image", "info"}:
                return name
    return None


def parse_history_page(html: str) -> list[HistoryPlayerRef]:
    """Parse current and legacy history-table layouts."""
    soup = BeautifulSoup(html, "html.parser")
    output: list[HistoryPlayerRef] = []
    seen: set[tuple[str, str]] = set()
    for row in soup.find_all("tr"):
        match_anchor = next(
            (a for a in row.find_all("a", href=True)
             if _match_id_from_href(a.get("href"))),
            None,
        )
        match_id = _match_id_from_href(match_anchor.get("href")) if match_anchor else None
        if not match_id:
            continue

        # Current history layout: the first cell is lobby strength; player
        # details live in the second cell and use .match-player-name.
        player_anchor = row.select_one("a.match-player-name")
        if not player_anchor:
            player_anchor = next(
                (a for a in row.find_all("a", href=True)
                 if "/player/" in a.get("href", "")),
                None,
            )
        player_name = _text(player_anchor)
        if not player_name:
            cells = row.find_all(["td", "th"], recursive=False)
            for cell in cells:
                candidate = _player_name_from_cell(cell)
                if candidate:
                    player_name = candidate
                    player_anchor = cell.find("a", href=True)
                    break
        if not player_name:
            continue

        player_cell = player_anchor.find_parent(["td", "th"]) if player_anchor else None
        hero_img = (
            player_cell.select_one(".match-hero-icon img")
            if player_cell else None
        )
        if not hero_img and player_cell:
            hero_img = player_cell.find("img", alt=True)
        hero_name = ((hero_img.get("alt") or hero_img.get("title"))
                     if hero_img else None)

        # Legacy pages sometimes render the hero as text after the player.
        if not hero_name and player_cell:
            cell_text = _text(player_cell)
            hero_text = cell_text.replace(player_name, " ", 1)
            hero_text = re.sub(r"\b\d[\d,]*\b", " ", hero_text)
            hero_text = re.sub(r"\s+", " ", hero_text).strip(" |·-–")
            hero_name = hero_text or None

        key = (match_id, player_name.casefold())
        if key not in seen:
            seen.add(key)
            output.append(HistoryPlayerRef(match_id, player_name, hero_name))
    return output


def _header_map(table) -> dict[str, int]:
    aliases = {
        "player": {"player", "игрок", "участник"},
        "abilities": {"abilities", "ability", "способности"},
        "items": {"items", "предметы"},
        "duel": {"duel", "duels", "дуэль", "дуэли"},
        "wave": {"wave", "раунд", "волна"},
        "time": {"time", "duration", "время", "длительность"},
    }
    for row in table.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        labels = [_text(c).casefold() for c in cells]
        mapped = {}
        for canonical, variants in aliases.items():
            for i, label in enumerate(labels):
                if label in variants:
                    mapped[canonical] = i
                    break
        if all(key in mapped for key in ("player", "abilities", "items", "duel")):
            return mapped
    return {}


def _cell(cells, headers: dict[str, int], label: str, fallback: int | None = None):
    idx = headers.get(label.casefold(), fallback)
    return cells[idx] if idx is not None and idx < len(cells) else None


def _item_keys(cell) -> tuple[list[str], list[str]]:
    keys: list[str] = []
    labels: list[str] = []
    if not cell:
        return keys, labels
    for image in cell.find_all("img"):
        label = (image.get("alt") or "").strip()
        label = re.sub(r"^Image:\s*", "", label, flags=re.I).strip()
        src = image.get("src") or image.get("data-src") or ""
        path = urlparse(src).path
        stem = Path(path).stem
        if stem and stem not in {"image", "placeholder"}:
            keys.append(stem)
        elif label:
            slug = re.sub(r"[^a-z0-9]+", "_", label.casefold()).strip("_")
            if slug:
                keys.append(slug if slug.startswith("item_") else f"item_{slug}")
        if label:
            labels.append(label)
    return keys, labels


def parse_match_page(
    html: str,
    match_id: str,
    hero_map: dict[str, str] | None = None,
    ability_id_map: dict[str, str] | None = None,
) -> list[PlayerDuelSample]:
    soup = BeautifulSoup(html, "html.parser")
    hero_map = {k.casefold(): v for k, v in (hero_map or {}).items()}
    ability_id_map = ability_id_map or {}
    output: list[PlayerDuelSample] = []

    # Current Ancient Arena match pages store the complete duel history in
    # the Info button's data-duels attribute. The older table-only parser
    # cannot handle the current layout: player names are in
    # a.match-player-name (not the first anchor), and the visible Duel column
    # is only a final-match summary (often 0/0).
    current_rows = soup.select("tr")
    for row in current_rows:
        info = row.select_one("button.info-button[data-duels]")
        if not info:
            continue
        player_link = row.select_one("a.match-player-name")
        player_name = _text(player_link)
        if not player_name:
            continue
        try:
            duel_records = json.loads(info.get("data-duels") or "[]")
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(duel_records, list):
            continue

        player_cell = row.select_one(".match-player-cell")
        hero_img = player_cell.select_one(".match-hero-icon img") if player_cell else None
        hero_name = (hero_img.get("alt") or hero_img.get("title")) if hero_img else None
        rating_node = player_cell.select_one(".match-hero-rating") if player_cell else None
        rating_match = re.search(r"\d+", _text(rating_node))
        rating = int(rating_match.group()) if rating_match else None

        ability_cell = row.select_one(".abilities-cell")
        ability_ids = [int(x) for x in re.findall(r"\d+", _text(ability_cell))]
        abilities = []
        if ability_cell:
            for image in ability_cell.find_all("img"):
                stem = Path(urlparse(image.get("src") or "").path).stem
                if stem and stem not in abilities:
                    abilities.append(stem)
        abilities.extend(ability_id_map[str(x)] for x in ability_ids
                         if str(x) in ability_id_map and ability_id_map[str(x)] not in abilities)

        item_cell = row.select_one(".items-cell-flex")
        items, item_labels = _item_keys(item_cell)
        # Some current pages use title/alt labels and thumb URLs without
        # the legacy Image: prefix; _item_keys handles both.
        wave_node = row.select_one("td:nth-of-type(7)")
        time_node = row.select_one("td:nth-of-type(8)")
        wave_match = re.search(r"\d+", _text(wave_node))
        wave = int(wave_match.group()) if wave_match else None
        time_text = _text(time_node) or None

        wins = sum(1 for duel in duel_records if isinstance(duel, dict) and duel.get("win") is True)
        losses = sum(1 for duel in duel_records if isinstance(duel, dict) and duel.get("win") is False)
        if wins + losses == 0:
            continue
        output.append(PlayerDuelSample(
            match_id=str(match_id), player_name=player_name,
            hero_name=hero_name, rating=rating,
            duel_wins=wins, duel_losses=losses, ability_ids=ability_ids,
            abilities=abilities, items=items, item_labels=item_labels,
            wave=wave, time=time_text,
        ))

    if output:
        return output

    for table in soup.find_all("table"):
        headers = _header_map(table)
        if not headers:
            continue
        for row in table.find_all("tr"):
            cells = row.find_all("td", recursive=False)
            if len(cells) < len(headers):
                continue
            player_cell = _cell(cells, headers, "player")
            player_name = _player_name_from_cell(player_cell)
            if not player_name:
                continue
            duel_text = _text(_cell(cells, headers, "duel"))
            duel_match = re.search(r"(\d+)\s*/\s*(\d+)", duel_text)
            if not duel_match:
                continue
            wins, losses = int(duel_match.group(1)), int(duel_match.group(2))
            if wins + losses <= 0:
                continue

            player_text = _text(player_cell)
            numbers = re.findall(r"\d[\d,]*", player_text.split(player_name, 1)[0])
            rating = int(numbers[-1].replace(",", "")) if len(numbers) >= 2 else None

            ability_cell = _cell(cells, headers, "abilities")
            ability_ids = [int(x) for x in re.findall(r"\d+", _text(ability_cell))]
            abilities = [ability_id_map[str(x)] for x in ability_ids if str(x) in ability_id_map]
            items, item_labels = _item_keys(_cell(cells, headers, "items"))

            wave_text = _text(_cell(cells, headers, "wave"))
            wave_match = re.search(r"\d+", wave_text)
            wave = int(wave_match.group(0)) if wave_match else None
            time_text = _text(_cell(cells, headers, "time")) or None
            output.append(PlayerDuelSample(
                match_id=str(match_id), player_name=player_name,
                hero_name=hero_map.get(player_name.casefold()), rating=rating,
                duel_wins=wins, duel_losses=losses, ability_ids=ability_ids,
                abilities=abilities, items=items, item_labels=item_labels,
                wave=wave, time=time_text,
            ))
        if output:
            break
    return output


class MatchHistoryCollector:
    def __init__(self, cache_dir: str | Path, workers: int = 4):
        self.cache_dir = Path(cache_dir)
        self.workers = max(1, min(int(workers), 8))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {}

    def _fetch(self, url: str, cache_path: Path, refresh_after_seconds: int | None = None) -> str:
        if cache_path.exists() and cache_path.stat().st_size > 1000:
            age = time.time() - cache_path.stat().st_mtime
            if refresh_after_seconds is None or age < refresh_after_seconds:
                return cache_path.read_text(encoding="utf-8", errors="replace")
        last = None
        for attempt in range(3):
            try:
                request = Request(url, headers={"User-Agent": "Mozilla/5.0 AncientArenaAI/0.8"})
                with urlopen(request, timeout=25) as response:
                    data = response.read()
                if len(data) < 1000:
                    raise ValueError(f"Small response: {len(data)} bytes")
                text = data.decode("utf-8", errors="replace")
                cache_path.write_text(text, encoding="utf-8")
                return text
            except (HTTPError, URLError, TimeoutError, ValueError) as exc:
                last = exc
                time.sleep(0.5 * (attempt + 1))
        raise RuntimeError(f"Could not fetch {url}: {last}")

    def collect(self, pages: int = 100, max_matches: int = 300, ability_id_map: dict[str, str] | None = None) -> list[PlayerDuelSample]:
        history_refs: list[HistoryPlayerRef] = []
        history_errors = 0
        for page in range(1, max(1, int(pages)) + 1):
            suffix = "" if page == 1 else f"/p{page}"
            url = f"{BASE_URL}/history{suffix}"
            cache = self.cache_dir / f"history_{page}.html"
            try:
                refresh = 6 * 60 * 60 if page <= 5 else 7 * 24 * 60 * 60
                history_refs.extend(parse_history_page(self._fetch(url, cache, refresh)))
            except Exception as exc:
                history_errors += 1
                if page == 1 or page % 25 == 0:
                    print(f"Страница истории {page}: ошибка загрузки ({exc})", flush=True)
                continue
            if page == 1 or page % 10 == 0 or page == pages:
                print(f"История матчей: {page}/{pages} страниц", flush=True)

        match_heroes: dict[str, dict[str, str]] = {}
        match_ids: list[str] = []
        for ref in history_refs:
            match_heroes.setdefault(ref.match_id, {})[ref.player_name] = ref.hero_name or ""
            if ref.match_id not in match_ids:
                match_ids.append(ref.match_id)
        match_ids = match_ids[:max_matches]

        results: list[PlayerDuelSample] = []
        match_errors = 0
        def load_match(match_id: str):
            url = f"{BASE_URL}/match/{match_id}"
            cache = self.cache_dir / f"match_{match_id}.html"
            html = self._fetch(url, cache)
            return parse_match_page(html, match_id, match_heroes.get(match_id, {}), ability_id_map)

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = {pool.submit(load_match, match_id): match_id for match_id in match_ids}
            completed = 0
            for future in as_completed(futures):
                completed += 1
                try:
                    results.extend(future.result())
                except Exception as exc:
                    match_errors += 1
                    if match_errors <= 5:
                        print(f"Матч {futures[future]}: ошибка обработки ({exc})", flush=True)
                if completed % 25 == 0 or completed == len(futures):
                    print(f"Страницы матчей: {completed}/{len(futures)}", flush=True)

        # A player can appear more than once in duplicated/overlapping history pages.
        unique: dict[tuple[str, str], PlayerDuelSample] = {}
        for sample in results:
            unique[(sample.match_id, sample.player_name.casefold())] = sample
        self.stats = {
            "history_pages_requested": int(pages),
            "history_player_refs_found": len(history_refs),
            "unique_match_ids_found": len(match_ids),
            "match_details_requested": len(match_ids),
            "match_details_failed": match_errors,
            "history_pages_failed": history_errors,
            "player_samples_parsed": len(unique),
        }
        print(
            "Диагностика парсера: "
            f"ссылок истории={len(history_refs)}, "
            f"матчей={len(match_ids)}, "
            f"игроков извлечено={len(unique)}, "
            f"ошибок истории={history_errors}, "
            f"ошибок матчей={match_errors}",
            flush=True,
        )
        return list(unique.values())


def write_jsonl(samples: Iterable[PlayerDuelSample], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for sample in samples:
            handle.write(json.dumps(asdict(sample), ensure_ascii=False) + "\n")

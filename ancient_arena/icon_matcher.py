"""Conservative multi-scale icon matching for small Dota 2 Panorama crops.

The game HUD does not render icon textures 1:1: it scales/crops them, adds a
slot frame, and overlays charge/cooldown text.  A single pHash on the whole
crop is therefore too brittle.  This matcher compares multi-scale grayscale
and colour templates and rejects ambiguous candidates instead of guessing.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import cv2
except ImportError:  # Fail closed: the app can still extract screenshots.
    cv2 = None


@dataclass
class IconMatch:
    name: str | None
    kind: str
    confidence: float
    reference: str | None = None
    runner_up: str | None = None
    margin: float = 0.0


class IconMatcher:
    """Match icon crops to a local reference library.

    ``confidence`` is a visual similarity score, NOT a calibrated probability.
    ``min_margin`` protects against lookalike icons and version variants.
    """

    def __init__(
        self,
        library_dir: str | Path,
        min_item_score: float = 0.57,
        min_ability_score: float = 0.72,
        min_margin: float = 0.03,
    ):
        self.library_dir = Path(library_dir)
        self.min_item_score = float(min_item_score)
        self.min_ability_score = float(min_ability_score)
        self.min_margin = float(min_margin)
        self.entries: list[tuple[str, str, Path, np.ndarray, np.ndarray, int]] = []
        self._load()

    def _load(self) -> None:
        if cv2 is None:
            return
        for folder_name, kind in (("abilities", "ability"), ("wiki_abilities", "ability"), ("items", "item"), ("custom_items", "item"), ("wiki_items", "item")):
            folder = self.library_dir / folder_name
            if not folder.exists():
                continue
            for path in sorted(folder.glob("*.png")):
                try:
                    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
                    if image is None or image.size == 0:
                        continue
                    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                    self.entries.append((path.stem, kind, path, image, gray, self._phash(gray)))
                except Exception:
                    continue

    @property
    def ready(self) -> bool:
        return cv2 is not None and bool(self.entries)

    @staticmethod
    def _trim_query(image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        # The screenshot crop includes a one-pixel slot edge; remove only that
        # edge. The former 10% crop cut off actual art in 28x28 ability icons.
        if w >= 12 and h >= 12:
            return image[1:h - 1, 1:w - 1]
        return image

    @staticmethod
    def _phash(gray: np.ndarray) -> int:
        small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
        low = cv2.dct(small)[:8, :8].flatten()
        median = float(np.median(low[1:]))
        value = 0
        for bit in (low > median):
            value = (value << 1) | int(bit)
        return value

    @staticmethod
    def _hamming(left: int, right: int) -> int:
        return int(left ^ right).bit_count()

    @staticmethod
    def _scale_score(reference: np.ndarray, query: np.ndarray, colour: bool) -> float:
        qh, qw = query.shape[:2]
        best = -1.0
        # Panorama crops are typically slightly zoomed compared with the source
        # texture. Search a small scale range and let template matching absorb
        # the remaining 1–2 px translation.
        for scale in (1.00, 1.10, 1.20, 1.30, 1.40):
            rw = max(qw, int(round(qw * scale)))
            rh = max(qh, int(round(qh * scale)))
            resized = cv2.resize(reference, (rw, rh), interpolation=cv2.INTER_CUBIC)
            if rw < qw or rh < qh:
                continue
            if colour:
                haystack = resized
                needle = query
            else:
                haystack = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY) if resized.ndim == 3 else resized
                needle = cv2.cvtColor(query, cv2.COLOR_BGR2GRAY) if query.ndim == 3 else query
            if haystack.shape[0] < needle.shape[0] or haystack.shape[1] < needle.shape[1]:
                continue
            result = cv2.matchTemplate(haystack, needle, cv2.TM_CCOEFF_NORMED)
            _, score, _, _ = cv2.minMaxLoc(result)
            if np.isfinite(score) and score > best:
                best = float(score)
        return best

    def match(self, crop_path: str | Path | None, expected_kind: str) -> IconMatch:
        if not crop_path or not self.ready:
            return IconMatch(None, expected_kind, 0.0)
        try:
            query = cv2.imread(str(crop_path), cv2.IMREAD_COLOR)
            if query is None:
                return IconMatch(None, expected_kind, 0.0)
            query = self._trim_query(query)
            gray_query = cv2.cvtColor(query, cv2.COLOR_BGR2GRAY)
            query_hash = self._phash(gray_query)
        except Exception:
            return IconMatch(None, expected_kind, 0.0)

        allowed = [entry for entry in self.entries if entry[1] == expected_kind]
        if not allowed:
            return IconMatch(None, expected_kind, 0.0)

        threshold = self.min_ability_score if expected_kind == "ability" else self.min_item_score
        shortlist_size = min(200, len(allowed))
        coarse = sorted(((self._hamming(query_hash, entry[5]), entry) for entry in allowed), key=lambda row: row[0])

        def fine_rank(candidates):
            first_pass: list[tuple[float, tuple[str, str, Path, np.ndarray, np.ndarray, int], int]] = []
            for distance, entry in candidates:
                gray_score = self._scale_score(entry[4], gray_query, False)
                first_pass.append((gray_score, entry, distance))
            first_pass.sort(key=lambda row: row[0], reverse=True)

            ranked: list[tuple[float, float, float, tuple[str, str, Path, np.ndarray, np.ndarray, int], int]] = []
            if expected_kind == "ability":
                for gray_score, entry, distance in first_pass:
                    ranked.append((gray_score, gray_score, 0.0, entry, distance))
            else:
                for gray_score, entry, distance in first_pass[:12]:
                    colour_score = self._scale_score(entry[3], query, True)
                    score = 0.35 * gray_score + 0.65 * colour_score
                    ranked.append((score, gray_score, colour_score, entry, distance))
            ranked.sort(key=lambda row: row[0], reverse=True)
            return ranked

        ranked = fine_rank(coarse[:shortlist_size])
        best_score, _gray, _colour, best, best_hash_distance = ranked[0]
        runner = ranked[1] if len(ranked) > 1 else None
        margin = best_score - runner[0] if runner else 1.0

        # pHash is retrieval only. If the shortlist looks weak or ambiguous,
        # fall back to the full library so an unusual overlay/crop cannot hide
        # the correct icon from the final comparison.
        needs_full_search = (
            len(coarse) > shortlist_size
            and best_score >= threshold - 0.08
            and (best_score < threshold or margin < self.min_margin or best_hash_distance > 44)
        )
        if needs_full_search:
            ranked = fine_rank(coarse)
            best_score, _gray, _colour, best, best_hash_distance = ranked[0]
            runner = ranked[1] if len(ranked) > 1 else None
            margin = best_score - runner[0] if runner else 1.0

        runner_name = runner[3][0] if runner else None
        if best_score < threshold or margin < self.min_margin:
            return IconMatch(None, expected_kind, max(0.0, best_score), str(best[2]), runner_name, margin)
        return IconMatch(best[0], expected_kind, max(0.0, best_score), str(best[2]), runner_name, margin)


def match_player_icons(player, matcher: IconMatcher) -> int:
    matched = 0
    for slot in player.abilities:
        if slot.occupied:
            result = matcher.match(slot.path, "ability")
            slot.matched_name = result.name
            slot.match_confidence = result.confidence if result.name else None
            matched += int(bool(result.name))
    for slot in player.items:
        if slot.occupied:
            result = matcher.match(slot.path, "item")
            slot.matched_name = result.name
            slot.match_confidence = result.confidence if result.name else None
            matched += int(bool(result.name))
    for slot, kind in ((player.innate, "ability"), (player.neutral_item, "item"), (player.smoke_item, "item")):
        if slot and slot.occupied:
            result = matcher.match(slot.path, kind)
            slot.matched_name = result.name
            slot.match_confidence = result.confidence if result.name else None
            matched += int(bool(result.name))
    return matched

from dataclasses import dataclass, field
from pathlib import Path
import json

@dataclass
class DuelSnapshot:
    player_a: str = ""
    player_b: str = ""
    abilities_a: list[str] = field(default_factory=list)
    abilities_b: list[str] = field(default_factory=list)
    items_a: list[str] = field(default_factory=list)
    items_b: list[str] = field(default_factory=list)
    raw_ocr_text: str = ""
    source_image: str = ""

    def save(self, path):
        Path(path).write_text(json.dumps(self.__dict__, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**data)

def draft_snapshot_from_ocr(text: str) -> DuelSnapshot:
    """Сохраняет OCR-текст для ручной разметки; не угадывает иконки/игроков."""
    return DuelSnapshot(raw_ocr_text=text)

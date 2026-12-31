from ancient_arena.screen_reader import capture_screen, extract_screen_text
from ancient_arena.duel_input import draft_snapshot_from_ocr

if __name__ == "__main__":
    image_path = capture_screen()
    print(f"Скриншот сохранён: {image_path}")
    try:
        text = extract_screen_text(image_path)
        snapshot = draft_snapshot_from_ocr(text)
        snapshot.source_image = str(image_path)
        snapshot.save("duel_snapshot_draft.json")
        print("\\nЧерновик OCR сохранён в duel_snapshot_draft.json")
        print("Распознанный текст:")
        print(text)
        print("\\nВажно: способности и предметы по иконкам пока нужно проверить вручную.")
    except RuntimeError as error:
        print(error)

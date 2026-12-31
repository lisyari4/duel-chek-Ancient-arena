from pathlib import Path
from datetime import datetime

def capture_screen(output_dir="screenshots"):
    """Сохраняет скриншот рабочего стола. Требуется пакет mss."""
    try:
        import mss
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Установите зависимости: pip install mss pillow") from exc

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    filename = out / f"duel_{datetime.now():%Y%m%d_%H%M%S}.png"
    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        Image.frombytes("RGB", shot.size, shot.rgb).save(filename)
    return filename

def extract_screen_text(image_path, language="eng"):
    """OCR черновик: извлекает текст, но не распознаёт надёжно иконки способностей."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Установите зависимости: pip install pytesseract pillow") from exc

    image = Image.open(image_path)
    return pytesseract.image_to_string(image, lang=language)

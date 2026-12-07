from functools import lru_cache

from app.config import get_settings
from app.ocr.base import OCREngine, OCRResult, OCRWord


@lru_cache
def get_ocr_engine(name: str | None = None) -> OCREngine:
    s = get_settings()
    name = name or s.ocr_engine
    if name == "paddle":
        from app.ocr.paddle import PaddleEngine

        return PaddleEngine(s.ocr_languages)
    from app.ocr.tesseract import TesseractEngine

    return TesseractEngine(s.ocr_languages)


__all__ = ["OCREngine", "OCRResult", "OCRWord", "get_ocr_engine"]

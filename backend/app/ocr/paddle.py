"""PaddleOCR engine. Install with `pip install .[paddle]`."""

import numpy as np
from PIL import Image

from app.ocr.base import OCREngine, OCRResult, OCRWord, mean_confidence


class PaddleEngine(OCREngine):
    name = "paddle"

    def __init__(self, languages: str = "en"):
        try:
            from paddleocr import PaddleOCR
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("PaddleOCR is not installed: pip install '.[paddle]'") from exc
        lang = "en" if languages in ("eng", "en") else languages
        self._ocr = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)

    def recognize(self, image: Image.Image) -> OCRResult:  # pragma: no cover - optional
        result = self._ocr.ocr(np.array(image.convert("RGB")), cls=True)
        words: list[OCRWord] = []
        for line in result[0] or []:
            box, (text, conf) = line
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            words.append(OCRWord(text, float(conf), (min(xs), min(ys), max(xs), max(ys))))
        # PaddleOCR returns lines roughly top-to-bottom; keep that order.
        text = "\n".join(w.text for w in words)
        return OCRResult(
            text=text, confidence=mean_confidence(words), engine=self.name, words=words
        )

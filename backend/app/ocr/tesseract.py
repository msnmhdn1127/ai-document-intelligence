import pytesseract
from PIL import Image

from app.ocr.base import OCREngine, OCRResult, OCRWord, mean_confidence


class TesseractEngine(OCREngine):
    name = "tesseract"

    def __init__(self, languages: str = "eng"):
        self.languages = languages

    def recognize(self, image: Image.Image) -> OCRResult:
        data = pytesseract.image_to_data(
            image, lang=self.languages, output_type=pytesseract.Output.DICT
        )
        words: list[OCRWord] = []
        lines: dict[tuple[int, int, int], list[str]] = {}
        for i, raw in enumerate(data["text"]):
            token = raw.strip()
            conf = float(data["conf"][i])
            if not token or conf < 0:
                continue
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            words.append(OCRWord(token, conf / 100.0, (x, y, x + w, y + h)))
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(token)
        text = "\n".join(" ".join(tokens) for tokens in lines.values())
        return OCRResult(
            text=text, confidence=mean_confidence(words), engine=self.name, words=words
        )

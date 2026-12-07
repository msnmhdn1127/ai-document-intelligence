from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from PIL import Image


@dataclass
class OCRWord:
    text: str
    confidence: float  # 0..1
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 in image pixels


@dataclass
class OCRResult:
    text: str
    confidence: float | None  # mean word confidence 0..1, None if no words
    engine: str
    words: list[OCRWord] = field(default_factory=list)


class OCREngine(ABC):
    name: str

    @abstractmethod
    def recognize(self, image: Image.Image) -> OCRResult: ...


def mean_confidence(words: list[OCRWord]) -> float | None:
    if not words:
        return None
    return sum(w.confidence for w in words) / len(words)

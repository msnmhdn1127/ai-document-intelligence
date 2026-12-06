"""Turn an uploaded file into pages: native text (if any), a rendered image, and tables."""

import io
import logging
from dataclasses import dataclass, field

import pymupdf
from PIL import Image, ImageSequence

log = logging.getLogger(__name__)

PDF_TYPES = {"application/pdf"}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/tiff", "image/bmp", "image/webp", "image/gif"}
SUPPORTED_TYPES = PDF_TYPES | IMAGE_TYPES

_MAGIC = [
    (b"%PDF", "application/pdf"),
    (b"\x89PNG", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
    (b"BM", "image/bmp"),
    (b"GIF8", "image/gif"),
]


class UnsupportedDocument(ValueError):
    pass


@dataclass
class LoadedPage:
    number: int  # 1-based
    native_text: str
    image_png: bytes
    width: float
    height: float
    tables: list[list[list[str | None]]] = field(default_factory=list)


def sniff_content_type(data: bytes, declared: str | None = None) -> str:
    """Detect type from magic bytes; never trust the client's declared type alone."""
    for magic, ctype in _MAGIC:
        if data.startswith(magic):
            return ctype
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise UnsupportedDocument(f"unsupported or unrecognised file (declared {declared!r})")


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _pdf_tables(page: pymupdf.Page) -> list[list[list[str | None]]]:
    try:
        return [t.extract() for t in page.find_tables().tables]
    except Exception:  # table detection is best-effort
        log.debug("table detection failed on page %s", page.number, exc_info=True)
        return []


def load_pdf(data: bytes, dpi: int = 200) -> list[LoadedPage]:
    pages: list[LoadedPage] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise UnsupportedDocument("encrypted PDFs are not supported")
        for page in doc:
            text = page.get_text("text", sort=True).strip()
            pix = page.get_pixmap(dpi=dpi)
            pages.append(
                LoadedPage(
                    number=page.number + 1,
                    native_text=text,
                    image_png=pix.tobytes("png"),
                    width=page.rect.width,
                    height=page.rect.height,
                    tables=_pdf_tables(page) if text else [],
                )
            )
    return pages


def load_image(data: bytes) -> list[LoadedPage]:
    pages: list[LoadedPage] = []
    with Image.open(io.BytesIO(data)) as img:
        for i, frame in enumerate(ImageSequence.Iterator(img)):
            frame = frame.copy()
            pages.append(
                LoadedPage(
                    number=i + 1,
                    native_text="",
                    image_png=_png(frame),
                    width=float(frame.width),
                    height=float(frame.height),
                )
            )
    return pages


def load_document(data: bytes, content_type: str, dpi: int = 200) -> list[LoadedPage]:
    if content_type in PDF_TYPES:
        return load_pdf(data, dpi=dpi)
    if content_type in IMAGE_TYPES:
        return load_image(data)
    raise UnsupportedDocument(f"unsupported content type {content_type}")

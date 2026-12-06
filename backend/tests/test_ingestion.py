import pytest

from app.ingestion.loader import UnsupportedDocument, load_document, sniff_content_type
from app.ocr.tesseract import TesseractEngine


def test_sniff(native_pdf, png_image):
    assert sniff_content_type(native_pdf) == "application/pdf"
    assert sniff_content_type(png_image) == "image/png"
    with pytest.raises(UnsupportedDocument):
        sniff_content_type(b"hello world", "text/plain")


def test_native_pdf_has_text(native_pdf):
    pages = load_document(native_pdf, "application/pdf", dpi=72)
    assert len(pages) == 1
    assert "INV-2024-0042" in pages[0].native_text
    assert pages[0].image_png.startswith(b"\x89PNG")


def test_scanned_pdf_has_no_text(scanned_pdf):
    pages = load_document(scanned_pdf, "application/pdf", dpi=150)
    assert pages[0].native_text == ""


def test_tesseract_reads_image(png_image):
    from io import BytesIO

    from PIL import Image

    result = TesseractEngine().recognize(Image.open(BytesIO(png_image)))
    assert "INV-2024-0042" in result.text
    assert result.confidence is not None and result.confidence > 0.6

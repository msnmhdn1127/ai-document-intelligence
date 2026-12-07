import io
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="docintel-test-")
os.environ["DOCINTEL_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["DOCINTEL_LOCAL_STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["DOCINTEL_STORAGE_BACKEND"] = "local"
os.environ["DOCINTEL_AUTO_EXTRACT"] = "false"
os.environ["DOCINTEL_BATCH_CONCURRENCY"] = "1"

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402

INVOICE_TEXT = [
    "INVOICE",
    "Invoice Number: INV-2024-0042",
    "Date: 2024-03-15",
    "Bill To: Contoso Ltd",
    "Total Due: $1,250.00",
]


@pytest.fixture(autouse=True)
def _db():
    Base.metadata.drop_all(engine)
    init_db()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def text_image(lines: list[str]) -> Image.Image:
    img = Image.new("RGB", (1700, 900), "white")
    draw = ImageDraw.Draw(img)
    font = _font(48)
    for i, line in enumerate(lines):
        draw.text((80, 80 + i * 110), line, fill="black", font=font)
    return img


@pytest.fixture
def native_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(INVOICE_TEXT):
        page.insert_text((72, 72 + i * 24), line, fontsize=12)
    return doc.tobytes()


@pytest.fixture
def scanned_pdf() -> bytes:
    buf = io.BytesIO()
    text_image(INVOICE_TEXT).save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=324)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


@pytest.fixture
def png_image() -> bytes:
    buf = io.BytesIO()
    text_image(INVOICE_TEXT).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def fake_llm():
    from app.extraction import llm
    from tests.fakes import FakeMessages

    f = FakeMessages()
    llm.set_messages_client(f)
    yield f
    llm.set_messages_client(None)

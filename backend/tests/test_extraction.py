import pytest

from app.extraction import llm
from app.extraction.prompts import PageContext, Strategy, build_document_content
from app.extraction.schemas import Classification
from tests.fakes import FakeMessages


@pytest.fixture
def fake():
    f = FakeMessages()
    llm.set_messages_client(f)
    yield f
    llm.set_messages_client(None)


def _upload(client, data, name="invoice.pdf", ctype="application/pdf"):
    r = client.post("/api/documents", files={"file": (name, data, ctype)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_extract_endpoint_end_to_end(client, native_pdf, fake):
    doc_id = _upload(client, native_pdf)
    r = client.post(f"/api/documents/{doc_id}/extract", params={"strategy": "hybrid"})
    assert r.status_code == 202

    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["doc_type"] == "invoice"
    assert doc["status"] == "needs_review"
    assert doc["classification_confidence"] == 0.98

    exts = client.get(f"/api/documents/{doc_id}/extractions").json()
    assert len(exts) == 1
    ext = client.get(f"/api/extractions/{exts[0]['id']}").json()
    assert ext["strategy"] == "hybrid"
    assert ext["model"] == "claude-opus-5-5"
    # 1200+3000 in, 60+900 out at $4/$20 per MTok
    assert ext["cost_usd"] == pytest.approx((4200 * 4 + 960 * 20) / 1e6)
    assert ext["hallucination_count"] == 3  # tax id (ungrounded), total + line item (no quote)
    fields = {f["name"]: f for f in ext["fields"]}
    assert fields["invoice_number"]["review_status"] == "auto_accepted"
    assert fields["vendor_tax_id"]["is_hallucination"] is True
    assert fields["vendor_tax_id"]["review_status"] == "pending"

    # Request shape: classification is cheap, extraction uses structured output + fallbacks.
    classify_call, extract_call = fake.calls
    assert classify_call["output_format"] is Classification
    assert classify_call["output_config"] == {"effort": "low"}
    assert extract_call["thinking"] == {"type": "adaptive"}
    assert extract_call["fallbacks"] == "default"
    kinds = [b["type"] for b in extract_call["messages"][0]["content"]]
    assert "image" in kinds  # hybrid sends page images and text


def test_explicit_doc_type_skips_classification(client, native_pdf, fake):
    doc_id = _upload(client, native_pdf)
    client.post(
        f"/api/documents/{doc_id}/extract", params={"strategy": "ocr", "doc_type": "invoice"}
    )
    assert len(fake.calls) == 1
    kinds = {b["type"] for b in fake.calls[0]["messages"][0]["content"]}
    assert kinds == {"text"}  # ocr strategy: no images


def test_refusal_marks_document_failed(client, native_pdf, fake, monkeypatch):
    doc_id = _upload(client, native_pdf)
    orig = fake.parse

    def refuse(**kw):
        r = orig(**kw)
        r.stop_reason = "refusal"
        return r

    monkeypatch.setattr(fake, "parse", refuse)
    client.post(f"/api/documents/{doc_id}/extract")
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "failed" and "declined" in doc["error"]


def test_multimodal_content_has_page_labels(png_image):
    pages = [
        PageContext(number=1, text="x", text_source="ocr", ocr_confidence=0.9, image_png=png_image)
    ]
    blocks = build_document_content("a.png", pages, Strategy.multimodal)
    assert [b["type"] for b in blocks] == ["text", "text", "image", "text"]
    assert blocks[2]["source"]["media_type"] == "image/jpeg"

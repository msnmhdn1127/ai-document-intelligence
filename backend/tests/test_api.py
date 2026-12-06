def _upload(client, data: bytes, name: str, ctype: str):
    return client.post("/api/documents", files={"file": (name, data, ctype)})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_native_pdf(client, native_pdf):
    r = _upload(client, native_pdf, "invoice.pdf", "application/pdf")
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]

    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["status"] == "ingested"
    assert detail["page_count"] == 1
    assert detail["is_scanned"] is False
    assert detail["pages"][0]["text_source"] == "native"
    assert "Contoso" in detail["pages"][0]["text"]

    img = client.get(f"/api/documents/{doc_id}/pages/1/image")
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")


def test_upload_scanned_pdf_uses_ocr(client, scanned_pdf):
    doc_id = _upload(client, scanned_pdf, "scan.pdf", "application/pdf").json()["id"]
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["status"] == "ingested"
    assert detail["is_scanned"] is True
    page = detail["pages"][0]
    assert page["text_source"] == "ocr"
    assert page["ocr_engine"] == "tesseract"
    assert "INV-2024-0042" in page["text"]


def test_upload_image(client, png_image):
    doc_id = _upload(client, png_image, "photo.png", "image/png").json()["id"]
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["content_type"] == "image/png"
    assert "Contoso" in detail["pages"][0]["text"]


def test_rejects_unsupported(client):
    r = _upload(client, b"just some text", "notes.txt", "text/plain")
    assert r.status_code == 415


def test_list_filter_and_delete(client, native_pdf):
    doc_id = _upload(client, native_pdf, "a.pdf", "application/pdf").json()["id"]
    listing = client.get("/api/documents", params={"status": "ingested"}).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == doc_id
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404

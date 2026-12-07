import csv
import io
import json

from openpyxl import load_workbook


def _extracted_doc(client, pdf) -> tuple[str, dict]:
    doc_id = client.post(
        "/api/documents", files={"file": ("inv.pdf", pdf, "application/pdf")}
    ).json()["id"]
    client.post(f"/api/documents/{doc_id}/extract")
    ext_id = client.get(f"/api/documents/{doc_id}").json()["current_extraction_id"]
    ext = client.get(f"/api/extractions/{ext_id}").json()
    return doc_id, {f["name"]: f for f in ext["fields"]}


def test_review_flow_closes_document(client, native_pdf, fake_llm):
    doc_id, fields = _extracted_doc(client, native_pdf)
    queue = client.get("/api/reviews/queue").json()
    pending = {q["field"]["name"] for q in queue}
    assert {"vendor_tax_id", "total_amount"} <= pending
    assert queue[0]["field"]["confidence"] <= queue[-1]["field"]["confidence"]

    halluc = client.get("/api/reviews/queue", params={"hallucinations_only": True}).json()
    assert all(q["field"]["is_hallucination"] for q in halluc)

    # Reject the hallucinated tax id, correct the total, then accept the rest.
    r = client.post(
        f"/api/fields/{fields['vendor_tax_id']['id']}/review",
        json={"action": "reject", "reviewer": "ana"},
    )
    assert r.json()["review_status"] == "rejected" and r.json()["final_value"] is None
    r = client.post(
        f"/api/fields/{fields['total_amount']['id']}/review",
        json={
            "action": "correct",
            "reviewer": "ana",
            "corrected_value": "1250.00",
            "comment": "checked against scan",
        },
    )
    assert r.json()["final_value"] == "1250.00"
    bad = client.post(
        f"/api/fields/{fields['currency']['id']}/review",
        json={"action": "correct", "reviewer": "ana"},
    )
    assert bad.status_code == 422

    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "needs_review"
    r = client.post(f"/api/documents/{doc_id}/review/accept-all", json={"reviewer": "ana"})
    assert r.json()["status"] == "completed"
    assert client.get("/api/reviews/queue").json() == []

    history = client.get(f"/api/documents/{doc_id}/review/history").json()
    assert [h["action"] for h in history][:2] == ["reject", "correct"]
    assert history[1]["old_value"] == "1250.00" and history[1]["reviewer"] == "ana"


def test_exports(client, native_pdf, fake_llm):
    doc_id, fields = _extracted_doc(client, native_pdf)
    client.post(
        f"/api/fields/{fields['vendor_tax_id']['id']}/review",
        json={"action": "reject", "reviewer": "ana"},
    )

    data = client.get("/api/exports", params={"format": "json"}).json()
    ext = data[0]["extraction"]
    assert ext["fields"]["invoice_number"]["value"] == "INV-2024-0042"
    assert ext["fields"]["vendor_tax_id"]["value"] is None  # rejected
    assert ext["line_items"][0]["amount"] == "1250.00"

    r = client.get(f"/api/documents/{doc_id}/export", params={"format": "csv"})
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    inv = next(row for row in rows if row["field"] == "invoice_number")
    assert inv["value"] == "INV-2024-0042" and inv["grounding"] == "grounded"

    r = client.get("/api/exports", params={"format": "xlsx"})
    assert "attachment" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Fields", "Line Items"]
    header = [c.value for c in wb["Summary"][1]]
    assert "invoice_number" in header
    assert wb["Summary"].cell(2, header.index("invoice_number") + 1).value == "INV-2024-0042"


def test_batch_processing_and_stats(client, native_pdf, scanned_pdf, fake_llm, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "auto_extract", True)
    files = [
        ("files", ("a.pdf", native_pdf, "application/pdf")),
        ("files", ("b.pdf", scanned_pdf, "application/pdf")),
        ("files", ("c.txt", b"not a document", "text/plain")),
    ]
    r = client.post("/api/batches", files=files[:2], data={"name": "March", "strategy": "ocr"})
    assert r.status_code == 201, r.text
    batch = client.get(f"/api/batches/{r.json()['id']}").json()
    assert batch["document_count"] == 2
    assert batch["finished"] and batch["progress"] == 1.0
    assert batch["status_counts"] == {"needs_review": 2}
    assert batch["total_cost_usd"] > 0

    assert client.post("/api/batches", files=files).status_code == 415

    stats = client.get("/api/stats").json()
    assert stats["documents"] == 2 and stats["by_doc_type"] == {"invoice": 2}
    assert stats["hallucination_rate"] > 0
    assert stats["review_queue"] > 0
    assert stats["by_strategy"][0]["strategy"] == "ocr"
    json.dumps(stats)

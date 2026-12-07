import json

import pymupdf
import pytest

from eval.baseline import extract_rules
from eval.cuad import load_cuad, sample
from eval.metrics import score_contract, span_match
from eval.run import main

CONTRACT = (
    "DISTRIBUTION AGREEMENT\n\n"
    'This Distribution Agreement is made by and between Acme Corp. ("Supplier") and '
    'Beta LLC ("Distributor"). '
    "This Agreement shall be governed by the laws of the State of New York. "
    "Neither party may assign this Agreement without the prior written consent of the "
    "other party. Distributor shall maintain insurance coverage of at least $1,000,000."
)


def _gold(**spans):
    from app.extraction.schemas import CUAD_CATEGORIES

    return {c: spans.get(c, []) for c in CUAD_CATEGORIES}


def test_span_match():
    gold = "governed by the laws of the State of New York"
    assert span_match(
        "This Agreement shall be governed by the laws of the State of New York.", gold
    )
    assert not span_match("Neither party may assign this Agreement", gold)


def test_score_contract_counts():
    gold = _gold(
        **{
            "Governing Law": ["governed by the laws of the State of New York"],
            "Insurance": ["Distributor shall maintain insurance coverage"],
        }
    )
    preds = {
        "Governing Law": ["shall be governed by the laws of the State of New York."],
        "Audit Rights": ["Supplier may audit books."],
    }
    counts = score_contract(preds, gold, CONTRACT)
    assert counts["Governing Law"].pred_matched == 1 and counts["Governing Law"].gold_matched == 1
    assert counts["Insurance"].fn_presence == 1
    assert counts["Audit Rights"].fp_presence == 1 and counts["Audit Rights"].hallucinated == 1
    assert counts["Parties"].presence_correct == 1  # both absent


def test_rules_baseline():
    preds = extract_rules(CONTRACT)
    assert "Governing Law" in preds and "Anti-Assignment" in preds and "Insurance" in preds


@pytest.fixture
def mini_cuad(tmp_path):
    root = tmp_path / "CUAD_v1"
    (root / "full_contract_pdf" / "Part_I").mkdir(parents=True)
    data = []
    for i in range(2):
        title = f"ACME_BETA_DISTRIBUTION_{i}"
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 560, 800), CONTRACT, fontsize=11)
        doc.save(root / "full_contract_pdf" / "Part_I" / f"{title}.pdf")
        data.append(
            {
                "title": title,
                "paragraphs": [
                    {
                        "context": CONTRACT,
                        "qas": [
                            {
                                "id": f"{title}__Governing Law",
                                "question": "?",
                                "is_impossible": False,
                                "answers": [
                                    {
                                        "text": "governed by the laws of the State of New York",
                                        "answer_start": 0,
                                    }
                                ],
                            },
                            {
                                "id": f"{title}__Insurance",
                                "question": "?",
                                "is_impossible": False,
                                "answers": [
                                    {
                                        "text": "Distributor shall maintain insurance coverage of at least "
                                        "$1,000,000",
                                        "answer_start": 0,
                                    }
                                ],
                            },
                            {
                                "id": f"{title}__Audit Rights",
                                "question": "?",
                                "is_impossible": True,
                                "answers": [],
                            },
                        ],
                    }
                ],
            }
        )
    (root / "CUAD_v1.json").write_text(json.dumps({"version": "1", "data": data}))
    return root


def test_loader(mini_cuad):
    contracts = load_cuad(mini_cuad)
    assert len(contracts) == 2 and contracts[0].pdf_path is not None
    assert contracts[0].gold["Governing Law"] and not contracts[0].gold["Audit Rights"]
    assert len(sample(contracts, 1, max_pages=5)) == 1


def test_end_to_end_run(mini_cuad, tmp_path, fake_llm, capsys):
    out = tmp_path / "results"
    rc = main(
        [
            "--cuad",
            str(mini_cuad),
            "--out",
            str(out),
            "--n",
            "2",
            "--workers",
            "1",
            "--strategies",
            "rules",
            "ocr",
            "multimodal",
        ]
    )
    assert rc == 0
    metrics = json.loads((out / "metrics.json").read_text())
    overall = {m["strategy"]: m for m in metrics["overall"]}
    assert overall["ocr"]["documents"] == 2
    # Fake model: 1 correct governing-law excerpt + 1 hallucinated audit clause per contract.
    assert overall["ocr"]["precision"] == pytest.approx(0.5)
    assert overall["ocr"]["recall"] == pytest.approx(0.5)
    assert overall["ocr"]["hallucination_rate"] == pytest.approx(0.5)
    assert overall["ocr"]["cost_usd_per_document"] == pytest.approx((5000 * 4 + 1500 * 20) / 1e6)
    assert overall["rules"]["cost_usd_per_document"] == 0
    assert overall["rules"]["recall"] == 1.0
    report = (out / "report.md").read_text()
    assert "| multimodal |" in report and "Governing Law" in report

    # Resume: a second run makes no new model calls.
    calls = len(fake_llm.calls)
    main(
        [
            "--cuad",
            str(mini_cuad),
            "--out",
            str(out),
            "--n",
            "2",
            "--workers",
            "1",
            "--strategies",
            "rules",
            "ocr",
            "multimodal",
        ]
    )
    assert len(fake_llm.calls) == calls


def test_estimate(mini_cuad, capsys):
    assert (
        main(
            [
                "--cuad",
                str(mini_cuad),
                "--n",
                "2",
                "--estimate",
                "--strategies",
                "ocr",
                "multimodal",
            ]
        )
        == 0
    )
    est = json.loads(capsys.readouterr().out)
    assert est["contracts"] == 2 and est["multimodal"] > est["ocr"] > 0

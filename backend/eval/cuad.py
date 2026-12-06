"""CUAD v1 loader.

Download CUAD v1 from https://www.atticusprojectai.org/cuad (or Zenodo record 4595826)
and unzip it; the harness needs:

    CUAD_v1/CUAD_v1.json             SQuAD-style annotations (41 categories per contract)
    CUAD_v1/full_contract_pdf/...    the original PDFs (searched recursively)
    CUAD_v1/full_contract_txt/...    plain text (used when a PDF can't be found)
"""

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.extraction.schemas import CUAD_CATEGORIES


@dataclass
class CuadContract:
    title: str
    context: str  # the annotated contract text (reference for grounding)
    gold: dict[str, list[str]]  # category -> gold answer spans ([] = absent)
    pdf_path: Path | None = None
    txt_path: Path | None = None
    page_count: int | None = None
    meta: dict = field(default_factory=dict)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def load_cuad(root: str | Path) -> list[CuadContract]:
    root = Path(root)
    json_path = next(root.rglob("CUAD_v1.json"), None)
    if json_path is None:
        raise FileNotFoundError(f"CUAD_v1.json not found under {root}")
    data = json.loads(json_path.read_text())["data"]

    pdfs = {_key(p.stem): p for p in root.rglob("*") if p.suffix.lower() == ".pdf"}
    txts = {_key(p.stem): p for p in root.rglob("*.txt")}

    contracts = []
    for entry in data:
        title = entry["title"]
        para = entry["paragraphs"][0]
        gold: dict[str, list[str]] = {c: [] for c in CUAD_CATEGORIES}
        for qa in para["qas"]:
            category = qa["id"].split("__")[-1]
            if category not in gold:
                continue
            spans = [a["text"] for a in qa.get("answers", []) if a.get("text")]
            gold[category] = list(dict.fromkeys(spans))  # de-duplicate, keep order
        contracts.append(
            CuadContract(
                title=title,
                context=para["context"],
                gold=gold,
                pdf_path=pdfs.get(_key(title)),
                txt_path=txts.get(_key(title)),
            )
        )
    return contracts


def sample(
    contracts: list[CuadContract],
    n: int | None,
    seed: int = 7,
    max_pages: int | None = None,
    require_pdf: bool = True,
) -> list[CuadContract]:
    """Deterministic sample, optionally limited to short contracts (keeps image cost sane)."""
    import pymupdf

    pool = [c for c in contracts if c.pdf_path or not require_pdf]
    random.Random(seed).shuffle(pool)
    chosen = []
    for c in pool:
        if c.pdf_path and c.page_count is None:
            with pymupdf.open(c.pdf_path) as doc:
                c.page_count = doc.page_count
        if max_pages and c.page_count and c.page_count > max_pages:
            continue
        chosen.append(c)
        if n and len(chosen) >= n:
            break
    return chosen

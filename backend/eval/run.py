"""CUAD benchmark: OCR-based vs multimodal LLM extraction (and a no-LLM rules baseline).

    python -m eval.run --cuad ./data/CUAD_v1 --n 25 --max-pages 15 \\
        --strategies rules ocr multimodal hybrid --out eval/results/run1

    python -m eval.run --cuad ./data/CUAD_v1 --n 25 --estimate   # cost estimate, no API calls

Every Claude call costs money: run --estimate first. Runs resume: contracts already in
predictions.jsonl for a strategy are skipped, so an interrupted run can be restarted.
"""

import argparse
import io
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from app.extraction.llm import PRICING
from app.extraction.prompts import PageContext, Strategy
from app.extraction.schemas import ContractExtraction, DocType
from app.extraction.service import run_extraction
from app.ingestion.loader import load_pdf
from app.ocr import get_ocr_engine
from eval.baseline import extract_rules
from eval.cuad import CuadContract, load_cuad, sample
from eval.metrics import StrategyReport, score_contract
from eval.report import write_reports

log = logging.getLogger("eval")

ALL_STRATEGIES = ["rules", "ocr", "multimodal", "hybrid"]


@dataclass
class Prepared:
    pages: list[PageContext]
    prep_ms: float  # rendering + OCR time, charged to text-based strategies


def prepare(contract: CuadContract, force_ocr: bool, dpi: int, min_chars: int) -> Prepared:
    started = time.perf_counter()
    if contract.pdf_path is None:  # text-only fallback
        text = contract.txt_path.read_text() if contract.txt_path else contract.context
        return Prepared([PageContext(1, text, "native")], 0.0)
    loaded = load_pdf(contract.pdf_path.read_bytes(), dpi=dpi)
    engine = get_ocr_engine()
    pages = []
    for lp in loaded:
        if force_ocr or len(lp.native_text) < min_chars:
            result = engine.recognize(Image.open(io.BytesIO(lp.image_png)))
            pages.append(
                PageContext(lp.number, result.text, "ocr", result.confidence, lp.image_png, None)
            )
        else:
            pages.append(
                PageContext(
                    lp.number, lp.native_text, "native", None, lp.image_png, lp.tables or None
                )
            )
    return Prepared(pages, (time.perf_counter() - started) * 1000)


def predictions_from(extraction: ContractExtraction) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for clause in extraction.clauses:
        out.setdefault(clause.category, []).extend(e for e in clause.excerpts if e)
    return out


def run_one(contract: CuadContract, strategy: str, prepared: Prepared) -> dict:
    record = {"title": contract.title, "strategy": strategy, "pages": len(prepared.pages)}
    try:
        if strategy == "rules":
            started = time.perf_counter()
            preds = extract_rules("\n\n".join(p.text for p in prepared.pages))
            record.update(
                predictions=preds,
                cost_usd=0.0,
                input_tokens=0,
                output_tokens=0,
                latency_ms=prepared.prep_ms + (time.perf_counter() - started) * 1000,
                model=None,
            )
            return record
        out = run_extraction(
            contract.title, prepared.pages, Strategy(strategy), doc_type=DocType.contract
        )
        # Text strategies depend on rendering/OCR; multimodal only on rendering, which is
        # small next to OCR, so OCR time is charged to ocr and hybrid.
        prep = prepared.prep_ms if strategy in ("ocr", "hybrid") else 0.0
        record.update(
            predictions=predictions_from(out.parsed),
            cost_usd=out.cost_usd,
            input_tokens=out.usage.input_tokens + out.usage.cache_read_tokens,
            output_tokens=out.usage.output_tokens,
            latency_ms=out.latency_ms + prep,
            model=out.model,
            flagged_hallucinations=sum(r.is_hallucination for r in out.records),
        )
    except Exception as exc:  # keep going; failures are reported
        log.exception("%s / %s failed", contract.title, strategy)
        record["error"] = str(exc)
    return record


def estimate(contracts: list[CuadContract], strategies: list[str], model: str) -> dict:
    """Rough cost estimate before spending money: ~4 chars/token for text, w*h/750 for
    images at <=1568px, ~6k output tokens per contract."""
    import pymupdf

    p_in, p_out, *_ = PRICING.get(model, (0, 0, 0, 0))
    text_tokens = image_tokens = 0
    for c in contracts:
        with pymupdf.open(c.pdf_path) as doc:
            for page in doc:
                text_tokens += len(page.get_text()) / 4
                w, h = page.rect.width, page.rect.height
                scale = min(1.0, 1568 / max(w * 200 / 72, h * 200 / 72))
                image_tokens += (w * 200 / 72 * scale) * (h * 200 / 72 * scale) / 750
    out_tokens = 6000 * len(contracts)
    per = {
        "ocr": text_tokens,
        "multimodal": image_tokens,
        "hybrid": text_tokens + image_tokens,
    }
    result = {"contracts": len(contracts), "model": model}
    for s in strategies:
        if s == "rules":
            result[s] = 0.0
            continue
        result[s] = round((per[s] * p_in + out_tokens * p_out) / 1e6, 2)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--cuad", required=True, help="directory containing CUAD_v1.json and PDFs")
    ap.add_argument("--out", default="eval/results/latest")
    ap.add_argument("--n", type=int, default=20, help="number of contracts (0 = all)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-pages", type=int, default=15, help="skip longer contracts")
    ap.add_argument(
        "--strategies", nargs="+", default=["rules", "ocr", "multimodal"], choices=ALL_STRATEGIES
    )
    ap.add_argument(
        "--force-ocr",
        action="store_true",
        help="OCR every page even when a text layer exists (simulates scans)",
    )
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--threshold", type=float, default=0.5, help="Jaccard match threshold")
    ap.add_argument("--estimate", action="store_true", help="print a cost estimate and exit")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from app.config import get_settings

    contracts = sample(load_cuad(args.cuad), args.n or None, args.seed, args.max_pages)
    if not contracts:
        print("no contracts matched the filters", file=sys.stderr)
        return 1
    if args.estimate:
        print(
            json.dumps(
                estimate(contracts, args.strategies, get_settings().anthropic_model), indent=2
            )
        )
        return 0

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    pred_path = out_dir / "predictions.jsonl"
    done = set()
    if pred_path.exists():
        for line in pred_path.read_text().splitlines():
            r = json.loads(line)
            if "error" not in r:
                done.add((r["title"], r["strategy"]))
    (out_dir / "config.json").write_text(
        json.dumps(
            {
                **vars(args),
                "model": get_settings().anthropic_model,
                "contracts": [c.title for c in contracts],
            },
            indent=2,
        )
    )

    log.info("%d contracts x %s", len(contracts), args.strategies)
    min_chars = get_settings().ocr_min_native_chars

    def work(contract: CuadContract) -> list[dict]:
        todo = [s for s in args.strategies if (contract.title, s) not in done]
        if not todo:
            return []
        prepared = prepare(contract, args.force_ocr, args.dpi, min_chars)
        return [run_one(contract, s, prepared) for s in todo]

    with ThreadPoolExecutor(max_workers=args.workers) as pool, pred_path.open("a") as fh:
        futures = [pool.submit(work, c) for c in contracts]
        for i, fut in enumerate(as_completed(futures), 1):
            for rec in fut.result():
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
            log.info("progress %d/%d", i, len(contracts))

    summaries = evaluate(contracts, pred_path, args.strategies, args.threshold)
    write_reports(out_dir, summaries, args)
    print((out_dir / "report.md").read_text())
    return 0


def evaluate(contracts, pred_path: Path, strategies: list[str], threshold: float):
    by_title = {c.title: c for c in contracts}
    reports = {s: StrategyReport(s) for s in strategies}
    latest: dict[tuple[str, str], dict] = {}
    for line in pred_path.read_text().splitlines():
        r = json.loads(line)
        if r["title"] in by_title and r["strategy"] in reports:
            latest[(r["title"], r["strategy"])] = r  # last write wins
    for (title, strategy), r in latest.items():
        rep = reports[strategy]
        if "error" in r:
            rep.failures += 1
            continue
        c = by_title[title]
        rep.documents += 1
        rep.add(score_contract(r["predictions"], c.gold, c.context, threshold))
        rep.latencies_ms.append(r["latency_ms"])
        rep.costs_usd.append(r["cost_usd"])
        rep.input_tokens += r.get("input_tokens", 0)
        rep.output_tokens += r.get("output_tokens", 0)
    return reports


if __name__ == "__main__":
    sys.exit(main())

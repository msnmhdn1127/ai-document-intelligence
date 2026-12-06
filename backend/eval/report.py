"""Write metrics.json, summary.csv, per_category.csv and report.md for an eval run."""

import csv
import json
from pathlib import Path

from app.extraction.schemas import CUAD_CATEGORIES
from eval.metrics import StrategyReport


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.1f}%"


def _usd(x: float | None) -> str:
    return "–" if x is None else f"${x:.4f}"


def _sec(ms: float | None) -> str:
    return "–" if ms is None else f"{ms / 1000:.1f}s"


def failed(s: dict) -> str:
    return f" ({s['failures']} failed)" if s["failures"] else ""


def write_reports(out_dir: Path, reports: dict[str, StrategyReport], args) -> None:
    summaries = [r.summary() for r in reports.values()]
    per_category = {
        s: {c: r.by_category[c].summary() for c in CUAD_CATEGORIES if c in r.by_category}
        for s, r in reports.items()
    }
    (out_dir / "metrics.json").write_text(
        json.dumps({"overall": summaries, "by_category": per_category}, indent=2)
    )

    with (out_dir / "summary.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summaries[0]))
        w.writeheader()
        w.writerows(summaries)

    with (out_dir / "per_category.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "category",
                "strategy",
                "precision",
                "recall",
                "f1",
                "category_accuracy",
                "hallucination_rate",
                "predicted_excerpts",
                "gold_spans",
            ]
        )
        for s, cats in per_category.items():
            for c, m in cats.items():
                w.writerow(
                    [
                        c,
                        s,
                        m["precision"],
                        m["recall"],
                        m["f1"],
                        m["category_accuracy"],
                        m["hallucination_rate"],
                        m["predicted_excerpts"],
                        m["gold_spans"],
                    ]
                )

    strategies = list(reports)
    forced = ", forced OCR" if args.force_ocr else ""
    lines = [
        "# CUAD extraction benchmark",
        "",
        f"Contracts: {max((s['documents'] for s in summaries), default=0)} "
        f"(seed {args.seed}, max {args.max_pages} pages{forced}). "
        f"Span match: token Jaccard >= {args.threshold} or overlap >= 0.8.",
        "",
        "## Overall",
        "",
        "| Strategy | Docs | Precision | Recall | F1 | Category accuracy | Hallucination rate "
        "| Latency mean | Latency p95 | Cost / doc |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        lines.append(
            f"| {s['strategy']} | {s['documents']}"
            f"{failed(s)} "
            f"| {_pct(s['precision'])} | {_pct(s['recall'])} | {_pct(s['f1'])} "
            f"| {_pct(s['category_accuracy'])} | {_pct(s['hallucination_rate'])} "
            f"| {_sec(s['latency_ms_mean'])} | {_sec(s['latency_ms_p95'])} "
            f"| {_usd(s['cost_usd_per_document'])} |"
        )
    lines += [
        "",
        "- **Precision**: share of predicted excerpts that match a gold span.",
        "- **Recall**: share of gold spans matched by some prediction.",
        "- **Category accuracy**: per contract and category, predicted presence equals gold.",
        "- **Hallucination rate**: predicted excerpts that do not occur in the contract text.",
        "- **Latency** includes OCR time for text-based strategies; cost is from API usage.",
        "",
        "## F1 by category",
        "",
        "| Category | Gold spans | " + " | ".join(strategies) + " |",
        "|---|---|" + "---|" * len(strategies),
    ]
    for c in CUAD_CATEGORIES:
        gold = next(
            (per_category[s][c]["gold_spans"] for s in strategies if c in per_category[s]), 0
        )
        cells = [_pct(per_category[s].get(c, {}).get("f1")) for s in strategies]
        lines.append(f"| {c} | {gold} | " + " | ".join(cells) + " |")
    (out_dir / "report.md").write_text("\n".join(lines) + "\n")

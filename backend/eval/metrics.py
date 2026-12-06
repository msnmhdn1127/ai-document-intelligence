"""Span-level and category-level metrics for CUAD-style clause extraction.

A predicted excerpt *matches* a gold span when their token Jaccard similarity is at least
``threshold`` (0.5, as in the CUAD paper) or when one contains the other almost entirely
(overlap coefficient >= 0.8, so a slightly longer excerpt still counts).

* precision        matched predicted excerpts / predicted excerpts
* recall           matched gold spans / gold spans
* f1               harmonic mean
* category accuracy  per (contract, category): predicted presence == gold presence
* hallucination rate predicted excerpts not found in the contract text at all
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from app.extraction.quality import normalize, quote_match

_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(normalize(text)))


def span_match(pred: str, gold: str, threshold: float = 0.5) -> bool:
    p, g = tokens(pred), tokens(gold)
    if not p or not g:
        return False
    inter = len(p & g)
    if inter / len(p | g) >= threshold:
        return True
    return inter / min(len(p), len(g)) >= 0.8


@dataclass
class Counts:
    pred: int = 0
    pred_matched: int = 0
    gold: int = 0
    gold_matched: int = 0
    presence_correct: int = 0
    presence_total: int = 0
    tp_presence: int = 0
    fp_presence: int = 0
    fn_presence: int = 0
    hallucinated: int = 0

    def add(self, other: "Counts") -> None:
        for k in self.__dataclass_fields__:
            setattr(self, k, getattr(self, k) + getattr(other, k))

    @property
    def precision(self) -> float | None:
        return self.pred_matched / self.pred if self.pred else None

    @property
    def recall(self) -> float | None:
        return self.gold_matched / self.gold if self.gold else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return 0.0 if (p is not None and r is not None) else None
        return 2 * p * r / (p + r)

    @property
    def accuracy(self) -> float | None:
        return self.presence_correct / self.presence_total if self.presence_total else None

    @property
    def hallucination_rate(self) -> float | None:
        return self.hallucinated / self.pred if self.pred else None

    def summary(self) -> dict:
        return {
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "category_accuracy": self.accuracy,
            "hallucination_rate": self.hallucination_rate,
            "predicted_excerpts": self.pred,
            "gold_spans": self.gold,
        }


def score_contract(
    predictions: dict[str, list[str]],
    gold: dict[str, list[str]],
    context: str,
    threshold: float = 0.5,
) -> dict[str, Counts]:
    """Per-category counts for one contract."""
    norm_context = normalize(context)
    out: dict[str, Counts] = {}
    for category, gold_spans in gold.items():
        preds = [p for p in predictions.get(category, []) if p and p.strip()]
        c = Counts(pred=len(preds), gold=len(gold_spans), presence_total=1)
        c.pred_matched = sum(any(span_match(p, g, threshold) for g in gold_spans) for p in preds)
        c.gold_matched = sum(any(span_match(p, g, threshold) for p in preds) for g in gold_spans)
        c.hallucinated = sum(quote_match(p, norm_context) < 0.9 for p in preds)
        has_pred, has_gold = bool(preds), bool(gold_spans)
        c.presence_correct = int(has_pred == has_gold)
        c.tp_presence = int(has_pred and has_gold)
        c.fp_presence = int(has_pred and not has_gold)
        c.fn_presence = int(has_gold and not has_pred)
        out[category] = c
    return out


@dataclass
class StrategyReport:
    strategy: str
    overall: Counts = field(default_factory=Counts)
    by_category: dict[str, Counts] = field(default_factory=lambda: defaultdict(Counts))
    documents: int = 0
    failures: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    costs_usd: list[float] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, per_category: dict[str, Counts]) -> None:
        for category, counts in per_category.items():
            self.overall.add(counts)
            self.by_category[category].add(counts)

    def summary(self) -> dict:
        lat = sorted(self.latencies_ms)
        n = len(lat)
        return {
            "strategy": self.strategy,
            "documents": self.documents,
            "failures": self.failures,
            **self.overall.summary(),
            "latency_ms_mean": sum(lat) / n if n else None,
            "latency_ms_p50": lat[n // 2] if n else None,
            "latency_ms_p95": lat[min(n - 1, int(n * 0.95))] if n else None,
            "cost_usd_per_document": sum(self.costs_usd) / len(self.costs_usd)
            if self.costs_usd
            else None,
            "cost_usd_total": sum(self.costs_usd),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }

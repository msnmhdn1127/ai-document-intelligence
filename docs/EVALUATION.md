# CUAD evaluation: OCR-based vs multimodal LLM extraction

The harness in `backend/eval/` runs the production extraction pipeline
(`app.extraction.service.run_extraction`, contract schema with the 41 CUAD categories)
over a sample of CUAD v1 contracts with each strategy and scores the clause excerpts
against CUAD's gold spans.

| Strategy | Input to the model | Model cost |
|---|---|---|
| `rules` | OCR / native text, keyword rules per category, no LLM | $0 |
| `ocr` | Page text (native text layer, or Tesseract OCR; `--force-ocr` OCRs every page) | Claude |
| `multimodal` | Page images only | Claude |
| `hybrid` | Page images and text | Claude |

## Getting the data

Download CUAD v1 (`CUAD_v1.zip`, ~100 MB) from https://www.atticusprojectai.org/cuad
(also on Zenodo, record 4595826) and unzip it, e.g. to `backend/data/CUAD_v1/`. The
harness needs `CUAD_v1.json` and the `full_contract_pdf/` folder.

## Running

```bash
cd backend
# 1. Estimate the cost first (no API calls)
python -m eval.run --cuad data/CUAD_v1 --n 25 --max-pages 15 \
    --strategies rules ocr multimodal hybrid --estimate
# 2. Run (needs `ant auth login` or ANTHROPIC_API_KEY); resumable
python -m eval.run --cuad data/CUAD_v1 --n 25 --max-pages 15 \
    --strategies rules ocr multimodal hybrid --out eval/results/cuad-25
# Simulate scanned contracts: OCR every page instead of using the text layer
python -m eval.run --cuad data/CUAD_v1 --n 25 --force-ocr --out eval/results/cuad-25-scanned
```

Outputs in `--out`: `report.md`, `metrics.json`, `summary.csv`, `per_category.csv`,
`predictions.jsonl` (raw excerpts per contract and strategy) and `config.json`.

## Metrics

| Metric | Definition |
|---|---|
| Precision | predicted excerpts that match a gold span / predicted excerpts |
| Recall | gold spans matched by some predicted excerpt / gold spans |
| F1 | harmonic mean of precision and recall |
| Field-level accuracy | per (contract, category): predicted presence == gold presence, overall and per category |
| Processing latency | wall-clock per contract, including OCR for text strategies (mean, p50, p95) |
| Cost per document | from API token usage × the pricing table in `app/extraction/llm.py` |
| Hallucination rate | predicted excerpts not found (fuzzy ≥ 0.9) in the CUAD contract text |

A predicted excerpt matches a gold span when token Jaccard ≥ 0.5 (the CUAD paper's
threshold, `--threshold`) or when one contains ≥ 80 % of the other's tokens.

## Notes on reading the results

- Most CUAD PDFs are digital, so `ocr` normally uses the text layer. Use `--force-ocr`
  for the scanned-document comparison that matters for OCR quality.
- `multimodal` sends ~1,500–2,500 image tokens per page; `--max-pages` keeps the sample
  to shorter contracts so image cost stays bounded. All strategies see the same sample.
- Gold spans are the CUAD annotators' choices; a correct but differently-scoped excerpt
  can miss the Jaccard threshold, so absolute precision understates quality. Compare
  strategies against each other, and read `predictions.jsonl` for disagreements.

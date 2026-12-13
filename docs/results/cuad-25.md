# CUAD extraction benchmark

Contracts: 25 (seed 7, max 15 pages). Span match: token Jaccard >= 0.5 or overlap >= 0.8.

## Overall

| Strategy | Docs | Precision | Recall | F1 | Category accuracy | Hallucination rate | Latency mean | Latency p95 | Cost / doc |
|---|---|---|---|---|---|---|---|---|---|
| rules | 25 | 56.9% | 42.0% | 48.4% | 89.0% | 0.0% | 6.9s | 13.0s | $0.0000 |
| ocr | 25 | 75.0% | 78.9% | 76.9% | 94.2% | 0.5% | 28.3s | 52.5s | $0.0996 |
| multimodal | 25 | 75.6% | 79.7% | 77.6% | 94.1% | 0.2% | 24.4s | 53.1s | $0.1322 |
| hybrid | 25 | 76.0% | 81.3% | 78.5% | 94.2% | 0.2% | 26.9s | 47.6s | $0.1518 |

- **Precision**: share of predicted excerpts that match a gold span.
- **Recall**: share of gold spans matched by some prediction.
- **Category accuracy**: per contract and category, predicted presence equals gold.
- **Hallucination rate**: predicted excerpts that do not occur in the contract text.
- **Latency** includes OCR time for text-based strategies; cost is from API usage.

## F1 by category

| Category | Gold spans | rules | ocr | multimodal | hybrid |
|---|---|---|---|---|---|
| Document Name | 27 | 80.8% | 96.2% | 96.2% | 96.2% |
| Parties | 115 | 61.0% | 95.9% | 95.5% | 95.9% |
| Agreement Date | 23 | 51.0% | 81.8% | 84.7% | 84.4% |
| Effective Date | 23 | 42.4% | 73.8% | 77.8% | 76.0% |
| Expiration Date | 15 | 37.0% | 79.7% | 75.9% | 76.3% |
| Renewal Term | 5 | 57.1% | 80.0% | 80.0% | 80.0% |
| Notice Period To Terminate Renewal | 2 | 66.7% | 80.0% | 80.0% | 80.0% |
| Governing Law | 19 | 72.7% | 100.0% | 100.0% | 100.0% |
| Most Favored Nation | 0 | – | – | – | – |
| Non-Compete | 6 | 18.2% | 50.0% | 50.0% | 50.0% |
| Exclusivity | 8 | 31.6% | 60.0% | 70.0% | 70.0% |
| No-Solicit Of Customers | 3 | 0.0% | 33.3% | 57.1% | 33.3% |
| Competitive Restriction Exception | 2 | 0.0% | 36.4% | 40.0% | 36.4% |
| No-Solicit Of Employees | 4 | – | 66.7% | 85.7% | 66.7% |
| Non-Disparagement | 3 | 80.0% | 80.0% | – | 80.0% |
| Termination For Convenience | 7 | 40.0% | 87.5% | 88.9% | 87.5% |
| Rofr/Rofo/Rofn | 7 | 72.7% | 44.4% | 44.4% | 44.4% |
| Change Of Control | 6 | 25.0% | 50.0% | 54.5% | 54.5% |
| Anti-Assignment | 23 | 72.2% | 85.0% | 82.6% | 86.9% |
| Revenue/Profit Sharing | 14 | 20.7% | 76.9% | 77.7% | 78.6% |
| Price Restrictions | 0 | – | – | – | – |
| Minimum Commitment | 18 | 27.3% | 46.7% | 56.3% | 58.8% |
| Volume Restriction | 3 | – | 25.0% | 33.3% | 22.2% |
| Ip Ownership Assignment | 10 | 16.7% | 58.9% | 69.2% | 69.2% |
| Joint Ip Ownership | 0 | – | – | – | – |
| License Grant | 30 | 28.6% | 87.2% | 87.1% | 87.5% |
| Non-Transferable License | 11 | 80.0% | 80.0% | 88.0% | 83.3% |
| Affiliate License-Licensor | 0 | – | – | – | – |
| Affiliate License-Licensee | 2 | 0.0% | 50.0% | 50.0% | 50.0% |
| Unlimited/All-You-Can-Eat-License | 1 | – | – | – | – |
| Irrevocable Or Perpetual License | 0 | – | – | – | – |
| Source Code Escrow | 0 | – | – | – | – |
| Post-Termination Services | 9 | 30.8% | 66.7% | 33.3% | 59.6% |
| Audit Rights | 14 | 40.0% | 76.3% | 79.0% | 82.8% |
| Uncapped Liability | 5 | – | 44.4% | 25.0% | 60.0% |
| Cap On Liability | 24 | 40.6% | 60.2% | 70.6% | 67.1% |
| Liquidated Damages | 2 | 80.0% | 100.0% | 100.0% | 66.7% |
| Warranty Duration | 3 | 50.0% | 100.0% | 100.0% | 100.0% |
| Insurance | 8 | 53.3% | 50.0% | 54.5% | 66.7% |
| Covenant Not To Sue | 7 | – | 80.0% | 82.4% | 87.5% |
| Third Party Beneficiary | 0 | – | – | – | – |

## Notes

- Model: `claude-opus-5-5` for the `ocr`, `multimodal` and `hybrid` strategies; `rules` is the
  keyword baseline and makes no API calls. Run on 2026-12-13 without `--force-ocr`, so `ocr`
  used each PDF's text layer.
- A dash (–) means F1 is undefined because the strategy predicted no excerpts for that
  category. Where the category has gold spans, recall for that cell is 0%.

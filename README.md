# Japanese receipt extraction, with an eval suite

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white&style=flat-square) ![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white&style=flat-square) ![Claude API](https://img.shields.io/badge/Claude%20API-claude--opus--5--5-B85C38?style=flat-square) [![CI](https://github.com/Nandan-011/japan-receipt-extractor/actions/workflows/eval.yml/badge.svg)](https://github.com/Nandan-011/japan-receipt-extractor/actions/workflows/eval.yml) ![License](https://img.shields.io/badge/license-MIT-555?style=flat-square)

Turns OCR text of Japanese receipts (レシート / 領収書) into validated, structured JSON, and **measures how often it's right**, field by field.

![Eval report: headline scores and accuracy per field](docs/report.png)

## Results

160 labelled receipts, exact-match scoring. Full breakdown and every failure case: [`reports/REPORT.md`](reports/REPORT.md) · visual report: [`reports/report.html`](reports/report.html).

| Extractor | Clean | Noisy OCR | Hard layouts | **Held-out layouts** | Line-item F1 (all) |
|---|---|---|---|---|---|
| Rule-based baseline | 100% | 100% | 100% | **0%** | 88.0% |
| Claude (structured outputs + repair) | run it: see below | | | | |

*Percentages are receipts with every field exactly right.*

**What this shows.** The rule-based extractor scores 100% on the three tiers I wrote it against, and 0% on 40 receipts in layouts it never saw (a greeting line above the store name, `お支払金額` instead of `合計`, `R7.3.1` dates, `午後5時00分` times, prices on the next line). That gap is the reason this repo is built around an eval: a regex pipeline that looks perfect on your own samples can fail on every document from the next customer. The held-out tier is the honest test, and it's the column any new extractor has to win.

## What it extracts

`store_name`, `date` (ISO, with 令和 era conversion), `time`, `total`, `tax_8` and `tax_10` (Japan's reduced and standard consumption-tax rates), `payment_method`, `invoice_number` (the `T` + 13-digit 適格請求書 registration number), `phone`, and `items` (name, quantity, line price, reduced-rate flag).

## How it works

```
OCR text ──► normalize ──► extractor ──► Pydantic schema ──► consistency checks ──► JSON
            (NFKC,          (rules or     (rejects malformed    (items reconcile with total,
             O→0, l→1)       Claude)       dates, invoice no.,   tax within rate, 8% tax only
                                           phone)                with reduced-rate items)
                                                │                         │
                                                └── Claude only: one repair retry with the failed checks
                                                                          │
                                                          still failing ──► flagged for human review
```

- **Schema-validated output.** [`receipt_extract/schema.py`](receipt_extract/schema.py). Claude is called with structured outputs (`messages.parse(output_format=Receipt)`), so output always parses; Pydantic validators then reject values that parse but are wrong-shaped.
- **Self-checks without ground truth.** Japanese receipts carry their own arithmetic: items, tax and total must reconcile. The pipeline uses that to trigger one repair retry and, in production, to route receipts to a reviewer. The report measures how many real errors those checks catch and how many false alarms they raise.
- **Two extractors, one harness.** [`extractors/rules.py`](receipt_extract/extractors/rules.py) is the deterministic baseline; [`extractors/llm.py`](receipt_extract/extractors/llm.py) is Claude. Both are scored by the same code.

## The eval

- **Dataset** ([`data/`](data/)): 160 synthetic receipts in four tiers of 40. Synthetic because real receipts hold personal data; the generator makes every label correct by construction and is reproducible from a seed (CI checks this).
  - `clean`: standard POS layout
  - `noisy`: OCR damage: full-width digits, `O`/`0` and `l`/`1` swaps, stray spaces, era dates
  - `hard`: quantities, tax-inclusive (内税) blocks, spaced labels (`合　計`), alternate total labels, cash tendered and change lines as distractors
  - `heldout`: different template families, kept out of rule development
- **Metrics** ([`evals/metrics.py`](evals/metrics.py)): per-field exact match; line items as a multiset (an item counts only if name, quantity, price and reduced-rate flag are all right) with precision, recall and F1; whole-receipt exact match; schema-valid rate. Schema-invalid output scores zero on every field: a downstream system can't use half a record.
- **Report** ([`evals/report.py`](evals/report.py)): headline table, per-field and per-tier accuracy, review-flag precision, cost profile for the LLM run, and every failure with the receipt text next to expected vs got.
- **CI gate** ([`.github/workflows/eval.yml`](.github/workflows/eval.yml)): tests plus the baseline eval on every push; the build fails if clean-tier accuracy drops below 95%.

## Run it

```bash
pip install -r requirements.txt
python data/generate.py                    # rebuild the dataset (deterministic)
pytest -q                                  # 7 tests, no network
python -m evals.run --extractor rules      # baseline eval, writes reports/

# Claude extractor
cp .env.example .env                       # paste your key into .env (git-ignored)
python -m evals.run --extractor claude --limit 20   # quick check on 20 receipts
python -m evals.run --extractor claude              # full run; report shows both columns
RECEIPT_MODEL=claude-haiku-5-5 python -m evals.run --extractor claude   # cheaper model, same harness

# one receipt
python -m receipt_extract my_receipt.txt --extractor claude
```

The default model is `claude-opus-5-5` at low effort. Swapping models is one environment variable, so the same eval compares accuracy against cost.

## Limits and next steps

- The data is synthetic. The next step is 20 to 30 real receipts, photographed, OCR'd and hand-labelled, as a fifth tier.
- Input is OCR text. Sending the receipt image straight to Claude (vision) would skip the OCR step and is a natural comparison to add to this harness.
- Discounts (値引), points (ポイント) and multi-page receipts aren't modelled yet.

## Stack

Python 3.12 · Pydantic v2 · Anthropic Python SDK (structured outputs) · pytest · GitHub Actions. No framework: the whole pipeline is about 650 lines, so every step is readable.

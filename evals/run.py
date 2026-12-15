"""Run an extractor over the labelled set and write scores + a report.

  python -m evals.run --extractor rules
  python -m evals.run --extractor claude            # needs credentials
  python -m evals.run --extractor claude --limit 20 # quick, cheaper check

Writes reports/results_<extractor>.json, then rebuilds reports/REPORT.md and
reports/report.html from every results file present.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from pydantic import ValidationError

from receipt_extract.schema import Receipt, consistency_issues

from .metrics import aggregate, score_one
from .report import build_reports

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "receipts.jsonl"
REPORTS = ROOT / "reports"


def load(limit: int | None = None) -> list[dict]:
    rows = [json.loads(l) for l in DATA.read_text(encoding="utf-8").splitlines() if l.strip()]
    if limit:
        # take an even slice across difficulty tiers
        by = {}
        for r in rows:
            by.setdefault(r["difficulty"], []).append(r)
        per = max(1, limit // len(by))
        rows = [r for tier in by.values() for r in tier[:per]]
    return rows


def get_extractor(name: str):
    if name == "rules":
        from receipt_extract.extractors import rules
        return rules.extract, None
    if name == "claude":
        from receipt_extract.extractors.llm import ClaudeExtractor
        ex = ClaudeExtractor()
        return ex.extract, ex
    raise SystemExit(f"unknown extractor {name}")


def run(name: str, limit: int | None = None) -> dict:
    extract, obj = get_extractor(name)
    rows = load(limit)
    records = []
    t0 = time.time()
    for r in rows:
        pred, error, flags = None, None, []
        try:
            receipt = extract(r["text"])
            # re-validate: the rules extractor builds the model with sentinel
            # values when it can't find a field, which must count as a failure
            receipt = Receipt.model_validate(receipt.model_dump())
            pred = receipt.model_dump(mode="json")
            flags = consistency_issues(receipt)
        except ValidationError as e:
            error = "schema: " + "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        except Exception as e:  # noqa: BLE001 - an eval must record, not crash
            error = f"{type(e).__name__}: {e}"
        s = score_one(pred, r["label"])
        records.append({"id": r["id"], "difficulty": r["difficulty"], "text": r["text"],
                        "gold": r["label"], "pred": pred, "error": error,
                        "flags": flags, "score": s})
        mark = "ok " if s["document_exact"] else ("ERR" if error else "x  ")
        print(f"{mark} {r['id']} {r['difficulty']}", file=sys.stderr)

    summary = {
        "extractor": name,
        "model": getattr(obj, "model", None),
        "n": len(records),
        "seconds": round(time.time() - t0, 1),
        "schema_valid_rate": sum(rec["pred"] is not None for rec in records) / len(records),
        "overall": aggregate([rec["score"] for rec in records]),
        "by_difficulty": {
            d: aggregate([rec["score"] for rec in records if rec["difficulty"] == d])
            for d in ("clean", "noisy", "hard", "heldout")
        },
        "usage": getattr(obj, "usage", None),
    }
    # How useful are the no-ground-truth consistency checks as a review trigger?
    wrong = [rec for rec in records if not rec["score"]["document_exact"] and rec["pred"]]
    right = [rec for rec in records if rec["score"]["document_exact"]]
    summary["review_flags"] = {
        "wrong_docs_flagged": sum(bool(rec["flags"]) for rec in wrong),
        "wrong_docs": len(wrong),
        "correct_docs_flagged": sum(bool(rec["flags"]) for rec in right),
        "correct_docs": len(right),
    }
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"results_{name}.json"
    out.write_text(json.dumps({"summary": summary, "records": records}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", default="rules", choices=["rules", "claude"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--fail-under", type=float, default=None,
                    help="CI gate: exit 1 if whole-receipt accuracy on the given --gate-tier falls below this")
    ap.add_argument("--gate-tier", default="clean", choices=["clean", "noisy", "hard", "heldout"])
    args = ap.parse_args()
    s = run(args.extractor, args.limit)
    build_reports(REPORTS)
    o = s["overall"]
    print(f"\n{s['extractor']}: n={s['n']}  schema-valid {s['schema_valid_rate']:.1%}  "
          f"mean field acc {o['mean_field_accuracy']:.1%}  item F1 {o['items']['f1']:.1%}  "
          f"doc exact {o['document_exact_rate']:.1%}")
    print(f"report: {REPORTS / 'REPORT.md'}")
    if args.fail_under is not None:
        got = s["by_difficulty"][args.gate_tier]["document_exact_rate"]
        if got < args.fail_under:
            raise SystemExit(f"GATE FAILED: {args.gate_tier} whole-receipt accuracy {got:.1%} < {args.fail_under:.0%}")
        print(f"gate passed: {args.gate_tier} {got:.1%} >= {args.fail_under:.0%}")


if __name__ == "__main__":
    main()

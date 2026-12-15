"""Field-level scoring against ground truth."""
from __future__ import annotations

import unicodedata
from collections import Counter

from receipt_extract.schema import SCALAR_FIELDS


def _norm_str(v):
    if v is None:
        return None
    return " ".join(unicodedata.normalize("NFKC", str(v)).split())


def field_matches(field: str, pred, gold) -> bool:
    if field in ("store_name", "invoice_number", "phone", "date", "time", "payment_method"):
        return _norm_str(pred) == _norm_str(gold)
    return pred == gold  # integers: exact yen


def item_scores(pred_items: list[dict], gold_items: list[dict]) -> dict:
    """Items are scored as a multiset of (name, quantity, price, reduced_rate).
    An item only counts if every attribute is right."""
    key = lambda i: (_norm_str(i["name"]), i.get("quantity", 1), i["price"], bool(i.get("reduced_rate")))  # noqa: E731
    p, g = Counter(map(key, pred_items)), Counter(map(key, gold_items))
    tp = sum((p & g).values())
    return {"tp": tp, "n_pred": sum(p.values()), "n_gold": sum(g.values())}


def score_one(pred: dict | None, gold: dict) -> dict:
    """pred is None when the extractor failed or produced schema-invalid output."""
    out = {"fields": {}, "items": None}
    for f in SCALAR_FIELDS:
        out["fields"][f] = pred is not None and field_matches(f, pred.get(f), gold.get(f))
    out["items"] = item_scores(pred["items"] if pred else [], gold["items"])
    out["all_fields_correct"] = all(out["fields"].values())
    it = out["items"]
    out["items_exact"] = it["tp"] == it["n_gold"] == it["n_pred"]
    out["document_exact"] = out["all_fields_correct"] and out["items_exact"]
    return out


def aggregate(scored: list[dict]) -> dict:
    n = len(scored)
    if n == 0:
        return {}
    agg = {"n": n, "field_accuracy": {}}
    for f in SCALAR_FIELDS:
        agg["field_accuracy"][f] = sum(s["fields"][f] for s in scored) / n
    tp = sum(s["items"]["tp"] for s in scored)
    npred = sum(s["items"]["n_pred"] for s in scored)
    ngold = sum(s["items"]["n_gold"] for s in scored)
    prec = tp / npred if npred else 0.0
    rec = tp / ngold if ngold else 0.0
    agg["items"] = {"precision": prec, "recall": rec, "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}
    agg["mean_field_accuracy"] = sum(agg["field_accuracy"].values()) / len(SCALAR_FIELDS)
    agg["all_fields_correct_rate"] = sum(s["all_fields_correct"] for s in scored) / n
    agg["document_exact_rate"] = sum(s["document_exact"] for s in scored) / n
    return agg

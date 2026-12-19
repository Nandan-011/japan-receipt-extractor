import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from evals.metrics import score_one
from receipt_extract.extractors import rules
from receipt_extract.normalize import normalize
from receipt_extract.schema import Receipt, consistency_issues

DATA = Path(__file__).resolve().parent.parent / "data" / "receipts.jsonl"
ROWS = [json.loads(l) for l in DATA.read_text(encoding="utf-8").splitlines()]


def test_dataset_labels_are_schema_valid_and_consistent():
    for r in ROWS:
        rec = Receipt.model_validate(r["label"])
        assert consistency_issues(rec) == [], r["id"]


def test_schema_rejects_malformed_fields():
    base = ROWS[0]["label"]
    for field, bad in [("date", "2025/1/3"), ("invoice_number", "T123"), ("phone", "0312345678"), ("time", "25:00")]:
        with pytest.raises(ValidationError):
            Receipt.model_validate({**base, field: bad})


def test_normalize_repairs_ocr_lookalikes():
    assert normalize("合計 ￥１,2O6") == "合計 ¥1,206"
    assert normalize("消費税等(1O%) l20円") == "消費税等(10%) 120円"


def test_consistency_check_catches_wrong_total():
    label = dict(ROWS[0]["label"], total=ROWS[0]["label"]["total"] + 100)
    assert consistency_issues(Receipt.model_validate(label))


def test_rules_extractor_on_clean_receipt():
    r = next(x for x in ROWS if x["difficulty"] == "clean")
    pred = rules.extract(r["text"]).model_dump(mode="json")
    assert score_one(pred, r["label"])["document_exact"]


def test_scoring_counts_schema_failure_as_all_wrong():
    s = score_one(None, ROWS[0]["label"])
    assert not any(s["fields"].values()) and s["items"]["tp"] == 0


def test_claude_extractor_repair_loop_with_fake_client():
    from receipt_extract.extractors.llm import ClaudeExtractor

    gold = Receipt.model_validate(ROWS[0]["label"])
    wrong = gold.model_copy(update={"total": gold.total + 999})
    calls = []

    def parse(**kw):
        calls.append(kw)
        out = wrong if len(calls) == 1 else gold
        return SimpleNamespace(parsed_output=out, stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=out.model_dump_json())],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    ex = ClaudeExtractor.__new__(ClaudeExtractor)
    ex.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    ex.model, ex.repair = "test-model", True
    ex.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0, "repairs": 0}

    assert ex.extract(ROWS[0]["text"]) == gold
    assert len(calls) == 2 and ex.usage["repairs"] == 1
    assert calls[0]["output_format"] is Receipt
    assert "fails these checks" in calls[1]["messages"][-1]["content"]

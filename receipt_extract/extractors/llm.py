"""Claude extractor: structured outputs into the Pydantic schema, plus one
validate-and-repair retry when the business-rule checks fail.

Needs credentials: `ant auth login` or ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import os

import anthropic

from ..normalize import normalize
from ..schema import Receipt, consistency_issues

MODEL = os.environ.get("RECEIPT_MODEL", "claude-opus-5-5")

SYSTEM = """You extract structured data from OCR text of Japanese retail receipts.

Rules:
- The text may contain OCR errors: 'O' for '0', 'l' for '1', full-width digits, stray spaces. Read through them.
- date: YYYY-MM-DD. Convert Japanese era years: 令和N年 = (2018+N). A 2-digit year like 25-03-01 means 2025.
- total: what the customer was charged (合計 / お会計 / ご請求額). Never お預り (cash tendered), お釣り (change), 小計 (subtotal) or お買上点数 (item count).
- tax_8 / tax_10: the consumption tax amounts, not the taxable base (対象). For tax-inclusive receipts use the 内消費税 amounts. 0 if absent.
- payment_method: cash (現金), credit_card (クレジット), e_money (交通系IC, 電子マネー, iD), qr_code (QR決済, コード決済).
- items: one entry per purchased line. price is the line total. reduced_rate is true when the item is marked ※ or 軽. Strip those markers from the name. For 'NコX単P' lines, quantity is N.
- invoice_number: 'T' followed by 13 digits, or null. phone: with hyphens, or null.
- Copy store_name exactly as printed on the first line.
"""


class ClaudeExtractor:
    def __init__(self, model: str = MODEL, repair: bool = True):
        self.client = anthropic.Anthropic()
        self.model = model
        self.repair = repair
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0, "repairs": 0}

    def _call(self, messages: list) -> Receipt:
        resp = self.client.messages.parse(
            model=self.model,
            max_tokens=4000,
            system=SYSTEM,
            output_config={"effort": "low"},
            messages=messages,
            output_format=Receipt,
        )
        self.usage["calls"] += 1
        self.usage["input_tokens"] += resp.usage.input_tokens
        self.usage["output_tokens"] += resp.usage.output_tokens
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise ValueError(f"no parsed output (stop_reason={resp.stop_reason})")
        return resp.parsed_output

    def extract(self, text: str) -> Receipt:
        # Send both views: the cleaned text is easier to read, the raw text
        # keeps anything normalization might have broken.
        prompt = f"<receipt_raw>\n{text}\n</receipt_raw>\n<receipt_normalized>\n{normalize(text)}\n</receipt_normalized>"
        messages = [{"role": "user", "content": prompt}]
        r = self._call(messages)
        issues = consistency_issues(r)
        if issues and self.repair:
            self.usage["repairs"] += 1
            messages += [
                {"role": "assistant", "content": r.model_dump_json()},
                {"role": "user", "content": "Your extraction fails these checks:\n- " + "\n- ".join(issues)
                 + "\nRe-read the receipt and return a corrected extraction. If the receipt itself is inconsistent, keep what is printed."},
            ]
            r = self._call(messages)
        return r

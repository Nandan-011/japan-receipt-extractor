"""Rule-based baseline extractor: regexes and layout heuristics, no model.

It exists to give the LLM extractor something honest to beat, and because a
cheap deterministic pass is often what you'd ship first at a customer site.
"""
from __future__ import annotations

import re
from typing import Optional

from ..normalize import normalize
from ..schema import PaymentMethod, Receipt

MONEY = r"¥?\s*([\d,]+)\s*円?"
TOTAL_LABELS = ("合計", "お会計", "ご請求額")
PAY_KEYWORDS = [
    (PaymentMethod.qr_code, ("QR", "コード決済")),
    (PaymentMethod.credit_card, ("クレジット", "CREDIT")),
    (PaymentMethod.e_money, ("交通系IC", "電子マネー", "iD")),
    (PaymentMethod.cash, ("現金",)),
]


def _money(s: str) -> Optional[int]:
    m = re.findall(MONEY + r"\s*$", s.strip())
    if not m:
        return None
    try:
        return int(m[-1].replace(",", ""))
    except ValueError:
        return None


def _date(t: str) -> Optional[str]:
    if m := re.search(r"令和\s*(\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", t):
        y, mo, d = 2018 + int(m[1]), int(m[2]), int(m[3])
    elif m := re.search(r"(20\d\d)\s*[/年.]\s*(\d{1,2})\s*[/月.]\s*(\d{1,2})", t):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := re.search(r"(?<!\d)(\d\d)-(\d\d)-(\d\d)(?!\d)", t):
        y, mo, d = 2000 + int(m[1]), int(m[2]), int(m[3])
    else:
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def extract(text: str) -> Receipt:
    t = normalize(text)
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    compact = [re.sub(r"\s+", "", l) for l in lines]

    phone = m[1] if (m := re.search(r"(?:TEL|電話)\s*:?\s*(0\d{1,4}-\d{1,4}-\d{4})", t)) else None
    invoice = m[0] if (m := re.search(r"T\d{13}", t)) else None
    time = None
    if m := re.search(r"\)\s*(\d{1,2}):(\d{2})", t) or re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", t):
        time = f"{int(m[1]):02d}:{m[2]}"

    total = None
    for c, l in zip(compact, lines):
        if c.startswith(TOTAL_LABELS) and not c.startswith("小計"):
            total = _money(l)
            break

    tax8 = tax10 = 0
    for l in lines:
        if m := re.search(r"\((8|10)%対象.*内消費税\s*" + MONEY + r"\)", l):
            if m[1] == "8":
                tax8 = int(m[2].replace(",", ""))
            else:
                tax10 = int(m[2].replace(",", ""))
        elif re.search(r"(消費税等\s*\(8%\)|外税\s*8%)", l):
            tax8 = _money(l) or 0
        elif re.search(r"(消費税等\s*\(10%\)|外税\s*10%)", l):
            tax10 = _money(l) or 0

    payment = PaymentMethod.cash
    for method, kws in PAY_KEYWORDS:
        if any(k in t for k in kws):
            payment = method
            break

    # items sit between the first two separator lines
    seps = [i for i, l in enumerate(lines) if re.fullmatch(r"-{5,}", l)]
    items = []
    if len(seps) >= 2:
        pending = None
        for l in lines[seps[0] + 1: seps[1]]:
            if m := re.match(r"(\d+)\s*コ\s*X\s*単\s*[\d,]+\s+" + MONEY + r"$", l):
                if pending:
                    name, reduced = pending
                    items.append({"name": name, "quantity": int(m[1]),
                                  "price": int(m[2].replace(",", "")), "reduced_rate": reduced})
                pending = None
                continue
            price = _money(l)
            body = re.sub(MONEY + r"\s*$", "", l).strip() if price is not None else l
            reduced = bool(re.search(r"\s(※|軽)$", body))
            name = re.sub(r"\s*(※|軽)$", "", body).strip()
            if price is None:
                pending = (name, reduced)
            else:
                items.append({"name": name, "quantity": 1, "price": price, "reduced_rate": reduced})

    return Receipt(
        store_name=lines[0], date=_date(t) or "", time=time, total=total if total is not None else -1,
        tax_8=tax8, tax_10=tax10, payment_method=payment, invoice_number=invoice, phone=phone,
        items=items,
    )

"""Held-out receipts: layouts the rule-based extractor was NOT written against.

The rules in receipt_extract/extractors/rules.py were developed by looking at
the clean / noisy / hard tiers. Scoring them only there would be grading your
own homework (they hit 100%). This tier uses different template families,
the way a new customer's documents differ from the ones you built on:

- a greeting line above the store name
- phone as 'Tel.03(1234)5678', invoice number as 'T 1234567890123'
- dates like 'R7.3.1' or '2025年 3月 1日', times like '午後2時05分'
- total labelled お支払金額 / 合計金額 / 総合計
- item price on the next line, dotted leaders, 'x2 @120' quantities,
  reduced-rate marked '*' or '(軽)'
- tax lines like '内税額(8%) 34' or '消費税 10% 120'
"""
from __future__ import annotations

import datetime
import random

from generate import ITEMS, STORES

PAY = {
    "cash": ["お預り", "現金お預り"],
    "credit_card": ["カード", "クレジット決済"],
    "e_money": ["IC決済", "電子マネー支払"],
    "qr_code": ["スマホ決済", "QRコード"],
}
GREETINGS = ["★ いらっしゃいませ ★", "毎度ありがとうございます", "＊＊ RECEIPT ＊＊"]


def make(rng: random.Random, idx: int) -> dict:
    store, kind, area = rng.choice(STORES)
    a2, a3 = (rng.randint(1000, 9999), rng.randint(1000, 9999)) if len(area) == 2 else (rng.randint(100, 999), rng.randint(1000, 9999))
    phone = f"{area}-{a2}-{a3}"
    invoice = "T" + "".join(str(rng.randint(0, 9)) for _ in range(13)) if rng.random() < 0.75 else None
    y, m, d = rng.choice([2024, 2025, 2026]), rng.randint(1, 11), rng.randint(1, 28)
    hh, mm = rng.randint(7, 22), rng.randint(0, 59)
    pay = rng.choice(list(PAY))

    catalog = ITEMS["cafe" if kind == "cafe" else kind]
    items = []
    for name, unit, reduced in rng.sample(catalog, k=min(rng.randint(1, 5), len(catalog))):
        qty = rng.choice([1, 1, 2, 3])
        items.append({"name": name, "quantity": qty, "price": unit * qty, "reduced_rate": reduced})
    inclusive = rng.random() < 0.5
    s8 = sum(i["price"] for i in items if i["reduced_rate"])
    s10 = sum(i["price"] for i in items if not i["reduced_rate"])
    if inclusive:
        tax8, tax10, total = s8 * 8 // 108, s10 * 10 // 110, s8 + s10
    else:
        tax8, tax10 = s8 * 8 // 100, s10 * 10 // 100
        total = s8 + s10 + tax8 + tax10

    label = {"store_name": store, "date": f"{y:04d}-{m:02d}-{d:02d}", "time": f"{hh:02d}:{mm:02d}",
             "total": total, "tax_8": tax8, "tax_10": tax10, "payment_method": pay,
             "invoice_number": invoice, "phone": phone, "items": items}

    date_s = rng.choice([f"R{y - 2018}.{m}.{d}", f"{y}年 {m}月 {d}日", f"{y}-{m:02d}-{d:02d}"])
    if hh >= 12 and rng.random() < 0.6:
        time_s = f"午後{hh - 12 if hh > 12 else 12}時{mm:02d}分"
    elif hh < 12 and rng.random() < 0.4:
        time_s = f"午前{hh}時{mm:02d}分"
    else:
        time_s = f"{hh}時{mm:02d}分"
    wd = "月火水木金土日"[datetime.date(y, m, d).weekday()]
    sep = rng.choice(["=" * 22, "・" * 12, ""])

    L = [rng.choice(GREETINGS), store, f"Tel.{area}({a2}){a3}"]
    if invoice:
        L.append(f"登録番号 T {invoice[1:]}")
    L += [f"{date_s}（{wd}） {time_s}", sep]
    layout = rng.choice(["next_line", "dotted", "at_qty"])
    for it in items:
        mark = rng.choice(["*", "(軽)"]) if it["reduced_rate"] else ""
        unit = it["price"] // it["quantity"]
        if layout == "next_line":
            L.append(f"{mark}{it['name']}")
            L.append(f"    {it['quantity']}点 @{unit:,} → {it['price']:,}" if it["quantity"] > 1 else f"    {it['price']:,}")
        elif layout == "dotted":
            q = f" x{it['quantity']}" if it["quantity"] > 1 else ""
            L.append(f"{it['name']}{mark}{q} ........ {it['price']:,}")
        else:
            L.append(f"{mark}{it['name']}  x{it['quantity']} @{unit:,}  {it['price']:,}")
    L.append(sep)
    tl = rng.choice(["お支払金額", "合計金額", "総合計"])
    if inclusive:
        L.append(f"{tl}  {total:,}円")
        if s8:
            L.append(f"内税額(8%)  {tax8:,}")
        if s10:
            L.append(f"内税額(10%)  {tax10:,}")
    else:
        L.append(f"税抜合計  {s8 + s10:,}")
        if s8:
            L.append(f"消費税 8%  {tax8:,}")
        if s10:
            L.append(f"消費税 10%  {tax10:,}")
        L.append(f"{tl}  {total:,}円")
    lab = rng.choice(PAY[pay])
    if pay == "cash":
        tendered = ((total // 1000) + 1) * 1000
        L += [f"{lab}  {tendered:,}", f"おつり  {tendered - total:,}"]
    else:
        L.append(f"{lab}  {total:,}")
    L.append("*・(軽) は軽減税率(8%)対象商品です" if any(i["reduced_rate"] for i in items) else "またお越しくださいませ")
    text = "\n".join(l for l in L if l != "")
    return {"id": f"h{idx:03d}", "difficulty": "heldout", "text": text, "label": label}


def generate(n: int = 40, seed: int = 7319) -> list[dict]:
    rng = random.Random(seed)
    return [make(rng, i + 1) for i in range(n)]

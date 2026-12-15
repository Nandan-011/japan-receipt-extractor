"""Generate a labelled set of synthetic Japanese receipts.

Why synthetic: real receipts contain personal data and can't be published.
The generator controls the ground truth exactly, so every label is correct
by construction, and it can dial difficulty up on purpose:

  clean  - typical POS printout, consistent labels
  noisy  - OCR-style damage: full-width digits, O/0 and l/1 swaps, stray spaces,
           era (令和) dates, ¥ vs 円
  hard   - layout variation: alternate labels (お会計, ご請求額), spaced labels
           (合　計), cash tendered/change lines as distractors, tax-inclusive
           (内税) blocks, items with quantities, missing optional fields

All store names, phone numbers and invoice numbers are fictional.

A fourth tier, heldout, comes from generate_heldout.py: layouts the rule
baseline was never written against.

Usage: python data/generate.py  ->  writes data/receipts.jsonl
"""
from __future__ import annotations

import datetime
import json
import random
from pathlib import Path

SEED = 20261216
N_PER_DIFFICULTY = {"clean": 40, "noisy": 40, "hard": 40}

STORES = [
    # name, kind, area code
    ("サンライズマート 新宿東口店", "konbini", "03"),
    ("まるやまスーパー 梅田店", "super", "06"),
    ("カフェ こもれび 吉祥寺店", "cafe", "0422"),
    ("ドラッグ ハナミズキ 池袋店", "drug", "03"),
    ("らーめん 一心", "restaurant", "052"),
    ("ブックガーデン 天神店", "book", "092"),
    ("フレッシュ青果 錦市場店", "super", "075"),
    ("ミドリ屋ベーカリー 横浜西口店", "cafe", "045"),
]

ITEMS = {
    # (name, unit price, reduced_rate)
    "konbini": [("おにぎり 鮭", 160, True), ("緑茶 500ml", 140, True), ("ボールペン 黒", 120, False),
                ("からあげ棒", 180, True), ("サンドイッチ たまご", 298, True), ("電池 単3 4本", 498, False),
                ("ビニール傘", 700, False), ("カップ麺 しょうゆ", 214, True)],
    "super": [("牛乳 1L", 238, True), ("食パン 6枚", 178, True), ("たまご 10個", 268, True),
              ("鶏もも肉", 412, True), ("キャベツ", 158, True), ("台所用洗剤", 298, False),
              ("トイレットペーパー", 548, False), ("豆腐 3P", 98, True), ("りんご", 128, True)],
    "cafe": [("ブレンドコーヒー", 450, False), ("カフェラテ", 520, False), ("チーズケーキ", 480, False),
             ("クロワッサン", 260, True), ("あんぱん", 200, True), ("アイスティー", 430, False)],
    "drug": [("目薬", 698, False), ("ハンドクリーム", 580, False), ("のど飴", 198, True),
             ("マスク 30枚", 798, False), ("栄養ドリンク", 298, True), ("ばんそうこう", 398, False)],
    "restaurant": [("醤油らーめん", 850, False), ("味玉", 150, False), ("餃子 6個", 380, False),
                   ("ライス", 200, False), ("瓶ビール", 650, False)],
    "book": [("文庫本", 880, False), ("雑誌", 990, False), ("ブックカバー", 330, False),
             ("ノート B5", 220, False), ("付箋", 385, False)],
}

PAY_LABELS = {
    "cash": ["現金", "お預り現金"],
    "credit_card": ["クレジット", "クレジットカード", "CREDIT"],
    "e_money": ["交通系IC", "電子マネー", "iD"],
    "qr_code": ["QR決済", "コード決済"],
}


def yen(n: int, style: str) -> str:
    if style == "yen_prefix":
        return f"¥{n:,}"
    if style == "fw_yen_prefix":
        return f"￥{n:,}"
    return f"{n:,}円"


def to_fullwidth_digits(s: str) -> str:
    return s.translate(str.maketrans("0123456789", "０１２３４５６７８９"))


def ocr_damage(line: str, rng: random.Random, p: float) -> str:
    """Swap look-alike characters the way cheap OCR does, digit context only."""
    out = []
    for i, ch in enumerate(line):
        if ch == "0" and rng.random() < p:
            out.append("O")
        elif ch == "1" and rng.random() < p:
            out.append("l")
        else:
            out.append(ch)
    return "".join(out)


def make_receipt(rng: random.Random, idx: int, difficulty: str) -> dict:
    store, kind, area = rng.choice(STORES)
    phone = f"{area}-{rng.randint(1000, 9999) if len(area) == 2 else rng.randint(100, 999)}-{rng.randint(1000, 9999)}"
    has_invoice = rng.random() < (0.9 if difficulty == "clean" else 0.7)
    invoice = "T" + "".join(str(rng.randint(0, 9)) for _ in range(13)) if has_invoice else None
    has_phone = difficulty != "hard" or rng.random() < 0.6

    y, m, d = rng.choice([2024, 2025, 2026]), rng.randint(1, 11), rng.randint(1, 28)
    hh, mm = rng.randint(7, 22), rng.randint(0, 59)
    pay = rng.choice(list(PAY_LABELS))

    # restaurants: eat-in is always 10%
    catalog = ITEMS["cafe" if kind == "cafe" else kind]
    n_items = rng.randint(1, 6)
    items = []
    for name, unit, reduced in rng.sample(catalog, k=min(n_items, len(catalog))):
        qty = rng.choice([1, 1, 1, 2, 3]) if difficulty == "hard" else 1
        items.append({"name": name, "quantity": qty, "price": unit * qty, "reduced_rate": reduced})

    inclusive = difficulty == "hard" and rng.random() < 0.5  # 内税
    s8 = sum(i["price"] for i in items if i["reduced_rate"])
    s10 = sum(i["price"] for i in items if not i["reduced_rate"])
    if inclusive:
        tax8, tax10 = s8 * 8 // 108, s10 * 10 // 110
        total = s8 + s10
    else:
        tax8, tax10 = s8 * 8 // 100, s10 * 10 // 100
        total = s8 + s10 + tax8 + tax10

    label = {
        "store_name": store, "date": f"{y:04d}-{m:02d}-{d:02d}", "time": f"{hh:02d}:{mm:02d}",
        "total": total, "tax_8": tax8, "tax_10": tax10, "payment_method": pay,
        "invoice_number": invoice, "phone": phone if has_phone else None, "items": items,
    }

    # ---- render ----
    style = rng.choice(["yen_prefix", "yen_suffix"]) if difficulty == "clean" else \
        rng.choice(["yen_prefix", "yen_suffix", "fw_yen_prefix"])
    Y = lambda n: yen(n, style)  # noqa: E731

    if difficulty == "clean":
        date_s = rng.choice([f"{y}/{m:02d}/{d:02d}", f"{y}年{m:02d}月{d:02d}日"])
    else:
        date_s = rng.choice([f"{y}/{m}/{d}", f"{y}年{m}月{d}日", f"令和{y - 2018}年{m}月{d}日",
                             f"{y}.{m:02d}.{d:02d}", f"{str(y)[2:]}-{m:02d}-{d:02d}"])
    wd = "月火水木金土日"[datetime.date(y, m, d).weekday()]
    lines = [store]
    if has_phone:
        lines.append(rng.choice([f"TEL {phone}", f"電話 {phone}", f"TEL:{phone}"]))
    if invoice:
        lines.append(rng.choice([f"登録番号 {invoice}", f"適格請求書発行事業者登録番号 {invoice}"]))
    lines.append(f"{date_s}({wd}) {hh:02d}:{mm:02d}")
    lines.append(rng.choice(["領収書", "レシート", "お買上明細"]))
    lines.append("-" * 24)
    for it in items:
        mark = rng.choice(["※", "軽"]) if it["reduced_rate"] else ""
        if it["quantity"] > 1:
            unit = it["price"] // it["quantity"]
            lines.append(f"{it['name']} {mark}".rstrip())
            lines.append(f"  {it['quantity']}コ X 単{unit:,}   {Y(it['price'])}")
        else:
            lines.append(f"{it['name']} {mark}  {Y(it['price'])}" if mark else f"{it['name']}  {Y(it['price'])}")
    lines.append("-" * 24)
    if inclusive:
        lines.append(f"合計 {Y(total)}")
        if s8:
            lines.append(f"(8%対象 {Y(s8)} 内消費税 {Y(tax8)})")
        if s10:
            lines.append(f"(10%対象 {Y(s10)} 内消費税 {Y(tax10)})")
    else:
        lines.append(f"小計 {Y(s8 + s10)}")
        if s8:
            lines.append(rng.choice([f"(8%対象 {Y(s8)})", f"軽減税率8%対象 {Y(s8)}"]))
            lines.append(rng.choice([f"消費税等(8%) {Y(tax8)}", f"外税8% {Y(tax8)}"]))
        if s10:
            lines.append(rng.choice([f"(10%対象 {Y(s10)})", f"標準税率10%対象 {Y(s10)}"]))
            lines.append(rng.choice([f"消費税等(10%) {Y(tax10)}", f"外税10% {Y(tax10)}"]))
        total_label = "合計" if difficulty != "hard" else rng.choice(["合　計", "お会計", "ご請求額", "合 計"])
        lines.append(f"{total_label} {Y(total)}")
    lines.append(f"お買上点数 {sum(i['quantity'] for i in items)}点")
    pay_label = rng.choice(PAY_LABELS[pay])
    if pay == "cash":
        tendered = ((total // 1000) + 1) * 1000 if difficulty != "clean" or rng.random() < 0.5 else total
        lines.append(f"{pay_label} {Y(tendered)}")
        lines.append(f"お釣り {Y(tendered - total)}")
    else:
        lines.append(f"{pay_label} {Y(total)}")
    lines.append(rng.choice(["ありがとうございました", "またのご来店をお待ちしております"]))

    if difficulty == "noisy":
        p = 0.12
        lines = [ocr_damage(l, rng, p) if i > 0 else l for i, l in enumerate(lines)]
        if rng.random() < 0.5:
            lines = [to_fullwidth_digits(l) for l in lines]
        lines = [l.replace(" ", "  ", 1) if rng.random() < 0.3 else l for l in lines]

    return {"id": f"r{idx:03d}", "difficulty": difficulty, "text": "\n".join(lines), "label": label}


def main() -> None:
    rng = random.Random(SEED)
    out = []
    idx = 1
    for diff, n in N_PER_DIFFICULTY.items():
        for _ in range(n):
            out.append(make_receipt(rng, idx, diff))
            idx += 1
    from generate_heldout import generate as generate_heldout
    out += generate_heldout()
    path = Path(__file__).parent / "receipts.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} receipts to {path}")


if __name__ == "__main__":
    main()

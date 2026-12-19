from __future__ import annotations

import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class PaymentMethod(str, Enum):
    cash = "cash"
    credit_card = "credit_card"
    e_money = "e_money"
    qr_code = "qr_code"


class LineItem(BaseModel):
    name: str = Field(description="Item name as printed, without tax markers like ※ or 軽")
    quantity: int = Field(default=1, ge=1)
    price: int = Field(description="Line total in yen (unit price x quantity)", ge=0)
    reduced_rate: bool = Field(
        default=False,
        description="True if the item is taxed at the 8% reduced rate (food/drink, marked ※ or 軽)",
    )


class Receipt(BaseModel):
    store_name: str = Field(description="Store name including branch, e.g. 'サンライズマート 新宿東口店'")
    date: str = Field(description="Purchase date as YYYY-MM-DD (convert 令和 era years: 令和N = 2018+N)")
    time: Optional[str] = Field(default=None, description="Purchase time as HH:MM (24h)")
    total: int = Field(description="Amount the customer paid in yen, before change. Not お預り or お釣り", ge=0)
    tax_8: int = Field(default=0, description="Consumption tax amount at the 8% reduced rate, in yen", ge=0)
    tax_10: int = Field(default=0, description="Consumption tax amount at the 10% standard rate, in yen", ge=0)
    payment_method: PaymentMethod
    invoice_number: Optional[str] = Field(
        default=None, description="Qualified invoice registration number: 'T' + 13 digits, or null"
    )
    phone: Optional[str] = Field(default=None, description="Store phone number with hyphens, e.g. 03-1234-5678")
    items: list[LineItem] = Field(default_factory=list)

    @field_validator("date")
    @classmethod
    def _date(cls, v: str) -> str:
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", v):
            raise ValueError(f"date must be YYYY-MM-DD, got {v!r}")
        return v

    @field_validator("time")
    @classmethod
    def _time(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError(f"time must be HH:MM, got {v!r}")
        return v

    @field_validator("invoice_number")
    @classmethod
    def _invoice(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not re.fullmatch(r"T\d{13}", v):
            raise ValueError(f"invoice_number must be T + 13 digits, got {v!r}")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not re.fullmatch(r"0\d{1,4}-\d{1,4}-\d{4}", v):
            raise ValueError(f"phone must look like 03-1234-5678, got {v!r}")
        return v


SCALAR_FIELDS = [
    "store_name", "date", "time", "total", "tax_8", "tax_10",
    "payment_method", "invoice_number", "phone",
]


def consistency_issues(r: Receipt) -> list[str]:
    issues = []
    if r.items:
        s = sum(i.price for i in r.items)
        if r.total not in (s, s + r.tax_8 + r.tax_10):
            issues.append(f"items sum {s} (+tax {r.tax_8 + r.tax_10}) does not reconcile with total {r.total}")
    if r.tax_8 > r.total * 0.08 + 1 or r.tax_10 > r.total * 0.10 + 1:
        issues.append("tax amount is larger than the rate allows")
    if r.items and r.tax_8 > 0 and not any(i.reduced_rate for i in r.items):
        issues.append("8% tax present but no reduced-rate items")
    return issues

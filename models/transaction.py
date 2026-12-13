"""Defines the Transaction dataclass representing a bank or credit card line item."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(kw_only=True)
class Transaction:
    """Represents a single line-item transaction from a bank or credit card account."""

    id: int | None = None
    account_id: int
    transaction_date: date
    description: str
    amount: Decimal
    category_id: int | None = None
    bill_id: int | None = None
    transaction_hash: str
